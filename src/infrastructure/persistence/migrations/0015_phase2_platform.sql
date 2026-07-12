-- PLAN_07~23 Phase 2 shared State Plane.
-- 모든 tenant-owned 행은 직접 tenant_id를 가지며 RLS/JWT scope를 DB가 강제한다.

CREATE SCHEMA IF NOT EXISTS app;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
    CREATE ROLE authenticated NOLOGIN NOSUPERUSER NOBYPASSRLS;
  END IF;
END
$$;

CREATE OR REPLACE FUNCTION app.current_tenant_id()
RETURNS uuid
LANGUAGE plpgsql
STABLE
AS $$
DECLARE
  candidate text;
BEGIN
  candidate := COALESCE(
    NULLIF(current_setting('app.tenant_id', true), ''),
    NULLIF(current_setting('request.jwt.claims', true), '')::jsonb
      -> 'app_metadata' ->> 'tenant_id'
  );
  IF candidate IS NULL THEN
    RETURN NULL;
  END IF;
  RETURN candidate::uuid;
EXCEPTION WHEN invalid_text_representation THEN
  RETURN NULL;
END;
$$;

CREATE OR REPLACE FUNCTION app.current_actor_id()
RETURNS text
LANGUAGE sql
STABLE
AS $$
  SELECT NULLIF(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub'
$$;

CREATE OR REPLACE FUNCTION app.current_actor_role()
RETURNS text
LANGUAGE sql
STABLE
AS $$
  SELECT NULLIF(current_setting('request.jwt.claims', true), '')::jsonb
    -> 'app_metadata' ->> 'role'
$$;

REVOKE ALL ON FUNCTION app.current_tenant_id() FROM PUBLIC;
REVOKE ALL ON FUNCTION app.current_actor_id() FROM PUBLIC;
REVOKE ALL ON FUNCTION app.current_actor_role() FROM PUBLIC;
GRANT USAGE ON SCHEMA app TO app;
GRANT USAGE ON SCHEMA app TO authenticated;
GRANT USAGE ON SCHEMA public TO authenticated;
GRANT EXECUTE ON FUNCTION app.current_tenant_id(), app.current_actor_id(),
  app.current_actor_role() TO app, authenticated;

CREATE TABLE tenant_memberships (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  user_id text NOT NULL,
  brand_id text NULL,
  store_id uuid NULL,
  role text NOT NULL CHECK (role IN ('owner','hq_admin','store_manager','staff','auditor')),
  status text NOT NULL DEFAULT 'active',
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  UNIQUE (tenant_id, user_id, brand_id, store_id)
);

CREATE TABLE tenant_policies (
  tenant_id uuid PRIMARY KEY REFERENCES tenants,
  monthly_model_budget_krw int NOT NULL DEFAULT 0 CHECK (monthly_model_budget_krw >= 0),
  max_runs_per_day int NOT NULL DEFAULT 0 CHECK (max_runs_per_day >= 0),
  allowed_models jsonb NOT NULL DEFAULT '[]'::jsonb,
  allowed_tools jsonb NOT NULL DEFAULT '[]'::jsonb,
  connector_secret_refs jsonb NOT NULL DEFAULT '{}'::jsonb,
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE break_glass_grants (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  actor_id text NOT NULL,
  reason text NOT NULL,
  expires_at timestamptz NOT NULL,
  revoked_at timestamptz NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE consent_records (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  subject_id text NOT NULL,
  purpose text NOT NULL,
  channel text NOT NULL,
  status text NOT NULL CHECK (status IN ('granted','revoked','objected')),
  version text NOT NULL,
  recorded_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, subject_id, purpose, channel, version)
);

CREATE TABLE notification_deliveries (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  channel text NOT NULL,
  template_id text NOT NULL,
  target_ref text NOT NULL,
  idempotency_key text NOT NULL,
  status text NOT NULL,
  provider_message_ref text NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, idempotency_key)
);

CREATE TABLE pos_connections (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  provider text NOT NULL,
  merchant_ref text NOT NULL,
  credential_ref text NOT NULL CHECK (credential_ref LIKE 'cred://%'),
  consent_version text NOT NULL,
  status text NOT NULL DEFAULT 'active',
  connected_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  UNIQUE (tenant_id, store_id, provider)
);

CREATE TABLE pos_webhook_events (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  provider text NOT NULL,
  provider_event_id text NOT NULL,
  signature_verified boolean NOT NULL,
  payload_ref text NOT NULL,
  received_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, provider, provider_event_id)
);

