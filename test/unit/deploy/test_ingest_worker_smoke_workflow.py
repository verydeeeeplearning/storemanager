"""조립 스모크 잡이 **실재하고 실제로 무언가를 돌리는가** (PLAN_52 Phase 3).

## 🔒 이 센서는 자기가 설명하는 잡 **밖**에 산다

`backend-tests` 스위트가 이 파일을 돌린다. 스모크 워크플로 자신이 자기 존재를 검사하면,
그 워크플로가 안 돌 때(경로 필터에 안 걸리거나 삭제됐을 때) 검사도 함께 사라진다 —
2026-08-18 에 같은 모양을 CI 에서 세 번 찾았다.

## 무엇을 고정하나

1. 워크플로가 있고, 이미지를 **빌드**하고, 그 이미지 **안에서** 스모크를 돌린다
2. 빌드 앞에 다른 가드가 없다 — 앞 단계가 죽으면 뒤는 "실패" 가 아니라 "실행된 적 없음"
   이 되고 잡 결과에서 구별되지 않는다
3. 워크플로가 부르는 스크립트 경로가 **이미지 안 그 자리에 실제로 놓인다**
   (존재 검사만으로는 부족하다 — Dockerfile 이 다른 곳에 복사하면 문법은 맞고 런은 죽는다)
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

_REPO = Path(__file__).resolve().parents[3]
WORKFLOW = _REPO / ".github/workflows/ingest-worker-smoke.yml"
WORKER_DOCKERFILE = _REPO / "deploy/local/ingest-worker/Dockerfile"

#: 워크플로가 이미지 안에서 부르는 스크립트. 두 파일이 같은 문자열을 알아야 한다.
SMOKE_IN_IMAGE = "/app/scripts/checks/smoke_okf_worker_assembly.py"


def _steps() -> list[dict]:
    data = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    jobs = data["jobs"]
    assert len(jobs) == 1, f"잡이 {len(jobs)}개다 — 이 센서는 하나를 전제한다"
    return list(next(iter(jobs.values()))["steps"])


def test_the_workflow_exists() -> None:
    """🔒 없으면 아래 검사가 전부 공허하다."""
    assert WORKFLOW.is_file(), f"조립 스모크 워크플로가 없다: {WORKFLOW}"


def test_it_builds_the_worker_image_and_then_runs_the_smoke_inside_it() -> None:
    steps = _steps()
    runs = [str(step.get("run") or "") for step in steps]

    build_at = next((i for i, run in enumerate(runs) if "docker build" in run), None)
    smoke_at = next((i for i, run in enumerate(runs) if SMOKE_IN_IMAGE in run), None)

    assert build_at is not None, "워커 이미지를 빌드하는 단계가 없다"
    assert smoke_at is not None, f"이미지 안에서 {SMOKE_IN_IMAGE} 를 돌리는 단계가 없다"
    assert build_at < smoke_at, "스모크가 빌드보다 먼저다 — 순서가 뒤집혔다"
    assert "docker run" in runs[smoke_at], (
        "스모크가 이미지 **안에서** 돌지 않는다 — 호스트에서 돌면 이미지 결함을 못 본다"
    )


def test_no_unrelated_guard_runs_before_the_build() -> None:
    """🔴 이 레포가 네 번 겪은 그것 — 무관한 검사가 진짜 검증 앞을 막으면 뒤는 실행되지 않는다.

    린트·포맷·타입은 `backend-tests` 가 소유한다. 여기 두면 그것이 죽었을 때 이 스모크가
    *실패한 것*인지 *돌지 않은 것*인지 잡 결과로 구별되지 않는다.
    """
    steps = _steps()
    build_at = next(i for i, s in enumerate(steps) if "docker build" in str(s.get("run") or ""))
    forbidden = re.compile(r"\b(ruff|mypy|pytest|npm|pnpm|eslint|tsc)\b")
    for step in steps[:build_at]:
        run = str(step.get("run") or "")
        assert not forbidden.search(run), (
            f"빌드 앞에 가드가 있다: {step.get('name') or run[:40]!r} — "
            "이것이 죽으면 스모크는 '실행된 적 없음'이 된다"
        )


def test_the_script_the_workflow_calls_is_actually_placed_there() -> None:
    """존재 검사 ≠ 정확성 검사 — 스크립트가 있어도 **이미지 안 그 경로**에 없으면 죽는다."""
    repo_path = _REPO / SMOKE_IN_IMAGE.removeprefix("/app/")
    assert repo_path.is_file(), f"레포에 스모크 스크립트가 없다: {repo_path}"

    dockerfile = WORKER_DOCKERFILE.read_text(encoding="utf-8")
    joined = re.sub(r"\\s*\n\s*", " ", dockerfile)
    copied = any(
        line.strip().upper().startswith("COPY ") and line.strip().endswith(SMOKE_IN_IMAGE)
        for line in joined.splitlines()
    )
    assert copied, (
        f"Dockerfile 이 {SMOKE_IN_IMAGE} 로 복사하지 않는다 — "
        "워크플로는 문법상 맞지만 런타임에 파일을 못 찾는다"
    )


def test_the_smoke_script_actually_checks_things() -> None:
    """🔒 스크립트가 비면 워크플로는 초록인데 아무것도 안 본다(공허한 게이트)."""
    from scripts.checks.smoke_okf_worker_assembly import CHECKS

    assert len(CHECKS) >= 4, f"검사가 {len(CHECKS)}개뿐이다 — 게이트가 얇아졌다"
