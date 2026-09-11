-- PLAN_66 GOV-01~03 — consent history, store offboarding, and purge evidence.
--
-- This migration stores *references and decisions*, not legal text or invented
-- retention periods.  A terms row is usable only after an authorized operator
-- supplies an externally approved digest/reference.  Offboarding and purge
-- records are ledgers: the current status is convenient projection state while
-- event/item rows preserve what was requested and what was observed.

CREATE TABLE consent_term_revisions (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  purpose text NOT NULL CHECK (length(btrim(purpose)) BETWEEN 1 AND 200),
  channel text NOT NULL CHECK (length(btrim(channel)) BETWEEN 1 AND 100),
  version text NOT NULL CHECK (length(btrim(version)) BETWEEN 1 AND 100),
  content_digest text NOT NULL CHECK (content_digest ~ '^[0-9a-f]{64}$'),
  source_ref text NOT NULL CHECK (length(btrim(source_ref)) BETWEEN 1 AND 500),
  approval_ref text NOT NULL CHECK (length(btrim(approval_ref)) BETWEEN 1 AND 500),
  approval_state text NOT NULL CHECK (approval_state IN ('approved', 'retired')),
  approved_by text NOT NULL CHECK (length(btrim(approved_by)) BETWEEN 1 AND 200),
  approved_at timestamptz NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, purpose, channel, version)
);

CREATE INDEX consent_term_revisions_lookup_idx
  ON consent_term_revisions (tenant_id, purpose, channel, approval_state, version);

CREATE TABLE consent_event_history (
  event_id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  subject_id text NOT NULL CHECK (length(btrim(subject_id)) BETWEEN 1 AND 200),
  purpose text NOT NULL CHECK (length(btrim(purpose)) BETWEEN 1 AND 200),
  channel text NOT NULL CHECK (length(btrim(channel)) BETWEEN 1 AND 100),
  terms_version text NOT NULL CHECK (length(btrim(terms_version)) BETWEEN 1 AND 100),
  event_type text NOT NULL CHECK (event_type IN ('granted', 'revoked', 'objected')),
  actor_id text NOT NULL CHECK (length(btrim(actor_id)) BETWEEN 1 AND 200),
  occurred_at timestamptz NOT NULL DEFAULT now(),
  idempotency_key text NOT NULL CHECK (length(btrim(idempotency_key)) BETWEEN 1 AND 200),
  UNIQUE (tenant_id, idempotency_key),
  UNIQUE (tenant_id, event_id),
  FOREIGN KEY (tenant_id, purpose, channel, terms_version)
    REFERENCES consent_term_revisions (tenant_id, purpose, channel, version)
);

CREATE INDEX consent_event_history_subject_idx
  ON consent_event_history (tenant_id, subject_id, purpose, channel, occurred_at, event_id);

CREATE TABLE consent_current_projection (
  tenant_id uuid NOT NULL REFERENCES tenants,
  subject_id text NOT NULL CHECK (length(btrim(subject_id)) BETWEEN 1 AND 200),
  purpose text NOT NULL CHECK (length(btrim(purpose)) BETWEEN 1 AND 200),
  channel text NOT NULL CHECK (length(btrim(channel)) BETWEEN 1 AND 100),
  status text NOT NULL CHECK (status IN ('granted', 'revoked', 'objected')),
  terms_version text NOT NULL,
  event_id uuid NOT NULL,
  recorded_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id, subject_id, purpose, channel),
  FOREIGN KEY (tenant_id, event_id) REFERENCES consent_event_history (tenant_id, event_id)
);

