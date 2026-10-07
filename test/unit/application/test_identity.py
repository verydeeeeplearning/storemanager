"""RuntimeIdentity 생성 (actor/session/run/version 식별자).

PLAN: PLAN_01 Phase 3 · 진단 S1 · PLAN_70 Phase 2 C7b. in-memory(DB 불요).

부모 identity 가 하위 에이전트로 전파되는지는 예전에 `application/context.py` 의
`spawn_subagent` 로 쟀으나, 그 모듈은 호출처가 없어 2026-10-07 PLAN_70 에서 지웠다.
전파의 실경로 시험은 `test/security/test_run_context_authority.py`(MON-03 자식 작업이
부모 run 의 identity 에 묶임)와 `test/integration/test_run_context_resolver.py` 다.
"""

from test.builders import make_identity

_A = "11111111-1111-1111-1111-111111111111"


def test_runtime_identity_has_required_fields():
    idn = make_identity(tenant_id=_A, actor_role="tenant")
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
