"""한 런이 모델을 **여러 번** 부를 수 있는가 (PLAN_52 Phase 3 · 실측 2026-08-19).

## 🔴 무엇이 막혀 있었나

실 워커 조립으로 추출 LLM 을 세 번 불렀더니:

    호출 1: OK
    호출 2: 차단 — remaining model budget exhausted
    호출 3: 차단

원인은 **한 숫자가 두 질문에 답하는 것**이다. `budget_caps["max_output_tokens"]` 가

  1. *"한 번에 얼마나 뱉을 수 있나"* (게이트웨이 admission — `_admission` 이 호출마다
     이 값 **전액**을 최악값으로 예약한다)
  2. *"런 전체가 얼마나 뱉을 수 있나"* (원장 누적 상한)

둘 다에 답한다. 두 값이 같으면 첫 호출이 누적 상한을 통째로 예약하므로 **두 번째 호출이
들어갈 자리가 영원히 없다.** 정산해도 소용없다 — 다음 호출이 다시 상한 전액을 요구한다.

⚠️ 이것은 2026-08-19 의 토큰 상한 인상이 만든 것이 **아니다.** 그전 값(40,000)에서도 두
숫자는 같았다. 숫자만 커졌지 등식은 그대로였다.

🔒 인입만의 문제도 아니다 — `application/run_context.py` 가 에이전트 런의 `TokenBudget`
을 **같은 세 키에서** 만든다. 그래서 이 파일은 두 조립을 함께 본다.
"""

from __future__ import annotations

from src.domain.interfaces.ports import TokenBudget
from src.infrastructure.model.budget_ledger import InMemoryModelBudgetLedger
from test.builders import make_identity, make_model_request, make_model_usage, make_policy

_MODEL = "deepseek-v4-flash"


def _calls_that_fit(
    caps: dict[str, int], *, per_call_output: int, attempts: int, actual_output: int = 300
) -> int:
    """게이트웨이가 하는 것과 **같은 예약**으로 몇 번이나 통과하는지 센다.

    `_admission` 은 출력에 대해 호출당 상한 전액을 최악값으로 예약한다(embedding 제외).
    그 규칙을 여기 그대로 옮겨 재현한다 — 원장 산술만 분리해 보기 위함이다.
    """
    policy = make_policy(
        budget_caps=caps, provider_allowlist=("deepseek",), allowed_models=(_MODEL,)
    )
    budget = TokenBudget(
        max_input_tokens=caps["max_input_tokens"],
        max_output_tokens=per_call_output,
        max_cost_krw=caps["max_cost_krw"],
    )
    identity = make_identity(model_name=_MODEL)
    ledger = InMemoryModelBudgetLedger()
    passed = 0
    for index in range(attempts):
        request = make_model_request(
            purpose="agent_turn",
            model_route="identity",
            request_id=f"call-{index}",
            provider_allowlist=("deepseek",),
            identity=identity,
        )
        if not ledger.reserve(
            request,
            policy,
            budget,
            estimator_version="utf8-json-bytes-v1",
            estimated_input_tokens=200,
            reserved_output_tokens=per_call_output,
            reserved_cost_krw=10,
        ).allowed:
            return passed
        passed += 1
        ledger.settle(
            request,
            make_model_usage(model_name=_MODEL, input_tokens=200, output_tokens=actual_output),
        )
    return passed


def test_a_run_can_call_the_model_more_than_once() -> None:
    """🚨 **정본 RED** — 실 워커에서 잰 그 상황이다."""
    from src.infrastructure.policy.static_policy_provider import _DEFAULT_BUDGET_CAPS

    caps = dict(_DEFAULT_BUDGET_CAPS)
    fits = _calls_that_fit(caps, per_call_output=caps["max_output_tokens_per_call"], attempts=8)

    assert fits >= 8, (
        f"런당 모델 호출이 {fits}회에서 막힌다 — 호출당 상한과 누적 상한이 같은 숫자다.\n"
        f"  호출당 max_output_tokens_per_call={caps['max_output_tokens_per_call']:,}\n"
        f"  누적   max_output_tokens={caps['max_output_tokens']:,}"
    )