CREATE TABLE eval_datasets (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  capability text NOT NULL,
  version text NOT NULL,
  sha256 text NOT NULL,
  as_of timestamptz NOT NULL,
  redacted boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, capability, version)
);
ALTER TABLE eval_datasets ADD CONSTRAINT eval_datasets_tenant_id_id_key UNIQUE (tenant_id, id);

CREATE TABLE eval_runs (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  capability text NOT NULL,
  candidate_version text NOT NULL,
  dataset_id uuid NOT NULL,
  passed int NOT NULL CHECK (passed >= 0),
  total int NOT NULL CHECK (total >= 0 AND passed <= total),
  lower_bound numeric NOT NULL,
  verdict text NOT NULL CHECK (verdict IN ('go','no_go')),
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, dataset_id) REFERENCES eval_datasets(tenant_id, id)
);
ALTER TABLE eval_runs ADD CONSTRAINT eval_runs_tenant_id_id_key UNIQUE (tenant_id, id);

CREATE TABLE model_versions (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  capability text NOT NULL,
  version text NOT NULL,
  status text NOT NULL CHECK (status IN ('candidate','canary','active','known_good','rolled_back')),
  traffic_percent int NOT NULL DEFAULT 0 CHECK (traffic_percent BETWEEN 0 AND 100),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, capability, version)
);

CREATE TABLE promotion_decisions (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  capability text NOT NULL,
  candidate_version text NOT NULL,
  eval_run_id uuid NOT NULL,
  approver_id text NOT NULL,
  decision text NOT NULL CHECK (decision IN ('approved','rejected','rollback')),
  reason text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, eval_run_id) REFERENCES eval_runs(tenant_id, id)
);

CREATE TABLE automation_inbox (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  automation_id text NOT NULL,
  run_id text NOT NULL,
  trigger_kind text NOT NULL,
  summary_ref text NOT NULL,
  status text NOT NULL DEFAULT 'pending',
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, automation_id, run_id)
);

CREATE TABLE social_posts (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NULL,
  channel text NOT NULL,
  body text NOT NULL,
  media_refs jsonb NOT NULL DEFAULT '[]'::jsonb,
  status text NOT NULL,
  idempotency_key text NOT NULL,
  scheduled_at timestamptz NULL,
  published_at timestamptz NULL,
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  UNIQUE (tenant_id, idempotency_key)
);

