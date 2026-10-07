"""Immutable decisions and fenced heads backed by actual run/subject/source owners."""

from __future__ import annotations

import hmac
import json
from collections.abc import Mapping
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Any, Literal, cast

from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_events import ManagerEvent, ManagerEventType
from src.domain.entities.manager_next_action import (
    ManagerActionAdmission,
    ManagerActionBasis,
    ManagerNextAction,
    NextActionKind,
    NextActionSubjectKind,
    validate_manager_next_action_selection,
)
from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    ManagerWorkScope,
    ResponsibilityPolicyBinding,
    _integer,
    _text,
    _uuid,
)
from src.domain.entities.manager_responsibility_decision import (
    ManagerResponsibilityAcceptedDecision,
    ManagerResponsibilityRoundDecision,
)
from src.domain.errors import CrossTenantAccess, InvalidValue, PermissionDenied
from src.domain.interfaces.ports import (
    ManagerDecisionRepositoryPort,
    ManagerRepositoryActor,
    PolicySnapshot,
    RuntimeIdentity,
)
from src.domain.services.approval_action_policy import ACTIVE_SNAPSHOT_SCHEMA_VERSION
from src.domain.services.capability_catalog import require_agent_run_capability, require_capability
from src.domain.services.manager_workload_catalog import MANAGER_WORKLOAD_ROUTES
from src.infrastructure.api.authz import active_membership_store_ids, require_store_in_scope
from src.infrastructure.persistence.manager_event_repository import (
    PostgresManagerEventRepository,
    lock_manager_correlation,
)
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.wakeup_claim_repository import db_now
from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
from src.infrastructure.runtime.automation_worker import (
    resolve_platform_service_principal_from_cursor,
)
from src.infrastructure.runtime.manager_decision_runtime import ManagerDecisionRuntimeResolver
from src.infrastructure.runtime.manager_instructions import manager_instruction

#: Kernel live statuses (0033/0047). A factory run stays 'created' while the tick
#: drives its first step; the lease, version and stop fences still apply (0142).
_LIVE_RUN_STATUSES = frozenset({"created", "context_loading", "planning", "running", "resuming"})
_MANAGER_PRODUCER_STATUSES = _LIVE_RUN_STATUSES | {"completed"}
#: Non-manager producers keep their pre-0142 statuses; only mgr01 runs start at 'created'.
_AGENT_PRODUCER_STATUSES = frozenset({"planning", "running", "completed"})


def _timestamp(value: Any) -> str:
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    raise TypeError("unsupported decision metadata value")


def _payload(action: ManagerNextAction) -> dict[str, Any]:
    values = dict(json.loads(json.dumps(asdict(action), default=_timestamp)))
    for optional in ("producer_handoff_ref", "business_capability_ref"):
        if values[optional] is None:
            values.pop(optional)
    return values


