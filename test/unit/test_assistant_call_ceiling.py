"""대화 표면의 **호출당 상한** — 유일한 벽이므로 좁아야 한다 (PLAN_58 Phase 2 · PLAN_60 P5.3).

## ✅ 이 파일이 등재하던 공백은 닫혔다 (2026-08-29)

원래 여기 적혀 있던 사실은 *"대화 지출이 월 예산에 누적되지 않는다"* 였다. 그리고 그
문장은 **다른 경로는 누적된다**는 뜻으로 읽혔는데, 실측하면 아니었다 — run 경로도 아무도
월 단위로 합산하지 않았다. 정본은 이제 `test_monthly_budget_accounting.py` 다.

닫은 방법은 이 파일이 적어 둔 함정을 피해 갔다: `graph_runs` 행을 만들지 **않고**
(만들면 브리핑의 *"자동 처리 중"* 이 질문 수만큼 올라간다) run 없는 호출 전용 원장
`model_spend_events`(0096)를 두고 대시보드가 두 원천을 합산한다.

## 🔒 그래도 상한은 남는다

회계는 **쌓는 것**이지 **막는 것**이 아니다. 월 지출로 막는 자리는 여전히 없으므로
(`test_monthly_budget_accounting.test_cost_still_blocks_nothing` 이 그 부재를 지킨다)
호출당 상한이 지금도 **유일한 벽**이다. 이 파일은 그 벽이 조용히 넓어지는 것을 막는다.
"""

from __future__ import annotations

import ast
import inspect
import re
from pathlib import Path

from src.infrastructure import composition


def _assistant_context_source() -> str:
    return inspect.getsource(composition.build_assistant_model_context)


def test_the_per_call_ceiling_stays_narrow() -> None:
    """🔒 **유일한 벽이므로 좁게 유지한다.**

    숫자의 출처는 API 가 아니라 **우리**다([[whose-limit-is-this]]).

    🔴 **출력 상한을 512 → 2,048 로 넓혔다** (2026-08-29, 실측). 이 docstring 이
       *"더 넓힐 이유가 생겼다면 그 이유를 여기 적어라"* 라고 했고, 이유가 생겼다:

       `max_tokens` 는 답변 길이가 아니라 **추론 토큰까지 합친 상한**이다. v4-flash 는
       문장 생성 프롬프트에서 추론에 186~1,059 토큰을 쓴다(6회 실측). 512 로 자르면
       모델이 **본문을 한 글자도 내기 전에** 잘리고 결과는 **빈 응답**이다 —
       cap 없이 0/6, cap 512 로 2/6 이 비었고 잘린 호출은 전부 `output_tokens=512`.

    ⚠️ 그 실패는 조용하다: 빈 응답 → 결정론적 문장으로 저하 → **화면은 멀쩡하다.**

    🔒 **돈의 벽은 안 넓혔다.** 입력 509 · 출력 2,048 = **4원**이고 호출당 상한은
       여전히 50원이다. 답변 길이는 `model_phrasing._MAX_CHARS`(400자)가 잡는다 —
       토큰 상한은 애초에 길이를 재는 자가 아니었다.
    """
    assert composition.ASSISTANT_MAX_INPUT_TOKENS <= 8_000
    assert composition.ASSISTANT_MAX_OUTPUT_TOKENS <= 2_048
    # 🔒 **여기가 진짜 벽이다.** 위 둘을 넓혀도 이것이 남는 한 질문 하나가 월 예산을
    #    통째로 쓸 수 없다. 이 값을 올리려면 근거가 훨씬 무거워야 한다.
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


