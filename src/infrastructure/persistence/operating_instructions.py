"""점주의 구두 운영 지시를 위임 정책 판과 감사 기록으로 한 트랜잭션에 저장한다 (PLAN71 R1-A).

## 저장하는 것

- 위임 정책 판: 화면이 쓰는 `delegation_policy_versions`와 같은 흐름에 다음 판을 쌓는다.
- 감사 기록: `audit_log`에 지시 기록 한 줄을 남긴다. 어느 메시지의 어느 문장이 어느 정책 판이
  되었는지가 여기 있다. 메시지 본문은 보존 기간이 지나면 지워지므로 근거 문장은 기록에 함께 둔다.

두 쓰기는 같은 트랜잭션이다. 한쪽만 남으면 "적용했다고 말했는데 정책이 없다"나 "정책은 바뀌었는데
이유를 모른다"가 생긴다.

## 새 표를 만들지 않은 이유

지시 상태(적용, 대체, 철회, 만료)는 정책 판의 현재 내용에서 계산할 수 있다. 상태를 따로 갱신하는
표가 생기면 매장 반환과 파기 분류에 올려야 하고, 그 작업은 자료 생애주기 묶음(R5)이 한꺼번에 한다.
지시마다 바뀌는 상태가 필요해지는 시점에 표를 추가한다.

## 멱등

감사 기록의 id는 `(테넌트, 메시지, 행동)`에서 정해진다. 같은 메시지의 같은 행동은 한 번만 기록되고,
내용이 다르면 충돌이다. 호출이 되풀이되거나 run이 새로 시작되어도 정책 판이 두 번 쌓이지 않는다.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from typing import TYPE_CHECKING, Any
from uuid import NAMESPACE_URL, UUID, uuid5

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.entities.operating_instruction import (
    SUPPORTED_DELEGATIONS,
    DelegationState,
    InstructionEffect,
    InstructionOutcome,
    InstructionScope,
    OperatingInstructionDeclaration,
    OperatingInstructionReceipt,
    delegation_state,
    plan_policy_change,
    render_delegation_context,
    resolve_delegation,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RunContext
from src.domain.services.delegation_policy import DelegationScope
from src.infrastructure.persistence.delegation_policy_repository import (
    PostgresDelegationPolicyRepository,
)
from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
from src.infrastructure.persistence.manager_agent_wakeups import PostgresManagerAgentWakeups
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now

AUDIT_ACTION = "operating_instruction.recorded"
_SEMANTIC_REVISION = 1
_INTERNAL_POLICY_REF = "manager-internal-v1"
_DELEGATING_ROLES = frozenset({"owner", "hq_admin"})


@dataclass(frozen=True)
class _Source:
    message_id: str
    body: str


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class PostgresOperatingInstructions:
    def __init__(self, wakeups: PostgresManagerAgentWakeups) -> None:
        self._wakeups, self._processing = wakeups, wakeups._inputs._processing

    @staticmethod
    def _fence(cur: Any, access: ConversationAccess) -> None:
        cur.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
            (f"{access.tenant_id}:operating-instruction",),
        )

    def _bound(self, cur: Any, context: RunContext, access: ConversationAccess) -> None:
        self._wakeups.validate_in_transaction(cur, access, context, lock=True)
        row = PostgresManagerAgentMessages._run(
            cur, context.identity.run_id, access.tenant_id, lock=True
        )
        PostgresManagerAgentMessages._require_lease(cur, row, context)
        if context.policy.delegation_policy_ref != _INTERNAL_POLICY_REF:
            raise PermissionDenied("operating instructions require their actual internal policy")

    @staticmethod
    def _source(cur: Any, context: RunContext, access: ConversationAccess) -> _Source:
        """이 run이 처리하는 점주 본인의 메시지. 보존 기간이 지났으면 근거가 없는 것이다."""

        cur.execute(
            "SELECT m.message_id::text AS message_id, c.body, c.expires_at "
            "FROM agent_conversation_messages m JOIN agent_conversation_contents c "
            "ON c.tenant_id=m.tenant_id AND c.content_id=m.content_id "
            "WHERE m.tenant_id=%s AND m.message_id=%s AND m.role='user' AND c.owner_actor_id=%s",
            (
                access.tenant_id,
                context.identity.authority_context["manager_message_id"],
                access.actor_id,
            ),
        )
        row = cur.fetchone()
        if row is None or row["expires_at"] <= db_now(cur):
            raise PermissionDenied("the owner's instruction message is unavailable")
        return _Source(row["message_id"], row["body"])

    @staticmethod
    def _existing(
        cur: Any, access: ConversationAccess, instruction_id: str
    ) -> dict[str, Any] | None:
        cur.execute(
            "SELECT diff_ref FROM audit_log WHERE tenant_id=%s AND id=%s AND action=%s",
            (access.tenant_id, instruction_id, AUDIT_ACTION),
        )
        row = cur.fetchone()
        return None if row is None else json.loads(row["diff_ref"])  # type: ignore[no-any-return]

    def record(
        self,
        context: RunContext,
        access: ConversationAccess,
        *,
        declaration: OperatingInstructionDeclaration,
        tool_call_id: str,
    ) -> OperatingInstructionReceipt:
        if access.role not in _DELEGATING_ROLES:
            raise PermissionDenied("only an owner or hq_admin can delegate by instruction")
        store_id = context.identity.store_id
        if not store_id:
            raise InvalidValue("operating instruction requires a bound store")
        supported = resolve_delegation(declaration.action)
        with self._processing._session(access) as cur:
            self._fence(cur, access)
            self._bound(cur, context, access)
            if (
                declaration.scope is InstructionScope.THIS_STORE
                and store_id not in access.authorized_store_ids
            ):
                raise PermissionDenied("the speaker cannot delegate for this store")
            source = self._source(cur, context, access)
            declaration.require_quoted_in(source.body)
            instruction_id = str(
                uuid5(
                    NAMESPACE_URL,
                    ":".join(
                        (
                            "operating-instruction",
                            access.tenant_id,
                            source.message_id,
                            str(_SEMANTIC_REVISION),
                            declaration.action,
                        )
                    ),
                )
            )
            request_hash = sha256(
                _canonical(
                    {
                        "action": declaration.action,
                        "effect": declaration.effect.value,
                        "scope": declaration.scope.value,
                        "store_id": store_id,
                        "quote": declaration.source_quote,
                    }
                ).encode()
            ).hexdigest()
            prior = self._existing(cur, access, instruction_id)
            if prior is not None:
                if prior["request_hash"] != request_hash:
                    raise ManagerContractConflict(
                        "one message states a different instruction for this action"
                    )
                return self._receipt(instruction_id, prior, supported, replayed=True)

            now = db_now(cur)
            policy_ref: dict[str, Any] = {"policy_id": None, "policy_version": None}
            outcome = InstructionOutcome.UNSUPPORTED
            if supported is not None:
                outcome = InstructionOutcome.APPLIED
                scope_kind = (
                    DelegationScope.STORE_FEATURE
                    if declaration.scope is InstructionScope.THIS_STORE
                    else DelegationScope.FEATURE
                )
                current = PostgresDelegationPolicyRepository.latest_version_in_cursor(
                    cur,
                    tenant_id=access.tenant_id,
                    scope_kind=scope_kind,
                    store_id=store_id if scope_kind is DelegationScope.STORE_FEATURE else None,
                    feature_id=supported.feature_id,
                )
                change = plan_policy_change(
                    declaration=declaration,
                    supported=supported,
                    tenant_id=access.tenant_id,
                    store_id=store_id,
                    actor_id=access.actor_id,
                    current=current,
                    now=now,
                )
                if change.policy is not None:
                    stored, _ = PostgresDelegationPolicyRepository.create_version_in_cursor(
                        cur,
                        change.policy,
                        expected_version=change.expected_version,
                        idempotency_key=f"operating-instruction:{instruction_id}:{request_hash[:16]}",
                        request_hash=request_hash,
                    )
                    policy_ref = {"policy_id": stored.policy_id, "policy_version": stored.version}
                else:
                    assert current is not None  # a no-op change always has a current version
                    policy_ref = {"policy_id": current.policy_id, "policy_version": current.version}

            record = {
                "request_hash": request_hash,
                "outcome": outcome.value,
                "action": declaration.action,
                "effect": declaration.effect.value,
                "scope": declaration.scope.value,
                "store_id": store_id,
                "feature_id": supported.feature_id if supported else None,
                "source_message_id": source.message_id,
                "source_quote": declaration.source_quote,
                "producer_run_id": context.identity.run_id,
                "tool_call_id": tool_call_id,
                **policy_ref,
            }
            cur.execute(
                "INSERT INTO audit_log(id,tenant_id,actor_id,action,target,diff_ref) "
                "VALUES (%s,%s,%s,%s,%s,%s)",
                (
                    instruction_id,
                    access.tenant_id,
                    str(UUID(access.actor_id)),
                    AUDIT_ACTION,
                    source.message_id,
                    _canonical(record),
                ),
            )
            return self._receipt(instruction_id, record, supported, replayed=False)

    @staticmethod
    def _receipt(
        instruction_id: str, record: dict[str, Any], supported: Any, *, replayed: bool
    ) -> OperatingInstructionReceipt:
        return OperatingInstructionReceipt(
            instruction_id=instruction_id,
            outcome=InstructionOutcome(record["outcome"]),
            action=record["action"],
            effect=InstructionEffect(record["effect"]),
            scope=InstructionScope(record["scope"]),
            label=supported.label if supported is not None else None,
            policy_version=record["policy_version"],
            replayed=replayed,
        )


class PostgresCurrentDelegations:
    """모델 문맥에 넣을 현재 위임 상태. 정책에서 호출마다 새로 읽는다.

    run이 만들어질 때의 스냅샷이 아니라 지금 정책을 읽는다. 말로 한 위임과 철회가 이미 돌고 있는
    run과 새 worker에 같은 값으로 보인다. 읽기 전용이며 쓰기 경로가 없다.
    """

    def __init__(
        self,
        policies: PostgresDelegationPolicyRepository,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._policies = policies
        self._clock = clock or (lambda: datetime.now(UTC))

    def context(self, access: ConversationAccess, *, store_id: str) -> str:
        if access.role not in _DELEGATING_ROLES or store_id not in access.authorized_store_ids:
            raise PermissionDenied("delegation state requires current owner access to the store")
        now = self._clock()
        states: dict[str, DelegationState] = {}
        for item in SUPPORTED_DELEGATIONS.values():
            policy = self._policies.compile(
                tenant_id=access.tenant_id,
                store_id=store_id,
                feature_id=item.feature_id,
                now=now,
                scope=GucTenantScope(access.tenant_id),
            )
            states[item.action] = delegation_state(
                item.action,
                allowed=policy.allowed_a0_actions,
                forbidden=policy.forbidden_actions,
            )
        return render_delegation_context(states)


if TYPE_CHECKING:
    from src.domain.interfaces.ports import OperatingInstructionRecorderPort

    def _recorder_satisfies_the_port(
        recorder: PostgresOperatingInstructions,
    ) -> OperatingInstructionRecorderPort:
        """타입 검사 전용. 저장소 구현이 응용 계층의 포트를 그대로 만족하는지 mypy가 확인한다."""
        return recorder
