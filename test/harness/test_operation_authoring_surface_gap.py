"""PLAN66의 실제 점검 생성 연결과 남은 legacy 작성 경계를 검증한다.

PLAN54 때의 '생성 화면 없음' 센서는 HQ03 통합에서 실제로 실패했다. 이제 본사 수기
초안 작성과 현재 유효 선언으로 세션을 만드는 고객 경로가 있다. 기존 직접 template
POST 화면은 여전히 없으며, 새 draft/review/publish 경로와 혼동하지 않는다.

이 센서는 연결의 존재만 검사한다. 실제 작성 순서·저장값·두 직원 수행·마감의 인수는
e2e/hq/hq03-execution.spec.ts가 별도로 검증하며, 실행 결과를 추정하지 않는다.
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_APP = _ROOT / "web" / "app"
_COMPONENTS = _ROOT / "web" / "components"

_LINE_COMMENT = re.compile(r"//[^\n]*")
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)

#: 화면이 이 경로를 부르면 authoring 표면이 생긴 것이다.
#:
#: 🔒 **끝을 고정한다**(`(?![\w/])`). 그냥 `/api/operations/sessions` 로 찾으면
#:    `…/sessions/${id}/waive`(면제, C5 Phase 3)와 `…/sessions?storeId=`(목록, Phase 5)가
#:    함께 걸려 **이미 있는 화면 때문에 영원히 빨간** 센서가 된다.
_AUTHORING = {
    "점검 템플릿 작성": re.compile(r"/api/operations/templates(?![\w/])"),
    "점검 세션 생성": re.compile(r"/api/operations/sessions(?![\w/?])"),
}


def _screen_sources() -> dict[str, str]:
    """화면·컴포넌트 본문(주석 제거) — 파일별.

    ⚠️ 주석을 먼저 걷는다. 이 레포의 주석에는 **설명으로 인용된 경로**가 많아서, 안 걷으면
       내가 방금 쓴 설명문에 센서가 헛맞는다(이미 여러 번 겪었다).
    """

    sources: dict[str, str] = {}
    for path in [*_APP.rglob("*.tsx"), *_COMPONENTS.rglob("*.tsx")]:
        if path.name.endswith(".test.tsx"):
            continue
        raw = path.read_text(encoding="utf-8")
        sources[path.relative_to(_ROOT).as_posix()] = _LINE_COMMENT.sub(
            "", _BLOCK_COMMENT.sub("", raw)
        )
    return sources


def test_the_search_actually_finds_things() -> None:
    """🔒 **양성 대조.** 아래 검사는 열거가 0건이어도 통과한다 — 경로 오타 하나로 이 파일
    전체가 무의미해진다. 이미 있는 화면→BFF 경로가 같은 방법으로 잡히는지 먼저 본다.
    """

    sources = _screen_sources()
    assert len(sources) >= 30, f"화면 열거가 {len(sources)}장으로 줄었다"

    body = "\n".join(sources.values())
    # C5 Phase 5 가 만든 목록 · Phase 3 이 만든 상세. 둘 다 실재한다.
    assert "/api/operations/sessions?storeId=" in body
    assert "/api/operations/sessions/" in body


def test_current_declaration_has_a_session_creation_screen() -> None:
    """작성 caller가 없어지거나 별도 경로로 늘어나면 다시 검토한다."""

    found: dict[str, list[str]] = {}
    for name, pattern in _AUTHORING.items():
        hits = [path for path, body in _screen_sources().items() if pattern.search(body)]
        if hits:
            found[name] = sorted(hits)

    assert found == {"점검 세션 생성": ["web/components/InspectionSessionCreate.tsx"]}
    sources = _screen_sources()
    screen = sources["web/components/InspectionSessionCreate.tsx"]
    assert "/api/operations/declarations/effective" in screen
    assert "/api/operations/assignable-members" in screen
    assert "<InspectionSessionCreate" in sources["web/app/ops/checklist-status/page.tsx"]


def test_creation_has_a_browser_flow_without_business_api_seed() -> None:
    """구 legacy API 준비는 고객 저작 인수가 아니다. 새 흐름은 화면에서 작성한다."""
    browser = (_ROOT / "e2e/hq/hq03-execution.spec.ts").read_text(encoding="utf-8")
    steps = (_ROOT / "e2e/hq/hq03-execution-steps.ts").read_text(encoding="utf-8")
    assert "createAndStartInspectionFromCurrentDeclaration(page," in browser
    assert "name: '초안 저장'" in browser
    assert "name: '검토한 기준 발행'" in browser
    assert "name:'이 기준으로 점검 생성'" in steps
    for source in (browser, steps):
        assert "test.beforeAll" not in source
        assert not re.search(r"\.(?:post|put|patch)\(\s*['\"]/.*operations", source)


def test_existing_template_and_session_api_contracts_remain_available() -> None:
    """새 화면 연결이 기존 template/session 계약을 삭제하지 않는다."""

    generated = (_ROOT / "web" / "lib" / "api" / "generated.ts").read_text(encoding="utf-8")
    assert '"/v1/operations/templates": ["post"]' in generated
    assert '"/v1/operations/sessions": ["get","post"]' in generated

    allowlist = (_ROOT / "web" / "lib" / "operation-routes.ts").read_text(encoding="utf-8")
    assert "'operation-template'" in allowlist
    assert "'operation-session'" in allowlist