def test_the_cumulative_cap_is_still_a_real_backstop() -> None:
    """🔒 양성 대조 — 넓히는 것이 **없애는 것**이 되면 runaway 를 못 막는다.

    ⚠️ 누적은 **정산된 실사용**을 센다(예약이 아니라). 처음엔 예약을 셀 거라 넘겨짚고
    기대값을 틀리게 적었다 — 실제로 돌려 보고 알았다. 그래서 여기서는 실사용을 크게
    잡아야 상한이 실제로 물린다. 작은 실사용으로는 수십 회가 들어간다.
    """
    caps = {"max_input_tokens": 1_000_000, "max_output_tokens": 30_000, "max_cost_krw": 100_000}

    fits = _calls_that_fit(caps, per_call_output=10_000, attempts=10, actual_output=10_000)
    assert fits == 3, (
        f"누적 상한이 막지 않는다 — 10,000 씩 쓰면 3회에서 30,000 이 찬다 (실제 {fits})"
    )


def test_every_budget_built_from_policy_caps_uses_the_per_call_ceiling() -> None:
    """🔒 조립이 여럿인데 하나만 고치면 나머지가 조용히 1회로 남는다.

    규칙은 **caps 에서 읽는 것**에만 적용된다. 리터럴로 손조립한 예산은 대상이 아니다 —
    그런 정책은 `budget_caps` 가 없어서 원장이 누적 집행을 하지 않기 때문이다
    (`_policy_caps` 가 `None` 을 돌려주면 legacy 분기로 빠진다).

    ⚠️ 소비자를 **바깥에서 열거**한다 — 목록을 지어내면 검사가 아니라 정의다.
    """
    import ast
    from pathlib import Path as _Path

    repo = _Path(__file__).resolve().parents[3]
    sources = {
        "application/run_context.py": repo / "src/application/run_context.py",
        "infrastructure/composition/parts.py": repo / "src/infrastructure/composition/parts.py",
        "infrastructure/composition/runtime.py": repo / "src/infrastructure/composition/runtime.py",
    }
    checked = 0
    for label, path in sources.items():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        budgets = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "TokenBudget"
        ]
        assert budgets, f"{label}: TokenBudget 조립을 하나도 못 찾았다 — 센서가 눈멀었다"
        for call in budgets:
            output = next((kw.value for kw in call.keywords if kw.arg == "max_output_tokens"), None)
            assert output is not None, f"{label}: TokenBudget 에 max_output_tokens 가 없다"
            # caps 에서 읽는 것만 대상이다. 형태는 `caps[...]` 든 `caps.get(...)` 든
            # 상관없다 — ⚠️ 레거시 스냅샷 폴백 때문에 후자가 생겼고, `Subscript` 만
            # 보던 센서가 그때 **조용히 0건을 검사**했다(리팩터가 센서를 실명시킨 그 모양).
            # 아래 `checked >= 2` 하한이 그것을 잡아 줬다.
            if not any(
                isinstance(node, ast.Name) and node.id == "caps" for node in ast.walk(output)
            ):
                continue  # 리터럴 손조립 — 누적 집행 밖이다(아래 전제 단언이 지킨다)
            checked += 1
            assert "max_output_tokens_per_call" in ast.dump(output), (
                f"{label}: TokenBudget.max_output_tokens 가 누적 상한을 그대로 쓴다 "
                "— 이 조립의 런은 모델을 1회만 부른다"
            )
    assert checked >= 2, f"caps 기반 조립을 {checked}개만 봤다 — 열거가 좁아졌다(리팩터 흔적)"


def test_the_hand_built_vision_budget_is_exempt_for_a_reason() -> None:
    """면제의 **전제**를 단언한다 — 전제가 바뀌면 면제도 바뀌어야 한다.

    OKF vision 정책은 `budget_caps` 가 비어 있어서 원장이 누적 집행을 하지 않는다.
    누군가 거기 caps 를 넣는 순간 vision 도 "런당 1회" 병에 걸리므로, 그때 이 테스트가
    먼저 빨개져 위 센서를 확장하라고 말해야 한다.
    """
    import ast

    from src.infrastructure.composition import build_okf_openai_vision  # noqa: F401
    from src.infrastructure.model.budget_ledger import _policy_caps
    from test.support.composition_source import composition_trees

    vision = next(
        node
        for _path, _source, tree in composition_trees()
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "build_okf_openai_vision"
    )
    snapshots = [
        node
        for node in ast.walk(vision)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "PolicySnapshot"
    ]
    assert snapshots, "vision 정책 조립을 못 찾았다 — 센서가 눈멀었다"
    for snapshot in snapshots:
        assert not any(kw.arg == "budget_caps" for kw in snapshot.keywords), (
            "vision 정책에 budget_caps 가 생겼다 — 이제 누적 집행 대상이므로 "
            "TokenBudget 도 호출당 상한을 써야 한다(위 센서를 확장하라)"
        )
    assert _policy_caps is not None  # 면제 근거가 되는 함수가 실재하는지