def decision_digest(action: ManagerNextAction) -> str:
    return sha256(
        json.dumps(_payload(action), sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def decision_audit_event(
    action: ManagerNextAction,
    *,
    actor_ref: str,
    event_id: str,
    source: str,
    source_event_id: str,
    causation_id: str,
    correlation_ref: str,
    evidence_refs: tuple[str, ...],
) -> ManagerEvent:
    """사람이 결정 하나를 append·select 한 `decision.accepted` 감사 이벤트를 만든다.

    `_audit` 와 DB 트리거가 결정 행과 대조하는 필드(scope, 버전, payload, 시각, 정책)는 모두
    결정에서 읽는다. 따라서 호출처가 감사 이벤트를 다른 버전·시각·payload 에 묶을 수 없다.
    """
    return ManagerEvent(
        event_id=event_id,
        scope=action.scope,
        source=source,
        source_event_id=source_event_id,
        event_type=ManagerEventType.DECISION_ACCEPTED,
        schema_version=1,
        aggregate_ref=f"decision:{action.decision_id}",
        aggregate_version=action.decision_version,
        causation_id=causation_id,
        correlation_ref=correlation_ref,
        actor_kind="product_user",
        actor_ref=actor_ref,
        payload_ref=f"decision:{action.decision_id}",
        payload_hash=decision_digest(action),
        evidence_refs=evidence_refs,
        occurred_at=action.created_at,
        observed_at=action.created_at,
        policy_ref=action.policy.policy_ref,
    )


def _decode(raw: dict[str, Any]) -> ManagerNextAction:
    values = dict(raw)
    values["scope"] = ManagerWorkScope(**values["scope"])
    values["policy"] = ResponsibilityPolicyBinding(**values["policy"])
    values["subject_kind"] = NextActionSubjectKind(values["subject_kind"])
    values["action_kind"] = NextActionKind(values["action_kind"])
    values["basis"] = tuple(
        ManagerActionBasis(
            item["evidence_ref"],
            item["version"],
            datetime.fromisoformat(item["observed_at"]),
            datetime.fromisoformat(item["stale_after"]),
        )
        for item in values["basis"]
    )
    values["missing_inputs"] = tuple(values["missing_inputs"])
    for field in ("created_at", "next_check_at"):
        values[field] = datetime.fromisoformat(values[field]) if values[field] is not None else None
    contract: type[ManagerNextAction] = ManagerNextAction
    if "responsibility_handoff_ref" in values:
        contract = ManagerResponsibilityAcceptedDecision
    elif "round_handoff_ref" in values:
        contract = ManagerResponsibilityRoundDecision
    return contract(**values)


def _policy(raw: dict[str, Any]) -> PolicySnapshot:
    values = dict(raw)
    for field in (
        "allowed_models",
        "provider_allowlist",
        "forbidden_actions",
        "allowed_a0_actions",
    ):
        if field in values:
            values[field] = tuple(values[field])
    return PolicySnapshot(**values)


class PostgresManagerDecisionRepository(ManagerDecisionRepositoryPort):
    def __init__(
        self,
        access: PostgresManagerRepositoryAccess,
        events: PostgresManagerEventRepository,
        runtime: ManagerDecisionRuntimeResolver,
        policies: PostgresPolicyProvider,
        *,
        retention_policy_ref: str,
        retention_seconds: int,
        source_freshness_seconds: int,
        validation_keys: Mapping[str, bytes],
    ) -> None:
        _text(retention_policy_ref, "decision retention policy")
        for name, value in (
            ("retention_seconds", retention_seconds),
            ("source_freshness_seconds", source_freshness_seconds),
        ):
            if type(value) is not int or not 0 < value <= 31_536_000:
                raise InvalidValue(f"{name} must be explicit and bounded")
        self._access, self._events, self._runtime, self._policies = (
            access,
            events,
            runtime,
            policies,
        )
        self._retention_policy, self._retention_seconds = retention_policy_ref, retention_seconds
        self._freshness_seconds = source_freshness_seconds
        self._validation_keys = dict(validation_keys)
        if not self._validation_keys:
            raise InvalidValue("decision validation needs explicit tenant keys")
        for tenant, key in self._validation_keys.items():
            _uuid(tenant, "validation key tenant")
            if not isinstance(key, bytes) or len(key) < 32:
                raise InvalidValue("decision validation keys need at least 32 bytes")

    def _commit(self, cur: Any, operation: str, body: dict[str, Any]) -> Any:
        # PostgreSQL owns canonical bytes and binds them to this transaction/caller.
        # This proves repository validation only: it never authorizes an effect.
        key = self._validation_keys.get(body["payload"]["scope"]["tenant_id"])
        if key is None:
            raise PermissionDenied("decision validation key is unavailable")
        cur.execute(
            "SELECT app.manager_decision_envelope(%s,%s) AS envelope", (operation, Jsonb(body))
        )
        proof = hmac.new(key, cur.fetchone()["envelope"].encode("utf-8"), sha256).hexdigest()
        function = {
            "append": "app.append_manager_decision",
            "select": "app.select_manager_decision",
            "accept_intent": "app.append_accepted_manager_intent",
            "accept_responsibility": "app.append_accepted_manager_responsibility",
            "confirm_command": "app.append_manager_intent_command",
            "record_responsibility_round": "app.append_manager_responsibility_round",
        }[operation]
        cur.execute(f"SELECT {function}(%s,%s) AS result", (Jsonb(body), proof))
        return cur.fetchone()["result"]

    def record_responsibility_round_in_transaction(self, cur: Any, body: dict[str, Any]) -> Any:
        """PLAN68 rounds: sign one round for the acceptor bound on the caller's transaction.

        The writer re-derives the slot, the next slot and the round key from the accepted
        review, so the body only names what this transaction already created.
        """
        return self._commit(cur, "record_responsibility_round", body)

    @staticmethod
    def _load(cur: Any, scope: ManagerWorkScope, decision_id: str) -> Any:
        cur.execute(
            "SELECT * FROM agent_action_decisions WHERE tenant_id=%s AND decision_id=%s "
            "AND store_id IS NOT DISTINCT FROM %s",
            (scope.tenant_id, decision_id, scope.store_id),
        )
        return cur.fetchone()

    def get(
        self, decision_id: str, *, scope: ManagerWorkScope, actor: ManagerRepositoryActor
    ) -> ManagerNextAction | None:
        _uuid(decision_id, "decision_id")
        with self._access.session(scope, actor) as cur:
            row = self._load(cur, scope, decision_id)
            return _decode(row["payload"]) if row else None

    @staticmethod
    def _subject(
        cur: Any, scope: ManagerWorkScope, kind: NextActionSubjectKind, identity: str
    ) -> Any:
        if kind is NextActionSubjectKind.INTENT_DRAFT:
            cur.execute(
                "SELECT i.*,r.payload,r.preview_hash FROM agent_intent_drafts i "
                "JOIN agent_intent_revisions r "
                "ON r.tenant_id=i.tenant_id AND r.intent_id=i.intent_id "
                "AND r.draft_version=i.current_version WHERE i.tenant_id=%s AND i.intent_id=%s",
                (scope.tenant_id, identity),
            )
            row = cur.fetchone()
            if row is None or row["payload"]["payload"]["scope"]["store_id"] != scope.store_id:
                raise PermissionDenied("private intent decision subject is unavailable")
            return row
        table, column = (
            ("manager_cases", "case_id")
            if kind is NextActionSubjectKind.CASE
            else ("agent_responsibilities", "responsibility_id")
        )
        cur.execute(
            f"SELECT * FROM {table} WHERE tenant_id=%s AND {column}=%s "
            "AND store_id IS NOT DISTINCT FROM %s FOR UPDATE",
            (scope.tenant_id, identity, scope.store_id),
        )
        row = cur.fetchone()
        if row is None:
            raise ManagerContractConflict("decision subject is absent, expired or outside scope")
        return row

    @staticmethod
    def _producer(cur: Any, action: ManagerNextAction) -> tuple[RuntimeIdentity, PolicySnapshot]:
        cur.execute(
            "SELECT *,statement_timestamp() AS checked_at FROM graph_runs "
            "WHERE tenant_id=%s AND run_id=%s FOR SHARE",
            (action.scope.tenant_id, action.producer_run_id),
        )
        row = cur.fetchone()
        manager = action.capability_ref == "mgr01"
        manager_completed = row is not None and (
            manager
            and row["status"] == "completed"
            and row["termination_reason"] == "completed"
            and row["lease_owner"] is None
            and row["lease_expires_at"] is None
            and row["stop_requested_at"] is None
            and row["run_version"] >= action.producer_run_version
        )
        if (
            row is None
            or row["snapshot_schema_version"] != ACTIVE_SNAPSHOT_SCHEMA_VERSION
            or row["capability"] != action.capability_ref
            or (row["run_version"] != action.producer_run_version and not manager_completed)
            or row["status"]
            not in (_MANAGER_PRODUCER_STATUSES if manager else _AGENT_PRODUCER_STATUSES)
        ):
            raise ManagerContractConflict("decision producer run provenance is unavailable")
        identity = RuntimeIdentity(**row["runtime_identity"])
        if (
            identity.tenant_id != action.scope.tenant_id
            or identity.store_id != action.scope.store_id
            or identity.run_id != action.producer_run_id
        ):
            raise ManagerContractConflict("decision producer subject/scope binding differs")
        if manager:
            if row["stop_requested_at"] is not None or (
                not manager_completed
                and (
                    row["status"] not in _LIVE_RUN_STATUSES
                    or row["lease_owner"] is None
                    or row["lease_expires_at"] is None
                    or row["lease_expires_at"] <= row["checked_at"]
                )
            ):
                raise ManagerContractConflict(
                    "manager producer is not live or successfully completed"
                )
            feature = identity.authority_context.get("manager_feature_id")
            route = MANAGER_WORKLOAD_ROUTES.get(str(feature))
            stage = identity.authority_context.get("manager_stage")
            # PLAN68 K08-A: only a reassessment run produces a Case decision of its own; it never
            # produces a private draft decision, and a plan run never produces a bare Case one.
            reassess = stage == "reassess" and action.subject_kind is NextActionSubjectKind.CASE
            if (
                route is None
                or route.business_capability_ref != action.business_capability
                or (stage != "plan" and not reassess)
                or (reassess and action.producer_handoff_ref is not None)
                or identity.authority_context.get("manager_instruction_ref")
                != manager_instruction(str(stage), feature).reference
                or row["policy_snapshot"].get("data_classification_policy_ref") != "manager-dc-v1"
            ):
                raise ManagerContractConflict("manager decision producer workload/profile differs")
        if action.producer_handoff_ref is not None or isinstance(
            action, (ManagerResponsibilityAcceptedDecision, ManagerResponsibilityRoundDecision)
        ):
            if isinstance(action, ManagerResponsibilityAcceptedDecision):
                cur.execute(
                    "SELECT * FROM app.manager_responsibility_handoff_metadata(%s,%s,%s)",
                    (action.scope.tenant_id, action.responsibility_handoff_ref, action.subject_id),
                )
            elif isinstance(action, ManagerResponsibilityRoundDecision):
                # PLAN68 rounds: the round child's head is a copy of the plan frozen at
                # acceptance, so its producer is the original plan run of that review.
                cur.execute(
                    "SELECT * FROM app.manager_responsibility_round_handoff_metadata(%s,%s)",
                    (action.scope.tenant_id, action.subject_id),
                )
            else:
                cur.execute(
                    "SELECT * FROM app.manager_intent_handoff_metadata(%s,%s,%s)",
                    (action.scope.tenant_id, action.producer_handoff_ref, action.subject_id),
                )
            handoff = cur.fetchone()
            if (
                handoff is None
                or (
                    isinstance(action, ManagerResponsibilityRoundDecision)
                    and str(handoff["round_id"]) != action.round_handoff_ref
                )
                or str(handoff["producer_run_id"]) != identity.run_id
                or handoff["producer_run_version"] != action.producer_run_version
                or str(handoff["initial_decision_id"]) != action.supersedes_decision_id
                or str(handoff["accepted_by"]) != identity.actor_id
                or identity.authority_context.get("manager_subject_kind") != "intent_draft"
                or identity.authority_context.get("manager_subject_id") != str(handoff["intent_id"])
                or identity.authority_context.get("manager_draft_preview_hash")
                != handoff["review_hash"]
            ):
                raise ManagerContractConflict("accepted producer handoff is not exact")
        elif (
            identity.authority_context.get("manager_subject_kind") != action.subject_kind.value
            or identity.authority_context.get("manager_subject_id") != action.subject_id
        ):
            raise ManagerContractConflict("ordinary producer subject binding differs")
        if identity.auth_type == "platform_service_account":
            current = resolve_platform_service_principal_from_cursor(cur, identity.tenant_id)
            if (
                identity.actor_id != current.principal_id
                or identity.authority_context.get("service_credential_version")
                != current.credential_version
                or identity.authority_context.get("service_revocation_epoch")
                != current.revocation_epoch
            ):
                raise PermissionDenied("decision producer service authority is stale")
        else:
            if identity.actor_role not in {"owner", "hq_admin", "store_manager"}:
                raise PermissionDenied("decision producer lacks an operations role")
            human = ProductIdentity(
                identity.tenant_id,
                identity.actor_id,
                cast(Literal["owner", "hq_admin", "store_manager"], identity.actor_role),
            )
            if identity.store_id:
                require_store_in_scope(cur, human, identity.store_id)
            elif identity.actor_role in {"owner", "hq_admin"}:
                active_membership_store_ids(cur, human)
            else:
                raise PermissionDenied("decision producer lacks tenant-wide scope")
        return identity, _policy(row["policy_snapshot"])

    @staticmethod
    def _audit(
        action: ManagerNextAction, actor: ManagerRepositoryActor, event: ManagerEvent
    ) -> None:
        if event.scope != action.scope:
            raise CrossTenantAccess("decision audit scope differs")
        if (
            event.event_type is not ManagerEventType.DECISION_ACCEPTED
            or event.aggregate_ref != f"decision:{action.decision_id}"
            or event.aggregate_version != action.decision_version
            or event.payload_ref != f"decision:{action.decision_id}"
            or event.payload_hash != decision_digest(action)
            or event.policy_ref != action.policy.policy_ref
            or event.occurred_at != action.created_at
            or event.actor_ref != actor.principal_id
            or event.actor_kind
            != ("product_user" if actor.principal_kind == "human" else "platform_service")
        ):
            raise ManagerContractConflict("decision audit is not bound to its exact payload/caller")

    def append(
        self, decision: ManagerNextAction, *, actor: ManagerRepositoryActor, event: ManagerEvent
    ) -> ManagerNextAction:
        # The public writer admits only outer-graph capabilities. A staged mgr01 decision
        # enters only inside its atomic interpretation/plan publication
        # (append_in_transaction); other non-graph capabilities never had a producer run.
        require_agent_run_capability(decision.capability_ref)
        try:
            with self._access.session(decision.scope, actor) as cur:
                return self.append_in_transaction(cur, decision, actor=actor, event=event)
        except UniqueViolation as exc:
            raise ManagerContractConflict("decision identity/version conflicts") from exc

    def append_in_transaction(
        self,
        cur: Any,
        decision: ManagerNextAction,
        *,
        actor: ManagerRepositoryActor,
        event: ManagerEvent,
    ) -> ManagerNextAction:
        """Reuse the proof/current-owner boundary inside an atomic interpretation publication."""
        self._audit(decision, actor, event)
        self._access.bind_in_transaction(cur, decision.scope, actor)
        cur.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
            (f"{decision.scope.tenant_id}:decision:{decision.decision_id}",),
        )
        replay = self._load(cur, decision.scope, decision.decision_id)
        if replay:
            if _decode(replay["payload"]) != decision:
                raise ManagerContractConflict("immutable decision identity was rebound")
            return decision
        subject = self._subject(cur, decision.scope, decision.subject_kind, decision.subject_id)
        identity, frozen = self._producer(cur, decision)
        if decision.subject_kind is NextActionSubjectKind.INTENT_DRAFT:
            payload = subject["payload"]["payload"]
            if (
                identity.actor_id != str(subject["owner_actor_id"])
                or identity.authority_context.get("manager_draft_preview_hash")
                != subject["preview_hash"]
                or decision.subject_version != subject["current_version"]
                or decision.business_capability != payload["capability_ref"]
            ):
                raise ManagerContractConflict(
                    "initial decision differs from its private draft owner"
                )
        binding = self._runtime.resolve(identity, frozen, capability=decision.capability_ref)
        if (
            decision.runtime_artifact_ref,
            decision.executable_digest,
            decision.model_ref,
            decision.prompt_ref,
            decision.toolset_digest,
            decision.compiled_authorization_digest,
        ) != (
            binding.runtime_artifact_ref,
            binding.executable_digest,
            binding.model_ref,
            binding.prompt_ref,
            binding.toolset_digest,
            frozen.compiled_authorization_digest,
        ) or decision.policy != ResponsibilityPolicyBinding(
            frozen.delegation_policy_ref,
            frozen.delegation_policy_version,
            frozen.delegation_policy_hash,
        ):
            raise ManagerContractConflict("decision differs from its canonical producer pins")
        stored_event = self._events.append_in_transaction(cur, event)
        payload = self._commit(
            cur,
            "append",
            {
                "payload": _payload(decision),
                "payload_hash": decision_digest(decision),
                "event_id": stored_event.event_id,
                "retention_policy_ref": self._retention_policy,
                "retention_seconds": self._retention_seconds,
            },
        )
        return _decode(payload)

    def review_binding(
        self,
        cur: Any,
        identity: RuntimeIdentity,
        scope: ManagerWorkScope,
        feature: str,
        capability: str,
    ) -> tuple[PolicySnapshot, Any]:
        """Actual current policy/runtime under their canonical writer fences."""
        # The same scope-stream locks used by delegation writers fence new layers,
        # including absent layers. Tenant policy is separately locked by its owner.
        scopes: list[tuple[str, str | None, str | None]] = [
            ("TENANT", None, None),
            ("FEATURE", None, feature),
        ]
        if scope.store_id:
            scopes.extend(
                (
                    ("STORE", scope.store_id, None),
                    ("STORE_FEATURE", scope.store_id, feature),
                )
            )
        for kind, store, feat in sorted(scopes, key=lambda item: str(item)):
            lock = ":".join((scope.tenant_id, kind, store or "*", feat or "*"))
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (lock,))
        cur.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
            (f"{scope.tenant_id}:delegation-revocation",),
        )
        try:
            if capability == "mgr01":
                current = self._policies.snapshot_from_cursor(
                    cur, identity, capability=capability, feature_id=feature, observe_now=db_now
                )
            else:
                current = self._policies.snapshot_from_cursor(
                    cur, identity, capability=capability, feature_id=feature
                )
        except InvalidValue as exc:
            raise PermissionDenied("current decision policy is unavailable") from exc
        return current, self._runtime.resolve(identity, current, capability=capability)

    def _current(self, cur: Any, action: ManagerNextAction, subject: Any) -> None:
        if action.subject_kind is NextActionSubjectKind.INTENT_DRAFT:
            raise PermissionDenied(
                "private draft decisions are review proposals, not dispatch heads"
            )
        lock_manager_correlation(
            cur, action.scope, f"{action.subject_kind.value}:{action.subject_id}"
        )
        identity, _ = self._producer(cur, action)
        # Selecting a reviewed metadata head does not admit a new agent run.
        # The runtime factory/dispatch owner retains executable admission.
        definition = (
            require_capability(action.capability_ref)
            if action.capability_ref == "mgr01"
            else require_agent_run_capability(action.capability_ref)
        )
        if action.subject_kind is NextActionSubjectKind.CASE:
            feature = subject["feature_id"]
            if feature not in definition.feature_ids:
                raise PermissionDenied("decision capability is outside the subject feature")
            if action.capability_ref == "mgr01" and (
                feature not in MANAGER_WORKLOAD_ROUTES
                or action.business_capability
                != MANAGER_WORKLOAD_ROUTES[feature].business_capability_ref
                or action.business_capability != subject["primary_capability_id"]
            ):
                raise PermissionDenied("manager decision business owner differs from its case")
            epoch = 0
            admission = (
                ManagerActionAdmission.ALLOWED
                if subject["lifecycle"] in {"detected", "assessing", "planned", "monitoring"}
                else ManagerActionAdmission.BLOCKED
            )
        else:
            if action.capability_ref == "mgr01":
                raise PermissionDenied("manager responsibility business binding is not assembled")
            feature = definition.feature_ids[0]
            epoch = subject["stop_epoch"]
            admission = (
                ManagerActionAdmission.ALLOWED
                if subject["state"] == "ACTIVE"
                else ManagerActionAdmission.BLOCKED
            )
        # The binding review comes first, so its refusal outranks an expired source and the
        # freshness clock is read after it, as before K08-A split out the basis read.
        current, binding = self.review_binding(
            cur, identity, action.scope, feature, action.capability_ref
        )
        basis, now = self._current_basis(
            cur, action.scope, action.subject_kind, action.subject_id, subject
        )
        validate_manager_next_action_selection(
            action=action,
            scope=action.scope,
            subject_kind=action.subject_kind,
            subject_id=action.subject_id,
            subject_version=subject["version"],
            stop_epoch=epoch,
            policy=ResponsibilityPolicyBinding(
                current.delegation_policy_ref,
                current.delegation_policy_version,
                current.delegation_policy_hash,
            ),
            compiled_authorization_digest=current.compiled_authorization_digest,
            runtime_artifact_ref=binding.runtime_artifact_ref,
            executable_digest=binding.executable_digest,
            model_ref=binding.model_ref,
            prompt_ref=binding.prompt_ref,
            toolset_digest=binding.toolset_digest,
            allowed_tool_names=binding.allowed_tool_names,
            current_basis=basis,
            admission=admission,
            at=now,
            for_dispatch=True,
        )

    def current_case_basis(
        self, cur: Any, scope: ManagerWorkScope, case_id: str
    ) -> tuple[ManagerActionBasis, ...]:
        """PLAN68 K08-A: the basis a new Case decision must cite, read like selection reads it.

        The caller's session must be the acceptor's (the accepted-goal lookup is owner-bound).
        Locks follow `select_in_transaction`: the subject row first, then its correlation.
        """
        _uuid(case_id, "case_id")
        subject = self._subject(cur, scope, NextActionSubjectKind.CASE, case_id)
        lock_manager_correlation(cur, scope, f"case:{case_id}")
        basis, _ = self._current_basis(cur, scope, NextActionSubjectKind.CASE, case_id, subject)
        return basis

    def _current_basis(
        self,
        cur: Any,
        scope: ManagerWorkScope,
        kind: NextActionSubjectKind,
        subject_id: str,
        subject: Any,
    ) -> tuple[tuple[ManagerActionBasis, ...], datetime]:
        """The subject version, the accepted goal and the latest source generations."""
        if kind is NextActionSubjectKind.CASE:
            fresh = subject["freshness"]
            basis = [
                ManagerActionBasis(
                    f"manager-case:{subject_id}",
                    subject["version"],
                    datetime.fromisoformat(fresh["observed_at"]),
                    datetime.fromisoformat(fresh["stale_after"]),
                )
            ]
        else:
            basis = [
                ManagerActionBasis(
                    f"manager-responsibility:{subject_id}",
                    subject["version"],
                    subject["updated_at"],
                    min(
                        subject["expires_at"],
                        subject["updated_at"] + timedelta(seconds=self._freshness_seconds),
                    ),
                )
            ]
        source_correlations = [f"{kind.value}:{subject_id}"]
        if kind is NextActionSubjectKind.CASE and subject["source_type"] == "manager_intent":
            snapshot_ref = subject["goal_ref"].removeprefix("accepted-intent:")
            cur.execute(
                "SELECT * FROM app.manager_intent_handoff_metadata(%s,%s,%s)",
                (scope.tenant_id, snapshot_ref, subject_id),
            )
            accepted = cur.fetchone()
            if accepted is None:
                raise ManagerContractConflict("accepted operational goal is unavailable")
            original_correlation = f"intent_draft:{accepted['intent_id']}"
            lock_manager_correlation(cur, scope, original_correlation)
            source_correlations.append(original_correlation)
            basis.append(
                ManagerActionBasis(
                    f"manager-accepted-intent:{snapshot_ref}",
                    1,
                    accepted["accepted_at"],
                    accepted["expires_at"],
                )
            )
        elif (
            kind is NextActionSubjectKind.CASE
            and subject["source_type"] == "manager_responsibility"
        ):
            # PLAN68 D3: a round child cites its accepted review and its round, never the
            # private conversation whose retention ended long before later rounds.
            cur.execute(
                "SELECT * FROM app.manager_responsibility_round_handoff_metadata(%s,%s)",
                (scope.tenant_id, subject_id),
            )
            accepted = cur.fetchone()
            if accepted is None:
                raise ManagerContractConflict("accepted responsibility round is unavailable")
            basis.append(
                ManagerActionBasis(
                    f"manager-accepted-responsibility:{accepted['snapshot_id']}",
                    1,
                    accepted["accepted_at"],
                    accepted["expires_at"],
                )
            )
            basis.append(
                ManagerActionBasis(
                    f"manager-responsibility-round:{accepted['round_id']}",
                    1,
                    accepted["recorded_at"],
                    accepted["round_expires_at"],
                )
            )
        source_rows = []
        for correlation in source_correlations:
            cur.execute(
                "SELECT * FROM app.manager_current_source_basis(%s,%s,%s)",
                (scope.tenant_id, scope.store_id, correlation),
            )
            source_rows.extend(cur.fetchall())
        now = _statement_now(cur)
        for row in source_rows:
            if row["expires_at"] <= now:
                raise ManagerContractConflict(
                    "latest source generation is expired; reassessment required"
                )
            basis.append(
                ManagerActionBasis(
                    f"manager-event:{row['event_id']}",
                    row["aggregate_version"],
                    row["observed_at"],
                    min(
                        row["expires_at"],
                        row["observed_at"] + timedelta(seconds=self._freshness_seconds),
                    ),
                )
            )
        return tuple(basis), now

    @staticmethod
    def _head(cur: Any, scope: ManagerWorkScope, kind: NextActionSubjectKind, subject: str) -> Any:
        cur.execute(
            "SELECT * FROM agent_action_heads WHERE tenant_id=%s AND subject_kind=%s "
            "AND subject_id=%s AND store_id IS NOT DISTINCT FROM %s",
            (scope.tenant_id, kind.value, subject, scope.store_id),
        )
        return cur.fetchone()

    def head_in_transaction(
        self, cur: Any, scope: ManagerWorkScope, case_id: str
    ) -> tuple[int, ManagerNextAction] | None:
        """PLAN68 K08-A: the selected head of a Case and its stored decision, unvalidated.

        A reassessment reads it only to supersede it; the new selection re-validates everything.
        """
        head = self._head(cur, scope, NextActionSubjectKind.CASE, case_id)
        if head is None:
            return None
        row = self._load(cur, scope, str(head["decision_id"]))
        if row is None:
            raise ManagerContractConflict("selected decision is expired or unavailable")
        return head["head_version"], _decode(row["payload"])

    def selected_in_transaction(
        self,
        cur: Any,
        *,
        scope: ManagerWorkScope,
        actor: ManagerRepositoryActor,
        subject_kind: NextActionSubjectKind,
        subject_id: str,
    ) -> tuple[int, ManagerNextAction] | None:
        """Validate the selected head in an effect owner's existing app transaction.

        Rebind current principal authority, verify the stored decision digest and
        use the same subject/policy/runtime/basis validation as ordinary selection.
        The Case row and correlation locks remain held until the caller commits.
        This establishes current source metadata only, never contact authority.
        """
        _uuid(subject_id, "subject_id")
        self._access.bind_in_transaction(cur, scope, actor)
        subject = self._subject(cur, scope, subject_kind, subject_id)
        head = self._head(cur, scope, subject_kind, subject_id)
        if head is None:
            return None
        row = self._load(cur, scope, str(head["decision_id"]))
        if row is None:
            raise ManagerContractConflict("selected decision is expired or unavailable")
        action = _decode(row["payload"])
        self._current(cur, action, subject)
        return head["head_version"], action

    def selected(
        self,
        *,
        scope: ManagerWorkScope,
        actor: ManagerRepositoryActor,
        subject_kind: NextActionSubjectKind,
        subject_id: str,
    ) -> tuple[int, ManagerNextAction] | None:
        _uuid(subject_id, "subject_id")
        with self._access.session(scope, actor) as cur:
            return self.selected_in_transaction(
                cur,
                scope=scope,
                actor=actor,
                subject_kind=subject_kind,
                subject_id=subject_id,
            )

    def select(
        self,
        decision: ManagerNextAction,
        *,
        actor: ManagerRepositoryActor,
        expected_head_version: int,
        expected_subject_version: int,
        expected_stop_epoch: int,
        event: ManagerEvent,
    ) -> int:
        try:
            with self._access.session(decision.scope, actor) as cur:
                return self.select_in_transaction(
                    cur,
                    decision,
                    actor=actor,
                    expected_head_version=expected_head_version,
                    expected_subject_version=expected_subject_version,
                    expected_stop_epoch=expected_stop_epoch,
                    event=event,
                )
        except UniqueViolation as exc:
            raise ManagerContractConflict("decision selection conflicts") from exc

    def select_in_transaction(
        self,
        cur: Any,
        decision: ManagerNextAction,
        *,
        actor: ManagerRepositoryActor,
        expected_head_version: int,
        expected_subject_version: int,
        expected_stop_epoch: int,
        event: ManagerEvent,
    ) -> int:
        """Current validation/proof/head/audit within the caller's acceptance transaction."""
        for name, value, minimum in (
            ("expected_head_version", expected_head_version, 0),
            ("expected_subject_version", expected_subject_version, 1),
            ("expected_stop_epoch", expected_stop_epoch, 0),
        ):
            _integer(value, name, minimum)
        self._audit(decision, actor, event)
        self._access.bind_in_transaction(cur, decision.scope, actor)
        subject = self._subject(cur, decision.scope, decision.subject_kind, decision.subject_id)
        head = self._head(cur, decision.scope, decision.subject_kind, decision.subject_id)
        row = self._load(cur, decision.scope, decision.decision_id)
        if row is None or _decode(row["payload"]) != decision:
            raise ManagerContractConflict("selection needs the exact stored immutable decision")
        request_hash = sha256(
            json.dumps(
                (
                    decision_digest(decision),
                    expected_head_version,
                    expected_subject_version,
                    expected_stop_epoch,
                ),
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
        cur.execute(
            "SELECT * FROM agent_decision_selections WHERE tenant_id=%s "
            "AND source=%s AND source_event_id=%s",
            (decision.scope.tenant_id, event.source, event.source_event_id),
        )
        replay = cur.fetchone()
        if replay:
            if (
                replay["request_hash"] != request_hash
                or str(replay["decision_id"]) != decision.decision_id
            ):
                raise ManagerContractConflict("selection source key was rebound")
            self._current(cur, decision, subject)
            return replay["head_version"]
        if (
            expected_subject_version != decision.subject_version
            or expected_stop_epoch != decision.stop_epoch
            or expected_head_version != (head["head_version"] if head else 0)
        ):
            raise ManagerContractConflict("decision head/subject/stop version differs")
        self._current(cur, decision, subject)
        stored_event = self._events.append_in_transaction(cur, event)
        version = expected_head_version + 1
        committed = self._commit(
            cur,
            "select",
            {
                "payload": _payload(decision),
                "payload_hash": decision_digest(decision),
                "source": event.source,
                "source_event_id": event.source_event_id,
                "event_id": stored_event.event_id,
                "request_hash": request_hash,
                "expected_head_version": expected_head_version,
                "expected_subject_version": expected_subject_version,
                "expected_stop_epoch": expected_stop_epoch,
            },
        )
        if committed != version:
            raise ManagerContractConflict("decision commit returned an unexpected version")
        return version


def _statement_now(cur: Any) -> datetime:
    cur.execute("SELECT statement_timestamp() AS now")
    return cast(datetime, cur.fetchone()["now"])
