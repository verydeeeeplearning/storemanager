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

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_WEB = _ROOT / "web"

_LINE_COMMENT = re.compile(r"//[^\n]*")
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)

#: 화면이 부르는 것이 확인된 문 — 여기 있으면 **반드시** 호출자가 있어야 한다.
_WIRED: tuple[str, ...] = ()

#: 아직 화면이 없는 문과 **그 이유**. 🔒 이유 없이 이름만 넣지 않는다.
_NOT_YET: dict[str, str] = {
    "/api/inventory/snapshots": "재고 입력 화면은 C8 Phase 4 가 만든다",
    "/api/inventory/policies/": "발주 정책 입력 화면은 C8 Phase 4 가 만든다",
}

#: 🔒 양성 대조 — 이미 화면이 부르는 문. 이것이 안 잡히면 추출 패턴이 낡은 것이고,
#:    그러면 위의 `assert callers == []` 은 **공허하게** 통과한다.
_ALREADY_CALLED = "/api/inventory/status"


def _code(path: Path) -> str:
    return _LINE_COMMENT.sub("", _BLOCK_COMMENT.sub("", path.read_text(encoding="utf-8")))


def _web_sources() -> dict[str, str]:
    """화면·컴포넌트·lib 본문(주석 제거).

    🔒 라우트 핸들러(`web/app/api`)는 뺀다 — 그쪽은 **문 자체**라, 포함하면 문이
       있다는 사실이 곧 호출자로 세어진다.
    """

    sources: dict[str, str] = {}
    for folder in (_WEB / "app", _WEB / "components", _WEB / "lib"):
        for path in folder.rglob("*.ts*"):
            if "/api/" in path.as_posix() or ".test." in path.name:
                continue
            sources[path.relative_to(_ROOT).as_posix()] = _code(path)
    return sources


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
    """🔒 등재된 공백 — 화면이 생기면 빨개진다. 그때 `_WIRED` 로 옮겨라."""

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
        "/api/inventory/status": _WEB / "app" / "api" / "inventory" / "status" / "route.ts",
    }
    for door in (*_WIRED, *_NOT_YET):
        path = routes.get(door)
        assert path is not None and path.exists(), (
            f"등재된 문 `{door}` 의 라우트 파일이 없다 — 이름이 틀렸거나 라우트가 옮겨졌다."
        )
