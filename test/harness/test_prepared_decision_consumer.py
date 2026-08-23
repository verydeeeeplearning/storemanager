"""F03 확정 집행 루프가 **어디서 끊겨 있는지**를 단언으로 등재한다 (PLAN_54 C6 Phase 6).

## 🔴 무엇이 끊겨 있나 (실측 2026-08-23)

점주가 "확정 승인 요청" 을 누르면 이 사슬이 돌아야 한다:

    ① `POST /v1/schedules/drafts/{id}/approval-request`
       → 불변 preparation + `graph_runs` 의 peo01 run 1건          ✅ 배선됨
    ② `/tick` 이 그 run 을 claim → **결정론 결정** → 도구 정책 통과
       → `approval_requests` 행 1건 (= 승인 검토함에 뜨는 항목)     ❌ **끊김**
    ③ 점주가 검토함에서 승인 → aggregate saga 가 shift 를 커밋하고
       직원에게 알린다                                              ✅ 배선됨

②의 결정론 결정을 만드는 코드는 **실재한다** — `PostgresSchedulePreparedDecisionResolver`
가 preparation 을 복원해 `DecideResult` 와 outbox 메타를 돌려준다. 그런데 **그것을 부르는
곳이 production 에 0건**이다. 그 소비자(`build_capability_driver` 의 `decide` 노드)는
PLAN_44 Phase 3(`d009c83`)이 에이전트 실행 층을 들어내면서 함께 사라졌고, PLAN_45 가
도너 그래프로 다시 세울 때 **결정론 경로는 다시 붙지 않았다.**

증상은 조용하다. run 은 만들어지고 `runtime_linkage_status` 는 `queued` 로 정직하게
남는다 — 그 상태 문구가 직접 말한다: *"approval and outbox do not exist yet"*.
점주 화면은 그것을 그대로 옮기지만(C6 Phase 5), **왜** 안 넘어가는지는 아무 데도 없다.
`EXECUTING_CAPABILITIES` 가 비어 있다는 사실과 짝을 이루는 나머지 절반이 이것이다.

## 🔒 왜 여기서 고치지 않고 등재하는가

다시 붙이려면 **어디에 붙일지가 설계 결정**이다 — 삭제된 것은 함수 하나가 아니라
`sense→decide→gate→act` 상태기계와 `CapabilityTickService` 전체다. 그리고 그 선택은
권위 경계를 넓힌다(`peo01` 에 지시를 매핑할 것인가, 결정론 경로를 되살릴 것인가).
`PLAN_54` M4 는 지시 매핑을 *"태환 단독 · 최고 리스크"* 로 등재하고 `+60%` 를 얹어 뒀다.

그래서 여기서는 **사실을 못박는다.** 누가 어느 쪽으로든 배선하면 이 파일이 빨개지고,
그때 카탈로그·지시문·승인 대기열 센서를 함께 보게 된다. 문서에 적으면 잊히지만
단언은 잊히지 않는다.
"""

from __future__ import annotations

import ast
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_SRC = _ROOT / "src"
_RESOLVER_MODULE = _SRC / "infrastructure" / "runtime" / "schedule_approval.py"

_RESOLVER = "PostgresSchedulePreparedDecisionResolver"
#: 같은 모듈에서 **소비자가 실재하는** 이름. 양성 대조용이다 — 이것마저 0건이면
#: 아래 "0건" 단언은 코드가 아니라 내 검색이 고장 난 것을 말하고 있다.
_LIVE_SIBLING = "build_schedule_aggregate_registry"


def _referenced_names(path: Path) -> set[str]:
    """AST 로 읽은 참조 이름. 🔒 주석·docstring 은 세지 않는다 — 이 레포는 설명 밀도가
    높아 문자열 검색이 자기 설명문에 헛맞은 적이 여러 번 있다."""

    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.ImportFrom):
            names |= {alias.name for alias in node.names}
    return names


