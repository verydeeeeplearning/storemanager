"""우리가 API 보다 더 조이고 있지 않은지 본다 (사용자 지시 2026-08-19).

## 지시가 무엇이었나

> "CONTEXT LENGTH도 API에서 제약을 걸어둔게 아니면 너가 임의로 더 STRICT 하게 걸지마"

토큰 상한에는 두 종류가 있다. **공급자가 거는 것**과 **우리가 고른 것**이다. 앞의 것은
지켜야 하고 뒤의 것은 근거가 있어야 한다. 2026-08-19 실측 전까지 이 레포의 값들은
뒤엣것이었고 근거가 없었다.

## 🔒 아래 숫자는 API 가 **직접 말한** 값이다 — 문서에서 옮겨 적은 것이 아니다

과대한 `max_tokens` 를 보내고 거절 메시지를 읽었다:

    DeepSeek  max_tokens=500_000 → 400
      "Invalid max_tokens value, the valid range of max_tokens is [1, 393216]"
    OpenAI    max_completion_tokens=999_999 → 400
      "This model supports at most 16384 completion tokens"

⚠️ **문맥창(입력)은 같은 강도의 증거가 아니다.** 1M 은 공급자 *문서* 값이고, 실제로
1M 토큰을 밀어 넣어 확인하지는 않았다(비용·시간). 출력 상한만 실측이다 — 두 근거의
강도가 다르다는 것을 여기 적어 둔다.

## 이 테스트가 막는 것

숫자가 **조용히 되돌아가는 것**이다. 자름은 실패로 보이지 않는다 — 잘린 응답은 오류가
아니라 **짧은 정답처럼** 보이고, 그래서 상한을 낮춰도 아무 테스트도 빨개지지 않는다.
누군가 다시 조이려면 이 파일을 고쳐야 하고, 그러면 근거를 함께 적게 된다.
"""

from __future__ import annotations

import pytest
from src.infrastructure.model.deepseek_provider import DEFAULT_MAX_COMPLETION_TOKENS
from src.infrastructure.policy.postgres_policy_provider import (
    _DEFAULT_BUDGET_CAPS as PG_CAPS,
)
from test.support.static_policy_provider import (
    _DEFAULT_BUDGET_CAPS as STATIC_CAPS,
)

# 실측값(위 docstring 의 거절 메시지). 바꾸려면 다시 재고 근거를 갱신하라.
DEEPSEEK_API_MAX_OUTPUT_TOKENS = 393_216
DEEPSEEK_DOCUMENTED_CONTEXT_TOKENS = 1_000_000


def test_the_deepseek_output_cap_is_the_api_ceiling_not_a_number_we_picked() -> None:
    assert DEFAULT_MAX_COMPLETION_TOKENS == DEEPSEEK_API_MAX_OUTPUT_TOKENS, (
        "출력 상한이 API 가 말한 값과 다르다. 낮추려면 왜인지 적어라 — 예전 값 16,384 는 "
        "API 허용치의 4% 였고 근거가 없었다. 잘린 응답은 오류가 아니라 짧은 정답으로 보인다."
    )


def test_neither_policy_provider_tightens_below_the_api() -> None:
    """두 프로바이더를 **함께** 본다 — 하나만 고치면 조립 경로에 따라 값이 갈린다."""
    for name, caps in (("postgres", PG_CAPS), ("static", STATIC_CAPS)):
        # ⚠️ **호출당** 상한이 API 상한과 같아야 한다. 예전엔 이 키가 하나였는데,
        #    같은 숫자가 누적 상한 노릇도 해서 런당 모델 호출이 1회로 묶여 있었다
        #    (PLAN_52 실측). 여기서 보는 것은 *"우리가 API 보다 조이지 않았는가"* 이고
        #    그 질문의 대상은 호출당 값이다.
        assert caps["max_output_tokens_per_call"] == DEEPSEEK_API_MAX_OUTPUT_TOKENS, (
            f"{name} 프로바이더의 호출당 출력 예산이 API 상한과 다르다"
        )
        assert caps["max_input_tokens"] == DEEPSEEK_DOCUMENTED_CONTEXT_TOKENS, (
            f"{name} 프로바이더의 입력 예산이 문맥창과 다르다"
        )
        # 🔒 누적이 호출당보다 작으면 한 번의 호출조차 못 들어간다.
        assert caps["max_output_tokens"] > caps["max_output_tokens_per_call"], (
            f"{name}: 누적 출력 상한이 호출당 상한 이하다 — 런이 모델을 여러 번 못 부른다"
        )


