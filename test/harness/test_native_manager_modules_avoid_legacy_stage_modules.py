"""native 매니저 모듈이 옛 단계 모듈을 import하지 못하게 고정하는 센서 (P71-C09 묶음 B0).

native가 쓰는 공유 심볼은 native 소유 모듈로 옮겨 두었다. 옛 단계 모듈 중 `manager_wakeup_store`와
`manager_source_event_store`는 묶음 C(PLAN70 8.4)에서 지웠고(삭제 확인은
`test_legacy_manager_stage_modules_are_gone.py`가 한다), 나머지는 이후 묶음에서 삭제하므로,
native 모듈이 이 모듈을 다시 import하면 삭제 순간 native 경로가 깨진다.
이 센서는 native 모듈 목록의 모든 import(함수 안의 지연 import 포함)를 AST로 읽어 옛 모듈
import를 금지한다.
"""

from __future__ import annotations

import ast
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_PERSISTENCE = _ROOT / "src" / "infrastructure" / "persistence"

#: 삭제했거나 삭제 예정인 옛 단계 모듈. 새 import를 막는다(삭제 확인은 다른 센서가 한다).
LEGACY_MODULES = frozenset(
    {
        "src.infrastructure.persistence.manager_intent_acceptance_repository",
        "src.infrastructure.persistence.manager_intent_repository",
        "src.infrastructure.persistence.manager_work_evidence",
        "src.domain.services.manager_source_read_state",
    }
)

#: 이름 규칙으로 native임이 드러나는 persistence 모듈. 새 파일도 자동으로 검사한다.
_NATIVE_GLOBS = ("manager_agent_*.py", "manager_native_*.py", "autonomous_manager_*.py")

#: 이름 규칙에 걸리지 않지만 native 경로가 쓰는 모듈.
_NATIVE_EXTRA = (
    "src/infrastructure/persistence/manager_accepted_goal_projection.py",
    "src/infrastructure/persistence/manager_goal_progress.py",
    "src/infrastructure/persistence/manager_morning_days.py",
    "src/infrastructure/persistence/manager_morning_settings.py",
    "src/infrastructure/persistence/manager_staff_contact.py",
    "src/infrastructure/composition/manager_agent.py",
)

#: 공유 심볼의 새 소유 모듈. 이 모듈도 옛 모듈을 import하면 추출이 무의미하다.
_EXTRACTED = (
    "src/infrastructure/persistence/manager_intent_codecs.py",
    "src/infrastructure/persistence/manager_accepted_snapshots.py",
    "src/infrastructure/persistence/manager_wakeup_claims.py",
    "src/infrastructure/persistence/manager_source_receipts.py",
    "src/domain/services/manager_workload_catalog.py",
)


def imported_module_names(source: str) -> set[str]:
    """`import a.b`, `from a import b`, 함수 안의 지연 import를 모두 절대 모듈명으로 모은다.

    `from pkg import mod` 형태는 `pkg.mod`도 후보에 넣어, 패키지 경유 import도 잡는다.
    """
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.add(node.module)
            names.update(f"{node.module}.{alias.name}" for alias in node.names)
    return names


def legacy_imports(source: str) -> set[str]:
    return imported_module_names(source) & LEGACY_MODULES


def native_module_paths() -> list[Path]:
    found = {path for pattern in _NATIVE_GLOBS for path in _PERSISTENCE.glob(pattern)}
    found.update(_ROOT / relative for relative in _NATIVE_EXTRA)
    found.update(_ROOT / relative for relative in _EXTRACTED)
    return sorted(found)


def test_the_native_module_list_is_not_empty_and_every_entry_exists() -> None:
    """빈 목록은 영원히 초록이므로, 목록 크기와 실재를 먼저 센다."""
    missing = [
        relative for relative in (*_NATIVE_EXTRA, *_EXTRACTED) if not (_ROOT / relative).is_file()
    ]
    assert not missing, f"native/extracted module list names files that do not exist: {missing}"
    assert len(native_module_paths()) >= 20


def test_the_sensor_fires_on_each_import_form() -> None:
    """대조: 센서가 쓰는 같은 함수가 최상단, 지연, 패키지 경유 import를 모두 잡는다."""
    top = "from src.infrastructure.persistence.manager_work_evidence import _payload\n"
    lazy = (
        "def f():\n"
        "    from src.infrastructure.persistence.manager_intent_acceptance_repository "
        "import _json\n"
    )
    pkg = "from src.infrastructure.persistence import manager_intent_repository\n"
    plain = "import src.domain.services.manager_source_read_state\n"
    clean = "from src.infrastructure.persistence.manager_wakeup_claims import tenant_transaction\n"
    assert legacy_imports(top)
    assert legacy_imports(lazy)
    assert legacy_imports(pkg)
    assert legacy_imports(plain)
    assert not legacy_imports(clean)


def test_native_manager_modules_do_not_import_legacy_stage_modules() -> None:
    violations = {
        str(path.relative_to(_ROOT)): sorted(legacy_imports(path.read_text(encoding="utf-8")))
        for path in native_module_paths()
        if path.is_file() and legacy_imports(path.read_text(encoding="utf-8"))
    }
    assert not violations, (
        "native manager modules must import shared symbols from their native owner, "
        f"not from legacy stage modules: {violations}"
    )
