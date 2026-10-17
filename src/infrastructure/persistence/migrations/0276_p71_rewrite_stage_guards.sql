-- PLAN_70 Phase 8 묶음 D, 8.3 단계 D2: 남기는 표에 걸린 트리거 함수 3개의 본문을 지운 표에서 떼어 냅니다.
-- 0275(트리거)와 0277(옛 함수) 사이에 오며, 이미 적용된 파일은 고치지 않고 CREATE OR REPLACE로 새 정의를 둡니다.
-- 시그니처, 언어, search_path, 권한(ACL)은 그대로입니다. 본문만 바뀝니다.
--
-- 1. app.require_wakeup_commitment_binding (0186의 최종 정의)
--    `agent_wakeup_commitments`의 native 약속(case_agent_followup, case_monitoring_recheck, native 반복 책임
--    회차)에도 걸린 트리거입니다. 옛 반복 책임 약속 분기(`subject_kind = 'responsibility'`이면서 native 부모가
--    없는 경우)가 `agent_responsibility_rounds`를 읽었으므로 그 분기를 없애고, 같은 SQLSTATE(42501)로 거부하는
--    짧은 검사 하나로 바꿉니다. 거부 문구는 '네이티브 부모가 필요하다'로 바꿨습니다.
--    다른 목적의 대상, 상태, 시간 검사와 native 분기는 한 글자도 바꾸지 않았습니다.
--
-- 2. app.validate_round_decision_handoff, app.require_manager_work_evidence_source
--    보류 표(`agent_action_decisions`, `agent_manager_work_evidence`)에 걸린 트리거입니다. 각각 지울
--    `agent_responsibility_rounds`, `agent_message_interpretations`를 읽었습니다. 그 표가 사라지면 두 트리거가
--    검증하던 행은 만들 수 없습니다. 트리거를 지우지 않고 무조건 거부로 바꾸는 이유는 두 가지입니다.
--    (1) 보류 표가 아직 남아 있으므로 옛 방식의 행이 검증 없이 들어올 수 없어야 합니다.
--    (2) 외래 키(`round_decision_fk` 등)가 0278에서 사라지므로, 이 트리거가 마지막 DB 수준 거부입니다.
--    보류 표를 지울 때 트리거와 함수도 함께 지웁니다. 본문에 SELECT를 두지 않아 지운 표를 가리키지 않습니다.

SET LOCAL lock_timeout = '5s';

