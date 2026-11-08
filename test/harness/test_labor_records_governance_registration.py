"""P71-F060/F061: 근무표 이견·직접 입력 근태·필요 인원 표가 반환·파기 분류에서 빠지지 않는가.

R4에서 만든 표 네 개(0349~0351)는 모두 추가만 가능한 원장이다. 반환 종류에 올리지 않으면 이용을 끝낸
매장의 이견·직접 입력 기록·필요 인원 이력이 반환 파일에서 빠진다. 파기는 근로 기록의 법정 보존이
걸릴 수 있어 로컬 삭제 실행기를 두지 않고 보존 검토로 보류한다. 이 센서는 두 결정을 고정한다.
기대 표 목록은 손으로 적지 않고 마이그레이션 SQL의 CREATE TABLE이 정본이다.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from src.domain.services.governance import ALLOWED_MANIFEST_KINDS, ALLOWED_PURGE_KINDS
from src.infrastructure.governance import return_artifact, store

_ROOT = Path(__file__).resolve().parents[2]
_MIGRATIONS = _ROOT / "src/infrastructure/persistence/migrations"
_CREATE = re.compile(r"CREATE TABLE (\w+)\s*\(")
_FILES = (
    "0349_p71_schedule_objections.sql",
    "0350_p71_store_staffing_demand.sql",
    "0351_p71_attendance_manual_entries.sql",
)
_EXPECTED = {
    "schedule_participant_objections",
    "schedule_objection_responses",
    "store_staffing_demand_versions",
    "attendance_manual_entries",
}


def _tables_created() -> set[str]:
    found: set[str] = set()
    for name in _FILES:
        found.update(_CREATE.findall((_MIGRATIONS / name).read_text(encoding="utf-8")))
    return found


def test_the_scan_finds_the_four_tables() -> None:
    """양성 대조. 표를 못 찾으면 아래 검사가 공허하게 통과한다."""
    assert _tables_created() == _EXPECTED


@pytest.mark.parametrize("kind", sorted(_EXPECTED))
def test_the_kind_is_returned_and_listed_for_purge_review(kind: str) -> None:
    assert kind in ALLOWED_MANIFEST_KINDS
    assert kind in ALLOWED_PURGE_KINDS
    assert kind in store._MANIFEST_QUERIES
    query, table, store_column = store._PURGE_QUERY_BY_KIND[kind]
    assert table == kind and store_column == "store_id"
    assert f"FROM {kind}" in query
    sources = return_artifact.RETURN_SOURCES[kind]
    assert {source.table for source in sources} == {kind}


@pytest.mark.parametrize("kind", sorted(_EXPECTED))
def test_an_append_only_ledger_is_held_for_retention_not_deleted(kind: str) -> None:
    """추가만 가능한 원장에 로컬 삭제 실행기를 달면 삭제가 거부 트리거에서 실패한다.

    법정 보존 검토로 보류하는 것이 정직한 결과이다. 실행기는 보존 기간 결정 뒤에 단다.
    """
    assert kind not in store._LOCAL_PURGE_TABLES


def test_the_return_file_leaves_out_internal_keys() -> None:
    for kind in _EXPECTED:
        columns = ",".join(source.columns for source in return_artifact.RETURN_SOURCES[kind])
        assert "idempotency_key" not in columns, "중복 방지용 내부 키는 점주 반환 자료가 아니다"


def test_the_return_file_carries_what_the_owner_and_staff_wrote() -> None:
    def columns(kind: str) -> str:
        return ",".join(source.columns for source in return_artifact.RETURN_SOURCES[kind])

    for needed in ("reason", "actor_id", "assignment_id"):
        assert needed in columns("schedule_participant_objections")
    for needed in ("outcome", "note", "responder_id"):
        assert needed in columns("schedule_objection_responses")
    for needed in ("entry_kind", "entered_by", "reason"):
        assert needed in columns("attendance_manual_entries")
    for needed in ("version", "slots", "created_by"):
        assert needed in columns("store_staffing_demand_versions")


@pytest.mark.parametrize("kind", sorted(_EXPECTED))
def test_the_table_has_a_store_write_fence(kind: str) -> None:
    sql = (_MIGRATIONS / "0352_p71_labor_records_governance.sql").read_text(encoding="utf-8")
    assert "reject_offboarded_store_write" in sql
    assert f"ON public.{kind}" in sql


@pytest.mark.parametrize("kind", sorted(_EXPECTED))
def test_the_web_return_label_exists_for_the_kind(kind: str) -> None:
    labels = (_ROOT / "web/lib/data-return.ts").read_text(encoding="utf-8")
    assert re.search(rf"\b{kind}\s*:", labels), "반환 화면이 이 종류의 이름을 모른다"
