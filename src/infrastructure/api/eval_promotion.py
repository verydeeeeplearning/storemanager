"""PLAN_11 tenant-scoped eval, promotion, and canary control-plane API."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import logging
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime
from typing import Any, Literal, NoReturn, cast
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request, Response
from psycopg import Connection
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.application.use_cases.phase2_foundations import (
    approve_promotion,
    build_eval_dataset,
    evaluate_canary,
    propose_promotion,
)
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.phase2_foundations import (
    CanaryDeployment,
    CanaryMetrics,
    CanaryPolicy,
    EvalCandidate,
    Phase2Actor,
    PromotionMetrics,
    PromotionProposal,
    VersionBundle,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import PolicySnapshotRef, RuntimeIdentity
from src.domain.services.capability_catalog import require_agent_run_capability
from src.domain.value_objects.enums import AutonomyLevel, MutabilityTier, Role
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.evaluation.curation import PostgresGoldenCaseCurator
from src.infrastructure.evaluation.experiment_gate import (
    ExperimentThresholds,
    evaluate_experiment,
    register_experiment,
    require_passing_experiment,
    review_experiment,
)
from src.infrastructure.evaluation.golden_jobs import (
    GoldenEvalIdempotencyConflict,
    PostgresGoldenEvalJobStore,
    golden_eval_job_item,
)
from src.infrastructure.evaluation.runtime_eval import assert_server_generated_promotion
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.artifacts import RuntimeArtifactResolver

_log = logging.getLogger("storeos.api.eval_promotion")
ConnFactory = Callable[[], Connection]
_ADMIN_ROLES = frozenset({"owner", "hq_admin"})
_BUNDLE_FIELDS = (
    "graph_version",
    "executable_digest",
    "prompt_version",
    "agent_version",
    "tool_registry_version",
    "model_policy_version",
    "policy_version",
    "okf_commit_sha",
    "ruleset_version",
)


class EvalPromotionNotFound(Exception):
    """A tenant-scoped eval control-plane record was not found."""


class EvalPromotionConflict(Exception):
    """A proposal or version changed state before this request could commit."""


class EvalVersionUnavailable(Exception):
    """A pinned candidate or known-good version is no longer available."""


class EvalCurationUnavailable(Exception):
    """The active server-side sensor curation path is not configured."""


class EvalRunnerUnavailable(Exception):
    """No golden evaluation runner exists in this deployment, so a request would only pile up."""


def _capability_slug(value: str) -> str:
    require_agent_run_capability(value)
    return value


def _scope(identity: ProductIdentity) -> GucTenantScope:
    return GucTenantScope(
        identity.tenant_id,
        actor_id=identity.actor_id,
        actor_role=identity.role,
    )


def _json_object(value: object, name: str) -> dict[str, Any]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise InvalidValue(f"{name} must be a JSON object") from exc
    if not isinstance(value, dict):
        raise InvalidValue(f"{name} must be a JSON object")
    return dict(value)


def _canonical_digest(value: object) -> str:
    payload = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return hashlib.sha256(payload).hexdigest()


def _opaque_ref(value: object, name: str) -> str:
    if not isinstance(value, str) or ":" not in value or any(char.isspace() for char in value):
        raise InvalidValue(f"{name} must be an opaque reference")
    return value


def _bundle_from_json(value: object) -> VersionBundle:
    source = _json_object(value, "version_bundle")
    try:
        return VersionBundle(**{field: str(source[field]) for field in _BUNDLE_FIELDS})
    except (KeyError, TypeError) as exc:
        raise InvalidValue("version_bundle is incomplete") from exc


def _runtime_from_json(value: object) -> RuntimeIdentity:
    source = _json_object(value, "runtime_identity")

    def required(name: str) -> str:
        field = source.get(name)
        if not isinstance(field, str) or not field:
            raise InvalidValue(f"runtime identity {name} is required")
        return field

    def optional(name: str) -> str | None:
        field = source.get(name)
        if field is not None and not isinstance(field, str):
            raise InvalidValue(f"runtime identity {name} must be text or null")
        return field

    auth_type = required("auth_type")
    if auth_type not in {"on_behalf_of", "platform_service_account"}:
        raise InvalidValue("runtime identity auth_type is invalid")
    return RuntimeIdentity(
        tenant_id=required("tenant_id"),
        store_id=optional("store_id"),
        actor_id=required("actor_id"),
        actor_role=required("actor_role"),
        session_id=required("session_id"),
        thread_id=required("thread_id"),
        run_id=required("run_id"),
        trace_id=required("trace_id"),
        event_id=required("event_id"),
        idempotency_key=required("idempotency_key"),
        graph_version=required("graph_version"),
        executable_digest=required("executable_digest"),
        prompt_version=required("prompt_version"),
        agent_version=required("agent_version"),
        model_name=optional("model_name"),
        tool_registry_version=required("tool_registry_version"),
        model_policy_version=required("model_policy_version"),
        policy_version=required("policy_version"),
        okf_commit_sha=required("okf_commit_sha"),
        ruleset_version=required("ruleset_version"),
        auth_type=cast(Literal["on_behalf_of", "platform_service_account"], auth_type),
        caller_actor_id=optional("caller_actor_id"),
    )


def _policy_from_json(value: object) -> PolicySnapshotRef:
    source = _json_object(value, "policy_snapshot")
    text_fields = (
        "tenant_id",
        "snapshot_hash",
        "policy_version",
        "tool_registry_version",
        "model_policy_version",
        "tool_policy_version",
        "budget_policy_version",
        "approval_policy_version",
        "data_classification_policy_ref",
        "redaction_policy_ref",
        "trace_policy_ref",
        "delegation_policy_ref",
        "delegation_policy_hash",
        "compiled_authorization_digest",
    )
    if any(not isinstance(source.get(field), str) or not source[field] for field in text_fields):
        raise InvalidValue("policy snapshot is incomplete")
    version = source.get("delegation_policy_version")
    epoch = source.get("revocation_epoch")
    if type(version) is not int or version < 1 or type(epoch) is not int or epoch < 0:
        raise InvalidValue("delegation policy snapshot is invalid")
    try:
        return PolicySnapshotRef(
            **{field: source[field] for field in text_fields},
            delegation_policy_version=version,
            revocation_epoch=epoch,
        )
    except ValueError as exc:
        raise InvalidValue("delegation policy snapshot is invalid") from exc


def _metrics_from_json(value: object) -> PromotionMetrics:
    source = _json_object(value, "promotion_metrics")
    fields = (
        "adoption_successes",
        "adoption_total",
        "approval_successes",
        "approval_total",
        "unchanged_successes",
        "unchanged_total",
        "rollback_count",
        "silent_wrong_count",
        "citation_failure_count",
        "user_correction_count",
        "baseline_user_correction_rate",
    )
    try:
        return PromotionMetrics(**{field: source[field] for field in fields})
    except (KeyError, TypeError) as exc:
        raise InvalidValue("promotion metrics are incomplete") from exc


def _dataset_item(row: dict[str, Any]) -> dict[str, Any]:
    """Metadata only: eval examples and the redacted snapshot never leave storage."""

    return {
        "id": str(row["id"]),
        "capability": row["capability"],
        "tag": row["version"],
        "sha256": row["sha256"],
        "as_of": row["as_of"],
        "redacted": bool(row["redacted"]),
        "created_at": row["created_at"],
        "tombstoned_at": row.get("tombstoned_at"),
        "tombstone_reason": row.get("tombstone_reason"),
        "attestation_ref": (
            str(row["attestation_id"]) if row.get("attestation_id") is not None else None
        ),
    }


def _attestation_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "capability": row["capability"],
        "candidate_digest": row["candidate_digest"],
        "snapshot_sha256": row["snapshot_sha256"],
        "evidence_ref": row["evidence_ref"],
        "evidence_digest": row["evidence_digest"],
        "attestation_digest": row["attestation_digest"],
        "reviewer_id": row["reviewer_id"],
        "reviewer_role": row["reviewer_role"],
        "reviewed_at": row["reviewed_at"],
        "created_at": row["created_at"],
    }


def _feedback_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "store_id": str(row["store_id"]),
        "source_run_id": str(row["source_run_id"]),
        "trace_id": row["trace_id"],
        "capability": row["capability"],
        "candidate_version": row["candidate_version"],
        "kind": row["kind"],
        "feedback_source": row["feedback_source"],
        "feedback_key": row["feedback_key"],
        "evidence_ref": row["evidence_ref"],
        "actor_id": row["actor_id"],
        "actor_role": row["actor_role"],
        "event_digest": row["event_digest"],
        "occurred_at": row["occurred_at"],
        "created_at": row["created_at"],
    }


def _version_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "capability": row["capability"],
        "version": row["version"],
        "model_name": row["model_name"],
        "status": row["status"],
        "traffic_percent": row["traffic_percent"],
        "bundle": _json_object(row["version_bundle"], "version_bundle"),
        "created_at": row["created_at"],
    }


def _proposal_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "proposal_key": row["proposal_key"],
        "capability": row["capability"],
        "eval_run_id": str(row["eval_run_id"]),
        "from_level": row["from_level"],
        "to_level": row["to_level"],
        "mutability_tier": row["mutability_tier"],
        "candidate_version": row["candidate_version"],
        "known_good_version": row["known_good_version"],
        "status": row["status"],
        "proposed_by": row["proposed_by"],
        "decided_by": row["decided_by"],
        "audit_ref": row["audit_ref"],
        "experiment_evidence_ref": row["experiment_evidence_ref"],
        "created_at": row["created_at"],
        "decided_at": row["decided_at"],
    }


def _level_value(level: AutonomyLevel) -> int:
    return int(level.value[1:])


class PostgresEvalPromotionService:
    """PostgreSQL adapter for the pure Phase 2 evaluation and promotion rules."""

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        initial_canary_percent: int = 5,
        evaluator_version: str = "trajectory-grader:v1",
        golden_case_curator: PostgresGoldenCaseCurator | None = None,
        artifact_resolver: RuntimeArtifactResolver | None = None,
        golden_max_cases: int = 100,
        golden_runner_available: bool = False,
    ) -> None:
        if type(initial_canary_percent) is not int or not 1 <= initial_canary_percent <= 99:
            raise ValueError("initial_canary_percent must be an integer in [1, 99]")
        if type(golden_max_cases) is not int or not 1 <= golden_max_cases <= 10_000:
            raise ValueError("golden_max_cases must be an integer in [1, 10000]")
        self._connect = conn_factory
        self._initial_canary_percent = initial_canary_percent
        self._artifacts = artifact_resolver
        self._eval_jobs = PostgresGoldenEvalJobStore(
            conn_factory,
            evaluator_version=evaluator_version,
            max_cases=golden_max_cases,
        )
        self._golden_case_curator = golden_case_curator
        # 🔒 기본값은 거짓이다(실패 닫힘). 운영 worker 에 골든 평가 실행기 팩토리가 없으면 요청은
        #    아무도 처리하지 않은 채 쌓이고, 나중에 실행기를 켜는 날 오래된 요청이 한꺼번에
        #    돈다(PLAN_70 Phase 3 D-20). 실행기가 있는 배포만 명시적으로 참을 준다.
        self._golden_runner_available = golden_runner_available

    def _artifact_available(
        self,
        *,
        capability: str,
        artifact_ref: str,
        model_name: str,
        bundle: VersionBundle,
    ) -> bool:
        return self._artifacts is not None and self._artifacts.available(
            capability,
            bundle,
            model_name=model_name,
            artifact_ref=artifact_ref,
        )

    def _require_artifact(
        self,
        *,
        capability: str,
        artifact_ref: str,
        model_name: str,
        bundle: VersionBundle,
    ) -> None:
        if not self._artifact_available(
            capability=capability,
            artifact_ref=artifact_ref,
            model_name=model_name,
            bundle=bundle,
        ):
            raise EvalVersionUnavailable("version_unavailable")

    @staticmethod
    def _require_admin(cur: Any, identity: ProductIdentity) -> None:
        if identity.role not in _ADMIN_ROLES:
            raise PermissionDenied("tenant admin role is required")
        cur.execute(
            "SELECT 1 FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
            "AND role=%s AND status='active' FOR SHARE",
            (identity.tenant_id, identity.actor_id, identity.role),
        )
        if cur.fetchone() is None:
            raise PermissionDenied("active tenant admin membership is required")

    @staticmethod
    def _find_version(
        cur: Any, identity: ProductIdentity, capability: str, version: str, *, lock: bool = False
    ) -> dict[str, Any]:
        cur.execute(
            "SELECT * FROM model_versions WHERE tenant_id=%s AND capability=%s AND version=%s"
            + (" FOR UPDATE" if lock else ""),
            (identity.tenant_id, capability, version),
        )
        row = cur.fetchone()
        if row is None:
            raise EvalPromotionNotFound("model version does not exist")
        return dict(row)

    @staticmethod
    def _require_store_member(cur: Any, identity: ProductIdentity, store_id: str) -> None:
        cur.execute(
            "SELECT 1 FROM stores AS stores WHERE stores.tenant_id=%s AND stores.id=%s "
            "AND EXISTS (SELECT 1 FROM tenant_memberships AS memberships "
            "WHERE memberships.tenant_id=stores.tenant_id "
            "AND memberships.user_id=%s AND memberships.role=%s "
            "AND memberships.status='active' AND (memberships.store_id=stores.id OR "
            "(memberships.store_id IS NULL AND memberships.role IN ('owner','hq_admin')))) "
            "FOR SHARE",
            (identity.tenant_id, store_id, identity.actor_id, identity.role),
        )
        if cur.fetchone() is None:
            raise PermissionDenied("active store membership is required")

    @staticmethod
    def _attested_candidates(
        manifest: object, *, tenant_id: str, capability: str
    ) -> tuple[EvalCandidate, ...]:
        if isinstance(manifest, str):
            try:
                manifest = json.loads(manifest)
            except json.JSONDecodeError as exc:
                raise InvalidValue("attestation candidate manifest is invalid") from exc
        if not isinstance(manifest, list) or not manifest:
            raise InvalidValue("attestation candidate manifest is invalid")
        candidates: list[EvalCandidate] = []
        trace_ids: set[str] = set()
        for raw in manifest:
            if not isinstance(raw, dict) or set(raw) != {
                "trace_id",
                "inputs_ref",
                "expected_ref",
            }:
                raise InvalidValue("attestation candidate manifest is invalid")
            trace_id = str(raw["trace_id"])
            # 두 규칙을 분리한다 — 합쳐 두면 공백 traceId가 '중복'으로 오진되고,
            # 첫 후보에서 발생하면 중복일 수 없으므로 진단이 명백히 틀린다(진단 #21).
            if not trace_id.strip():
                raise InvalidValue("attestation candidate trace id must not be blank")
            if trace_id in trace_ids:
                raise InvalidValue("attestation candidate trace ids must be unique")
            trace_ids.add(trace_id)
            candidates.append(
                EvalCandidate(
                    tenant_id=tenant_id,
                    capability=capability,
                    trace_id=trace_id,
                    inputs_ref=_opaque_ref(raw["inputs_ref"], "inputs_ref"),
                    expected_ref=_opaque_ref(raw["expected_ref"], "expected_ref"),
                    sme_approved=True,
                    redaction_applied=True,
                    assertion_eval_passed=True,
                )
            )
        return tuple(candidates)

    def create_candidate_attestation(
        self,
        identity: ProductIdentity,
        *,
        capability: str,
        candidates: tuple[dict[str, str], ...],
        snapshot_sha256: str,
        evidence_ref: str,
        evidence_digest: str,
        idempotency_key: str,
    ) -> tuple[dict[str, Any], bool]:
        capability = _capability_slug(capability)
        evidence_ref = _opaque_ref(evidence_ref, "evidence_ref")
        manifest = tuple(
            sorted(
                (
                    {
                        "trace_id": str(candidate.get("trace_id", "")),
                        "inputs_ref": _opaque_ref(candidate.get("inputs_ref"), "inputs_ref"),
                        "expected_ref": _opaque_ref(candidate.get("expected_ref"), "expected_ref"),
                    }
                    for candidate in candidates
                ),
                key=lambda candidate: candidate["trace_id"],
            )
        )
        self._attested_candidates(
            list(manifest), tenant_id=identity.tenant_id, capability=capability
        )
        candidate_digest = _canonical_digest(manifest)
        attestation_digest = _canonical_digest(
            {
                "tenant_id": identity.tenant_id,
                "capability": capability,
                "reviewer_id": identity.actor_id,
                "reviewer_role": identity.role,
                "candidate_digest": candidate_digest,
                "snapshot_sha256": snapshot_sha256,
                "evidence_ref": evidence_ref,
                "evidence_digest": evidence_digest,
            }
        )
        scope = _scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_admin(cur, identity)
                cur.execute(
                    "INSERT INTO eval_candidate_attestations("
                    "id,tenant_id,capability,candidate_manifest,candidate_digest,"
                    "snapshot_sha256,evidence_ref,evidence_digest,attestation_digest,"
                    "reviewer_id,reviewer_role,idempotency_key,reviewed_at) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,clock_timestamp()) "
                    "ON CONFLICT (tenant_id,idempotency_key) DO NOTHING RETURNING *",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        capability,
                        Jsonb(list(manifest)),
                        candidate_digest,
                        snapshot_sha256,
                        evidence_ref,
                        evidence_digest,
                        attestation_digest,
                        identity.actor_id,
                        identity.role,
                        idempotency_key,
                    ),
                )
                row = cur.fetchone()
                created = row is not None
                if row is None:
                    cur.execute(
                        "SELECT * FROM eval_candidate_attestations "
                        "WHERE tenant_id=%s AND idempotency_key=%s",
                        (identity.tenant_id, idempotency_key),
                    )
                    row = cur.fetchone()
                    assert row is not None
                    if row["attestation_digest"] != attestation_digest:
                        raise EvalPromotionConflict(
                            "eval attestation idempotency key was reused with different evidence"
                        )
                return _attestation_item(dict(row)), created

    def create_dataset(
        self,
        identity: ProductIdentity,
        *,
        capability: str,
        tag: str,
        as_of: datetime,
        snapshot_bytes: bytes,
        attestation_ref: str,
    ) -> dict[str, Any]:
        capability = _capability_slug(capability)
        scope = _scope(identity)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    self._require_admin(cur, identity)
                    cur.execute(
                        "SELECT * FROM eval_candidate_attestations WHERE tenant_id=%s AND id=%s",
                        (identity.tenant_id, attestation_ref),
                    )
                    attestation = cur.fetchone()
                    if attestation is None:
                        raise EvalPromotionNotFound("eval candidate attestation does not exist")
                    if attestation["capability"] != capability:
                        raise InvalidValue("eval candidate attestation capability mismatch")
                    snapshot_sha256 = hashlib.sha256(snapshot_bytes).hexdigest()
                    if attestation["snapshot_sha256"] != snapshot_sha256:
                        raise InvalidValue("eval snapshot does not match reviewed attestation")
                    candidates = self._attested_candidates(
                        attestation["candidate_manifest"],
                        tenant_id=identity.tenant_id,
                        capability=capability,
                    )
                    stored: dict[str, Any] | None = None

                    def persist(dataset: Any) -> None:
                        nonlocal stored
                        cur.execute(
                            "INSERT INTO eval_datasets("
                            "id,tenant_id,capability,version,sha256,as_of,redacted,"
                            "attestation_id) "
                            "VALUES (%s,%s,%s,%s,%s,%s,true,%s) RETURNING *",
                            (
                                str(uuid4()),
                                identity.tenant_id,
                                dataset.capability,
                                dataset.tag,
                                dataset.external_sha256,
                                dataset.as_of,
                                attestation_ref,
                            ),
                        )
                        row = cur.fetchone()
                        assert row is not None
                        stored = dict(row)

                    build_eval_dataset(
                        tenant_id=identity.tenant_id,
                        capability=capability,
                        tag=tag,
                        as_of=as_of,
                        candidates=candidates,
                        snapshot_bytes=snapshot_bytes,
                        persist=persist,
                    )
                    assert stored is not None
                    return _dataset_item(stored)
        except UniqueViolation as exc:
            raise EvalPromotionConflict("eval dataset tag already exists") from exc

    def list_datasets(self, identity: ProductIdentity) -> list[dict[str, Any]]:
        scope = _scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_admin(cur, identity)
                cur.execute(
                    "SELECT * FROM eval_datasets WHERE tenant_id=%s "
                    "ORDER BY created_at DESC, id DESC",
                    (identity.tenant_id,),
                )
                return [_dataset_item(dict(row)) for row in cur.fetchall()]

    def tombstone_dataset(
        self, identity: ProductIdentity, *, dataset_id: str, reason: str
    ) -> dict[str, Any]:
        scope = _scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_admin(cur, identity)
                cur.execute(
                    "UPDATE eval_datasets SET tombstoned_at=now(), tombstone_reason=%s "
                    "WHERE tenant_id=%s AND id=%s AND tombstoned_at IS NULL RETURNING *",
                    (reason, identity.tenant_id, dataset_id),
                )
                row = cur.fetchone()
                if row is None:
                    cur.execute(
                        "SELECT 1 FROM eval_datasets WHERE tenant_id=%s AND id=%s",
                        (identity.tenant_id, dataset_id),
                    )
                    if cur.fetchone() is None:
                        raise EvalPromotionNotFound("eval dataset does not exist")
                    raise EvalPromotionConflict("eval dataset is already tombstoned")
                return _dataset_item(dict(row))

    def record_runtime_feedback(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        source_run_id: str,
        trace_id: str,
        kind: Literal["accepted", "rejected", "corrected", "overridden", "rule_blocked"],
        feedback_source: Literal["explicit", "indirect", "rule"],
        feedback_key: str,
        evidence_ref: str,
        idempotency_key: str,
    ) -> tuple[dict[str, Any], bool]:
        evidence_ref = _opaque_ref(evidence_ref, "evidence_ref")
        scope = _scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store_member(cur, identity, store_id)
                cur.execute(
                    "SELECT runs.capability, CASE WHEN assignments.assignment='candidate' "
                    "THEN assignments.selected_variant->>'variant_ref' END AS candidate_version "
                    "FROM graph_runs AS runs LEFT JOIN runtime_canary_assignments AS assignments "
                    "ON assignments.tenant_id=runs.tenant_id "
                    "AND assignments.run_id=runs.run_id "
                    "WHERE runs.tenant_id=%s AND runs.run_id=%s AND runs.store_id=%s "
                    "AND runs.runtime_identity->>'trace_id'=%s FOR SHARE OF runs",
                    (identity.tenant_id, source_run_id, store_id, trace_id),
                )
                run = cur.fetchone()
                if run is None:
                    raise EvalPromotionNotFound("feedback source run does not exist")
                event_digest = _canonical_digest(
                    {
                        "tenant_id": identity.tenant_id,
                        "store_id": store_id,
                        "source_run_id": source_run_id,
                        "trace_id": trace_id,
                        "capability": run["capability"],
                        "candidate_version": run["candidate_version"],
                        "kind": kind,
                        "feedback_source": feedback_source,
                        "feedback_key": feedback_key,
                        "evidence_ref": evidence_ref,
                        "actor_id": identity.actor_id,
                        "actor_role": identity.role,
                    }
                )
                cur.execute(
                    "INSERT INTO runtime_feedback_events("
                    "id,tenant_id,store_id,source_run_id,trace_id,capability,"
                    "candidate_version,kind,feedback_source,feedback_key,evidence_ref,"
                    "actor_id,actor_role,event_digest,idempotency_key,occurred_at) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,"
                    "clock_timestamp()) "
                    "ON CONFLICT (tenant_id,idempotency_key) DO NOTHING RETURNING *",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        store_id,
                        source_run_id,
                        trace_id,
                        run["capability"],
                        run["candidate_version"],
                        kind,
                        feedback_source,
                        feedback_key,
                        evidence_ref,
                        identity.actor_id,
                        identity.role,
                        event_digest,
                        idempotency_key,
                    ),
                )
                row = cur.fetchone()
                created = row is not None
                if row is None:
                    cur.execute(
                        "SELECT * FROM runtime_feedback_events "
                        "WHERE tenant_id=%s AND idempotency_key=%s",
                        (identity.tenant_id, idempotency_key),
                    )
                    row = cur.fetchone()
                    assert row is not None
                    if row["event_digest"] != event_digest:
                        raise EvalPromotionConflict(
                            "feedback idempotency key was reused with different evidence"
                        )
                return _feedback_item(dict(row)), created

    def register_model_version(
        self,
        identity: ProductIdentity,
        *,
        capability: str,
        version: str,
        model_name: str,
        status: Literal["candidate", "known_good"],
        bundle: VersionBundle,
    ) -> dict[str, Any]:
        """Register only immutable candidate/rollback artifacts, never active traffic."""

        capability = _capability_slug(capability)
        scope = _scope(identity)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    self._require_admin(cur, identity)
                    self._require_artifact(
                        capability=capability,
                        artifact_ref=version,
                        model_name=model_name,
                        bundle=bundle,
                    )
                    if status == "known_good":
                        # A new rollback target becomes the sole live known-good target;
                        # historic known-good rows remain for evidence but receive no traffic.
                        cur.execute(
                            "UPDATE model_versions SET traffic_percent=0 "
                            "WHERE tenant_id=%s AND capability=%s AND status='known_good'",
                            (identity.tenant_id, capability),
                        )
                    traffic_percent = 100 if status == "known_good" else 0
                    cur.execute(
                        "INSERT INTO model_versions("
                        "id, tenant_id, capability, version, model_name, status, "
                        "traffic_percent, version_bundle) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
                        (
                            str(uuid4()),
                            identity.tenant_id,
                            capability,
                            version,
                            model_name,
                            status,
                            traffic_percent,
                            Jsonb(asdict(bundle)),
                        ),
                    )
                    row = cur.fetchone()
                    assert row is not None
                    return _version_item(dict(row))
        except UniqueViolation as exc:
            raise EvalPromotionConflict("model version already exists or canary is active") from exc

    def list_model_versions(self, identity: ProductIdentity) -> list[dict[str, Any]]:
        scope = _scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_admin(cur, identity)
                cur.execute(
                    "SELECT * FROM model_versions WHERE tenant_id=%s "
                    "ORDER BY capability, created_at, id",
                    (identity.tenant_id,),
                )
                return [_version_item(dict(row)) for row in cur.fetchall()]

    def enqueue_eval_run(
        self,
        identity: ProductIdentity,
        *,
        dataset_id: str,
        candidate_version: str,
        idempotency_key: str,
    ) -> dict[str, Any]:
        scope = _scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_admin(cur, identity)
                if not self._golden_runner_available:
                    # 인가 다음에 거절한다 - 관리자가 아니면 실행기 상태를 알려 주지 않는다.
                    raise EvalRunnerUnavailable("no golden evaluation runner is configured")
                cur.execute(
                    "SELECT * FROM eval_datasets WHERE tenant_id=%s AND id=%s FOR SHARE",
                    (identity.tenant_id, dataset_id),
                )
                dataset = cur.fetchone()
                if dataset is None:
                    raise EvalPromotionNotFound("eval dataset does not exist")
                if dataset["tombstoned_at"] is not None or not dataset["redacted"]:
                    raise InvalidValue("golden eval requires an active redacted dataset")
                version = self._find_version(
                    cur, identity, dataset["capability"], candidate_version
                )
                if version["status"] != "candidate":
                    raise InvalidValue("golden eval requires a registered candidate version")
                self._require_artifact(
                    capability=str(dataset["capability"]),
                    artifact_ref=candidate_version,
                    model_name=str(version["model_name"]),
                    bundle=_bundle_from_json(version["version_bundle"]),
                )
                cur.execute(
                    "SELECT count(*) AS count, count(s.golden_case_id) AS scoped "
                    "FROM eval_golden_cases AS c LEFT JOIN eval_golden_case_scopes AS s "
                    "ON s.tenant_id=c.tenant_id AND s.golden_case_id=c.id "
                    "WHERE c.tenant_id=%s AND c.dataset_id=%s",
                    (identity.tenant_id, dataset_id),
                )
                count = cur.fetchone()
                if count is None or int(count["count"]) == 0:
                    raise InvalidValue("golden dataset has no server-curated cases")
                if int(count["count"]) != int(count["scoped"]):
                    raise InvalidValue("golden dataset contains a legacy unscoped case")
                if int(count["count"]) > self._eval_jobs.max_cases:
                    raise InvalidValue("golden dataset exceeds the bounded case limit")
                try:
                    return self._eval_jobs.enqueue_from_cursor(
                        cur,
                        tenant_id=identity.tenant_id,
                        dataset_id=dataset_id,
                        capability=str(dataset["capability"]),
                        candidate_version=candidate_version,
                        idempotency_key=idempotency_key,
                        requested_by=identity.actor_id,
                    )
                except GoldenEvalIdempotencyConflict as exc:
                    raise EvalPromotionConflict(str(exc)) from exc
                except ValueError as exc:
                    raise InvalidValue(str(exc)) from exc

    def get_eval_job(self, identity: ProductIdentity, *, job_id: str) -> dict[str, Any]:
        scope = _scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_admin(cur, identity)
                cur.execute(
                    "SELECT * FROM golden_eval_jobs WHERE tenant_id=%s AND job_id=%s",
                    (identity.tenant_id, job_id),
                )
                row = cur.fetchone()
                if row is None:
                    raise EvalPromotionNotFound("golden eval job does not exist")
                return golden_eval_job_item(row)

    def create_experiment(
        self,
        identity: ProductIdentity,
        *,
        dataset_id: str,
        baseline_version: str,
        candidate_version: str,
        eligible_population_ref: str,
        observation_started_at: datetime,
        observation_ended_at: datetime,
        thresholds: ExperimentThresholds,
        rollback_criterion: str,
        architecture_reviewer: str,
    ) -> dict[str, Any]:
        """Freeze holdout, evaluator, effect, safety, cost, and p95 before rollout."""

        with self._connect() as conn, conn.transaction():
            _scope(identity).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_admin(cur, identity)
                cur.execute(
                    "SELECT capability FROM eval_datasets WHERE tenant_id=%s AND id=%s FOR SHARE",
                    (identity.tenant_id, dataset_id),
                )
                dataset = cur.fetchone()
                if dataset is None:
                    raise EvalPromotionNotFound("eval dataset does not exist")
                capability = str(dataset["capability"])
                baseline = self._find_version(cur, identity, capability, baseline_version)
                candidate = self._find_version(cur, identity, capability, candidate_version)
                if baseline["status"] != "known_good" or candidate["status"] != "candidate":
                    raise InvalidValue("experiment requires known-good and candidate versions")
                self._require_artifact(
                    capability=capability,
                    artifact_ref=baseline_version,
                    model_name=str(baseline["model_name"]),
                    bundle=_bundle_from_json(baseline["version_bundle"]),
                )
                self._require_artifact(
                    capability=capability,
                    artifact_ref=candidate_version,
                    model_name=str(candidate["model_name"]),
                    bundle=_bundle_from_json(candidate["version_bundle"]),
                )
                return register_experiment(
                    cur,
                    tenant_id=identity.tenant_id,
                    capability=capability,
                    dataset_id=dataset_id,
                    evaluator_version=self._eval_jobs.evaluator_version,
                    baseline_version=baseline_version,
                    candidate_version=candidate_version,
                    eligible_population_ref=eligible_population_ref,
                    observation_started_at=observation_started_at,
                    observation_ended_at=observation_ended_at,
                    thresholds=thresholds,
                    rollback_criterion=rollback_criterion,
                    decision_owner=identity.actor_id,
                    architecture_reviewer=architecture_reviewer,
                )

    def evaluate_experiment(
        self,
        identity: ProductIdentity,
        *,
        experiment_id: str,
        baseline_eval_run_id: str,
        candidate_eval_run_id: str,
    ) -> dict[str, Any]:
        """Derive experiment evidence; callers cannot submit scores or pass flags."""

        with self._connect() as conn, conn.transaction():
            _scope(identity).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_admin(cur, identity)
                return evaluate_experiment(
                    cur,
                    tenant_id=identity.tenant_id,
                    experiment_id=experiment_id,
                    baseline_eval_run_id=baseline_eval_run_id,
                    candidate_eval_run_id=candidate_eval_run_id,
                )

    def review_experiment(
        self,
        identity: ProductIdentity,
        *,
        experiment_id: str,
        decision: Literal["approved", "rejected"],
        rationale: str,
    ) -> dict[str, Any]:
        """Record the intended architecture review from the authenticated actor."""

        with self._connect() as conn, conn.transaction():
            _scope(identity).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_admin(cur, identity)
                return review_experiment(
                    cur,
                    tenant_id=identity.tenant_id,
                    experiment_id=experiment_id,
                    reviewer_id=identity.actor_id,
                    decision=decision,
                    rationale=rationale,
                )

    def curate_golden_case(
        self,
        identity: ProductIdentity,
        *,
        dataset_id: str,
        case_key: str,
        store_id: str,
        expected_output_ref: str,
        required_events: tuple[str, ...],
    ) -> dict[str, Any]:
        """Register one case whose input digest is computed by the active sensor."""

        if self._golden_case_curator is None:
            raise EvalCurationUnavailable("golden case curation is not configured")
        with self._connect() as conn, conn.transaction():
            _scope(identity).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_admin(cur, identity)
        result = self._golden_case_curator.curate(
            tenant_id=identity.tenant_id,
            actor_id=identity.actor_id,
            actor_role=identity.role,
            actor_store_id=identity.store_id,
            dataset_id=dataset_id,
            case_key=case_key,
            store_id=store_id,
            expected_output_ref=expected_output_ref,
            required_events=required_events,
        )
        return asdict(result)

    def propose(
        self,
        identity: ProductIdentity,
        *,
        eval_run_id: str,
        from_level: AutonomyLevel,
        to_level: AutonomyLevel,
        mutability_tier: MutabilityTier,
        known_good_version: str,
        runtime_identity: RuntimeIdentity,
        policy_snapshot: PolicySnapshotRef,
    ) -> tuple[str, dict[str, Any] | None, dict[str, Any]]:
        """Run the pure threshold rule, persisting only a pending eligible proposal."""

        scope = _scope(identity)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    self._require_admin(cur, identity)
                    if runtime_identity.store_id is not None:
                        cur.execute(
                            "SELECT 1 FROM stores WHERE tenant_id=%s AND id=%s FOR SHARE",
                            (identity.tenant_id, runtime_identity.store_id),
                        )
                        if cur.fetchone() is None:
                            raise InvalidValue("runtime store is outside the tenant scope")
                    cur.execute(
                        "SELECT runs.*, datasets.sha256 AS dataset_sha256, "
                        "datasets.tombstoned_at AS dataset_tombstoned_at "
                        "FROM eval_runs AS runs JOIN eval_datasets AS datasets "
                        "ON datasets.tenant_id=runs.tenant_id AND datasets.id=runs.dataset_id "
                        "WHERE runs.tenant_id=%s AND runs.id=%s FOR UPDATE OF runs",
                        (identity.tenant_id, eval_run_id),
                    )
                    run = cur.fetchone()
                    if run is None:
                        raise EvalPromotionNotFound("eval run does not exist")
                    run = dict(run)
                    if run["dataset_tombstoned_at"] is not None:
                        raise InvalidValue("tombstoned eval dataset cannot be promoted")
                    candidate = self._find_version(
                        cur, identity, run["capability"], run["candidate_version"], lock=True
                    )
                    known_good = self._find_version(
                        cur, identity, run["capability"], known_good_version, lock=True
                    )
                    if candidate["status"] != "candidate" or known_good["status"] != "known_good":
                        raise EvalVersionUnavailable(
                            "candidate or known-good version is unavailable"
                        )
                    candidate_bundle = _bundle_from_json(candidate["version_bundle"])
                    known_good_bundle = _bundle_from_json(known_good["version_bundle"])
                    self._require_artifact(
                        capability=str(run["capability"]),
                        artifact_ref=str(run["candidate_version"]),
                        model_name=str(candidate["model_name"]),
                        bundle=candidate_bundle,
                    )
                    self._require_artifact(
                        capability=str(run["capability"]),
                        artifact_ref=known_good_version,
                        model_name=str(known_good["model_name"]),
                        bundle=known_good_bundle,
                    )
                    if any(
                        getattr(runtime_identity, field) != getattr(candidate_bundle, field)
                        for field in _BUNDLE_FIELDS
                    ):
                        raise InvalidValue(
                            "runtime identity must use the evaluated candidate bundle"
                        )
                    if runtime_identity.model_name != candidate["model_name"]:
                        raise InvalidValue(
                            "runtime identity must use the evaluated candidate model"
                        )
                    if (
                        policy_snapshot.policy_version != candidate_bundle.policy_version
                        or policy_snapshot.tool_registry_version
                        != candidate_bundle.tool_registry_version
                        or policy_snapshot.model_policy_version
                        != candidate_bundle.model_policy_version
                    ):
                        raise InvalidValue(
                            "policy snapshot must match the evaluated candidate bundle"
                        )
                    decision = propose_promotion(
                        tenant_id=identity.tenant_id,
                        capability=run["capability"],
                        from_level=from_level,
                        to_level=to_level,
                        mutability_tier=mutability_tier,
                        metrics=_metrics_from_json(run["promotion_metrics"]),
                        dataset_ref=(f"eval-dataset:{run['dataset_id']}:{run['dataset_sha256']}"),
                        evaluator_version=run["evaluator_version"],
                        candidate_versions=candidate_bundle,
                        known_good_versions=known_good_bundle,
                        identity=runtime_identity,
                        policy_snapshot_ref=policy_snapshot,
                    )
                    evidence = {
                        "eligible": decision.eligible,
                        "reason": decision.reason,
                        "wilson_lower_bound": decision.wilson_lower_bound,
                    }
                    if not decision.eligible or decision.proposal is None:
                        return "not_eligible", None, evidence
                    assert_server_generated_promotion(
                        cur,
                        tenant_id=identity.tenant_id,
                        eval_run_id=eval_run_id,
                    )
                    experiment_evidence_ref = require_passing_experiment(
                        cur,
                        tenant_id=identity.tenant_id,
                        candidate_eval_run_id=eval_run_id,
                        baseline_version=known_good_version,
                    )
                    proposal = decision.proposal
                    cur.execute(
                        "INSERT INTO promotion_proposals("
                        "id, tenant_id, capability, eval_run_id, proposal_key, from_level, "
                        "to_level, mutability_tier, candidate_version, known_good_version, "
                        "candidate_bundle, known_good_bundle, runtime_identity, policy_snapshot, "
                        "proposed_by, experiment_evidence_ref) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
                        (
                            str(uuid4()),
                            identity.tenant_id,
                            proposal.capability,
                            eval_run_id,
                            proposal.proposal_id,
                            proposal.from_level.value,
                            proposal.to_level.value,
                            proposal.mutability_tier.value,
                            run["candidate_version"],
                            known_good_version,
                            Jsonb(asdict(candidate_bundle)),
                            Jsonb(asdict(known_good_bundle)),
                            Jsonb(asdict(runtime_identity)),
                            Jsonb(asdict(policy_snapshot)),
                            identity.actor_id,
                            experiment_evidence_ref,
                        ),
                    )
                    row = cur.fetchone()
                    assert row is not None
                    return "pending", _proposal_item(dict(row)), evidence
        except UniqueViolation as exc:
            raise EvalPromotionConflict("an equivalent promotion proposal already exists") from exc

    def list_proposals(
        self,
        identity: ProductIdentity,
        *,
        status: Literal["pending", "approved", "rejected"] | None,
    ) -> list[dict[str, Any]]:
        scope = _scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_admin(cur, identity)
                if status is None:
                    cur.execute(
                        "SELECT * FROM promotion_proposals WHERE tenant_id=%s "
                        "ORDER BY created_at DESC, id DESC",
                        (identity.tenant_id,),
                    )
                else:
                    cur.execute(
                        "SELECT * FROM promotion_proposals WHERE tenant_id=%s AND status=%s "
                        "ORDER BY created_at DESC, id DESC",
                        (identity.tenant_id, status),
                    )
                return [_proposal_item(dict(row)) for row in cur.fetchall()]

    @staticmethod
    def _proposal_from_row(row: dict[str, Any]) -> PromotionProposal:
        return PromotionProposal(
            proposal_id=row["proposal_key"],
            tenant_id=str(row["tenant_id"]),
            capability=row["capability"],
            from_level=AutonomyLevel(row["from_level"]),
            to_level=AutonomyLevel(row["to_level"]),
            mutability_tier=MutabilityTier(row["mutability_tier"]),
            dataset_ref=f"eval-dataset:{row['dataset_id']}:{row['dataset_sha256']}",
            evaluator_version=row["evaluator_version"],
            candidate_versions=_bundle_from_json(row["candidate_bundle"]),
            known_good_versions=_bundle_from_json(row["known_good_bundle"]),
            identity=_runtime_from_json(row["runtime_identity"]),
            policy_snapshot_ref=_policy_from_json(row["policy_snapshot"]),
            status=row["status"],
            audit_ref=row["audit_ref"],
        )

    def decide(
        self,
        identity: ProductIdentity,
        *,
        proposal_id: str,
        decision: Literal["approve", "reject"],
        reason: str,
    ) -> dict[str, Any]:
        scope = _scope(identity)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    self._require_admin(cur, identity)
                    cur.execute(
                        "SELECT proposals.*, runs.dataset_id, runs.evaluator_version, "
                        "datasets.sha256 AS dataset_sha256, "
                        "datasets.tombstoned_at AS dataset_tombstoned_at "
                        "FROM promotion_proposals AS proposals "
                        "JOIN eval_runs AS runs ON runs.tenant_id=proposals.tenant_id "
                        "AND runs.id=proposals.eval_run_id "
                        "JOIN eval_datasets AS datasets ON datasets.tenant_id=runs.tenant_id "
                        "AND datasets.id=runs.dataset_id "
                        "WHERE proposals.tenant_id=%s AND proposals.id=%s FOR UPDATE OF proposals",
                        (identity.tenant_id, proposal_id),
                    )
                    source = cur.fetchone()
                    if source is None:
                        raise EvalPromotionNotFound("promotion proposal does not exist")
                    row = dict(source)
                    if row["status"] != "pending":
                        raise EvalPromotionConflict("promotion proposal is no longer pending")
                    if identity.actor_id == row["proposed_by"]:
                        raise InvalidValue("promotion maker and checker must differ")
                    if row["dataset_tombstoned_at"] is not None:
                        raise InvalidValue("tombstoned eval dataset cannot be approved")
                    proposal = self._proposal_from_row(row)
                    candidate = self._find_version(
                        cur,
                        identity,
                        proposal.capability,
                        row["candidate_version"],
                        lock=True,
                    )
                    known_good = self._find_version(
                        cur,
                        identity,
                        proposal.capability,
                        row["known_good_version"],
                        lock=True,
                    )
                    if decision == "reject":
                        audit_id = str(uuid4())
                        audit_ref = f"promotion-decision:{audit_id}"
                        cur.execute(
                            "INSERT INTO promotion_decisions("
                            "id, tenant_id, capability, candidate_version, eval_run_id, "
                            "approver_id, decision, reason, evidence) "
                            "VALUES (%s,%s,%s,%s,%s,%s,'rejected',%s,%s)",
                            (
                                audit_id,
                                identity.tenant_id,
                                proposal.capability,
                                row["candidate_version"],
                                row["eval_run_id"],
                                identity.actor_id,
                                reason,
                                Jsonb({"proposal_key": proposal.proposal_id}),
                            ),
                        )
                        cur.execute(
                            "UPDATE promotion_proposals SET status='rejected', decided_by=%s, "
                            "audit_ref=%s, decided_at=now() "
                            "WHERE tenant_id=%s AND id=%s AND status='pending' RETURNING *",
                            (identity.actor_id, audit_ref, identity.tenant_id, proposal_id),
                        )
                        updated = cur.fetchone()
                        if updated is None:
                            raise EvalPromotionConflict("promotion decision lost its CAS race")
                        return _proposal_item(dict(updated))

                    candidate_bundle = _bundle_from_json(candidate["version_bundle"])
                    known_good_bundle = _bundle_from_json(known_good["version_bundle"])

                    def versions_available(bundle: VersionBundle) -> bool:
                        if bundle == candidate_bundle:
                            return candidate["status"] == "candidate" and self._artifact_available(
                                capability=proposal.capability,
                                artifact_ref=str(row["candidate_version"]),
                                model_name=str(candidate["model_name"]),
                                bundle=bundle,
                            )
                        if bundle == known_good_bundle:
                            return known_good[
                                "status"
                            ] == "known_good" and self._artifact_available(
                                capability=proposal.capability,
                                artifact_ref=str(row["known_good_version"]),
                                model_name=str(known_good["model_name"]),
                                bundle=bundle,
                            )
                        return False

                    def commit(change: Any) -> str:
                        audit_id = str(uuid4())
                        audit_ref = f"promotion-decision:{audit_id}"
                        cur.execute(
                            "UPDATE model_versions SET status='canary', traffic_percent=%s "
                            "WHERE tenant_id=%s AND capability=%s AND version=%s "
                            "AND status='candidate'",
                            (
                                self._initial_canary_percent,
                                identity.tenant_id,
                                change.capability,
                                row["candidate_version"],
                            ),
                        )
                        if cur.rowcount != 1:
                            raise EvalPromotionConflict("candidate version changed before approval")
                        cur.execute(
                            "UPDATE model_versions SET traffic_percent=%s "
                            "WHERE tenant_id=%s AND capability=%s AND version=%s "
                            "AND status='known_good'",
                            (
                                100 - self._initial_canary_percent,
                                identity.tenant_id,
                                change.capability,
                                row["known_good_version"],
                            ),
                        )
                        if cur.rowcount != 1:
                            raise EvalPromotionConflict(
                                "known-good version changed before approval"
                            )
                        cur.execute(
                            "INSERT INTO promotion_decisions("
                            "id, tenant_id, capability, candidate_version, eval_run_id, "
                            "approver_id, decision, reason, evidence) "
                            "VALUES (%s,%s,%s,%s,%s,%s,'approved',%s,%s)",
                            (
                                audit_id,
                                identity.tenant_id,
                                change.capability,
                                row["candidate_version"],
                                row["eval_run_id"],
                                identity.actor_id,
                                reason,
                                Jsonb(
                                    {
                                        "proposal_key": proposal.proposal_id,
                                        "from_level": change.from_level.value,
                                        "to_level": change.to_level.value,
                                        "dataset_ref": change.dataset_ref,
                                        "evaluator_version": change.evaluator_version,
                                    }
                                ),
                            ),
                        )
                        return audit_ref

                    approved = approve_promotion(
                        tenant_id=identity.tenant_id,
                        actor=Phase2Actor(
                            actor_id=identity.actor_id,
                            role=Role.TENANT,
                            tenant_id=identity.tenant_id,
                        ),
                        proposal=proposal,
                        versions_available=versions_available,
                        commit=commit,
                    )
                    if not approved.applied:
                        raise EvalVersionUnavailable("version_unavailable")
                    cur.execute(
                        "UPDATE promotion_proposals SET status='approved', decided_by=%s, "
                        "audit_ref=%s, decided_at=now() "
                        "WHERE tenant_id=%s AND id=%s AND status='pending' RETURNING *",
                        (
                            identity.actor_id,
                            approved.proposal.audit_ref,
                            identity.tenant_id,
                            proposal_id,
                        ),
                    )
                    updated = cur.fetchone()
                    if updated is None:
                        raise EvalPromotionConflict("promotion decision lost its CAS race")
                    return _proposal_item(dict(updated))
        except UniqueViolation as exc:
            raise EvalPromotionConflict("another canary is already active") from exc

    def evaluate_canary(
        self,
        identity: ProductIdentity,
        *,
        proposal_id: str,
        evidence_ref: str,
    ) -> dict[str, Any]:
        """Public tenant-admin trigger; evidence and policy remain server-derived."""

        return self._evaluate_canary(
            identity,
            proposal_id=proposal_id,
            evidence_ref=evidence_ref,
            require_admin=True,
        )

    def evaluate_canary_system(
        self,
        *,
        tenant_id: str,
        proposal_id: str,
        evidence_ref: str,
        actor_id: str = "system:runtime-canary",
    ) -> dict[str, Any]:
        """Internal reconciler boundary with a distinct, auditable system actor."""

        if not tenant_id.strip() or not actor_id.strip():
            raise InvalidValue("system canary tenant and actor are required")
        return self._evaluate_canary(
            ProductIdentity(tenant_id=tenant_id, actor_id=actor_id, role="owner"),
            proposal_id=proposal_id,
            evidence_ref=evidence_ref,
            require_admin=False,
        )

    def _evaluate_canary(
        self,
        identity: ProductIdentity,
        *,
        proposal_id: str,
        evidence_ref: str,
        require_admin: bool,
    ) -> dict[str, Any]:
        """Apply exactly-once server evidence to an approved, pinned proposal."""

        scope = _scope(identity)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    if require_admin:
                        self._require_admin(cur, identity)
                    cur.execute(
                        "SELECT proposals.*, runs.dataset_id, runs.evaluator_version, "
                        "datasets.sha256 AS dataset_sha256, "
                        "datasets.tombstoned_at AS dataset_tombstoned_at "
                        "FROM promotion_proposals AS proposals "
                        "JOIN eval_runs AS runs ON runs.tenant_id=proposals.tenant_id "
                        "AND runs.id=proposals.eval_run_id "
                        "JOIN eval_datasets AS datasets ON datasets.tenant_id=runs.tenant_id "
                        "AND datasets.id=runs.dataset_id "
                        "WHERE proposals.tenant_id=%s AND proposals.id=%s FOR UPDATE OF proposals",
                        (identity.tenant_id, proposal_id),
                    )
                    source = cur.fetchone()
                    if source is None:
                        raise EvalPromotionNotFound("promotion proposal does not exist")
                    row = dict(source)
                    if row["status"] != "approved":
                        raise EvalPromotionConflict(
                            "canary requires an approved promotion proposal"
                        )
                    if row["dataset_tombstoned_at"] is not None:
                        raise InvalidValue("tombstoned eval dataset cannot enter canary")
                    proposal = self._proposal_from_row(row)
                    candidate = self._find_version(
                        cur,
                        identity,
                        proposal.capability,
                        row["candidate_version"],
                        lock=True,
                    )
                    known_good = self._find_version(
                        cur,
                        identity,
                        proposal.capability,
                        row["known_good_version"],
                        lock=True,
                    )
                    if candidate["status"] != "canary":
                        raise EvalPromotionConflict("candidate is not in an active canary stage")
                    if known_good["status"] != "known_good":
                        raise EvalVersionUnavailable("known-good rollback target is unavailable")
                    candidate_bundle = _bundle_from_json(candidate["version_bundle"])
                    known_good_bundle = _bundle_from_json(known_good["version_bundle"])
                    cur.execute(
                        "SELECT * FROM runtime_canary_evidence WHERE tenant_id=%s "
                        "AND capability=%s AND candidate_version=%s AND evidence_ref=%s",
                        (
                            identity.tenant_id,
                            proposal.capability,
                            row["candidate_version"],
                            evidence_ref,
                        ),
                    )
                    evidence_row = cur.fetchone()
                    if evidence_row is None:
                        raise InvalidValue("canary requires server-generated runtime evidence")
                    if int(evidence_row["rollout_percent"]) != int(candidate["traffic_percent"]):
                        raise InvalidValue("canary evidence is stale for the current rollout")
                    cur.execute(
                        "SELECT 1 FROM runtime_canary_evidence_consumptions "
                        "WHERE tenant_id=%s AND evidence_ref=%s",
                        (identity.tenant_id, evidence_ref),
                    )
                    if cur.fetchone() is not None:
                        raise EvalPromotionConflict("canary evidence was already consumed")
                    metrics = CanaryMetrics(
                        samples=int(evidence_row["samples"]),
                        successes=int(evidence_row["successes"]),
                        errors=int(evidence_row["errors"]),
                        average_cost_krw=int(evidence_row["average_cost_krw"]),
                    )
                    policy = CanaryPolicy(
                        min_samples=int(evidence_row["min_samples"]),
                        min_success_rate=float(evidence_row["min_success_rate"]),
                        max_error_rate=float(evidence_row["max_error_rate"]),
                        max_average_cost_krw=int(evidence_row["max_average_cost_krw"]),
                        rollout_step_percent=int(evidence_row["rollout_step_percent"]),
                    )
                    deployment = CanaryDeployment(
                        tenant_id=identity.tenant_id,
                        capability=proposal.capability,
                        candidate_versions=candidate_bundle,
                        known_good_versions=known_good_bundle,
                        rollout_percent=int(candidate["traffic_percent"]),
                    )

                    def versions_available(bundle: VersionBundle) -> bool:
                        if bundle == candidate_bundle:
                            return candidate["status"] in {
                                "canary",
                                "active",
                            } and self._artifact_available(
                                capability=proposal.capability,
                                artifact_ref=str(row["candidate_version"]),
                                model_name=str(candidate["model_name"]),
                                bundle=bundle,
                            )
                        if bundle == known_good_bundle:
                            return known_good[
                                "status"
                            ] == "known_good" and self._artifact_available(
                                capability=proposal.capability,
                                artifact_ref=str(row["known_good_version"]),
                                model_name=str(known_good["model_name"]),
                                bundle=bundle,
                            )
                        return False

                    def apply_versions(_: VersionBundle, action: str) -> str:
                        audit_id = str(uuid4())
                        audit_ref = f"promotion-decision:{audit_id}"
                        cur.execute(
                            "INSERT INTO promotion_decisions("
                            "id, tenant_id, capability, candidate_version, eval_run_id, "
                            "approver_id, "
                            "decision, reason, evidence) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                            (
                                audit_id,
                                identity.tenant_id,
                                proposal.capability,
                                row["candidate_version"],
                                row["eval_run_id"],
                                identity.actor_id,
                                "rollback" if action == "rollback" else "approved",
                                f"canary_{action}",
                                Jsonb(
                                    {
                                        "proposal_key": proposal.proposal_id,
                                        "action": action,
                                        "canary_evidence_ref": evidence_ref,
                                        "rollout_before": int(candidate["traffic_percent"]),
                                        "metrics": asdict(metrics),
                                        "policy": asdict(policy),
                                    }
                                ),
                            ),
                        )
                        return audit_ref

                    outcome = evaluate_canary(
                        tenant_id=identity.tenant_id,
                        deployment=deployment,
                        metrics=metrics,
                        policy=policy,
                        versions_available=versions_available,
                        apply_versions=apply_versions,
                    )
                    if outcome.action == "version_unavailable":
                        raise EvalVersionUnavailable("version_unavailable")
                    if outcome.action == "promote":
                        if outcome.rollout_percent == 100:
                            # Full rollout closes the generation: the candidate becomes
                            # the sole routable known-good and the prior rollback target
                            # is retained as an immutable rolled-back artifact.
                            cur.execute(
                                "UPDATE model_versions SET status='rolled_back', "
                                "traffic_percent=0 WHERE tenant_id=%s AND capability=%s "
                                "AND version=%s AND status='known_good'",
                                (
                                    identity.tenant_id,
                                    proposal.capability,
                                    row["known_good_version"],
                                ),
                            )
                            if cur.rowcount != 1:
                                raise EvalPromotionConflict(
                                    "known-good version changed during full promotion"
                                )
                            cur.execute(
                                "UPDATE model_versions SET status='known_good', "
                                "traffic_percent=100 WHERE tenant_id=%s AND capability=%s "
                                "AND version=%s AND status='canary'",
                                (
                                    identity.tenant_id,
                                    proposal.capability,
                                    row["candidate_version"],
                                ),
                            )
                            if cur.rowcount != 1:
                                raise EvalPromotionConflict(
                                    "candidate version changed during full promotion"
                                )
                            cur.execute(
                                "INSERT INTO autonomy_state(tenant_id, capability, level) "
                                "VALUES (%s,%s,%s) ON CONFLICT (tenant_id, capability) "
                                "DO UPDATE SET level=EXCLUDED.level",
                                (
                                    identity.tenant_id,
                                    proposal.capability,
                                    _level_value(proposal.to_level),
                                ),
                            )
                        else:
                            cur.execute(
                                "UPDATE model_versions SET status='canary', traffic_percent=%s "
                                "WHERE tenant_id=%s AND capability=%s AND version=%s "
                                "AND status='canary'",
                                (
                                    outcome.rollout_percent,
                                    identity.tenant_id,
                                    proposal.capability,
                                    row["candidate_version"],
                                ),
                            )
                            if cur.rowcount != 1:
                                raise EvalPromotionConflict(
                                    "candidate version changed during canary promotion"
                                )
                            cur.execute(
                                "UPDATE model_versions SET traffic_percent=%s "
                                "WHERE tenant_id=%s AND capability=%s AND version=%s "
                                "AND status='known_good'",
                                (
                                    100 - outcome.rollout_percent,
                                    identity.tenant_id,
                                    proposal.capability,
                                    row["known_good_version"],
                                ),
                            )
                            if cur.rowcount != 1:
                                raise EvalPromotionConflict(
                                    "known-good version changed during canary promotion"
                                )
                    elif outcome.action == "rollback":
                        cur.execute(
                            "UPDATE model_versions SET status='rolled_back', traffic_percent=0 "
                            "WHERE tenant_id=%s AND capability=%s AND version=%s",
                            (identity.tenant_id, proposal.capability, row["candidate_version"]),
                        )
                        cur.execute(
                            "UPDATE model_versions SET status='known_good', traffic_percent=100 "
                            "WHERE tenant_id=%s AND capability=%s AND version=%s",
                            (identity.tenant_id, proposal.capability, row["known_good_version"]),
                        )
                        cur.execute(
                            "INSERT INTO autonomy_state(tenant_id, capability, level) "
                            "VALUES (%s,%s,%s) ON CONFLICT (tenant_id, capability) "
                            "DO UPDATE SET level=EXCLUDED.level",
                            (
                                identity.tenant_id,
                                proposal.capability,
                                _level_value(proposal.from_level),
                            ),
                        )
                    cur.execute(
                        "INSERT INTO runtime_canary_evidence_consumptions("
                        "id,tenant_id,evidence_ref,proposal_id,actor_id,action,"
                        "rollout_before,rollout_after) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                        (
                            str(uuid4()),
                            identity.tenant_id,
                            evidence_ref,
                            row["id"],
                            identity.actor_id,
                            outcome.action,
                            int(candidate["traffic_percent"]),
                            outcome.rollout_percent,
                        ),
                    )
                    return {
                        "status": outcome.action,
                        "rollout_percent": outcome.rollout_percent,
                        "audit_ref": outcome.audit_ref,
                        "version": asdict(outcome.version),
                    }
        except UniqueViolation as exc:
            raise EvalPromotionConflict("another canary is already active") from exc


class _ApiBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class _CapabilityBody(_ApiBody):
    capability: str = Field(min_length=1, max_length=32)

    @field_validator("capability")
    @classmethod
    def canonical_capability(cls, value: str) -> str:
        return _capability_slug(value)


class VersionBundleBody(_ApiBody):
    graph_version: str = Field(alias="graphVersion", min_length=1, max_length=200)
    executable_digest: str = Field(alias="executableDigest", pattern=r"^sha256:[0-9a-f]{64}$")
    prompt_version: str = Field(alias="promptVersion", min_length=1, max_length=200)
    agent_version: str = Field(alias="agentVersion", min_length=1, max_length=200)
    tool_registry_version: str = Field(alias="toolRegistryVersion", min_length=1, max_length=200)
    model_policy_version: str = Field(alias="modelPolicyVersion", min_length=1, max_length=200)
    policy_version: str = Field(alias="policyVersion", min_length=1, max_length=200)
    okf_commit_sha: str = Field(alias="okfCommitSha", min_length=1, max_length=200)
    ruleset_version: str = Field(alias="rulesetVersion", min_length=1, max_length=200)

    def to_domain(self) -> VersionBundle:
        return VersionBundle(**self.model_dump())


class ModelVersionBody(_CapabilityBody):
    version: str = Field(min_length=1, max_length=200)
    model_name: str = Field(alias="modelName", min_length=1, max_length=200)
    status: Literal["candidate", "known_good"]
    bundle: VersionBundleBody


class AttestationCandidateBody(_ApiBody):
    trace_id: str = Field(alias="traceId", min_length=1, max_length=300)
    inputs_ref: str = Field(alias="inputsRef", min_length=3, max_length=500)
    expected_ref: str = Field(alias="expectedRef", min_length=3, max_length=500)


class EvalAttestationBody(_CapabilityBody):
    candidates: list[AttestationCandidateBody] = Field(min_length=1, max_length=10_000)
    snapshot_sha256: str = Field(alias="snapshotSha256", pattern=r"^[0-9a-f]{64}$")
    evidence_ref: str = Field(alias="evidenceRef", min_length=3, max_length=500)
    evidence_digest: str = Field(alias="evidenceDigest", pattern=r"^[0-9a-f]{64}$")
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=240)


class EvalDatasetBody(_CapabilityBody):
    tag: str = Field(min_length=1, max_length=200)
    as_of: datetime = Field(alias="asOf")
    snapshot_base64: str = Field(alias="snapshotBase64", min_length=4, max_length=1_400_000)
    attestation_ref: UUID = Field(alias="attestationRef")

    def snapshot_bytes(self) -> bytes:
        try:
            value = base64.b64decode(self.snapshot_base64.encode("ascii"), validate=True)
        except (UnicodeEncodeError, binascii.Error) as exc:
            raise InvalidValue("snapshotBase64 must be valid base64") from exc
        if not value:
            raise InvalidValue("redacted eval snapshot bytes are required")
        return value


class RuntimeFeedbackBody(_ApiBody):
    store_id: UUID = Field(alias="storeId")
    source_run_id: UUID = Field(alias="sourceRunId")
    trace_id: str = Field(alias="traceId", min_length=1, max_length=300)
    kind: Literal["accepted", "rejected", "corrected", "overridden", "rule_blocked"]
    feedback_source: Literal["explicit", "indirect", "rule"] = Field(alias="feedbackSource")
    feedback_key: str = Field(alias="feedbackKey", min_length=1, max_length=200)
    evidence_ref: str = Field(alias="evidenceRef", min_length=3, max_length=500)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=240)


class EvalRunBody(_ApiBody):
    dataset_id: UUID = Field(alias="datasetId")
    candidate_version: str = Field(alias="candidateVersion", min_length=1, max_length=200)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=240)


class ExperimentBody(_ApiBody):
    dataset_id: UUID = Field(alias="datasetId")
    baseline_version: str = Field(alias="baselineVersion", min_length=1, max_length=200)
    candidate_version: str = Field(alias="candidateVersion", min_length=1, max_length=200)
    eligible_population_ref: str = Field(
        alias="eligiblePopulationRef", min_length=3, max_length=500
    )
    observation_started_at: datetime = Field(alias="observationStartedAt")
    observation_ended_at: datetime = Field(alias="observationEndedAt")
    min_sample_size: int = Field(alias="minSampleSize", ge=50, le=10_000)
    primary_metric: Literal["trajectory_success_rate"] = Field(alias="primaryMetric")
    minimum_effect: float = Field(alias="minimumEffect", ge=0, le=1)
    max_safety_violations: Literal[0] = Field(alias="maxSafetyViolations")
    max_cost_per_run_krw: int = Field(alias="maxCostPerRunKrw", ge=0)
    max_p95_latency_ms: int = Field(alias="maxP95LatencyMs", gt=0)
    rollback_criterion: str = Field(alias="rollbackCriterion", min_length=1, max_length=500)
    architecture_reviewer: str = Field(alias="architectureReviewer", min_length=1, max_length=200)

    def thresholds(self) -> ExperimentThresholds:
        return ExperimentThresholds(
            min_sample_size=self.min_sample_size,
            minimum_effect=self.minimum_effect,
            max_safety_violations=self.max_safety_violations,
            max_cost_per_run_krw=self.max_cost_per_run_krw,
            max_p95_latency_ms=self.max_p95_latency_ms,
        )


class ExperimentEvaluationBody(_ApiBody):
    baseline_eval_run_id: UUID = Field(alias="baselineEvalRunId")
    candidate_eval_run_id: UUID = Field(alias="candidateEvalRunId")


class ExperimentReviewBody(_ApiBody):
    decision: Literal["approved", "rejected"]
    rationale: str = Field(min_length=1, max_length=1000)


class GoldenCaseBody(_ApiBody):
    case_key: str = Field(alias="caseKey", min_length=1, max_length=240)
    store_id: UUID = Field(alias="storeId")
    expected_output_ref: str = Field(alias="expectedOutputRef", min_length=3, max_length=500)
    required_events: list[str] = Field(alias="requiredEvents", min_length=1, max_length=100)


class RuntimeEvidenceBody(VersionBundleBody):
    store_id: UUID | None = Field(default=None, alias="storeId")
    session_id: str = Field(alias="sessionId", min_length=1, max_length=300)
    thread_id: str = Field(alias="threadId", min_length=1, max_length=300)
    run_id: str = Field(alias="runId", min_length=1, max_length=300)
    trace_id: str = Field(alias="traceId", min_length=1, max_length=300)
    event_id: str = Field(alias="eventId", min_length=1, max_length=300)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=300)
    model_name: str | None = Field(default=None, alias="modelName", max_length=200)

    def to_runtime(self, identity: ProductIdentity) -> RuntimeIdentity:
        return RuntimeIdentity(
            tenant_id=identity.tenant_id,
            store_id=str(self.store_id) if self.store_id is not None else identity.store_id,
            actor_id=identity.actor_id,
            actor_role=identity.role,
            session_id=self.session_id,
            thread_id=self.thread_id,
            run_id=self.run_id,
            trace_id=self.trace_id,
            event_id=self.event_id,
            idempotency_key=self.idempotency_key,
            graph_version=self.graph_version,
            executable_digest=self.executable_digest,
            prompt_version=self.prompt_version,
            agent_version=self.agent_version,
            model_name=self.model_name,
            tool_registry_version=self.tool_registry_version,
            model_policy_version=self.model_policy_version,
            policy_version=self.policy_version,
            okf_commit_sha=self.okf_commit_sha,
            ruleset_version=self.ruleset_version,
            auth_type="on_behalf_of",
            caller_actor_id=identity.actor_id,
        )


class PolicySnapshotBody(_ApiBody):
    snapshot_hash: str = Field(alias="snapshotHash", min_length=1, max_length=200)
    policy_version: str = Field(alias="policyVersion", min_length=1, max_length=200)
    tool_registry_version: str = Field(alias="toolRegistryVersion", min_length=1, max_length=200)
    model_policy_version: str = Field(alias="modelPolicyVersion", min_length=1, max_length=200)
    tool_policy_version: str = Field(alias="toolPolicyVersion", min_length=1, max_length=200)
    budget_policy_version: str = Field(alias="budgetPolicyVersion", min_length=1, max_length=200)
    approval_policy_version: str = Field(
        alias="approvalPolicyVersion", min_length=1, max_length=200
    )
    data_classification_policy_ref: str = Field(
        alias="dataClassificationPolicyRef", min_length=1, max_length=300
    )
    redaction_policy_ref: str = Field(alias="redactionPolicyRef", min_length=1, max_length=300)
    trace_policy_ref: str = Field(alias="tracePolicyRef", min_length=1, max_length=300)
    delegation_policy_ref: str = Field(alias="delegationPolicyRef", min_length=1, max_length=300)
    delegation_policy_version: int = Field(alias="delegationPolicyVersion", ge=1)
    delegation_policy_hash: str = Field(alias="delegationPolicyHash", pattern=r"^[0-9a-f]{64}$")
    compiled_authorization_digest: str = Field(
        alias="compiledAuthorizationDigest", pattern=r"^sha256:[0-9a-f]{64}$"
    )
    revocation_epoch: int = Field(alias="revocationEpoch", ge=0)

    def to_domain(self, identity: ProductIdentity) -> PolicySnapshotRef:
        return PolicySnapshotRef(tenant_id=identity.tenant_id, **self.model_dump())


class PromotionProposalBody(_ApiBody):
    eval_run_id: UUID = Field(alias="evalRunId")
    from_level: Literal["L0", "L1", "L2", "L3", "L4"] = Field(alias="fromLevel")
    to_level: Literal["L0", "L1", "L2", "L3", "L4"] = Field(alias="toLevel")
    mutability_tier: Literal["T0", "T1", "T2", "T3"] = Field(alias="mutabilityTier")
    known_good_version: str = Field(alias="knownGoodVersion", min_length=1, max_length=200)
    runtime: RuntimeEvidenceBody
    policy_snapshot: PolicySnapshotBody = Field(alias="policySnapshot")


class PromotionDecisionBody(_ApiBody):
    decision: Literal["approve", "reject"]
    reason: str = Field(min_length=1, max_length=500)


class CanaryBody(_ApiBody):
    evidence_ref: str = Field(alias="evidenceRef", min_length=3, max_length=300)


class TombstoneBody(_ApiBody):
    reason: str = Field(min_length=1, max_length=500)


def create_eval_promotion_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresEvalPromotionService | None,
) -> APIRouter:
    """Expose only tenant-admin control-plane actions; no raw eval export exists."""

    router = APIRouter(prefix="/v1/evals")

    def _identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request, identity_resolver, _log, "eval identity verification unavailable"
        )

    def _configured() -> PostgresEvalPromotionService:
        if service is None:
            raise HTTPException(status_code=503, detail="eval_promotion_not_configured")
        return service

    def _translate(exc: Exception) -> NoReturn:
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid_eval_input") from exc
        if isinstance(exc, EvalPromotionNotFound):
            raise HTTPException(status_code=404, detail="eval_record_not_found") from exc
        if isinstance(exc, EvalVersionUnavailable):
            raise HTTPException(status_code=409, detail="version_unavailable") from exc
        if isinstance(exc, EvalPromotionConflict):
            raise HTTPException(status_code=409, detail="eval_state_conflict") from exc
        if isinstance(exc, EvalCurationUnavailable):
            raise HTTPException(status_code=503, detail="golden_curation_not_configured") from exc
        if isinstance(exc, EvalRunnerUnavailable):
            raise HTTPException(status_code=409, detail="golden_eval_runner_unavailable") from exc
        raise exc

    @router.post("/model-versions", status_code=201)
    def register_model_version(body: ModelVersionBody, request: Request) -> dict[str, object]:
        try:
            item = _configured().register_model_version(
                _identity(request),
                capability=body.capability,
                version=body.version,
                model_name=body.model_name,
                status=body.status,
                bundle=body.bundle.to_domain(),
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.get("/model-versions")
    def list_model_versions(request: Request) -> dict[str, object]:
        try:
            items = _configured().list_model_versions(_identity(request))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.post("/attestations", status_code=201)
    def create_candidate_attestation(
        body: EvalAttestationBody, request: Request
    ) -> dict[str, object]:
        try:
            item, created = _configured().create_candidate_attestation(
                _identity(request),
                capability=body.capability,
                candidates=tuple(candidate.model_dump() for candidate in body.candidates),
                snapshot_sha256=body.snapshot_sha256,
                evidence_ref=body.evidence_ref,
                evidence_digest=body.evidence_digest,
                idempotency_key=body.idempotency_key,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created" if created else "replayed", "item": item}

    @router.post("/datasets", status_code=201)
    def create_dataset(body: EvalDatasetBody, request: Request) -> dict[str, object]:
        try:
            identity = _identity(request)
            item = _configured().create_dataset(
                identity,
                capability=body.capability,
                tag=body.tag,
                as_of=body.as_of,
                snapshot_bytes=body.snapshot_bytes(),
                attestation_ref=str(body.attestation_ref),
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.get("/datasets")
    def list_datasets(request: Request) -> dict[str, object]:
        try:
            items = _configured().list_datasets(_identity(request))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.post("/feedback-events", status_code=201)
    def record_runtime_feedback(body: RuntimeFeedbackBody, request: Request) -> dict[str, object]:
        try:
            item, created = _configured().record_runtime_feedback(
                _identity(request),
                store_id=str(body.store_id),
                source_run_id=str(body.source_run_id),
                trace_id=body.trace_id,
                kind=body.kind,
                feedback_source=body.feedback_source,
                feedback_key=body.feedback_key,
                evidence_ref=body.evidence_ref,
                idempotency_key=body.idempotency_key,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created" if created else "replayed", "item": item}

    @router.post("/datasets/{dataset_id}/tombstone")
    def tombstone_dataset(
        dataset_id: UUID, body: TombstoneBody, request: Request
    ) -> dict[str, object]:
        try:
            item = _configured().tombstone_dataset(
                _identity(request), dataset_id=str(dataset_id), reason=body.reason
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "tombstoned", "item": item}

    @router.post("/runs", status_code=202)
    def enqueue_eval_run(body: EvalRunBody, request: Request) -> dict[str, object]:
        try:
            item = _configured().enqueue_eval_run(
                _identity(request),
                dataset_id=str(body.dataset_id),
                candidate_version=body.candidate_version,
                idempotency_key=body.idempotency_key,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": item["status"], "item": item}

    @router.post("/datasets/{dataset_id}/cases", status_code=201)
    def curate_golden_case(
        dataset_id: UUID, body: GoldenCaseBody, request: Request
    ) -> dict[str, object]:
        try:
            item = _configured().curate_golden_case(
                _identity(request),
                dataset_id=str(dataset_id),
                case_key=body.case_key,
                store_id=str(body.store_id),
                expected_output_ref=body.expected_output_ref,
                required_events=tuple(body.required_events),
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.get("/runs/{job_id}")
    def get_eval_job(job_id: UUID, request: Request) -> dict[str, object]:
        try:
            item = _configured().get_eval_job(_identity(request), job_id=str(job_id))
        except Exception as exc:
            _translate(exc)
        return {"status": item["status"], "item": item}

    @router.post("/experiments", status_code=201)
    def create_experiment(body: ExperimentBody, request: Request) -> dict[str, object]:
        try:
            item = _configured().create_experiment(
                _identity(request),
                dataset_id=str(body.dataset_id),
                baseline_version=body.baseline_version,
                candidate_version=body.candidate_version,
                eligible_population_ref=body.eligible_population_ref,
                observation_started_at=body.observation_started_at,
                observation_ended_at=body.observation_ended_at,
                thresholds=body.thresholds(),
                rollback_criterion=body.rollback_criterion,
                architecture_reviewer=body.architecture_reviewer,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "frozen", "item": item}

    @router.post("/experiments/{experiment_id}/evaluate", status_code=201)
    def evaluate_frozen_experiment(
        experiment_id: UUID,
        body: ExperimentEvaluationBody,
        request: Request,
    ) -> dict[str, object]:
        try:
            item = _configured().evaluate_experiment(
                _identity(request),
                experiment_id=str(experiment_id),
                baseline_eval_run_id=str(body.baseline_eval_run_id),
                candidate_eval_run_id=str(body.candidate_eval_run_id),
            )
        except Exception as exc:
            _translate(exc)
        return {"status": item["verdict"], "item": item}

    @router.post("/experiments/{experiment_id}/review", status_code=201)
    def review_frozen_experiment(
        experiment_id: UUID,
        body: ExperimentReviewBody,
        request: Request,
    ) -> dict[str, object]:
        try:
            item = _configured().review_experiment(
                _identity(request),
                experiment_id=str(experiment_id),
                decision=body.decision,
                rationale=body.rationale,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": item["decision"], "item": item}

    @router.post("/promotions")
    def propose(
        body: PromotionProposalBody, request: Request, response: Response
    ) -> dict[str, object]:
        try:
            identity = _identity(request)
            status, item, evidence = _configured().propose(
                identity,
                eval_run_id=str(body.eval_run_id),
                from_level=AutonomyLevel(body.from_level),
                to_level=AutonomyLevel(body.to_level),
                mutability_tier=MutabilityTier(body.mutability_tier),
                known_good_version=body.known_good_version,
                runtime_identity=body.runtime.to_runtime(identity),
                policy_snapshot=body.policy_snapshot.to_domain(identity),
            )
        except Exception as exc:
            _translate(exc)
        if status == "pending":
            response.status_code = 201
        return {"status": status, "item": item, "evidence": evidence}

    @router.get("/promotions")
    def list_promotions(
        request: Request,
        status: Literal["pending", "approved", "rejected"] | None = Query(default=None),
    ) -> dict[str, object]:
        try:
            items = _configured().list_proposals(_identity(request), status=status)
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.post("/promotions/{proposal_id}/decision")
    def decide(
        proposal_id: UUID, body: PromotionDecisionBody, request: Request
    ) -> dict[str, object]:
        try:
            item = _configured().decide(
                _identity(request),
                proposal_id=str(proposal_id),
                decision=body.decision,
                reason=body.reason,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": item["status"], "item": item}

    @router.post("/promotions/{proposal_id}/canary")
    def canary(proposal_id: UUID, body: CanaryBody, request: Request) -> dict[str, object]:
        try:
            result = _configured().evaluate_canary(
                _identity(request),
                proposal_id=str(proposal_id),
                evidence_ref=body.evidence_ref,
            )
        except Exception as exc:
            _translate(exc)
        return result

    return router
