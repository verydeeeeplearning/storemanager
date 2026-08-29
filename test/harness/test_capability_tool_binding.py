"""capability 선언 도구 ↔ 도구 실물 등록부의 **차집합** (PLAN_60 P2.3 · A5/A6).

## 두 방향은 다른 질문이다

| 방향 | 묻는 것 | 틀리면 |
|---|---|---|
| 카탈로그 → 등록부 | 선언한 도구가 **실재하는가** | 없는 도구 선언 → run 생성이 거부 |
| 등록부 → 카탈로그 | 만든 도구를 **누가 쓰는가** | 부를 capability 가 없다 (A5/A6) |

🔴 앞 방향은 **2026-08-24 에 실제로 깨졌다** — 카탈로그가 `"execute"` 를 선언했는데
등록부에 그 이름이 없었다. 지금은 깨끗하고(실측 2026-08-29), 이 파일이 **되깨지는 것을**
막는다.

## 🔒 등록부를 잘못 고르면 오진 13건이 나온다

처음에 `LOCAL_SYNC_TOOL_NAMES`(6개)와 비교했다가 *"미등록 13건"* 이라는 결론이 나왔다.
**틀렸다.** 그것은 `ToolExecutionRegistry` 의 **로컬 동기 핸들러** 목록일 뿐이고, MCP·
샌드박스 도구는 실행기가 붙을 때 더해지며, 도구 **실물 등록부**는 따로 있다 —
`TOOL_SPECS`(`kernel/policy_hook.py`, 31개: 이름·인자 스키마·해시·risk tier·sanitizer).

⚠️ 이름이 비슷한 목록이 여럿일 때 아무거나 집으면 **차집합 전체가 거짓**이 된다
([[grep-shaped-conclusions]]). 정본은 `TOOL_SPECS` 다.

## 실측 (2026-08-29)

- 카탈로그 → 등록부: **미등록 0건** ✅
- 도구를 **하나도 선언하지 않은** capability **7개** — `mon02` · `exe02` · `int01` ·
  `int02` · `inc01` · `gro01` · `gro03`
- 등록부에 있는데 **아무 capability 도 쓰지 않는** 도구 **12개**

🔒 그 12개 중 `commit_grant` 는 **결정 U7(지원사업 자동 제출 제외)의 구현**이다 — 없어서
안 쓰는 게 아니라 **일부러 배정하지 않은 것**이고, `test_excluded_scope.py` 가 그것을
따로 지킨다. 나머지 11개는 *"만들었는데 아직 안 쓰는"* 쪽이다. **둘을 섞어 세면
'U7 이 풀렸다' 를 못 본다.**
"""

from __future__ import annotations

from src.domain.services.capability_catalog import CAPABILITY_CATALOG
from src.infrastructure.kernel.policy_hook import TOOL_SPECS

#: 🔒 **의도적으로 어느 capability 에도 배정하지 않은 도구.** 여기 있는 것은 공백이
#: 아니라 **결정**이다. 늘리려면 그 결정이 어디에 적혀 있는지 함께 적어라.
_DELIBERATELY_UNBOUND = {
    "commit_grant": "U7(2026-08-27) — 지원사업 **자동 제출**만 제외. 기능은 유지하되 "
    "어느 capability 도 이 도구를 부르지 못한다. `test_excluded_scope.py` 가 정본.",
}

#: 도구가 아직 하나도 안 붙은 capability. 🔴 공백이지 결정이 아니다 — A5/A6 이 닫는다.
_UNBOUND_CAPABILITIES = {"mon02", "exe02", "int01", "int02", "inc01", "gro01", "gro03"}


def _catalog_items() -> list[object]:
    catalog = CAPABILITY_CATALOG
    return list(catalog.values()) if hasattr(catalog, "values") else list(catalog)


def _key(item: object) -> str:
    return str(getattr(item, "capability_id", getattr(item, "key", "?")))


def _declared(item: object) -> set[str]:
    return set(getattr(item, "tool_names", ()) or ())


def _spec_names() -> set[str]:
    return set(TOOL_SPECS.keys()) if isinstance(TOOL_SPECS, dict) else set(TOOL_SPECS)


