"""타입 게이트의 범위가 **이미지에 실리는 코드**를 덮는가 (2026-09-04).

## 🔴 무엇이 어긋나 있었나

`[tool.mypy].files` 는 오랫동안 `["src"]` 였다. 그런데 `deploy/api/Dockerfile` 과
`deploy/local/ingest-worker/Dockerfile` 은 `src/` 말고도 `scripts/` 아래 파일들을 이미지에
복사한다. 이 센서를 옛 범위(`["src"]`)로 되돌려 재보니 **12개**가 나왔다
(`scripts/db/` 4개, `scripts/workers/` 6개, `scripts/checks/` 2개).
즉 운영에서 실제로 실행되는 파이썬 파일 12개가 타입 검사를 한 번도 받은 적이 없었다.

⚠️ 처음에는 `deploy/api/Dockerfile` 만 세어 9개라고 적었다. Dockerfile 이 넷이므로
   한 파일만 읽으면 수를 놓친다.

범위를 넓혀 보니 `scripts/` 에는 실측 14건의 타입 오류가 있었고, 그중 셋은 잠재적 실행 결함이다.
예를 들어 `reset_live_e2e.py` 는 삭제 직전 방어에서 `cur.fetchone()[0]` 을 그대로 인덱싱했다.

## 🔒 이 센서가 보는 것

게이트의 범위(`[tool.mypy].files`)와 이미지의 COPY 목록을 **양쪽에서 읽어 대조한다.**
한쪽만 읽으면 "범위가 넓다" 는 것만 알 뿐, 그 범위가 **무엇을 덮어야 하는지** 는 모른다.

⚠️ 타입 오류가 없는지는 보지 않는다. 그쪽은 `pnpm run verify:static` 의 `mypy` 가 본다.
   여기서 잡는 것은 *"검사가 실행되는 범위가 배포되는 범위를 포함하는가"* 하나다.

🔒 COPY 목록을 읽는 파서는 `test/support/deployed_code.py` 가 소유한다. 같은 질문을
   `test/harness/test_env_key_parity.py` 도 하므로, 파서를 복사하면 한쪽만 고쳐지고
   그 발산이 **양쪽 다 초록인 채로** 일어난다.
"""

from __future__ import annotations

import json
import re
import tomllib

import yaml
from test.support.deployed_code import PYPROJECT, ROOT, mypy_roots, shipped_relative_paths


def _covered(path: str, roots: tuple[str, ...]) -> bool:
    return any(path == root or path.startswith(f"{root}/") for root in roots)


def test_the_dockerfiles_actually_yield_shipped_python() -> None:
    """🔒 양성 대조. 파서가 0건을 돌려주면 아래 규칙이 공허하게 통과한다."""
    shipped = shipped_relative_paths()
    assert len(shipped) >= 10, f"이미지에 실리는 .py 를 {len(shipped)}개만 찾았다 - 파서가 깨졌다"
    assert "scripts/db/bootstrap_storeos_runtime.py" in shipped, (
        "COPY 로 명시된 파일 하나조차 못 읽는다. COPY 문법이 바뀌었으면 이 파서를 고쳐라."
    )
    assert any(p.startswith("src/") for p in shipped), (
        "`COPY src /app/src` 로 들어오는 디렉터리를 못 펼친다."
    )


def test_the_type_gate_covers_every_python_file_that_ships() -> None:
    """🚨 **정본 RED**: 운영에서 실행되는 파일이 타입 검사 밖에 있으면 안 된다.

    범위 밖에 있으면 mypy 는 그 파일을 *"통과했다"* 가 아니라 **한 번도 읽지 않았다.**
    잡 결과에서 그 둘은 구별되지 않는다.
    """
    roots = mypy_roots()
    uncovered = [path for path in shipped_relative_paths() if not _covered(path, roots)]
    assert not uncovered, (
        f"이미지에 실리지만 타입 게이트 범위 밖인 파일: {uncovered}. "
        f"현재 범위는 {list(roots)} 다. `pyproject.toml` 의 `[tool.mypy].files` 를 넓히거나, "
        "그 파일을 이미지에서 빼라."
    )


def test_the_coverage_rule_is_not_blind() -> None:
    """🔒 음성 대조. `_covered` 가 늘 True 면 위 규칙이 모든 것을 통과시킨다."""
    roots = mypy_roots()
    assert not _covered("tools/whatever.py", roots), (
        "범위 밖 경로에 True 를 돌려준다. 규칙이 너무 넓다."
    )
    assert not _covered("source/x.py", ("src",)), (
        "`src` 가 `source/x.py` 를 덮는다고 판정한다 - 접두사 비교에 경계가 없다."
    )
    assert _covered("src/domain/x.py", roots), "실제로 덮이는 경로를 못 알아본다."


def test_the_wider_scope_keeps_its_precondition() -> None:
    """🔒 `scripts/` 를 범위에 넣으면 `explicit_package_bases` 가 없으면 mypy 가 죽는다.

    `scripts/` 아래에는 `__init__.py` 가 없어서 같은 파일명이 두 디렉터리에 있으면
    *"Source file found twice under different module names"* 로 실행 자체가 실패한다.
    그 실패는 타입 오류처럼 보이지 않아서 원인을 가리지 않는다.
    """
    config = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["tool"]["mypy"]
    if any(root != "src" for root in config["files"]):
        assert config.get("explicit_package_bases") is True, (
            "`src` 밖을 범위에 넣었는데 `explicit_package_bases` 가 없다. "
            "mypy 가 타입 오류가 아니라 모듈 이름 충돌로 죽는다."
        )


