-- Durable exact replay for bounded inner-agent model turns.
-- The app role has no table DML/read authority.  Two SECURITY DEFINER functions
-- bind every mutation/read to the live graph-run claim and verified worker GUC.

CREATE TABLE inner_model_results (
  tenant_id uuid NOT NULL,
  run_id uuid NOT NULL,
  request_id text NOT NULL CHECK (
    char_length(request_id) BETWEEN 1 AND 500
    AND request_id ~ '^[A-Za-z0-9_.:-]+$'
  ),
  binding_digest text NOT NULL CHECK (binding_digest ~ '^[0-9a-f]{64}$'),
  owner_token_digest text NOT NULL CHECK (owner_token_digest ~ '^[0-9a-f]{64}$'),
  status text NOT NULL CHECK (status IN ('pending', 'completed')),
  result_payload jsonb,
  result_digest text CHECK (result_digest IS NULL OR result_digest ~ '^[0-9a-f]{64}$'),
  created_at timestamptz NOT NULL DEFAULT now(),
  completed_at timestamptz,
  PRIMARY KEY (tenant_id, run_id, request_id),
  FOREIGN KEY (tenant_id, run_id) REFERENCES graph_runs(tenant_id, run_id),
  CHECK (
    (status = 'pending' AND result_payload IS NULL AND result_digest IS NULL
      AND completed_at IS NULL)
    OR
    (status = 'completed' AND result_payload IS NOT NULL AND result_digest IS NOT NULL
      AND completed_at IS NOT NULL)
  )
);

ALTER TABLE inner_model_results ENABLE ROW LEVEL SECURITY;
ALTER TABLE inner_model_results FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON inner_model_results
  FOR ALL
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());

CREATE OR REPLACE FUNCTION enforce_inner_model_result_immutability() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'inner model replay rows are immutable';
  END IF;
  IF OLD.status <> 'pending' OR NEW.status <> 'completed'
     OR OLD.tenant_id <> NEW.tenant_id
     OR OLD.run_id <> NEW.run_id
     OR OLD.request_id <> NEW.request_id
     OR OLD.binding_digest <> NEW.binding_digest
     OR OLD.owner_token_digest <> NEW.owner_token_digest
     OR OLD.created_at <> NEW.created_at THEN
    RAISE EXCEPTION 'inner model result completion is immutable';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER inner_model_result_first_completion
  BEFORE UPDATE OR DELETE ON inner_model_results
  FOR EACH ROW EXECUTE FUNCTION enforce_inner_model_result_immutability();