CREATE OR REPLACE FUNCTION app.project_consent_event()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  INSERT INTO public.consent_current_projection
    (tenant_id, subject_id, purpose, channel, status, terms_version, event_id, recorded_at)
  VALUES
    (NEW.tenant_id, NEW.subject_id, NEW.purpose, NEW.channel, NEW.event_type,
     NEW.terms_version, NEW.event_id, NEW.occurred_at)
  ON CONFLICT (tenant_id, subject_id, purpose, channel) DO UPDATE
    SET status = EXCLUDED.status,
        terms_version = EXCLUDED.terms_version,
        event_id = EXCLUDED.event_id,
        recorded_at = EXCLUDED.recorded_at
    WHERE public.consent_current_projection.recorded_at < EXCLUDED.recorded_at
       OR (public.consent_current_projection.recorded_at = EXCLUDED.recorded_at
           AND public.consent_current_projection.event_id < EXCLUDED.event_id);
  RETURN NEW;
END;
$$;

CREATE TRIGGER consent_event_history_projection_trigger
  AFTER INSERT ON consent_event_history
  FOR EACH ROW EXECUTE FUNCTION app.project_consent_event();

CREATE TABLE store_offboarding_requests (
  request_id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  requested_by text NOT NULL CHECK (length(btrim(requested_by)) BETWEEN 1 AND 200),
  authority_ref text NOT NULL CHECK (length(btrim(authority_ref)) BETWEEN 1 AND 500),
  effective_at timestamptz NOT NULL,
  return_cutoff_at timestamptz NOT NULL,
  return_scope jsonb NOT NULL CHECK (jsonb_typeof(return_scope) = 'array'),
  excluded_scope jsonb NOT NULL CHECK (jsonb_typeof(excluded_scope) = 'array'),
  manifest_digest text NOT NULL CHECK (manifest_digest ~ '^[0-9a-f]{64}$'),
  status text NOT NULL CHECK (status IN
    ('requested', 'approved', 'effective', 'exported', 'purging', 'completed', 'cancelled', 'failed')),
  return_artifact_ref text NULL,
  requested_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores (tenant_id, id),
  UNIQUE (tenant_id, request_id),
  CONSTRAINT offboarding_return_cutoff_not_after_effective
    CHECK (return_cutoff_at <= effective_at)
);

CREATE UNIQUE INDEX store_offboarding_active_store_idx
  ON store_offboarding_requests (tenant_id, store_id)
  WHERE status IN ('requested', 'approved', 'effective', 'exported', 'purging');

CREATE TABLE store_offboarding_events (
  event_id uuid PRIMARY KEY,
  request_id uuid NOT NULL,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  event_type text NOT NULL CHECK (event_type IN
    ('requested', 'approved', 'effective', 'exported', 'purging', 'completed', 'cancelled', 'failed')),
  actor_id text NOT NULL CHECK (length(btrim(actor_id)) BETWEEN 1 AND 200),
  detail jsonb NOT NULL DEFAULT '{}'::jsonb,
  occurred_at timestamptz NOT NULL DEFAULT now(),
  idempotency_key text NOT NULL CHECK (length(btrim(idempotency_key)) BETWEEN 1 AND 200),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, request_id)
    REFERENCES store_offboarding_requests (tenant_id, request_id),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores (tenant_id, id)
);

CREATE TABLE store_offboarding_manifest_items (
  item_id uuid PRIMARY KEY,
  request_id uuid NOT NULL,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  resource_kind text NOT NULL CHECK (length(btrim(resource_kind)) BETWEEN 1 AND 100),
  resource_table text NOT NULL CHECK (length(btrim(resource_table)) BETWEEN 1 AND 100),
  row_count bigint NOT NULL CHECK (row_count >= 0),
  included boolean NOT NULL,
  reason text NOT NULL CHECK (length(btrim(reason)) BETWEEN 1 AND 500),
  observed_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores (tenant_id, id),
  FOREIGN KEY (tenant_id, request_id)
    REFERENCES store_offboarding_requests (tenant_id, request_id),
  UNIQUE (request_id, resource_kind)
);

CREATE INDEX store_offboarding_manifest_lookup_idx
  ON store_offboarding_manifest_items (tenant_id, store_id, request_id, resource_kind);

