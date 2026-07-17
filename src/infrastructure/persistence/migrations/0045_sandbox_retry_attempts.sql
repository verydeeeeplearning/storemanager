-- PLAN_39 M6: bounded retry generations for safely torn-down transient sandboxes.

ALTER TABLE sandbox_executions
  ADD COLUMN attempt_generation integer NOT NULL DEFAULT 1,
  ADD COLUMN max_attempts integer NOT NULL DEFAULT 3,
  ADD COLUMN attempt_started_at timestamptz NOT NULL DEFAULT statement_timestamp(),
  ADD COLUMN execute_submitted_at timestamptz NULL,
  ADD CONSTRAINT sandbox_attempt_generation_range
    CHECK (attempt_generation BETWEEN 1 AND max_attempts),
  ADD CONSTRAINT sandbox_max_attempts_fixed
    CHECK (max_attempts = 3),
  ADD CONSTRAINT sandbox_execution_tenant_key UNIQUE (tenant_id, execution_id);

ALTER TABLE outbox
  ADD COLUMN next_attempt_at timestamptz NULL,
  ADD CONSTRAINT outbox_deferred_attempt_shape
    CHECK (next_attempt_at IS NULL OR status = 'failed');

CREATE INDEX outbox_deferred_attempt_queue_idx
  ON outbox (tenant_id, status, next_attempt_at, created_at)
  WHERE status = 'failed';

GRANT UPDATE (next_attempt_at) ON outbox TO app;

CREATE TABLE sandbox_execution_attempts (
  tenant_id uuid NOT NULL,
  execution_id uuid NOT NULL,
  attempt_generation integer NOT NULL,
  lease_owner uuid NOT NULL,
  status text NOT NULL CHECK (status IN ('succeeded','failed','timed_out')),
  workspace_digest text NULL,
  output_refs jsonb NOT NULL DEFAULT '[]'::jsonb,
  error_code text NULL,
  execute_submitted boolean NOT NULL,
  remote_teardown_ref text NOT NULL,
  terminal_result jsonb NOT NULL,
  started_at timestamptz NOT NULL,
  completed_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id, execution_id, attempt_generation),
  FOREIGN KEY (tenant_id, execution_id)
    REFERENCES sandbox_executions(tenant_id, execution_id) ON DELETE CASCADE,
  CHECK (attempt_generation BETWEEN 1 AND 3),
  CHECK (jsonb_typeof(output_refs) = 'array'),
  CHECK (workspace_digest IS NULL OR workspace_digest ~ '^sha256:[0-9a-f]{64}$'),
  CHECK (remote_teardown_ref ~ '^teardown:sandbox:'),
  CHECK (jsonb_typeof(terminal_result) = 'object')
);

INSERT INTO sandbox_execution_attempts(
  tenant_id,execution_id,attempt_generation,lease_owner,status,
  workspace_digest,output_refs,error_code,execute_submitted,
  remote_teardown_ref,terminal_result,
  started_at,completed_at
)
SELECT
  tenant_id,execution_id,1,lease_owner,status,
  workspace_digest,output_refs,error_code,(execute_submitted_at IS NOT NULL),
  remote_teardown_ref,terminal_result,
  attempt_started_at,completed_at
FROM sandbox_executions
WHERE status <> 'running'
  AND lease_owner IS NOT NULL
  AND remote_teardown_ref IS NOT NULL
  AND terminal_result IS NOT NULL;

CREATE FUNCTION reject_sandbox_execution_attempt_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'sandbox attempt evidence is append-only' USING ERRCODE = '42501';
END
$$;

CREATE TRIGGER sandbox_execution_attempt_no_mutation
  BEFORE UPDATE OR DELETE ON sandbox_execution_attempts
  FOR EACH ROW EXECUTE FUNCTION reject_sandbox_execution_attempt_mutation();

ALTER TABLE sandbox_execution_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE sandbox_execution_attempts FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON sandbox_execution_attempts FOR SELECT TO app
  USING (tenant_id = app.current_tenant_id());
