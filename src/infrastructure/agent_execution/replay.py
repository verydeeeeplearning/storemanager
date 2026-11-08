"""읽기 전용 replay의 기존 원본·현재 권한·일회성 검사는 서울에서 수행합니다."""

from __future__ import annotations

from dataclasses import asdict
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid5

from src.domain.errors import PermissionDenied
from src.infrastructure.agent_execution.authority import ExecutionOperation, payload_digest
from src.infrastructure.evaluation.application_scenarios import AuthenticatedEvalPrincipal
from src.infrastructure.evaluation.replay_auth import (
    ReplayAuthorizer,
    ReplayGrant,
    decode_grant,
    encode_grant,
    sign_grant,
)


class PersistentReplayLedger:
    def __init__(self, ledger: Any):
        self.ledger = ledger

    def consume(self, grant_id: str, *, expires_at: Any, now: Any) -> bool:
        op = self.ledger.operation(grant_id)
        if op.action != "readonly_replay" or expires_at != op.expires_at or now >= expires_at:
            raise PermissionDenied("replay receipt differs")
        return self.ledger.consume(grant_id, None)


class ReplayExecutionBridge:
    def __init__(self, *, key: bytes, execution: Any, access: Any, source_for: Any):
        self.key, self.execution, self.source_for = key, execution, source_for
        self.authorizer = ReplayAuthorizer(
            key=key,
            access=access,
            ledger=PersistentReplayLedger(execution.ledger),
            clock=execution.clock,
        )

    def ticket(self, record: Any) -> str:
        self.execution.check(record, executing=False)
        if record.graph != "replay":
            raise PermissionDenied("not a replay source")
        source = self.source_for(record)  # Required canonical original run identity reader.
        now = self.execution.clock()
        op = self.execution.ledger.ensure_operation(
            ExecutionOperation(
                operation_id=str(uuid5(UUID(record.run_id), "readonly-replay")),
                run_id=record.run_id,
                run_version=record.run_version,
                action="readonly_replay",
                payload_hash=payload_digest(asdict(source)),
                issued_at=now,
                expires_at=min(now + timedelta(minutes=5), record.input_expires_at),
            )
        )
        grant = sign_grant(
            self.key,
            ReplayGrant(
                op.operation_id,
                source.run_id,
                record.tenant_id,
                record.store_id,
                record.actor_id,
                op.issued_at,
                op.expires_at,
            ),
        )
        self._check(record, grant, source, consume=False)
        return encode_grant(grant)

    def _check(self, record: Any, grant: Any, source: Any, *, consume: bool) -> Any:
        self.execution.check(record, executing=consume)
        op = self.execution.ledger.operation(grant.grant_id)
        if op.run_id != record.run_id or op.payload_hash != payload_digest(asdict(source)):
            raise PermissionDenied("replay original source changed")
        principal = AuthenticatedEvalPrincipal(
            principal_ref="principal:remote-replay",
            tenant_id=record.tenant_id,
            authentication_ref="auth:signed-replay-grant",
        )
        method = self.authorizer.authorize if consume else self.authorizer.check
        return method(grant, principal, source)

    def validate(self, record: Any, text: str, *, consume: bool = False) -> dict[str, Any]:
        authority = self._check(
            record, decode_grant(text), self.source_for(record), consume=consume
        )
        self.authorizer.assert_current(authority)
        value = asdict(authority)
        value["expires_at"] = authority.expires_at.isoformat()
        value["access"]["authorized_store_ids"] = sorted(authority.access.authorized_store_ids)
        return value