def _has_path_argument(command: str) -> bool:
    """`mypy` 뒤에 경로처럼 보이는 인자가 붙는가.

    🔒 판정을 함수로 뽑아 둔다. 정본 규칙 안에 정규식을 인라인으로 두면, 아래 대조는
       같은 리터럴을 **다시 적어** 시험하게 되고 정본의 정규식이 무력화돼도 초록이다.
       실측으로 그 상태였다(2026-09-04, 독립 검토가 잡았다). 대조는 반드시 정본이
       쓰는 코드를 불러야 한다.
    """
    return re.search(r"mypy\s+(?!-)\S", command) is not None


def _mypy_invocations() -> list[tuple[str, str]]:
    """`mypy` 를 부르는 자리들 (출처, 명령줄).

    🔴 **에이전트 진입점도 호출부다.** 처음에는 `package.json` 과 워크플로만 읽었는데,
       `.claude/commands/gate.md` 와 그 미러가 `mypy src` 를 지시하고 있었고 센서는
       그 자리를 보지 못한 채 초록이었다. 사람이 CI 를 통해 부르는 자리와 에이전트가
       슬래시 커맨드로 부르는 자리는 **같은 게이트의 두 입구**다.
    """
    found: list[tuple[str, str]] = []
    scripts = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["scripts"]
    for name, command in scripts.items():
        if "mypy" in command:
            found.append((f"package.json:{name}", command))
    for workflow in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        for job in yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"].values():
            for step in job.get("steps", []):
                run = str(step.get("run", "")) if isinstance(step, dict) else ""
                if "mypy" in run:
                    found.append((workflow.relative_to(ROOT).as_posix(), run))
    for command_file in _AGENT_COMMAND_FILES:
        path = ROOT / command_file
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if "mypy" in line:
                found.append((command_file, line))
    return found


_AGENT_COMMAND_FILES = (
    ".claude/commands/gate.md",
    ".codex/prompts/commands/gate.md",
)
"""에이전트가 게이트를 실행할 때 읽는 자리. 둘은 바이트 동일 미러다(`AGENTS.md`)."""


def test_the_configured_scope_is_the_scope_that_actually_runs() -> None:
    """🚨 **정본 RED**: `mypy` 에 경로 인자를 주지 않는다.

    🔴 실측(2026-09-04)으로 이 결함을 직접 밟았다. `[tool.mypy].files` 를
       `["src", "scripts"]` 로 넓혔는데 `verify:static` 과 CI 는 `uv run mypy src` 였다.
       경로 인자가 설정을 덮어쓰므로 넓힌 범위가 **한 번도 적용되지 않았다**
       (`mypy src` 537 파일 대 `mypy` 576 파일). 위쪽 센서는 설정만 읽으므로 초록이었다.

    ⚠️ 즉 "범위가 넓다" 와 "넓은 범위가 돈다" 는 다른 질문이다. 앞의 것만 재면
       설정과 실행이 조용히 갈라진다.
    """
    offenders = [
        f"{source}: {command.strip()}"
        for source, command in _mypy_invocations()
        if _has_path_argument(command)
    ]
    assert not offenders, (
        f"`mypy` 에 경로 인자를 넘기는 자리가 있다: {offenders}. "
        "인자는 `pyproject.toml` 의 `[tool.mypy].files` 를 덮어쓰므로, "
        "이미지에 실리는 코드가 검사 밖으로 조용히 빠진다. 인자를 지워라."
    )


def test_the_mypy_invocation_probe_is_not_blind() -> None:
    """🔒 양성·음성 대조. 위 규칙이 **실제로 쓰는** 판정 함수를 시험한다."""
    invocations = _mypy_invocations()
    assert len(invocations) >= 4, f"`mypy` 호출부를 {len(invocations)}곳만 찾았다"
    for expected in ("package.json", ".github/", ".claude/commands/"):
        assert any(source.startswith(expected) for source, _ in invocations), (
            f"`{expected}` 의 `mypy` 호출을 못 읽는다. 그 자리의 경로 인자를 놓친다."
        )
    assert _has_path_argument("uv run mypy src"), "경로 인자를 못 알아본다."
    assert not _has_path_argument("uv run mypy"), "인자 없는 호출을 위반으로 센다."
    assert not _has_path_argument("uv run mypy --strict"), "플래그를 경로로 오인한다."


def test_the_shipped_python_scan_reads_every_dockerfile() -> None:
    """🔒 Dockerfile 탐색이 한 파일로 좁아지면 위 규칙들이 조용히 약해진다.

    `deploy/api/Dockerfile` 만 읽으면 `deploy/local/ingest-worker/Dockerfile` 이 싣는
    세 파일이 빠지고, 그래도 모든 단언이 통과한다. 실제로 처음에 그렇게 세어 12개를
    9개로 적었다.
    """
    shipped = shipped_relative_paths()
    for expected in (
        "scripts/db/bootstrap_storeos_runtime.py",  # deploy/api/Dockerfile
        "scripts/workers/run_okf_ingest_worker.py",  # deploy/local/ingest-worker/Dockerfile
    ):
        assert expected in shipped, f"`{expected}` 를 못 찾는다. Dockerfile 을 하나만 읽고 있다."
