"""전환 **전에** 스텁으로 도는 것을 막는다 (PLAN_61 Phase 9.1).

## 🔴 왜 보안 경계인가

Phase 3 이 엔진을 세웠지만 그 15건은 **전부 대역**이다(`FakeModelGateway`·`InMemorySaver`·
손으로 쓴 센서/정책/outbox). 실 모델 호출은 0회였다. 그 상태의 엔진을 제품 경로에 꽂으면
**조용히 PASS 를 내는 판정기**가 점주의 매장에 선다 — 장애가 아니라 거짓 초록이다.

## 🥇 둘째 단언이 핵심이다 — 등록되지 않은 도구는 **조용히 아무것도 안 한다**

`ToolPolicyGateway` 는 등록부에 없는 이름을 **언제나 DENY** 한다. 엔진은 그것을
*"집행이 없었다"* 로 지나가므로, 화면에는 판정이 뜨는데 **아무 일도 일어나지 않는다.**
Phase 3 이 `ActionBinding` 의 기본값을 지운 이유가 정확히 그것이다
([[hard-fail-default-needs-a-supplier]]).

🔒 이름만 맞추는 것으로는 부족하다. `category`·`action_risk_tier` 가 등록부와 어긋나면
**같은 도구가 다른 권한으로 선언된다** — `notify`(R2) 를 `read`(R0) 로 적으면 승인 게이트를
지나지 않는다. 이름·범주·위험도 셋을 함께 본다([[list-agreement-is-not-correctness]]).
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ActionRiskTier

pytestmark = [pytest.mark.security]

_REGISTERED = "notify_in_app"


def _binding(**overrides: Any) -> Any:
    from src.infrastructure.agents.work_engine import ActionBinding

    base: dict[str, Any] = {
        "tool_name": _REGISTERED,
        "category": "notify",
        "action_risk_tier": ActionRiskTier.R2,
        "args_schema_ref": "schema:notify_in_app",
        "target": "owner",
    }
    base.update(overrides)
    return ActionBinding(**base)


def _judges() -> dict[str, Any]:
    from src.domain.value_objects.maturity import Maturity
    from src.infrastructure.agents.work_engine import Verdict

    def judge(job: Any) -> Any:
        return Verdict(
            item_id="x", status="pass", maturity=Maturity.M0, asserted=False, projection={}
        )

    return {"exe01": judge}


def _build(**overrides: Any) -> Any:
    """제품 경로 조립. 🔒 대역을 **받지 않는 것**이 이 함수의 일이다."""
    from src.infrastructure.agents.work_engine_cutover import build_product_work_engine

    kwargs: dict[str, Any] = {
        "model_gateway": object(),
        "policy": object(),
        "sensors": {"exe01": lambda _job: {}},
        "compute_tools": {},
        "judges": _judges(),
        "approved_outbox": object(),
        "checkpointer": object(),
        "action": _binding(),
    }
    kwargs.update(overrides)
    return build_product_work_engine(**kwargs)


# ── 9.1 첫째: 판정자가 없으면 구동하지 않는다 ─────────────────────────────


def test_cutover_refuses_a_judge_that_never_calls_the_model() -> None:
    """🔴 판정자 매핑이 비면 구동을 거부한다 — **조용히 PASS 를 내지 않는다.**

    ⚠️ 빈 매핑으로도 그래프는 컴파일된다. 그러면 `judge` 노드가 아무 판정도 못 내고
    엔진은 정상 종료한다 — 그 run 은 *"볼 것이 없었다"* 와 글자 하나 다르지 않다
    ([[zero-firings-looks-like-idle]]).
    """
    with pytest.raises(InvalidValue, match="판정자"):
        _build(judges={})


# ── 9.1 둘째(핵심): 등록되지 않은 도구는 조용히 아무것도 안 한다 ──────────


def test_cutover_refuses_an_unregistered_action_tool() -> None:
    """🥇 `ActionBinding.tool_name` 이 도구 등록부에 없으면 **조립이 죽는다.**

    🔴 안 막으면 정책 게이트웨이가 그 이름을 언제나 DENY 하고 엔진은 *"집행이 없었다"* 로
    조용히 지나간다. 화면에는 판정이 뜨는데 아무 일도 일어나지 않는다.
    """
    with pytest.raises(InvalidValue, match="등록"):
        _build(action=_binding(tool_name="work_engine_act"))


def test_cutover_refuses_a_tool_declared_with_the_wrong_category() -> None:
    """🔒 이름만 맞추는 것으로는 부족하다 — **같은 도구를 다른 권한으로** 선언할 수 있다.

    `notify`(R2) 를 `read`(R0) 로 적으면 그 집행은 승인 게이트를 지나지 않는다. 그리고
    그 차이는 화면에 **아무 흔적도 남기지 않는다.**
    """
    with pytest.raises(InvalidValue, match="범주|category"):
        _build(action=_binding(category="read"))


def test_cutover_refuses_a_tool_declared_with_the_wrong_risk_tier() -> None:
    """🔒 위험도도 같다 — 낮춰 적으면 승인 임계가 함께 낮아진다."""
    with pytest.raises(InvalidValue, match="위험도|risk"):
        _build(action=_binding(action_risk_tier=ActionRiskTier.R0))


# ── 양성 대조 ─────────────────────────────────────────────────────────────


def test_a_correctly_declared_binding_passes_the_guard() -> None:
    """🔒 **양성 대조.** 가드가 전부 거부하면 위 단언들은 아무것도 증명하지 않는다.

    ⚠️ 여기서는 그래프 컴파일까지 가지 않는다 — 이 테스트가 재는 것은 **가드**이지
    LangGraph 조립이 아니다.
    """
    from src.infrastructure.agents.work_engine_cutover import verify_cutover_bindings

    # 예외가 없으면 통과다.
    verify_cutover_bindings(judges=_judges(), action=_binding())
