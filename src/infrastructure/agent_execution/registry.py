"""공개 사용자 요청과 Agent 전용 내부 조회를 구분합니다."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import jwt

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import PermissionDenied
from src.infrastructure.agent_execution.authority import payload_digest
from src.infrastructure.evaluation.replay_auth import decode_grant, verify_grant


class ExecutionRegistry:
    def __init__(
        self,
        *,
        key: bytes,
        services: Callable[[str, str], Any],
        identity: Callable[[str], object],
        service_token: Callable[[str], bool],
        clock: Callable[[], Any],
        resolve_service: Callable[[str, str, str], Any] | None = None,
    ):
        self._key, self.services, self.identity = key, services, identity
        self.service_token, self.clock = service_token, clock
        self.resolve_service = resolve_service

    def for_run(self, tenant_id: str, actor_id: str, run_id: str) -> Any:
        return (
            self.resolve_service(tenant_id, actor_id, run_id)
            if self.resolve_service is not None
            else self.services(tenant_id, actor_id)
        )

    def user(self, bearer: str) -> ProductIdentity:
        try:
            who = self.identity(bearer)
        except (jwt.InvalidTokenError, ValueError, KeyError):
            raise PermissionDenied("verified manager identity required") from None
        if not isinstance(who, ProductIdentity) or who.role not in {
            "owner",
            "hq_admin",
            "store_manager",
        }:
            raise PermissionDenied("verified manager identity required")
        return who

    def service(self, who: Any, run_id: str | None = None) -> Any:
        return (
            self.for_run(who.tenant_id, who.actor_id, run_id)
            if run_id is not None
            else self.services(who.tenant_id, who.actor_id)
        )

    def authenticate(self, ref: str, *, ticket: str | None, bearer: str | None) -> dict[str, Any]:
        if ticket:
            grant = verify_grant(self._key, decode_grant(ticket), self.clock())
            svc = self.for_run(grant.tenant_id, grant.actor_id, ref)
            op, record = svc.authority.verify(ticket)
            if record.run_id != ref:
                raise PermissionDenied("ticket belongs to another execution")
            result = {
                "record": record.wire(),
                "operation_ref": op.operation_id,
                "action": op.action,
            }
            return self._replay_ticket(svc, record, result)
        who = self.user(bearer or "")
        record = self.service(who, ref).record(who, ref)
        return self._replay_ticket(
            self.service(who, ref),
            record,
            {"record": record.wire(), "operation_ref": None, "action": "read"},
        )

    @staticmethod
    def _replay_ticket(svc: Any, record: Any, result: dict[str, Any]) -> dict[str, Any]:
        if record.graph == "replay":
            if svc.replay is None:
                raise PermissionDenied("canonical readonly replay owner is not configured")
            result["replay_grant"] = svc.replay.ticket(record)
        return result

    def current(
        self, ref: str, tenant_id: str, actor_id: str, operation_ref: str | None = None
    ) -> dict[str, Any]:
        svc = self.for_run(tenant_id, actor_id, ref)
        record = svc.ledger.record(ref)
        if (record.tenant_id, record.actor_id) != (tenant_id, actor_id):
            raise PermissionDenied("execution scope differs")
        if operation_ref:
            op_record = svc.authority.check_operation(operation_ref)
            if op_record.run_id != ref:
                raise PermissionDenied("operation belongs to another execution")
        else:
            svc.authority.check(record, executing=False)
        return record.wire()

    def validate(
        self,
        ref: str,
        ticket: str,
        action: str,
        payload: Any,
        *,
        native_run_id: str | None = None,
        consume: bool = False,
    ) -> dict[str, Any]:
        grant = verify_grant(self._key, decode_grant(ticket), self.clock())
        svc = self.for_run(grant.tenant_id, grant.actor_id, ref)
        op, record = svc.authority.verify(ticket)
        if (
            record.run_id != ref
            or action != op.action
            or payload_digest(payload) != op.payload_hash
        ):
            raise PermissionDenied("operation input differs")
        if consume:
            svc.authority.consume(
                ticket,
                action=action,
                thread_id=record.thread_id,
                graph=record.graph,
                payload_hash=op.payload_hash,
                native_run_id=native_run_id,
            )
        return {"operation_ref": op.operation_id, "record": record.wire(), "action": op.action}

    def native(
        self,
        ref: str,
        tenant_id: str,
        actor_id: str,
        operation_ref: str,
        action: str,
        payload: Any,
        native_run_id: str | None,
    ) -> dict[str, Any]:
        svc = self.for_run(tenant_id, actor_id, ref)
        op = svc.ledger.operation(operation_ref)
        record = svc.ledger.record(ref)
        if (record.tenant_id, record.actor_id, op.run_id) != (tenant_id, actor_id, ref):
            raise PermissionDenied("native operation belongs to another scope")
        if action == "run":
            if op.action not in {"start", "resume"}:
                raise PermissionDenied("ticket cannot create a run")
            action = op.action
        from src.infrastructure.evaluation.replay_auth import encode_grant

        token = encode_grant(svc.authority._grant(op, record))
        return self.validate(ref, token, action, payload, native_run_id=native_run_id, consume=True)
