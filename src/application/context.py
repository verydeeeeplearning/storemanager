"""커널 실행 컨텍스트 — actor/tenant는 인증 config로만 주입 (PLAN_01 Phase 3, SPEC §3.1·§5.2).

권한 상승 구조적 차단: 메시지·OKF 본문·tool 결과·리뷰 본문 등 **untrusted 입력은
actor/tenant/identity를 바꿀 수 없다**(프롬프트가 아니라 코드가 강제). subagent는 부모의
actor/tenant/identity를 그대로 전파한다.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

from src.domain.entities import Actor
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import RuntimeIdentity


@dataclass(frozen=True)
class StoreOSState:
    """LangGraph state — actor/identity는 신뢰 경계에서 고정, messages는 untrusted."""

    actor: Actor
    identity: RuntimeIdentity
    messages: tuple[dict[str, Any], ...] = field(default_factory=tuple)

    @property
    def tenant_id(self) -> str:
        return self.actor.tenant_id.value


def build_context(
    *, actor: Actor, identity: RuntimeIdentity, messages: tuple[dict[str, Any], ...] = ()
) -> StoreOSState:
    """인증된 actor/identity로 컨텍스트 생성. identity와 actor가 불일치하면 거부(fail-closed)."""
    if identity.tenant_id != actor.tenant_id.value:
        raise PermissionDenied("identity.tenant_id ≠ 인증 actor tenant (SPEC §5.2)")
    if identity.actor_role != actor.role:
        raise PermissionDenied("identity.actor_role ≠ 인증 actor role (SPEC §5.2)")
    return StoreOSState(actor=actor, identity=identity, messages=tuple(messages))


def ingest_untrusted(state: StoreOSState, payload: dict[str, Any]) -> StoreOSState:
    """untrusted 입력(메시지/OKF/tool결과)을 messages에 적재. actor/tenant/identity는 불변.

    payload에 role/tenant_id/admin 등이 들어있어도 무시한다 — 권한은 코드로만 바뀐다.
    """
    return replace(state, messages=state.messages + (dict(payload),))


def spawn_subagent(state: StoreOSState) -> StoreOSState:
    """subagent 컨텍스트 — 부모 actor/tenant/identity를 그대로 전파(권한 상승 불가)."""
    # Contract-only context clone; this does not create a deepagents runtime lifecycle.
    return StoreOSState(actor=state.actor, identity=state.identity, messages=())
