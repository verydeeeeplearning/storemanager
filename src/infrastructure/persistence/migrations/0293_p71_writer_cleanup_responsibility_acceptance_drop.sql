-- PLAN_70 Phase 8 8.3 후속, 보안 검토 결함 3: 판단 원장을 지운 뒤 남은 `manager_decision_writer` 권한과 쓰는 코드가 없어진
-- 책임 접수 표 2개를 정리합니다. 파괴입니다. 앞 단계: 0290~0292.
--
-- 되돌릴 수 없습니다. 복구는 이 migration 전에 뜬 `pg_dump`뿐입니다.
--
-- 1. 지우는 것
--   - 책임 접수 표 2개: agent_accepted_responsibility_links, agent_accepted_responsibility_snapshots.
--     쓰는 코드는 0291이 쓰기 함수 `append_accepted_manager_responsibility`를 지울 때 사라졌고, 0290이 링크 표에
--     CHECK(false)를 걸어 새 행도 막았습니다. 읽는 운영 코드는 거버넌스 분류와 반환 원천뿐입니다(같은 변경에서
--     함께 지웠습니다). SQL 쪽 읽기는 지우는 조회 함수 2개와, 아래 3의 트리거 함수 한 분기뿐입니다.
--   - writer 소유 조회 함수 5개: manager_acceptance_owner_lookup, manager_responsibility_acceptance_lookup,
--     manager_current_source_basis, manager_intent_handoff_metadata, manager_responsibility_handoff_metadata.
--     Python, SQL, 스크립트, 웹, 시험 어디에도 호출처가 없고(2026-10-12 전수 확인), 다른 함수 본문, 정책, 뷰도
--     이 이름을 부르지 않습니다(카탈로그 질의). SELECT 전용 SECURITY DEFINER이고 `search_path`가
--     pg_temp로 끝나지 않아 임시 표가 접수 표를 가릴 수 있었습니다.
--   - writer 전용 RLS 정책 4개(나머지 하나는 지우는 표와 함께 사라집니다): accepted_goal_writer,
--     intent_command_writer, manager_source_basis_writer_read, manager_responsibility_accepted_writer.
--
-- 2. writer 역할은 지우지 않고, 이 데이터베이스 안의 권한만 모두 회수합니다.
--   - 역할은 클러스터 전역 객체이고 `app` 역할의 구성원이라는 사실도 전역 정보입니다. 같은 서버의 다른
--     데이터베이스가 아직 0291 이전 상태라면 writer 소유 함수가 `app`에서 상속한 권한으로 동작하므로, 여기서
--     역할이나 구성원 관계를 지우면 그 데이터베이스가 깨집니다. DROP ROLE은 다른 데이터베이스에 의존이 있으면
--     어차피 거부됩니다.
--   - 이 migration 뒤 writer는 이 데이터베이스에서 객체를 소유하지 않고, 권한 목록에도 정책에도 나오지 않습니다
--     (시험이 pg_shdepend로 확인합니다). 남는 것은 구성원 관계가 주는 `app` 권한 상속뿐이며, 이는 `app`
--     자신이 가진 권한을 넘지 않습니다. 모든 데이터베이스가 이 migration을 적용한 뒤 서버 관리자가
--     `DROP ROLE manager_decision_writer`로 역할을 지울 수 있습니다.
--   - 회수 대상: 접수 명령, 접수 스냅샷 표의 INSERT, 남은 EXECUTE 3개(manager_reassign_value_hash,
--     require_manager_reassign_current, require_intent_family_fence. 이 함수 3개 자체는 호출처가 없는 잔재이지만
--     이번 범위 밖이라 지우지 않습니다), public과 app 스키마의 USAGE(`app` 구성원 관계가 같은 권한을 줍니다).
--
-- 3. 책임 부모 표(agent_responsibilities)의 정리.
--   - 외래 키 accepted_responsibility_snapshot_fk를 끊습니다. `accepted_snapshot_id` 컬럼은 payload의
--     acceptance_ref에서 생성되는 컬럼이고 CHECK 3개가 읽으므로 남깁니다.
--   - 트리거 함수 require_responsibility_command_audit는 `accepted_snapshot_id`가 있는 행에서 지우는 스냅샷
--     표를 읽었습니다. 그 분기를 명시적 거부(23503)로 바꾸고, search_path 끝에 pg_temp를 더합니다(0276 규약,
--     임시 스키마가 감사 표를 가리지 못하게 합니다). 나머지 분기는 그대로입니다. 스냅샷 없이는
--     어느 쪽도 통과할 수 없던 분기이므로 동작 변화는 없고, 표가 없을 때의 실패가 `relation does not exist`가
--     아니라 이유가 적힌 거부가 됩니다.
--
-- 행 검사 정책. 두 표는 반환 원천이고 거버넌스 문서(governance/manager_data.py 머리말)가 삭제를 '보존 기간
-- 결정이 필요하고 데이터 소유자와 법무가 내리는 결정'으로 적고 있습니다. 행이 하나라도 있으면 아무것도 지우기
-- 전에 ERRCODE 55000으로 거부합니다(0291, 0292와 같은 규칙).
--
-- 운영자 경로. 두 표를 `pg_dump`로 보존한 뒤 아래 두 문장을 이 순서로 실행하고 다시 적용합니다.
--   ALTER TABLE agent_responsibilities DROP CONSTRAINT accepted_responsibility_snapshot_fk;
--   TRUNCATE agent_accepted_responsibility_links, agent_accepted_responsibility_snapshots;
-- 외래 키를 먼저 끊으면 TRUNCATE가 두 접수 표만 비우면 됩니다. 지우지 않는 책임 부모 표
-- (agent_responsibilities)와 책임 명령 표(agent_responsibility_commands)는 반환 원천이자 변경 불가 감사
-- 원장이므로 이 경로가 비우지 않습니다(보안 검토 2026-10-12 결함 1). 부모 행의 accepted_snapshot_id는
-- 가리키는 대상 없이 남으며, 그 행은 UPDATE가 갱신 펜스 트리거에 막히고 INSERT는 아래 트리거 함수가 거부하므로
-- 안전합니다. 이 경로를 열려면 이 migration이 이미 끊긴 외래 키를 만나도 멈추지 않아야 합니다.
-- 그래서 외래 키 제거만 카탈로그 존재 검사를 거친 DO 블록으로 감쌌습니다. 아래 'IF EXISTS 금지' 원칙의
-- 의도된 예외는 이 한 곳뿐입니다. 존재 여부가 아니라 이름이 틀린 경우의 조용한 통과를 피하려고 `IF EXISTS`
-- 구문 대신 pg_constraint를 직접 조회합니다.
--
-- CASCADE와 IF EXISTS를 쓰지 않으므로(위 한 곳을 뺍니다) 예상하지 못한 의존 객체나 틀린 이름은 조용히
-- 사라지지 않고 이 migration을 멈춥니다. `DROP TABLE a, b;`는 센서(`test_governance_manager_scope.py`의 `_DROP` 정규식)가
-- 읽으므로 한 문장을 한 줄에 둡니다. 함수를 writer가 소유하므로 적용 계정은 writer의 구성원이거나
-- 슈퍼유저여야 합니다(0291과 같은 조건).

