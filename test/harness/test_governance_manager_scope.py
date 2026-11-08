"""매니저 표는 자료 반환과 파기의 경계 안에서 분류되어야 한다 (PLAN_68 R68-16, PLAN_71 F060/F061).

## 무엇이 어긋나 있었나

반환 종류 18개와 파기 종류 21개는 PLAN_68 이전에 정해졌다. 그 뒤에 생긴 `agent_*`, `manager_*`
표 67개(대화, 메모, 사례, 기억 저장소)는 어느 쪽에도 없었다. 점주가 이용을 종료하거나 파기를
요청해도 이 자료는 반환·삭제 대상에서 빠졌고, 빠졌다는 신호도 없었다. 목록은 스스로를 셀 수
없으므로 새 표가 생겨도 경계는 조용히 그대로였다.

## 이 센서가 하는 일

  1. 마이그레이션이 만드는 `agent_*`, `manager_*` 표를 모두 모아 `MANAGER_TABLE_DISPOSITION` 과
     비교한다. 분류되지 않은 새 표와, 지워졌는데 남은 분류가 모두 실패한다.
  2. 분류가 말하는 반환 종류의 표가 실제 `RETURN_SOURCES` 에 있는지, 그 반대도 맞는지 확인한다.
  3. 분류가 말하는 반환·파기 종류가 도메인의 허용 목록에 있는지 확인한다.
  4. 파기 실행기가 지우는 표에는 DELETE를 막는 변경 불가 트리거가 없어야 한다(PG 센서가 확인).
  5. 반환도 파기도 하지 않는 표는 이유를 적어야 한다.
"""

from __future__ import annotations

import re
from pathlib import Path

from src.domain.services.governance import ALLOWED_MANIFEST_KINDS, ALLOWED_PURGE_KINDS
from src.infrastructure.governance.manager_data import (
    DELETED_TABLES,
    HELD_KINDS,
    MANAGER_PURGE_KINDS,
    MANAGER_RETURN_KINDS,
    MANAGER_TABLE_DISPOSITION,
)
from src.infrastructure.governance.return_artifact import RETURN_SOURCES

_MIGRATIONS = Path(__file__).resolve().parents[2] / "src/infrastructure/persistence/migrations"
_CREATE = re.compile(
    r"^\s*CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:public\.)?([a-z0-9_]+)",
    re.IGNORECASE | re.MULTILINE,
)
_DROP = re.compile(
    r"^\s*DROP\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:public\.)?([a-z0-9_, ]+?)(?:\s+CASCADE)?\s*;",
    re.IGNORECASE | re.MULTILINE,
)
_MANAGER_TABLE = re.compile(r"^(agent_|manager_|store_workflow)")


def _migrated_manager_tables() -> set[str]:
    created: set[str] = set()
    dropped: set[str] = set()
    for path in sorted(_MIGRATIONS.glob("*.sql")):
        text = path.read_text(encoding="utf-8")
        created.update(_CREATE.findall(text))
        for group in _DROP.findall(text):
            dropped.update(name.strip() for name in group.split(","))
    return {name for name in created - dropped if _MANAGER_TABLE.match(name)}


def test_every_manager_table_is_classified_and_no_classification_is_stale() -> None:
    tables = _migrated_manager_tables()
    classified = set(MANAGER_TABLE_DISPOSITION)
    assert not tables - classified, (
        f"새 매니저 표를 MANAGER_TABLE_DISPOSITION 에 분류해야 한다: {sorted(tables - classified)}"
    )
    assert not classified - tables, f"지워진 표가 분류에 남아 있다: {sorted(classified - tables)}"


def test_tables_that_are_neither_returned_nor_purged_say_why() -> None:
    for table, disposition in MANAGER_TABLE_DISPOSITION.items():
        if not disposition.returned_as and not disposition.purged_as:
            assert len(disposition.reason.strip()) >= 10, table


def test_classification_agrees_with_the_return_sources() -> None:
    sourced: dict[str, set[str]] = {}
    for kind in MANAGER_RETURN_KINDS:
        for source in RETURN_SOURCES[kind]:
            if _MANAGER_TABLE.match(source.table):
                sourced.setdefault(source.table, set()).add(kind)
    declared = {
        table: set(disposition.returned_as)
        for table, disposition in MANAGER_TABLE_DISPOSITION.items()
        if disposition.returned_as
    }
    assert sourced == declared


def test_kinds_named_by_the_classification_exist_in_the_domain_lists() -> None:
    assert MANAGER_RETURN_KINDS <= ALLOWED_MANIFEST_KINDS
    assert MANAGER_PURGE_KINDS <= ALLOWED_PURGE_KINDS
    for table, disposition in MANAGER_TABLE_DISPOSITION.items():
        assert set(disposition.returned_as) <= MANAGER_RETURN_KINDS, table
        assert set(disposition.purged_as) <= MANAGER_PURGE_KINDS, table


def test_every_manager_purge_kind_deletes_or_is_declared_held() -> None:
    for kind in MANAGER_PURGE_KINDS:
        assert (kind in DELETED_TABLES) != (kind in HELD_KINDS), kind
    assert set(DELETED_TABLES) | set(HELD_KINDS) == MANAGER_PURGE_KINDS


def test_deleted_tables_are_classified_under_the_kind_that_deletes_them() -> None:
    for kind, tables in DELETED_TABLES.items():
        for table in tables:
            if _MANAGER_TABLE.match(table):
                assert kind in MANAGER_TABLE_DISPOSITION[table].purged_as, (kind, table)


def test_ledger_tables_have_no_delete_path() -> None:
    deleted = {table for tables in DELETED_TABLES.values() for table in tables}
    held_only = {
        table
        for table, disposition in MANAGER_TABLE_DISPOSITION.items()
        if set(disposition.purged_as) <= set(HELD_KINDS) and disposition.purged_as
    }
    assert not deleted & held_only
    for table, disposition in MANAGER_TABLE_DISPOSITION.items():
        if not disposition.purged_as:
            assert table not in deleted, table