CREATE TABLE customer_segments (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  name text NOT NULL,
  purpose text NOT NULL,
  rule jsonb NOT NULL,
  member_count int NOT NULL DEFAULT 0 CHECK (member_count >= 0),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE store_metrics (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  metric text NOT NULL,
  value numeric NOT NULL,
  measured_at timestamptz NOT NULL,
  source_ref text NOT NULL,
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);

CREATE TABLE inventory_items (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  sku text NOT NULL,
  name text NOT NULL,
  on_hand numeric NOT NULL CHECK (on_hand >= 0),
  unit_cost_krw int NOT NULL CHECK (unit_cost_krw >= 0),
  updated_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  UNIQUE (tenant_id, store_id, sku)
);

CREATE TABLE franchise_roadmaps (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  source_location_ref text NOT NULL,
  stages jsonb NOT NULL,
  checklist jsonb NOT NULL,
  status text NOT NULL DEFAULT 'draft',
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE tax_review_packages (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  period text NOT NULL,
  estimate_ref text NOT NULL,
  disclaimer text NOT NULL,
  legal_gate_confirmed boolean NOT NULL DEFAULT false,
  status text NOT NULL DEFAULT 'awaiting_professional',
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE staff_tasks (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  assignee_id text NOT NULL,
  title text NOT NULL,
  status text NOT NULL DEFAULT 'todo',
  evidence_ref text NULL,
  due_at timestamptz NULL,
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);

CREATE TABLE inquiry_threads (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  actor_id text NOT NULL,
  subject text NOT NULL,
  messages jsonb NOT NULL DEFAULT '[]'::jsonb,
  status text NOT NULL DEFAULT 'open',
  created_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE reviews ADD COLUMN source_row_id text NULL;
ALTER TABLE reviews ADD COLUMN captured_at timestamptz NULL;
ALTER TABLE reviews ADD COLUMN metadata jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE campaigns ADD COLUMN channel text NULL;
ALTER TABLE campaigns ADD COLUMN segment_ref text NULL;
ALTER TABLE campaigns ADD COLUMN approved_by text NULL;
ALTER TABLE campaigns ADD COLUMN idempotency_key text NULL;
ALTER TABLE campaigns ADD COLUMN scheduled_at timestamptz NULL;
ALTER TABLE forecasts ADD COLUMN quality_score numeric NULL;
ALTER TABLE forecasts ADD COLUMN data_source text NULL;
ALTER TABLE forecasts ADD COLUMN created_at timestamptz NOT NULL DEFAULT now();
ALTER TABLE orders ADD COLUMN status text NOT NULL DEFAULT 'recommended';
ALTER TABLE orders ADD COLUMN amount_krw int NULL;
ALTER TABLE orders ADD COLUMN idempotency_key text NULL;
ALTER TABLE locations ADD COLUMN source_ref text NULL;
ALTER TABLE locations ADD COLUMN created_at timestamptz NOT NULL DEFAULT now();
ALTER TABLE pending_writes ADD COLUMN actor_id text NULL;
ALTER TABLE pending_writes ADD COLUMN store_id uuid NULL;
ALTER TABLE pending_writes ADD COLUMN risk_tier text NULL;
ALTER TABLE pending_writes ADD COLUMN idempotency_key text NULL;
ALTER TABLE pending_writes ADD COLUMN preview_hash text NULL;
ALTER TABLE pending_writes ADD COLUMN decided_by text NULL;
ALTER TABLE pending_writes ADD COLUMN decided_at timestamptz NULL;
ALTER TABLE pending_writes ADD CONSTRAINT pending_writes_product_proposal_status_check
  CHECK (kind <> 'product_proposal' OR status IN ('accepted','pending','approved','rejected'));
ALTER TABLE pending_writes ADD CONSTRAINT pending_writes_store_fk
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id);
ALTER TABLE graph_runs ADD COLUMN store_id uuid NULL;
ALTER TABLE graph_runs ADD CONSTRAINT graph_runs_store_fk
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id);
ALTER TABLE approval_requests ADD COLUMN store_id uuid NULL;
ALTER TABLE approval_requests ADD CONSTRAINT approval_requests_store_fk
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id);
CREATE UNIQUE INDEX pending_writes_idempotency_unique
  ON pending_writes (tenant_id, idempotency_key)
  WHERE idempotency_key IS NOT NULL;

CREATE OR REPLACE FUNCTION app.restrict_product_proposal_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF TG_OP = 'INSERT' AND NEW.kind = 'product_proposal' THEN
    IF NEW.status NOT IN ('accepted','pending')
       OR NEW.decided_by IS NOT NULL OR NEW.decided_at IS NOT NULL
    THEN
      RAISE EXCEPTION 'product proposal must start accepted or pending without a decision'
        USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
  END IF;
  IF TG_OP = 'UPDATE' AND OLD.kind IS DISTINCT FROM 'product_proposal'
     AND NEW.kind = 'product_proposal'
  THEN
    RAISE EXCEPTION 'existing rows cannot become product proposals'
      USING ERRCODE = 'check_violation';
  END IF;
  IF OLD.kind = 'product_proposal' THEN
    IF ROW(NEW.id, NEW.tenant_id, NEW.store_id, NEW.kind, NEW.target, NEW.diff, NEW.proposer,
           NEW.rationale, NEW.created_at, NEW.actor_id, NEW.risk_tier,
           NEW.idempotency_key, NEW.preview_hash)
       IS DISTINCT FROM
       ROW(OLD.id, OLD.tenant_id, OLD.store_id, OLD.kind, OLD.target, OLD.diff, OLD.proposer,
           OLD.rationale, OLD.created_at, OLD.actor_id, OLD.risk_tier,
           OLD.idempotency_key, OLD.preview_hash)
    THEN
      RAISE EXCEPTION 'product proposal preview is immutable'
        USING ERRCODE = 'check_violation';
    END IF;
    IF OLD.status <> 'pending'
       AND ROW(NEW.status, NEW.decided_by, NEW.decided_at)
         IS DISTINCT FROM ROW(OLD.status, OLD.decided_by, OLD.decided_at)
    THEN
      RAISE EXCEPTION 'terminal or accepted product proposal is immutable'
        USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.status IS DISTINCT FROM OLD.status
       AND NOT (OLD.status = 'pending' AND NEW.status IN ('approved','rejected'))
    THEN
      RAISE EXCEPTION 'invalid product proposal state transition'
        USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.status = 'pending'
       AND (NEW.decided_by IS NOT NULL OR NEW.decided_at IS NOT NULL)
    THEN
      RAISE EXCEPTION 'pending product proposal cannot have decision metadata'
        USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.status IN ('approved','rejected')
       AND (NEW.decided_by IS NULL OR NEW.decided_at IS NULL)
    THEN
      RAISE EXCEPTION 'product proposal decision requires actor and timestamp'
        USING ERRCODE = 'check_violation';
    END IF;
  END IF;
  RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION app.restrict_product_proposal_update() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.restrict_product_proposal_update() TO app;
DROP TRIGGER IF EXISTS restrict_product_proposal_update ON pending_writes;
CREATE TRIGGER restrict_product_proposal_update
  BEFORE INSERT OR UPDATE ON pending_writes
  FOR EACH ROW EXECUTE FUNCTION app.restrict_product_proposal_update();

CREATE OR REPLACE FUNCTION app.restrict_graph_run_store_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF NEW.store_id IS DISTINCT FROM OLD.store_id THEN
    RAISE EXCEPTION 'graph run store scope is immutable'
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION app.restrict_graph_run_store_update() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.restrict_graph_run_store_update() TO app;
DROP TRIGGER IF EXISTS restrict_graph_run_store_update ON graph_runs;
CREATE TRIGGER restrict_graph_run_store_update
  BEFORE UPDATE ON graph_runs
  FOR EACH ROW EXECUTE FUNCTION app.restrict_graph_run_store_update();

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
         NEW.idempotency_key, NEW.created_at)
     IS DISTINCT FROM
     ROW(OLD.id, OLD.tenant_id, OLD.store_id, OLD.run_id, OLD.tool_call_id,
         OLD.requester_actor_id, OLD.required_role, OLD.action_risk_tier,
         OLD.target_kind, OLD.target_id, OLD.action_hash, OLD.preview_hash,
         OLD.idempotency_key, OLD.created_at)
  THEN
    RAISE EXCEPTION 'approval request envelope is immutable'
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION app.restrict_approval_envelope_update() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.restrict_approval_envelope_update() TO app;
DROP TRIGGER IF EXISTS restrict_approval_envelope_update ON approval_requests;
CREATE TRIGGER restrict_approval_envelope_update
  BEFORE UPDATE ON approval_requests
  FOR EACH ROW EXECUTE FUNCTION app.restrict_approval_envelope_update();

