-- PLAN_40A WP3: one approval, one aggregate outbox envelope, immutable child-step journal.

ALTER TABLE approval_requests
  ADD COLUMN execute_before timestamptz NULL,
  ADD COLUMN aggregate_steps jsonb NULL,
  ADD COLUMN aggregate_payload_hash text NULL
    CHECK (aggregate_payload_hash IS NULL OR aggregate_payload_hash ~ '^[0-9a-f]{64}$'),
  ADD CONSTRAINT approval_aggregate_envelope_shape CHECK (
    (
      aggregate_steps IS NULL
      AND aggregate_payload_hash IS NULL
    ) OR (
      jsonb_typeof(aggregate_steps) = 'array'
      AND jsonb_array_length(aggregate_steps) BETWEEN 1 AND 50
      AND aggregate_payload_hash IS NOT NULL
      AND execute_before IS NOT NULL
      AND outbox_job_type = 'aggregate_saga'
      AND payload_ref = 'aggregate-saga:sha256:' || aggregate_payload_hash
      AND payload_hash = aggregate_payload_hash
    )
  );

ALTER TABLE outbox DROP CONSTRAINT outbox_status_check;
ALTER TABLE outbox
  ADD CONSTRAINT outbox_status_check CHECK (status IN (
    'pending','leased','dispatched','failed','dead_letter',
    'cancelled','expired_unexecuted','outcome_unknown'
  )),
  ADD COLUMN aggregate_payload_hash text NULL
    CHECK (aggregate_payload_hash IS NULL OR aggregate_payload_hash ~ '^[0-9a-f]{64}$'),
  ADD COLUMN execute_before timestamptz NULL,
  ADD COLUMN cancel_requested_at timestamptz NULL,
  ADD CONSTRAINT outbox_aggregate_envelope_shape CHECK (
    (
      job_type <> 'aggregate_saga'
      AND aggregate_payload_hash IS NULL
    ) OR (
      job_type = 'aggregate_saga'
      AND aggregate_payload_hash IS NOT NULL
      AND execute_before IS NOT NULL
      AND payload_ref = 'aggregate-saga:sha256:' || aggregate_payload_hash
    )
  );

CREATE TABLE approved_action_steps (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  approval_request_id uuid NOT NULL,
  aggregate_outbox_id uuid NOT NULL,
  step_index integer NOT NULL CHECK (step_index >= 0),
  step_id uuid NOT NULL,
  step_kind text NOT NULL CHECK (btrim(step_kind) <> ''),
  tool_name text NOT NULL CHECK (btrim(tool_name) <> ''),
  tool_schema_hash text NOT NULL CHECK (btrim(tool_schema_hash) <> ''),
  risk_tier text NOT NULL CHECK (risk_tier IN ('R2','R3','R4')),
  target_ref text NOT NULL CHECK (btrim(target_ref) <> ''),
  payload_ref text NOT NULL CHECK (btrim(payload_ref) <> ''),
  payload_hash text NOT NULL CHECK (payload_hash ~ '^[0-9a-f]{64}$'),
  idempotency_key text NOT NULL CHECK (btrim(idempotency_key) <> ''),
  precondition_step_ids uuid[] NOT NULL DEFAULT ARRAY[]::uuid[],
  compensation_ref text NULL CHECK (
    compensation_ref IS NULL OR btrim(compensation_ref) <> ''
  ),
  execute_before timestamptz NOT NULL,
  max_attempts integer NOT NULL DEFAULT 1 CHECK (max_attempts BETWEEN 1 AND 10),
  timeout_seconds integer NOT NULL DEFAULT 300 CHECK (timeout_seconds BETWEEN 1 AND 3600),
  status text NOT NULL DEFAULT 'pending' CHECK (status IN (
    'pending','leased','completed','failed','cancelled','outcome_unknown'
  )),
  attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count BETWEEN 0 AND max_attempts),
  lease_owner text NULL CHECK (lease_owner IS NULL OR btrim(lease_owner) <> ''),
  lease_expires_at timestamptz NULL,
  cancel_requested_at timestamptz NULL,
  receipt_ref text NULL CHECK (receipt_ref IS NULL OR btrim(receipt_ref) <> ''),
  started_at timestamptz NULL,
  finished_at timestamptz NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, step_id),
  UNIQUE (tenant_id, approval_request_id, step_index),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, approval_request_id)
    REFERENCES approval_requests(tenant_id, id),
  FOREIGN KEY (tenant_id, aggregate_outbox_id)
    REFERENCES outbox(tenant_id, id),
  CHECK (array_position(precondition_step_ids, step_id) IS NULL),
  CHECK (
    (status IN ('pending','failed')
      AND lease_owner IS NULL AND lease_expires_at IS NULL AND finished_at IS NULL)
    OR (status = 'leased'
      AND lease_owner IS NOT NULL AND lease_expires_at IS NOT NULL AND finished_at IS NULL)
    OR (status IN ('completed','cancelled','outcome_unknown')
      AND lease_owner IS NULL AND lease_expires_at IS NULL AND finished_at IS NOT NULL)
  ),
  CHECK (status <> 'completed' OR receipt_ref IS NOT NULL)
);