SET LOCAL lock_timeout = '5s';

-- 행 검사의 count(*)는 ACCESS SHARE만 잡습니다. 검사 뒤 DROP 전에 다른 세션이 행을 커밋하면 그 행이 검사 없이
-- 사라지므로, 검사 전에 두 표를 트랜잭션 끝까지 배타 잠금합니다(0291, 0292와 같은 규칙).
LOCK TABLE agent_accepted_responsibility_links, agent_accepted_responsibility_snapshots IN ACCESS EXCLUSIVE MODE;

-- 행 검사. FORCE ROW LEVEL SECURITY는 BYPASSRLS가 없는 역할에게 오류 없이 0행을 보여 주므로 row_security를
-- 끕니다. 그런 역할은 거짓 0 대신 오류를 받습니다. superuser와 BYPASSRLS 역할은 영향이 없습니다.
DO $$
DECLARE
  target_table text;
  row_total bigint;
BEGIN
  PERFORM set_config('row_security', 'off', true);
  FOREACH target_table IN ARRAY ARRAY[
    'agent_accepted_responsibility_links', 'agent_accepted_responsibility_snapshots'
  ] LOOP
    EXECUTE format('SELECT count(*) FROM public.%I', target_table) INTO row_total;
    IF row_total > 0 THEN
      RAISE EXCEPTION 'refusing to drop public.%: % row(s) present; preserve agent_accepted_responsibility_links, agent_accepted_responsibility_snapshots (pg_dump), then run ALTER TABLE agent_responsibilities DROP CONSTRAINT accepted_responsibility_snapshot_fk and TRUNCATE agent_accepted_responsibility_links, agent_accepted_responsibility_snapshots before applying 0293; do not truncate agent_responsibilities or agent_responsibility_commands',
        target_table, row_total
        USING ERRCODE = '55000';
    END IF;
  END LOOP;
END
$$;

-- 3. 책임 부모 표가 스냅샷 표를 가리키던 외래 키와, 스냅샷 표를 읽던 트리거 함수 분기.
-- 운영자가 이미 끊었을 수 있으므로 있을 때만 끊습니다(머리말의 예외).
DO $$
BEGIN
  IF (SELECT count(*) FROM pg_constraint
      WHERE conrelid = 'public.agent_responsibilities'::regclass
        AND conname = 'accepted_responsibility_snapshot_fk') > 0 THEN
    ALTER TABLE agent_responsibilities DROP CONSTRAINT accepted_responsibility_snapshot_fk;
  END IF;
