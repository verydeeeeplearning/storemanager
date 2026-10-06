-- PLAN68 D1 (docs/release/plan68/responsibility-rounds-implementation-plan-20261007.md 4.1).
-- A recurring parent's rounds outlive the private plan decision (intent_draft subject) and the
-- work evidence that names its business date. The acceptance therefore freezes both into the
-- operational snapshot: `round_plan` is the initial plan decision row's payload and
-- `business_date` is the one date its bound work evidence names, or null. The signed writer
-- re-reads both from their rows instead of trusting the signed body. Snapshots accepted before
-- this migration carry neither key; their rounds go to a person.
-- The writer starts from its latest body (0170) and is diff-checked against it. Besides the two
-- checks, its search_path now ends with pg_temp so a temporary relation cannot shadow a table.
CREATE OR REPLACE FUNCTION app.append_accepted_manager_responsibility(p_body jsonb,p_proof text)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE p jsonb:=p_body->'payload'; r jsonb:=p_body->'responsibility'; w jsonb:=p_body->'wakeup';
  initial agent_action_decisions; policy_uuid uuid; business_date_v text;
BEGIN
  PERFORM app.require_manager_decision_proof('accept_responsibility',p_body,p_proof);
  IF current_setting('app.manager_principal_kind',true)<>'human' OR p->>'accepted_by'<>app.current_actor_id()
    OR NOT EXISTS(SELECT 1 FROM agent_intent_drafts i JOIN agent_intent_revisions rev
      ON rev.tenant_id=i.tenant_id AND rev.intent_id=i.intent_id AND rev.draft_version=i.current_version
      WHERE i.tenant_id=(p->'scope'->>'tenant_id')::uuid AND i.intent_id=(p->>'intent_id')::uuid
        AND i.current_version=(p->>'draft_version')::integer AND rev.preview_hash=p->>'review_hash'
        AND i.owner_actor_id::text=app.current_actor_id() AND i.item_index=(p->>'item_index')::integer
        AND i.source_message_id::text=p->>'source_message_tombstone_id'
        AND rev.payload->'payload'=p->'reviewed_payload'
        AND rev.payload->'payload'->>'kind'='responsibility'
        AND (rev.payload->'payload'->>'schema_version')::integer=3
        AND app.manager_recurring_schedule_valid(rev.payload->'payload'->'schedule')
        AND rev.payload->'payload'->'ambiguity_codes'='[]'::jsonb)
    OR r->'scope' IS DISTINCT FROM p->'scope' OR w->>'tenant_id' IS DISTINCT FROM p->'scope'->>'tenant_id'
    OR w->>'store_id' IS DISTINCT FROM p->'scope'->>'store_id'
    OR r->>'responsibility_id' IS DISTINCT FROM p->>'responsibility_id'
    OR r->'policy' IS DISTINCT FROM p->'reviewed_payload'->'policy'
    OR r->>'starts_at' IS DISTINCT FROM p->'reviewed_payload'->'schedule'->>'starts_at'
    OR r->>'ends_at' IS DISTINCT FROM p->'reviewed_payload'->'schedule'->>'ends_at'
    OR r->>'acceptance_ref' IS DISTINCT FROM 'accepted-responsibility:'||(p->>'snapshot_id')
    OR r->>'wakeup_ref' IS DISTINCT FROM 'wakeup:'||(w->>'commitment_id')
    OR w->>'subject_id' IS DISTINCT FROM r->>'responsibility_id'
    OR w->>'subject_kind' IS DISTINCT FROM 'responsibility' OR w->>'purpose' IS DISTINCT FROM 'responsibility_round'
    OR w->>'created_by' IS DISTINCT FROM app.current_actor_id()
    OR w->>'created_at' IS DISTINCT FROM p->>'accepted_at'
    OR (w->>'due_at')::timestamptz IS DISTINCT FROM GREATEST((r->>'starts_at')::timestamptz,
      (p->>'accepted_at')::timestamptz+interval '1 microsecond')
    OR (w->>'recurrence_seconds')::integer IS DISTINCT FROM (p->'reviewed_payload'->'schedule'->>'recurrence_seconds')::integer THEN
    RAISE EXCEPTION 'accepted responsibility requires exact private review and registered finite terms' USING ERRCODE='42501';
  END IF;
  SELECT * INTO initial FROM agent_action_decisions WHERE tenant_id=(p->'scope'->>'tenant_id')::uuid
    AND decision_id=(p->>'initial_decision_id')::uuid;
  IF initial.subject_kind IS DISTINCT FROM 'intent_draft' OR initial.subject_id::text IS DISTINCT FROM p->>'intent_id'
    OR initial.subject_version IS DISTINCT FROM (p->>'draft_version')::integer
    OR initial.producer_run_id::text IS DISTINCT FROM p->>'producer_run_id'
    OR initial.producer_run_version IS DISTINCT FROM (p->>'producer_run_version')::integer
    OR initial.store_id::text IS DISTINCT FROM p->'scope'->>'store_id' THEN
    RAISE EXCEPTION 'accepted responsibility initial provenance differs' USING ERRCODE='23503';
  END IF;
  -- The one date the reviewed basis's exact work evidence versions name; a missing row, a null
  -- date or two different dates name none (manager_intent_repository.work_evidence_business_dates).
  SELECT CASE WHEN bool_and(e.payload->>'business_date' IS NOT NULL)
      AND count(DISTINCT e.payload->>'business_date')=1 THEN min(e.payload->>'business_date') END
    INTO business_date_v
    FROM jsonb_array_elements(p->'reviewed_payload'->'basis') b
    LEFT JOIN agent_manager_work_evidence e ON e.tenant_id=(p->'scope'->>'tenant_id')::uuid
      AND e.evidence_id::text=substr(b->>'evidence_ref',length('manager-work-evidence:')+1)
      AND e.evidence_version=(b->>'version')::integer
    WHERE starts_with(b->>'evidence_ref','manager-work-evidence:');
  IF NOT (p ? 'round_plan' AND p ? 'business_date') OR p->'round_plan' IS DISTINCT FROM initial.payload
    OR p->>'business_date' IS DISTINCT FROM business_date_v
    OR jsonb_typeof(p->'business_date') NOT IN ('null','string') THEN
    RAISE EXCEPTION 'accepted responsibility must freeze its initial plan and business date' USING ERRCODE='23503';
  END IF;
  IF r->'policy'->>'policy_ref'<>'delegation-policy:server-conservative-default' THEN
    policy_uuid:=replace(r->'policy'->>'policy_ref','delegation-policy:','')::uuid;
    PERFORM app.require_current_manager_policy((p->'scope'->>'tenant_id')::uuid,
      (p->'scope'->>'store_id')::uuid,policy_uuid,(r->'policy'->>'version')::integer,r->'policy'->>'content_hash');
  END IF;
  INSERT INTO agent_accepted_responsibility_snapshots(tenant_id,snapshot_id,store_id,accepted_by,command_receipt_id,intent_id,
    draft_version,item_index,source_message_tombstone_id,review_hash,initial_decision_id,producer_run_id,
    producer_run_version,responsibility_id,payload,accepted_at,expires_at,retention_policy_ref)
  VALUES((p->'scope'->>'tenant_id')::uuid,(p->>'snapshot_id')::uuid,(p->'scope'->>'store_id')::uuid,
    (p->>'accepted_by')::uuid,(p->>'command_receipt_id')::uuid,(p->>'intent_id')::uuid,(p->>'draft_version')::integer,
    (p->>'item_index')::integer,(p->>'source_message_tombstone_id')::uuid,p->>'review_hash',(p->>'initial_decision_id')::uuid,
    (p->>'producer_run_id')::uuid,(p->>'producer_run_version')::integer,(p->>'responsibility_id')::uuid,p,
    (p->>'accepted_at')::timestamptz,(p->>'expires_at')::timestamptz,p->>'retention_policy_ref');
  INSERT INTO agent_responsibilities(tenant_id,store_id,responsibility_id,state,version,stop_epoch,policy_id,
    policy_version,policy_hash,payload,created_at,updated_at,retention_policy_ref,expires_at)
  VALUES((p->'scope'->>'tenant_id')::uuid,(p->'scope'->>'store_id')::uuid,(p->>'responsibility_id')::uuid,
    r->>'state',(r->>'version')::integer,(r->>'stop_epoch')::integer,policy_uuid,
    (r->'policy'->>'version')::integer,r->'policy'->>'content_hash',r,
    (r->>'created_at')::timestamptz,(r->>'updated_at')::timestamptz,p->>'retention_policy_ref',(p->>'expires_at')::timestamptz);
  INSERT INTO agent_wakeup_commitments(tenant_id,commitment_id,subject_kind,subject_id,store_id,purpose,due_at,
    recurrence_seconds,status,version,supersedes_id,source_ref,reason_code,created_by,created_at,closed_at)
  VALUES((w->>'tenant_id')::uuid,(w->>'commitment_id')::uuid,w->>'subject_kind',(w->>'subject_id')::uuid,
    (w->>'store_id')::uuid,w->>'purpose',(w->>'due_at')::timestamptz,(w->>'recurrence_seconds')::integer,
    w->>'status',(w->>'version')::integer,NULL,w->>'source_ref',w->>'reason_code',w->>'created_by',(w->>'created_at')::timestamptz,NULL);
  INSERT INTO agent_responsibility_commands(tenant_id,store_id,principal_kind,principal_id,operation,idempotency_key,
    request_hash,responsibility_id,result_version,event_id,snapshot,expires_at)
  VALUES((p->'scope'->>'tenant_id')::uuid,(p->'scope'->>'store_id')::uuid,'human',app.current_actor_id(),'create',
    'accepted-responsibility:'||(p->>'snapshot_id'),p->>'review_hash',(p->>'responsibility_id')::uuid,1,
    (p_body->>'event_id')::uuid,r,(p->>'expires_at')::timestamptz);
  RETURN p;
END $$;
