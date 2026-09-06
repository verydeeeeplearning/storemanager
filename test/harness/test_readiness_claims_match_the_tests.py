"""출시 매니페스트가 주장하는 **코드 공백**이 실물과 맞는가 (2026-09-04).

## 🔴 무엇이 어긋나 있었나

`test/readiness/readiness_manifest.json` 은 항목 50개짜리 큐레이션 게이트다. 그중 하나가
`implementation_state: "awaiting_impl"` 로 **코드가 아직 없다**고 주장하고, 그 주장을 근거로
`release_claim_allowed: false` · `blocking: true` 가 붙어 출시 게이트를 빨갛게 유지한다.

그런데 그 테스트는 **통과한다**. 실측 2026-09-04:
`pytest test/readiness/test_prod_assembly.py::test_prod_assembly_succeeds_with_reviewed_artifacts`
→ `1 passed in 28.64s`. 그리고 이 레포의 `awaiting_impl` 마커는 **0건**이다
(`pytest --collect-only -m awaiting_impl` → `no tests collected (6681 deselected)`).

즉 매니페스트와 그것을 검사하는 `test/readiness/test_readiness_manifest.py` 는 **서로만
합의하고 있었다.** 두 문서가 같은 값을 읽고 같은 결론을 내므로 둘 다 초록인데, 그 값이
실물과 맞는지는 아무도 묻지 않았다.

## 🔒 이 센서가 보는 것 (그리고 보지 않는 것)

`implementation_state: "awaiting_impl"` 은 *"이 테스트는 아직 RED 스텁이다"* 라는 주장이다.
이 레포에서 그 주장의 실물은 `@pytest.mark.awaiting_impl` 데코레이터 하나뿐이므로, 마커가
없으면 주장에 근거가 없다. 마커 유무는 AST 로 싸게 판정된다.

⚠️ **테스트를 실제로 돌려서 확인하지는 않는다.** 그쪽은 28초가 걸리고 DB 를 요구할 수도
있어 harness 잡의 성격에 맞지 않는다. 여기서 잡는 것은 *"주장에 근거가 있는가"* 이지
*"주장이 참인가"* 가 아니다.

🔴 **값을 고치는 것은 이 센서의 일이 아니다.** `implementation_state` 를 `passing` 으로
고치면 스키마의 else 분기(`test_readiness_manifest.py:140`,
`assert entry["implementation_state"] != "passing" or entry["blocking"] is False`)가
**`blocking` 을 False 로 내리도록 강제한다.** 그런데 그 항목은
`_BLOCKING_GAPS_TODAY`(`:166`)에 등재돼 있고, 그 등재의 사유는 `PAYMENT_GATEWAY_VENDOR`
결정 대기(T1)다. 즉 값을 고치는 것은 **그 결정이 끝났다고 선언하는 것**이며, 레지스트리(§1.1)가
*"코딩 에이전트가 readiness 값을 바꾸는 것은 금지"* 라고 못박고 있다.

⚠️ **처음에 이 문단은 *"고치면 출시 주장(`release_claim_allowed`)이 함께 열린다"* 고 적었는데
   스키마를 반대로 읽은 것이었다**(2026-09-05, 독립 검토가 잡았다). 스키마는 한 방향만
   강제한다. `release_claim_allowed=True` 이면 `passing` 을 요구할 뿐, `passing` 으로
   고친다고 `release_claim_allowed` 가 열리지는 않는다. 걸리는 값은 `blocking` 이다.
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_MANIFEST = _ROOT / "test" / "readiness" / "readiness_manifest.json"
_TESTING_MD = _ROOT / "TESTING.md"

#: `TESTING.md` 가 적은 활성 RED 개수. 문장을 바꾸면 이 정규식도 함께 바꾼다.
_DOCUMENTED_RED_COUNT = re.compile(r"활성 `awaiting_impl` RED는 \*\*(\d+)개\*\*")

_STALE_GAP_CLAIMS_AWAITING_HUMAN_DECISION: dict[str, str] = {}
"""근거 없는 공백 주장인데 **아직 고치지 않은** 항목. 지금은 **비어 있다**.

