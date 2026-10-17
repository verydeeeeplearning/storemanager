-- PLAN_70 Phase 8 묶음 D, 8.3 단계 D3: 옛 단계 SQL 함수 31개를 지웁니다.
-- 0275가 이 함수를 쓰는 트리거를 모두 떼었고, 0276이 살아남는 트리거 함수 3개의 본문에서 지울 표와 옛 함수
-- 참조를 없앴습니다. 따라서 어떤 트리거도 아래 함수를 쓰지 않고, 남은 함수 본문도 이 이름을 부르지 않습니다.
-- 의존 객체가 남아 있으면 DROP FUNCTION이 거부하며(CASCADE 없음) 이 migration이 멈춥니다.
--
-- 31개의 구성(최종 정의 기준, 시그니처는 전용 DB의 pg_proc에서 읽었고 overload는 없습니다).
--   재할당 6       : record, prepare, finish, 담당 보류 가드, head 변경 가드, 원자 적용 검사
--   정정 계보 9    : adopt, link, reserve, 후보 원자성, 정정 게시 원자성, 현재 head, 원천 검사, 종결 가드 2
--   게시와 접수 3  : 게시 원자성, 게시 무결성, 개정 결속
--   메시지 단계 4  : 실행 요청, 항목 결과, 계획 결과, 해석 claim
--   회차와 재확인 7: 회차 추가, 회차 Case 검사, 회차 소유자, 회차 인계 메타데이터, 자식 소유자,
--                    재확인 소유자, 자식 원천 사건 대상
--   원천 사건 대상 2: 사건 대상, 일정 회신 대상(둘 다 호출하던 Python 클래스는 이미 지웠습니다)
--
-- 지우지 않는 함수: `reject_manager_event_mutation`(남는 표도 사용합니다), `reject_manager_case_audit_mutation`
-- (`manager_case_events`, `manager_case_links`가 사용), `require_accepted_intent_bundle`(보류 표 5개의 결정
-- 원장만 읽고 접수 트리거 5개가 씁니다), `cancel_wakeups_when_case_leaves_monitoring`(D-05),
-- `restrict_manager_case_update`, 그리고 보류 표와 함께 쓰는 결정 원장 함수들입니다.

SET LOCAL lock_timeout = '5s';

DROP FUNCTION app.adopt_manager_intent_candidate(jsonb, text);
DROP FUNCTION app.append_manager_responsibility_round(jsonb, text);
DROP FUNCTION app.finish_intent_family_terminal();
DROP FUNCTION app.finish_manager_reassign_apply(jsonb, text);
DROP FUNCTION app.guard_intent_family_terminal();
DROP FUNCTION app.guard_manager_case_reassign_hold();
DROP FUNCTION app.guard_manager_reassign_head_mutation();
DROP FUNCTION app.link_manager_intent_candidate(jsonb, text);
DROP FUNCTION app.manager_recheck_owner(uuid, uuid);
DROP FUNCTION app.manager_responsibility_round_handoff_metadata(uuid, uuid);
DROP FUNCTION app.manager_responsibility_round_owner(uuid, uuid);
DROP FUNCTION app.manager_round_child_owner(uuid, uuid);
DROP FUNCTION app.manager_round_child_source_event_targets(uuid, uuid, date);
DROP FUNCTION app.manager_schedule_reply_targets(uuid, uuid, uuid);
DROP FUNCTION app.manager_source_event_targets(uuid, uuid, date);
DROP FUNCTION app.prepare_manager_reassign_apply(jsonb, text);
DROP FUNCTION app.record_manager_reassign_request(jsonb, text);
DROP FUNCTION app.require_atomic_intent_correction_publication();
DROP FUNCTION app.require_atomic_intent_family_candidate();
DROP FUNCTION app.require_atomic_intent_publication();
DROP FUNCTION app.require_current_intent_family_head(uuid, uuid, text);
DROP FUNCTION app.require_intent_family_sources(uuid, uuid, uuid);
DROP FUNCTION app.require_intent_publication_integrity();
DROP FUNCTION app.require_intent_revision_binding();
DROP FUNCTION app.require_manager_interpretation_claim();
DROP FUNCTION app.require_manager_message_item_result();
DROP FUNCTION app.require_manager_message_run_request();
DROP FUNCTION app.require_manager_plan_result_claim();
DROP FUNCTION app.require_manager_reassign_atomic_application();
DROP FUNCTION app.require_manager_responsibility_round_case();
DROP FUNCTION app.reserve_manager_intent_correction(jsonb, text);
