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


_NOT_IN_SECURITY_GATE = frozenset(
    {
        "test_automation_service_identity.py",
        "test_automation_unattended_guardrails.py",
        "test_campaign_consent_recheck.py",
        "test_campaign_direct_dispatch_forbidden.py",
        "test_deploy_surface.py",
        "test_dossier_document_purpose.py",
        "test_dossier_safe_fact_extraction.py",
        "test_f07_inventory_proposal_security.py",
        "test_okf_cypher_static_guard.py",
        "test_schedule_subject_scope.py",
        "test_tick_google_oidc.py",
        "test_unknown_capability_fail_closed.py",
    }
)
"""`test/security/` 에 있으면서 `pytest -m security` 로는 **안 잡히는** 기존 파일 12개.

🔴 2026-08-19 실측 — `pytest -m security --collect-only` 기준 77개 중 65개만 수집된다.
즉 `AGENTS.md` 가 침투·회귀 게이트로 광고하는 명령이 이 12개를 **한 번도 실행하지 않는다.**
전체 `pytest` 로는 돌기 때문에 아무도 몰랐다.

⚠️ **이 목록은 "괜찮다" 가 아니라 "아직 판정하지 않았다" 이다.** 각각이 보안 게이트에
들어가야 하는지는 범위 판단이라 여기서 임의로 정하지 않는다. `test_deploy_surface.py`
처럼 `@pytest.mark.readiness` 를 달고 있어 의도적일 수 있는 것도 섞여 있다.
판정하고 나면 마커를 달고 이 목록에서 지운다.
"""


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
    """
    missing = [
        py.name
        for py in sorted(_SEC_DIR.glob("test_*.py"))
        if not _declares_security_marker(ast.parse(py.read_text(encoding="utf-8")))
        and py.name not in _NOT_IN_SECURITY_GATE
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


def test_the_uncollected_list_does_not_outlive_its_files():
    """등재된 12개가 사라지거나 마커를 얻으면 목록에서도 지워야 한다.

    남겨 두면 다음에 같은 이름이 생겼을 때 **근거 없이 게이트를 면제**한다.
    """
    stale = []
    for name in sorted(_NOT_IN_SECURITY_GATE):
        path = _SEC_DIR / name
        if not path.exists():
            stale.append(f"{name}(파일 없음)")
        elif _declares_security_marker(ast.parse(path.read_text(encoding="utf-8"))):
            stale.append(f"{name}(마커 생김)")
    assert not stale, (
        f"`_NOT_IN_SECURITY_GATE` 가 실물보다 오래 살아남았다: {stale} — 목록에서 지워라"
    )
