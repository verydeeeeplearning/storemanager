"""승인 대기열에 **행을 만드는 것이 무엇인가** (PLAN_54 C3 Phase 3·4 · PLAN_55 Phase 5.A).

## 무엇이 있었나

`approval_requests` 가 운영에서 0행이었고, 검토함은 그래서 언제나 비어 있었다. 진단이
어려운 이유는 **조각이 전부 있었기** 때문이다 — `ApprovalBoundExecutor`(도너 집행
접합부)·`PostgresApprovalStager`(멱등 승인행)·`PostgresApprovalStatusReader`·
`PostgresApprovalOutboxRef`. 넷 다 구현되고 테스트도 있었다. 다만 `src/` 어디에서도
**서로 연결되지 않았다**.

이 레포가 반복해 겪은 *"쓰는 함수는 있는데 부르는 곳이 0건"* 의 승인 판이다.

## 지금 상태 — 조립은 섰고 가동은 아직 (2026-08-25 정정)

| 층 | 상태 |
|---|---|
| **조립** (executor ↔ stager ↔ 상태·outbox 참조 ↔ tick driver) | ✅ 서 있다 |
| **가동** (어느 capability 가 집행하는가) | ⛔ 비어 있다 |
| **문구** (집행 지시문) | ✅ 써 뒀다 (`STAGED_EXECUTING_INSTRUCTIONS`) |

🔴 **2026-08-24 에 `exe01`·`peo02` 를 켰다가 2026-08-25 에 되돌렸다.** 당시 이 문서가
   지목한 두 곳(집합 · 카탈로그)은 고쳤는데 **세 번째를 놓쳤다** — 도구 실물 등록부
   `TOOL_SPECS` 에 그 이름이 없어서, 카탈로그가 **실재하지 않는 도구를 선언한** 상태가
   됐다. `test_capability_catalog_parity` 가 잡았고, ⚠️ **`test/harness` 만 돌렸을 때는
   초록이었다.**

🔴 **`lab01` 은 의도적으로 제외한다.** 계약을 바꾸면 노무사 Ed25519 독립 검수의 *대상
   자체*가 바뀌어 기존 서명이 무효가 된다. `PLAN_54 M4` 가 같은 판단으로 제외했고
   `PLAN_55` §0.2 가 사용자 결정으로 재확인했다. **이 제외는 코드로 지킨다** —
   `test_lab01_is_excluded_and_that_is_load_bearing` 가 양성 대조와 함께 단언한다.

🔒 **`mon03` 은 매핑돼 있지만 집행하지 않는다.** 그 지시는 `emit_signal`(알림)까지만
   시킨다. 매핑과 집행은 **다른 집합**이며, 이 구별이 무너지면 알림만 하던 capability 가
   조용히 집행 권한을 얻는다.

## 이 센서가 지키는 불변식

1. 생산자가 **조립돼 있다** (조각 존재 ≠ 연결)
2. 집행 판정이 **명시 주입**이다 (기본값 금지)
3. 집행 집합은 **비어 있고, 그 부재가 "미착수"가 아니라 "대기"임을 구별한다**
4. **어느 capability 도 등록되지 않은 도구를 선언하지 않는다** ← 2026-08-24 의 실제 결함
5. **양방향**: 집행 도구를 선언한 capability ⟺ 집행 집합의 원소
6. 집행 capability 는 **전부 지시문을 가진다** (없으면 driver 가 fail-closed → 죽은 권한)
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

from src.domain.interfaces.ports import ActionRiskTier
from src.domain.services.capability_catalog import CAPABILITY_CATALOG
from src.infrastructure.agents.instructions import (
    EXECUTING_CAPABILITIES,
    STAGED_EXECUTING_INSTRUCTIONS,
    executes,
    mapped_capabilities,
)
from src.infrastructure.kernel.policy_hook import TOOL_SPECS
from test.support.composition_source import composition_source

_ROOT = Path(__file__).resolve().parents[2]

#: 집행형으로 **켜진** capability. ✅ `exe01` 2026-08-26 (PLAN_58 Phase 6).
_EXECUTING_NOW = frozenset({"exe01"})

#: 문구는 있으나 아직 안 켠 대상. 🔴 이유는 문구가 아니라 **관측**이다 —
#: `peo02` 는 근무 예정·출퇴근이 `/store/operations/` 에 실려 있지 않다
#: (`instructions.STAGED_EXECUTING_INSTRUCTIONS` docstring 에 근거와 실측치).
_STAGED_NEXT = frozenset({"peo02"})

#: 집행을 켜려면 **넷이 함께** 움직인다. 2026-08-24 에 둘만 고쳐서 깨졌다.
#: ⚠️ 4번은 `exe01` 에 대해 **아직 안 끝났다**(PLAN_58 Phase 7) — 아래
#:    `test_the_approval_chain_is_the_remaining_gap` 가 그 공백을 등재한다.
_T4_PREREQUISITES = (
    "TOOL_SPECS/TOOL_SCHEMAS 에 `agent_execute` 등록 (이름은 executor_seam 이 봉투에 쓰는 것)",
    "capability_catalog.tool_names 에 선언",
    "EXECUTING_CAPABILITIES + _INSTRUCTIONS 합류",
    "A+C 승인 사슬 — 없으면 요청자==승인자라 점주 검토함에서 그 행이 **제외**된다",
)

#: 🔴 집행형에서 빠진 둘 — **이유가 서로 다르다.**
#:
#: · `lab01` — 노무사 Ed25519 **외부 사람 서명** 의존. 계약을 바꾸면 검수 대상이 바뀐다
#: · `peo01` — 이미 **결정론 경로**가 집행한다. 판단이 preparation 에 얼려
#:   `aggregate_payload_hash` 로 결속돼 있어 ReAct 가 다시 판단하면 갈라진다
#:   (`test_prepared_decision_consumer.py` 가 이 부재를 따로 지킨다)
#:
#: 🔒 이유를 구별해 적는 이유: `lab01` 은 서명이 오면 열리고, `peo01` 은 **영원히 안 열린다**.
#:    둘을 "제외" 한 칸에 묶으면 다음 사람이 `peo01` 도 곧 열릴 것으로 읽는다.
_EXCLUDED = {"lab01": "노무사 Ed25519 서명 대기", "peo01": "결정론 경로가 소유"}

#: 노무사 Ed25519 독립 검수 게이트. 서명 없이 집행형으로 못 연다.
_LABOR_GATED = "lab01"


def _composition_source() -> str:
    return composition_source()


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
    # 🔒 `조각.` 접두어를 선택으로 둔다. composition 조각끼리는 모듈 객체로 참조하므로
    #    (ARCH-5) 조각을 가로지르면 `parts.build_run_executor(` 모양이 된다. 이름만 굳혀
    #    두면 조립이 조각 사이를 옮길 때 **배선이 사라진 것과 같은 빨강**이 나온다.
    assert re.search(r"executor_for=(?:\w+\.)?build_run_executor\(", source), (
        "`_build_default_agent_driver` 가 생산자를 주입하지 않는다 - "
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


def test_the_predicate_and_the_set_never_disagree() -> None:
    """🔒 술어(`executes`)와 집합이 같은 답을 내야 한다.

    둘이 갈리면 호출자마다 다른 답을 보고, 그 차이는 어느 쪽을 읽었는지에 달려 있어
    재현이 안 된다.

    ⚠️ 이 테스트의 옛 이름은 `test_exactly_three_capabilities_execute` 였다 — **셋이었던
       적이 없다**(둘로 켰다가 0 으로 되돌렸다). 사실과 어긋난 이름은 다음 사람이 사실
       대신 이름을 믿게 만든다.
    """

    by_predicate = {cid for cid in CAPABILITY_CATALOG if executes(cid)}
    assert by_predicate == EXECUTING_CAPABILITIES, (
        f"`executes()` 술어가 {sorted(by_predicate)} 를 돌려주는데 집합은 "
        f"{sorted(EXECUTING_CAPABILITIES)} 다 — 갈렸다."
    )

    # 🔒 양성 대조 — 술어가 모든 것에 False 를 돌려줘서 참인 것이 아니다.
    assert not executes("mon03") and "mon03" in mapped_capabilities(), (
        "양성 대조 실패: `mon03` 이 매핑돼 있으면서 집행하지 않는 상태여야 한다 — "
        "매핑과 집행이 다른 집합이라는 것이 이 술어의 존재 이유다."
    )


def test_what_is_on_and_what_is_waiting_stay_separate() -> None:
    """🔒 **켜진 것과 기다리는 것을 구별해 적는다.**

    ✅ `exe01` 은 2026-08-26 에 켜졌다(PLAN_58 Phase 6).

    🔴 `peo02` 가 기다리는 이유는 **문구가 아니라 관측**이다. 그 지시문은
       *"근무 예정과 실제 출퇴근 기록을 대조합니다"* 로 시작하는데 `/store/operations/`
       에는 **점검 기록만** 실려 있다(PLAN_58 Phase 5). 그 상태로 켜면 근태 조회가
       점검 기록을 받고, `EXHAUSTIVE` 라 *"출퇴근 기록 없음"* 으로 읽혀
       **멀쩡히 출근한 직원에게 확인 요청이 나간다.**

    ⚠️ 그래서 이 테스트는 "언제 켜도 되는가" 를 관측 유무로 묶는다 — 켜는 쪽이 쉬워
       보이면 누군가 켠다.
    """

    assert EXECUTING_CAPABILITIES == _EXECUTING_NOW, (
        f"집행 집합이 {sorted(EXECUTING_CAPABILITIES)} 로 바뀌었다. 켜고 끄는 것 자체는 "
        "계획된 일이지만 **넷이 함께** 움직여야 한다: " + " / ".join(_T4_PREREQUISITES)
    )
    assert set(STAGED_EXECUTING_INSTRUCTIONS) == _STAGED_NEXT, (
        f"대기열이 {sorted(STAGED_EXECUTING_INSTRUCTIONS)} 로 바뀌었다. 켠 것은 대기열에서 "
        "내려가고, 남은 것은 **왜 남는지**가 지시문 docstring 에 적혀 있어야 한다."
    )
    # 🔒 켜진 것과 기다리는 것은 겹치지 않는다 — 겹치면 어느 쪽이 사실인지 갈린다.
    assert not (_EXECUTING_NOW & _STAGED_NEXT), "같은 capability 가 켜짐과 대기에 동시에 있다"


def test_the_execution_tool_is_registered_under_exactly_one_name() -> None:
    """🔴 **2026-08-24 의 실제 결함을 고정한다.**

    그때 카탈로그가 `"execute"` 를 선언했는데 그 이름은 `TOOL_SPECS` 에 없었다. 선언은
    문법적으로 멀쩡하고, 좁은 실행(`test/harness`)에서는 초록이다.

    ✅ 2026-08-26 에 `agent_execute` 로 등재했다. 🔒 **옛 이름은 돌아오면 안 된다** —
       둘 다 등록되면 카탈로그·봉투·등록부가 서로 다른 이름을 써도 전부 통과한다.
    """

    assert "agent_execute" in TOOL_SPECS, (
        "집행 도구가 등록부에서 사라졌다 — 카탈로그가 실재하지 않는 도구를 선언하게 되고, "
        "그 capability 는 `StaticToolRegistry.resolve` 가 None 이라 통째로 못 돈다."
    )
    assert "execute" not in TOOL_SPECS, (
        "옛 이름 `execute` 가 다시 등록됐다. 이름이 둘이면 어긋남을 아무도 못 잡는다 — "
        "`test/harness/test_execute_tool_name_is_one_name.py` 를 먼저 읽어라."
    )

    # 🔒 R3 여야 위임 상한(R1)이 두 번째 방어선이 된다. R2 이하로 낮추면 자식에게
    #    내려갈 수 있게 되고, 그러면 방어선이 다시 이름 차단 하나뿐이다.
    assert TOOL_SPECS["agent_execute"].action_risk_tier is ActionRiskTier.R3, (
        f"집행 도구가 {TOOL_SPECS['agent_execute'].action_risk_tier} 로 낮아졌다 — "
        "subagent 상한이 R1 이므로 R2 이하가 되면 자식에게 위임 가능해진다."
    )

    # 🔒 양성 대조 — 등록부가 비어 있어서 위가 참인 것이 아니다.
    assert "propose_manual" in TOOL_SPECS, "TOOL_SPECS 가 비었다 — 위 단언이 공허하다"


def test_no_capability_declares_an_unregistered_tool() -> None:
    """🔒 카탈로그의 선언은 **실재하는 도구**를 가리켜야 한다.

    이 방향이 없으면 *"선언은 했는데 쥐어 줄 물건이 없는"* 상태가 통과한다 — 그리고 그
    상태는 capability 를 통째로 못 돌게 만든다(`StaticToolRegistry.resolve` 가 None).
    """

    unknown = {
        capability_id: sorted(set(item.tool_names) - set(TOOL_SPECS))
        for capability_id, item in CAPABILITY_CATALOG.items()
        if set(item.tool_names) - set(TOOL_SPECS)
    }
    assert unknown == {}, f"등록되지 않은 도구를 선언한 capability: {unknown}"

    # 🔒 양성 대조 — 카탈로그가 도구를 실제로 선언하고 있다.
    assert CAPABILITY_CATALOG["exe01"].tool_names, "카탈로그가 비었다 — 위 단언이 공허하다"


def test_lab01_and_peo01_are_excluded_for_different_reasons() -> None:
    """🔴 둘 다 제외지만 **이유가 다르다** — `lab01` 은 서명이 오면 열리고 `peo01` 은
    영원히 안 열린다. 한 칸에 묶으면 다음 사람이 `peo01` 도 곧 열릴 것으로 읽는다.
    """

    for capability_id, reason in _EXCLUDED.items():
        assert not executes(capability_id), f"`{capability_id}` 가 집행형이 됐다 — {reason}"
        assert capability_id not in STAGED_EXECUTING_INSTRUCTIONS, (
            f"`{capability_id}` 지시문이 T4 대기열에 들어갔다 — {reason}"
        )
        definition = CAPABILITY_CATALOG[capability_id]
        assert "execute" not in definition.tool_names
        assert "agent_execute" not in definition.tool_names

    # ── 양성 대조 — 제외가 "전부 제외"와 구별된다 ────────────────────────────
    assert _STAGED_NEXT & set(STAGED_EXECUTING_INSTRUCTIONS), (
        "양성 대조 실패: T4 대기열이 비었다. 아무것도 준비돼 있지 않다면 위 제외 단언은 "
        "아무것도 지키고 있지 않다."
    )


def test_execute_declaration_and_mapping_move_together() -> None:
    """🔒 **양방향**으로 건다 — 한 방향만 걸면 절반이 조용히 샌다.

    · 카탈로그에만 넣고 집합에 안 넣으면 → 선언된 도구를 아무도 안 쥔다(죽은 선언)
    · 집합에만 넣고 카탈로그에 안 넣으면 → 카탈로그가 선언 안 한 도구가 쥐어진다
      (도너 경로는 `ToolPolicyGateway` 를 지나지 않는다 — **아무도 안 막는다**)
    """

    declared = {
        capability_id
        for capability_id, item in CAPABILITY_CATALOG.items()
        if {"execute", "agent_execute"} & set(item.tool_names)
    }

    assert declared == EXECUTING_CAPABILITIES, (
        f"`execute` 를 선언한 capability {sorted(declared)} 와 집행 집합 "
        f"{sorted(EXECUTING_CAPABILITIES)} 가 어긋난다. "
        "선언과 매핑은 같은 커밋에서 함께 움직여야 권위가 새지 않는다."
    )


def test_every_executor_has_an_instruction() -> None:
    """집행 권한만 주고 지시문을 안 주면 driver 가 fail-closed 한다 — **죽은 권한**이다.

    증상이 원인을 안 닮는다: 집합에는 이름이 있으니 "집행형이다"로 읽히는데, 실제로는
    그 capability 의 run 이 한 번도 안 돈다.
    """

    mapped = mapped_capabilities()
    missing = sorted(EXECUTING_CAPABILITIES - mapped)
    assert not missing, (
        f"집행 capability {missing} 에 지시문이 없다 — driver 가 fail-closed 하므로 "
        "이름만 있고 돌지 않는다."
    )

    # `mon03` 은 매핑돼 있으나 집행하지 않는다 — 두 집합은 다르다.
    assert "mon03" in mapped, "MON-03 지시가 사라졌다"
    assert not executes("mon03"), (
        "MON-03 이 집행형이 됐다. 그 지시는 `emit_signal`(알림)까지만 시킨다 — "
        "집행을 시키려면 지시문 자체가 달라져야 한다."
    )
