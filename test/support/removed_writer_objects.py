"""PLAN70 8.3 후속(migration 0293)이 정리하는 writer 역할과 책임 접수 표의 이름 목록.

PG 시험(`test_manager_writer_cleanup_pg.py`)과 코드 센서
(`test_removed_stage_tables_are_not_named_in_code.py`)가 같은 목록을 읽는다. 목록이 두 곳에 있으면
한쪽만 고쳐지므로 여기 한 곳에 둔다. 지운 이름을 일부러 적는 파일은
`WRITER_NAMING_EXEMPT_FILES`뿐이다.

0291이 판단 원장의 쓰기 함수 16개를 지운 뒤, `manager_decision_writer` 역할이 소유한 함수는
SELECT 전용 조회 함수 5개뿐이었고 호출처는 Python, SQL, 스크립트, 웹, 시험 어디에도 없었다
(2026-10-12 전수 확인). 0293이 그 함수와 역할의 데이터베이스 안 권한을 지운다. 역할 자체는
클러스터 전역 객체이고 `app` 역할의 구성원이라는 사실도 전역 정보이므로 남긴다.
"""

from __future__ import annotations

#: 역할 이름. 코드가 더는 이 이름을 쓰지 않는다.
WRITER_ROLE = "manager_decision_writer"

#: 0293이 지우는 writer 소유 조회 함수 5개. overload는 없다(카탈로그 질의로 확인했다).
REMOVED_WRITER_LOOKUP_FUNCTIONS: tuple[str, ...] = (
    "manager_acceptance_owner_lookup",
    "manager_responsibility_acceptance_lookup",
    "manager_current_source_basis",
    "manager_intent_handoff_metadata",
    "manager_responsibility_handoff_metadata",
)

#: 0293이 지우는 책임 접수 표 2개. 쓰는 코드는 이미 없었고(0291이 쓰기 함수를 지웠다)
#: 읽는 운영 코드는 거버넌스 분류와 반환 원천뿐이었다.
REMOVED_RESPONSIBILITY_ACCEPTANCE_TABLES: tuple[str, ...] = (
    "agent_accepted_responsibility_links",
    "agent_accepted_responsibility_snapshots",
)

#: 0293이 지우는 writer 전용 RLS 정책 (표, 정책).
#: 마지막 하나는 지우는 표에 달려 있어 표와 함께 사라진다.
REMOVED_WRITER_POLICIES: tuple[tuple[str, str], ...] = (
    ("agent_accepted_intent_snapshots", "accepted_goal_writer"),
    ("agent_intent_commands", "intent_command_writer"),
    ("agent_manager_events", "manager_source_basis_writer_read"),
    ("agent_responsibilities", "manager_responsibility_accepted_writer"),
    ("agent_accepted_responsibility_snapshots", "accepted_responsibility_writer"),
)

#: 0293이 끊는 외래 키 (표, 제약 이름). 책임 부모 표가 지우는 스냅샷 표를 가리키던 것이다.
REMOVED_RESPONSIBILITY_PARENT_FK = (
    "agent_responsibilities",
    "accepted_responsibility_snapshot_fk",
)

#: 코드 센서가 이름을 찾는 범위에서 빼는 파일. 지운 이름을 일부러 적는 파일뿐이다.
WRITER_NAMING_EXEMPT_FILES: frozenset[str] = frozenset(
    {
        "test/support/removed_writer_objects.py",
        "test/integration/test_manager_writer_cleanup_pg.py",
    }
)
