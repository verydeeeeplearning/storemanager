"""지운 옛 단계 표와 SQL 함수의 이름이 코드와 시험 fixture에 남지 않도록 고정하는 센서 (PLAN70 8.3).

migration 0275~0279가 옛 단계 표 17개와 SQL 함수 31개를 지운다. 표를 지운 뒤에도 그 이름을 담은
SQL 문자열이 코드에 남으면, 그 경로는 호출되는 순간에야 `relation does not exist`로 실패한다.
시험은 보통 그 경로를 지나지 않으므로 초록으로 남는다. 이 센서는 파일 시스템을 직접 읽어
`src`, `scripts`, `test`, `e2e`, `web`에 지운 이름이 없는지 확인한다.

* `migrations/*.sql`은 이력이므로 읽지 않는다. 문서(`docs/`, `TESTING.md`)도 읽지 않는다.
* 목록이 비면 영원히 초록이므로 목록 크기와 양성 대조(탐지기가 이름을 실제로 잡는지)를 둔다.
* 지운 이름을 일부러 적는 파일은 `NAMING_EXEMPT_FILES`와 `LEDGER_NAMING_EXEMPT_FILES`뿐이다.
* migration 0290~0291이 지운 판단 원장 표 4개, 함수 16개, 접수 트리거 5개도 같은 방식으로 지킨다.
* migration 0292가 지운 마지막 보류 표 `agent_manager_work_evidence`와 그 INSERT 트리거, 함수,
  RLS 정책도 같은 방식으로 지킨다.
* migration 0293이 지운 책임 접수 표 2개, writer 소유 조회 함수 5개, writer 전용 정책 5개도 같은
  방식으로 지킨다. `manager_decision_writer` 역할 이름도 코드가 더는 쓰지 않는다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

from test.support.removed_ledger_objects import (
    LEDGER_NAMING_EXEMPT_FILES,
    REMOVED_ACCEPTED_BUNDLE_TRIGGERS,
    REMOVED_LEDGER_FUNCTIONS,
    REMOVED_LEDGER_TABLES,
)
from test.support.removed_stage_objects import (
    NAMING_EXEMPT_FILES,
    REMOVED_FUNCTIONS,
    REMOVED_TABLES,
    REMOVED_TRIGGERS_ON_KEPT_TABLES,
)
from test.support.removed_work_evidence_objects import (
    REMOVED_WORK_EVIDENCE_FUNCTION,
    REMOVED_WORK_EVIDENCE_POLICIES,
    REMOVED_WORK_EVIDENCE_TABLE,
    REMOVED_WORK_EVIDENCE_TRIGGER,
    WORK_EVIDENCE_NAMING_EXEMPT_FILES,
)
from test.support.removed_writer_objects import (
    REMOVED_RESPONSIBILITY_ACCEPTANCE_TABLES,
    REMOVED_WRITER_LOOKUP_FUNCTIONS,
    REMOVED_WRITER_POLICIES,
    WRITER_NAMING_EXEMPT_FILES,
    WRITER_ROLE,
)

_ROOT = Path(__file__).resolve().parents[2]
_EXEMPT = (
    NAMING_EXEMPT_FILES
    | LEDGER_NAMING_EXEMPT_FILES
    | WORK_EVIDENCE_NAMING_EXEMPT_FILES
    | WRITER_NAMING_EXEMPT_FILES
)
_SCAN_DIRS = ("src", "scripts", "test", "e2e", "web")
_SCAN_SUFFIXES = {".py", ".ts", ".tsx", ".sh", ".json", ".sql"}
_SKIP_PARTS = {"node_modules", ".venv", "__pycache__", ".next", "test-results", "migrations"}
_SKIP_NAMES = {"generated.ts", "tsconfig.tsbuildinfo", "package-lock.json"}


def _pattern(names: Iterable[str]) -> re.Pattern[str]:
    return re.compile(r"\b(" + "|".join(re.escape(name) for name in names) + r")\b")


def scan_paths() -> list[Path]:
    found: list[Path] = []
    for directory in _SCAN_DIRS:
        base = _ROOT / directory
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if (
                path.is_file()
                and path.suffix in _SCAN_SUFFIXES
                and path.name not in _SKIP_NAMES
                and not _SKIP_PARTS.intersection(path.parts)
                and path.relative_to(_ROOT).as_posix() not in _EXEMPT
            ):
                found.append(path)
    return found


def hits(names: Iterable[str], paths: Iterable[Path]) -> list[str]:
    pattern = _pattern(names)
    found: list[str] = []
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for match in pattern.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            found.append(f"{path.relative_to(_ROOT).as_posix()}:{line}:{match.group(1)}")
    return found


def test_the_name_lists_are_not_empty_and_have_no_duplicates() -> None:
    assert len(REMOVED_TABLES) == 17
    assert len(REMOVED_FUNCTIONS) == 31
    assert len(REMOVED_TRIGGERS_ON_KEPT_TABLES) == 11
    for names in (REMOVED_TABLES, REMOVED_FUNCTIONS, REMOVED_TRIGGERS_ON_KEPT_TABLES):
        assert len(set(names)) == len(names)


def test_the_detector_sees_a_name_that_is_really_there(tmp_path: Path) -> None:
    """양성 대조: 같은 규칙이 지운 이름을 잡고, 더 긴 이름과 살아 있는 이름은 잡지 않는다."""
    probe = tmp_path / "probe.py"
    probe.write_text(
        'a = "SELECT 1 FROM agent_responsibility_rounds"\n'
        'b = "agent_responsibility_rounds_extra"\n'
        'c = "agent_responsibilities"\n',
        encoding="utf-8",
    )
    # tmp_path는 저장소 밖이라 상대 경로를 만들 수 없으므로 정규식 규칙만 직접 확인한다.
    found = _pattern(REMOVED_TABLES).findall(probe.read_text(encoding="utf-8"))
    assert found == ["agent_responsibility_rounds"]
    # 실제 파일에서도 탐지기가 이름을 본다: 살아 있는 표 `agent_wakeup_claims`는 코드에 있다.
    live = hits(("agent_wakeup_claims",), scan_paths())
    assert live, "탐지기가 살아 있는 표도 못 찾으면 눈먼 센서다"


def test_removed_tables_are_not_named_in_code() -> None:
    assert hits(REMOVED_TABLES, scan_paths()) == []


def test_removed_sql_functions_are_not_named_in_code() -> None:
    assert hits(REMOVED_FUNCTIONS, scan_paths()) == []


def test_removed_triggers_are_not_named_in_code() -> None:
    assert hits([trigger for _, trigger in REMOVED_TRIGGERS_ON_KEPT_TABLES], scan_paths()) == []


def test_the_ledger_name_lists_are_not_empty_and_have_no_duplicates() -> None:
    assert len(REMOVED_LEDGER_TABLES) == 4
    assert len(REMOVED_LEDGER_FUNCTIONS) == 16
    assert len(REMOVED_ACCEPTED_BUNDLE_TRIGGERS) == 5
    for names in (
        REMOVED_LEDGER_TABLES,
        REMOVED_LEDGER_FUNCTIONS,
        REMOVED_ACCEPTED_BUNDLE_TRIGGERS,
    ):
        assert len(set(names)) == len(names)


def test_the_detector_sees_a_ledger_name_that_is_really_there() -> None:
    """양성 대조: 이름 목록을 적은 지원 파일은 면제 대상이고, 그 파일에는 이름이 실제로 있다."""
    exempt_text = (_ROOT / "test/support/removed_ledger_objects.py").read_text(encoding="utf-8")
    assert _pattern(REMOVED_LEDGER_TABLES).search(exempt_text), "면제 파일에는 이름이 있어야 한다"
    assert "test/support/removed_ledger_objects.py" in LEDGER_NAMING_EXEMPT_FILES


def test_removed_ledger_tables_are_not_named_in_code() -> None:
    assert hits(REMOVED_LEDGER_TABLES, scan_paths()) == []


def test_removed_ledger_functions_are_not_named_in_code() -> None:
    assert hits(REMOVED_LEDGER_FUNCTIONS, scan_paths()) == []


def test_removed_accepted_bundle_triggers_are_not_named_in_code() -> None:
    assert hits([trigger for _, trigger in REMOVED_ACCEPTED_BUNDLE_TRIGGERS], scan_paths()) == []


def test_the_detector_sees_a_work_evidence_name_that_is_really_there() -> None:
    """양성 대조: 이름을 적은 지원 파일은 면제 대상이고, 그 파일에는 이름이 실제로 있다."""
    exempt_text = (_ROOT / "test/support/removed_work_evidence_objects.py").read_text(
        encoding="utf-8"
    )
    assert _pattern((REMOVED_WORK_EVIDENCE_TABLE,)).search(exempt_text)
    assert "test/support/removed_work_evidence_objects.py" in WORK_EVIDENCE_NAMING_EXEMPT_FILES


def test_removed_work_evidence_objects_are_not_named_in_code() -> None:
    names = (
        REMOVED_WORK_EVIDENCE_TABLE,
        REMOVED_WORK_EVIDENCE_FUNCTION,
        REMOVED_WORK_EVIDENCE_TRIGGER[1],
        *REMOVED_WORK_EVIDENCE_POLICIES,
    )
    assert len(set(names)) == len(names) == 5
    assert hits(names, scan_paths()) == []


def test_the_detector_sees_a_writer_name_that_is_really_there() -> None:
    """양성 대조: 이름을 적은 지원 파일은 면제 대상이고, 그 파일에는 이름이 실제로 있다."""
    exempt_text = (_ROOT / "test/support/removed_writer_objects.py").read_text(encoding="utf-8")
    assert _pattern(REMOVED_RESPONSIBILITY_ACCEPTANCE_TABLES).search(exempt_text)
    assert _pattern((WRITER_ROLE,)).search(exempt_text)
    assert "test/support/removed_writer_objects.py" in WRITER_NAMING_EXEMPT_FILES


def test_removed_writer_and_responsibility_acceptance_objects_are_not_named_in_code() -> None:
    names = (
        *REMOVED_RESPONSIBILITY_ACCEPTANCE_TABLES,
        *REMOVED_WRITER_LOOKUP_FUNCTIONS,
        *(policy for _, policy in REMOVED_WRITER_POLICIES),
        WRITER_ROLE,
    )
    assert len(set(names)) == len(names) == 13
    assert hits(names, scan_paths()) == []