DO $$
DECLARE
  t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'tenant_memberships','tenant_policies','break_glass_grants','consent_records',
    'notification_deliveries','pos_connections','pos_webhook_events',
    'eval_datasets','eval_runs','model_versions','promotion_decisions','automation_inbox',
    'social_posts','customer_segments','store_metrics','inventory_items',
    'franchise_roadmaps','tax_review_packages','staff_tasks','inquiry_threads'
  ]
  LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($policy$
      CREATE POLICY tenant_isolation ON %I
        FOR ALL
        TO app
        USING      (tenant_id = app.current_tenant_id())
        WITH CHECK (tenant_id = app.current_tenant_id())
    $policy$, t);
    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON %I TO app', t);
  END LOOP;
END
$$;

-- 기존 Phase 1 테이블에도 JWT-direct 경로를 additive policy로 연다.
DO $$
DECLARE
  t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'stores','users','staff','manual_checks','shifts','sales','telemetry','autonomy_state',
    'labor_calcs','grant_applications','reviews','review_replies','campaigns','orders',
    'forecasts','locations','sessions','messages','audit_log','work_sessions',
    'attendance_records','payslips','rendered_results','payment_obligations','sales_snapshots',
    'graph_runs','graph_checkpoints','approval_requests','graph_resumes','outbox','driver_calls'
  ]
  LOOP
    IF EXISTS (
      SELECT 1 FROM pg_policies
      WHERE schemaname = 'public' AND tablename = t AND policyname = 'tenant_isolation'
    ) THEN
      EXECUTE format('ALTER POLICY tenant_isolation ON %I TO app', t);
    END IF;
    EXECUTE format($policy$
      CREATE POLICY tenant_jwt_isolation ON %I
        FOR ALL
        TO app
        USING      (tenant_id = app.current_tenant_id())
        WITH CHECK (tenant_id = app.current_tenant_id())
    $policy$, t);
  END LOOP;