CREATE TABLE governance_purge_requests (
  request_id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  scope_kind text NOT NULL CHECK (scope_kind IN ('store', 'tenant')),
  store_id uuid NULL,
  requested_by text NOT NULL CHECK (length(btrim(requested_by)) BETWEEN 1 AND 200),
  authority_ref text NOT NULL CHECK (length(btrim(authority_ref)) BETWEEN 1 AND 500),
  legal_hold_state text NOT NULL CHECK (legal_hold_state IN ('clear', 'held', 'unknown')),
  legal_hold_ref text NULL,
  manifest_digest text NOT NULL CHECK (manifest_digest ~ '^[0-9a-f]{64}$'),
  status text NOT NULL CHECK (status IN
    ('planned', 'approved', 'running', 'partial', 'completed', 'failed', 'cancelled')),
  requested_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores (tenant_id, id),
  UNIQUE (tenant_id, request_id),
  CONSTRAINT purge_scope_store_shape CHECK (
    (scope_kind = 'store' AND store_id IS NOT NULL)
    OR (scope_kind = 'tenant' AND store_id IS NULL)
  ),
  CONSTRAINT purge_hold_reference_shape CHECK (
    legal_hold_state <> 'held' OR legal_hold_ref IS NOT NULL
  )
);

CREATE TABLE governance_purge_items (
  item_id uuid PRIMARY KEY,
  request_id uuid NOT NULL,
  tenant_id uuid NOT NULL REFERENCES tenants,
  scope_kind text NOT NULL CHECK (scope_kind IN ('store', 'tenant')),
  store_id uuid NULL,
  resource_kind text NOT NULL CHECK (length(btrim(resource_kind)) BETWEEN 1 AND 100),
  resource_ref text NOT NULL CHECK (length(btrim(resource_ref)) BETWEEN 1 AND 500),
  source_layer text NOT NULL CHECK (source_layer IN
    ('original', 'derived', 'index', 'checkpoint', 'trace', 'backup')),
  status text NOT NULL CHECK (status IN ('pending', 'completed', 'held', 'failed', 'skipped')),
  attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
  last_error text NULL,
  completed_at timestamptz NULL,
  updated_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores (tenant_id, id),
  FOREIGN KEY (tenant_id, request_id)
    REFERENCES governance_purge_requests (tenant_id, request_id),
  CONSTRAINT purge_item_scope_store_shape CHECK (
    (scope_kind = 'store' AND store_id IS NOT NULL)
    OR (scope_kind = 'tenant' AND store_id IS NULL)
  ),
  UNIQUE (request_id, resource_kind, resource_ref)
);

CREATE TABLE governance_purge_tombstones (
  tombstone_id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  scope_kind text NOT NULL CHECK (scope_kind IN ('store', 'tenant')),
  store_id uuid NULL,
  resource_kind text NOT NULL CHECK (length(btrim(resource_kind)) BETWEEN 1 AND 100),
  resource_ref text NOT NULL CHECK (length(btrim(resource_ref)) BETWEEN 1 AND 500),
  request_id uuid NOT NULL,
  purged_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE NULLS NOT DISTINCT (tenant_id, scope_kind, store_id, resource_kind, resource_ref),
  FOREIGN KEY (tenant_id, request_id)
    REFERENCES governance_purge_requests (tenant_id, request_id),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores (tenant_id, id),
  CONSTRAINT purge_tombstone_scope_store_shape CHECK (
    (scope_kind = 'store' AND store_id IS NOT NULL)
    OR (scope_kind = 'tenant' AND store_id IS NULL)
  )
);

