-- PLAN_70 Phase 8 묶음 D, 8.3 단계 D5: 옛 단계 표 17개를 지웁니다 (자식에서 부모 순서).
-- 앞 단계가 끝난 뒤에만 옵니다: 0275 트리거, 0276 본문 재정의, 0277 함수, 0278 외래 키.
-- 표와 함께 인덱스, RLS 정책, GRANT, 자기 트리거, CHECK, 소유 시퀀스가 사라집니다. CASCADE를 쓰지 않으므로
-- 예상하지 못한 의존 객체(뷰, 다른 표의 외래 키, 함수의 행 타입 의존)가 남아 있으면 DROP이 거부합니다.
--
-- 되돌릴 수 없습니다. 복구는 이 migration 전에 뜬 `pg_dump`뿐입니다. 이 파일도 지우기 직전에 17개 표가 모두
-- 비어 있는지 한 번 더 확인합니다(0275와 같은 검사). 0275~0278 사이에 옛 단계 행이 생겼다면 거부합니다.
--
-- 지우지 않는 보류 표 5개: agent_manager_work_evidence, agent_action_decisions, agent_action_heads,
-- agent_decision_selections, manager_decision_signing_keys. 옛 Decision 원장과 업무 근거이며, 이 표를 읽고 쓰는
-- 대체 경로가 정해진 뒤에 지웁니다. `agent_wakeup_claims`는 native 예약이 쓰는 공유 표이므로 제거 목록에서 뺐습니다.
--
-- 같은 줄에 적는 `DROP TABLE a, b;` 형태는 센서(`test_governance_manager_scope.py`의 `_DROP` 정규식)가
-- 읽습니다. 한 문장은 한 줄에 둡니다.

SET LOCAL lock_timeout = '5s';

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
      RAISE EXCEPTION 'refusing to drop public.%: % row(s) present; preserve the 17 legacy stage tables (pg_dump) and empty them before applying 0279',
        target_table, row_total
        USING ERRCODE = '55000';
    END IF;
  END LOOP;
END
$$;

-- 1. 메시지 단계: 항목 결과 -> 해석, 실행 요청, 계획 결과
DROP TABLE agent_manager_message_item_results;
DROP TABLE agent_manager_plan_results, agent_manager_message_run_requests;
DROP TABLE agent_message_interpretations;
-- 2. 정정 계보: 서로 외래 키로 얽혀 있어 한 문장으로 지웁니다. 그다음 접수 출처 연결.
DROP TABLE agent_intent_family_adoptions, agent_intent_family_candidates, agent_intent_correction_reservations, agent_intent_families;
DROP TABLE agent_accepted_intent_family_provenance;
-- 3. 게시: 항목 -> 게시
DROP TABLE agent_intent_publication_items;
DROP TABLE agent_intent_publications;
-- 4. 재확인과 재평가 결과, 반복 책임 회차
DROP TABLE agent_manager_recheck_results, agent_manager_reassessment_results;
DROP TABLE agent_responsibility_rounds;
-- 5. 담당 재할당: 감사와 요청 -> head
DROP TABLE manager_reassign_audit, manager_reassign_requests;
DROP TABLE manager_reassign_heads;
