"""PLAN70 Phase 8 8.3 후속(migration 0292)이 지우는 업무 근거 DB 객체의 이름.

PG 시험(`test_work_evidence_table_dropped_pg.py`)과 코드 센서
(`test_removed_stage_tables_are_not_named_in_code.py`)가 같은 이름을 읽는다. 지운 이름을 일부러 적는
파일은 `WORK_EVIDENCE_NAMING_EXEMPT_FILES`뿐이다.

보류 표 5개 중 마지막이다. 앞 4개는 0290~0291이 지웠다(`removed_ledger_objects.py`).
"""

from __future__ import annotations

#: 지운 표. 대화에 묶인 반환 대상이라 행이 있으면 0292가 거부한다.
REMOVED_WORK_EVIDENCE_TABLE = "agent_manager_work_evidence"

#: 이 표의 INSERT 트리거 전용 함수. 0276이 모든 쓰기를 거부하도록 바꿨으므로 표와 함께 지운다.
REMOVED_WORK_EVIDENCE_FUNCTION = "require_manager_work_evidence_source"

#: 표와 함께 사라지는 트리거 (표, 트리거).
REMOVED_WORK_EVIDENCE_TRIGGER = (REMOVED_WORK_EVIDENCE_TABLE, "manager_work_evidence_source")

#: 표와 함께 사라지는 RLS 정책.
REMOVED_WORK_EVIDENCE_POLICIES: tuple[str, ...] = (
    "private_work_evidence_read",
    "private_work_evidence_insert",
)

#: 코드 센서가 이름을 찾는 범위에서 빼는 파일. 지운 이름을 일부러 적는 파일뿐이다.
WORK_EVIDENCE_NAMING_EXEMPT_FILES: frozenset[str] = frozenset(
    {
        "test/support/removed_work_evidence_objects.py",
        "test/integration/test_work_evidence_table_dropped_pg.py",
    }
)