CREATE TABLE governance_purge_reconciliations (
  reconciliation_id uuid PRIMARY KEY,
  request_id uuid NOT NULL,
  tenant_id uuid NOT NULL REFERENCES tenants,
  attempt_no integer NOT NULL CHECK (attempt_no >= 1),
  completed_count integer NOT NULL CHECK (completed_count >= 0),
  held_count integer NOT NULL CHECK (held_count >= 0),
  failed_count integer NOT NULL CHECK (failed_count >= 0),
  pending_count integer NOT NULL CHECK (pending_count >= 0),
  total_count integer NOT NULL CHECK (total_count >= 0),
  status text NOT NULL CHECK (status IN ('completed', 'partial', 'failed')),
  manifest_digest text NOT NULL CHECK (manifest_digest ~ '^[0-9a-f]{64}$'),
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, request_id)
    REFERENCES governance_purge_requests (tenant_id, request_id),
  UNIQUE (request_id, attempt_no)
);

CREATE INDEX governance_purge_items_due_idx
  ON governance_purge_items (tenant_id, status, updated_at);

CREATE OR REPLACE FUNCTION app.reject_governance_mutation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  RAISE EXCEPTION '% is append-only; write a new event/item or reconciliation', TG_TABLE_NAME
    USING ERRCODE = 'restrict_violation';
END;
$$;

CREATE OR REPLACE FUNCTION app.reject_offboarded_store_write()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF NEW.tenant_id IS NULL OR NEW.store_id IS NULL THEN
    RETURN NEW;
  END IF;
  IF EXISTS (
    SELECT 1
      FROM public.store_offboarding_requests AS request
     WHERE request.tenant_id = NEW.tenant_id
       AND request.store_id::text = NEW.store_id::text
       AND request.effective_at <= now()
       AND request.status IN ('requested', 'approved', 'effective', 'exported', 'purging', 'completed')
  ) THEN
    RAISE EXCEPTION 'store is offboarding or closed; new store data is blocked'
      USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION app.reject_purged_resource_restore()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, app
AS $$
DECLARE
  candidate_ref text;
BEGIN
  IF NEW.tenant_id IS NULL THEN
    RETURN NEW;
  END IF;
  -- ``NEW`` is a polymorphic trigger record.  Reading a concrete field here
  -- makes inserts into tables without that field fail before the CASE can
  -- choose a branch, so use the JSON projection for the optional identifiers.
  candidate_ref := CASE
    WHEN TG_TABLE_NAME = 'okf_ingest_jobs' THEN to_jsonb(NEW)->>'track_id'
    WHEN TG_TABLE_NAME = 'graph_runs' THEN to_jsonb(NEW)->>'run_id'
    ELSE to_jsonb(NEW)->>'id'
  END;
  IF candidate_ref IS NOT NULL AND EXISTS (
    SELECT 1
      FROM public.governance_purge_tombstones AS tombstone
     WHERE tombstone.tenant_id = NEW.tenant_id
       AND tombstone.resource_ref = candidate_ref
       AND tombstone.resource_kind IN (TG_TABLE_NAME, 'restored:' || TG_TABLE_NAME)
  ) THEN
    RAISE EXCEPTION 'resource was previously purged; restore requires a new approved request'
      USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN NEW;
END;
$$;

CREATE TRIGGER consent_term_revisions_append_only
  BEFORE UPDATE OR DELETE ON consent_term_revisions
  FOR EACH ROW EXECUTE FUNCTION app.reject_governance_mutation();
CREATE TRIGGER consent_event_history_append_only
  BEFORE UPDATE OR DELETE ON consent_event_history
  FOR EACH ROW EXECUTE FUNCTION app.reject_governance_mutation();
CREATE TRIGGER store_offboarding_events_append_only
  BEFORE UPDATE OR DELETE ON store_offboarding_events
  FOR EACH ROW EXECUTE FUNCTION app.reject_governance_mutation();
CREATE TRIGGER store_offboarding_manifest_items_append_only
  BEFORE UPDATE OR DELETE ON store_offboarding_manifest_items
  FOR EACH ROW EXECUTE FUNCTION app.reject_governance_mutation();
