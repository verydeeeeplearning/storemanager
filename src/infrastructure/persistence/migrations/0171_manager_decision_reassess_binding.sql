-- PLAN68 P1 (handoff 2026-10-07): 0170 redefined this binding from the 0140 body instead of
-- the latest 0154 body, so it dropped two 0154 rules: the K08-A reassessment producer branch
-- and the trailing pg_temp in search_path. The Python producer check
-- (manager_decision_repository._producer) still admits a reassessment Case decision, so every
-- such decision failed here with 23503. This body is the 0170 body (with its accepted
-- responsibility subject) plus exactly those two 0154 rules (diff-checked against both).
CREATE OR REPLACE FUNCTION app.validate_manager_business_capability_binding()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE feature text; business text; expected text; required_business text;
BEGIN
  IF NOT EXISTS(SELECT 1 FROM graph_runs g WHERE g.tenant_id=NEW.tenant_id
      AND g.run_id=NEW.producer_run_id AND g.capability=NEW.payload->>'capability_ref') THEN
    RAISE EXCEPTION 'decision runtime capability differs from its producer' USING ERRCODE='23503';
  END IF;
  IF NEW.payload->>'capability_ref'<>'mgr01' THEN RETURN NEW; END IF;
  business:=NEW.payload->>'business_capability_ref';
  IF NEW.subject_kind='intent_draft' THEN
    SELECT r.payload->'payload'->>'feature_id',r.payload->'payload'->>'capability_ref'
      INTO feature,expected FROM agent_intent_revisions r WHERE r.tenant_id=NEW.tenant_id
      AND r.intent_id=NEW.subject_id AND r.draft_version=NEW.subject_version;
  ELSIF NEW.subject_kind='case' THEN
    SELECT c.feature_id,c.primary_capability_id INTO feature,expected FROM manager_cases c
      WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.subject_id;
  ELSIF NEW.subject_kind='responsibility' AND NULLIF(NEW.payload->>'responsibility_handoff_ref','')::uuid IS NOT NULL THEN
    SELECT s.payload->'reviewed_payload'->>'feature_id',s.payload->'reviewed_payload'->>'capability_ref'
      INTO feature,expected FROM agent_accepted_responsibility_snapshots s
      WHERE s.tenant_id=NEW.tenant_id AND s.snapshot_id=NULLIF(NEW.payload->>'responsibility_handoff_ref','')::uuid
        AND s.responsibility_id=NEW.subject_id;
  ELSE
    RAISE EXCEPTION 'manager responsibility business binding is not assembled' USING ERRCODE='42501';
  END IF;
  required_business:=CASE feature WHEN 'F03' THEN 'peo01' WHEN 'F05' THEN 'mon02' WHEN 'F06' THEN 'mon03' END;
  IF business IS DISTINCT FROM expected OR business IS DISTINCT FROM required_business THEN
    RAISE EXCEPTION 'manager decision business owner differs from its subject' USING ERRCODE='23503';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM graph_runs g WHERE g.tenant_id=NEW.tenant_id
      AND g.run_id=NEW.producer_run_id
      AND g.runtime_identity->'authority_context'->>'manager_feature_id'=feature
      AND ((g.runtime_identity->'authority_context'->>'manager_stage'='plan'
        AND g.runtime_identity->'authority_context'->>'manager_instruction_ref'=
          (CASE feature WHEN 'F03' THEN 'manager.staffing.v1' WHEN 'F05' THEN 'manager.margin.v1'
            WHEN 'F06' THEN 'manager.grants.v1' END))
        -- PLAN68 K08-A: a reassessment run produces only its own Case decision, never a draft
        -- decision and never through an acceptance handoff.
        OR (g.runtime_identity->'authority_context'->>'manager_stage'='reassess'
          AND NEW.subject_kind='case' AND NEW.payload->>'producer_handoff_ref' IS NULL
          AND g.runtime_identity->'authority_context'->>'manager_instruction_ref'=
            (CASE feature WHEN 'F03' THEN 'manager.reassess.staffing.v1'
              WHEN 'F05' THEN 'manager.reassess.margin.v1'
              WHEN 'F06' THEN 'manager.reassess.grants.v1' END)))
      AND g.policy_snapshot->>'data_classification_policy_ref'='manager-dc-v1') THEN
    RAISE EXCEPTION 'manager decision producer workload/profile differs' USING ERRCODE='23503';
  END IF;
  RETURN NEW;
END $$;
