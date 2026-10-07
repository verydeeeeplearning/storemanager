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
    # 🔒 2026-10-07 (PLAN_70 Phase 2 선행 P3): 구 `[surface]` 표면을 열던 `staff-flow.spec.ts`,
    #    `owner-approval.spec.ts` 를 새 셸을 여는 `staff-work.spec.ts`,
    #    `owner-approval-shell.spec.ts` 로 바꿨다. `capability-flows.spec.ts`,
    #    `phase2-surfaces.spec.ts` 는 GS 에서 `/[surface]` 키를 걷어낸 뒤에도 남는 화면
    #    (`/labor` 등)만 열도록 줄여서 유지한다.
    required = {
        "staff-work.spec.ts",
        "owner-approval-shell.spec.ts",
        "capability-flows.spec.ts",
        "phase2-surfaces.spec.ts",
    }
    assert required <= names, f"필수 e2e spec 이 없다: {sorted(required - names)}"
    # 🔴 존재만 보면 비운 파일도 통과한다. 줄여서 유지하는 spec 이 시험 0개가 되면 이 가드가
    #    "kit 이 살아 있다" 고 말하는 근거가 사라진다.
    for name in sorted(required):
        body = (tests_dir / name).read_text(encoding="utf-8")
        assert "test(" in body, f"{name} 에 시험이 하나도 없다 — 비워 두면 kit 이 죽은 것이다"
    session_route = web / "app" / "api" / "test" / "session" / "route.ts"
    text = session_route.read_text(encoding="utf-8")
    assert "NODE_ENV === 'production'" in text and "E2E_MOCK !== '1'" in text