CREATE TRIGGER governance_purge_tombstones_append_only
  BEFORE UPDATE OR DELETE ON governance_purge_tombstones
  FOR EACH ROW EXECUTE FUNCTION app.reject_governance_mutation();
CREATE TRIGGER governance_purge_reconciliations_append_only
  BEFORE UPDATE OR DELETE ON governance_purge_reconciliations
  FOR EACH ROW EXECUTE FUNCTION app.reject_governance_mutation();

-- Store-bound write fence.  The DO block keeps this migration compatible with
-- optional capability tables whose creation is controlled by an earlier plan.
DO $$
DECLARE
  target_table text;
BEGIN
  FOREACH target_table IN ARRAY ARRAY[
    'users', 'manual_checks', 'shifts', 'sales', 'labor_calcs', 'grant_applications',
    'reviews', 'review_replies', 'campaigns', 'orders', 'forecasts', 'sessions',
    'telemetry', 'graph_runs', 'approval_requests', 'pending_writes', 'staff_tasks',
    'operation_sessions', 'customer_cases', 'inventory_items', 'inventory_snapshots',
    'store_metrics', 'pos_connections', 'pos_webhook_events', 'okf_ingest_jobs',
    'redacted_summaries', 'notification_deliveries'
  ] LOOP
    IF to_regclass('public.' || target_table) IS NOT NULL
       AND EXISTS (
         SELECT 1 FROM information_schema.columns
          WHERE table_schema = 'public' AND information_schema.columns.table_name = target_table
            AND column_name IN ('tenant_id', 'store_id')
         GROUP BY information_schema.columns.table_name
         HAVING count(*) = 2
       ) THEN
      EXECUTE format(
        'DROP TRIGGER IF EXISTS %I ON public.%I',
        'store_offboarding_write_fence', target_table
      );
      EXECUTE format(
        'CREATE TRIGGER %I BEFORE INSERT OR UPDATE ON public.%I '
        'FOR EACH ROW EXECUTE FUNCTION app.reject_offboarded_store_write()',
        'store_offboarding_write_fence', target_table
      );
    END IF;
  END LOOP;
END
$$;

-- A restored row with the same stable identifier is rejected after a completed
-- purge.  This is a write fence; a backup restore still needs an operator to
-- replay the purge reconciliation before serving reads (GOV-03/REL-02).
DO $$
DECLARE
  target_table text;
BEGIN
  FOREACH target_table IN ARRAY ARRAY[
    'users', 'manual_checks', 'shifts', 'sales', 'labor_calcs', 'grant_applications',
    'reviews', 'review_replies', 'campaigns', 'orders', 'forecasts', 'sessions',
    'telemetry', 'graph_runs', 'approval_requests', 'pending_writes', 'staff_tasks',
    'operation_sessions', 'customer_cases', 'inventory_items', 'inventory_snapshots',
    'store_metrics', 'pos_connections', 'pos_webhook_events', 'okf_ingest_jobs',
    'redacted_summaries', 'notification_deliveries'
  ] LOOP
    IF to_regclass('public.' || target_table) IS NOT NULL
       AND EXISTS (
         SELECT 1 FROM information_schema.columns
          WHERE table_schema = 'public' AND information_schema.columns.table_name = target_table
            AND column_name = 'tenant_id'
       )
       AND EXISTS (
         SELECT 1 FROM information_schema.columns
          WHERE table_schema = 'public' AND information_schema.columns.table_name = target_table
            AND column_name IN ('id', 'track_id', 'run_id')
       ) THEN
      EXECUTE format(
        'DROP TRIGGER IF EXISTS %I ON public.%I',
        'purged_resource_restore_fence', target_table
      );
      EXECUTE format(
        'CREATE TRIGGER %I BEFORE INSERT OR UPDATE ON public.%I '
        'FOR EACH ROW EXECUTE FUNCTION app.reject_purged_resource_restore()',
        'purged_resource_restore_fence', target_table
      );
    END IF;
  END LOOP;
END
$$;

