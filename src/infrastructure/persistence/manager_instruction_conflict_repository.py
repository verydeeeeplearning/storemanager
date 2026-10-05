"""Atomic human REASSIGN proposal ledger and same-transaction Case apply fence.

The existing decision HMAC attests server validation in the current transaction;
it creates neither approval nor model authority. No coordinator is fabricated.
"""

from __future__ import annotations

import hmac
import json
from collections.abc import Callable, Mapping
from dataclasses import asdict
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from psycopg.errors import (
    CheckViolation,
    InsufficientPrivilege,
    SerializationFailure,
    UniqueViolation,
)
from psycopg.types.json import Jsonb

from src.domain.entities.manager_case import ManagerCase
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_next_action import NextActionSubjectKind
from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    ManagerWorkScope,
    ResponsibilityPolicyBinding,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports.manager_instruction_conflicts import (
    CaseReassignCommand,
    CaseReassignRequest,
    ManagerInstructionConflictPort,
    ReassignHead,
    ReassignHeadState,
    assess_reassign_requests,
    reassignment_value_hash,
    require_reassign_apply,
)
from src.domain.interfaces.ports.manager_responsibilities import ManagerRepositoryActor
from src.domain.interfaces.ports.work_plan_authoring import AuthoringIdentity
from src.domain.services.delegation_policy import CompiledDelegationPolicy
from src.domain.services.manager_case_decisions import ACTION_ASSIGN, available_case_actions
from src.domain.services.manager_instruction_conflicts import (
    CurrentInstructionAuthority,
    InstructionTarget,
)
from src.domain.value_objects.manager import CaseOwnerKind
from src.infrastructure.persistence.delegation_policy_repository import (
    PostgresDelegationPolicyRepository,
)
from src.infrastructure.persistence.manager_case_repository import (
    PostgresManagerCaseRepository,
    _decode_case,
)
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.tenant_scope import GucTenantScope


def _json(value: Any) -> dict[str, Any]:
    return json.loads(json.dumps(asdict(value), default=lambda x: x.isoformat(), sort_keys=True))


def _target(value: dict[str, Any]) -> InstructionTarget:
    return InstructionTarget(
        ManagerWorkScope(**value["scope"]),
        NextActionSubjectKind(value["subject_kind"]),
        value["subject_id"],
        value["version"],
        value["stop_epoch"],
        ResponsibilityPolicyBinding(**value["policy"]),
        value["compiled_authorization_digest"],
    )


def _request(value: dict[str, Any]) -> CaseReassignRequest:
    actor = dict(value["actor"])
    actor["authenticated_at"] = datetime.fromisoformat(actor["authenticated_at"])
    return CaseReassignRequest(
        value["request_id"],
        _target(value["target"]),
        ManagerRepositoryActor(**actor),
        CaseOwnerKind(value["owner_kind"]),
        value["owner_ref"],
        value["goal_ref"],
        tuple(value["canonical_refs"]),
        tuple(value["approval_refs"]),
        value["source_hash"],
        datetime.fromisoformat(value["created_at"]),
        datetime.fromisoformat(value["expires_at"]),
    )


