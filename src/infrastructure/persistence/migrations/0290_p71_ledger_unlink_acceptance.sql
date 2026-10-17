-- PLAN_70 Phase 8 8.3 후속, 단계 1: 판단 원장 표를 지우기 전에 접수 쪽에서 원장을 떼어 냅니다. 비파괴입니다.
-- 근거   : docs/release/plan71/stream-reports/stream-p8d-20261011.md의 '보류 5개 표를 지금 누가 읽고 쓰는가',
--          그리고 같은 DB의 카탈로그 질의(pg_constraint, pg_trigger, pg_proc, pg_policies)
-- 사용자 결정(2026-10-12): 보류한 표를 지웁니다. 접수 링크 표 2개의 `decision_id` 외래 키와 옛 접수 행의
--          결정 참조가 사라지는 것을 받아들입니다. (`agent_manager_work_evidence`는 이번에 지우지 않습니다.
--          운영 코드가 아직 읽기 때문입니다. 보고서 '설계 결정 1'.)
--
-- 0290~0291은 한 묶음이고 순서가 계약입니다.
--   0290 접수 쪽 분리(이 파일, 행 검사 없음)  ->  0291 행 검사, 표 4개와 함수 16개 삭제
-- 표를 먼저 지우려 하면 접수 링크 표의 외래 키가 DROP TABLE을 거부합니다(CASCADE를 쓰면 링크 행이 함께
-- 사라지므로 쓰지 않습니다). 그래서 이 파일이 먼저 옵니다.
--
-- 이 파일에 행 검사를 두지 않는 이유: 옛 결정 행이 있는 DB의 운영자는 0291이 거부했을 때 결정 원장을
-- `pg_dump`로 보존하고 비워야 합니다. 그때 접수 링크 표의 외래 키가 남아 있으면 TRUNCATE가 링크 표까지
-- 함께 비우자고 요구합니다. 이 파일이 외래 키를 먼저 끊어 두어야 옛 접수 행을 지키면서 원장만 비울 수
-- 있습니다. 이 파일은 표와 행을 하나도 지우지 않습니다.
--
-- 이 파일이 하는 일 세 가지.
-- 1. 접수 링크 표 2개가 판단 표를 가리키는 외래 키를 끊습니다. `decision_id` 컬럼은 남깁니다.
--    - `agent_accepted_intent_links.decision_id`: native INSERT(autonomous_manager_intents.py)가 NULL을
--      명시해 쓰고, 트리거 함수 `require_autonomous_accepted_bundle`과 CHECK `autonomous_link_provenance`가
--      읽습니다. 옛 행은 이 값이 NOT NULL이고 `producer_run_id`가 NULL이라 NULL로 바꾸면 그 CHECK를 어기며,
--      불변 트리거가 행 변경도 막습니다. 따라서 컬럼 삭제와 NULL 치환 모두 안 됩니다.
--    - `agent_accepted_responsibility_links.decision_id`: NOT NULL이고 쓰는 코드가 없습니다.
-- 2. 외래 키와 접수 트리거가 지키던 불변식을 NOT VALID CHECK로 옮깁니다. 앱 역할은 링크 표에 INSERT 권한이
--    있고 정책은 스냅샷 존재만 보므로, 외래 키와 트리거가 사라지면 옛 모양의 링크 행이 검증 없이 들어올 수
--    있습니다. NOT VALID는 새 행에만 적용되어, 옛 행(결정 참조가 있는 접수 행)이 있는 DB에도 적용됩니다.
--    접수 명령 표, 접수 스냅샷 표, 책임 스냅샷 표는 이미 RLS 정책(`producer_run_id IS NOT NULL`,
--    `producer_kind = 'agent'`, 앱 역할은 SELECT만)이 옛 모양의 INSERT를 막으므로 더하지 않습니다.
-- 3. 접수 트리거 5개를 지웁니다. 모두 `require_accepted_intent_bundle`을 쓰고, 이 함수는 판단 표 3개를
--    필수로 조인합니다. 세 개는 WHEN 조건(`producer_run_id IS NULL`, `producer_kind = 'legacy'`)으로 native
--    행을 이미 건너뛰었고, 책임 쪽 둘은 쓰는 코드가 없습니다. native 접수 트리거
--    (`autonomous_accepted_*`)는 그대로 둡니다. 함수 본문은 0291이 지웁니다.
--
-- 되돌릴 수 없습니다(forward-only). 이미 적용된 migration 파일은 고치지 않습니다. CASCADE와 IF EXISTS를
-- 쓰지 않으므로 예상하지 못한 의존 객체나 틀린 이름은 조용히 사라지지 않고 이 migration을 멈춥니다.

SET LOCAL lock_timeout = '5s';

-- 1. 외래 키 2개 (제약 이름은 전용 DB의 pg_constraint에서 읽었습니다).
ALTER TABLE agent_accepted_intent_links
  DROP CONSTRAINT agent_accepted_intent_links_tenant_id_decision_id_fkey;
ALTER TABLE agent_accepted_responsibility_links
  DROP CONSTRAINT agent_accepted_responsibility_links_tenant_id_decision_id_fkey;

-- 2. 불변식 이전. NOT VALID라 기존 행은 검사하지 않고, 새 행과 변경된 행만 검사합니다.
ALTER TABLE agent_accepted_intent_links
  ADD CONSTRAINT native_link_only
  CHECK (decision_id IS NULL AND producer_run_id IS NOT NULL) NOT VALID;
ALTER TABLE agent_accepted_responsibility_links
  ADD CONSTRAINT no_new_legacy_responsibility_links
  CHECK (false) NOT VALID;

-- 3. 접수 트리거 5개.
DROP TRIGGER accepted_command_bundle ON agent_intent_commands;
DROP TRIGGER accepted_snapshot_bundle ON agent_accepted_intent_snapshots;
DROP TRIGGER accepted_link_bundle ON agent_accepted_intent_links;
DROP TRIGGER accepted_responsibility_snapshot_bundle ON agent_accepted_responsibility_snapshots;
DROP TRIGGER accepted_responsibility_link_bundle ON agent_accepted_responsibility_links;
