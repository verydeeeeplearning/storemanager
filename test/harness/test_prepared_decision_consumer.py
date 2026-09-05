"""F03 확정 집행 루프가 **이어져 있는지**를 단언으로 고정한다 (PLAN_54 C6 Phase 6).

## 무엇이 끊겨 있었나 (실측 2026-08-23 · 배선 2026-08-24)

점주가 "확정 승인 요청" 을 누르면 이 사슬이 돌아야 한다:

    ① `POST /v1/schedules/drafts/{id}/approval-request`
       → 불변 preparation + `graph_runs` 의 peo01 run 1건          ✅ 배선됨
    ② `/tick` 이 그 run 을 claim → **결정론 결정** → 도구 정책 통과
       → `approval_requests` 행 1건 (= 승인 검토함에 뜨는 항목)     ✅ **2026-08-24 배선**
    ③ 점주가 검토함에서 승인 → aggregate saga 가 shift 를 커밋하고
       직원에게 알린다                                              ✅ 배선됨

②의 결정론 결정을 만드는 코드는 실재했다 — `PostgresSchedulePreparedDecisionResolver`
가 preparation 을 복원해 `DecideResult` 와 outbox 메타를 돌려준다. 그런데 **그것을 부르는
곳이 production 에 0건**이었다. 그 소비자(`build_capability_driver` 의 `decide` 노드)는
PLAN_44 Phase 3(`d009c83`)이 에이전트 실행 층을 들어내면서 함께 사라졌고, PLAN_45 가
도너 그래프로 다시 세울 때 **결정론 경로는 다시 붙지 않았다.**

증상은 조용했다. run 은 만들어지고 `runtime_linkage_status` 는 `queued` 로 정직하게
남았다 — 그 상태 문구가 직접 말한다: *"approval and outbox do not exist yet"*.
점주 화면은 그것을 그대로 옮기지만(C6 Phase 5), **왜** 안 넘어가는지는 아무 데도 없었다.

## 어느 쪽으로 붙였나 (결정 2026-08-24)

**결정론 경로를 되살렸다 — peo01 에 지시문을 매핑하지 않았다.**

확정 집행의 판단은 이미 preparation 에 얼려 `aggregate_payload_hash` 로 결속돼 있다.
자유 텍스트 ReAct 가 그것을 다시 판단하면 얼려 둔 것과 갈라질 수 있고, 그 어긋남은
점주가 승인을 누른 뒤에야 드러난다.

🔒 **권위 경계는 넓어지지 않았다.** resolver 는 run 의 authority 가
   `product_preparation` 이 아니면 `None` 을 돌려주므로, 다른 capability 의 run 은 이
   갈래를 아예 지나지 않는다. `EXECUTING_CAPABILITIES` 도 그대로 비어 있다 — 이 경로는
   `executes`/`executor_for` 를 지나지 않는다(모델이 고른 행동이 아니라 서버가 얼려 둔
   행동이기 때문이다).

## 이 파일이 지키는 것

배선의 **모양**이다. 어느 쪽으로든 되돌아가면 여기서 멈춘다 — 소비자가 사라지거나,
지시 매핑이 열리거나(그러면 같은 일을 두 경로가 하게 된다).

⚠️ 이 파일이 잡지 못하는 것: *"행이 실제로 생기는가"*. 그건 실 PG 가 필요하고
   `test/integration/test_product_workflow_gateway_pg.py` 의
   `test_the_prepared_decision_actually_puts_an_f03_row_in_the_review_inbox` 가 잰다.
   🔴 그 테스트가 없었으면 배선은 **조용히 실패했을 것이다** — 게이트웨이에 durable
   quota 를 주지 않아 R3 도구가 "durable quota enforcer unavailable" 로 영구 거부되고
   있었고, 그 거부는 바깥에서 *"검토함이 비어 있다"* 와 똑같이 보인다.
"""

from __future__ import annotations

import ast
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_SRC = _ROOT / "src"
_RESOLVER_MODULE = _SRC / "infrastructure" / "runtime" / "schedule_approval.py"

_RESOLVER = "PostgresSchedulePreparedDecisionResolver"
#: 같은 모듈에서 **소비자가 실재하는** 이름. 양성 대조용이다 — 이것마저 0건이면
#: 아래 열거 단언은 코드가 아니라 내 검색이 고장 난 것을 말하고 있다.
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
        f"{_LIVE_SIBLING} 의 소비자를 하나도 못 찾았다 — 아래 열거가 공허하다"
    )


def test_the_deterministic_decision_is_assembled_at_exactly_one_place() -> None:
    """🔒 조립 지점이 **하나**여야 한다.

    둘이면 한쪽만 quota·audit 를 받아, 같은 결정이 경로에 따라 통과하거나 영구 거부된다 —
    그리고 그 차이는 바깥에서 둘 다 *"검토함이 비어 있다"* 로 보인다.
    """

    assert _consumers(_RESOLVER) == ["src/infrastructure/composition/runtime.py"], (
        f"{_RESOLVER} 의 조립 지점이 {_consumers(_RESOLVER)} 로 바뀌었다.\n"
        "0건이면 배선이 다시 끊긴 것이다(검토함이 조용히 빈다). 2건 이상이면 조립이 갈린 "
        "것이니 quota·audit 주입이 양쪽에 다 있는지 확인하라."
    )


def test_the_wiring_did_not_open_an_instruction_for_peo01() -> None:
    """🔒 **두 경로가 같은 일을 하면 안 된다.**

    결정론 경로를 붙였으므로 지시 매핑은 **닫힌 채로** 있어야 한다. 열면 자유 텍스트
    ReAct 가 확정 집행을 다시 판단하게 되는데, 그 판단은 이미 preparation 에 얼려
    `aggregate_payload_hash` 로 결속돼 있다 — 모델이 다시 만들 대상이 아니다.
    """

    from src.infrastructure.agents.instructions import instruction_for, mapped_capabilities

    assert instruction_for("peo01") is None, (
        "peo01 에 지시가 매핑됐다 — 확정 집행은 얼려 둔 preparation 을 그대로 집행하는 "
        "일이지 모델이 다시 판단할 일이 아니다. 결정론 경로가 이미 그 일을 하고 있으므로 "
        "둘 중 하나만 남겨야 한다."
    )
    # 🔒 열거가 비면 위 단언이 공허하다 — 매핑 기구 자체가 살아 있는지 함께 본다.
    #
    # 🔴 **2026-08-24 정정**: 이 자리는 원래 `== frozenset({"mon03"})` 였다. 그것은 양성
    #    대조로는 과했다 — 이 테스트가 지키려는 것은 *"peo01 이 닫혀 있다"* 이지 *"매핑이
    #    mon03 뿐이다"* 가 아니다. PLAN_55 Phase 5.A 가 `exe01`·`peo02` 를 열자 이 단언이
    #    함께 빨개졌는데, 그건 이 테스트가 소유한 불변식의 위반이 아니었다.
    #    센서는 **자기가 지키는 것만** 지켜야 한다 — 아니면 무관한 변경마다 빨개지고,
    #    그러면 사람들이 읽지 않고 고친다.
    mapped = mapped_capabilities()
    assert mapped, "지시 매핑 기구가 통째로 비었다 — 위 단언이 공허하다"
    assert "mon03" in mapped, f"MON-03 매핑이 사라졌다: {sorted(mapped)}"
    assert "peo01" not in mapped