ALTER TABLE consent_term_revisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE consent_term_revisions FORCE ROW LEVEL SECURITY;
ALTER TABLE consent_event_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE consent_event_history FORCE ROW LEVEL SECURITY;
ALTER TABLE consent_current_projection ENABLE ROW LEVEL SECURITY;
ALTER TABLE consent_current_projection FORCE ROW LEVEL SECURITY;
ALTER TABLE store_offboarding_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE store_offboarding_requests FORCE ROW LEVEL SECURITY;
ALTER TABLE store_offboarding_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE store_offboarding_events FORCE ROW LEVEL SECURITY;
ALTER TABLE store_offboarding_manifest_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE store_offboarding_manifest_items FORCE ROW LEVEL SECURITY;
ALTER TABLE governance_purge_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE governance_purge_requests FORCE ROW LEVEL SECURITY;
ALTER TABLE governance_purge_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE governance_purge_items FORCE ROW LEVEL SECURITY;
ALTER TABLE governance_purge_tombstones ENABLE ROW LEVEL SECURITY;
ALTER TABLE governance_purge_tombstones FORCE ROW LEVEL SECURITY;
ALTER TABLE governance_purge_reconciliations ENABLE ROW LEVEL SECURITY;
ALTER TABLE governance_purge_reconciliations FORCE ROW LEVEL SECURITY;

DO $$
DECLARE
  table_name text;
BEGIN
  FOREACH table_name IN ARRAY ARRAY[
    'consent_term_revisions', 'consent_event_history', 'consent_current_projection',
    'store_offboarding_requests', 'store_offboarding_events', 'store_offboarding_manifest_items',
    'governance_purge_requests', 'governance_purge_items', 'governance_purge_tombstones',
    'governance_purge_reconciliations'
  ] LOOP
    EXECUTE format(
      'CREATE POLICY tenant_isolation ON public.%I FOR ALL TO app '
      'USING (tenant_id = app.current_tenant_id()) '
      'WITH CHECK (tenant_id = app.current_tenant_id())', table_name
    );
  END LOOP;
END
$$;

GRANT SELECT, INSERT ON consent_term_revisions TO app;
GRANT SELECT, INSERT ON consent_event_history TO app;
GRANT SELECT ON consent_current_projection TO app;
GRANT SELECT, INSERT, UPDATE ON store_offboarding_requests TO app;
GRANT SELECT, INSERT ON store_offboarding_events TO app;
GRANT SELECT, INSERT ON store_offboarding_manifest_items TO app;
GRANT SELECT, INSERT, UPDATE ON governance_purge_requests, governance_purge_items TO app;
GRANT SELECT, INSERT ON governance_purge_tombstones, governance_purge_reconciliations TO app;
REVOKE UPDATE, DELETE, TRUNCATE ON consent_term_revisions FROM app;
REVOKE UPDATE, DELETE, TRUNCATE ON consent_event_history FROM app;
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON consent_current_projection FROM app;
REVOKE UPDATE, DELETE, TRUNCATE ON store_offboarding_events FROM app;
REVOKE UPDATE, DELETE, TRUNCATE ON store_offboarding_manifest_items FROM app;
REVOKE UPDATE, DELETE, TRUNCATE ON governance_purge_tombstones FROM app;
REVOKE UPDATE, DELETE, TRUNCATE ON governance_purge_reconciliations FROM app;

COMMENT ON TABLE consent_term_revisions IS
  'GOV-01: externally approved consent version/digest/reference; legal wording is not generated here.';
COMMENT ON TABLE consent_event_history IS
  'GOV-01: append-only grant/revoke/object event history; idempotency is durable.';
COMMENT ON TABLE store_offboarding_manifest_items IS
  'GOV-02: immutable per-resource counts and inclusion reasons at the return cutoff.';
COMMENT ON TABLE governance_purge_tombstones IS
  'GOV-03: completed purge fence used to reject same-identity restore writes.';
