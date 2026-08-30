"""보안 테스트 silent-skip 가드 — false-GREEN 방지 (PLAN_38 9C sec-reaudit).

always-green 센서. test/security/*.py가 직접 `pytest.skip(`을 호출하면 PG/KP 미가용 시 보안
불변식 검증이 조용히 0건이 되어 거짓 GREEN으로 머지될 수 있다. 보안 테스트의 인프라 게이팅은
conftest 픽스처(pg_migrated·kp_app_conn_factory 등 — STOREOS_REQUIRE_PG=1에서 skip→fail 승격)로
**중앙화**한다. 따라서 보안 테스트 본문에는 직접 skip이 없어야 한다(있으면 게이트 우회 의심).
"""

import ast
from pathlib import Path

_SEC_DIR = Path(__file__).resolve().parents[1] / "security"


def _has_pytest_skip(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            # pytest.skip(...) 또는 pytest.xfail가 아닌 skip 직접 호출
            if node.func.attr == "skip" and isinstance(node.func.value, ast.Name):
                if node.func.value.id == "pytest":
                    return True
    return False


def test_no_security_test_silently_skips():
    offenders = []
    for py in sorted(_SEC_DIR.glob("test_*.py")):
        if _has_pytest_skip(ast.parse(py.read_text(encoding="utf-8"))):
            offenders.append(py.name)
    assert not offenders, (
        f"보안 테스트가 직접 pytest.skip 호출(거짓 GREEN 위험): {offenders} — 인프라 게이팅은 "
        "conftest 픽스처(STOREOS_REQUIRE_PG fail-loud)로 중앙화하라"
    )


def _declares_security_marker(tree: ast.AST) -> bool:
    """pytest 가 실제로 보는 두 형태를 **둘 다** 인정한다.

    ⚠️ 처음엔 모듈 수준 `pytestmark` 만 봤다가 3건을 거짓 양성으로 잡았다 —
    `test_customer_case_scope.py` 등은 함수마다 `@pytest.mark.security` 를 단다.
    그것도 `-m security` 로 정상 수집된다(실측). 센서가 대상의 규칙을 좁게
    재구성하면 검사가 아니라 **자기 정의**가 된다.
    """
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
            isinstance(tgt, ast.Name) and tgt.id == "pytestmark" for tgt in node.targets
        ):
            if any(
                isinstance(sub, ast.Attribute) and sub.attr == "security"
                for sub in ast.walk(node.value)
            ):
                return True
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            for deco in node.decorator_list:
                if any(
                    isinstance(sub, ast.Attribute) and sub.attr == "security"
                    for sub in ast.walk(deco)
                ):
                    return True
    return False


def test_every_security_test_is_collected_by_the_security_gate():
    """`test/security/` 에 있는데 `-m security` 로 안 잡히면 그 게이트는 거짓말을 한다.

    🔴 2026-08-19 — `test_no_secret_files_tracked.py` 가 정확히 이렇게 새로 들어왔다.
    파일은 `test/security/` 에 있고 전체 `pytest` 로는 돌았지만, `AGENTS.md` 가 침투·회귀
    게이트로 광고하는 `pytest -m security` 는 **그것을 한 번도 실행하지 않았다.**
    디렉터리에 넣는 것과 게이트에 등재되는 것은 별개의 일이다.

    ✅ **2026-08-29 — 면제 목록을 없앴다** (PLAN_60 P6.4 · A14). 한때 `_NOT_IN_SECURITY_GATE`
    가 미판정 12개를 담고 있었고, 그 주석은 *"괜찮다가 아니라 아직 판정하지 않았다"* 였다.
    열두 개를 전부 읽어 판정했다 — 서버 권위 경계·자율성 가드레일·동의 재확인·직접발송
    금지·시크릿 이미지 미포함·승인 ref 전용·safe-fact 전용·proposal-only·Cypher 인젝션·
    본인 범위·OIDC fail-closed·미지 capability fail-closed. **하나도 예외가 아니었다.**

    🔒 그래서 escape hatch 자체를 지웠다. 이제 `test/security/` 에 새 파일을 놓으면
    마커 없이는 여기서 막힌다 — 다음 파일이 조용히 게이트 밖에 서는 일이 없다.
    """
    missing = [
        py.name
        for py in sorted(_SEC_DIR.glob("test_*.py"))
        if not _declares_security_marker(ast.parse(py.read_text(encoding="utf-8")))
    ]
    assert not missing, (
        f"`test/security/` 에 있는데 security 마커가 없다: {missing} — "
        "`pytestmark = [pytest.mark.security]` 를 모듈 상단에 선언하라. "
        "없으면 `pytest -m security` 가 이 파일을 건너뛴다."
    )


def test_the_directory_walk_is_not_vacuous():
    """양성 대조 — 디렉터리를 못 읽으면 위 두 검사가 공허하게 통과한다."""
    found = list(_SEC_DIR.glob("test_*.py"))
    assert len(found) >= 30, f"보안 테스트를 {len(found)}개만 찾았다 — 경로/글롭이 깨졌다"