🔒 면제가 아니라 **미해소 선언**이다. 여기 넣으려면 왜 지금 고칠 수 없는지 적어야 한다.
   고칠 수 있으면 넣지 말고 고쳐라.

✅ **2026-09-06 에 비었다.** 유일한 항목이던 `prod_assembly_from_reviewed_artifacts` 는
매니페스트가 `awaiting_impl` 이라 적으면서 해당 테스트는 통과하는 상태였다. 등재 사유가
지목한 `PAYMENT_GATEWAY_VENDOR` 결정은 2026-09-04 에 토스페이먼츠로 끝나 있었으므로 남은
것은 판단이 아니라 매니페스트 값 한 칸이었고, 그것은 사람만 바꿀 수 있다
(PLAN_00_index §1.1). 소유자가 승인해 뒤집었고 그 순간 이 등재가
`test_the_stale_claim_register_does_not_outlive_the_claim` 로 발화해 스스로를 지우게 했다.

⚠️ **비었다고 아래 규칙이 공허해지지는 않는다.** 판정을 `_reasons_naming_a_settled_vendor`
로 뽑아 두었고, 대조가 심어 둔 입력으로 그 함수를 직접 시험한다
([[empty-criteria-reads-as-pass]]).
"""


def _entries() -> list[dict]:
    return json.loads(_MANIFEST.read_text(encoding="utf-8"))


def _function_carries_the_marker(source: str, name: str) -> bool:
    """소스 안의 `name` 함수가 `awaiting_impl` 데코레이터를 다는가.

    🔒 파일 읽기와 분리해 둔다. 그래야 아래 양성·음성 대조가 **실제로 쓰이는 판정 코드**를
       시험할 수 있다. 대조가 별도 로직을 시험하면 그 대조는 아무것도 보장하지 않는다.
    """
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return any("awaiting_impl" in ast.dump(dec) for dec in node.decorator_list)
    return False


def _test_has_awaiting_impl_marker(test_id: str) -> bool:
    path, _, name = test_id.partition("::")
    target = _ROOT / path
    if not target.exists():
        return False
    return _function_carries_the_marker(target.read_text(encoding="utf-8"), name)


def test_the_manifest_is_actually_read() -> None:
    """🔒 양성 대조. 매니페스트를 못 읽으면 아래 단언이 전부 공허하게 통과한다."""
    entries = _entries()
    assert len(entries) >= 40, f"매니페스트 항목을 {len(entries)}개만 읽었다"
    assert all("implementation_state" in e for e in entries), (
        "`implementation_state` 가 없는 항목이 있다. 스키마가 바뀌었으면 이 센서도 고쳐라."
    )


def test_the_marker_detector_catches_a_planted_marker_and_does_not_cry_wolf() -> None:
    """🔒 양성·음성 대조. 탐지기가 늘 False 면 위 규칙이 모든 것을 통과시킨다.

    이 레포의 `awaiting_impl` 마커는 지금 0건이라 실물에서 참 사례를 고를 수 없다. 그래서
    마커를 **심어서** 판정 함수를 직접 시험한다.

    ⚠️ 매니페스트가 가리키는 테스트에서 참 사례를 고르려 했다가 한 번 틀렸다. 그쪽
       `readiness` 마커는 함수 데코레이터가 아니라 **모듈 수준 `pytestmark`** 여서, 대조가
       실패하고 그 실패가 마치 판정 코드의 결함처럼 보였다.
    """
    planted = (
        "import pytest\n\n\n@pytest.mark.awaiting_impl('PLAN_X Phase 1')\ndef test_x():\n    pass\n"
    )
    assert _function_carries_the_marker(planted, "test_x"), (
        "심어 둔 `awaiting_impl` 데코레이터를 판정 함수가 못 읽는다. 이 파일의 나머지 "
        "단언이 전부 공허해진다."
    )

    plain = "import pytest\n\n\n@pytest.mark.readiness\ndef test_y():\n    pass\n"
    assert not _function_carries_the_marker(plain, "test_y"), (
        "다른 마커를 `awaiting_impl` 로 오탐한다. 규칙이 너무 넓다."
    )
    assert not _function_carries_the_marker(plain, "test_absent"), (
        "없는 함수 이름에 True 를 돌려준다. 이름 매칭이 깨졌다."
    )


def test_every_gap_claim_has_a_red_stub_behind_it() -> None:
    """🚨 **정본 RED**: 근거 없는 공백 주장이 출시 게이트를 빨갛게 붙잡는다.

    `implementation_state: "awaiting_impl"` 은 *"아직 RED 스텁이다"* 라는 주장이고, 이
    레포에서 그 실물은 `@pytest.mark.awaiting_impl` 하나뿐이다. 마커가 없으면 그 주장은
    아무것도 가리키지 않는다.
    """
    unfounded = []
    for entry in _entries():
        if entry.get("implementation_state") != "awaiting_impl":
            continue
        if _test_has_awaiting_impl_marker(entry["test_id"]):
            continue
        unfounded.append((entry.get("w12_requirement", "?"), entry["test_id"]))

    surprises = [
        f"{req}: {tid}"
        for req, tid in unfounded
        if req not in _STALE_GAP_CLAIMS_AWAITING_HUMAN_DECISION
    ]
    assert not surprises, (
        f"매니페스트가 근거 없는 코드 공백을 주장한다: {surprises}. 해당 테스트에 "
        "`@pytest.mark.awaiting_impl` 이 없으므로 그 주장은 실물을 가리키지 않는다. "
        "실제로 미구현이면 마커를 달고, 이미 구현됐으면 `implementation_state` 를 고쳐라. "
        "고치면 출시 주장이 함께 열려서 사람의 결정이 필요하다면 "
        "`_STALE_GAP_CLAIMS_AWAITING_HUMAN_DECISION` 에 이유와 함께 등재하라."
    )


def test_the_stale_claim_register_does_not_outlive_the_claim() -> None:
    """🔒 등재가 문제보다 오래 살아남지 않게 한다.

    주장을 고쳤는데 등재가 남으면, 다음에 같은 항목이 다시 근거를 잃어도 조용히 면제된다.
    """
    still_unfounded = {
        entry.get("w12_requirement")
        for entry in _entries()
        if entry.get("implementation_state") == "awaiting_impl"
        and not _test_has_awaiting_impl_marker(entry["test_id"])
    }
    stale = sorted(set(_STALE_GAP_CLAIMS_AWAITING_HUMAN_DECISION) - still_unfounded)
    assert not stale, (
        f"등재된 미해소 항목이 이미 해소됐다: {stale}. "
        "`_STALE_GAP_CLAIMS_AWAITING_HUMAN_DECISION` 에서 지워라."
    )


def _reasons_naming_a_settled_vendor(register: dict[str, str]) -> list[str]:
    """벤더 결정을 차단으로 말하면서 **이미 정해진 벤더를 적지 않는** 등재 이름.

    🔒 *"이 낱말을 쓰지 마라"* 가 아니라 *"현재 상태를 적어라"* 로 묻는다. 금지형은 표현만
       바꿔서 빠져나갈 수 있고, 정정문이 옛 문구를 인용하면 오탐이 난다. 실제로 첫 판이
       그렇게 실패했다 - 고친 사유가 종전 문구를 인용했기 때문이다.

    🔒 판정을 함수로 뽑아 두는 이유는 대장이 비어도 대조가 이 함수를 직접 시험할 수 있게
       하기 위해서다([[control-must-call-the-real-predicate]]).
    """
    from src.infrastructure.drivers.payment_gateway import VENDOR_TRANSPORTS

    return sorted(
        name
        for name, why in register.items()
        if "PAYMENT_GATEWAY_VENDOR" in why
        and not any(vendor in why for vendor in VENDOR_TRANSPORTS)
    )


def test_the_registered_reason_does_not_name_a_settled_blocker() -> None:
    """🚨 **정본 RED**: 등재 사유가 지목한 차단이 아직 실재해야 한다.

    🔴 실측 2026-09-05. 이 대장의 사유는 `PAYMENT_GATEWAY_VENDOR` **결정 대기**라고
       적혀 있었지만, 그 결정은 2026-09-04 에 토스페이먼츠로 끝나 있었다
       (`VENDOR_TRANSPORTS = {"toss": ...}`). 그런데 사유를 읽는 것이 아무것도 없었으므로
       **해결된 차단을 지목한 채로 계속 초록**이었고, 나는 그 문장을 근거로 이 항목을
       *"벤더 결정 대기"* 라고 두 번 보고했다.

    🔒 이 대조는 실물(`VENDOR_TRANSPORTS`)을 직접 부른다. 사유가 벤더 결정을 기다린다고
       말하면서 벤더가 이미 등록돼 있으면 빨개진다 - 사유는 주장이지 측정이 아니다
       ([[register-is-not-falsifiable]]).

    ⚠️ 여기서 매니페스트 값을 고치라고 요구하지는 않는다. 그것은 사람의 일이다
       (PLAN_00_index §1.1). 요구하는 것은 **사유가 사실일 것** 하나다.
    """
    from src.infrastructure.drivers.payment_gateway import VENDOR_TRANSPORTS

    unacknowledged = _reasons_naming_a_settled_vendor(_STALE_GAP_CLAIMS_AWAITING_HUMAN_DECISION)
    assert not unacknowledged, (
        f"등재 사유가 벤더 결정을 차단으로 말하면서 이미 정해진 벤더를 적지 않는다: "
        f"{unacknowledged}. 등록된 벤더는 {sorted(VENDOR_TRANSPORTS)} 다. 사유에 그 사실과 "
        "**지금 남은 것**을 적어라 - 끝난 차단을 지목한 사유는 다음 사람에게 없는 벽을 만든다."
    )


def test_the_settled_vendor_probe_still_fires_on_a_planted_reason() -> None:
    """🔒 양성·음성 대조. 위 대장이 **비어 있으므로** 이것 없이는 규칙이 공허하다.

    🔴 등재가 하나였다가 2026-09-06 에 비었다. 빈 dict 를 순회하는 단언은 언제나 통과하고,
       그 통과는 *"사유가 전부 사실이다"* 와 구별되지 않는다([[empty-criteria-reads-as-pass]]).
       그래서 판정을 함수로 뽑아 심어 둔 입력으로 직접 시험한다.
    """
    from src.infrastructure.drivers.payment_gateway import VENDOR_TRANSPORTS

    assert VENDOR_TRANSPORTS, "등록된 결제 벤더가 0개다 - 이 대조의 전제가 사라졌다"
    vendor = sorted(VENDOR_TRANSPORTS)[0]

    stale = {"planted": "`PAYMENT_GATEWAY_VENDOR` 결정 대기라 지금은 고칠 수 없다"}
    assert _reasons_naming_a_settled_vendor(stale) == ["planted"], (
        "이미 정해진 벤더를 지목하지 않는 사유를 못 잡는다 - 판정이 깨졌다."
    )

    honest = {"planted": f"벤더는 {vendor} 로 정해졌고 남은 것은 매니페스트 값 한 칸이다"}
    assert _reasons_naming_a_settled_vendor(honest) == [], (
        "현재 벤더를 적은 사유까지 잡는다 - 규칙이 너무 넓어 정정문을 오탐한다."
    )

    unrelated = {"planted": "외부 노무 전문가 서명 대기"}
    assert _reasons_naming_a_settled_vendor(unrelated) == [], (
        "벤더와 무관한 사유를 잡는다 - 규칙이 자기 주제를 벗어났다."
    )


def _awaiting_impl_functions() -> tuple[str, ...]:
    """`test/` 전체에서 `awaiting_impl` 데코레이터를 단 테스트 함수.

    🔒 위 규칙이 쓰는 `_function_carries_the_marker` 와 **같은 판정**(데코레이터 안에
       `awaiting_impl` 문자열이 있는가)을 트리 전체에 적용한다.
    """
    found: list[str] = []
    for path in sorted((_ROOT / "test").rglob("test_*.py")):
        if "__pycache__" in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.FunctionDef) and any(
                "awaiting_impl" in ast.dump(dec) for dec in node.decorator_list
            ):
                found.append(f"{path.relative_to(_ROOT).as_posix()}::{node.name}")
    return tuple(found)


def _modules_marked_awaiting_impl() -> tuple[str, ...]:
    """모듈 수준 `pytestmark` 로 `awaiting_impl` 을 단 파일.

    ⚠️ 이 형태가 생기면 위 함수 단위 셈이 **과소**가 된다. 그래서 세는 대신 **금지**한다 -
       개수 대조의 전제를 지키는 쪽이 세는 규칙을 복잡하게 만드는 것보다 싸다.
    """
    found: list[str] = []
    for path in sorted((_ROOT / "test").rglob("test_*.py")):
        if "__pycache__" in path.parts:
            continue
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if (
                isinstance(node, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "pytestmark" for t in node.targets)
                and "awaiting_impl" in ast.dump(node.value)
            ):
                found.append(path.relative_to(_ROOT).as_posix())
    return tuple(found)


def test_the_tree_scan_actually_reads_the_tests() -> None:
    """🔒 양성 대조. 트리 스캔이 0개 파일을 읽으면 아래 개수 대조가 공허해진다."""
    files = [
        path for path in (_ROOT / "test").rglob("test_*.py") if "__pycache__" not in path.parts
    ]
    assert len(files) >= 300, f"테스트 파일을 {len(files)}개만 찾았다 - 스캔이 깨졌다"
    assert not _modules_marked_awaiting_impl(), (
        f"모듈 수준 `pytestmark` 로 `awaiting_impl` 을 단 파일이 생겼다: "
        f"{_modules_marked_awaiting_impl()}. 함수 단위 셈이 과소가 되므로 "
        "함수 데코레이터로 옮기거나 `_awaiting_impl_functions` 를 고쳐라."
    )


def test_the_documented_red_count_matches_the_tree() -> None:
    """🚨 **정본 RED**: `TESTING.md` 가 적은 활성 RED 개수가 실물과 같아야 한다.

    🔴 실측 2026-09-05. `TESTING.md` 는 *"활성 `awaiting_impl` RED는 **1개**다(2026-08-30)"*
       라고 적고 그 1건이 종착점 T1 이라 *"한 번도 초록이었던 적이 없다"* 고 이어 갔다.
       그런데 2026-09-04 에 결제 벤더가 정해지며 그 마커는 제거됐고 실제 개수는 **0** 이었다.
       `docs/agents/e2e-control.md` 는 그날 정정을 받았지만 `TESTING.md` 는 받지 못했다.

    🔒 `AGENTS.md` 문서 위계에서 `TESTING.md` 는 **RED 인벤토리의 정본**이다. 정본이 하나
       틀리면 그것을 읽고 시작하는 에이전트는 있지도 않은 차단 항목을 우회하려 든다.

    ⚠️ 개수는 손으로 세지 않는다. `uv run pytest -m awaiting_impl --collect-only` 가
       사람이 쓰는 정본 명령이고, 이 센서는 같은 사실을 AST 로 싸게 확인한다.
    """
    text = _TESTING_MD.read_text(encoding="utf-8")
    match = _DOCUMENTED_RED_COUNT.search(text)
    assert match, (
        "`TESTING.md` 에서 활성 RED 개수 문장을 못 찾았다. 문장을 지웠다면 이 센서도 "
        "함께 지워라 - 찾지 못하는 센서는 아무것도 지키지 않는다."
    )

    claimed = int(match.group(1))
    actual = _awaiting_impl_functions()
    assert claimed == len(actual), (
        f"`TESTING.md` 는 활성 RED 를 {claimed}개라 적었지만 실물은 {len(actual)}개다: "
        f"{list(actual)}. 문서를 실측으로 고쳐라."
    )
