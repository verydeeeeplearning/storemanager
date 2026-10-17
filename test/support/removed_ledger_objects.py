"""PLAN70 Phase 8 8.3 후속(migration 0290~0291)이 지우는 판단 원장 DB 객체의 이름 목록.

PG 시험(`test_decision_ledger_tables_dropped_pg.py`)과 코드 센서
(`test_removed_stage_tables_are_not_named_in_code.py`)가 같은 목록을 읽는다. 목록이 두 곳에 있으면
한쪽만 고쳐지므로 여기 한 곳에 둔다. 지운 이름을 일부러 적는 파일은
`LEDGER_NAMING_EXEMPT_FILES`뿐이다.

보류 표 5개 중 마지막 `agent_manager_work_evidence`는 migration 0292가 지웠다
(`removed_work_evidence_objects.py`). 접수 링크 표가 지운 판단 표를 가리키던 외래 키를 대신한
CHECK 중 책임 접수 링크 표의 것은 그 표를 지운 0293과 함께 사라졌다(`removed_writer_objects.py`).
"""

from __future__ import annotations

from typing import Any

#: 지운 판단 원장 표 4개. 운영 Python이 읽거나 쓰는 곳이 없었고(2026-10-12 전수 확인), 남은 사용처는
#: 시드 스크립트, native 시험의 '0건' 단언, 접수 링크 표의 외래 키, 접수 트리거, 거버넌스 분류였다.
REMOVED_LEDGER_TABLES: tuple[str, ...] = (
    "agent_action_decisions",
    "agent_action_heads",
    "agent_decision_selections",
    "manager_decision_signing_keys",
)

#: 행이 있으면 0291이 거부하는 원장 표. 서명 키 표는 처리 장치라 행이 있어도 거부하지 않는다.
LEDGER_ROW_GUARDED_TABLES: tuple[str, ...] = (
    "agent_action_decisions",
    "agent_action_heads",
    "agent_decision_selections",
)

#: 0290이 지우는 접수 트리거 5개 (표, 트리거). 모두 `require_accepted_intent_bundle`을 썼다.
REMOVED_ACCEPTED_BUNDLE_TRIGGERS: tuple[tuple[str, str], ...] = (
    ("agent_intent_commands", "accepted_command_bundle"),
    ("agent_accepted_intent_snapshots", "accepted_snapshot_bundle"),
    ("agent_accepted_intent_links", "accepted_link_bundle"),
    ("agent_accepted_responsibility_snapshots", "accepted_responsibility_snapshot_bundle"),
    ("agent_accepted_responsibility_links", "accepted_responsibility_link_bundle"),
)

#: 남아야 하는 native 접수 트리거. 위 삭제가 native 경로까지 지우지 않았는지 보는 양성 대조다.
KEPT_NATIVE_ACCEPTANCE_TRIGGERS: tuple[tuple[str, str], ...] = (
    ("agent_intent_commands", "autonomous_accepted_command"),
    ("agent_accepted_intent_snapshots", "autonomous_accepted_snapshot"),
    ("agent_accepted_intent_links", "autonomous_accepted_link"),
    ("manager_goals", "autonomous_accepted_goal"),
)

#: 0291이 지우는 SQL 함수 16개. overload는 없다(카탈로그 질의로 확인했다).
REMOVED_LEDGER_FUNCTIONS: tuple[str, ...] = (
    "append_accepted_manager_intent",
    "append_accepted_manager_responsibility",
    "append_manager_decision",
    "append_manager_intent_command",
    "fence_manager_decision_head",
    "fence_manager_decision_key_change",
    "manager_decision_envelope",
    "require_accepted_intent_bundle",
    "require_manager_decision_proof",
    "require_manager_head_selection",
    "select_manager_decision",
    "validate_accepted_decision_handoff",
    "validate_manager_business_capability_binding",
    "validate_manager_decision_binding",
    "validate_responsibility_decision_handoff",
    "validate_round_decision_handoff",
)

#: 남기는 함수. 접수 표와 얽혀 있어도 지운 판단 원장에 속하지 않는다.
#: writer 소유 조회 함수 5개는 0291 당시 범위 밖이어서 여기 있었고, 0293이 지웠다
#: (`removed_writer_objects.py`).
KEPT_RELATED_FUNCTIONS: tuple[str, ...] = (
    "reject_manager_event_mutation",
    "require_autonomous_accepted_bundle",
)

#: 0290이 접수 링크 표에 거는 CHECK. 외래 키와 접수 트리거가 지키던 불변식을 옮긴 것이다.
NATIVE_LINK_CHECK = ("agent_accepted_intent_links", "native_link_only")
NO_NEW_RESPONSIBILITY_LINK_CHECK = (
    "agent_accepted_responsibility_links",
    "no_new_legacy_responsibility_links",
)

#: 0290이 끊는 외래 키 (표, 제약 이름). 접수 링크 표가 판단 표를 가리키던 것이다.
REMOVED_LINK_FOREIGN_KEYS: tuple[tuple[str, str], ...] = (
    ("agent_accepted_intent_links", "agent_accepted_intent_links_tenant_id_decision_id_fkey"),
    (
        "agent_accepted_responsibility_links",
        "agent_accepted_responsibility_links_tenant_id_decision_id_fkey",
    ),
)

#: 코드 센서가 이름을 찾는 범위에서 빼는 파일. 지운 이름을 일부러 적는 파일뿐이다.
LEDGER_NAMING_EXEMPT_FILES: frozenset[str] = frozenset(
    {
        "test/support/removed_ledger_objects.py",
        "test/integration/test_decision_ledger_tables_dropped_pg.py",
    }
)


def assert_decision_ledger_absent(conn: Any) -> None:
    """판단 원장 표가 DB에 없음을 확인한다. 옛 '결정 0건' 단언을 구조적으로 대신한다.

    표가 없으면 '결정이 생기지 않았다'는 사실이 행 수가 아니라 존재 자체로 고정된다.
    표가 다시 생기면(되돌림 migration 등) 이 단언이 먼저 실패한다.
    """
    found = conn.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename = ANY(%s)",
        (list(REMOVED_LEDGER_TABLES),),
    ).fetchall()
    assert found == [], f"판단 원장 표가 다시 생겼다: {found}"
