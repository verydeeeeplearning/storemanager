-- PLAN_39 M6: durable sandbox admission, exact terminal replay, and crash recovery.

ALTER TABLE sandbox_executions
  ADD COLUMN request_digest text,
  ADD COLUMN lease_owner uuid NULL,
  ADD COLUMN lease_expires_at timestamptz NULL,
  ADD COLUMN terminal_result jsonb NULL;

-- No hosted rollout existed before this migration.  The backfill keeps local
-- development evidence readable and deliberately gives it a non-matching
-- digest so a new request can never inherit incomplete legacy authority.
UPDATE sandbox_executions
SET request_digest = 'sha256:' || encode(sha256(convert_to(evidence_ref, 'UTF8')), 'hex')
WHERE request_digest IS NULL;

UPDATE sandbox_executions
SET terminal_result = jsonb_build_object(
  'request_id', request_id,
  'success', status = 'succeeded' AND teardown_succeeded,
  'exit_code', CASE WHEN status = 'succeeded' THEN 0 ELSE NULL END,
  'stdout_ref', NULL,
  'stderr_ref', NULL,
  'artifact_refs', output_refs,
  'teardown_ref', evidence_ref,
  'timed_out', status = 'timed_out',
  'error_code', error_code
)
WHERE status <> 'running' AND terminal_result IS NULL;

ALTER TABLE sandbox_executions
  ALTER COLUMN request_digest SET NOT NULL,
  ADD CONSTRAINT sandbox_request_digest_format
    CHECK (request_digest ~ '^sha256:[0-9a-f]{64}$'),
  ADD CONSTRAINT sandbox_lease_pair
    CHECK ((lease_owner IS NULL) = (lease_expires_at IS NULL)),
  ADD CONSTRAINT sandbox_terminal_result_state
    CHECK (
      (status = 'running' AND terminal_result IS NULL)
      OR (
        status <> 'running'
        AND jsonb_typeof(terminal_result) = 'object'
        AND terminal_result->>'request_id' = request_id
        AND terminal_result->>'teardown_ref' = evidence_ref
        AND jsonb_typeof(terminal_result->'success') = 'boolean'
        AND jsonb_typeof(terminal_result->'timed_out') = 'boolean'
        AND jsonb_typeof(terminal_result->'artifact_refs') = 'array'
      )
    );

CREATE OR REPLACE FUNCTION enforce_sandbox_execution_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.status <> 'running' THEN
    RAISE EXCEPTION 'sandbox terminal evidence is immutable' USING ERRCODE = '42501';
  END IF;
  IF NEW.execution_id <> OLD.execution_id
    OR NEW.tenant_id <> OLD.tenant_id
    OR NEW.run_id <> OLD.run_id
    OR NEW.request_id <> OLD.request_id
    OR NEW.policy_snapshot_hash <> OLD.policy_snapshot_hash
    OR NEW.tool_registry_version <> OLD.tool_registry_version
    OR NEW.image_ref <> OLD.image_ref
    OR NEW.authorization_digest <> OLD.authorization_digest
    OR NEW.network_allowlist <> OLD.network_allowlist
    OR NEW.credential_ref_hashes <> OLD.credential_ref_hashes
    OR NEW.limits <> OLD.limits
    OR NEW.evidence_ref <> OLD.evidence_ref
    OR NEW.request_digest <> OLD.request_digest
    OR NEW.created_at <> OLD.created_at THEN
    RAISE EXCEPTION 'sandbox immutable authority fields changed' USING ERRCODE = '42501';
  END IF;
  IF NEW.status = 'running' THEN
    IF NEW.workspace_digest IS DISTINCT FROM OLD.workspace_digest
      OR NEW.output_refs IS DISTINCT FROM OLD.output_refs
      OR NEW.error_code IS DISTINCT FROM OLD.error_code
      OR NEW.terminal_result IS DISTINCT FROM OLD.terminal_result
      OR NEW.completed_at IS DISTINCT FROM OLD.completed_at THEN
      RAISE EXCEPTION 'sandbox running row may only change lease or teardown evidence'
        USING ERRCODE = '42501';
    END IF;
    IF NEW.teardown_attempted IS DISTINCT FROM OLD.teardown_attempted
      OR NEW.teardown_succeeded IS DISTINCT FROM OLD.teardown_succeeded
      OR NEW.remote_teardown_ref IS DISTINCT FROM OLD.remote_teardown_ref THEN
      IF OLD.teardown_attempted
        OR NOT NEW.teardown_attempted
        OR NOT NEW.teardown_succeeded
        OR NEW.remote_teardown_ref IS NULL
        OR NEW.lease_owner IS DISTINCT FROM OLD.lease_owner
        OR NEW.lease_expires_at IS DISTINCT FROM OLD.lease_expires_at THEN
        RAISE EXCEPTION 'sandbox teardown evidence must be monotonic and lease-owned'
          USING ERRCODE = '42501';
      END IF;
    END IF;
    IF OLD.lease_owner IS NOT NULL
      AND OLD.lease_expires_at > statement_timestamp()
      AND NEW.lease_owner IS DISTINCT FROM OLD.lease_owner THEN
      RAISE EXCEPTION 'sandbox active lease cannot be stolen' USING ERRCODE = '55P03';
    END IF;
  ELSE
    IF NEW.lease_owner IS DISTINCT FROM OLD.lease_owner
      OR NEW.lease_expires_at IS DISTINCT FROM OLD.lease_expires_at THEN
      RAISE EXCEPTION 'sandbox terminal transition must retain lease owner' USING ERRCODE = '42501';
    END IF;
    IF NOT NEW.teardown_attempted
      OR NOT NEW.teardown_succeeded
      OR NEW.remote_teardown_ref IS NULL THEN
      RAISE EXCEPTION 'sandbox terminal transition requires teardown evidence' USING ERRCODE = '23514';
    END IF;
  END IF;
  RETURN NEW;
