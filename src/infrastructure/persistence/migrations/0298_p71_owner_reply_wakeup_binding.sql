-- Adds exact retained owner reply authority while preserving every existing wakeup guard.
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
                AND NEW.source_ref='manager-agent-tool:'||t.receipt_id::text)
            OR EXISTS(SELECT 1 FROM agent_manager_question_replies q
              WHERE q.tenant_id=NEW.tenant_id AND q.case_id=NEW.subject_id AND q.store_id=NEW.store_id
                AND q.owner_actor_id=s.accepted_by AND q.owner_role=app.current_actor_role()
                AND q.case_version=c.version AND q.next_check_at=NEW.due_at AND q.created_at=NEW.created_at
                AND q.expires_at>NEW.due_at AND NEW.source_ref='manager-owner-reply:'||q.reply_id::text
                AND c.evidence_refs @> ARRAY[NEW.source_ref])))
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