GRANT SELECT ON sandbox_execution_attempts TO app;

CREATE OR REPLACE FUNCTION enforce_sandbox_execution_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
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
    OR NEW.max_attempts <> OLD.max_attempts
    OR NEW.created_at <> OLD.created_at THEN
    RAISE EXCEPTION 'sandbox immutable authority fields changed' USING ERRCODE = '42501';
  END IF;

  IF OLD.status <> 'running' THEN
    IF OLD.status NOT IN ('failed','timed_out')
      OR OLD.error_code IS DISTINCT FROM 'sandbox_pre_execution_transient'
      OR OLD.execute_submitted_at IS NOT NULL
      OR NOT OLD.teardown_attempted
      OR NOT OLD.teardown_succeeded
      OR OLD.remote_teardown_ref IS NULL
      OR OLD.terminal_result IS NULL
      OR OLD.attempt_generation >= OLD.max_attempts
      OR NEW.status <> 'running'
      OR NEW.attempt_generation <> OLD.attempt_generation + 1
      OR NEW.attempt_started_at <= OLD.attempt_started_at
      OR NEW.lease_owner IS NULL
      OR NEW.lease_expires_at <= statement_timestamp()
      OR NEW.workspace_digest IS NOT NULL
      OR NEW.output_refs <> '[]'::jsonb
      OR NEW.error_code IS NOT NULL
      OR NEW.teardown_attempted
      OR NEW.teardown_succeeded
      OR NEW.remote_teardown_ref IS NOT NULL
      OR NEW.terminal_result IS NOT NULL
      OR NEW.execute_submitted_at IS NOT NULL
      OR NEW.completed_at IS NOT NULL
      OR NOT EXISTS (
        SELECT 1 FROM sandbox_execution_attempts AS attempt
        WHERE attempt.tenant_id=OLD.tenant_id
          AND attempt.execution_id=OLD.execution_id
          AND attempt.attempt_generation=OLD.attempt_generation
          AND attempt.lease_owner=OLD.lease_owner
          AND attempt.status=OLD.status
          AND NOT attempt.execute_submitted
          AND attempt.error_code IS NOT DISTINCT FROM OLD.error_code
          AND attempt.remote_teardown_ref=OLD.remote_teardown_ref
          AND attempt.terminal_result=OLD.terminal_result
      ) THEN
      RAISE EXCEPTION 'sandbox terminal evidence is immutable' USING ERRCODE = '42501';
    END IF;
    RETURN NEW;
  END IF;

  IF NEW.attempt_generation <> OLD.attempt_generation
    OR NEW.attempt_started_at <> OLD.attempt_started_at THEN
    RAISE EXCEPTION 'sandbox running attempt generation is immutable'
      USING ERRCODE = '42501';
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
    IF NEW.execute_submitted_at IS DISTINCT FROM OLD.execute_submitted_at
      AND (
        OLD.execute_submitted_at IS NOT NULL
        OR NEW.execute_submitted_at IS NULL
        OR NEW.lease_owner IS DISTINCT FROM OLD.lease_owner
        OR NEW.lease_expires_at IS DISTINCT FROM OLD.lease_expires_at
      ) THEN
      RAISE EXCEPTION 'sandbox execute submission must be monotonic and lease-owned'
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
      OR NEW.lease_expires_at IS DISTINCT FROM OLD.lease_expires_at
      OR NEW.execute_submitted_at IS DISTINCT FROM OLD.execute_submitted_at THEN
      RAISE EXCEPTION 'sandbox terminal transition must retain lease owner' USING ERRCODE = '42501';
    END IF;
    IF NEW.attempt_generation > 1
      AND (NEW.status = 'succeeded'
        OR NEW.error_code = 'sandbox_execute_outcome_unknown')
      AND NEW.execute_submitted_at IS NULL THEN
      RAISE EXCEPTION 'sandbox retry terminal transition requires execute submission evidence'
        USING ERRCODE = '23514';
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