END
$$;

CREATE POLICY tenant_jwt_self ON tenants
  FOR ALL
  TO app
  USING      (id = app.current_tenant_id())
  WITH CHECK (id = app.current_tenant_id());
ALTER POLICY tenant_self ON tenants TO app;

DO $$
DECLARE
  t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['pending_writes','grants_catalog','labor_rate_set','holiday_calendar']
  LOOP
    EXECUTE format('ALTER POLICY tenant_or_global_read ON %I TO app', t);
    EXECUTE format('ALTER POLICY tenant_insert ON %I TO app', t);
    EXECUTE format('ALTER POLICY tenant_update ON %I TO app', t);
    EXECUTE format('ALTER POLICY tenant_delete ON %I TO app', t);
    EXECUTE format($policy$
      CREATE POLICY tenant_jwt_global_read ON %I
        FOR SELECT
        TO app
        USING (tenant_id = app.current_tenant_id() OR tenant_id IS NULL)
    $policy$, t);
    EXECUTE format($policy$
      CREATE POLICY tenant_jwt_insert ON %I
        FOR INSERT TO app WITH CHECK (tenant_id = app.current_tenant_id())
    $policy$, t);
    EXECUTE format($policy$
      CREATE POLICY tenant_jwt_update ON %I
        FOR UPDATE
        TO app
        USING (tenant_id = app.current_tenant_id())
        WITH CHECK (tenant_id = app.current_tenant_id())
    $policy$, t);
    EXECUTE format($policy$
      CREATE POLICY tenant_jwt_delete ON %I
        FOR DELETE TO app USING (tenant_id = app.current_tenant_id())
    $policy$, t);
  END LOOP;
END
$$;

-- Data API에는 현장 사용자 self-service 표면만 노출한다. 제어면/평가/시크릿 테이블은 app role 전용.
GRANT SELECT ON tenant_memberships TO authenticated;
GRANT SELECT, INSERT ON consent_records TO authenticated;
GRANT SELECT, INSERT, UPDATE ON staff_tasks TO authenticated;
GRANT SELECT, INSERT ON inquiry_threads TO authenticated;
GRANT SELECT ON notification_deliveries TO authenticated;

