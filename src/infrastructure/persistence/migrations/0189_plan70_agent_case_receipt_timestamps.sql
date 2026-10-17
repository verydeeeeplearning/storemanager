-- Forward-only repair: actual precommit diagnostics proved the Case/event/run
-- match while opened_at differed only in JSON timestamp spelling. Keep stored
-- receipt bytes and every authority/atomicity predicate; compare exact instants.
CREATE OR REPLACE FUNCTION app.require_manager_agent_case_tool_commit()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE timestamp_key text; timestamp_json jsonb;
BEGIN
  IF jsonb_typeof(NEW.result_case) IS DISTINCT FROM 'object'
    OR NOT (NEW.result_case ?& ARRAY['due_at','next_check_at','opened_at','updated_at','resolved_at']) THEN
    RAISE EXCEPTION 'agent tool result requires all canonical Case timestamp fields' USING ERRCODE='23514';
  END IF;
  FOREACH timestamp_key IN ARRAY ARRAY['due_at','next_check_at','opened_at','updated_at','resolved_at'] LOOP
    timestamp_json:=NEW.result_case->timestamp_key;
    IF (timestamp_key IN ('opened_at','updated_at') AND jsonb_typeof(timestamp_json)<>'string')
      OR (jsonb_typeof(timestamp_json) NOT IN ('string','null'))
      OR (jsonb_typeof(timestamp_json)='string' AND
        (NEW.result_case->>timestamp_key) !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?(Z|[+-][0-9]{2}:[0-9]{2})$') THEN
      RAISE EXCEPTION 'agent tool result timestamps must retain explicit aware Case instants' USING ERRCODE='23514';
    END IF;
  END LOOP;
  IF NEW.expires_at<=clock_timestamp()
    OR NOT EXISTS(SELECT 1 FROM manager_cases c JOIN manager_case_events e
      ON e.tenant_id=c.tenant_id AND e.case_id=c.case_id AND e.event_id=NEW.receipt_id
      WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.case_id AND c.version=NEW.after_version
        AND (to_jsonb(c)-ARRAY['due_at','next_check_at','opened_at','updated_at','resolved_at'])
          @> (NEW.result_case-ARRAY['due_at','next_check_at','opened_at','updated_at','resolved_at'])
        AND c.due_at IS NOT DISTINCT FROM (NEW.result_case->>'due_at')::timestamptz
        AND c.next_check_at IS NOT DISTINCT FROM (NEW.result_case->>'next_check_at')::timestamptz
        AND c.opened_at IS NOT DISTINCT FROM (NEW.result_case->>'opened_at')::timestamptz
        AND c.updated_at IS NOT DISTINCT FROM (NEW.result_case->>'updated_at')::timestamptz
        AND c.resolved_at IS NOT DISTINCT FROM (NEW.result_case->>'resolved_at')::timestamptz)
    OR NOT EXISTS(SELECT 1 FROM graph_runs r
      JOIN agent_manager_wakeups w ON w.tenant_id=r.tenant_id AND w.run_id=r.run_id
      WHERE r.tenant_id=NEW.tenant_id AND r.run_id=NEW.run_id
        AND r.lease_owner=NEW.producer_lease_owner AND r.lease_expires_at>clock_timestamp()
        AND w.expires_at>clock_timestamp()
        AND ((r.run_version=NEW.producer_run_version AND r.stop_requested_at IS NULL)
          OR (NEW.action IN ('ask_owner','handover') AND r.run_version=NEW.producer_run_version+1
            AND r.stop_requested_run_version=NEW.producer_run_version
            AND r.stop_reason='manager.take_over'
            AND r.stop_requested_by=r.runtime_identity->>'actor_id')))
    OR (NEW.action IN ('record_result','ask_owner') AND NOT EXISTS(
      SELECT 1 FROM agent_manager_case_notes n WHERE n.tenant_id=NEW.tenant_id AND n.receipt_id=NEW.receipt_id))
    OR (NEW.action='schedule_check' AND NOT EXISTS(
      SELECT 1 FROM agent_wakeup_commitments w WHERE w.tenant_id=NEW.tenant_id
        AND w.source_ref='manager-agent-tool:'||NEW.receipt_id::text AND w.purpose='case_agent_followup'
        AND NEW.result_ref='wakeup:'||w.commitment_id::text)) THEN
    RAISE EXCEPTION 'agent tool receipt has no committed Case event and result' USING ERRCODE='23514';
  END IF;
  RETURN NULL;
END $$;
REVOKE ALL ON FUNCTION app.require_manager_agent_case_tool_commit() FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.require_manager_agent_case_tool_commit() TO app;
