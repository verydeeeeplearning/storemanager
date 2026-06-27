"""웹 E2E kit-only 정합 가드 (PLAN_38 9C dyn-e2e).

웹앱(Next.js)은 미구현(기획 단계)이라 웹 E2E는 **kit-only**다 — specs(계획 마크다운)는 있으나
app-coupled Playwright spec(e2e/tests/*.spec.ts)은 두지 않는다. 동시성·보안 동적검증은 pytest
test/integration·test/security로 라우팅한다(앱 미구현이라 Playwright 금지). always-green 센서로
이 상태를 고정한다 — 앱 미구현 상태에서 e2e/tests에 spec이 추가되면 머지 차단(조기 도입 방지).
"""

from pathlib import Path

_E2E = Path(__file__).resolve().parents[1].parent / "e2e"


def test_e2e_is_kit_only_until_app_exists():
    # specs(계획 스텁)는 존재한다 — kit 준비됨.
    specs = list((_E2E / "specs").glob("*.md")) if (_E2E / "specs").exists() else []
    assert specs, "e2e/specs 계획 마크다운이 없다(kit 미준비)"
    # app-coupled Playwright spec은 아직 없다(앱 미구현 — 조기 도입 금지).
    tests_dir = _E2E / "tests"
    specs_ts = list(tests_dir.glob("*.spec.ts")) if tests_dir.exists() else []
    assert not specs_ts, (
        f"앱 미구현인데 app-coupled Playwright spec 존재: {[p.name for p in specs_ts]} — "
        "동시성/보안 동적검증은 pytest test/integration·test/security로 라우팅"
    )
