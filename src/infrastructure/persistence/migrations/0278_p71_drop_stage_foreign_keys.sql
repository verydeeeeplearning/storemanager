-- PLAN_70 Phase 8 묶음 D, 8.3 단계 D4: 남기는 표에서 지울 표를 가리키는 외래 키 2개를 지웁니다.
-- 4.6절 질의 3(지울 표를 가리키는 모든 외래 키)을 전용 DB에서 실행한 결과, 참조하는 쪽이 지울 17개 표
-- 밖에 있는 외래 키는 아래 2개뿐이었습니다. 나머지 9개는 참조하는 쪽도 지울 표라서 0279에서 함께 사라집니다.
--
-- 1. agent_action_decisions.round_decision_fk -> agent_responsibility_rounds
--    결정 원장(보류 표)이 책임 회차를 가리키는 외래 키입니다. 생성 열 `round_handoff_ref`는 남습니다.
--    이 열에 값이 있는 새 결정은 0276이 다시 쓴 트리거 `round_decision_handoff`가 거부합니다.
-- 2. agent_manager_work_evidence -> agent_message_interpretations
--    업무 근거(보류 표)가 해석을 가리키는 외래 키입니다. 업무 근거의 새 행은 0276이 다시 쓴 트리거
--    `manager_work_evidence_source`가 거부합니다. 옛 행이 있는 DB에서는 이 표의 행 자체는 남고(보류), 해석에
--    대한 참조만 사라집니다.
--
-- 제약 이름은 전용 DB의 pg_constraint에서 읽었습니다. 틀린 이름은 IF EXISTS 없이 이 migration을 멈춥니다.

SET LOCAL lock_timeout = '5s';

ALTER TABLE agent_action_decisions DROP CONSTRAINT round_decision_fk;
ALTER TABLE agent_manager_work_evidence
  DROP CONSTRAINT agent_manager_work_evidence_tenant_id_message_id_claim_gen_fkey;
