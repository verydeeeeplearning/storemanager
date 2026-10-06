-- PLAN68 K09: exact typed public schema2 with reviewed followup time.
-- Legacy schema1 fields/hash/reference and the existing immutable trigger remain.
-- Pure validation only: no new principal, grant, producer or dispatch authority.
CREATE OR REPLACE FUNCTION app.valid_reviewed_contact_window(contact jsonb)
RETURNS boolean
LANGUAGE plpgsql IMMUTABLE STRICT SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
DECLARE
  key text;
BEGIN
  IF (jsonb_typeof(contact->'followup_count') = 'number'
      AND contact->>'followup_count' = '1') IS NOT TRUE THEN
    RETURN false;
  END IF;
  FOREACH key IN ARRAY ARRAY['window_start','window_end','followup_at'] LOOP
    IF (jsonb_typeof(contact->key) = 'string'
        AND (contact->>key) ~
          '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?\+00:00$')
        IS NOT TRUE THEN
      RETURN false;
    END IF;
  END LOOP;
  RETURN (contact->>'window_start')::timestamptz < (contact->>'followup_at')::timestamptz
     AND (contact->>'followup_at')::timestamptz < (contact->>'window_end')::timestamptz;
EXCEPTION WHEN invalid_datetime_format OR datetime_field_overflow THEN
  RETURN false;
END;
$$;

ALTER TABLE approval_requests
  DROP CONSTRAINT approval_requests_manager_contact_public_preview;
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
      AND manager_contact_preview->'schema_version' IN ('1'::jsonb,'2'::jsonb)
      AND (manager_contact_preview->>'private_snapshot_hash') ~ '^[0-9a-f]{64}$'
      AND jsonb_typeof(manager_contact_preview->'contact') = 'object'
      AND (manager_contact_preview->'contact') ?& ARRAY[
        'purpose','recipient_ids','channel','message','window_start','window_end',
        'initial_count','followup_count','sender']
      AND (
        (manager_contact_preview->'schema_version' = '1'::jsonb
         AND (manager_contact_preview->'contact') - ARRAY[
           'purpose','recipient_ids','channel','message','window_start','window_end',
           'initial_count','followup_count','sender'] = '{}'::jsonb)
        OR (manager_contact_preview->'schema_version' = '2'::jsonb
            AND (manager_contact_preview->'contact') ? 'followup_at'
            AND (manager_contact_preview->'contact') - ARRAY[
              'purpose','recipient_ids','channel','message','window_start','window_end',
              'initial_count','followup_count','sender','followup_at'] = '{}'::jsonb
            AND app.valid_reviewed_contact_window(manager_contact_preview->'contact'))
      )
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
      AND preview_ref = 'manager-contact:v' || (manager_contact_preview->>'schema_version')
        || ':sha256:' || manager_contact_semantic_hash
    ) IS TRUE
  );