END
$$;

CREATE OR REPLACE FUNCTION app.require_responsibility_command_audit() RETURNS trigger
LANGUAGE plpgsql
SET search_path TO 'pg_catalog', 'public', 'app', 'pg_temp'
AS $function$
BEGIN
  IF NEW.accepted_snapshot_id IS NOT NULL THEN
    RAISE EXCEPTION 'accepted responsibility snapshots were removed (0293); an accepted parent row cannot be recorded'
      USING ERRCODE='23503';
  END IF;
  IF TG_OP='INSERT' THEN
    PERFORM app.require_current_manager_policy(
      NEW.tenant_id,NEW.store_id,NEW.policy_id,NEW.policy_version,NEW.policy_hash);
  END IF;
  IF NOT EXISTS(SELECT 1 FROM agent_responsibility_commands c JOIN agent_manager_events e
      ON e.tenant_id=c.tenant_id AND e.event_id=c.event_id
      WHERE c.tenant_id=NEW.tenant_id AND c.responsibility_id=NEW.responsibility_id
        AND c.result_version=NEW.version AND c.snapshot=NEW.payload
        AND c.store_id IS NOT DISTINCT FROM NEW.store_id
        AND c.principal_id=app.current_actor_id()
        AND c.principal_kind=current_setting('app.manager_principal_kind',true)
        AND c.operation=CASE WHEN TG_OP='INSERT' THEN 'create' ELSE 'transition' END
        AND e.store_id IS NOT DISTINCT FROM NEW.store_id
        AND e.aggregate_ref='responsibility:'||NEW.responsibility_id::text
        AND e.aggregate_version=NEW.version
        AND e.payload_ref='responsibility:'||NEW.responsibility_id::text||':v'||NEW.version::text
        AND e.policy_ref='delegation-policy:'||NEW.policy_id::text
        AND e.occurred_at=NEW.updated_at
        AND e.event_type=CASE WHEN NEW.state='PROPOSED' THEN 'responsibility.revised'
                             ELSE 'responsibility.stop_requested' END
        AND e.actor_ref=c.principal_id
        AND e.actor_kind=CASE WHEN c.principal_kind='human' THEN 'product_user'
                             ELSE 'platform_service' END
        AND e.recorded_by=c.principal_id AND e.recorded_by_kind=c.principal_kind) THEN
    RAISE EXCEPTION 'responsibility change requires its atomic command and audit'
      USING ERRCODE='23503';
  END IF;
  RETURN NULL;
END $function$;

-- 1. writer 소유 조회 함수 5개. 시그니처는 전용 DB의 pg_proc에서 읽었고 overload는 없습니다.
DROP FUNCTION app.manager_acceptance_owner_lookup(uuid, uuid, integer);
DROP FUNCTION app.manager_current_source_basis(uuid, uuid, text);
DROP FUNCTION app.manager_intent_handoff_metadata(uuid, uuid, uuid);
DROP FUNCTION app.manager_responsibility_acceptance_lookup(uuid, uuid, integer);
DROP FUNCTION app.manager_responsibility_handoff_metadata(uuid, uuid, uuid);

-- 1. 책임 접수 표 2개. 링크 표가 스냅샷 표를 가리키므로 한 문장으로 지웁니다. 자기 정책, 트리거, 인덱스, 권한이
-- 함께 사라집니다.
DROP TABLE agent_accepted_responsibility_links, agent_accepted_responsibility_snapshots;

-- 2. writer 전용 정책과 권한. 책임 스냅샷 표의 정책 accepted_responsibility_writer는 표와 함께 사라졌습니다.
DROP POLICY accepted_goal_writer ON agent_accepted_intent_snapshots;
DROP POLICY intent_command_writer ON agent_intent_commands;
DROP POLICY manager_source_basis_writer_read ON agent_manager_events;
DROP POLICY manager_responsibility_accepted_writer ON agent_responsibilities;

REVOKE INSERT ON agent_accepted_intent_snapshots, agent_intent_commands FROM manager_decision_writer;
REVOKE EXECUTE ON FUNCTION app.manager_reassign_value_hash(text, uuid) FROM manager_decision_writer;
REVOKE EXECUTE ON FUNCTION app.require_manager_reassign_current(jsonb) FROM manager_decision_writer;
REVOKE EXECUTE ON FUNCTION app.require_intent_family_fence(uuid) FROM manager_decision_writer;
REVOKE USAGE ON SCHEMA public, app FROM manager_decision_writer;