CREATE OR REPLACE FUNCTION app.claim_inner_model_result(
  p_tenant_id uuid,
  p_run_id uuid,
  p_request_id text,
  p_binding_digest text,
  p_owner_token_digest text,
  p_runtime_identity jsonb,
  p_policy_snapshot jsonb,
  p_lease_owner text,
  p_run_version bigint
) RETURNS TABLE(
  claimed boolean,
  replay_status text,
  replay_result_payload jsonb,
  replay_result_digest text
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, app
AS $$
DECLARE
  run_value public.graph_runs%ROWTYPE;
  replay_value public.inner_model_results%ROWTYPE;
  inserted boolean := false;
BEGIN
  IF session_user IS DISTINCT FROM 'app'::name
    OR p_tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR app.current_actor_id() IS DISTINCT FROM p_lease_owner
    OR app.current_actor_role() IS DISTINCT FROM 'platform_service_account'
    OR NULLIF(BTRIM(p_lease_owner), '') IS NULL
    OR p_run_version IS NULL
    OR p_run_version < 0
    OR p_request_id IS NULL
    OR char_length(p_request_id) NOT BETWEEN 1 AND 500
    OR p_request_id !~ '^[A-Za-z0-9_.:-]+$'
    OR p_binding_digest IS NULL
    OR p_binding_digest !~ '^[0-9a-f]{64}$'
    OR p_owner_token_digest IS NULL
    OR p_owner_token_digest !~ '^[0-9a-f]{64}$'
    OR jsonb_typeof(p_runtime_identity) IS DISTINCT FROM 'object'
    OR jsonb_typeof(p_policy_snapshot) IS DISTINCT FROM 'object'
  THEN
    RAISE EXCEPTION 'inner model replay requires its verified worker and tenant'
      USING ERRCODE = '42501';
  END IF;

  SELECT * INTO run_value FROM public.graph_runs AS run
    WHERE run.tenant_id=p_tenant_id AND run.run_id=p_run_id FOR UPDATE;
  IF run_value.run_id IS NULL
    OR run_value.status NOT IN ('created','context_loading','planning','running','resuming')
    OR run_value.runtime_identity IS DISTINCT FROM p_runtime_identity
    OR run_value.policy_snapshot IS DISTINCT FROM p_policy_snapshot
    OR run_value.lease_owner IS DISTINCT FROM p_lease_owner
    OR run_value.run_version IS DISTINCT FROM p_run_version
    OR run_value.lease_expires_at IS NULL
    OR run_value.lease_expires_at <= statement_timestamp()
  THEN
    RAISE EXCEPTION 'inner model replay run claim mismatch'
      USING ERRCODE = '42501';
  END IF;

  INSERT INTO public.inner_model_results(
    tenant_id,run_id,request_id,binding_digest,owner_token_digest,status
  ) VALUES (
    p_tenant_id,p_run_id,p_request_id,p_binding_digest,p_owner_token_digest,'pending'
  ) ON CONFLICT (tenant_id,run_id,request_id) DO NOTHING;
  inserted := FOUND;

  SELECT * INTO replay_value FROM public.inner_model_results AS replay
    WHERE replay.tenant_id=p_tenant_id AND replay.run_id=p_run_id
      AND replay.request_id=p_request_id FOR UPDATE;
  IF replay_value.request_id IS NULL
    OR replay_value.binding_digest IS DISTINCT FROM p_binding_digest
  THEN
    RAISE EXCEPTION 'inner model request binding collision'
      USING ERRCODE = '23514';
  END IF;

  RETURN QUERY SELECT
    inserted,
    replay_value.status,
    replay_value.result_payload,
    replay_value.result_digest;
END
$$;

CREATE OR REPLACE FUNCTION app.complete_inner_model_result(
  p_tenant_id uuid,
  p_run_id uuid,
  p_request_id text,
  p_binding_digest text,
  p_owner_token_digest text,
  p_runtime_identity jsonb,
  p_policy_snapshot jsonb,
  p_lease_owner text,
  p_run_version bigint,
  p_result_payload jsonb,
  p_result_digest text
) RETURNS TABLE(
  replay_status text,
  replay_result_payload jsonb,
  replay_result_digest text
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, app
AS $$
DECLARE
  run_value public.graph_runs%ROWTYPE;
  replay_value public.inner_model_results%ROWTYPE;
BEGIN
  IF session_user IS DISTINCT FROM 'app'::name
    OR p_tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR app.current_actor_id() IS DISTINCT FROM p_lease_owner
    OR app.current_actor_role() IS DISTINCT FROM 'platform_service_account'
    OR NULLIF(BTRIM(p_lease_owner), '') IS NULL
    OR p_run_version IS NULL
    OR p_run_version < 0
    OR p_request_id IS NULL
    OR char_length(p_request_id) NOT BETWEEN 1 AND 500
    OR p_request_id !~ '^[A-Za-z0-9_.:-]+$'
    OR p_binding_digest IS NULL
    OR p_binding_digest !~ '^[0-9a-f]{64}$'
    OR p_owner_token_digest IS NULL
    OR p_owner_token_digest !~ '^[0-9a-f]{64}$'
    OR jsonb_typeof(p_runtime_identity) IS DISTINCT FROM 'object'
    OR jsonb_typeof(p_policy_snapshot) IS DISTINCT FROM 'object'
    OR p_result_digest IS NULL
    OR p_result_digest !~ '^[0-9a-f]{64}$'
    OR jsonb_typeof(p_result_payload) IS DISTINCT FROM 'object'
    OR p_result_payload ->> 'request_id' IS DISTINCT FROM p_request_id
  THEN
    RAISE EXCEPTION 'inner model result completion requires its verified worker and payload'
      USING ERRCODE = '42501';
  END IF;

  SELECT * INTO run_value FROM public.graph_runs AS run
    WHERE run.tenant_id=p_tenant_id AND run.run_id=p_run_id FOR UPDATE;
  IF run_value.run_id IS NULL
    OR run_value.status NOT IN ('created','context_loading','planning','running','resuming')
    OR run_value.runtime_identity IS DISTINCT FROM p_runtime_identity
    OR run_value.policy_snapshot IS DISTINCT FROM p_policy_snapshot
    OR run_value.lease_owner IS DISTINCT FROM p_lease_owner
    OR run_value.run_version IS DISTINCT FROM p_run_version
    OR run_value.lease_expires_at IS NULL
    OR run_value.lease_expires_at <= statement_timestamp()
  THEN
    RAISE EXCEPTION 'inner model replay run claim mismatch'
      USING ERRCODE = '42501';
  END IF;

  SELECT * INTO replay_value FROM public.inner_model_results AS replay
    WHERE replay.tenant_id=p_tenant_id AND replay.run_id=p_run_id
      AND replay.request_id=p_request_id FOR UPDATE;
  IF replay_value.request_id IS NULL
    OR replay_value.binding_digest IS DISTINCT FROM p_binding_digest
    OR replay_value.owner_token_digest IS DISTINCT FROM p_owner_token_digest
  THEN
    RAISE EXCEPTION 'inner model result claim collision'
      USING ERRCODE = '23514';
  END IF;

  IF replay_value.status = 'completed' THEN
    IF replay_value.result_payload IS DISTINCT FROM p_result_payload
      OR replay_value.result_digest IS DISTINCT FROM p_result_digest
    THEN
      RAISE EXCEPTION 'inner model result collision'
        USING ERRCODE = '23514';
    END IF;
  ELSE
    UPDATE public.inner_model_results AS replay SET
      status='completed',result_payload=p_result_payload,
      result_digest=p_result_digest,completed_at=statement_timestamp()
      WHERE replay.tenant_id=p_tenant_id AND replay.run_id=p_run_id
        AND replay.request_id=p_request_id
        AND replay.binding_digest=p_binding_digest
        AND replay.owner_token_digest=p_owner_token_digest
        AND replay.status='pending'
      RETURNING * INTO replay_value;
    IF replay_value.request_id IS NULL THEN
      RAISE EXCEPTION 'inner model result completion lost its claim'
        USING ERRCODE = '23514';
    END IF;
  END IF;

  RETURN QUERY SELECT
    replay_value.status,
    replay_value.result_payload,
    replay_value.result_digest;
END
$$;

REVOKE ALL ON TABLE inner_model_results FROM PUBLIC, app, authenticated;
REVOKE ALL ON FUNCTION enforce_inner_model_result_immutability() FROM PUBLIC;
REVOKE ALL ON FUNCTION app.claim_inner_model_result(
  uuid,uuid,text,text,text,jsonb,jsonb,text,bigint
) FROM PUBLIC;
REVOKE ALL ON FUNCTION app.complete_inner_model_result(
  uuid,uuid,text,text,text,jsonb,jsonb,text,bigint,jsonb,text
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.claim_inner_model_result(
  uuid,uuid,text,text,text,jsonb,jsonb,text,bigint
) TO app;
GRANT EXECUTE ON FUNCTION app.complete_inner_model_result(
  uuid,uuid,text,text,text,jsonb,jsonb,text,bigint,jsonb,text
) TO app;
