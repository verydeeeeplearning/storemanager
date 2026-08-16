"""GitHub Actions `run:` 블록이 **정의되지 않은 환경변수**를 참조하는가.

## 왜 이 센서가 생겼나 (실측 2026-08-16)

`backend-deploy.yml`의 Cloud Run rollout step이 `${LANGFUSE_OTLP_ENDPOINT}`와
`${LANGFUSE_PUBLIC_KEY}`를 참조하는데, 두 이름이 **레포 전체에서 그 한 줄에만** 있었다.
job `env:`에도, 검증 루프에도, `bootstrap-production.sh`에도 없었다.

그 step은 `set -euo pipefail`로 시작한다 → `unbound variable`로 **즉사**한다.
즉 배포 파이프라인이 돌기 시작하면 candidate 배포에서 하드 실패한다.

유입 경로: `461b1ae`(LangSmith 제거). `LANGSMITH_*` 참조를 `LANGFUSE_*`로 바꾸면서
**소비처만 고치고 정의를 옮기지 않았다.** 짝이 깨진 것이다.

들키지 않은 이유: `backend-deploy.yml`은 `workflow_dispatch` 전용이고 배포 사인오프 전이라
**한 번도 실행된 적이 없다.** 실행되지 않는 코드에는 정적 검사가 유일한 센서다.
`[[red-gate-hides-defects]]`와 같은 부류 — "아직 안 돌린 것"은 "문제 없는 것"이 아니다.

## 판정 규칙

`run:` 블록의 `${NAME}` / `$NAME`(대문자·언더스코어)을 모으고, 다음 중 하나면 통과:
- 같은 워크플로/잡/스텝의 `env:`에 정의됨
- GitHub·러너가 주는 표준 변수(`GITHUB_*`·`RUNNER_*`·`CI` 등)
- **같은 run 블록 안에서 대입된 셸 지역변수**

기본값 문법(`${NAME:-...}`)은 미정의를 의도한 것이므로 제외한다 — `set -u`가 죽이지 않는다.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"

#: 러너가 항상 주는 것들. 여기에 없는데 참조되면 누군가 정의해야 한다.
_AMBIENT = frozenset(
    {
        "CI",
        "HOME",
        "PATH",
        "PWD",
        "SHELL",
        "TMPDIR",
        "USER",
        "LANG",
        "RUNNER_OS",
        "RUNNER_ARCH",
        "RUNNER_TEMP",
        "RUNNER_TOOL_CACHE",
        "RUNNER_DEBUG",
        "IFS",
        "OSTYPE",
        "BASH_VERSION",
        "PYTHONPATH",
        "NODE_PATH",
    }
)

#: 러너가 주입하는 접두사. `GITHUB_ENV`·`GITHUB_OUTPUT`·`GITHUB_SHA` 등 전부 여기 걸린다.
_AMBIENT_PREFIXES = ("GITHUB_", "RUNNER_", "ACTIONS_")

#: 후속 step에 값을 넘기는 공식 통로: `echo "NAME=..." >> "$GITHUB_ENV"`.
#: 이 경로로 주입된 이름은 job의 나머지 step에서 정의된 것으로 본다(정적으로는 안 보인다).
_GITHUB_ENV_WRITE = re.compile(r"^\s*(?:echo|printf)\s+.*?([A-Z][A-Z0-9_]*)=", re.M)

#: `${NAME}` 또는 `$NAME` — 대문자/숫자/언더스코어만(env 관례). 기본값 문법은 뒤에서 거른다.
_REF = re.compile(r"\$\{(?P<braced>[A-Z][A-Z0-9_]*)\}|\$(?P<bare>[A-Z][A-Z0-9_]*)\b")
#: `${NAME:-...}` `${NAME:?...}` `${NAME-...}` 등 — 미정의를 다루는 문법이라 안전하다.
_GUARDED = re.compile(r"\$\{([A-Z][A-Z0-9_]*)(:?[-?=+])")
#: 셸 지역 대입: 줄 시작의 `name=` / `export NAME=` / `for name in`
_ASSIGN = re.compile(r"^\s*(?:export\s+|declare\s+-\w+\s+)?([A-Za-z_][A-Za-z0-9_]*)=", re.M)
_FOR_VAR = re.compile(r"^\s*for\s+([A-Za-z_][A-Za-z0-9_]*)\s+in\b", re.M)


def _env_keys(node: object) -> set[str]:
    env = node.get("env") if isinstance(node, dict) else None
    return set(env.keys()) if isinstance(env, dict) else set()


def _workflow_files() -> list[Path]:
    if not WORKFLOWS.is_dir():
        return []
    return sorted(p for p in WORKFLOWS.iterdir() if p.suffix in {".yml", ".yaml"})


def test_the_inventory_is_not_empty() -> None:
    """열거가 0건이면 아래가 **공허하게** 통과한다."""
    assert len(_workflow_files()) >= 3, "워크플로 파일을 찾지 못했다"


@pytest.mark.parametrize("path", _workflow_files(), ids=lambda p: p.name)
def test_run_blocks_only_reference_defined_env(path: Path) -> None:
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        pytest.skip(f"{path.name}: 파싱 가능한 매핑이 아니다")

    workflow_env = _env_keys(doc)
    offenders: list[str] = []

    for job_name, job in (doc.get("jobs") or {}).items():
        if not isinstance(job, dict):
            continue
        job_env = workflow_env | _env_keys(job)
        # 같은 job의 어느 step이든 `>> $GITHUB_ENV`로 넣은 이름은 이후 step에서 쓸 수 있다.
        for step in job.get("steps") or []:
            script = step.get("run") if isinstance(step, dict) else None
            if isinstance(script, str) and "GITHUB_ENV" in script:
                job_env |= {m.group(1) for m in _GITHUB_ENV_WRITE.finditer(script)}
        for step in job.get("steps") or []:
            if not isinstance(step, dict):
                continue
            script = step.get("run")
            if not isinstance(script, str):
                continue
            defined = job_env | _env_keys(step)
            # 같은 run 블록의 셸 지역변수도 정의된 것으로 본다.
            defined |= {m.upper() for m in _ASSIGN.findall(script)}
            defined |= {m.group(1) for m in _ASSIGN.finditer(script)}
            defined |= {m.group(1) for m in _FOR_VAR.finditer(script)}
            guarded = {m.group(1) for m in _GUARDED.finditer(script)}

            for match in _REF.finditer(script):
                name = match.group("braced") or match.group("bare")
                if name in defined or name in guarded or name in _AMBIENT:
                    continue
                if name.startswith(_AMBIENT_PREFIXES):
                    continue
                label = step.get("name") or step.get("uses") or "(이름 없는 step)"
                offenders.append(f"{path.name} :: job {job_name} :: {label} :: ${name}")

    unique = sorted(set(offenders))
    message = (
        "`run:`에서 참조하는데 어디에도 정의되지 않은 환경변수가 있다.\n"
        "`set -u`가 걸린 step이면 실행 즉시 unbound variable로 죽는다.\n"
        "job `env:`에 `${{ vars.NAME }}`로 정의하거나 `${NAME:-기본값}`으로 바꿔라.\n  "
        + "\n  ".join(unique)
    )
    assert not unique, message
