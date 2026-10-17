-- PLAN_70 Phase 8 묶음 D, 8.3 단계 D1: 옛 단계 표 17개를 읽는 트리거를 먼저 지웁니다.
-- 근거   : docs/release/plan70/phase8-manifests/p8-db-dependency-review-20261009.md, P71-C09 제거 manifest 4절,
--          그리고 4.6절 카탈로그 질의를 전용 DB에서 실행한 결과(묶음 D 보고서)
-- 사용자 결정(2026-10-10): 지금 지울 수 있는 17개 표를 먼저 지우고, 나머지 6개 표는 대체 경로가 생긴 뒤 지웁니다.
--
-- 0275~0279는 한 묶음이고 순서가 계약입니다.
--   0275 트리거(이 파일)  ->  0276 살아남는 함수 본문 재정의  ->  0277 옛 함수  ->  0278 외래 키  ->  0279 표
-- 표를 먼저 지우면 plpgsql 본문은 실행할 때 해석되므로 DROP은 성공하고, 남는 표에 걸린 트리거가 처음
-- 발화하는 순간 `relation does not exist`로 실패합니다. 이 트리거 중 `agent_intent_drafts`,
-- `agent_accepted_intent_snapshots`, `agent_intent_dismissals`, `manager_cases`의 것은 조건 없이 발화하므로
-- native 자율 초안, 접수, 기각, Case 담당 변경이 모두 멈춥니다. 그래서 이 파일이 가장 먼저 옵니다.
--
-- 되돌릴 수 없습니다(forward-only). 이미 적용된 migration 파일은 고치지 않습니다. 예방 장치는 둘입니다.
-- 1) 옛 단계 표 중 하나라도 행이 있으면 아무것도 지우기 전에 이 파일이 거부합니다. 행을 조용히 버리지
--    않습니다(0177, 0178과 같은 규칙). 운영자는 `pg_dump`로 17개 표를 보존한 뒤 비우고 다시 적용합니다.
-- 2) CASCADE와 IF EXISTS를 쓰지 않습니다. 예상하지 못한 의존 객체나 틀린 이름은 조용히 사라지지 않고 이
--    migration을 멈춥니다.
--
-- 이 파일이 지우지 않는 것: `manager_case_cancels_monitoring_wakeup`(중지, 인계가 active 약속을 닫는 유일한
-- DB 장치, D-05), `restrict_manager_case_update`, `wakeup_commitment_binding`(0276이 본문만 고칩니다),
-- `accepted_*_bundle` 계열(보류 표 5개의 결정 원장만 읽습니다), 공용 불변 트리거 `reject_manager_event_mutation`,
-- `reject_manager_case_audit_mutation`.

SET LOCAL lock_timeout = '5s';

-- 행 검사. FORCE ROW LEVEL SECURITY는 BYPASSRLS가 없는 역할에게 오류 없이 0행을 보여 주므로
-- row_security를 끕니다. 그런 역할은 거짓 0 대신 오류를 받습니다. superuser와 BYPASSRLS 역할은 영향이 없습니다.
DO $$
DECLARE
  target_table text;
  row_total bigint;
BEGIN
  PERFORM set_config('row_security', 'off', true);
  FOREACH target_table IN ARRAY ARRAY[
    'agent_manager_message_run_requests', 'agent_manager_message_item_results',
    'agent_message_interpretations', 'agent_manager_plan_results',
    'agent_intent_publications', 'agent_intent_publication_items',
    'agent_intent_families', 'agent_intent_correction_reservations',
    'agent_intent_family_candidates', 'agent_intent_family_adoptions',
    'agent_accepted_intent_family_provenance', 'agent_manager_recheck_results',
    'agent_manager_reassessment_results', 'agent_responsibility_rounds',
    'manager_reassign_heads', 'manager_reassign_requests', 'manager_reassign_audit'
  ] LOOP
    EXECUTE format('SELECT count(*) FROM public.%I', target_table) INTO row_total;
    IF row_total > 0 THEN
      RAISE EXCEPTION 'refusing to drop public.%: % row(s) present; preserve the 17 legacy stage tables (pg_dump) and empty them before applying 0275..0279',
        target_table, row_total
        USING ERRCODE = '55000';
    END IF;
  END LOOP;
END
$$;

-- 남기는 표에 걸린 트리거 11개. 지운 표나 옛 함수를 읽습니다.
-- 정정 계보(family) 계열: 조건 없이 발화합니다.
DROP TRIGGER atomic_intent_family_candidate ON agent_intent_drafts;
DROP TRIGGER accepted_intent_family_current ON agent_accepted_intent_snapshots;
DROP TRIGGER accepted_intent_family_terminal ON agent_accepted_intent_snapshots;
DROP TRIGGER accepted_responsibility_family_current ON agent_accepted_responsibility_snapshots;
DROP TRIGGER dismissed_intent_family_current ON agent_intent_dismissals;
DROP TRIGGER dismissed_intent_family_terminal ON agent_intent_dismissals;
-- 옛 게시와 해석 계열: producer_run_id가 비어 있는 옛 행에서만 발화합니다.
DROP TRIGGER atomic_intent_publication ON agent_intent_drafts;
DROP TRIGGER intent_revision_binding ON agent_intent_revisions;
-- 재할당과 반복 책임 회차 계열: Case 담당 변경, 'case.assigned' 사건, 옛 책임 Case 생성에서 발화합니다.
DROP TRIGGER manager_case_reassign_hold ON manager_cases;
DROP TRIGGER responsibility_round_case ON manager_cases;
DROP TRIGGER manager_case_assignment_hold ON manager_case_events;

-- 지울 표 쪽에 걸린 트리거 10개. 표와 함께 사라지지만, 0277이 이 트리거의 함수를 표보다 먼저 지우려면
-- 트리거를 먼저 떼어야 합니다(트리거가 쓰는 함수는 DROP FUNCTION이 거부합니다).
-- 공용 불변 트리거(`reject_manager_event_mutation`, `reject_manager_case_audit_mutation`)는 함수가 남으므로
-- 표와 함께 사라지게 둡니다.
DROP TRIGGER intent_publication_item_integrity ON agent_intent_publication_items;
DROP TRIGGER atomic_intent_correction_publication ON agent_intent_publications;
DROP TRIGGER intent_publication_integrity ON agent_intent_publications;
DROP TRIGGER manager_message_item_source ON agent_manager_message_item_results;
DROP TRIGGER mixed_message_item_publication ON agent_manager_message_item_results;
DROP TRIGGER manager_message_run_request ON agent_manager_message_run_requests;
DROP TRIGGER manager_plan_result_claim ON agent_manager_plan_results;
DROP TRIGGER manager_interpretation_claim ON agent_message_interpretations;
DROP TRIGGER manager_reassign_application_atomic ON manager_reassign_heads;
DROP TRIGGER manager_reassign_head_closed_writer ON manager_reassign_heads;
