"""대화 표면의 **모델 지출은 월 예산에 누적되지 않는다** — 그 공백을 등재한다 (PLAN_58 Phase 2).

## 무엇이 사실인가

`build_assistant_model_context` 는 게이트웨이를 **durable 원장 없이** 조립한다. 원장
(`PostgresModelBudgetLedger`)은 `graph_runs` 의 **살아 있는 리스**를 요구하는데(실측
2026-08-26: `run claim mismatch`), 대화 한 번은 run 이 아니라서 그것을 만족시킬 수 없다.

## 🔒 만족시키려는 시도가 더 나쁘다

질문마다 `graph_runs` 행을 만들면 조건은 충족되지만 **브리핑의 *"자동 처리 중"* 이 질문
수만큼 올라간다.** 시연 문서가 정한 출발 상태가 `자동 처리 중 0` 이고, 그것을 지키려고
전용 리셋 스크립트까지 있다(`scripts/reset_demo_runs.py`). 회계를 얻으려다 제품 화면을
거짓말하게 만드는 교환이다.

## 🔒 그래서 봉쇄는 **호출당 상한** 하나뿐이다

그것이 유일한 벽이므로 **좁아야 한다.** 이 파일은 그 상한이 조용히 넓어지는 것을 막는다.

⚠️ **이 테스트는 공백이 닫히면 빨개진다.** 그때 할 일:
  1. 누적 회계를 어디에 둘지 정한다(run 이 아닌 호출을 위한 원장 경로 또는 별도 표)
  2. 아래 `test_..._has_no_durable_ledger_yet` 를 지우고 **누적이 실제로 늘어나는**
     통합 테스트로 바꾼다
  3. 상한 단언은 **남긴다** — 회계가 생겨도 호출당 상한은 여전히 필요하다
"""

from __future__ import annotations

import ast
import inspect

from src.infrastructure import composition


def _assistant_context_source() -> str:
    return inspect.getsource(composition.build_assistant_model_context)


def test_the_per_call_ceiling_stays_narrow() -> None:
    """🔒 **유일한 벽이므로 좁게 유지한다.**

    숫자의 출처는 API 가 아니라 **우리**다([[whose-limit-is-this]]). 실측 사용량은 입력
    ~480 · 출력 ~180 토큰이고 호출당 1원이다. 아래 값은 그것의 10배 이상 여유다 —
    더 넓힐 이유가 생겼다면 그 이유를 여기 적어라.
    """
    assert composition.ASSISTANT_MAX_INPUT_TOKENS <= 8_000
    assert composition.ASSISTANT_MAX_OUTPUT_TOKENS <= 512
    assert composition.ASSISTANT_MAX_COST_KRW <= 50


def test_the_ceiling_actually_reaches_the_budget() -> None:
    """🔒 상한이 **선언만 되고 안 쓰이는 것**을 막는다.

    상수를 만들어 놓고 `TokenBudget` 에 안 넣으면 이 파일의 다른 단언은 전부 공허하다 —
    값은 좁은데 아무 데도 안 걸려 있다([[hard-fail-default-needs-a-supplier]]).
    """
    tree = ast.parse(inspect.cleandoc(_assistant_context_source()))
    referenced = {
        node.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Name) and node.id.startswith("ASSISTANT_MAX_")
    }
    assert referenced == {
        "ASSISTANT_MAX_INPUT_TOKENS",
        "ASSISTANT_MAX_OUTPUT_TOKENS",
        "ASSISTANT_MAX_COST_KRW",
    }, f"상한 셋 중 실제로 쓰이는 것은 {sorted(referenced)} 뿐이다"


def test_the_assistant_gateway_has_no_durable_ledger_yet() -> None:
    """⚠️ **의도된 부재를 단언한다** — 채워지면 여기가 빨개지고 위 docstring 이 다음 단계다.

    🥇 판정은 주석이 아니라 **호출 모양**으로 한다: `build_model_gateway()` 에 인자를
       하나라도 넘기면 `conn_factory` 가 붙고 그 순간 원장이 배선된다(실측: 첫 판본이
       `conn_factory` 를 넘겨 전 호출이 `run claim mismatch` 로 막혔다).
    """
    tree = ast.parse(inspect.cleandoc(_assistant_context_source()))
    gateway_calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "build_model_gateway"
    ]
    assert len(gateway_calls) == 1, (
        f"`build_model_gateway` 호출이 {len(gateway_calls)}건이다 — 이 단언은 정확히 "
        "하나를 전제한다(0건이면 공허하게 통과한다)."
    )
    call = gateway_calls[0]
    assert not call.args and not call.keywords, (
        "게이트웨이에 인자가 붙었다. `conn_factory` 를 넘기면 durable 원장이 붙고, "
        "대화는 run 이 아니라서 `run claim mismatch` 로 **전 호출이 막힌다**. "
        "누적 회계를 붙이려면 이 파일 머리말의 3단계를 따르라."
    )
