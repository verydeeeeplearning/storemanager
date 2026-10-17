"""조회가 한도를 다 써도 답변 도구는 마지막 몫으로 남는다 (PLAN71 R1 유예 결함).

R-1 실행에서 사례 A(조회가 많은 질문)가 `max_tool_calls: 8`을 조회로 다 쓰고, 답변 도구 호출이
한도에 걸려 사용자가 답을 받지 못했다. 한도는 모델이 도구를 끝없이 돌리지 않게 하는 안전장치이므로
없애지 않는다. 대신 사용자에게 닿는 마지막 답변 호출만 정해진 작은 몫을 따로 남긴다.

- 조회 같은 일반 도구는 이전과 똑같이 한도에서 멈춘다.
- 답변 도구는 한도를 넘은 뒤에도 정해진 횟수까지만 받는다. 무한 호출 통로가 아니다.
- 한도가 0(제한 없음)이면 몫을 더하지 않는다.
"""

from __future__ import annotations

from typing import Any

from src.domain.interfaces.ports import ActionRiskTier
from src.infrastructure.kernel.policy_hook import (
    RESERVED_ANSWER_CALLS,
    StaticToolPolicyGateway,
)

from test.builders import make_policy, make_tool_call

LIMIT = 8


class CountingQuota:
    """실제 집행기와 같은 뜻으로 센다. 지금까지 받은 건수가 한도 이상이면 거절한다."""

    def __init__(self) -> None:
        self.admitted = 0
        self.limits: list[tuple[str, int]] = []

    def admit(self, call: Any, *, per_run_limit: int, tenant_daily_limit: int) -> bool:
        self.limits.append((call.tool_name, per_run_limit))
        if per_run_limit and self.admitted >= per_run_limit:
            return False
        self.admitted += 1
        return True


def gateway_and_policy(limit: int = LIMIT):
    quota = CountingQuota()
    policy = make_policy(
        allowed_tools={"state_query": "R0", "manager_answer": "R1"},
        autonomy_limits={"max_tool_calls": limit},
    )
    return StaticToolPolicyGateway(quota=quota), quota, policy


def read(index: int):
    return make_tool_call(
        "state_query",
        category="read",
        tier=ActionRiskTier.R0,
        tool_call_id=f"read-{index}",
        idempotency_key=f"read-{index}",
    )


def answer(index: int):
    return make_tool_call(
        "manager_answer",
        category="domain",
        tier=ActionRiskTier.R1,
        tool_call_id=f"answer-{index}",
        idempotency_key=f"answer-{index}",
        arguments={"text": "확인한 내용입니다."},
    )


def use_up_the_limit(gateway, policy):
    for index in range(LIMIT):
        assert gateway.authorize(read(index), policy).kind != "DENY"


def test_reads_stop_at_the_limit_exactly_as_before():
    gateway, _, policy = gateway_and_policy()
    use_up_the_limit(gateway, policy)
    denied = gateway.authorize(read(99), policy)
    assert denied.kind == "DENY" and denied.reason_code == "tool_quota_exceeded"


def test_the_answer_is_still_admitted_after_reads_used_the_whole_limit():
    gateway, _, policy = gateway_and_policy()
    use_up_the_limit(gateway, policy)
    decision = gateway.authorize(answer(1), policy)
    assert decision.kind != "DENY", decision.reason


def test_the_reserve_is_small_and_bounded():
    gateway, _, policy = gateway_and_policy()
    use_up_the_limit(gateway, policy)
    outcomes = [gateway.authorize(answer(i), policy).kind for i in range(RESERVED_ANSWER_CALLS + 2)]
    assert [kind != "DENY" for kind in outcomes] == [True] * RESERVED_ANSWER_CALLS + [False, False]


def test_a_read_cannot_borrow_the_answers_reserve():
    gateway, _, policy = gateway_and_policy()
    use_up_the_limit(gateway, policy)
    assert gateway.authorize(answer(1), policy).kind != "DENY"
    after_answer = gateway.authorize(read(100), policy)
    assert after_answer.kind == "DENY" and after_answer.reason_code == "tool_quota_exceeded"


def test_no_reserve_is_added_when_the_run_has_no_limit():
    gateway, quota, policy = gateway_and_policy(limit=0)
    policy = make_policy(
        allowed_tools={"manager_answer": "R1"},
        autonomy_limits={"max_tool_calls": 0, "max_tool_calls_per_day": 1000},
    )
    gateway.authorize(answer(1), policy)
    assert quota.limits[-1] == ("manager_answer", 0)