END
$$;

-- The app role cannot mutate lifecycle rows directly. These functions are the
-- only write surface and bind every change to the transaction-local worker,
-- exact request digest, and current lease owner.
CREATE OR REPLACE FUNCTION app.admit_sandbox_execution(
  p_execution_id uuid,
  p_tenant_id uuid,
  p_run_id uuid,
  p_request_id text,
  p_policy_snapshot_hash text,
  p_tool_registry_version text,
  p_image_ref text,
  p_authorization_digest text,
  p_network_allowlist jsonb,
  p_credential_ref_hashes jsonb,
  p_limits jsonb,
  p_evidence_ref text,
  p_request_digest text,
  p_lease_owner uuid,
  p_lease_seconds integer
) RETURNS TABLE(
  inserted boolean,
  claimed boolean,
  execution_id uuid,
  policy_snapshot_hash text,
  tool_registry_version text,
  image_ref text,
  authorization_digest text,
  network_allowlist jsonb,
  credential_ref_hashes jsonb,
  limits jsonb,
  evidence_ref text,
  request_digest text,
  status text,
  terminal_result jsonb,
  lease_owner uuid,
  lease_expires_at timestamptz
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, app
AS $$
DECLARE
  row_value public.sandbox_executions%ROWTYPE;
  was_inserted boolean := false;
  was_claimed boolean := false;
BEGIN
  IF session_user <> 'app'
    OR p_tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR app.current_actor_id() IS DISTINCT FROM p_lease_owner::text
    OR app.current_actor_role() <> 'platform_service_account'
    OR p_lease_seconds NOT BETWEEN 1 AND 3600
  THEN
    RAISE EXCEPTION 'sandbox admission requires its verified worker and tenant'
      USING ERRCODE = '42501';
  END IF;

  INSERT INTO public.sandbox_executions(
    execution_id,tenant_id,run_id,request_id,policy_snapshot_hash,
    tool_registry_version,image_ref,authorization_digest,network_allowlist,
    credential_ref_hashes,limits,evidence_ref,request_digest,lease_owner,
    lease_expires_at
  ) VALUES (
    p_execution_id,p_tenant_id,p_run_id,p_request_id,p_policy_snapshot_hash,
    p_tool_registry_version,p_image_ref,p_authorization_digest,p_network_allowlist,
    p_credential_ref_hashes,p_limits,p_evidence_ref,p_request_digest,p_lease_owner,
    statement_timestamp()+make_interval(secs => p_lease_seconds)
  ) ON CONFLICT DO NOTHING RETURNING * INTO row_value;
  was_inserted := row_value.execution_id IS NOT NULL;

  SELECT * INTO row_value FROM public.sandbox_executions AS execution
    WHERE execution.tenant_id=p_tenant_id AND execution.run_id=p_run_id
      AND execution.request_id=p_request_id FOR UPDATE;
  IF row_value.execution_id IS NULL
    OR ROW(
      row_value.execution_id,row_value.policy_snapshot_hash,
      row_value.tool_registry_version,row_value.image_ref,
      row_value.authorization_digest,row_value.network_allowlist,
      row_value.credential_ref_hashes,row_value.limits,row_value.evidence_ref,
      row_value.request_digest
    ) IS DISTINCT FROM ROW(
      p_execution_id,p_policy_snapshot_hash,p_tool_registry_version,p_image_ref,
      p_authorization_digest,p_network_allowlist,p_credential_ref_hashes,p_limits,
      p_evidence_ref,p_request_digest
    )
  THEN
    RAISE EXCEPTION 'sandbox request id collided with different authority'
      USING ERRCODE = '23514';
  END IF;

  IF row_value.status = 'running' AND (
    row_value.lease_owner IS NULL
    OR row_value.lease_owner = p_lease_owner
    OR row_value.lease_expires_at <= statement_timestamp()
  ) THEN
    UPDATE public.sandbox_executions AS execution SET
      lease_owner=p_lease_owner,
      lease_expires_at=statement_timestamp()+make_interval(secs => p_lease_seconds)
      WHERE execution.tenant_id=p_tenant_id
        AND execution.execution_id=p_execution_id
        AND execution.request_digest=p_request_digest
        AND execution.status='running'
        AND (
          execution.lease_owner IS NULL
          OR execution.lease_owner=p_lease_owner
          OR execution.lease_expires_at <= statement_timestamp()
        )
      RETURNING * INTO row_value;
    was_claimed := row_value.execution_id IS NOT NULL;
  END IF;

  RETURN QUERY SELECT
    was_inserted,was_claimed,row_value.execution_id,
    row_value.policy_snapshot_hash,row_value.tool_registry_version,
    row_value.image_ref,row_value.authorization_digest,row_value.network_allowlist,
    row_value.credential_ref_hashes,row_value.limits,row_value.evidence_ref,
    row_value.request_digest,row_value.status,row_value.terminal_result,
    row_value.lease_owner,row_value.lease_expires_at;
END
$$;

CREATE OR REPLACE FUNCTION app.heartbeat_sandbox_execution(
  p_tenant_id uuid,
  p_execution_id uuid,
  p_request_digest text,
  p_lease_owner uuid,
  p_lease_seconds integer
) RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF session_user <> 'app'
    OR p_tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR app.current_actor_id() IS DISTINCT FROM p_lease_owner::text
    OR app.current_actor_role() <> 'platform_service_account'
    OR p_lease_seconds NOT BETWEEN 1 AND 3600
  THEN
    RETURN false;
  END IF;
  UPDATE public.sandbox_executions AS execution SET
    lease_expires_at=statement_timestamp()+make_interval(secs => p_lease_seconds)
    WHERE execution.tenant_id=p_tenant_id
      AND execution.execution_id=p_execution_id
      AND execution.request_digest=p_request_digest
      AND execution.status='running'
      AND execution.lease_owner=p_lease_owner
      AND execution.lease_expires_at > statement_timestamp();
  RETURN FOUND;
END
$$;

CREATE OR REPLACE FUNCTION app.record_sandbox_teardown(
  p_tenant_id uuid,
  p_execution_id uuid,
  p_request_digest text,
  p_lease_owner uuid,
  p_remote_teardown_ref text
) RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, app
AS $$
DECLARE
  current_row public.sandbox_executions%ROWTYPE;
BEGIN
  IF session_user <> 'app'
    OR p_tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR app.current_actor_id() IS DISTINCT FROM p_lease_owner::text
    OR app.current_actor_role() <> 'platform_service_account'
    OR p_remote_teardown_ref !~ '^teardown:sandbox:'
  THEN
    RETURN false;
  END IF;
  SELECT * INTO current_row FROM public.sandbox_executions AS execution
    WHERE execution.tenant_id=p_tenant_id
      AND execution.execution_id=p_execution_id
      AND execution.request_digest=p_request_digest FOR UPDATE;
  IF current_row.execution_id IS NULL
    OR current_row.status <> 'running'
    OR current_row.lease_owner IS DISTINCT FROM p_lease_owner
    OR current_row.lease_expires_at <= statement_timestamp()
  THEN
    RETURN false;
  END IF;
  IF current_row.teardown_attempted THEN
    RETURN current_row.teardown_succeeded
      AND current_row.remote_teardown_ref = p_remote_teardown_ref;
  END IF;
  UPDATE public.sandbox_executions AS execution SET
    teardown_attempted=true,
    teardown_succeeded=true,
    remote_teardown_ref=p_remote_teardown_ref
    WHERE execution.tenant_id=p_tenant_id
      AND execution.execution_id=p_execution_id
      AND execution.request_digest=p_request_digest
      AND execution.lease_owner=p_lease_owner;
  RETURN FOUND;
END
$$;

CREATE OR REPLACE FUNCTION app.finalize_sandbox_execution(
  p_tenant_id uuid,
  p_execution_id uuid,
  p_request_digest text,
  p_lease_owner uuid,
  p_status text,
  p_workspace_digest text,
  p_output_refs jsonb,
  p_error_code text,
  p_terminal_result jsonb
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, app
AS $$
DECLARE
  finished jsonb;
BEGIN
  IF session_user <> 'app'
    OR p_tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR app.current_actor_id() IS DISTINCT FROM p_lease_owner::text
    OR app.current_actor_role() <> 'platform_service_account'
    OR p_status NOT IN ('succeeded','failed','timed_out')
  THEN
    RETURN NULL;
  END IF;
  UPDATE public.sandbox_executions AS execution SET
    status=p_status,
    workspace_digest=p_workspace_digest,
    output_refs=p_output_refs,
    error_code=p_error_code,
    terminal_result=p_terminal_result,
    completed_at=statement_timestamp()
    WHERE execution.tenant_id=p_tenant_id
      AND execution.execution_id=p_execution_id
      AND execution.request_digest=p_request_digest
      AND execution.status='running'
      AND execution.lease_owner=p_lease_owner
      AND execution.lease_expires_at > statement_timestamp()
      AND execution.teardown_attempted
      AND execution.teardown_succeeded
      AND execution.remote_teardown_ref IS NOT NULL
      AND p_terminal_result->>'request_id'=execution.request_id
      AND p_terminal_result->>'teardown_ref'=execution.evidence_ref
      AND p_terminal_result->'artifact_refs'=p_output_refs
      AND p_terminal_result->>'error_code' IS NOT DISTINCT FROM p_error_code
      AND (
        (p_status='timed_out' AND (p_terminal_result->>'timed_out')::boolean)
        OR (p_status='succeeded' AND (p_terminal_result->>'success')::boolean
          AND NOT (p_terminal_result->>'timed_out')::boolean)
        OR (p_status='failed' AND NOT (p_terminal_result->>'success')::boolean
          AND NOT (p_terminal_result->>'timed_out')::boolean)
      )
    RETURNING execution.terminal_result INTO finished;
  RETURN finished;
END
$$;

CREATE OR REPLACE FUNCTION app.recover_sandbox_execution(
  p_tenant_id uuid,
  p_execution_id uuid,
  p_request_digest text,
  p_worker_id uuid
) RETURNS SETOF public.sandbox_executions
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF session_user <> 'app'
    OR p_tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR app.current_actor_id() IS DISTINCT FROM p_worker_id::text
    OR app.current_actor_role() <> 'platform_service_account'
  THEN
    RETURN;
  END IF;
  RETURN QUERY SELECT execution.* FROM public.sandbox_executions AS execution
    WHERE execution.tenant_id=p_tenant_id
      AND execution.execution_id=p_execution_id
      AND execution.request_digest=p_request_digest;
END
$$;

REVOKE INSERT,UPDATE,DELETE,TRUNCATE ON public.sandbox_executions FROM app;
GRANT SELECT ON public.sandbox_executions TO app;

REVOKE ALL ON FUNCTION app.admit_sandbox_execution(
  uuid,uuid,uuid,text,text,text,text,text,jsonb,jsonb,jsonb,text,text,uuid,integer
) FROM PUBLIC;
REVOKE ALL ON FUNCTION app.heartbeat_sandbox_execution(
  uuid,uuid,text,uuid,integer
) FROM PUBLIC;
REVOKE ALL ON FUNCTION app.record_sandbox_teardown(
  uuid,uuid,text,uuid,text
) FROM PUBLIC;
REVOKE ALL ON FUNCTION app.finalize_sandbox_execution(
  uuid,uuid,text,uuid,text,text,jsonb,text,jsonb
) FROM PUBLIC;
REVOKE ALL ON FUNCTION app.recover_sandbox_execution(
  uuid,uuid,text,uuid
) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION app.admit_sandbox_execution(
  uuid,uuid,uuid,text,text,text,text,text,jsonb,jsonb,jsonb,text,text,uuid,integer
) TO app;
GRANT EXECUTE ON FUNCTION app.heartbeat_sandbox_execution(
  uuid,uuid,text,uuid,integer
) TO app;
GRANT EXECUTE ON FUNCTION app.record_sandbox_teardown(
  uuid,uuid,text,uuid,text
) TO app;
GRANT EXECUTE ON FUNCTION app.finalize_sandbox_execution(
  uuid,uuid,text,uuid,text,text,jsonb,text,jsonb
) TO app;
GRANT EXECUTE ON FUNCTION app.recover_sandbox_execution(
  uuid,uuid,text,uuid
) TO app;
