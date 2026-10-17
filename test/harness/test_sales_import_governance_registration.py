"""P71-F050: 가져온 원본 파일과 행별 결과가 매장 반환·파기 분류에 빠지지 않는가.

새 표를 만들면서 반환·파기 종류에 올리는 것을 잊으면 두 일이 조용히 일어난다. 이용을 끝낸
매장의 원본 파일이 반환 파일에서 빠지고, 파기 뒤에도 원본 바이트가 남는다. 이 센서는 표를
만드는 마이그레이션에서 표 이름을 읽어, 각 표가 종류 하나로 분류되거나 부모를 따라 지워지는지
대조한다. 기대 목록을 손으로 적지 않고 마이그레이션 SQL이 정본이다.
"""

from __future__ import annotations

import re
from pathlib import Path

from src.domain.services.governance import ALLOWED_MANIFEST_KINDS, ALLOWED_PURGE_KINDS
from src.infrastructure.governance import return_artifact, store

_ROOT = Path(__file__).resolve().parents[2]
_MIGRATIONS = _ROOT / "src/infrastructure/persistence/migrations"
_KIND = "sales_file_import_batches"
_CREATE = re.compile(r"CREATE TABLE (\w+)\s*\(")


def _tables_created_by_f050() -> dict[str, str]:
    tables: dict[str, str] = {}
    for path in sorted(_MIGRATIONS.glob("02[5][4-6]_p71_sales_file_import_*.sql")):
        text = path.read_text(encoding="utf-8")
        for name in _CREATE.findall(text):
            tables[name] = text
    return tables


def test_the_scan_finds_the_two_import_tables() -> None:
    """양성 대조. 표를 못 찾으면 아래 검사가 공허하게 통과한다."""
    assert set(_tables_created_by_f050()) == {"sales_file_import_batches", "sales_file_import_rows"}


def test_the_batch_table_is_a_manifest_kind_and_a_purge_kind() -> None:
    assert _KIND in ALLOWED_MANIFEST_KINDS
    assert _KIND in ALLOWED_PURGE_KINDS


def test_the_batch_kind_is_counted_enumerated_purged_and_returned() -> None:
    assert _KIND in store._MANIFEST_QUERIES
    assert store._MANIFEST_QUERIES[_KIND][1] == "sales_file_import_batches+sales_file_import_rows"
    query, table, store_column = store._PURGE_QUERY_BY_KIND[_KIND]
    assert table == "sales_file_import_batches" and store_column == "store_id"
    assert "FROM sales_file_import_batches" in query
    assert store._LOCAL_PURGE_TABLES[_KIND] == "sales_file_import_batches"
    sources = return_artifact.RETURN_SOURCES[_KIND]
    assert {source.table for source in sources} == {
        "sales_file_import_batches",
        "sales_file_import_rows",
    }


def test_the_original_file_bytes_are_not_copied_into_the_return_file() -> None:
    """원본은 점주가 올린 파일이다. 반환 파일에 다시 복사하면 개인 자료 사본이 하나 더 생긴다."""
    columns = ",".join(source.columns for source in return_artifact.RETURN_SOURCES[_KIND])
    assert "original_file" not in columns
    assert "file_sha256" in columns, "원본을 식별할 해시는 반환 파일에 있어야 한다"


def test_the_rows_table_is_removed_with_its_batch() -> None:
    """행 표는 자기 종류가 없다. 배치 삭제에 딸려 지워지는 구조여야 파기 뒤에 행이 남지 않는다."""
    tables = _tables_created_by_f050()
    assert "ON DELETE CASCADE" in tables["sales_file_import_rows"]
    assert "sales_file_import_rows" not in {
        table for _, table, _ in store._PURGE_QUERY_BY_KIND.values()
    }


def test_both_tables_have_store_write_fences_and_the_batch_has_the_restore_fence() -> None:
    governance_sql = (_MIGRATIONS / "0256_p71_sales_file_import_governance.sql").read_text(
        encoding="utf-8"
    )
    assert "'sales_file_import_batches', 'sales_file_import_rows'" in governance_sql
    assert "reject_offboarded_store_write" in governance_sql
    assert "reject_purged_resource_restore" in governance_sql
    assert "ON public.sales_file_import_batches" in governance_sql


def test_the_web_return_label_exists_for_the_kind() -> None:
    labels = (_ROOT / "web/lib/data-return.ts").read_text(encoding="utf-8")
    assert re.search(rf"\b{_KIND}\s*:", labels), "반환 화면이 이 종류의 이름을 모른다"
