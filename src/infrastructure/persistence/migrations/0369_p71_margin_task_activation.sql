-- Start signed F05 analysis/proposal tasks through the same due worker as F07.
-- Preserve the original command, exact accepted time, tenant/store and effect guards.
DO $$
DECLARE installed text;
  anchor text:='AND s.payload->''reviewed_payload''->>''feature_id''=''F07'' AND c.feature_id=''F07''';
BEGIN
  SELECT pg_get_functiondef('app.pending_manager_agent_checks(uuid,integer)'::regprocedure) INTO installed;
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'accepted task discovery differs from its expected contract';
  END IF;
  EXECUTE replace(installed,anchor,'AND s.payload->''reviewed_payload''->>''feature_id''=c.feature_id
    AND (c.feature_id=''F07'' OR (c.feature_id=''F05'' AND c.effect_capability IN (''READ_ONLY'',''PROPOSAL_ONLY'')))');
END $$;

DO $$
DECLARE installed text;
  anchor text:='AND c.feature_id=''F07'' AND s.payload->''reviewed_payload''->>''feature_id''=''F07''';
BEGIN
  SELECT pg_get_functiondef('app.require_wakeup_commitment_binding()'::regprocedure) INTO installed;
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'accepted task scheduling guard differs from its expected contract';
  END IF;
  EXECUTE replace(installed,anchor,'AND s.payload->''reviewed_payload''->>''feature_id''=c.feature_id
    AND (c.feature_id=''F07'' OR (c.feature_id=''F05'' AND c.effect_capability IN (''READ_ONLY'',''PROPOSAL_ONLY'')))');
END $$;
