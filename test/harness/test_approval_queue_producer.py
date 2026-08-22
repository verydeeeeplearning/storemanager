"""승인 대기열에 **행을 만드는 것이 무엇인가** (PLAN_54 C3 Phase 3·4).

## 무엇이 있었나

`approval_requests` 가 운영에서 0행이었고, 검토함은 그래서 언제나 비어 있었다. 진단이
어려운 이유는 **조각이 전부 있었기** 때문이다 — `ApprovalBoundExecutor`(도너 집행
접합부)·`PostgresApprovalStager`(멱등 승인행)·`PostgresApprovalStatusReader`·
`PostgresApprovalOutboxRef`. 넷 다 구현되고 테스트도 있었다. 다만 `src/` 어디에서도
**서로 연결되지 않았다**: `PostgresApprovalStager` 의 호출자는 테스트뿐이었고,
`ApprovalBoundExecutor` 는 조립되는 곳이 없었다.

이 레포가 반복해 겪은 *"쓰는 함수는 있는데 부르는 곳이 0건"* 의 승인 판이다.

## 지금 상태 — 두 층을 구별한다

| 층 | 상태 |
|---|---|
| **조립** (executor ↔ stager ↔ 상태·outbox 참조 ↔ tick driver) | ✅ 서 있다 |
| **가동** (어느 capability 가 집행하는가) | ⬜ **비어 있다** |

🔒 두 번째 칸이 비어 있는 이유는 배선이 아니라 **권위 계약**이다. `execute` 는 어느
   capability 의 `tool_names` 에도 없고(`capability_catalog`), 지시가 매핑된 capability 는
   `mon03` 하나인데 그 지시는 알림까지만 시킨다. 이름을 매핑에 넣으면서 카탈로그와
   지시문을 함께 고치지 않으면, 카탈로그가 선언하지 않은 도구가 에이전트에게 쥐어진다 —
   도너 경로는 `ToolPolicyGateway` 를 지나지 않으므로 **아무도 그것을 막지 않는다.**

## 이 센서가 하는 일

빈 칸을 **단언으로** 들고 있는다. 이름을 하나 넣는 순간 빨개지고, 그때 카탈로그·지시문을
함께 고치는 것이 그 작업의 일부가 된다. 문서에 적으면 잊히지만 단언은 잊히지 않는다.
"""

from __future__ import annotations

import ast
from pathlib import Path

from src.domain.services.capability_catalog import CAPABILITY_CATALOG
from src.infrastructure.agents.instructions import (
    EXECUTING_CAPABILITIES,
    executes,
    mapped_capabilities,
)

_ROOT = Path(__file__).resolve().parents[2]
_COMPOSITION = _ROOT / "src" / "infrastructure" / "composition.py"


def _composition_source() -> str:
    return _COMPOSITION.read_text(encoding="utf-8")


def test_the_producer_is_assembled_not_just_implemented() -> None:
    """🔴 조각이 있는 것과 이어져 있는 것은 다르다.

    `PostgresApprovalStager` 의 호출자가 테스트뿐이던 것이 이 Phase 이전 상태다.
    """

    source = _composition_source()
    tree = ast.parse(source)
    builder = next(
        (
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "build_run_executor"
        ),
        None,
    )
    assert builder is not None, "`build_run_executor` 가 없다 — 승인 대기열 생산자가 사라졌다"

    body = ast.get_source_segment(source, builder) or ""
    for piece in (
        "ApprovalBoundExecutor",
        "PostgresApprovalStager",
        "PostgresApprovalStatusReader",
        "PostgresApprovalOutboxRef",
    ):
        assert piece in body, (
            f"{piece} 가 생산자 조립에서 빠졌다 — 하나라도 없으면 승인 행이 만들어지지 "
            f"않거나, 승인 뒤 결속된 outbox job 을 못 찾아 영수증을 지어내게 된다."
        )

    # 🔒 production 조립 지점에도 실제로 꽂혀 있어야 한다. 빌더만 있고 주입이 없으면
    #    조립은 여전히 0건이다 — 이 레포가 세 번 겪은 "배선이 있다 ≠ 배선이 돈다".
    assert "executor_for=build_run_executor(" in source, (
        "`_build_default_agent_driver` 가 생산자를 주입하지 않는다 — "
        "빌더는 있는데 아무도 부르지 않는 상태다."
    )


def test_execution_is_an_explicit_decision_not_a_default() -> None:
    """🔒 침묵이 기본값이 되면 승인 대기열이 왜 비는지 아무도 모른다."""

    source = _composition_source()
    tree = ast.parse(source)
    driver = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "build_agent_tick_driver"
    )
    body = ast.get_source_segment(source, driver) or ""
    assert "if executes is None or executor_for is None:" in body, (
        "집행 판정·executor 가 명시 주입이 아니게 됐다 — 기본값을 두면 '집행 안 함' 이 "
        "결정이 아니라 사고가 된다(store·notifier·grounding·research 와 같은 규칙)."
    )


def test_no_capability_executes_yet_and_that_gap_is_registered() -> None:
    """⬜ **등재된 공백.** 이름을 넣는 순간 빨개진다 — 그때가 계약을 함께 고칠 시점이다.

    넣기 전에 확인할 것 셋:

    1. `capability_catalog` 의 그 capability `tool_names` 에 `execute` 를 더했는가.
       (도너 경로는 `ToolPolicyGateway` 를 지나지 않는다 — 카탈로그가 유일한 선언이다.)
    2. `instructions` 의 지시문이 **집행을 시키는** 문장인가. MON-03 지시는 알림까지만 시킨다.
    3. `PLAN_54` M4 가 제외한 `lab01` 이 아닌가(노무사 Ed25519 검수 게이트).
    """

    assert EXECUTING_CAPABILITIES == frozenset(), (
        f"집행 capability 가 {sorted(EXECUTING_CAPABILITIES)} 로 늘었다.\n"
        "위 docstring 의 세 가지를 확인하고, 확인했다면 이 단언을 그 집합으로 바꿔라 — "
        "그리고 `approval_requests` 가 실제로 채워지는지 실 PG 로 확인하라."
    )
    assert not any(executes(capability_id) for capability_id in CAPABILITY_CATALOG)


def test_the_execute_tool_is_absent_from_every_capability_contract() -> None:
    """🔒 이것이 **진짜 벽**이다 — 매핑이 비어 있는 이유가 배선이 아님을 고정한다.

    ⚠️ 이 단언이 빨개지면 카탈로그가 먼저 열린 것이다. 그 자체는 정상 순서이므로,
       그때 위 매핑도 함께 열 것인지 결정하고 이 문서를 갱신하라.
    """

    holders = sorted(
        capability_id
        for capability_id, item in CAPABILITY_CATALOG.items()
        if "execute" in item.tool_names
    )
    assert holders == [], (
        f"`execute` 를 선언한 capability 가 생겼다: {holders}. "
        "선언과 매핑이 같은 커밋에서 함께 움직여야 권위가 새지 않는다."
    )


def test_the_instruction_surface_still_only_maps_mon03() -> None:
    """⚠️ 집행 대상 후보(`exe01`·`peo01`·`peo02`)는 아직 지시문이 없다.

    지시가 없으면 driver 가 fail-closed 하므로, 매핑만 늘려도 그 capability 는 돌지 않는다.
    """

    assert mapped_capabilities() == frozenset({"mon03"}), (
        f"지시 매핑이 {sorted(mapped_capabilities())} 로 바뀌었다 — 집행 매핑을 함께 "
        "검토하라(`PLAN_54` M4 는 exe01·peo01·peo02 를 대상으로 지목한다)."
    )
