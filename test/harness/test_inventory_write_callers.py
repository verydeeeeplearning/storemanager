"""재고 쓰기 두 문에 **부르는 화면이 있는가** (PLAN_54 C8 Phase 3·4).

## 🔴 무엇이 있었나 (실측 2026-08-23)

재고 화면은 두 문장을 띄우고 있었다 — *"재고 스냅샷이 아직 없습니다"* 와 품목마다
*"발주 정책이 없어 판단하지 못했습니다"*. 둘 다 **맞는 말**이었다. 그런데 그것을
넣는 문이 웹에 없었다: 백엔드에는 `POST /v1/inventory/snapshots` 와
`PUT /v1/inventory/policies/{sku}` 가 처음부터 있었고, **BFF 가 없었다.**

읽기(`/v1/inventory/status`)만 뚫려 있어서 화면은 결함이 아니라 **정상 안내처럼**
보였다 — 이 레포가 반복해 겪은 *"받을 문이 없다"* 의 F07 판이다.

## 🔒 왜 단언으로 적는가

Phase 3 은 문(BFF)까지고 입력 화면은 Phase 4 다. 그 사이를 주석으로 적으면 상태가
바뀔 때 갱신이 강제되지 않는다. 화면이 생기는 순간 이 파일이 빨개지고, 그때
`_NOT_YET` 에서 `_WIRED` 로 옮기는 것이 그 작업의 일부가 된다.
"""

from __future__ import annotations

from pathlib import Path

from test.web_reachability import mounted as _mounted
from test.web_reachability import reachable_from_screens as _reachable_from_screens
from test.web_reachability import web_sources as _web_sources

_ROOT = Path(__file__).resolve().parents[2]
_WEB = _ROOT / "web"

#: 화면이 부르는 것이 확인된 문 — 여기 있으면 **반드시** 호출자가 있어야 한다.
#:
#: 🔴 C8 Phase 3 에서는 둘 다 `_NOT_YET` 이었다(입력 화면이 Phase 4 였다). Phase 4 가
#:    `InventoryEntryForm` 을 배선하면서 이 파일이 빨개졌고, 그때 여기로 옮겼다 —
#:    등재된 공백이 의도한 대로 동작한 자리다.
_WIRED: tuple[str, ...] = (
    "/api/inventory/snapshots",
    "/api/inventory/policies/",
)

#: 아직 화면이 없는 문과 **그 이유**. 🔒 이유 없이 이름만 넣지 않는다.
_NOT_YET: dict[str, str] = {}

#: 🔒 양성 대조 — 이미 화면이 부르는 문. 이것이 안 잡히면 추출 패턴이 낡은 것이고,
#:    그러면 위의 `assert callers == []` 은 **공허하게** 통과한다.
#:
#: ⚠️ 2026-10-07 (PLAN_70 Phase 2 GS-3): 원래 `/api/inventory/status` 였다. 그 읽기 BFF 는 구
#:    `[surface]` 의 `orders` 화면(`LiveFeatureSurface`)이 유일한 호출처여서 화면과 함께 지웠고
#:    (새 재고 화면 `/store/inventory` 는 상류를 서버에서 직접 읽는다), 양성 대조는 여러 화면이
#:    상시 부르는 `/api/stores` 로 바꿨다.
_ALREADY_CALLED = "/api/stores"


def _callers(door: str) -> list[str]:
    return sorted(name for name, source in _web_sources().items() if door in source)


def test_the_inventory_is_not_empty() -> None:
    """🔒 양성 대조 — 열거가 비면 아래 전부가 공허하게 통과한다."""

    sources = _web_sources()
    assert len(sources) >= 100, f"웹 소스를 {len(sources)}개만 찾았다 — 열거가 어긋났다"
    assert _callers(_ALREADY_CALLED), (
        f"이미 부르고 있는 `{_ALREADY_CALLED}` 조차 못 찾았다 — 추출이 낡았다."
    )


def test_the_wired_doors_have_callers() -> None:
    """🔴 문만 있고 부르는 화면이 없으면 안내문이 결함을 가린다."""

    missing = [door for door in _WIRED if not _callers(door)]
    assert not missing, (
        f"부르는 화면이 없는 문: {missing}. 백엔드·BFF·본문 검증은 전부 있는데 "
        "화면만 없는 상태로 돌아간 것이다."
    )


