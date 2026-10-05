-- PLAN68 K09: public exact contact review scope, never a private decision snapshot.
-- Existing approval table tenant/store RLS and roles are unchanged. This migration
-- grants no access, creates no principal, and does not enable a contact producer.
ALTER TABLE approval_requests
  ADD COLUMN manager_contact_preview jsonb,
  ADD COLUMN manager_contact_semantic_hash text;

ALTER TABLE approval_requests
  ADD CONSTRAINT approval_requests_manager_contact_public_preview CHECK (
    (manager_contact_preview IS NULL AND manager_contact_semantic_hash IS NULL)
    OR (
      manager_contact_preview IS NOT NULL AND manager_contact_semantic_hash IS NOT NULL
      AND manager_contact_semantic_hash ~ '^[0-9a-f]{64}$'
      AND jsonb_typeof(manager_contact_preview) = 'object'
      AND manager_contact_preview ?& ARRAY[
        'schema_version','contact','manager_binding','prepared_at',
        'review_expires_at','private_snapshot_hash']
      AND manager_contact_preview - ARRAY[
        'schema_version','contact','manager_binding','prepared_at',
        'review_expires_at','private_snapshot_hash'] = '{}'::jsonb
      AND manager_contact_preview->'schema_version' = '1'::jsonb
      AND (manager_contact_preview->>'private_snapshot_hash') ~ '^[0-9a-f]{64}$'
      AND jsonb_typeof(manager_contact_preview->'contact') = 'object'
      AND (manager_contact_preview->'contact') ?& ARRAY[
        'purpose','recipient_ids','channel','message','window_start','window_end',
        'initial_count','followup_count','sender']
      AND (manager_contact_preview->'contact') - ARRAY[
        'purpose','recipient_ids','channel','message','window_start','window_end',
        'initial_count','followup_count','sender'] = '{}'::jsonb
      AND jsonb_typeof(manager_contact_preview->'contact'->'sender') = 'object'
      AND (manager_contact_preview->'contact'->'sender') ?& ARRAY['kind','principal_id']
      AND (manager_contact_preview->'contact'->'sender') - ARRAY['kind','principal_id'] = '{}'::jsonb
      AND jsonb_typeof(manager_contact_preview->'manager_binding') = 'object'
      AND (manager_contact_preview->'manager_binding') ?& ARRAY[
        'tenant_id','store_id','decision_id','decision_version','head_version',
        'subject_kind','subject_id','subject_version','stop_epoch','policy_version',
        'policy_hash','basis_hash','canonical_decision_hash']
      AND (manager_contact_preview->'manager_binding') - ARRAY[
        'tenant_id','store_id','decision_id','decision_version','head_version',
        'subject_kind','subject_id','subject_version','stop_epoch','policy_version',
        'policy_hash','basis_hash','canonical_decision_hash'] = '{}'::jsonb
      AND manager_contact_preview->'manager_binding'->>'subject_kind' = 'case'
      AND manager_contact_preview->'manager_binding'->'stop_epoch' = '0'::jsonb
      AND manager_contact_preview->'manager_binding'->>'tenant_id' = tenant_id::text
      AND store_id IS NOT NULL
      AND manager_contact_preview->'manager_binding'->>'store_id' = store_id::text
      AND execute_before IS NOT NULL AND action_preview IS NOT NULL
      AND preview_ref = 'manager-contact:v1:sha256:' || manager_contact_semantic_hash
    ) IS TRUE
  );

-- Append-only enrichment. Preserve the existing envelope trigger and add this
-- narrow trigger instead of replacing its full historical field list.
CREATE OR REPLACE FUNCTION app.restrict_manager_contact_approval_preview_update()
RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF ROW(NEW.manager_contact_preview, NEW.manager_contact_semantic_hash)
     IS DISTINCT FROM ROW(OLD.manager_contact_preview, OLD.manager_contact_semantic_hash)
     OR ((OLD.manager_contact_preview IS NOT NULL OR NEW.manager_contact_preview IS NOT NULL)
         AND NEW.action_preview IS DISTINCT FROM OLD.action_preview)
  THEN
    RAISE EXCEPTION 'manager contact approval scope is immutable; create a new review'
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER restrict_manager_contact_approval_preview_update
  BEFORE UPDATE ON approval_requests
  FOR EACH ROW EXECUTE FUNCTION app.restrict_manager_contact_approval_preview_update();
