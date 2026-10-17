"""Immutable human proof, bound to current native accepted work and Case CAS."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import asdict
from datetime import date, datetime
from typing import TYPE_CHECKING, Any
from uuid import NAMESPACE_URL, uuid5

from src.domain.entities.manager_agent_attestation import (
    ManagerAgentHumanAttestation,
    ManagerCompletionReview,
    manager_completion_contract_hash,
)
from src.domain.entities.manager_intent_acceptance import ManagerAgentAcceptedIntentSnapshot
from src.domain.entities.manager_responsibility import ManagerContractConflict, ManagerWorkScope
from src.domain.entities.source_event_receipt import MANAGER_COMPLETION_CONFIRMATION_SOURCE
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports.work_plan_authoring import AuthoringIdentity
from src.domain.services.korea_time import KST
from src.domain.value_objects.manager import CaseLifecycle, CaseOwnerKind
from src.infrastructure.persistence.manager_accepted_snapshots import decode_accepted_snapshot
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.source_event_receipts import (
    confirmation_receipt_payload,
    insert_source_receipt,
)
from src.infrastructure.persistence.wakeup_claim_repository import db_now


def _proof(row: Mapping[str, Any]) -> ManagerAgentHumanAttestation:
    return ManagerAgentHumanAttestation(
        attestation_id=str(row["attestation_id"]),
        tenant_id=str(row["tenant_id"]),
        store_id=str(row["store_id"]),
        case_id=str(row["case_id"]),
        accepted_snapshot_id=str(row["accepted_snapshot_id"]),
        contract_hash=row["contract_hash"],
        case_version=row["case_version"],
        confirmed=row["confirmed"],
        actor_id=str(row["actor_id"]),
        evidence_ref=row["evidence_ref"],
        recorded_at=row["recorded_at"],
        expires_at=row["expires_at"],
    )


class PostgresManagerAgentAttestations:
    def __init__(self, conn_factory: Callable[[], Any]) -> None:
        self._access = PostgresManagerRepositoryAccess(conn_factory)
        self._cases = PostgresManagerCaseRepository(conn_factory)

    @staticmethod
    def _snapshot(cur: Any, case: Any, actor_id: str) -> ManagerAgentAcceptedIntentSnapshot:
        cur.execute(
            "SELECT s.payload FROM agent_accepted_intent_snapshots s "
            "JOIN agent_accepted_intent_links l ON l.tenant_id=s.tenant_id "
            "AND l.snapshot_id=s.snapshot_id AND l.case_id=s.case_id "
            "AND l.command_receipt_id=s.command_receipt_id AND l.producer_run_id=s.producer_run_id "
            "WHERE s.tenant_id=%s AND s.case_id=%s AND s.store_id=%s "
            "AND s.accepted_by=%s AND s.producer_kind='agent' AND s.expires_at>clock_timestamp()",
            (case.tenant_id, case.case_id, case.store_id, actor_id),
        )
        rows = cur.fetchall()
        if len(rows) != 1:
            raise PermissionDenied("current original accepted work is unavailable")
        snapshot = decode_accepted_snapshot(rows[0]["payload"])
        if (
            not isinstance(snapshot, ManagerAgentAcceptedIntentSnapshot)
            or snapshot.case_id != case.case_id
            or snapshot.scope != ManagerWorkScope(case.tenant_id, case.store_id)
            or snapshot.accepted_by != actor_id
            or snapshot.reviewed_payload.feature_id != case.feature_id
            or case.source_ref != f"accepted-intent:{snapshot.snapshot_id}"
            or case.goal_ref
            != (f"manager-goal:{snapshot.goal_id}" if snapshot.goal_id else case.source_ref)
        ):
            raise PermissionDenied("accepted work binding differs from the current Case")
        if snapshot.goal_id:
            cur.execute(
                "SELECT 1 FROM manager_goals WHERE tenant_id=%s AND goal_id=%s AND store_id=%s "
                "AND accepted_by=%s AND command_receipt_id=%s AND producer_run_id=%s "
                "AND expires_at>clock_timestamp()",
                (
                    case.tenant_id,
                    snapshot.goal_id,
                    case.store_id,
                    actor_id,
                    snapshot.command_receipt_id,
                    snapshot.producer_run_id,
                ),
            )
            if cur.fetchone() is None:
                raise PermissionDenied("accepted goal is unavailable")
        if snapshot.expires_at <= db_now(cur):
            raise PermissionDenied("accepted work retention has expired")
        return snapshot

    @staticmethod
    def _latest(
        cur: Any,
        *,
        tenant_id: str,
        case_id: str,
        snapshot_id: str,
        contract_hash: str,
        case_version: int,
    ) -> ManagerAgentHumanAttestation | None:
        cur.execute(
            "SELECT a.* FROM agent_manager_human_attestations a "
            "WHERE a.tenant_id=%s AND a.case_id=%s AND a.accepted_snapshot_id=%s "
            "AND a.contract_hash=%s AND a.case_version=%s "
            "ORDER BY a.sequence DESC LIMIT 1",
            (tenant_id, case_id, snapshot_id, contract_hash, case_version),
        )
        row = cur.fetchone()
        if row is None or row["expires_at"] <= db_now(cur):
            return None
        # Pick the latest original actor record FIRST. A role change must never
        # hide a newer negative record and restore an older positive one.
        cur.execute(
            "SELECT 1 FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
            "AND role=%s AND status='active' "
            "AND (role IN ('owner','hq_admin') OR store_id=%s) FOR SHARE",
            (tenant_id, str(row["actor_id"]), row["actor_role"], row["store_id"]),
        )
        if cur.fetchone() is None or row["expires_at"] <= db_now(cur):
            return None
        return _proof(row)

    def review(
        self, identity: AuthoringIdentity, *, store_id: str, case_id: str
    ) -> ManagerCompletionReview:
        if identity.role not in {"owner", "hq_admin", "store_manager"}:
            raise PermissionDenied("completion confirmation requires the original acceptor")
        scope = ManagerWorkScope(identity.tenant_id, store_id)
        actor = self._access.resolve_human(identity, scope=scope)
        with self._access.session(scope, actor) as cur:
            case = self._cases.lock_in_transaction(cur, case_id, scope, store_id=store_id)
            snapshot = self._snapshot(cur, case, identity.actor_id)
            contract_hash = manager_completion_contract_hash(snapshot)
            declaration = (snapshot.reviewed_payload.tool_arguments or {}).get(
                "autonomous_declaration", {}
            )
            conditions = (
                declaration.get("completion_conditions", ())
                if isinstance(declaration, Mapping)
                else ()
            )
            latest = self._latest(
                cur,
                tenant_id=scope.tenant_id,
                case_id=case_id,
                snapshot_id=snapshot.snapshot_id,
                contract_hash=contract_hash,
                case_version=case.version,
            )
            if snapshot.expires_at <= db_now(cur):
                raise PermissionDenied("reviewed completion conditions have expired")
            return ManagerCompletionReview(
                case_id,
                store_id,
                snapshot.snapshot_id,
                contract_hash,
                case.version,
                tuple(str(value) for value in conditions),
                snapshot.reviewed_payload.completion_contract.human_attestation_required,
                latest,
            )

    def confirm(
        self,
        identity: AuthoringIdentity,
        *,
        store_id: str,
        case_id: str,
        accepted_snapshot_id: str,
        contract_hash: str,
        expected_case_version: int,
        confirmed: bool,
        idempotency_key: str,
    ) -> ManagerAgentHumanAttestation:
        if identity.role not in {"owner", "hq_admin", "store_manager"}:
            raise PermissionDenied("completion confirmation requires the original acceptor")
        scope = ManagerWorkScope(identity.tenant_id, store_id)
        actor = self._access.resolve_human(identity, scope=scope)
        values = dict(
            store_id=store_id,
            case_id=case_id,
            accepted_snapshot_id=accepted_snapshot_id,
            contract_hash=contract_hash,
            expected_case_version=expected_case_version,
            confirmed=confirmed,
        )
        digest = hashlib.sha256(
            json.dumps(values, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        with self._access.session(scope, actor) as cur:
            case = self._cases.lock_in_transaction(cur, case_id, scope, store_id=store_id)
            snapshot = self._snapshot(cur, case, identity.actor_id)
            if (
                snapshot.snapshot_id != accepted_snapshot_id
                or manager_completion_contract_hash(snapshot) != contract_hash
            ):
                raise ManagerContractConflict("completion review binding has changed")
            cur.execute(
                "SELECT * FROM agent_manager_human_attestations WHERE tenant_id=%s "
                "AND actor_id=%s AND idempotency_key=%s",
                (scope.tenant_id, identity.actor_id, idempotency_key),
            )
            old = cur.fetchone()
            if old:
                if (
                    old["request_hash"] != digest
                    or old["actor_role"] != identity.role
                    or old["expires_at"] <= db_now(cur)
                ):
                    raise ManagerContractConflict("confirmation replay differs or has expired")
                return _proof(old)
            if case.version != expected_case_version:
                raise ManagerContractConflict(
                    "current Case version differs from the reviewed version"
                )
            if case.owner_kind is not CaseOwnerKind.AGENT or case.lifecycle in {
                CaseLifecycle.RESOLVED,
                CaseLifecycle.CANCELLED,
                CaseLifecycle.FAILED,
                CaseLifecycle.NEEDS_TAKEOVER,
            }:
                raise ManagerContractConflict(
                    "inactive or human-owned Case cannot receive agent completion proof"
                )
            now = db_now(cur)
            token = str(
                uuid5(
                    NAMESPACE_URL,
                    f"manager-completion-confirmation:{scope.tenant_id}:{identity.actor_id}:{idempotency_key}",
                )
            )
            proof = ManagerAgentHumanAttestation(
                token,
                scope.tenant_id,
                store_id,
                case_id,
                accepted_snapshot_id,
                contract_hash,
                expected_case_version,
                confirmed,
                identity.actor_id,
                f"manager-completion-attestation:{token}",
                now,
                snapshot.expires_at,
            )
            payload = asdict(proof)
            payload.update(
                actor_role=identity.role,
                idempotency_key=idempotency_key,
                request_hash=digest,
                retention_policy_ref=snapshot.retention_policy_ref,
            )
            columns = tuple(payload)
            cur.execute(
                f"INSERT INTO agent_manager_human_attestations({','.join(columns)}) "
                f"VALUES ({','.join('%s' for _ in columns)}) RETURNING *",
                tuple(payload[key] for key in columns),
            )
            stored = cur.fetchone()
            if confirmed:
                declaration = (snapshot.reviewed_payload.tool_arguments or {}).get(
                    "autonomous_declaration", {}
                )
                raw_day = (
                    declaration.get("business_date") if isinstance(declaration, Mapping) else None
                )
                business_date = (
                    date.fromisoformat(raw_day) if raw_day else now.astimezone(KST).date()
                )
                insert_source_receipt(
                    cur,
                    tenant_id=scope.tenant_id,
                    store_id=store_id,
                    source=MANAGER_COMPLETION_CONFIRMATION_SOURCE,
                    source_row_id=proof.attestation_id,
                    business_date=business_date,
                    actor_ref=identity.actor_id,
                    payload=confirmation_receipt_payload(stored),
                )
            return _proof(stored)

    def read_in_transaction(
        self,
        cur: Any,
        *,
        tenant_id: str,
        store_id: str,
        case_id: str,
        accepted_snapshot_id: str,
        contract_hash: str,
        now: datetime,
    ) -> ManagerAgentHumanAttestation | None:
        cur.execute(
            "SELECT c.version,s.payload FROM manager_cases c "
            "JOIN agent_accepted_intent_snapshots s ON s.tenant_id=c.tenant_id "
            "AND s.case_id=c.case_id AND s.store_id=c.store_id "
            "JOIN agent_accepted_intent_links l ON l.tenant_id=s.tenant_id "
            "AND l.snapshot_id=s.snapshot_id AND l.case_id=c.case_id "
            "AND l.command_receipt_id=s.command_receipt_id AND l.producer_run_id=s.producer_run_id "
            "WHERE c.tenant_id=%s AND c.store_id=%s AND c.case_id=%s AND s.snapshot_id=%s "
            "AND s.producer_kind='agent' AND c.source_ref='accepted-intent:'||s.snapshot_id::text "
            "AND s.expires_at>clock_timestamp() FOR SHARE OF c",
            (tenant_id, store_id, case_id, accepted_snapshot_id),
        )
        row = cur.fetchone()
        if row is None:
            return None
        snapshot = decode_accepted_snapshot(row["payload"])
        if (
            not isinstance(snapshot, ManagerAgentAcceptedIntentSnapshot)
            or manager_completion_contract_hash(snapshot) != contract_hash
            or snapshot.expires_at <= max(now, db_now(cur))
        ):
            return None
        proof = self._latest(
            cur,
            tenant_id=tenant_id,
            case_id=case_id,
            snapshot_id=accepted_snapshot_id,
            contract_hash=contract_hash,
            case_version=row["version"],
        )
        if (
            proof is None
            or not proof.confirmed
            or proof.actor_id != snapshot.accepted_by
            or proof.expires_at > snapshot.expires_at
        ):
            return None
        return proof

    def purge_expired(self, *, tenant_id: str, limit: int = 250) -> int:
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ManagerContractConflict("human confirmation purge must be bounded")
        with self._access._tenant_session(tenant_id) as (_, cur):
            cur.execute(
                "SELECT app.purge_manager_human_attestations(%s,%s) AS count", (tenant_id, limit)
            )
            return int(cur.fetchone()["count"])


if TYPE_CHECKING:
    from src.domain.interfaces.ports.manager_agent_attestations import (
        ManagerCompletionConfirmationPort,
    )
    from src.domain.interfaces.ports.manager_agent_followup import (
        ManagerAgentHumanAttestationReaderPort,
    )

    def _confirmation_port_proof(
        value: PostgresManagerAgentAttestations,
    ) -> ManagerCompletionConfirmationPort:
        return value

    def _reader_port_proof(
        value: PostgresManagerAgentAttestations,
    ) -> ManagerAgentHumanAttestationReaderPort:
        return value
