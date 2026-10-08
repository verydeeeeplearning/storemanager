"""배포가 싣는 런타임 env 키마다 읽는 코드가 있는가 (PLAN_70 D-39).

## 🔴 형제 센서의 반대 방향

`test_deploy_covers_prod_requirements.py` 는 *조립이 요구하는 키를 배포가 주는가* 를 본다.
이 파일은 반대로 *배포가 주는 키를 코드가 읽는가* 를 본다. 방향이 하나뿐이면 코드가 읽기를
그만둔 키가 배포 정의에 그대로 남는다.

실측(2026-10-07): `GRAPH_RECURSION_LIMIT=50` 이 `backend-deploy.yml` 의 `runtime_env` 에 있었지만
읽는 코드가 0건이었다. 읽는 코드는 PLAN_44 Phase 3(`d009c83a`)에서 `graph_driver.py` 와 함께
사라졌고, 실제로 읽는 이름은 `AGENT_RECURSION_LIMIT` 이다. 그래서 운영 한도는 코드 기본값
60 이고 배포의 50 은 어디에도 닿지 않았다.

## 🔒 기존 센서가 놓친 이유

`test_env_key_parity.py::_keys_mentioned_anywhere` 는 `.github/` 를 포함해 레포 어디에든 이름이
나오면 '소비된 키' 로 센다. 배포 워크플로가 이름을 쓰기 때문에 **쓰는 쪽이 읽는 쪽으로 계산되어**
`.env.example` 의 같은 키가 고아로 잡히지 않았다. 이 파일은 `src/`·`scripts/` 의 Python 코드에
**문자열 상수로** 나오는 이름만 읽는 곳으로 센다. 주석·독스트링 속 이름은 읽는 곳이 아니다.
"""

from __future__ import annotations

import ast
import re
import subprocess
from functools import lru_cache
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
_WORKFLOW = _ROOT / ".github" / "workflows" / "backend-deploy.yml"

#: 이 키는 읽는 코드가 아직 없지만 **사람의 결정을 기다린다.** 값은 사유이고 반증 가능해야 한다.
#: 🔒 등재는 센서를 줄이는 것이 아니라 *측정된 사실* 을 적는 것이다. 읽는 코드가 생기거나
#: 워크플로에서 키가 빠지면 `test_the_awaiting_decision_register_is_not_stale` 이 실패한다.
_AWAITING_DECISION: dict[str, str] = {
    "SOFT_MEMORY_RETENTION_MAX_AGE_SECONDS": (
        "D-43: soft memory 보존 청소 훅 구현체가 보류 중이다(결정 6). PLAN_44 Phase 3 에서 "
        "읽는 코드가 사라졌다. `test_backend_deploy_workflow.py` 가 이 값을 단언하므로 "
        "D-43 결정 전에는 지우지 않는다."
    ),
}


def _workflow_env_keys() -> set[str]:
    """`runtime_env` 문자열에 직접 적힌 키. `${PLAN40_RUNTIME_ENV}` 가 펼치는 키는 제외한다."""
    workflow = _WORKFLOW.read_text(encoding="utf-8")
    line = re.search(r'runtime_env="\^\|\^(.*?)"\n', workflow, re.DOTALL)
    assert line is not None, "workflow 에서 runtime_env= 줄을 찾지 못했다 - 파서가 낡았다"
    keys = set(re.findall(r"([A-Z][A-Z0-9_]+)=", line.group(1)))
    assert len(keys) >= 30, f"워크플로 env 파서가 {len(keys)}개만 찾았다 - 파서가 낡았다"
    return keys


def _string_constants(source: str) -> set[str]:
    """Python 소스의 문자열 상수 전부. 주석은 AST 에 없고 독스트링은 키 하나와 같지 않다."""
    return {
        node.value
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }


@lru_cache(maxsize=1)
def _scanned_python_files() -> tuple[str, ...]:
    """추적·신규 파일의 `src/`·`scripts/` Python. `-z` 는 한글 경로 escape 를 막는다."""
    result = subprocess.run(
        [
            "git",
            "ls-files",
            "-z",
            "--cached",
            "--others",
            "--exclude-standard",
            "--",
            "src",
            "scripts",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=_ROOT,
        check=True,
    )
    return tuple(path for path in result.stdout.split("\0") if path.endswith(".py"))


def _keys_with_a_reader(keys: set[str]) -> set[str]:
    found: set[str] = set()
    for path in _scanned_python_files():
        try:
            source = (_ROOT / path).read_text(encoding="utf-8")
            found |= _string_constants(source) & keys
        except (OSError, SyntaxError, UnicodeDecodeError):
            continue
        if found == keys:
            break
    return found


def test_the_reader_probe_is_not_blind() -> None:
    """🔒 양성·음성 대조. 탐침이 늘 빈 집합이면 아래 규칙이 모든 키를 읽는 곳이 없다고 부른다."""
    assert len(_scanned_python_files()) > 200, "스캔 대상이 너무 적다 - 경로 목록이 비었다"
    assert _keys_with_a_reader({"APP_ENV", "ZZ_NOT_A_REAL_DEPLOY_KEY"}) == {"APP_ENV"}

    # 문자열 상수만 읽는 곳이다. 주석과 긴 독스트링 속 이름은 읽는 곳이 아니다.
    source = (
        '"""ZZ_IN_DOCSTRING 을 설명한다."""\n'
        "import os\n"
        "# ZZ_IN_COMMENT 은 예전에 읽었다\n"
        'value = os.environ.get("ZZ_READ_FOR_REAL")\n'
    )
    assert _string_constants(source) & {
        "ZZ_IN_DOCSTRING",
        "ZZ_IN_COMMENT",
        "ZZ_READ_FOR_REAL",
    } == {"ZZ_READ_FOR_REAL"}


def test_every_deploy_runtime_env_key_has_a_reader() -> None:
    """배포가 싣는 키는 코드가 읽거나, 사유와 함께 결정 대기로 등재돼 있어야 한다."""
    keys = _workflow_env_keys()
    unread = sorted(keys - _keys_with_a_reader(keys) - set(_AWAITING_DECISION))
    assert unread == [], (
        "배포 `runtime_env` 에 있지만 src/scripts 의 Python 이 읽지 않는 키: "
        + ", ".join(unread)
        + "\n\n"
        + "🔴 이 값은 컨테이너에 실리지만 어디에도 닿지 않는다. 운영 값처럼 보이지만 아니다.\n"
        + "🔒 고치는 방향은 이름을 읽는 쪽에 맞춰 바꾸는 것이 아니다(그러면 운영 동작이 바뀐다). "
        + "읽는 코드가 없으면 `backend-deploy.yml` 과 `.env.example` 에서 같은 커밋으로 지운다."
    )


def test_the_awaiting_decision_register_is_not_stale() -> None:
    """등재는 문제보다 오래 살지 않는다 - 읽는 코드가 생기거나 키가 빠지면 등재를 지운다."""
    keys = _workflow_env_keys()
    for key, reason in _AWAITING_DECISION.items():
        assert reason.strip(), f"{key}: 사유가 비었다"
        assert key in keys, f"{key} 는 이제 워크플로 runtime_env 에 없다 - 등재를 지워라"
        assert key not in _keys_with_a_reader({key}), (
            f"{key} 를 읽는 코드가 생겼다 - 등재를 지워라(사유: {reason})"
        )