CREATE OR REPLACE FUNCTION record_sandbox_execution_attempt() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.status = 'running' AND NEW.status <> 'running' THEN
    INSERT INTO sandbox_execution_attempts(
      tenant_id,execution_id,attempt_generation,lease_owner,status,
      workspace_digest,output_refs,error_code,execute_submitted,
      remote_teardown_ref,terminal_result,started_at,completed_at
    ) VALUES (
      NEW.tenant_id,NEW.execution_id,NEW.attempt_generation,NEW.lease_owner,NEW.status,
      NEW.workspace_digest,NEW.output_refs,NEW.error_code,
      (NEW.execute_submitted_at IS NOT NULL),NEW.remote_teardown_ref,
      NEW.terminal_result,NEW.attempt_started_at,NEW.completed_at
    );
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER sandbox_execution_attempt_record
  AFTER UPDATE ON sandbox_executions
  FOR EACH ROW EXECUTE FUNCTION record_sandbox_execution_attempt();

CREATE OR REPLACE FUNCTION app.admit_sandbox_execution_v2(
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
  lease_expires_at timestamptz,
  attempt_generation integer,
  execute_submitted boolean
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

  IF row_value.status = 'failed'
    AND row_value.error_code = 'sandbox_pre_execution_transient'
    AND row_value.execute_submitted_at IS NULL
    AND row_value.teardown_attempted
    AND row_value.teardown_succeeded
    AND row_value.remote_teardown_ref IS NOT NULL
    AND row_value.terminal_result IS NOT NULL
    AND row_value.attempt_generation < row_value.max_attempts THEN
    UPDATE public.sandbox_executions AS execution SET
      status='running',
      attempt_generation=execution.attempt_generation+1,
      attempt_started_at=statement_timestamp(),
      lease_owner=p_lease_owner,
      lease_expires_at=statement_timestamp()+make_interval(secs => p_lease_seconds),
      workspace_digest=NULL,
      output_refs='[]'::jsonb,
      error_code=NULL,
      teardown_attempted=false,
      teardown_succeeded=false,
      remote_teardown_ref=NULL,
      terminal_result=NULL,
      execute_submitted_at=NULL,
      completed_at=NULL
      WHERE execution.tenant_id=p_tenant_id
        AND execution.execution_id=p_execution_id
        AND execution.request_digest=p_request_digest
        AND execution.status=row_value.status
        AND execution.attempt_generation=row_value.attempt_generation
      RETURNING * INTO row_value;
    was_claimed := row_value.execution_id IS NOT NULL;
  ELSIF row_value.status = 'running' AND (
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
        AND execution.attempt_generation=row_value.attempt_generation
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
    row_value.lease_owner,row_value.lease_expires_at,row_value.attempt_generation,
    (row_value.execute_submitted_at IS NOT NULL);
END
$$;

CREATE OR REPLACE FUNCTION app.heartbeat_sandbox_execution_v2(
  p_tenant_id uuid,
  p_execution_id uuid,
  p_request_digest text,
  p_lease_owner uuid,
  p_attempt_generation integer,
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
      AND execution.attempt_generation=p_attempt_generation
      AND execution.lease_expires_at > statement_timestamp();
  RETURN FOUND;
END
$$;

CREATE OR REPLACE FUNCTION app.mark_sandbox_execute_submitted_v2(
  p_tenant_id uuid,
  p_execution_id uuid,
  p_request_digest text,
  p_lease_owner uuid,
  p_attempt_generation integer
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
  THEN
    RETURN false;
  END IF;
  UPDATE public.sandbox_executions AS execution SET
    execute_submitted_at=statement_timestamp()
    WHERE execution.tenant_id=p_tenant_id
      AND execution.execution_id=p_execution_id
      AND execution.request_digest=p_request_digest
      AND execution.status='running'
      AND execution.lease_owner=p_lease_owner
      AND execution.attempt_generation=p_attempt_generation
      AND execution.lease_expires_at > statement_timestamp()
      AND execution.execute_submitted_at IS NULL;
  IF FOUND THEN
    RETURN true;
  END IF;
  RETURN EXISTS (
    SELECT 1 FROM public.sandbox_executions AS execution
    WHERE execution.tenant_id=p_tenant_id
      AND execution.execution_id=p_execution_id
      AND execution.request_digest=p_request_digest
      AND execution.status='running'
      AND execution.lease_owner=p_lease_owner
      AND execution.attempt_generation=p_attempt_generation
      AND execution.lease_expires_at > statement_timestamp()
      AND execution.execute_submitted_at IS NOT NULL
  );
END
$$;

CREATE OR REPLACE FUNCTION app.record_sandbox_teardown_v2(
  p_tenant_id uuid,
  p_execution_id uuid,
  p_request_digest text,
  p_lease_owner uuid,
  p_attempt_generation integer,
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
      AND execution.request_digest=p_request_digest
      AND execution.attempt_generation=p_attempt_generation FOR UPDATE;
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
      AND execution.lease_owner=p_lease_owner
      AND execution.attempt_generation=p_attempt_generation;
  RETURN FOUND;
END
$$;

CREATE OR REPLACE FUNCTION app.finalize_sandbox_execution_v2(
  p_tenant_id uuid,
  p_execution_id uuid,
  p_request_digest text,
  p_lease_owner uuid,
  p_attempt_generation integer,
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
  current_row public.sandbox_executions%ROWTYPE;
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
      AND execution.attempt_generation=p_attempt_generation
      AND execution.lease_expires_at > statement_timestamp()
      AND execution.teardown_attempted
      AND execution.teardown_succeeded
      AND execution.remote_teardown_ref IS NOT NULL
      AND p_terminal_result->>'request_id'=execution.request_id
      AND p_terminal_result->>'teardown_ref'=execution.evidence_ref
      AND p_terminal_result->'artifact_refs'=p_output_refs
      AND p_terminal_result->>'error_code' IS NOT DISTINCT FROM p_error_code
      AND (
        p_status <> 'succeeded'
        OR execution.execute_submitted_at IS NOT NULL
      )
      AND (
        p_error_code IS DISTINCT FROM 'sandbox_pre_execution_transient'
        OR execution.execute_submitted_at IS NULL
      )
      AND (
        p_error_code IS DISTINCT FROM 'sandbox_execute_outcome_unknown'
        OR execution.execute_submitted_at IS NOT NULL
      )
      AND (
        (p_status='timed_out' AND (p_terminal_result->>'timed_out')::boolean)
        OR (p_status='succeeded' AND (p_terminal_result->>'success')::boolean
          AND NOT (p_terminal_result->>'timed_out')::boolean)
        OR (p_status='failed' AND NOT (p_terminal_result->>'success')::boolean
          AND NOT (p_terminal_result->>'timed_out')::boolean)
      )
    RETURNING execution.* INTO current_row;
  IF current_row.execution_id IS NULL THEN
    RETURN NULL;
  END IF;
  RETURN current_row.terminal_result;
END
$$;

CREATE OR REPLACE FUNCTION app.recover_sandbox_execution_v2(
  p_tenant_id uuid,
  p_execution_id uuid,
  p_request_digest text,
  p_worker_id uuid,
  p_attempt_generation integer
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
      AND execution.request_digest=p_request_digest
      AND execution.attempt_generation=p_attempt_generation;
END
$$;

-- Rolling-deploy compatibility: workers that still call the v1 signatures may
-- finish generation 1, but they must never acquire or mutate a retry generation.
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
  admitted record;
BEGIN
  SELECT * INTO admitted FROM app.admit_sandbox_execution_v2(
    p_execution_id,p_tenant_id,p_run_id,p_request_id,p_policy_snapshot_hash,
    p_tool_registry_version,p_image_ref,p_authorization_digest,p_network_allowlist,
    p_credential_ref_hashes,p_limits,p_evidence_ref,p_request_digest,p_lease_owner,
    p_lease_seconds
  );
  IF admitted.attempt_generation IS DISTINCT FROM 1 THEN
    RAISE EXCEPTION 'sandbox v1 worker cannot claim retry generation'
      USING ERRCODE = '55000';
  END IF;
  RETURN QUERY SELECT
    admitted.inserted,admitted.claimed,admitted.execution_id,
    admitted.policy_snapshot_hash,admitted.tool_registry_version,
    admitted.image_ref,admitted.authorization_digest,admitted.network_allowlist,
    admitted.credential_ref_hashes,admitted.limits,admitted.evidence_ref,
    admitted.request_digest,admitted.status,admitted.terminal_result,
    admitted.lease_owner,admitted.lease_expires_at;
END
$$;

CREATE OR REPLACE FUNCTION app.heartbeat_sandbox_execution(
  p_tenant_id uuid,
  p_execution_id uuid,
  p_request_digest text,
  p_lease_owner uuid,
  p_lease_seconds integer
) RETURNS boolean
LANGUAGE sql
SECURITY DEFINER
SET search_path = pg_catalog, public, app
AS $$
  SELECT app.heartbeat_sandbox_execution_v2(
    p_tenant_id,p_execution_id,p_request_digest,p_lease_owner,1,p_lease_seconds
  )
$$;

CREATE OR REPLACE FUNCTION app.record_sandbox_teardown(
  p_tenant_id uuid,
  p_execution_id uuid,
  p_request_digest text,
  p_lease_owner uuid,
  p_remote_teardown_ref text
) RETURNS boolean
LANGUAGE sql
SECURITY DEFINER
SET search_path = pg_catalog, public, app
AS $$
  SELECT app.record_sandbox_teardown_v2(
    p_tenant_id,p_execution_id,p_request_digest,p_lease_owner,1,
    p_remote_teardown_ref
  )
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
      AND execution.attempt_generation=1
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
LANGUAGE sql
SECURITY DEFINER
SET search_path = pg_catalog, public, app
AS $$
  SELECT * FROM app.recover_sandbox_execution_v2(
    p_tenant_id,p_execution_id,p_request_digest,p_worker_id,1
  )
$$;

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

REVOKE ALL ON FUNCTION app.admit_sandbox_execution_v2(
  uuid,uuid,uuid,text,text,text,text,text,jsonb,jsonb,jsonb,text,text,uuid,integer
) FROM PUBLIC;
REVOKE ALL ON FUNCTION app.heartbeat_sandbox_execution_v2(
  uuid,uuid,text,uuid,integer,integer
) FROM PUBLIC;
REVOKE ALL ON FUNCTION app.mark_sandbox_execute_submitted_v2(
  uuid,uuid,text,uuid,integer
) FROM PUBLIC;
REVOKE ALL ON FUNCTION app.record_sandbox_teardown_v2(
  uuid,uuid,text,uuid,integer,text
) FROM PUBLIC;
REVOKE ALL ON FUNCTION app.finalize_sandbox_execution_v2(
  uuid,uuid,text,uuid,integer,text,text,jsonb,text,jsonb
) FROM PUBLIC;
REVOKE ALL ON FUNCTION app.recover_sandbox_execution_v2(
  uuid,uuid,text,uuid,integer
) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION app.admit_sandbox_execution_v2(
  uuid,uuid,uuid,text,text,text,text,text,jsonb,jsonb,jsonb,text,text,uuid,integer
) TO app;
GRANT EXECUTE ON FUNCTION app.heartbeat_sandbox_execution_v2(
  uuid,uuid,text,uuid,integer,integer
) TO app;
GRANT EXECUTE ON FUNCTION app.mark_sandbox_execute_submitted_v2(
  uuid,uuid,text,uuid,integer
) TO app;
GRANT EXECUTE ON FUNCTION app.record_sandbox_teardown_v2(
  uuid,uuid,text,uuid,integer,text
) TO app;
GRANT EXECUTE ON FUNCTION app.finalize_sandbox_execution_v2(
  uuid,uuid,text,uuid,integer,text,text,jsonb,text,jsonb
) TO app;
GRANT EXECUTE ON FUNCTION app.recover_sandbox_execution_v2(
  uuid,uuid,text,uuid,integer
) TO app;