CREATE POLICY membership_self_read ON tenant_memberships
  FOR SELECT TO authenticated
  USING (
    tenant_id = app.current_tenant_id()
    AND user_id = app.current_actor_id()
  );

CREATE POLICY consent_self_read ON consent_records
  FOR SELECT TO authenticated
  USING (
    tenant_id = app.current_tenant_id()
    AND subject_id = app.current_actor_id()
  );
CREATE POLICY consent_self_insert ON consent_records
  FOR INSERT TO authenticated
  WITH CHECK (
    tenant_id = app.current_tenant_id()
    AND subject_id = app.current_actor_id()
  );

CREATE POLICY staff_task_direct_read ON staff_tasks
  FOR SELECT TO authenticated
  USING (
    tenant_id = app.current_tenant_id()
    AND (
      (
        app.current_actor_role() IN ('owner','hq_admin')
        AND EXISTS (
          SELECT 1 FROM tenant_memberships membership
          WHERE membership.tenant_id = staff_tasks.tenant_id
            AND membership.user_id = app.current_actor_id()
            AND membership.role = app.current_actor_role()
            AND membership.status = 'active'
        )
      )
      OR (
        app.current_actor_role() = 'store_manager'
        AND EXISTS (
          SELECT 1 FROM tenant_memberships membership
          WHERE membership.tenant_id = staff_tasks.tenant_id
            AND membership.store_id = staff_tasks.store_id
            AND membership.user_id = app.current_actor_id()
            AND membership.role = 'store_manager'
            AND membership.status = 'active'
        )
      )
      OR (
        app.current_actor_role() = 'staff'
        AND assignee_id = app.current_actor_id()
        AND EXISTS (
          SELECT 1 FROM tenant_memberships membership
          WHERE membership.tenant_id = staff_tasks.tenant_id
            AND membership.store_id = staff_tasks.store_id
            AND membership.user_id = app.current_actor_id()
            AND membership.role = 'staff'
            AND membership.status = 'active'
        )
      )
    )
  );
CREATE POLICY staff_task_direct_insert ON staff_tasks
  FOR INSERT TO authenticated
  WITH CHECK (
    tenant_id = app.current_tenant_id()
    AND (
      (
        app.current_actor_role() IN ('owner','hq_admin')
        AND EXISTS (
          SELECT 1 FROM tenant_memberships membership
          WHERE membership.tenant_id = staff_tasks.tenant_id
            AND membership.user_id = app.current_actor_id()
            AND membership.role = app.current_actor_role()
            AND membership.status = 'active'
        )
      )
      OR (
        app.current_actor_role() = 'store_manager'
        AND EXISTS (
          SELECT 1 FROM tenant_memberships membership
          WHERE membership.tenant_id = staff_tasks.tenant_id
            AND membership.store_id = staff_tasks.store_id
            AND membership.user_id = app.current_actor_id()
            AND membership.role = 'store_manager'
            AND membership.status = 'active'
        )
      )
    )
  );
