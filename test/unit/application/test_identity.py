"""RuntimeIdentity 생성·전파 (actor/session/run/version 식별자).

PLAN: PLAN_01 Phase 3 · 진단 S1. in-memory(DB 불요).
"""

from src.application.context import build_context, spawn_subagent
from src.domain.entities import Actor
from src.domain.value_objects import Role, TenantId

from test.builders import make_identity

_A = "11111111-1111-1111-1111-111111111111"


def _state():
    actor = Actor(id="actor-1", role=Role.TENANT, tenant_id=TenantId(_A))
    identity = make_identity(tenant_id=_A, actor_role="tenant")
    return build_context(actor=actor, identity=identity)


def test_runtime_identity_has_required_fields():
    state = _state()
    idn = state.identity
    # actor/session/run/trace/version 식별자가 모두 채워져 전파 가능해야 함
    for fieldname in (
        "actor_id",
        "session_id",
        "run_id",
        "trace_id",
        "event_id",
        "graph_version",
        "prompt_version",
        "agent_version",
        "policy_version",
    ):
        assert getattr(idn, fieldname)


def test_runtime_identity_propagates_to_subagent():
    state = _state()
    sub = spawn_subagent(state)
    # subagent는 동일 identity(같은 run/trace/tenant)를 carry
    assert sub.identity == state.identity
    assert sub.identity.run_id == state.identity.run_id
    assert sub.identity.tenant_id == _A
    assert sub.actor == state.actor