def test_the_assistant_gateway_settles_into_the_runless_ledger() -> None:
    """🔒 **원장이 붙었는지 호출 모양으로 본다** (PLAN_60 P5.3).

    🔴 여기 `conn_factory` 를 그대로 넘기면 안 된다 — 그러면 `PostgresModelBudgetLedger`
       가 붙고 `graph_runs` 의 살아 있는 리스를 요구해 **전 호출이 `run claim mismatch`**
       로 막힌다(실측 2026-08-26, 이 파일의 첫 판본이 정확히 그랬다). 붙어야 하는 것은
       run 없는 호출 전용 원장이다.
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
    assert not call.args, (
        "게이트웨이에 위치 인자가 붙었다 — 첫 인자는 `conn_factory` 이고 그것을 넘기면 "
        "durable run 원장이 붙어 대화가 `run claim mismatch` 로 전부 막힌다."
    )
    keywords = {keyword.arg for keyword in call.keywords}
    assert keywords == {"budget_ledger"}, (
        f"게이트웨이에 넘기는 인자가 {sorted(keywords)} 다 — `budget_ledger` 하나여야 한다."
    )
    ledger = call.keywords[0].value
    assert (
        isinstance(ledger, ast.Call)
        and isinstance(ledger.func, ast.Name)
        and ledger.func.id == "PostgresRunlessSpendLedger"
    ), "붙은 원장이 run 없는 호출용이 아니다 — run 원장을 넘기면 대화가 전부 막힌다"


class _SentinelLedger:
    """`ModelBudgetLedger` 자리에 꽂히는 표식 — 호출되지 않고 **동일성만** 확인한다."""

    def reserve(self, *args: object, **kwargs: object) -> object:  # pragma: no cover - 미호출
        raise AssertionError("이 테스트는 조립만 본다")

    def settle(self, *args: object, **kwargs: object) -> None:  # pragma: no cover - 미호출
        raise AssertionError("이 테스트는 조립만 본다")


def test_an_injected_ledger_actually_reaches_the_gateway() -> None:
    """🔴 **호출 모양이 맞아도 값이 도착하지 않을 수 있다** (실측 2026-08-29).

    바로 위 단언은 소스를 읽는다 — 호출부에 `budget_ledger=` 가 적혀 있기만 하면 초록이다.
    그런데 `build_model_gateway` 안에서 그 대입이 `if conn_factory is not None:` **안**에
    있었고, 대화 경로는 `conn_factory` 를 일부러 넘기지 않으므로 주입한 원장이 **조용히
    버려졌다.** 적힌 것과 도는 것이 갈렸고 그 자리를 소스 센서는 볼 수 없다
    ([[wiring-exists-vs-wiring-runs]]).

    ⚠️ 증상은 오류가 아니라 **빈 표**다 — `model_spend_events` 에 행이 안 생기고
       대시보드의 이번 달 사용액이 계속 0 이다. 그것은 *"아직 안 썼다"* 와 같은 화면이다.
    """
    sentinel = _SentinelLedger()
    gateway = composition.build_model_gateway(budget_ledger=sentinel)
    assert getattr(gateway, "budget_ledger", None) is sentinel, (
        "주입한 원장이 게이트웨이에 도착하지 않았다 — 호출부는 옳은데 조립이 버린다"
    )


def test_the_live_probe_measures_the_production_ceiling() -> None:
    """🔴 **대역이 운영보다 좁으면 그 측정은 운영에 대해 아무 말도 안 한다.**

    라이브 프로브가 상한을 손으로 적고 있었다(`max_output_tokens=512`). 그래서 그것이
    재던 것은 운영이 아니라 **그 숫자의 세계**였고, 상한을 넓힌 뒤에도 프로브는 계속
    옛 세계를 재고 있었을 것이다 — 그러면 *"고쳤는데 왜 그대로지"* 로 남는다.

    🔒 그래서 프로브는 상수를 **참조**해야 한다. 손으로 적은 숫자가 다시 들어오면 여기서
       빨개진다.
    """
    probe = (
        Path(__file__).resolve().parents[2]
        / "test"
        / "e2e"
        / "agents"
        / "test_assistant_phrasing_live.py"
    ).read_text(encoding="utf-8")
    assert "composition.ASSISTANT_MAX_OUTPUT_TOKENS" in probe, (
        "라이브 프로브가 운영 상한을 참조하지 않는다 — 그 측정은 운영에 대한 진술이 아니다"
    )
    assert not re.search(r"max_output_tokens=\d", probe), (
        "라이브 프로브에 손으로 적은 출력 상한이 있다 — 상수를 참조하라"
    )
