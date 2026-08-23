"""웹 코드가 **화면에서 닿는가** — 하네스 센서 공용 (PLAN_54 C8 Phase 6).

🔴 **왜 공용으로 뺐나** (실측 2026-08-23). 조치 호출자를 세는 센서 둘이 같은 구멍을
   갖고 있었다 — *"그 URL 문자열이 production 소스 어딘가에 있는가"* 만 물었다. 그런데
   **폼 컴포넌트 자체가 그 문자열을 갖고 있으므로**, 화면에서 그 컴포넌트를 떼어 내도
   초록이었다(뮤테이션으로 확인). 이 레포가 반복해 겪은 *"배선이 있다 ≠ 배선이 돈다"* 다.

🔒 화면(`web/app/**.tsx`)이 `<Component>` 로 그리는 것에서 시작해 **import 를 따라**
   닿는 파일 집합을 만든다. 문을 부르는 코드가 컴포넌트에 있으라는 법이 없기 때문이다 —
   발주 규칙 경로는 `lib/inventory-entry.ts` 의 `policyPath()` 가 만든다.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"

_LINE_COMMENT = re.compile(r"//[^\n]*")
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_IMPORT = re.compile(r"import\s[^;]*?from\s+'[^']*';", re.DOTALL)


def code(path: Path) -> str:
    """주석을 걷어낸 본문 — 설명문에 헛맞지 않게."""
    return _LINE_COMMENT.sub("", _BLOCK_COMMENT.sub("", path.read_text(encoding="utf-8")))


def strip_imports(source: str) -> str:
    """🔴 **import 는 그리는 것도 부르는 것도 아니다.**"""
    return _IMPORT.sub("", source)


def web_sources() -> dict[str, str]:
    """화면·컴포넌트·lib 본문(주석 제거).

    🔒 라우트 핸들러(`web/app/api`)는 뺀다 — 그쪽은 **문 자체**라, 포함하면 문이
       있다는 사실이 곧 호출자로 세어진다.
    """
    sources: dict[str, str] = {}
    for folder in (WEB / "app", WEB / "components", WEB / "lib"):
        for path in folder.rglob("*.ts*"):
            if "/api/" in path.as_posix() or ".test." in path.name:
                continue
            sources[path.relative_to(ROOT).as_posix()] = code(path)
    return sources


def by_stem() -> dict[str, str]:
    """`components`·`lib` 파일 이름(확장자 제외) → 상대경로."""
    stems: dict[str, str] = {}
    for folder in (WEB / "components", WEB / "lib"):
        for path in folder.rglob("*.ts*"):
            if ".test." in path.name:
                continue
            stems[path.stem] = path.relative_to(ROOT).as_posix()
    return stems


def mounted(component: str) -> list[str]:
    """`<Component` 를 실제로 그리는 `web/app` 파일들."""
    found: list[str] = []
    for path in sorted((WEB / "app").rglob("*.tsx")):
        if "/api/" in path.as_posix() or ".test." in path.name:
            continue
        if f"<{component}" in strip_imports(code(path)):
            found.append(path.relative_to(ROOT).as_posix())
    return found


def reachable_from_screens() -> set[str]:
    """화면에서 실제로 닿는 파일들.

    규칙이 둘로 나뉜다 — 그 차이가 이 함수의 전부다:

    * **컴포넌트**(`web/components/`)는 `<Name` 으로 **그려져야** 닿는다. import 만으로
      세면, JSX 를 지워도 import 줄이 남아 초록이다(실측 — 만드는 폼을 떼어 냈는데
      센서가 조용했다).
    * **라이브러리**(`web/lib/`)는 import 되면 닿는다. 문을 부르는 코드가 컴포넌트에
      있으라는 법이 없다 — 발주 규칙 경로는 `lib/inventory-entry.ts` 가 만든다.

    ⚠️ **정적으로 볼 수 없는 것**: 셸이 `footer` 를 받아 놓고 **호출하지 않는** 경우.
       JSX 는 페이지에 남아 있으므로 여기서는 닿는 것으로 보인다. 그 층은 셸의
       컴포넌트 테스트가 봐야 한다.
    """
    stems = by_stem()
    components = {stem: path for stem, path in stems.items() if path.startswith("web/components/")}
    libs = {stem: path for stem, path in stems.items() if not path.startswith("web/components/")}

    sources: dict[str, str] = {}
    for path in (WEB / "app").rglob("*.tsx"):
        if "/api/" in path.as_posix() or ".test." in path.name:
            continue
        sources[path.relative_to(ROOT).as_posix()] = code(path)
    for path in stems.values():
        sources[path] = code(ROOT / path)

    frontier = [name for name in sources if name.startswith("web/app/")]
    seen: set[str] = set(frontier)
    while frontier:
        current = frontier.pop()
        body = sources.get(current, "")
        drawn = strip_imports(body)
        for stem, path in components.items():
            if f"<{stem}" in drawn and path not in seen:
                seen.add(path)
                frontier.append(path)
        for module in re.findall(r"from\s+'([^']+)'", body):
            path = libs.get(module.rsplit("/", 1)[-1])
            if path and path not in seen:
                seen.add(path)
                frontier.append(path)
    return seen
