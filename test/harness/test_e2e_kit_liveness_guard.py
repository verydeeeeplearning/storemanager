"""웹앱 materialization 정합 가드 (PLAN_23 · PLAN_38 9C dyn-e2e)."""

from pathlib import Path

_E2E = Path(__file__).resolve().parents[1].parent / "e2e"


def test_e2e_specs_are_materialized_with_the_next_app():
    specs = list((_E2E / "specs").glob("*.md")) if (_E2E / "specs").exists() else []
    assert specs, "e2e/specs 계획 마크다운이 없다(kit 미준비)"
    web = _E2E.parent / "web"
    assert (web / "package.json").exists() and (web / "app" / "layout.tsx").exists()
    tests_dir = _E2E / "tests"
    names = {path.name for path in tests_dir.glob("*.spec.ts")} if tests_dir.exists() else set()
    assert {
        "staff-flow.spec.ts",
        "owner-approval.spec.ts",
        "capability-flows.spec.ts",
        "phase2-surfaces.spec.ts",
    } <= names
    session_route = web / "app" / "api" / "test" / "session" / "route.ts"
    text = session_route.read_text(encoding="utf-8")
    assert "NODE_ENV === 'production'" in text and "E2E_MOCK !== '1'" in text
