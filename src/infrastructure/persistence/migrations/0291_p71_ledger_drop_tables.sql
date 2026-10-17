-- PLAN_70 Phase 8 8.3 후속, 단계 2: 판단 원장 표 4개와 결정 SQL 함수 16개를 지웁니다. 파괴입니다.
-- 앞 단계가 끝난 뒤에만 옵니다: 0290(접수 링크 표의 외래 키, 접수 트리거를 먼저 뗍니다).
-- 표와 함께 인덱스, RLS 정책, GRANT, 자기 트리거, CHECK가 사라집니다. CASCADE를 쓰지 않으므로 예상하지 못한
-- 의존 객체(뷰, 다른 표의 외래 키, 함수 시그니처의 행 타입)가 남아 있으면 DROP이 거부합니다.
--
-- 되돌릴 수 없습니다. 복구는 이 migration 전에 뜬 `pg_dump`뿐입니다.
--
-- 지우는 표 4개: agent_action_decisions, agent_action_heads, agent_decision_selections,
-- manager_decision_signing_keys. 지우지 않는 보류 표 1개: agent_manager_work_evidence (운영 코드가 아직 읽습니다).
--
-- 행 검사 정책.
-- - 판단 원장 3개(decisions, heads, selections)에 행이 하나라도 있으면 아무것도 지우기 전에 ERRCODE 55000으로
--   거부합니다(0275, 0279와 같은 규칙). 거버넌스 문서(governance/manager_data.py 머리말)가 판단 원장의 삭제를
--   '보존 기간 결정이 필요하고 데이터 소유자와 법무가 내리는 결정'으로 적고 있기 때문입니다. 사용자가 받아들인
--   것은 접수 행의 결정 참조 소멸이지 원장 행의 폐기가 아닙니다.
--   운영자는 세 표를 `pg_dump`로 보존한 뒤 `TRUNCATE agent_action_decisions, agent_action_heads,
--   agent_decision_selections;`로 함께 비우고 다시 적용합니다. 0290이 접수 링크 표의 외래 키를 이미 끊었으므로
--   옛 접수 행은 지워지지 않고 결정 참조가 끊긴 채 남습니다. 불변 트리거는 TRUNCATE에 발화하지 않습니다.
-- - `manager_decision_signing_keys`는 행이 있어도 거부하지 않습니다. 이 표는 반환과 파기 어디에도 담지 않는 처리
--   장치(governance `_MECHANISM`)이고 키는 판단 원장 행의 증명을 검증하는 데만 쓰입니다. 위 검사가 원장이 비어
--   있음을 확인하므로 키는 쓸 곳이 없습니다. 시연 시드가 개발 DB마다 합성 키 1행을 넣어 두었습니다.
--
-- 함수 16개는 판단 원장 표를 읽거나, 그 표의 트리거였거나, 지울 함수를 부르던 것입니다.
--   쓰기 5      : append_accepted_manager_intent, append_accepted_manager_responsibility,
--                 append_manager_decision, append_manager_intent_command(지울 증명 함수를 호출하므로 같이),
--                 select_manager_decision
--   증명 2      : require_manager_decision_proof, manager_decision_envelope(증명 함수만 부름)
--   트리거 함수 9: fence_manager_decision_head, fence_manager_decision_key_change,
--                 require_manager_head_selection, require_accepted_intent_bundle(0290이 트리거를 뗐습니다),
--                 validate_accepted_decision_handoff, validate_manager_business_capability_binding,
--                 validate_manager_decision_binding, validate_responsibility_decision_handoff,
--                 validate_round_decision_handoff(0276이 무조건 거부로 바꿨던 함수)
-- 위 목록의 Python 호출처는 grep으로 0건임을 확인했습니다. 트리거는 표와 함께 사라지므로 표를 먼저 지운 뒤
-- 함수를 지웁니다. 남기는 함수(`reject_manager_event_mutation` 등 공용, `require_autonomous_accepted_bundle`,
-- `require_manager_work_evidence_source`)는 건드리지 않습니다.
--
-- 같은 줄에 적는 `DROP TABLE a, b;` 형태는 센서(`test_governance_manager_scope.py`의 `_DROP` 정규식)가
-- 읽습니다. 한 문장은 한 줄에 둡니다.

SET LOCAL lock_timeout = '5s';

-- 행 검사의 count(*)는 ACCESS SHARE만 잡습니다. 검사 뒤 DROP 전에 다른 세션이 원장 행을 커밋하면 그 행이
-- 검사 없이 사라지므로, 검사 전에 세 원장 표를 트랜잭션 끝까지 배타 잠금합니다(보안 검토 2026-10-12).
LOCK TABLE agent_action_decisions, agent_action_heads, agent_decision_selections IN ACCESS EXCLUSIVE MODE;

-- 행 검사. FORCE ROW LEVEL SECURITY는 BYPASSRLS가 없는 역할에게 오류 없이 0행을 보여 주므로 row_security를
-- 끕니다. 그런 역할은 거짓 0 대신 오류를 받습니다. superuser와 BYPASSRLS 역할은 영향이 없습니다.
DO $$
DECLARE
  target_table text;
  row_total bigint;
BEGIN
  PERFORM set_config('row_security', 'off', true);
  FOREACH target_table IN ARRAY ARRAY[
    'agent_action_decisions', 'agent_action_heads', 'agent_decision_selections'
  ] LOOP
    EXECUTE format('SELECT count(*) FROM public.%I', target_table) INTO row_total;
    IF row_total > 0 THEN
      RAISE EXCEPTION 'refusing to drop public.%: % row(s) present; preserve the decision ledger (pg_dump) and TRUNCATE agent_action_decisions, agent_action_heads, agent_decision_selections together before applying 0291',
        target_table, row_total
        USING ERRCODE = '55000';
    END IF;
  END LOOP;
END
$$;

-- 표 4개. 서로 외래 키로 얽힌 세 표는 한 문장으로 지웁니다(heads, selections가 decisions를 가리킵니다).
DROP TABLE agent_action_heads, agent_decision_selections, agent_action_decisions;
DROP TABLE manager_decision_signing_keys;

-- 함수 16개. 시그니처는 전용 DB의 pg_proc에서 읽었고 overload는 없습니다.
DROP FUNCTION app.append_accepted_manager_intent(jsonb, text);
DROP FUNCTION app.append_accepted_manager_responsibility(jsonb, text);
DROP FUNCTION app.append_manager_decision(jsonb, text);
DROP FUNCTION app.append_manager_intent_command(jsonb, text);
DROP FUNCTION app.fence_manager_decision_head();
DROP FUNCTION app.fence_manager_decision_key_change();
DROP FUNCTION app.manager_decision_envelope(text, jsonb);
DROP FUNCTION app.require_accepted_intent_bundle();
DROP FUNCTION app.require_manager_decision_proof(text, jsonb, text);
DROP FUNCTION app.require_manager_head_selection();
DROP FUNCTION app.select_manager_decision(jsonb, text);
DROP FUNCTION app.validate_accepted_decision_handoff();
DROP FUNCTION app.validate_manager_business_capability_binding();
DROP FUNCTION app.validate_manager_decision_binding();
DROP FUNCTION app.validate_responsibility_decision_handoff();
DROP FUNCTION app.validate_round_decision_handoff();
