-- F07 TASK intake starts one existing due-worker occurrence. It does not acquire
-- internal stock-write or supplier authority; those remain separately rechecked.
DO $$
DECLARE installed text;
  kind_anchor text:='s.payload->''reviewed_payload''->''tool_arguments''->''autonomous_declaration''->>''kind''=''check''';
  source_anchor text:='w.source_ref=''manager-agent-accepted-check:''||s.snapshot_id::text';
BEGIN
  SELECT pg_get_functiondef('app.pending_manager_agent_checks(uuid,integer)'::regprocedure) INTO installed;
  IF (length(installed)-length(replace(installed,kind_anchor,'')))/length(kind_anchor)<>1
    OR (length(installed)-length(replace(installed,source_anchor,'')))/length(source_anchor)<>1 THEN
    RAISE EXCEPTION 'accepted work recovery differs from its expected installed contract';
  END IF;
  installed:=replace(installed,kind_anchor,'('||kind_anchor||' OR (
    s.payload->''reviewed_payload''->''tool_arguments''->''autonomous_declaration''->>''kind''=''task''
    AND s.payload->''reviewed_payload''->>''feature_id''=''F07'' AND c.feature_id=''F07''))');
  installed:=replace(installed,source_anchor,'w.source_ref IN (
    ''manager-agent-accepted-check:''||s.snapshot_id::text,
    ''manager-agent-accepted-task:''||s.snapshot_id::text)');
  EXECUTE installed;
END $$;

DO $$
DECLARE installed text;
  anchor text:='OR EXISTS(SELECT 1 FROM agent_manager_case_tool_receipts t';
BEGIN
  SELECT pg_get_functiondef('app.require_wakeup_commitment_binding()'::regprocedure) INTO installed;
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'accepted work scheduling guard differs from its expected installed contract';
  END IF;
  EXECUTE replace(installed,anchor,'OR (NEW.source_ref=''manager-agent-accepted-task:''||s.snapshot_id::text
    AND c.feature_id=''F07'' AND s.payload->''reviewed_payload''->>''feature_id''=''F07''
    AND s.payload->''reviewed_payload''->''tool_arguments''->''autonomous_declaration''->>''kind''=''task''
    AND NEW.due_at=s.accepted_at+interval ''1 microsecond'' AND NEW.reason_code=''accepted_task'')
    '||anchor);
END $$;
