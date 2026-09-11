-- GOV-03: a caller's status is not deletion evidence. Only the bounded executor
-- and the existing OKF worker may write effect receipts (app can only read).
ALTER TABLE governance_purge_requests
  ADD COLUMN approved_by text,
  ADD COLUMN approval_ref text,
  ADD COLUMN approved_at timestamptz;

CREATE TABLE governance_purge_effects (
  effect_id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  request_id uuid NOT NULL,
  item_id uuid NOT NULL REFERENCES governance_purge_items,
  attempt_no integer NOT NULL CHECK (attempt_no > 0),
  outcome text NOT NULL CHECK (outcome IN ('completed','held','failed','pending')),
  verifier text NOT NULL,
  evidence jsonb NOT NULL CHECK (jsonb_typeof(evidence)='object'),
  observed_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id,request_id) REFERENCES governance_purge_requests(tenant_id,request_id),
  UNIQUE(item_id,attempt_no)
);
CREATE TABLE okf_purge_receipts (
  track_id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  doc_id text NOT NULL,
  store_id uuid,
  workspace text NOT NULL,
  completed_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX okf_purge_receipts_doc ON okf_purge_receipts(tenant_id,doc_id,completed_at);
ALTER TABLE governance_purge_effects ENABLE ROW LEVEL SECURITY;
ALTER TABLE governance_purge_effects FORCE ROW LEVEL SECURITY;
ALTER TABLE okf_purge_receipts ENABLE ROW LEVEL SECURITY;
ALTER TABLE okf_purge_receipts FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON governance_purge_effects FOR SELECT TO app
  USING(tenant_id=app.current_tenant_id());
CREATE POLICY tenant_isolation ON okf_purge_receipts FOR SELECT TO app
  USING(tenant_id=app.current_tenant_id());
GRANT SELECT ON governance_purge_effects,okf_purge_receipts TO app;
REVOKE INSERT ON governance_purge_tombstones FROM app;
CREATE TRIGGER governance_purge_effects_append_only BEFORE UPDATE OR DELETE ON governance_purge_effects
  FOR EACH ROW EXECUTE FUNCTION app.reject_governance_mutation();
CREATE TRIGGER okf_purge_receipts_append_only BEFORE UPDATE OR DELETE ON okf_purge_receipts
  FOR EACH ROW EXECUTE FUNCTION app.reject_governance_mutation();

-- Old labels had no receipt and cannot remain successful projections.
UPDATE governance_purge_items SET status='pending',completed_at=NULL,
  last_error='legacy_completion_without_verified_effect'
  WHERE status IN ('completed','skipped');
UPDATE governance_purge_requests SET status='partial'
  WHERE status='completed';

CREATE OR REPLACE FUNCTION app.require_purge_effect()
RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF TG_OP='INSERT' AND EXISTS(SELECT 1 FROM public.governance_purge_requests r
    WHERE r.request_id=NEW.request_id AND r.approved_at IS NOT NULL) THEN
    RAISE EXCEPTION 'approved purge manifest cannot be extended' USING ERRCODE='restrict_violation';
  END IF;
  IF TG_OP='UPDATE' AND ROW(NEW.request_id,NEW.tenant_id,NEW.scope_kind,NEW.store_id,
      NEW.resource_kind,NEW.resource_ref,NEW.source_layer) IS DISTINCT FROM
      ROW(OLD.request_id,OLD.tenant_id,OLD.scope_kind,OLD.store_id,
      OLD.resource_kind,OLD.resource_ref,OLD.source_layer) THEN
    RAISE EXCEPTION 'purge manifest items are immutable' USING ERRCODE='restrict_violation';
  END IF;
  IF NEW.status IN ('completed','skipped') AND NOT EXISTS (
    SELECT 1 FROM public.governance_purge_effects e WHERE e.item_id=NEW.item_id
      AND e.tenant_id=NEW.tenant_id AND e.request_id=NEW.request_id
      AND e.attempt_no=NEW.attempts AND e.outcome='completed'
  ) THEN
    RAISE EXCEPTION 'completed purge requires server verified effect' USING ERRCODE='restrict_violation';
  END IF;
  RETURN NEW;
END $$;

-- Data-only restore can bypass INSERT triggers. Keep verified erased local
-- rows invisible to the app until the privileged reconciler re-deletes them.
CREATE INDEX governance_purge_items_resource_idx
  ON governance_purge_items(tenant_id,resource_kind,resource_ref);
DO $$
DECLARE target_table text; resource_kind text;
BEGIN
  FOREACH target_table IN ARRAY ARRAY['sales','forecasts','telemetry','redacted_summaries'] LOOP
    resource_kind := CASE target_table WHEN 'redacted_summaries' THEN 'redacted_summary'
      ELSE target_table END;
    EXECUTE format(
      'CREATE POLICY verified_purge_read_fence ON public.%I AS RESTRICTIVE FOR SELECT TO app '
      'USING(NOT EXISTS(SELECT 1 FROM public.governance_purge_items i '
      'JOIN public.governance_purge_effects e ON e.item_id=i.item_id '
      'WHERE i.tenant_id=%I.tenant_id AND i.resource_kind=%L '
      'AND i.resource_ref=%I.id::text '
      'AND (i.scope_kind=''tenant'' OR i.store_id=%I.store_id) AND e.outcome=''completed''))',
      target_table,target_table,resource_kind,target_table,target_table
    );
  END LOOP;
END $$;
CREATE TRIGGER governance_purge_item_requires_effect BEFORE INSERT OR UPDATE ON governance_purge_items
  FOR EACH ROW EXECUTE FUNCTION app.require_purge_effect();

CREATE OR REPLACE FUNCTION app.preserve_purge_approval()
RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF ROW(NEW.tenant_id,NEW.scope_kind,NEW.store_id,NEW.authority_ref,NEW.legal_hold_state,
      NEW.legal_hold_ref,NEW.manifest_digest,NEW.requested_by) IS DISTINCT FROM
      ROW(OLD.tenant_id,OLD.scope_kind,OLD.store_id,OLD.authority_ref,OLD.legal_hold_state,
      OLD.legal_hold_ref,OLD.manifest_digest,OLD.requested_by)
    OR (OLD.approved_at IS NOT NULL AND ROW(NEW.approved_at,NEW.approved_by,NEW.approval_ref)
      IS DISTINCT FROM ROW(OLD.approved_at,OLD.approved_by,OLD.approval_ref)) THEN
    RAISE EXCEPTION 'purge scope and approval are immutable; create a new request' USING ERRCODE='restrict_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER governance_purge_approval_immutable BEFORE UPDATE ON governance_purge_requests
  FOR EACH ROW EXECUTE FUNCTION app.preserve_purge_approval();

-- Existing rows must be able to settle/cancel after offboarding. Do not allow
-- progression into execution or changes to the resource's tenant/store scope.
CREATE OR REPLACE FUNCTION app.reject_offboarded_store_write()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
DECLARE next_status text := to_jsonb(NEW)->>'status';
BEGIN
  IF NEW.tenant_id IS NULL OR NEW.store_id IS NULL THEN RETURN NEW; END IF;
  IF NOT EXISTS (SELECT 1 FROM public.store_offboarding_requests r
    WHERE r.tenant_id=NEW.tenant_id AND r.store_id::text=NEW.store_id::text
      AND r.effective_at<=now() AND r.status IN ('approved','effective','exported','purging','completed'))
  THEN RETURN NEW; END IF;
  IF TG_OP='UPDATE' AND NEW.tenant_id=OLD.tenant_id
      AND NEW.store_id IS NOT DISTINCT FROM OLD.store_id AND (
    (TG_TABLE_NAME='graph_runs' AND next_status IN
      ('cancelling','cancelled','completed','failed','timed_out','budget_exhausted','approval_rejected','policy_denied','model_blocked','policy_drift'))
    OR (TG_TABLE_NAME='pending_writes' AND next_status='rejected')
    OR (TG_TABLE_NAME='approval_requests' AND next_status IN ('rejected','expired','cancelled'))
    OR (TG_TABLE_NAME='okf_ingest_jobs' AND next_status IN ('purge_pending','purging'))
    OR (TG_TABLE_NAME='notification_deliveries' AND next_status IN ('sent','failed','cancelled'))
  ) THEN RETURN NEW; END IF;
  RAISE EXCEPTION 'store is offboarding or closed; new store data is blocked' USING ERRCODE='restrict_violation';
END $$;

CREATE OR REPLACE FUNCTION app.reject_purged_resource_restore()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
DECLARE candidate_ref text; candidate_kind text; candidate_store text;
BEGIN
  candidate_ref := CASE WHEN TG_TABLE_NAME='okf_ingest_jobs' THEN to_jsonb(NEW)->>'doc_id'
    WHEN TG_TABLE_NAME='graph_runs' THEN to_jsonb(NEW)->>'run_id' ELSE to_jsonb(NEW)->>'id' END;
  candidate_kind := CASE TG_TABLE_NAME WHEN 'redacted_summaries' THEN 'redacted_summary'
    WHEN 'okf_ingest_jobs' THEN 'knowledge_index' WHEN 'graph_runs' THEN 'runtime_run'
    ELSE TG_TABLE_NAME END;
  candidate_store := to_jsonb(NEW)->>'store_id';
  IF EXISTS(SELECT 1 FROM public.governance_purge_tombstones t
    WHERE t.tenant_id=NEW.tenant_id AND t.resource_ref=candidate_ref
      AND t.resource_kind=candidate_kind
      AND (t.scope_kind='tenant' OR t.store_id::text=candidate_store)
      AND EXISTS(SELECT 1 FROM public.governance_purge_items i
        JOIN public.governance_purge_effects e ON e.item_id=i.item_id
        WHERE i.tenant_id=t.tenant_id AND i.resource_kind=t.resource_kind
          AND i.resource_ref=t.resource_ref AND i.scope_kind=t.scope_kind
          AND i.store_id IS NOT DISTINCT FROM t.store_id AND e.outcome='completed')) THEN
    RAISE EXCEPTION 'resource was previously purged; restore is blocked' USING ERRCODE='restrict_violation';
  END IF;
  -- Once an approved document purge is enqueued it cannot be revived by the
  -- normal idempotent upload path while the worker is deleting its index.
  IF TG_TABLE_NAME='okf_ingest_jobs' AND EXISTS(
    SELECT 1 FROM public.governance_purge_items i
    JOIN public.governance_purge_requests r ON r.request_id=i.request_id
    WHERE i.tenant_id=NEW.tenant_id AND i.resource_ref=candidate_ref
      AND i.resource_kind='knowledge_index' AND r.approved_at IS NOT NULL
      AND r.status<>'cancelled'
      AND (i.scope_kind='tenant' OR i.store_id::text=candidate_store)
  ) AND to_jsonb(NEW)->>'status' NOT IN ('purge_pending','purging') THEN
    RAISE EXCEPTION 'document has approved governance purge' USING ERRCODE='restrict_violation';
  END IF;
  RETURN NEW;
END $$;