CREATE INDEX approved_action_steps_claim_idx
  ON approved_action_steps (tenant_id, aggregate_outbox_id, step_index)
  WHERE status IN ('pending','failed','leased');

CREATE INDEX aggregate_outbox_claim_expiry_idx
  ON outbox (tenant_id, execute_before, created_at)
  WHERE job_type = 'aggregate_saga'
    AND status IN ('pending','failed','leased');

ALTER TABLE approved_action_steps ENABLE ROW LEVEL SECURITY;
ALTER TABLE approved_action_steps FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON approved_action_steps
  FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());

CREATE OR REPLACE FUNCTION app.restrict_approval_envelope_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF ROW(NEW.id, NEW.tenant_id, NEW.store_id, NEW.run_id, NEW.tool_call_id,
         NEW.requester_actor_id, NEW.required_role, NEW.action_risk_tier,
         NEW.target_kind, NEW.target_id, NEW.action_hash, NEW.preview_hash,
         NEW.preview_ref, NEW.payload_ref, NEW.payload_hash, NEW.outbox_job_type,
         NEW.outbox_idempotency_key, NEW.idempotency_key, NEW.execute_before,
         NEW.aggregate_steps, NEW.aggregate_payload_hash, NEW.created_at)
     IS DISTINCT FROM
     ROW(OLD.id, OLD.tenant_id, OLD.store_id, OLD.run_id, OLD.tool_call_id,
         OLD.requester_actor_id, OLD.required_role, OLD.action_risk_tier,
         OLD.target_kind, OLD.target_id, OLD.action_hash, OLD.preview_hash,
         OLD.preview_ref, OLD.payload_ref, OLD.payload_hash, OLD.outbox_job_type,
         OLD.outbox_idempotency_key, OLD.idempotency_key, OLD.execute_before,
         OLD.aggregate_steps, OLD.aggregate_payload_hash, OLD.created_at)
  THEN
    RAISE EXCEPTION 'approval request envelope is immutable'
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION app.restrict_outbox_envelope_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF ROW(NEW.tenant_id, NEW.approval_request_id, NEW.idempotency_key,
         NEW.job_type, NEW.payload_ref, NEW.aggregate_payload_hash,
         NEW.execute_before, NEW.created_at)
     IS DISTINCT FROM
     ROW(OLD.tenant_id, OLD.approval_request_id, OLD.idempotency_key,
         OLD.job_type, OLD.payload_ref, OLD.aggregate_payload_hash,
         OLD.execute_before, OLD.created_at)
  THEN
    RAISE EXCEPTION 'outbox envelope is immutable'
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION app.guard_approved_action_step_mutation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF ROW(NEW.tenant_id, NEW.approval_request_id, NEW.aggregate_outbox_id,
         NEW.step_index, NEW.step_id, NEW.step_kind, NEW.tool_name,
         NEW.tool_schema_hash, NEW.risk_tier, NEW.target_ref, NEW.payload_ref,
         NEW.payload_hash, NEW.idempotency_key, NEW.precondition_step_ids,
         NEW.compensation_ref, NEW.execute_before, NEW.max_attempts,
         NEW.timeout_seconds, NEW.created_at)
     IS DISTINCT FROM
     ROW(OLD.tenant_id, OLD.approval_request_id, OLD.aggregate_outbox_id,
         OLD.step_index, OLD.step_id, OLD.step_kind, OLD.tool_name,
         OLD.tool_schema_hash, OLD.risk_tier, OLD.target_ref, OLD.payload_ref,
         OLD.payload_hash, OLD.idempotency_key, OLD.precondition_step_ids,
         OLD.compensation_ref, OLD.execute_before, OLD.max_attempts,
         OLD.timeout_seconds, OLD.created_at)
  THEN
    RAISE EXCEPTION 'approved action step envelope is immutable'
      USING ERRCODE = 'check_violation';
  END IF;
  IF OLD.status IN ('completed','cancelled','outcome_unknown') THEN
    RAISE EXCEPTION 'approved action step terminal state is immutable'
      USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.status IS DISTINCT FROM OLD.status AND NOT (
    (OLD.status = 'pending' AND NEW.status IN ('leased','cancelled'))
    OR (OLD.status = 'failed' AND NEW.status IN ('leased','cancelled'))
    OR (OLD.status = 'leased' AND NEW.status IN (
      'completed','failed','cancelled','outcome_unknown'
    ))
  ) THEN
    RAISE EXCEPTION 'invalid approved action step transition'
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END;
$$;

CREATE TRIGGER approved_action_steps_guard
  BEFORE UPDATE ON approved_action_steps
  FOR EACH ROW EXECUTE FUNCTION app.guard_approved_action_step_mutation();

GRANT SELECT, INSERT, UPDATE ON approved_action_steps TO app;
GRANT UPDATE (status, attempts, lease_owner, lease_expires_at, cancel_requested_at)
  ON outbox TO app;

COMMENT ON TABLE approved_action_steps IS
  'Immutable child-step journal for one approval-linked aggregate outbox envelope';
COMMENT ON COLUMN outbox.cancel_requested_at IS
  'Cancellation intent; leased workers must recheck it immediately before effect start';