CREATE OR REPLACE FUNCTION app.require_wakeup_commitment_binding()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'app', 'pg_temp'
AS $function$
BEGIN
  IF NEW.status<>'active' OR NEW.version<>1 OR NEW.closed_at IS NOT NULL THEN
    RAISE EXCEPTION 'a wakeup commitment starts active at version 1' USING ERRCODE='42501';
  END IF;
  IF NEW.purpose='case_agent_followup' THEN
    IF NEW.subject_kind<>'manager_case' OR NEW.recurrence_seconds IS NOT NULL
      OR NOT EXISTS(SELECT 1 FROM manager_cases c
          JOIN agent_accepted_intent_snapshots s ON s.tenant_id=c.tenant_id AND s.case_id=c.case_id
          JOIN agent_accepted_intent_links l ON l.tenant_id=s.tenant_id AND l.snapshot_id=s.snapshot_id
          JOIN agent_intent_commands k ON k.tenant_id=l.tenant_id AND k.command_receipt_id=l.command_receipt_id
        WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.subject_id AND c.store_id=NEW.store_id
          AND c.owner_kind='agent' AND c.lifecycle='monitoring' AND c.next_check_at=NEW.due_at
          AND s.producer_kind='agent' AND s.expires_at>clock_timestamp() AND s.expires_at>NEW.due_at
          AND s.accepted_by::text=NEW.created_by AND s.accepted_by::text=app.current_actor_id()
          AND k.actor_id=s.accepted_by
          AND ((NEW.source_ref='manager-agent-accepted-check:'||s.snapshot_id::text
             AND s.payload->'reviewed_payload'->'tool_arguments'->'autonomous_declaration'->>'kind'='check'
             AND (s.payload->'reviewed_payload'->>'due_at')::timestamptz=NEW.due_at)
            OR EXISTS(SELECT 1 FROM agent_manager_case_tool_receipts t
              WHERE t.tenant_id=NEW.tenant_id AND t.case_id=NEW.subject_id
                AND t.action='schedule_check' AND t.after_version=c.version
                AND NEW.source_ref='manager-agent-tool:'||t.receipt_id::text)))
      OR (NEW.supersedes_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM agent_wakeup_commitments p
        WHERE p.tenant_id=NEW.tenant_id AND p.commitment_id=NEW.supersedes_id
          AND p.subject_id=NEW.subject_id AND p.purpose=NEW.purpose AND p.status='superseded')) THEN
      RAISE EXCEPTION 'agent followup requires exact accepted work and committed scheduling authority'
        USING ERRCODE='42501';
    END IF;
    RETURN NEW;
  END IF;
  
  IF NEW.purpose='responsibility_round' AND NEW.subject_kind='responsibility' AND EXISTS(
      SELECT 1 FROM agent_manager_native_responsibilities n
      WHERE n.tenant_id=NEW.tenant_id AND n.responsibility_id=NEW.subject_id) THEN
    IF NOT EXISTS(SELECT 1 FROM agent_manager_native_responsibilities n
      WHERE n.tenant_id=NEW.tenant_id AND n.responsibility_id=NEW.subject_id
        AND n.store_id=NEW.store_id AND n.state='active' AND n.expires_at>clock_timestamp()
        AND n.accepted_by::text=NEW.created_by AND n.accepted_by::text=app.current_actor_id()
        AND NEW.recurrence_seconds=n.recurrence_seconds
        AND NEW.due_at>=n.starts_at AND NEW.due_at<n.ends_at
        AND ((NEW.supersedes_id IS NULL AND NEW.source_ref
              ='native-responsibility-round:'||n.snapshot_id::text||':e'||n.stop_epoch::text||':first')
          OR (NEW.supersedes_id IS NOT NULL AND EXISTS(
            SELECT 1 FROM agent_manager_native_rounds o
              JOIN agent_wakeup_commitments p ON p.tenant_id=o.tenant_id
                AND p.commitment_id=o.commitment_id
            WHERE o.tenant_id=n.tenant_id AND o.responsibility_id=n.responsibility_id
              AND o.stop_epoch=n.stop_epoch AND o.commitment_id=NEW.supersedes_id
              AND o.next_commitment_id=NEW.commitment_id
              AND p.subject_kind='responsibility' AND p.subject_id=NEW.subject_id
              AND p.purpose='responsibility_round' AND p.status='superseded'
              AND NEW.due_at=o.slot_at+make_interval(secs=>n.recurrence_seconds)
              AND NEW.source_ref='native-responsibility-round:'||n.snapshot_id::text||':e'
                ||n.stop_epoch::text||':r'||(o.ordinal+1)::text)))) THEN
      RAISE EXCEPTION 'native responsibility promise requires its active parent and exact schedule'
        USING ERRCODE='42501';
    END IF;
    RETURN NEW;
  END IF;
  -- 0276: 옛 반복 책임 약속 분기를 대신하는 거부. native 부모가 없는 responsibility 약속은 만들 수 없습니다.
  IF NEW.subject_kind='responsibility' THEN
    RAISE EXCEPTION 'a responsibility round promise requires its active native parent' USING ERRCODE='42501';
  END IF;
  IF NEW.subject_kind<>'manager_case' OR NEW.purpose='responsibility_round' THEN
    RAISE EXCEPTION 'wakeup subject and purpose differ' USING ERRCODE='42501';
  END IF;
  IF NEW.purpose='case_monitoring_recheck' AND NOT EXISTS(SELECT 1 FROM manager_cases c
      WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.subject_id
        AND c.store_id IS NOT DISTINCT FROM NEW.store_id
        AND c.lifecycle='monitoring' AND c.next_check_at=NEW.due_at) THEN
    RAISE EXCEPTION 'case monitoring wakeup must match the monitoring case next check'
      USING ERRCODE='42501';
  END IF;
  IF NEW.purpose='case_reassessment' AND NOT EXISTS(SELECT 1 FROM manager_cases c
      WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.subject_id
        AND c.store_id IS NOT DISTINCT FROM NEW.store_id
        AND c.lifecycle='monitoring') THEN
    RAISE EXCEPTION 'a case reassessment needs a monitoring case' USING ERRCODE='42501';
  END IF;
  IF NEW.supersedes_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM agent_wakeup_commitments p
      WHERE p.tenant_id=NEW.tenant_id AND p.commitment_id=NEW.supersedes_id
        AND p.subject_kind=NEW.subject_kind AND p.subject_id=NEW.subject_id
        AND p.purpose=NEW.purpose AND p.store_id IS NOT DISTINCT FROM NEW.store_id
        AND p.status='superseded') THEN
    RAISE EXCEPTION 'a successor must name its own superseded predecessor' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION app.validate_round_decision_handoff()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'app', 'pg_temp'
AS $function$
BEGIN
  RAISE EXCEPTION 'a round handoff decision is refused because the legacy responsibility rounds were removed'
    USING ERRCODE='23503';
END $function$;

CREATE OR REPLACE FUNCTION app.require_manager_work_evidence_source()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'app'
AS $function$
BEGIN
  RAISE EXCEPTION 'work evidence has no writer: the legacy classification path was removed'
    USING ERRCODE='23503';
END $function$;