def test_the_unwired_doors_are_still_unwired() -> None:
    """🔒 등재된 공백 — 화면이 생기면 빨개진다. 그때 `_WIRED` 로 옮겨라.

    ⚠️ 지금은 `_NOT_YET` 이 비어 있어 **공허하게 통과한다.** 그것이 옳은 상태다 —
       재고 쓰기 문 둘에 다 화면이 생겼다. 새 문을 열면서 화면을 미룰 때 여기에
       이유와 함께 등재하라(그때 이 테스트가 다시 일을 한다).
    """

    appeared = {door: _callers(door) for door in _NOT_YET if _callers(door)}
    assert not appeared, (
        f"등재된 공백에 화면이 생겼다: {appeared}. 잘된 일이다 — `_NOT_YET` 에서 "
        "`_WIRED` 로 옮기고, 그 화면이 만드는 본문이 BFF 검사를 통과하는지 "
        "`web/lib/bff-seam.test.ts` 에 한 줄 더하라."
    )


def test_every_declared_door_actually_exists() -> None:
    """🔒 등재한 문이 실재하는가 — 이름을 틀리면 위 두 검사가 **둘 다** 공허해진다.

    🔴 `assert callers == []` 는 문 이름이 오타여도 통과한다(아무도 안 부르니까).
       그래서 라우트 파일이 실제로 있는지 따로 묻는다.
    """

    routes = {
        "/api/inventory/snapshots": _WEB / "app" / "api" / "inventory" / "snapshots" / "route.ts",
        "/api/inventory/policies/": (
            _WEB / "app" / "api" / "inventory" / "policies" / "[sku]" / "route.ts"
        ),
    }
    for door in (*_WIRED, *_NOT_YET):
        path = routes.get(door)
        assert path is not None and path.exists(), (
            f"등재된 문 `{door}` 의 라우트 파일이 없다 — 이름이 틀렸거나 라우트가 옮겨졌다."
        )


def test_the_forms_that_call_those_doors_are_actually_on_a_screen() -> None:
    """🔴 코드가 **있는 것**과 화면이 **그리는 것**은 다르다 (실측 2026-08-23).

    처음 이 파일은 "문 이름이 production 소스에 있는가" 만 물었다. 그런데 폼 컴포넌트
    자체가 그 문자열을 갖고 있으므로, **화면에서 폼을 떼어 내도 초록**이었다 —
    뮤테이션으로 확인했다. 이 레포가 반복해 겪은 *"배선이 있다 ≠ 배선이 돈다"* 의
    또 한 형태다. 그래서 화면에서 import 를 따라 닿는지 따로 묻는다.
    """
    reachable = _reachable_from_screens()
    unreachable: list[str] = []
    for door in _WIRED:
        callers = _callers(door)
        assert callers, f"`{door}` 를 부르는 파일이 없다 — 위 테스트가 먼저 잡았어야 한다."
        if not any(caller in reachable for caller in callers):
            unreachable.append(f"{door} ← {callers}")
    assert not unreachable, (
        "문을 부르는 코드가 어떤 화면에서도 닿지 않는다: "
        + "; ".join(unreachable)
        + " — 파일은 남아 있으니 다른 검사는 전부 통과한다."
    )


def test_the_reachability_probe_is_not_vacuous() -> None:
    """🔒 양성 대조 — 닿는 집합이 헐거우면 위 검사가 통째로 헛돈다."""

    assert _mounted("FeatureScreenShell"), (
        "이미 모든 기능 화면이 그리는 `FeatureScreenShell` 조차 못 찾았다 — 추출이 낡았다."
    )
    assert not _mounted("컴포넌트가아닌이름"), "존재하지 않는 이름을 찾아냈다 — 패턴이 너무 넓다."
    reachable = _reachable_from_screens()
    assert "web/lib/feature-views.ts" in reachable, (
        "모든 기능 화면이 쓰는 파서조차 닿지 않는다 — import 추적이 어긋났다."
    )
    # 🔒 전부를 닿는 것으로 세면 아무것도 막지 못한다. ⚠️ 대조 대상은 **웹 소스 전체**다
    #    (`_by_stem()` 은 components·lib 만 세는데 닿는 집합에는 화면도 들어 있다).
    assert len(reachable) < len(_web_sources()), (
        "모든 파일이 닿는 것으로 나왔다 — 추적이 너무 넓다."
    )
