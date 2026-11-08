"""QA 전수 스모크 manifest 가 **실제 라우트**와 어긋나는 것을 막는 센서.

## 왜 pytest 쪽에 있는가

이 사실을 Playwright 스위트 안에서 검사하면, 그 스위트가 안 돌 때 함께 침묵한다.
QA project 는 CI 에서 돌지 않으므로(결정 2026-08-24) 어긋남이 **몇 주 동안 조용할 수
있다.** 상시 도는 pytest 가 대신 본다 — `test_live_e2e_harness_contract.py` 가 라이브
하네스에 대해 하는 일과 같은 배치다.

## 무엇을 고정하는가

1. manifest 라우트 집합 == 디스크의 `page.tsx` 라우트 집합 (`/[surface]` 만 예외)
2. manifest 의 기대 제목 == 그 페이지가 선언한 `metadata.title`

2번이 없으면 화면 제목을 바꾼 커밋이 **스모크를 46건 중 1건 실패**로 만들고, 그 실패는
제품 결함처럼 읽힌다. 여기서 먼저 빨개지면 원인이 "manifest 를 안 고쳤다"로 보인다.

🔒 **역방향(제목을 manifest 에서 생성)으로 만들지 않는다.** 센서가 대상을 재구성하면
   검사가 아니라 정의가 된다. 두 곳에 적고 **대조**한다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_APP_DIR = _REPO_ROOT / "web" / "app"
_MANIFEST = _REPO_ROOT / "e2e" / "qa" / "screens.manifest.ts"

# `/[surface]` 는 프로토타입 24종의 컨테이너이고 사용자 결정으로 이번 범위에서 빠졌다
# (2026-08-24). 목록에서 조용히 사라지는 것과 **의도된 부재**를 구별하려고 여기 적는다.
_EXEMPT_ROUTES = frozenset({"/[surface]"})


def _disk_routes() -> dict[str, Path]:
    routes: dict[str, Path] = {}
    for page in _APP_DIR.rglob("page.tsx"):
        rel = page.parent.relative_to(_APP_DIR).as_posix()
        routes["/" if rel == "." else f"/{rel}"] = page
    return routes


def _declared_title(page: Path) -> str | None:
    source = page.read_text(encoding="utf-8")
    match = re.search(
        r"export\s+const\s+metadata(?:\s*:\s*Metadata)?\s*=\s*\{\s*title:\s*'([^']+)'",
        source,
    )
    return match.group(1) if match else None


@dataclass(frozen=True)
class ManifestEntry:
    title: str | None
    inherited_title: bool
    development: bool
    heading: str | None
    redirect: bool


def _manifest_entries() -> dict[str, ManifestEntry]:
    """Declared route identities; only explicit `title: null` means redirect."""
    source = _MANIFEST.read_text(encoding="utf-8")
    body = source[source.index("export const QA_SCREENS") :]
    entries: dict[str, ManifestEntry] = {}
    for block in re.finditer(r"route:\s*'([^']+)'((?:.|\n)*?)(?=route:\s*'|\Z)", body):
        route, rest = block.group(1), block.group(2)
        title = re.search(r"title:\s*(?:'([^']*)'|(null))", rest)
        heading = re.search(r"heading:\s*'([^']+)'", rest)
        entries[route] = ManifestEntry(
            title=None if (title and title.group(2)) else (title.group(1) if title else ""),
            inherited_title=bool(re.search(r"titleSource:\s*'layout'", rest)),
            development=bool(re.search(r"surface:\s*'development'", rest)),
            heading=heading.group(1) if heading else None,
            redirect="redirectTo:" in rest,
        )
    return entries


def _layout_default_title() -> str:
    source = (_APP_DIR / "layout.tsx").read_text(encoding="utf-8")
    match = re.search(
        r"export\s+const\s+metadata\s*:\s*Metadata\s*=\s*\{\s*"
        r"title:\s*\{\s*default:\s*'([^']+)'",
        source,
    )
    assert match, "루트 레이아웃의 기본 제목 선언을 찾지 못했습니다"
    return match.group(1)


@pytest.mark.parametrize("annotation", ["", ": Metadata"])
def test_declared_title_reads_both_real_metadata_declaration_forms(tmp_path, annotation):
    page = tmp_path / "page.tsx"
    page.write_text(
        f"export const metadata{annotation} = {{ title: '우리 가게' }};", encoding="utf-8"
    )
    assert _declared_title(page) == "우리 가게"


def test_development_lab_explicitly_inherits_title_without_claiming_a_redirect():
    entry = _manifest_entries()["/dev/manager-motion"]
    page = _APP_DIR / "dev" / "manager-motion" / "page.tsx"
    assert entry.development and entry.inherited_title and not entry.redirect
    assert entry.title == _layout_default_title() and _declared_title(page) is None
    assert re.search(
        r"if\s*\(\s*process\.env\.NODE_ENV\s*===\s*['\"]production['\"]\s*\)\s*notFound\s*\(\s*\)",
        page.read_text(encoding="utf-8"),
    )
    component = (_REPO_ROOT / "web" / "components" / "ManagerMotionLab.tsx").read_text(
        encoding="utf-8"
    )
    assert entry.heading and re.search(
        rf"<h1\b[^>]*>\s*{re.escape(entry.heading)}\s*</h1>", component
    )


def test_manifest_covers_every_real_screen() -> None:
    disk = _disk_routes()
    # 🔒 양성 대조 — 0건이면 아래 집합 비교가 공허하게 통과한다.
    assert len(disk) > 40, f"라우트 열거가 실패했다(발견 {len(disk)}개) — 글롭이 형태를 놓쳤다"

    manifest = _manifest_entries()
    assert len(manifest) > 40, f"manifest 파싱이 실패했다(발견 {len(manifest)}개)"

    expected = set(disk) - _EXEMPT_ROUTES
    missing = sorted(expected - set(manifest))
    extra = sorted(set(manifest) - expected)

    assert not missing, (
        f"manifest 에 없는 실 화면 {len(missing)}개: {missing}\n"
        "새 화면을 만들었으면 e2e/qa/screens.manifest.ts 에 한 줄 더한다 — "
        "목록에 없는 화면은 **검사되지 않는다**."
    )
    assert not extra, (
        f"manifest 에만 있는 라우트 {len(extra)}개: {extra}\n"
        "화면을 지웠거나 경로를 옮겼다. 옮긴 경우 manifest 의 route 도 같이 옮긴다."
    )


def test_manifest_titles_match_what_each_page_declares() -> None:
    disk = _disk_routes()
    manifest = _manifest_entries()

    mismatched: list[str] = []
    for route, entry in sorted(manifest.items()):
        expected_title = entry.title
        page = disk.get(route)
        if page is None:
            continue  # 위 테스트가 이미 실패로 보고한다
        declared = _declared_title(page)
        if entry.inherited_title:
            assert declared is None and expected_title == _layout_default_title(), route
            assert not entry.redirect and entry.heading, route
            continue
        if expected_title is None:
            assert entry.redirect, f"{route}: 제목 없는 화면을 리다이렉트로 잘못 분류했습니다"
            # 리다이렉트를 기대하는 화면은 제목을 선언하지 않아야 자연스럽다.
            if declared is not None:
                mismatched.append(f"{route}: manifest=redirect 인데 페이지는 '{declared}' 를 선언")
            continue
        if declared != expected_title:
            mismatched.append(f"{route}: manifest='{expected_title}' vs 페이지='{declared}'")

    assert not mismatched, (
        "manifest 의 기대 제목이 페이지 선언과 다르다:\n  " + "\n  ".join(mismatched) + "\n"
        "제목을 바꿨으면 manifest 도 같이 바꾼다. 안 바꾸면 스모크가 **제품 결함처럼** 빨개진다."
    )
