"""`scripts/`의 진입 스크립트가 **문서에 적힌 그 명령으로** 실제 실행 가능한가.

## 왜 이 센서가 생겼나 (실측 2026-08-16)

`scripts/checks/smoke_model_providers.py`는 배포 롤아웃 게이트다 — docstring이 스스로
"Fail a production rollout unless the providers answer"라고 말한다. 그런데 **실행 자체가
불가능했다**:

    $ uv run python scripts/checks/smoke_model_providers.py
    ModuleNotFoundError: No module named 'src'

`python scripts/foo.py`로 부르면 `sys.path[0]`은 repo 루트가 아니라 **`scripts/`** 다.
`src`를 import하는 형제 스크립트 6개는 전부 ROOT를 `sys.path`에 넣고 있었고, 이 파일만
빠져 있었다. 관례는 있었는데 한 명이 빠진 형태다.

**들키지 않은 이유가 결함보다 중요하다.** 호출처 셋이 전부 여기 도달하지 못했다:

| 호출처 | 왜 도달 못 했나 |
|---|---|
| `live-adapter-checks.yml:44` | 앞선 "Require live adapter secrets" 단계가 먼저 실패 |
| `backend-deploy.yml:341` | 배포 사인오프 전이라 돈 적이 없음 |
| `HUMAN_ACTIONS.md §11.4` | 사람에게 안내한 명령이 바로 그 깨진 명령이었다 |

즉 **빨간 게이트가 두 번째 결함을 가리고 있었다**. "실패 중이라 확인 못 함"은 "결함 없음"이
아니다 — 이 레포에서 반복해 온 *skip은 통과가 아니다*의 CI 판본이다.

## 이 테스트가 하는 일

`import src` 하는 `scripts/*.py`를 **동적으로 열거**해(새 스크립트도 자동 포함), 각각을
`python scripts/foo.py`와 **동일한 sys.path 조건**에서 import한다. 모듈 본문만 실행하고
`main()`은 부르지 않는다(`__name__`이 `"__main__"`이 아니므로).

🔒 **공허한 통과 방지**: 서브프로세스의 `sys.path[0]`(= cwd)을 `scripts/`로 **치환**하고
`PYTHONPATH`를 지운다. 이걸 안 하면 repo 루트가 경로에 남아 고장난 스크립트도 통과한다 —
검사와 대상이 같은 손에서 나오는 그 함정이다.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"


def _imports_src(path: Path) -> bool:
    """모듈 최상위에서 `src...`를 import하는가 (AST — 문자열 매칭 아님)."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "src":
            return True
        if isinstance(node, ast.Import):
            if any(alias.name.split(".")[0] == "src" for alias in node.names):
                return True
    return False


def _src_importing_scripts() -> list[Path]:
    return sorted(p for p in SCRIPTS.rglob("*.py") if _imports_src(p))


def test_the_inventory_is_not_empty() -> None:
    """열거가 0건이면 아래 테스트가 **공허하게** 통과한다 — 그 상태를 먼저 막는다."""
    found = _src_importing_scripts()
    assert len(found) >= 5, f"scripts/에서 src를 import하는 스크립트가 너무 적다: {found}"


@pytest.mark.parametrize("script", _src_importing_scripts(), ids=lambda p: p.name)
def test_script_imports_under_its_own_invocation_path(script: Path) -> None:
    """`python scripts/<name>.py`가 하는 것과 같은 sys.path에서 모듈 본문이 import되는가."""
    probe = (
        "import sys, importlib.util\n"
        # sys.path[0](= -c의 cwd)을 **스크립트 자신의 디렉터리**로 치환한다. repo 루트를
        # 남기면 공허한 통과가 된다. 2026-09-03 에 scripts/ 가 용도별 하위 폴더로 갈리면서
        # scripts/ 고정값은 실제 호출과 달라졌다 — python 은 **파일이 있는 곳**을 넣는다.
        f"sys.path[0] = {str(script.parent)!r}\n"
        f"spec = importlib.util.spec_from_file_location('_probe', {str(script)!r})\n"
        "module = importlib.util.module_from_spec(spec)\n"
        # 🚨 sys.modules 등록은 생략하면 안 된다. 실제 import 시스템이 하는 일이고,
        # `dataclasses`가 `sys.modules[cls.__module__]`를 되짚어 보기 때문에 빼면
        # 스크립트가 멀쩡한데도 AttributeError가 난다 — **대역이 만든 가짜 결함**이다.
        "sys.modules['_probe'] = module\n"
        # __name__ != '__main__' 이므로 main()은 실행되지 않는다.
        "spec.loader.exec_module(module)\n"
    )
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    result = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, (
        f"{script.name}은 `python {script.relative_to(ROOT).as_posix()}`로 실행할 수 없다.\n"
        f"형제 스크립트처럼 ROOT를 sys.path에 넣어야 한다:\n"
        f"    ROOT = Path(__file__).resolve().parents[2]\n"
        f"    if str(ROOT) not in sys.path:\n"
        f"        sys.path.insert(0, str(ROOT))\n"
        f"--- stderr ---\n{result.stderr[-1500:]}"
    )
