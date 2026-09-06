"""점으로 시작하는 아티팩트 경로는 `include-hidden-files` 를 함께 켜야 한다.

## 🔴 이 규칙이 막는 결함은 실제로 일어났고, 6일 동안 보이지 않았다

`actions/upload-artifact` 는 v4.4 부터 숨김 파일을 **기본으로 제외**한다. 그런데 이 레포는
junit 산출물을 `.pytest-readiness.xml` 로 적는다 — 점 접두사가 의도된 것이고, 그 근거는
`.gitignore` 의 `.pytest-readiness*.xml` 이다(산출물을 레포 밖에 둔다).

둘이 겹치면 업로드가 `No files were found with the provided path` 로 죽는다. 파일이 없어서가
아니다. **파일은 만들어졌는데 액션이 보지 않는다.** 실측 2026-09-06, `Readiness gate` 가
`59 passed` 로 끝난 직후 업로드가 그 메시지로 죽었고 `release-readiness` 잡이 통째로
skip 됐다.

## 🔴 왜 6일이나 걸렸는가 — 빨간 게이트가 이 결함을 가리고 있었다

업로드 스텝은 `f374443f`(2026-08-30)에 들어왔다. 그런데 그날 이후 `main` 의 `backend-tests`
는 매번 **앞 단계에서 먼저** 빨개졌다(2026-08-29 이후 성공 0회, 실측
`gh run list --workflow=backend-tests.yml --branch main`). 그래서 이 스텝은 한 번도 실행된
적이 없었고, 통과한 적이 없다는 사실이 *"통과하고 있다"* 와 화면에서 구별되지 않았다
([[red-gate-hides-defects]]).

앞이 전부 초록이 된 첫날에 처음 발화했다. 즉 이 결함은 **고쳐지는 과정에서 드러난 것**이지
새로 생긴 것이 아니다.

## 🔒 이 센서가 보는 것과 보지 않는 것

경로가 점으로 시작하는 모든 `upload-artifact` 스텝이 `include-hidden-files: true` 를 갖는지
본다. 업로드가 실제로 성공하는지는 재지 못한다 — 그것은 러너만 안다. 대신 *"이 조합을 다시
만들 수 있는가"* 를 막는다. 대가는 액션이 언젠가 기본값을 되돌리면 이 규칙이 불필요해진다는
것인데, 그때는 규칙이 틀리는 것이 아니라 남아도는 것이므로 안전한 방향이다.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

_ROOT = Path(__file__).resolve().parents[3]
_WORKFLOWS = _ROOT / ".github" / "workflows"

_UPLOAD_ACTION = "actions/upload-artifact"


def _steps(document: Any) -> list[dict[str, Any]]:
    """워크플로 문서 안의 모든 스텝. 잡 경계는 여기서 중요하지 않다."""
    found: list[dict[str, Any]] = []
    jobs = document.get("jobs") if isinstance(document, dict) else None
    if not isinstance(jobs, dict):
        return found
    for job in jobs.values():
        if not isinstance(job, dict):
            continue
        steps = job.get("steps")
        if not isinstance(steps, list):
            continue
        found.extend(step for step in steps if isinstance(step, dict))
    return found


def _upload_steps() -> list[tuple[str, dict[str, Any]]]:
    """(워크플로 파일명, 스텝) 쌍으로 모든 아티팩트 업로드를 모은다."""
    uploads: list[tuple[str, dict[str, Any]]] = []
    for path in sorted(_WORKFLOWS.glob("*.yml")):
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        for step in _steps(document):
            uses = step.get("uses")
            if isinstance(uses, str) and uses.startswith(_UPLOAD_ACTION):
                uploads.append((path.name, step))
    return uploads


def _hidden_paths(step: dict[str, Any]) -> list[str]:
    """이 스텝이 올리려는 경로 중 **점으로 시작하는 것**.

    🔒 여러 줄 경로도 본다. `path: |` 로 여러 개를 적는 형태가 흔하고, 그중 하나만 숨김이어도
       그 하나는 조용히 빠진다.
    """
    raw = (step.get("with") or {}).get("path")
    if not isinstance(raw, str):
        return []
    lines = [line.strip() for line in raw.splitlines()]
    return [line for line in lines if line.startswith(".") and not line.startswith("./")]


def test_the_scan_actually_finds_the_uploads() -> None:
    """🔒 양성 대조. 탐색이 비면 아래 규칙이 공허하게 통과한다."""
    uploads = _upload_steps()
    assert len(uploads) >= 3, (
        f"업로드 스텝을 {len(uploads)}개만 찾았다(실측 2026-09-06: 3). 워크플로 파싱이 깨졌다"
    )
    assert any(_hidden_paths(step) for _, step in uploads), (
        "점으로 시작하는 경로를 하나도 못 찾았다 - 이 규칙이 겨냥하는 형태가 사라졌거나 "
        "탐색이 빗나갔다. 사라진 것이라면 이 센서를 지워라."
    )


def test_the_hidden_path_probe_does_not_catch_ordinary_paths() -> None:
    """🔒 음성 대조. 평범한 경로까지 잡으면 규칙이 오탐에 묻힌다."""
    assert _hidden_paths({"with": {"path": "web/playwright-report"}}) == []
    assert _hidden_paths({"with": {"path": "./build/out.xml"}}) == []
    assert _hidden_paths({"with": {"path": ".pytest-readiness.xml"}}) == [".pytest-readiness.xml"]
    assert _hidden_paths({"with": {"path": "a.txt\n.hidden.xml\n"}}) == [".hidden.xml"]


def test_hidden_artifact_paths_declare_include_hidden_files() -> None:
    """🚨 **정본 RED**: 숨김 경로를 올리면서 그 플래그를 켜지 않으면 업로드가 죽는다.

    🔴 그 죽음이 *"파일이 없다"* 로 보고되므로, 읽는 사람은 산출물을 만드는 스텝을 의심하게
       된다. 그런데 그 스텝은 통과했다. 잘못된 자리를 파게 만드는 실패다.
    """
    offenders = [
        f"{name}: {step.get('name') or step.get('uses')} -> {sorted(hidden)}"
        for name, step in _upload_steps()
        if (hidden := _hidden_paths(step))
        and (step.get("with") or {}).get("include-hidden-files") is not True
    ]
    assert not offenders, (
        "점으로 시작하는 경로를 올리는데 `include-hidden-files: true` 가 없다:\n"
        + "\n".join(f"  {item}" for item in offenders)
        + "\n\n`actions/upload-artifact` v4.4+ 는 숨김 파일을 기본으로 건너뛴다. "
        "파일은 만들어져도 업로드는 `No files were found` 로 죽는다."
    )