CREATE POLICY staff_task_direct_update ON staff_tasks
  FOR UPDATE TO authenticated
  USING (
    tenant_id = app.current_tenant_id()
    AND (
      (
        app.current_actor_role() IN ('owner','hq_admin')
        AND EXISTS (
          SELECT 1 FROM tenant_memberships membership
          WHERE membership.tenant_id = staff_tasks.tenant_id
            AND membership.user_id = app.current_actor_id()
            AND membership.role = app.current_actor_role()
            AND membership.status = 'active'
        )
      )
      OR (
        app.current_actor_role() = 'store_manager'
        AND EXISTS (
          SELECT 1 FROM tenant_memberships membership
          WHERE membership.tenant_id = staff_tasks.tenant_id
            AND membership.store_id = staff_tasks.store_id
            AND membership.user_id = app.current_actor_id()
            AND membership.role = 'store_manager'
            AND membership.status = 'active'
        )
      )
      OR (
        app.current_actor_role() = 'staff'
        AND assignee_id = app.current_actor_id()
        AND EXISTS (
          SELECT 1 FROM tenant_memberships membership
          WHERE membership.tenant_id = staff_tasks.tenant_id
            AND membership.store_id = staff_tasks.store_id
            AND membership.user_id = app.current_actor_id()
            AND membership.role = 'staff'
            AND membership.status = 'active'
        )
      )
    )
  )
  WITH CHECK (
    tenant_id = app.current_tenant_id()
    AND (
      (
        app.current_actor_role() IN ('owner','hq_admin')
        AND EXISTS (
          SELECT 1 FROM tenant_memberships membership
          WHERE membership.tenant_id = staff_tasks.tenant_id
            AND membership.user_id = app.current_actor_id()
            AND membership.role = app.current_actor_role()
            AND membership.status = 'active'
        )
      )
      OR (
        app.current_actor_role() = 'store_manager'
        AND EXISTS (
          SELECT 1 FROM tenant_memberships membership
          WHERE membership.tenant_id = staff_tasks.tenant_id
            AND membership.store_id = staff_tasks.store_id
            AND membership.user_id = app.current_actor_id()
            AND membership.role = 'store_manager'
            AND membership.status = 'active'
        )
      )
      OR (
        app.current_actor_role() = 'staff'
        AND assignee_id = app.current_actor_id()
        AND EXISTS (
          SELECT 1 FROM tenant_memberships membership
          WHERE membership.tenant_id = staff_tasks.tenant_id
            AND membership.store_id = staff_tasks.store_id
            AND membership.user_id = app.current_actor_id()
            AND membership.role = 'staff'
            AND membership.status = 'active'
        )
      )
    )
  );

CREATE OR REPLACE FUNCTION app.restrict_staff_task_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF app.current_actor_role() = 'staff'
    AND ROW(NEW.id, NEW.tenant_id, NEW.store_id, NEW.assignee_id, NEW.title, NEW.due_at)
      IS DISTINCT FROM
      ROW(OLD.id, OLD.tenant_id, OLD.store_id, OLD.assignee_id, OLD.title, OLD.due_at)
  THEN
    RAISE EXCEPTION 'staff may only update task status and evidence_ref'
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION app.restrict_staff_task_update() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.restrict_staff_task_update() TO app, authenticated;
DROP TRIGGER IF EXISTS restrict_staff_task_update ON staff_tasks;
CREATE TRIGGER restrict_staff_task_update
  BEFORE UPDATE ON staff_tasks
  FOR EACH ROW EXECUTE FUNCTION app.restrict_staff_task_update();

-- ponytail: inquiry_threads has no store_id; add store scoping when its routing model gains one.
CREATE POLICY inquiry_self_read ON inquiry_threads
  FOR SELECT TO authenticated
  USING (
    tenant_id = app.current_tenant_id()
    AND (
      actor_id = app.current_actor_id()
      OR (
        app.current_actor_role() IN ('owner','hq_admin','store_manager')
        AND EXISTS (
          SELECT 1 FROM tenant_memberships membership
          WHERE membership.tenant_id = inquiry_threads.tenant_id
            AND membership.user_id = app.current_actor_id()
            AND membership.role = app.current_actor_role()
            AND membership.status = 'active'
        )
      )
    )
  );
CREATE POLICY inquiry_self_insert ON inquiry_threads
  FOR INSERT TO authenticated
  WITH CHECK (
    tenant_id = app.current_tenant_id()
    AND actor_id = app.current_actor_id()
  );

CREATE POLICY notification_self_read ON notification_deliveries
  FOR SELECT TO authenticated
  USING (
    tenant_id = app.current_tenant_id()
    AND target_ref = app.current_actor_id()
  );
