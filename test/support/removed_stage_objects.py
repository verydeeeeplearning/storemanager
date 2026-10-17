"""PLAN70 Phase 8 묶음 D(0275~0279)가 지우는 DB 객체의 이름 목록.

PG 시험(`test_legacy_stage_tables_dropped_pg.py`)과 코드 센서
(`test_removed_stage_tables_are_not_named_in_code.py`)가 같은 목록을 읽는다. 목록이 두 곳에 있으면
한쪽만 고쳐지므로 여기 한 곳에 둔다. 지운 이름이 코드에 남는지 보는 센서는 이 파일과 PG 시험만
예외로 둔다.
"""

from __future__ import annotations

#: 옛 단계 파이프라인(메시지 해석, 계획, 게시, 정정 계보, 재확인, 재평가, 반복 회차, 재할당)의
#: 중간 산출물 표 17개. 사용자 결정(2026-10-10)으로 지금 지울 수 있는 표만 먼저 지운다.
REMOVED_TABLES: tuple[str, ...] = (
    "agent_manager_message_run_requests",
    "agent_manager_message_item_results",
    "agent_message_interpretations",
    "agent_manager_plan_results",
    "agent_intent_publications",
    "agent_intent_publication_items",
    "agent_intent_families",
    "agent_intent_correction_reservations",
    "agent_intent_family_candidates",
    "agent_intent_family_adoptions",
    "agent_accepted_intent_family_provenance",
    "agent_manager_recheck_results",
    "agent_manager_reassessment_results",
    "agent_responsibility_rounds",
    "manager_reassign_heads",
    "manager_reassign_requests",
    "manager_reassign_audit",
)

#: 지운 표를 읽는 트리거 중 남기는 표에 걸려 있던 것 (표, 트리거). native 쓰기 경로에서도 발화하므로
#: 표를 지우기 전에 먼저 지워야 한다.
REMOVED_TRIGGERS_ON_KEPT_TABLES: tuple[tuple[str, str], ...] = (
    ("agent_intent_drafts", "atomic_intent_family_candidate"),
    ("agent_intent_drafts", "atomic_intent_publication"),
    ("agent_intent_revisions", "intent_revision_binding"),
    ("agent_accepted_intent_snapshots", "accepted_intent_family_current"),
    ("agent_accepted_intent_snapshots", "accepted_intent_family_terminal"),
    ("agent_accepted_responsibility_snapshots", "accepted_responsibility_family_current"),
    ("agent_intent_dismissals", "dismissed_intent_family_current"),
    ("agent_intent_dismissals", "dismissed_intent_family_terminal"),
    ("manager_cases", "manager_case_reassign_hold"),
    ("manager_cases", "responsibility_round_case"),
    ("manager_case_events", "manager_case_assignment_hold"),
)

# 보류 표에 걸려 무조건 거부로 다시 쓴 트리거 함수 둘은 모두 지웠다.
# `validate_round_decision_handoff`는 판단 원장 표와 함께 0291이(`removed_ledger_objects.py`),
# `require_manager_work_evidence_source`는 업무 근거 표와 함께 0292가
# (`removed_work_evidence_objects.py`) 지웠다.

#: 지우는 함수 31개의 이름. overload는 없다(카탈로그 질의로 확인했다).
REMOVED_FUNCTIONS: tuple[str, ...] = (
    "adopt_manager_intent_candidate",
    "append_manager_responsibility_round",
    "finish_intent_family_terminal",
    "finish_manager_reassign_apply",
    "guard_intent_family_terminal",
    "guard_manager_case_reassign_hold",
    "guard_manager_reassign_head_mutation",
    "link_manager_intent_candidate",
    "manager_recheck_owner",
    "manager_responsibility_round_handoff_metadata",
    "manager_responsibility_round_owner",
    "manager_round_child_owner",
    "manager_round_child_source_event_targets",
    "manager_schedule_reply_targets",
    "manager_source_event_targets",
    "prepare_manager_reassign_apply",
    "record_manager_reassign_request",
    "require_atomic_intent_correction_publication",
    "require_atomic_intent_family_candidate",
    "require_atomic_intent_publication",
    "require_current_intent_family_head",
    "require_intent_family_sources",
    "require_intent_publication_integrity",
    "require_intent_revision_binding",
    "require_manager_interpretation_claim",
    "require_manager_message_item_result",
    "require_manager_message_run_request",
    "require_manager_plan_result_claim",
    "require_manager_reassign_atomic_application",
    "require_manager_responsibility_round_case",
    "reserve_manager_intent_correction",
)

#: 남기는 표가 아직 쓰는 공용 함수. 지운 목록에 섞이지 않았는지 시험이 확인한다.
#: `require_accepted_intent_bundle`은 판단 원장 표와 함께 0291이 지웠다.
#: 이름 목록은 `removed_ledger_objects.py`에 있다.
KEPT_SHARED_FUNCTIONS: tuple[str, ...] = (
    "reject_manager_event_mutation",
    "reject_manager_case_audit_mutation",
    "cancel_wakeups_when_case_leaves_monitoring",
    "restrict_manager_case_update",
    "require_wakeup_commitment_binding",
)

#: 코드 센서가 이름을 찾는 범위에서 빼는 파일. 지운 이름을 일부러 적는 파일뿐이다.
NAMING_EXEMPT_FILES: frozenset[str] = frozenset(
    {
        "test/support/removed_stage_objects.py",
        "test/integration/test_legacy_stage_tables_dropped_pg.py",
        "test/harness/test_removed_stage_tables_are_not_named_in_code.py",
    }
)