def test_the_two_providers_agree_on_every_cap() -> None:
    """🔒 값이 갈리면 **조립 경로에 따라 예산이 달라진다** — 재현이 안 되는 종류의 버그다."""
    assert dict(PG_CAPS) == dict(STATIC_CAPS)


def test_runaway_brakes_survived_the_uncapping() -> None:
    """⚠️ 비용 상한을 풀었으므로 **퇴행 감지기가 유일한 제동**이다. 값이 아니라 동작을 잰다.

    이것까지 무한대로 두면 망가진 루프가 무한히 돈다. 비용 상한 해제와 퇴행 감지는
    다른 질문이라, 전자를 풀었다고 후자를 없애지 않았다는 것을 고정한다.

    🔴 예전 시험은 두 값이 `0 < x < 10_000` 인지만 봤다. 그 값을 읽어 run 을 멈추는 코드가 `src` 에
    없었는데도 초록이었다(PLAN_70 D-15). 지금은 두 공급자의 값으로 `RunawayBrakeMiddleware` 를
    만들어 같은 호출을 되풀이하는 run 이 실제로 멈추는 호출 수를 센다.
    """
    from collections.abc import Callable

    from langchain.agents import create_agent
    from langchain_core.tools import StructuredTool
    from src.domain.agents.errors import (
        NoProgressLimitReachedError,
        RepeatedToolCallLimitReachedError,
    )
    from src.domain.interfaces.ports import RuntimeControlKnobs
    from src.infrastructure.agents.middleware.runaway_brake import RunawayBrakeMiddleware
    from test.support.models import ScriptedChatModel, final_message, tool_call_message

    def calls_before_stop(
        brake: RunawayBrakeMiddleware, result: Callable[[int], str], error: type[Exception]
    ) -> int:
        executed: list[int] = []

        def probe(query: str) -> str:
            executed.append(1)
            return result(len(executed))

        script = [tool_call_message("probe", {"query": "같은 질의"}, f"c{n}") for n in range(100)]
        agent = create_agent(
            model=ScriptedChatModel(responses=[*script, final_message("끝")], calls=[]),
            tools=[StructuredTool.from_function(func=probe, name="probe", description="조회")],
            middleware=[brake],
        )
        with pytest.raises(error):
            agent.invoke(
                {"messages": [{"role": "user", "content": "조회"}]}, {"recursion_limit": 500}
            )
        return len(executed)

    for name, caps in (("postgres", PG_CAPS), ("static", STATIC_CAPS)):
        for key in ("max_no_progress_turns", "max_repeated_tool_calls", "max_turns"):
            assert 0 < caps[key] < 10_000, (
                f"{name}.{key} 가 제동 역할을 못 한다 — 예산을 푼 지금 이것이 남은 방어다"
            )
        brake = RunawayBrakeMiddleware.from_control(
            RuntimeControlKnobs(
                max_no_progress_turns=caps["max_no_progress_turns"],
                max_repeated_tool_calls=caps["max_repeated_tool_calls"],
            )
        )
        assert (
            calls_before_stop(brake, lambda _n: "같은 결과", NoProgressLimitReachedError)
            == (caps["max_no_progress_turns"])
        ), f"{name}: 같은 호출·같은 결과가 정책 값에서 멈추지 않는다"
        assert (
            calls_before_stop(brake, lambda n: f"결과 {n}", RepeatedToolCallLimitReachedError)
            == (caps["max_repeated_tool_calls"])
        ), f"{name}: 같은 호출 반복이 정책 값에서 멈추지 않는다"
