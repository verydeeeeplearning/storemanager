"""P71-F024: 정산 예정·입금 원장이 매장 반환·파기 분류에서 빠지지 않는가.

새 표를 만들면서 반환·파기 종류에 올리는 것을 잊으면 이용을 끝낸 매장의 정산·입금 내역이 반환
파일에서 빠지고 파기 뒤에도 남는다. 이 센서는 표를 만드는 마이그레이션에서 표 이름을 읽어, 각 표가
종류 하나로 분류되는지 대조한다. 기대 목록을 손으로 적지 않고 마이그레이션 SQL이 정본이다.
"""

from __future__ import annotations

import re
from pathlib import Path

from src.domain.services.governance import ALLOWED_MANIFEST_KINDS, ALLOWED_PURGE_KINDS
from src.infrastructure.governance import return_artifact, store

_ROOT = Path(__file__).resolve().parents[2]
_MIGRATIONS = _ROOT / "src/infrastructure/persistence/migrations"
_KIND = "settlement_ledger_entries"
_CREATE = re.compile(r"CREATE TABLE (\w+)\s*\(")


def _tables_created_by_f024() -> set[str]:
    tables: set[str] = set()
    for path in sorted(_MIGRATIONS.glob("028[4-6]_p71_settlement_ledger_*.sql")):
        tables.update(_CREATE.findall(path.read_text(encoding="utf-8")))
    return tables


def test_the_scan_finds_the_ledger_table() -> None:
    """양성 대조. 표를 못 찾으면 아래 검사가 공허하게 통과한다."""
    assert _tables_created_by_f024() == {_KIND}


def test_every_created_table_is_a_manifest_kind_and_a_purge_kind() -> None:
    for table in _tables_created_by_f024():
        assert table in ALLOWED_MANIFEST_KINDS
        assert table in ALLOWED_PURGE_KINDS


def test_the_kind_is_counted_enumerated_purged_and_returned() -> None:
    assert _KIND in store._MANIFEST_QUERIES
    query, table, store_column = store._PURGE_QUERY_BY_KIND[_KIND]
    assert table == _KIND and store_column == "store_id"
    assert f"FROM {_KIND}" in query
    assert store._LOCAL_PURGE_TABLES[_KIND] == _KIND
    sources = return_artifact.RETURN_SOURCES[_KIND]
    assert {source.table for source in sources} == {_KIND}


def test_the_return_file_carries_the_amounts_and_references_the_owner_entered() -> None:
    columns = ",".join(source.columns for source in return_artifact.RETURN_SOURCES[_KIND])
    for needed in ("amount_minor", "currency", "source_ref", "deposited_on", "period_start_at"):
        assert needed in columns
    assert "content_hash" not in columns, "내부 비교용 해시는 점주 반환 자료가 아니다"
    for needed in ("replaces_entry_id", "correction_reason", "is_void"):
        assert needed in columns


def test_the_table_has_store_write_and_restore_fences() -> None:
    governance_sql = (_MIGRATIONS / "0285_p71_settlement_ledger_governance.sql").read_text(
        encoding="utf-8"
    )
    assert "reject_offboarded_store_write" in governance_sql
    assert "reject_purged_resource_restore" in governance_sql
    assert f"ON public.{_KIND}" in governance_sql


def test_the_web_return_label_exists_for_the_kind() -> None:
    labels = (_ROOT / "web/lib/data-return.ts").read_text(encoding="utf-8")
    assert re.search(rf"\b{_KIND}\s*:", labels), "반환 화면이 이 종류의 이름을 모른다"
