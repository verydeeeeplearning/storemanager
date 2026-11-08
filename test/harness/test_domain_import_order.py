"""도메인 패키지는 **어느 쪽을 먼저 import 해도** 살아야 한다 (2026-08-25 실측).

## 🔴 왜 이 파일이 생겼나

`ports/assistant.py` 가 `entities/assistant.py` 를 import 하자 순환이 생겼다:

    ports/__init__ → ports/assistant → entities/__init__ → entities/write
                  → ports/__init__ (부분 초기화 상태)  ✖ ImportError

⚠️ **그런데 유닛 테스트 59개가 전부 초록이었다.** 테스트가 `entities` 를 먼저 import 하면
   그쪽이 완주하고 나서 `ports` 가 로드되므로 순환이 성립하지 않는다. `mypy` 도 정적
   분석이라 못 본다. 실행 경로 하나(라우터 조립)에서만 죽었고, 그때 증상은
   *"ActionRiskTier 를 import 할 수 없다"* 라 **원인과 전혀 닮지 않았다**.

## 🔒 방향은 하나다 — `entities → ports`

`entities/write.py` 가 이미 `from ..interfaces.ports import ActionRiskTier` 로 그 방향을
확립했다. 포트 시그니처가 쓰는 값객체는 **ports 에 산다**(`QueryScope`·`ObservationStatus`).

이 센서는 서브프로세스를 쓴다 — 같은 인터프리터 안에서는 다른 테스트가 이미 `entities`
를 로드해 두어 **순환이 재현되지 않는다**(그것이 애초에 못 잡은 이유다).
"""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]

#: 각각이 **첫 src import** 인 상태로 성립해야 한다. 순서가 곧 검사다.
_ENTRY_POINTS = (
    "src.domain.value_objects.driver_data",
    "src.infrastructure.agents.config.container",
    "src.domain.interfaces.ports",
    "src.domain.entities",
    "src.domain.entities.assistant",
    "src.domain.interfaces.ports.assistant",
    # 구 질문 패널 라우터(`src.infrastructure.api.assistant`)가 실제로 죽었던 경로다. 그 라우터를
    # 지운 뒤에는 같은 entities/ports 를 소비하는 매니저 매장 조회가 그 경로를 대신 지난다.
    "src.application.use_cases.manager_store_query",
    "src.infrastructure.assistant.manager_store_query",
)


def _import_first(module: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [sys.executable, "-c", f"import {module}"],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )


def test_every_domain_entry_point_imports_first_without_a_cycle() -> None:
    broken: list[str] = []
    for module in _ENTRY_POINTS:
        result = _import_first(module)
        if result.returncode != 0:
            tail = (result.stderr or "").strip().splitlines()[-1:] or ["(no stderr)"]
            broken.append(f"{module}: {tail[0]}")
    assert not broken, "첫 import 로 죽는 진입점:\n  " + "\n  ".join(broken)


def _runtime_imports(path: Path) -> set[str]:
    """이 파일이 **실행 시점에** 끌어오는 모듈.

    🔒 `if TYPE_CHECKING:` 아래는 세지 않는다 — 그것이 이 순환의 정당한 탈출구이고
       (`state_runtime.py` 가 이미 그렇게 쓴다), 문자열로 세면 그 둘을 구별하지 못한다.
    🔒 docstring·주석도 세지 않는다 — 이 레포는 설명 밀도가 높아 문자열 센서가 자주
       헛맞는다(`grep-shaped-conclusions` 다섯 번째 얼굴).
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    guarded: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and "TYPE_CHECKING" in ast.dump(node.test):
            guarded.update(id(child) for stmt in node.body for child in ast.walk(stmt))

    found: set[str] = set()
    for node in ast.walk(tree):
        if id(node) in guarded:
            continue
        if isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
        elif isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
    return found


def test_ports_does_not_import_entities_at_runtime() -> None:
    """🔒 **방향 자체를 고정한다.** 위 테스트는 *지금* 순환이 없다는 것만 말하고,
    새 포트 모듈이 같은 실수를 하면 그때 가서야 빨개진다. 여기서 edge 를 막는다.

    ⚠️ 양성 대조 둘: 반대 방향(`entities → ports`)이 **실재**해야 하고, `TYPE_CHECKING`
       예외도 **실재**해야 한다. 둘 중 하나라도 0건이면 이 검사는 공허하게 참이다.
    """
    ports_dir = _ROOT / "src" / "domain" / "interfaces" / "ports"
    offenders = sorted(
        path.name
        for path in ports_dir.glob("*.py")
        if any(mod.startswith("src.domain.entities") for mod in _runtime_imports(path))
    )
    assert offenders == [], (
        f"ports 가 실행 시점에 entities 를 import 한다 → 순환: {offenders}. "
        "포트가 쓰는 값객체는 ports 안에 두고 entities 에서 재수출해라 "
        "(타입만 필요하면 `if TYPE_CHECKING:` 아래로)."
    )

    entities_dir = _ROOT / "src" / "domain" / "entities"
    upward = sorted(
        path.name
        for path in entities_dir.glob("*.py")
        if any("interfaces.ports" in mod for mod in _runtime_imports(path))
    )
    assert upward, "양성 대조 실패 — entities→ports 가 0건이면 위 검사가 공허하다"

    typing_only = sorted(
        path.name
        for path in ports_dir.glob("*.py")
        if "src.domain.entities" in path.read_text(encoding="utf-8")
    )
    assert typing_only, (
        "양성 대조 실패 — TYPE_CHECKING 예외가 0건이면 위 검사가 "
        "'entities 를 아예 안 쓴다'와 구별되지 않는다"
    )