class PostgresManagerInstructionConflictRepository(ManagerInstructionConflictPort):
    def __init__(
        self,
        conn_factory: Callable[[], Any],
        *,
        validation_keys: Mapping[str, bytes],
        retention_seconds: int,
        retention_policy_ref: str,
    ) -> None:
        if (
            type(retention_seconds) is not int
            or not 1 <= retention_seconds <= 31536000
            or not retention_policy_ref.strip()
        ):
            raise InvalidValue("explicit bounded instruction metadata retention required")
        for tenant, key in validation_keys.items():
            UUID(tenant)
            if not isinstance(key, bytes) or len(key) < 32:
                raise InvalidValue("instruction validation keys require at least 32 bytes")
        self._access = PostgresManagerRepositoryAccess(conn_factory)
        self._cases = PostgresManagerCaseRepository(conn_factory)
        self._keys = dict(validation_keys)
        self._retention = retention_seconds
        self._retention_ref = retention_policy_ref

    def _commit(self, cur: Any, operation: str, body: dict[str, Any]) -> Any:
        key = self._keys.get(body["payload"]["scope"]["tenant_id"])
        if key is None:
            raise PermissionDenied("instruction validation key unavailable")
        functions = {
            "reassign_record": "app.record_manager_reassign_request",
            "reassign_prepare": "app.prepare_manager_reassign_apply",
            "reassign_applied": "app.finish_manager_reassign_apply",
        }
        function = functions[operation]
        cur.execute(
            "SELECT app.manager_decision_envelope(%s,%s) AS envelope", (operation, Jsonb(body))
        )
        proof = hmac.new(key, cur.fetchone()["envelope"].encode(), sha256).hexdigest()
        try:
            cur.execute(f"SELECT {function}(%s,%s) AS result", (Jsonb(body), proof))
        except InsufficientPrivilege as exc:
            raise PermissionDenied("current instruction authority or proof unavailable") from exc
        except (SerializationFailure, UniqueViolation, CheckViolation) as exc:
            raise ManagerContractConflict("instruction target/head/provenance changed") from exc
        return cur.fetchone()["result"]

    def _actor(
        self, cur: Any, identity: AuthoringIdentity, scope: ManagerWorkScope
    ) -> ManagerRepositoryActor:
        if identity.tenant_id != scope.tenant_id:
            raise PermissionDenied("identity and Case tenant differ")
        self._access._human_scope(cur.connection, cur, identity, scope)
        cur.execute(
            "SELECT id::text,statement_timestamp() AS authenticated_at FROM tenant_memberships "
            "WHERE tenant_id=%s AND user_id=%s AND role=%s AND status='active' "
            "ORDER BY id LIMIT 1 FOR SHARE",
            (identity.tenant_id, identity.actor_id, identity.role),
        )
        row = cur.fetchone()
        if row is None:
            raise PermissionDenied("current human membership unavailable")
        actor = ManagerRepositoryActor(
            identity.tenant_id,
            identity.actor_id,
            "human",
            f"membership:{row['id']}",
            row["authenticated_at"],
            0,
        )
        self._access.bind_in_transaction(cur, scope, actor)
        return actor

    def _case(
        self, cur: Any, identity: AuthoringIdentity, case_id: str
    ) -> tuple[ManagerCase, ManagerRepositoryActor]:
        if identity.role not in {"owner", "hq_admin", "store_manager"}:
            raise PermissionDenied("reassignment requires the current manager role")
        cur.execute(
            "SELECT * FROM manager_cases WHERE tenant_id=%s AND case_id=%s",
            (identity.tenant_id, case_id),
        )
        row = cur.fetchone()
        if row is None:
            raise KeyError(case_id)
        initial = _decode_case(row)
        if initial.store_id is None:
            raise InvalidValue("first reassignment slice requires a canonical store Case")
        scope = ManagerWorkScope(initial.tenant_id, initial.store_id)
        case = self._cases.lock_in_transaction(
            cur, case_id, GucTenantScope(identity.tenant_id), store_id=scope.store_id
        )
        # Match the existing Case CAS before-hook order for every entry point.
        actor = self._actor(cur, identity, scope)
        return case, actor

    @staticmethod
    def _now(cur: Any) -> datetime:
        cur.execute("SELECT statement_timestamp() AS now")
        return cur.fetchone()["now"]

    @staticmethod
    def _policy(cur: Any, case: ManagerCase) -> CompiledDelegationPolicy:
        if case.feature_id is None:
            raise InvalidValue("canonical Case feature required for current delegation compiler")
        streams = [
            ("TENANT", None, None),
            ("FEATURE", None, case.feature_id),
            ("STORE", case.store_id, None),
            ("STORE_FEATURE", case.store_id, case.feature_id),
        ]
        for kind, store, feature in sorted(streams, key=lambda item: str(item)):
            lock = ":".join((case.tenant_id, kind, store or "*", feature or "*"))
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (lock,))
        cur.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
            (f"{case.tenant_id}:delegation-revocation",),
        )
        return PostgresDelegationPolicyRepository.compile_from_cursor(
            cur,
            tenant_id=case.tenant_id,
            store_id=case.store_id,
            feature_id=case.feature_id,
            now=PostgresManagerInstructionConflictRepository._now(cur),
        )

    @staticmethod
    def _current_target(case: ManagerCase, policy: CompiledDelegationPolicy) -> InstructionTarget:
        # Case has no separate stop epoch: stop/lifecycle changes advance its version.
        return InstructionTarget(
            ManagerWorkScope(case.tenant_id, case.store_id),
            NextActionSubjectKind.CASE,
            case.case_id,
            case.version,
            0,
            ResponsibilityPolicyBinding(
                policy.delegation_policy_ref,
                policy.delegation_policy_version,
                policy.delegation_policy_hash,
            ),
            policy.compiled_authorization_digest,
        )

    @staticmethod
    def _assignable(case: ManagerCase, policy: CompiledDelegationPolicy) -> None:
        if ACTION_ASSIGN not in available_case_actions(case) or {"assign", "reassign_case"} & set(
            policy.forbidden_actions
        ):
            raise PermissionDenied("current lifecycle or delegation policy forbids reassignment")

    @staticmethod
    def _assignee(cur: Any, case: ManagerCase, actor_id: str) -> CaseOwnerKind:
        cur.execute(
            "SELECT role FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
            "AND status='active' AND role IN ('owner','hq_admin','store_manager') "
            "AND (role IN ('owner','hq_admin') OR store_id IS NOT DISTINCT FROM %s) "
            "ORDER BY CASE role WHEN 'owner' THEN 1 WHEN 'hq_admin' THEN 2 ELSE 3 END "
            "LIMIT 1 FOR SHARE",
            (case.tenant_id, actor_id, case.store_id),
        )
        row = cur.fetchone()
        if row is None:
            raise PermissionDenied("assignee lacks current manager Case membership")
        # This existing assignee catalog chooses the subject's role, never a conflict winner.
        return CaseOwnerKind(row["role"])

    def _load(self, cur: Any, case: ManagerCase, version: int | None = None) -> ReassignHead | None:
        # Every caller already holds the Case lock. Signed SQL writers take that
        # same lock before the head CAS; app keeps read-only ledger privileges.
        cur.execute(
            "SELECT * FROM manager_reassign_heads WHERE tenant_id=%s AND case_id=%s "
            "AND (%s::integer IS NULL OR target_version=%s) "
            "ORDER BY target_version DESC",
            (case.tenant_id, case.case_id, version, version),
        )
        rows = cur.fetchall()
        pending = [row for row in rows if row["state"] != "applied"]
        if len(pending) > 1:
            raise ManagerContractConflict("multiple pending reassignment targets")
        row = pending[0] if pending else (rows[0] if rows else None)
        if row is None:
            return None
        if row["expires_at"] <= self._now(cur):
            if row["state"] == "applied":
                return None
            raise ManagerContractConflict("original reassignment metadata retention expired")
        cur.execute(
            "SELECT payload FROM manager_reassign_requests WHERE tenant_id=%s AND case_id=%s "
            "AND target_version=%s ORDER BY request_id",
            (case.tenant_id, case.case_id, row["target_version"]),
        )
        requests = tuple(_request(item["payload"]) for item in cur.fetchall())
        return ReassignHead(
            _target(row["target"]), row["head_version"], ReassignHeadState(row["state"]), requests
        )

    def _authorities(
        self, cur: Any, head: ReassignHead, caller: ManagerRepositoryActor, case: ManagerCase
    ) -> dict[str, CurrentInstructionAuthority]:
        result = {}
        store_id = head.target.scope.store_id
        if store_id is None:
            raise InvalidValue("canonical store reassignment target required")
        for request in sorted(head.requests, key=lambda r: (r.actor.principal_id, r.request_id)):
            self._access.bind_in_transaction(cur, head.target.scope, request.actor)
            cur.execute("SELECT app.current_actor_role() AS role")
            result[request.actor.principal_id] = CurrentInstructionAuthority(
                request.actor,
                ConversationAccess(
                    request.actor.tenant_id,
                    request.actor.principal_id,
                    frozenset({store_id}),
                    cur.fetchone()["role"],
                ),
            )
            if self._assignee(cur, case, request.owner_ref) != request.owner_kind:
                raise PermissionDenied("original assignee role changed")
        self._access.bind_in_transaction(cur, head.target.scope, caller)
        return result

    def record(self, identity: AuthoringIdentity, command: CaseReassignCommand) -> ReassignHead:
        source_hash = sha256(
            json.dumps(
                {
                    "tenant": identity.tenant_id,
                    "actor": identity.actor_id,
                    "command": asdict(command),
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
        request_id = str(
            uuid5(
                NAMESPACE_URL,
                f"storeos:reassign:{identity.tenant_id}:{identity.actor_id}:{command.idempotency_key}",
            )
        )
        with self._access._tenant_session(identity.tenant_id) as (_, cur):
            case, caller = self._case(cur, identity, command.case_id)
            if case.version != command.expected_case_version:
                raise ManagerContractConflict("reassignment Case version changed")
            policy = self._policy(cur, case)
            self._assignable(case, policy)
            current = self._current_target(case, policy)
            old = self._load(cur, case)
            if (
                old is not None
                and old.state is not ReassignHeadState.APPLIED
                and old.target != current
            ):
                raise ManagerContractConflict("pending reassignment target is stale; no rebase")
            if old is not None and old.target == current:
                authorities = self._authorities(cur, old, caller, case)
                assess_reassign_requests(current, policy, old.requests, authorities)
                replay = next((r for r in old.requests if r.request_id == request_id), None)
                if replay is not None:
                    if (
                        replay.source_hash != source_hash
                        or any(r.expires_at <= self._now(cur) for r in old.requests)
                        or old.state is ReassignHeadState.APPLIED
                    ):
                        raise ManagerContractConflict("reassignment replay stale or rebound")
                    return old
                if old.revision != command.expected_head_version:
                    raise ManagerContractConflict("reassignment head CAS changed")
                requests = old.requests
            else:
                if command.expected_head_version != 0:
                    raise ManagerContractConflict("new reassignment target requires head zero")
                requests = ()
            owner_kind = self._assignee(cur, case, command.assignee_ref)
            now = self._now(cur)
            request = CaseReassignRequest(
                request_id,
                current,
                caller,
                owner_kind,
                command.assignee_ref,
                case.goal_ref,
                case.canonical_refs,
                case.approval_refs,
                source_hash,
                now,
                now + timedelta(seconds=self._retention),
            )
            candidate = ReassignHead(
                current,
                command.expected_head_version + 1,
                ReassignHeadState.COMPATIBLE,
                tuple(sorted((*requests, request), key=lambda r: r.request_id)),
            )
            authorities = self._authorities(cur, candidate, caller, case)
            if any(r.expires_at <= now for r in candidate.requests):
                raise ManagerContractConflict("original reassignment metadata expired")
            assessment = assess_reassign_requests(current, policy, candidate.requests, authorities)
            state = ReassignHeadState.HOLD if assessment.holds else ReassignHeadState.COMPATIBLE
            body = {
                "payload": {
                    "scope": asdict(current.scope),
                    "target": _json(current),
                    "request": _json(request),
                    "state": state.value,
                },
                "expected_head_version": command.expected_head_version,
                "idempotency_key": command.idempotency_key,
                "retention_policy_ref": self._retention_ref,
            }
            self._commit(cur, "reassign_record", body)
            result = self._load(cur, case, case.version)
            if result is None or result.revision != candidate.revision or result.state != state:
                raise ManagerContractConflict("reassignment append/head CAS was not applied")
            return result

    def head(self, identity: AuthoringIdentity, case_id: str) -> ReassignHead | None:
        case_id = str(UUID(case_id))
        with self._access._tenant_session(identity.tenant_id) as (_, cur):
            case, _ = self._case(cur, identity, case_id)
            result = self._load(cur, case)
            if result is not None and any(r.expires_at <= self._now(cur) for r in result.requests):
                raise ManagerContractConflict("reassignment metadata retention expired")
            return result

    def prepare_assignment(
        self,
        cur: Any,
        current_case: ManagerCase,
        *,
        identity: AuthoringIdentity,
        owner_kind: CaseOwnerKind,
        owner_ref: str,
        event_id: str,
        command_ref: str,
        command_hash: str,
    ) -> bool:
        scope = ManagerWorkScope(current_case.tenant_id, current_case.store_id)
        caller = self._actor(cur, identity, scope)
        policy = self._policy(cur, current_case)
        self._assignable(current_case, policy)
        desired = reassignment_value_hash(owner_kind, owner_ref)
        if self._assignee(cur, current_case, owner_ref) != owner_kind:
            raise PermissionDenied("assignment role changed after preparation")
        current = self._current_target(current_case, policy)
        old = self._load(cur, current_case)
        if old is None or old.state is ReassignHeadState.APPLIED:
            return False
        authorities = self._authorities(cur, old, caller, current_case)
        assess_reassign_requests(current, policy, old.requests, authorities)
        require_reassign_apply(old, current, desired, self._now(cur))
        body = {
            "payload": {
                "scope": asdict(scope),
                "target": _json(current),
                "desired_hash": desired,
                "owner_kind": owner_kind.value,
                "owner_ref": str(UUID(owner_ref)),
                "event_id": event_id,
                "command_ref": command_ref,
                "command_hash": command_hash,
            },
            "expected_head_version": old.revision,
        }
        result = self._commit(cur, "reassign_prepare", body)
        if result != old.revision:
            raise ManagerContractConflict("reassignment prepare CAS was not applied")
        return True

    def finish_assignment(
        self,
        cur: Any,
        updated: ManagerCase,
        *,
        event_id: str,
        command_ref: str,
        command_hash: str,
        expected_prepared: bool = True,
    ) -> None:
        body = {
            "payload": {
                "scope": asdict(ManagerWorkScope(updated.tenant_id, updated.store_id)),
                "case_id": updated.case_id,
                "case_version": updated.version,
                "event_id": event_id,
                "command_ref": command_ref,
                "command_hash": command_hash,
            }
        }
        if self._commit(cur, "reassign_applied", body) is not expected_prepared:
            raise ManagerContractConflict("reassignment Case/event receipt was not applied")