def _defines(path: Path, symbol: str) -> bool:
    """정의(`class`/`def`)로 존재하는가. 🔒 `_referenced_names` 는 **참조**만 세므로
    자기 모듈 안의 정의는 잡히지 않는다 — 소비자 검색에는 그것이 맞지만, 대상이
    살아 있는지 확인할 때는 정의를 따로 봐야 한다."""

    tree = ast.parse(path.read_text(encoding="utf-8"))
    return any(
        isinstance(node, ast.ClassDef | ast.FunctionDef) and node.name == symbol
        for node in ast.walk(tree)
    )


def _consumers(symbol: str) -> list[str]:
    out: list[str] = []
    for path in sorted(_SRC.rglob("*.py")):
        if path == _RESOLVER_MODULE:
            continue
        if symbol in _referenced_names(path):
            out.append(path.relative_to(_ROOT).as_posix())
    return out


def test_the_search_finds_a_live_sibling() -> None:
    """🔒 양성 대조 — 같은 모듈의 살아 있는 이름은 실제로 소비자가 잡혀야 한다."""

    assert _RESOLVER_MODULE.exists(), "결정론 resolver 모듈이 사라졌다 — 이 파일을 갱신하라"
    assert _defines(_RESOLVER_MODULE, _RESOLVER), f"{_RESOLVER} 가 사라졌다"
    assert _defines(_RESOLVER_MODULE, _LIVE_SIBLING), f"{_LIVE_SIBLING} 가 사라졌다"
    assert _consumers(_LIVE_SIBLING), (
        f"{_LIVE_SIBLING} 의 소비자를 하나도 못 찾았다 — 아래 '0건' 단언이 공허하다"
    )


def test_the_deterministic_decision_still_has_no_consumer() -> None:
    """🔴 **끊긴 자리를 등재한다.** 배선하면 이 단언이 먼저 빨개진다."""

    consumers = _consumers(_RESOLVER)
    assert consumers == [], (
        f"{_RESOLVER} 를 부르는 곳이 생겼다: {', '.join(consumers)}.\n"
        "좋은 일이다 — 다만 이 파일의 서술이 낡았으니 함께 고쳐라. 그리고 같은 커밋에서 "
        "확인하라: ① `approval_requests` 에 F03 행이 실제로 생기는가 "
        "② `EXECUTING_CAPABILITIES` 센서와 어긋나지 않는가 "
        "③ 도구가 capability 카탈로그에 선언돼 있는가(선언되지 않은 도구는 "
        "`ToolPolicyGateway` 를 지나지 않아 아무도 막지 않는다)."
    )


def test_peo01_still_fails_closed_at_the_tick_driver() -> None:
    """② 가 끊긴 **두 번째 이유**. 결정론 경로가 없으면 남는 길은 지시 매핑뿐인데
    그것도 없어서, `/tick` 은 peo01 run 을 구동하지 않고 거부한다.

    🔒 두 사실을 **함께** 못박는 이유: 하나만 고치면 다른 하나가 조용히 남는다.
       지시를 매핑하면 자유 텍스트 ReAct 가 **확정 집행**을 판단하게 되는데, 그 결정은
       이미 preparation 에 얼려 둔 것이라 모델이 다시 판단할 대상이 아니다.
    """

    from src.infrastructure.agents.instructions import instruction_for, mapped_capabilities

    assert instruction_for("peo01") is None, (
        "peo01 에 지시가 매핑됐다 — 확정 집행은 얼려 둔 preparation 을 그대로 집행하는 "
        "일이지 모델이 다시 판단할 일이 아니다. 결정론 경로(위 resolver)와 어느 쪽을 "
        "쓸지 정한 뒤, 이 단언을 그 결정에 맞게 고쳐라."
    )
    # 🔒 열거가 비면 위 단언이 공허하다 — 매핑 기구 자체가 살아 있는지 함께 본다.
    assert mapped_capabilities() == frozenset({"mon03"}), (
        f"지시 매핑 집합이 {sorted(mapped_capabilities())} 로 바뀌었다 — "
        "capability 계약(카탈로그의 deep agent 선언)과 함께 검토하라."
    )
