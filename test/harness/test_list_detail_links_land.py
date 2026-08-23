"""목록이 만들어 내는 **상세 링크가 실제로 착지하는가** (PLAN_54 C7 Phase 2).

## 🔴 무엇이 있었나

상세 엔드포인트(`GET /v1/incidents/{id}` · `/v1/customer-cases/{id}`)도 BFF 라우트도 둘 다
있었는데 **화면이 0장**이라 지나는 사람이 없었다. F08 목록은 종류 라벨만 그려서 문의
다섯 건이 *"문의"* 다섯 줄이었고, 눌러 들어갈 곳이 없었다.

## 🔒 왜 존재 검사로 부족한가

이 레포는 링크 검증이 통과했는데 F02 가 매출 대시보드를 가리킨 적이 있다 — 두 화면 다
렌더되니 눌러 봐도 404 가 안 난다. 그래서 여기서는 **세 겹**을 본다:

  ① 목록이 내는 `detailPath` 에 **동적 세그먼트 page 파일이 실재한다**
  ② 그 상세 화면이 부르는 상류가 **백엔드 OpenAPI 에 실재한다** — 없으면 404 가
     "요청을 처리하지 못했습니다" 로 뭉개져 원인이 화면 어디에도 안 남는다
  ③ 상세의 `back` 이 **자기를 부른 목록으로 돌아간다** — 다른 곳으로 보내면 점주는
     "본다 → 파고든다 → 돌아온다" 의 마지막에서 길을 잃는다

⚠️ 이 센서는 **경로**만 본다. 권한·응답 형태는 보지 않는다.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_WEB_APP = _ROOT / "web" / "app"

_DETAIL_PATH = re.compile(r"detailPath: *'(?P<path>/[^']*)'")
_UPSTREAM = re.compile(r'upstream="(?P<path>/v1/[^"]*)"')
_BACK = re.compile(r'back="(?P<path>/[^"]*)"')
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT = re.compile(r"^\s*//.*$", re.M)


def _code(path: Path) -> str:
    """주석을 걷어낸 본문. ⚠️ 이 레포의 주석은 **옛 경로**를 설명으로 인용한다."""
    source = path.read_text(encoding="utf-8")
    return _LINE_COMMENT.sub("", _BLOCK_COMMENT.sub("", source))


@lru_cache(maxsize=1)
def _detail_paths() -> tuple[tuple[Path, str], ...]:
    """(그 링크를 내는 목록 page 파일, `detailPath` 값)."""
    found: list[tuple[Path, str]] = []
    for page in _WEB_APP.rglob("page.tsx"):
        for match in _DETAIL_PATH.finditer(_code(page)):
            found.append((page, match.group("path")))
    return tuple(found)


def _dynamic_page(detail_path: str) -> Path | None:
    """`/store/incidents` → `web/app/store/incidents/[…]/page.tsx`."""
    parent = _WEB_APP / Path(detail_path.strip("/"))
    if not parent.is_dir():
        return None
    for child in parent.iterdir():
        if child.is_dir() and child.name.startswith("[") and (child / "page.tsx").is_file():
            return child / "page.tsx"
    return None


@lru_cache(maxsize=1)
def _backend_paths() -> frozenset[str]:
    """OpenAPI 가 정본이다.

    ⚠️ `app.routes` 를 훑지 마라 — 이 FastAPI 버전은 include 된 라우터를 경로 없는
       래퍼로 감싸서 157개가 11개로 보인다(이 레포 실측).
    """

    from src.infrastructure.api.main import create_app

    return frozenset(create_app(readiness_probe=lambda: []).openapi()["paths"])


def test_there_are_detail_links_to_check() -> None:
    """🔒 양성 대조 — 열거가 비면 아래 전부가 공허하게 통과한다."""

    found = _detail_paths()
    assert len(found) >= 2, (
        f"`detailPath` 를 {len(found)}건만 찾았다. 목록이 상세로 가는 길을 잃었거나 "
        "추출 패턴이 낡았다 — 둘 다 이 파일이 잡으려는 것이다."
    )


def test_every_detail_link_has_a_screen() -> None:
    """① 링크가 가리키는 자리에 화면이 실재한다."""

    missing = [
        f"{page.relative_to(_ROOT)} → {path}"
        for page, path in _detail_paths()
        if _dynamic_page(path) is None
    ]
    assert not missing, f"갈 곳이 없는 상세 링크: {missing}. 없는 링크보다 나쁘다 — 누르면 404 다."


def test_every_detail_screen_calls_a_real_upstream() -> None:
    """② 상세가 부르는 상류가 백엔드에 실재한다.

    🔴 없으면 백엔드가 404 를 주고 화면은 *"불러오지 못했습니다"* 만 띄운다 —
       경로가 틀렸다는 사실이 어디에도 안 남는다.
    """

    backend = _backend_paths()
    assert len(backend) >= 50, f"백엔드 경로를 {len(backend)}개만 찾았다 — 열거가 어긋났다"

    broken: list[str] = []
    for _, path in _detail_paths():
        screen = _dynamic_page(path)
        if screen is None:
            continue
        for match in _UPSTREAM.finditer(_code(screen)):
            upstream = match.group("path")
            # 상세는 `${upstream}/${id}` 로 부른다 — 백엔드에 그 형태가 있어야 한다.
            if not any(
                item.startswith(f"{upstream}/{{") and item.count("/") == upstream.count("/") + 1
                for item in backend
            ):
                broken.append(f"{screen.relative_to(_ROOT)} → {upstream}/{{id}}")
    assert not broken, f"백엔드에 없는 상류를 부르는 상세: {broken}"


def test_every_detail_screen_goes_back_to_its_list() -> None:
    """③ 돌아가는 길이 자기를 부른 목록이다."""

    wrong: list[str] = []
    for _, path in _detail_paths():
        screen = _dynamic_page(path)
        if screen is None:
            continue
        backs = [match.group("path") for match in _BACK.finditer(_code(screen))]
        if backs != [path]:
            wrong.append(f"{screen.relative_to(_ROOT)}: back={backs} (기대 {path})")
    assert not wrong, f"목록으로 돌아가지 않는 상세: {wrong}"