def test_the_two_registries_are_both_populated() -> None:
    """🔒 양성 대조 — 한쪽이 비면 아래 차집합이 **전부 공허**하다."""
    specs, items = _spec_names(), _catalog_items()
    assert len(specs) >= 20, f"`TOOL_SPECS` 가 {len(specs)}개다 — 등록부를 잘못 집었다"
    assert len(items) >= 10, f"카탈로그가 {len(items)}개다 — 파싱을 확인하라"
    assert "okf_search" in specs, "앵커 도구가 등록부에 없다 — 다른 목록을 보고 있다"
    declared = {name for item in items for name in _declared(item)}
    assert len(declared) >= 15, f"선언된 도구가 {len(declared)}개뿐이다 — 비교가 공허해진다"


def test_no_capability_declares_a_tool_that_does_not_exist() -> None:
    """🚨 **정본 회귀 가드** — 2026-08-24 에 실제로 깨졌던 방향.

    ⚠️ 실재하지 않는 도구를 선언하면 **run 생성이 통째로 거부된다**
    (`tenant policy tool '…' is unknown`). 증상은 그 capability 하나가 아니라
    *"에이전트가 아무것도 안 한다"* 로 보인다.
    """
    specs = _spec_names()
    broken = {
        _key(item): sorted(_declared(item) - specs)
        for item in _catalog_items()
        if _declared(item) - specs
    }
    assert broken == {}, (
        f"카탈로그가 등록부에 없는 도구를 선언한다: {broken}\n"
        "`TOOL_SPECS`(`kernel/policy_hook.py`)에 도구를 등록하거나 카탈로그 선언을 고쳐라. "
        "그대로 두면 해당 테넌트의 run 생성이 전부 거부된다."
    )


def test_the_capabilities_without_tools_are_the_ones_we_know_about() -> None:
    """🔴 **A5/A6 결선 공백 등재** — 도구가 하나도 안 붙은 capability.

    🥇 이것이 **줄면** 좋은 소식이다(결선이 진행됐다). **늘면** 새 capability 가 도구
    없이 등록됐다는 뜻이고, 그 capability 는 지시를 받아도 아무것도 하지 못한다.

    ⚠️ 둘 다 여기서 빨개진다 — 어느 쪽인지는 실패 메시지가 말한다.
    """
    actual = {_key(item) for item in _catalog_items() if not _declared(item)}
    closed = _UNBOUND_CAPABILITIES - actual
    opened = actual - _UNBOUND_CAPABILITIES
    assert actual == _UNBOUND_CAPABILITIES, (
        f"도구 없는 capability 목록이 바뀌었다.\n"
        f"  🥇 결선됨(목록에서 내려라): {sorted(closed)}\n"
        f"  🔴 새로 비었음: {sorted(opened)}\n"
        "새로 비었다면 그 capability 는 지시를 받아도 **아무것도 하지 못한다** — "
        "도구를 붙이거나, 의도적이면 근거와 함께 이 목록에 등재하라."
    )


def test_unbound_tools_separate_decisions_from_gaps() -> None:
    """등록부에만 있고 아무도 안 쓰는 도구 — **결정과 공백을 섞지 않는다.**

    🔒 `commit_grant` 는 U7 의 구현이다. 나머지와 한 덩어리로 세면, 그것이 어느 날
    capability 에 배정돼도 *"미사용 도구가 하나 줄었네"* 로만 보인다 — **U7 이 풀린
    것을 못 본다.**
    """
    specs = _spec_names()
    used = {name for item in _catalog_items() for name in _declared(item)}
    unbound = specs - used

    for tool, why in _DELIBERATELY_UNBOUND.items():
        assert len(why) >= 40, f"{tool} 의 미배정 근거가 너무 짧다"
        assert tool in specs, f"{tool} 이 등록부에서 사라졌다 — 근거를 다시 확인하라"
        assert tool in unbound, (
            f"🚨 `{tool}` 이 이제 capability 에 배정돼 있다.\n"
            f"근거: {why}\n"
            "이것은 **결정이 뒤집힌 것**이다. 사용자 확인 없이 열렸다면 되돌려라."
        )

    # 나머지는 *공백* 이다 — 세어만 두고 막지 않는다. 막으면 도구를 먼저 만들고 나중에
    # 배선하는 정상 순서가 불가능해진다.
    gaps = sorted(unbound - set(_DELIBERATELY_UNBOUND))
    assert len(gaps) <= 15, (
        f"배선되지 않은 도구가 {len(gaps)}개로 늘었다: {gaps}\n"
        "도구를 만드는 속도가 결선하는 속도를 앞지르고 있다. "
        "A5/A6 결선을 진행하거나, 안 쓸 도구면 등록부에서 내려라."
    )
