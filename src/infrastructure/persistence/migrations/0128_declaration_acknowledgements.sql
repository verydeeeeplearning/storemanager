-- HQ02: explicit distribution receipt by a verified, currently active member.
-- This ledger is separate from standard confirmation and operation execution.
CREATE TABLE declaration_acknowledgements (
  tenant_id uuid NOT NULL,
  receipt_id uuid NOT NULL,
  distribution_id uuid NOT NULL,
  store_id uuid NOT NULL,
  actor_id text NOT NULL CHECK (length(btrim(actor_id)) BETWEEN 1 AND 200),
  actor_role text NOT NULL CHECK (actor_role IN ('owner','hq_admin','store_manager','staff')),
  -- Historical authority snapshot: intentionally no mutable-membership FK.
  membership_id uuid NOT NULL,
  membership_store_id uuid NULL,
  confirmed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  content_sha256 text NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
  PRIMARY KEY (tenant_id,receipt_id),
  UNIQUE (tenant_id,distribution_id,store_id,actor_id),
  FOREIGN KEY (tenant_id,distribution_id,store_id)
    REFERENCES declaration_distribution_targets(tenant_id,distribution_id,store_id)
);
CREATE INDEX declaration_acknowledgements_history_idx
  ON declaration_acknowledgements(tenant_id,distribution_id,store_id,confirmed_at DESC,receipt_id DESC);
CREATE INDEX declaration_distributions_page_idx
  ON declaration_distributions(tenant_id,distributed_at DESC,distribution_id DESC);
CREATE INDEX declaration_distribution_targets_inbox_idx
  ON declaration_distribution_targets(tenant_id,store_id,distribution_id);

ALTER TABLE declaration_acknowledgements ENABLE ROW LEVEL SECURITY;
ALTER TABLE declaration_acknowledgements FORCE ROW LEVEL SECURITY;
CREATE POLICY declaration_acknowledgements_read ON declaration_acknowledgements
  FOR SELECT TO app,authenticated USING (
    tenant_id=app.current_tenant_id()
    AND app.f02_has_store_role(store_id,ARRAY['owner','hq_admin','store_manager','staff','auditor'])
  );
CREATE POLICY declaration_acknowledgements_insert ON declaration_acknowledgements
  FOR INSERT TO app WITH CHECK (
    tenant_id=app.current_tenant_id()
    AND actor_id=app.current_actor_id() AND actor_role=app.current_actor_role()
    AND app.f02_has_store_role(store_id,ARRAY['owner','hq_admin','store_manager','staff'])
    AND EXISTS (
      SELECT 1 FROM tenant_memberships m
      WHERE m.id=membership_id AND m.tenant_id=declaration_acknowledgements.tenant_id
        AND m.user_id=actor_id AND m.role=actor_role AND m.status='active'
        AND m.store_id IS NOT DISTINCT FROM membership_store_id
        AND (actor_role IN ('owner','hq_admin') OR m.store_id=declaration_acknowledgements.store_id)
    )
    AND EXISTS (
      SELECT 1 FROM declaration_distributions d
      JOIN operation_templates p ON p.tenant_id=d.tenant_id
        AND p.template_id=d.template_id AND p.version=d.template_version
      WHERE d.tenant_id=declaration_acknowledgements.tenant_id
        AND d.distribution_id=declaration_acknowledgements.distribution_id
        AND p.content_sha256=declaration_acknowledgements.content_sha256
    )
  );
-- Server-generated identity/time/authority must not be forged via the Data API.
REVOKE ALL ON declaration_acknowledgements FROM app,authenticated;
GRANT SELECT,INSERT ON declaration_acknowledgements TO app;
GRANT SELECT ON declaration_acknowledgements TO authenticated;
CREATE OR REPLACE FUNCTION app.reject_declaration_acknowledgement_mutation()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  RAISE EXCEPTION 'distribution acknowledgement history is immutable' USING ERRCODE='42501';
END $$;
CREATE TRIGGER declaration_acknowledgements_immutable
  BEFORE UPDATE OR DELETE ON declaration_acknowledgements
  FOR EACH ROW EXECUTE FUNCTION app.reject_declaration_acknowledgement_mutation();

-- A staff member can inspect only declarations explicitly notified to their store.
-- This is not a new general template read or a change to brand inheritance.
CREATE POLICY declaration_targets_staff_read ON declaration_distribution_targets
  FOR SELECT TO app,authenticated USING (
    tenant_id=app.current_tenant_id() AND app.f02_has_store_role(store_id,ARRAY['staff'])
  );
CREATE POLICY declaration_distributions_staff_read ON declaration_distributions
  FOR SELECT TO app,authenticated USING (
    tenant_id=app.current_tenant_id() AND app.current_actor_role()='staff'
    AND EXISTS (
      SELECT 1 FROM declaration_distribution_targets t
      WHERE t.tenant_id=declaration_distributions.tenant_id
        AND t.distribution_id=declaration_distributions.distribution_id
        AND app.f02_has_store_role(t.store_id,ARRAY['staff'])
    )
  );
CREATE POLICY operation_templates_notified_staff_read ON operation_templates
  FOR SELECT TO app,authenticated USING (
    tenant_id=app.current_tenant_id() AND app.current_actor_role()='staff'
    AND app.f02_has_store_role(operation_templates.store_id,ARRAY['staff'])
    AND EXISTS (
      SELECT 1 FROM declaration_distributions d
      JOIN declaration_distribution_targets t USING(tenant_id,distribution_id)
      WHERE d.tenant_id=operation_templates.tenant_id
        AND d.template_id=operation_templates.template_id
        AND d.template_version=operation_templates.version
        AND app.f02_has_store_role(t.store_id,ARRAY['staff'])
    )
  );
CREATE POLICY operation_items_notified_staff_read ON operation_template_items
  FOR SELECT TO app,authenticated USING (
    tenant_id=app.current_tenant_id() AND app.current_actor_role()='staff'
    AND EXISTS (
      SELECT 1 FROM declaration_distributions d
      JOIN declaration_distribution_targets t USING(tenant_id,distribution_id)
      JOIN operation_templates parent ON parent.tenant_id=d.tenant_id
        AND parent.template_id=d.template_id AND parent.version=d.template_version
      WHERE d.tenant_id=operation_template_items.tenant_id
        AND d.template_id=operation_template_items.template_id
        AND d.template_version=operation_template_items.template_version
        AND app.f02_has_store_role(t.store_id,ARRAY['staff'])
        AND app.f02_has_store_role(parent.store_id,ARRAY['staff'])
    )
  );
-- Only the server path may connect a staff receipt to the existing reached flag.
CREATE POLICY declaration_targets_staff_reach ON declaration_distribution_targets
  FOR UPDATE TO app USING (
    tenant_id=app.current_tenant_id() AND app.f02_has_store_role(store_id,ARRAY['staff'])
  ) WITH CHECK (
    tenant_id=app.current_tenant_id() AND app.f02_has_store_role(store_id,ARRAY['staff'])
  );
COMMENT ON TABLE declaration_acknowledgements IS
  'HQ02 explicit receipt of pinned distribution; not standard confirmation or work completion.';
COMMENT ON COLUMN declaration_distribution_targets.reached_at IS
  'Legacy first reached time. HQ02 verified receipt requires declaration_acknowledgements; an old timestamp alone has no attributed confirmer.';


-- HQ02 inherited gate-authority repair. Merge into 0128 after verified PG evidence.
-- Read grants remain unchanged. Determine authority from the actual parent
-- declaration scope, never an untrusted child store_id or tenant-only grant.
DROP POLICY IF EXISTS work_plan_gates_write ON work_plan_gates;
CREATE POLICY work_plan_gates_write ON work_plan_gates
  FOR INSERT TO app,authenticated
  WITH CHECK (
    tenant_id = app.current_tenant_id()
    AND EXISTS (
      SELECT 1 FROM operation_templates parent
      WHERE parent.tenant_id = work_plan_gates.tenant_id
        AND parent.template_id = work_plan_gates.template_id
        AND parent.version = work_plan_gates.template_version
        AND (
          (parent.store_id IS NULL
            AND app.f02_has_store_role(NULL::uuid, ARRAY['owner','hq_admin']))
          OR
          (parent.store_id IS NOT NULL
            AND app.f02_has_store_role(parent.store_id, ARRAY['owner','hq_admin','store_manager']))
        )
    )
  );
-- The provisioner's explicitly configured service-role writer remains an
-- intentional bypass of human membership checks. This policy does not widen it.


-- Brand declaration creation belongs to live tenant-level authors. The shared
-- f02 helper deliberately admits brand reads for managers, so write policy must
-- not reuse that NULL branch with store_manager in the allowed-role array.
DROP POLICY IF EXISTS operation_templates_write ON operation_templates;
CREATE POLICY operation_templates_write ON operation_templates
  FOR INSERT TO app,authenticated
  WITH CHECK (
    tenant_id = app.current_tenant_id()
    AND created_by = app.current_actor_id()
    AND (
      (store_id IS NULL
        AND app.f02_has_store_role(NULL::uuid, ARRAY['owner','hq_admin']))
      OR
      (store_id IS NOT NULL
        AND app.f02_has_store_role(store_id, ARRAY['owner','hq_admin','store_manager']))
    )
  );

-- 0097 removed store_id from the child FK. The parent is authoritative for both
-- scope equality and live author permission; a caller-chosen item.store_id is
-- never allowed to authorize mutation of another store or brand declaration.
DROP POLICY IF EXISTS operation_template_items_write ON operation_template_items;
CREATE POLICY operation_template_items_write ON operation_template_items
  FOR INSERT TO app,authenticated
  WITH CHECK (
    tenant_id = app.current_tenant_id()
    AND EXISTS (
      SELECT 1 FROM operation_templates parent
      WHERE parent.tenant_id = operation_template_items.tenant_id
        AND parent.template_id = operation_template_items.template_id
        AND parent.version = operation_template_items.template_version
        AND operation_template_items.store_id IS NOT DISTINCT FROM parent.store_id
        AND (
          (parent.store_id IS NULL
            AND app.f02_has_store_role(NULL::uuid, ARRAY['owner','hq_admin']))
          OR
          (parent.store_id IS NOT NULL
            AND app.f02_has_store_role(parent.store_id, ARRAY['owner','hq_admin','store_manager']))
        )
    )
  );


-- A distribution's recipient set is part of the immutable event. Persist that
-- set before its target rows, then verify their atomic insertion at commit.
ALTER TABLE declaration_distributions ADD COLUMN notification_store_ids uuid[];
-- Legacy provenance is a migration-time observation, never an assertion about
-- the original publication's reviewed recipient list.
ALTER TABLE declaration_distributions
  ADD COLUMN notification_snapshot_source text NOT NULL DEFAULT 'migration_snapshot'
    CHECK (notification_snapshot_source IN ('migration_snapshot','recorded_at_creation')),
  ADD COLUMN notification_snapshot_at timestamptz NOT NULL DEFAULT clock_timestamp();
UPDATE declaration_distributions d SET notification_store_ids=ARRAY(
  SELECT t.store_id FROM declaration_distribution_targets t
  WHERE t.tenant_id=d.tenant_id AND t.distribution_id=d.distribution_id ORDER BY t.store_id
);
ALTER TABLE declaration_distributions ALTER COLUMN notification_store_ids SET NOT NULL;
ALTER TABLE declaration_distributions ALTER COLUMN notification_snapshot_source
  SET DEFAULT 'recorded_at_creation';
ALTER TABLE declaration_distributions ADD CONSTRAINT distribution_notification_ids_valid
  CHECK (array_position(notification_store_ids,NULL) IS NULL
    AND COALESCE(array_ndims(notification_store_ids),1)=1);
CREATE INDEX declaration_distributions_pin_idx
  ON declaration_distributions(tenant_id,template_id,template_version);

-- Lock a visible parent first. A child may not wait on an uncommitted foreign
-- parent and then silently append after publication. Existing creation FKs
-- retain their locks; do not require new stores SELECT/UPDATE grants merely
-- to acquire an extra store lock for authenticated declaration authors.
CREATE OR REPLACE FUNCTION app.lock_declaration_content(
  p_tenant uuid,p_template uuid,p_version integer
) RETURNS void LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    RAISE EXCEPTION 'declaration writes require READ COMMITTED transactions'
      USING ERRCODE='25001';
  END IF;
  PERFORM 1 FROM public.operation_templates
    WHERE tenant_id=p_tenant AND template_id=p_template AND version=p_version;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'declaration parent is outside row-level security visibility' USING ERRCODE='42501';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended(
    'hq-declaration-content:' || p_tenant::text || ':' || p_template::text || ':' || p_version::text,6603));
END $$;

CREATE OR REPLACE FUNCTION app.guard_declaration_content_append()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  PERFORM app.lock_declaration_content(NEW.tenant_id,NEW.template_id,NEW.template_version);
  IF EXISTS (SELECT 1 FROM public.declaration_distributions d
    WHERE d.tenant_id=NEW.tenant_id AND d.template_id=NEW.template_id
      AND d.template_version=NEW.template_version) THEN
    RAISE EXCEPTION 'a distributed declaration cannot gain new contents' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER distributed_items_sealed BEFORE INSERT ON operation_template_items
  FOR EACH ROW EXECUTE FUNCTION app.guard_declaration_content_append();
CREATE TRIGGER distributed_gates_sealed BEFORE INSERT ON work_plan_gates
  FOR EACH ROW EXECUTE FUNCTION app.guard_declaration_content_append();

CREATE OR REPLACE FUNCTION app.guard_distribution_header_insert()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  PERFORM app.lock_declaration_content(NEW.tenant_id,NEW.template_id,NEW.template_version);
  IF NEW.notification_store_ids IS NULL THEN
    RAISE EXCEPTION 'a distribution requires its immutable notification recipient set'
      USING ERRCODE='23502';
  END IF;
  NEW.notification_store_ids=ARRAY(
    SELECT DISTINCT recipient FROM unnest(NEW.notification_store_ids) recipient ORDER BY recipient
  );
  NEW.notification_snapshot_source='recorded_at_creation';
  NEW.notification_snapshot_at=clock_timestamp();
  -- Every declared recipient must have a target row at commit; the existing
  -- target's composite tenant/store FK enforces tenant membership. This avoids
  -- granting authenticated authors direct stores reads just for validation.
  RETURN NEW;
END $$;
CREATE TRIGGER distribution_header_seals_targets BEFORE INSERT ON declaration_distributions
  FOR EACH ROW EXECUTE FUNCTION app.guard_distribution_header_insert();
CREATE TRIGGER distribution_header_immutable BEFORE UPDATE OR DELETE ON declaration_distributions
  FOR EACH ROW EXECUTE FUNCTION app.reject_f02_append_only_mutation();

DROP POLICY declaration_distribution_targets_write ON declaration_distribution_targets;
CREATE POLICY declaration_distribution_targets_write ON declaration_distribution_targets
  FOR INSERT TO app,authenticated WITH CHECK (
    tenant_id=app.current_tenant_id()
    AND app.f02_has_store_role(NULL,ARRAY['owner','hq_admin'])
    AND EXISTS (SELECT 1 FROM declaration_distributions d
      WHERE d.tenant_id=declaration_distribution_targets.tenant_id
        AND d.distribution_id=declaration_distribution_targets.distribution_id
        AND declaration_distribution_targets.store_id=ANY(d.notification_store_ids))
  );

-- RLS constrains human writers; this trigger also protects explicit bootstrap
-- service-role writers. Restores must preserve the same header/target snapshot.
CREATE OR REPLACE FUNCTION app.guard_distribution_target_insert()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE expected uuid[];
BEGIN
  SELECT notification_store_ids INTO expected FROM public.declaration_distributions
    WHERE tenant_id=NEW.tenant_id AND distribution_id=NEW.distribution_id;
  IF NOT FOUND OR NOT (NEW.store_id=ANY(expected)) THEN
    RAISE EXCEPTION 'target is outside the immutable distribution snapshot' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER distribution_target_snapshot_guard BEFORE INSERT ON declaration_distribution_targets
  FOR EACH ROW EXECUTE FUNCTION app.guard_distribution_target_insert();

CREATE OR REPLACE FUNCTION app.verify_distribution_target_set(p_tenant uuid,p_distribution uuid)
RETURNS void LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE actual uuid[]; expected uuid[];
BEGIN
  SELECT notification_store_ids INTO expected FROM public.declaration_distributions
    WHERE tenant_id=p_tenant AND distribution_id=p_distribution;
  IF NOT FOUND THEN
    RETURN;
  END IF;
  SELECT ARRAY(SELECT store_id FROM public.declaration_distribution_targets
    WHERE tenant_id=p_tenant AND distribution_id=p_distribution ORDER BY store_id)
    INTO actual;
  IF actual IS DISTINCT FROM expected THEN
    RAISE EXCEPTION 'distribution header and full recipient set must commit together'
      USING ERRCODE='23514';
  END IF;
END $$;
CREATE OR REPLACE FUNCTION app.require_distribution_target_set()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF TG_TABLE_NAME='declaration_distributions' THEN
    PERFORM app.verify_distribution_target_set(NEW.tenant_id,NEW.distribution_id);
  ELSIF TG_OP='INSERT' THEN
    PERFORM app.verify_distribution_target_set(NEW.tenant_id,NEW.distribution_id);
  ELSIF TG_OP='DELETE' THEN
    PERFORM app.verify_distribution_target_set(OLD.tenant_id,OLD.distribution_id);
  ELSIF ROW(NEW.tenant_id,NEW.distribution_id,NEW.store_id)
       IS DISTINCT FROM ROW(OLD.tenant_id,OLD.distribution_id,OLD.store_id) THEN
    PERFORM app.verify_distribution_target_set(OLD.tenant_id,OLD.distribution_id);
    PERFORM app.verify_distribution_target_set(NEW.tenant_id,NEW.distribution_id);
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER distribution_targets_atomic AFTER INSERT ON declaration_distributions
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_distribution_target_set();
CREATE CONSTRAINT TRIGGER distribution_target_changes_atomic
  AFTER INSERT OR UPDATE OR DELETE ON declaration_distribution_targets
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_distribution_target_set();
COMMENT ON COLUMN declaration_distributions.notification_store_ids IS
  'Immutable notification recipients, independent of tenant-wide brand inheritance.';


-- Gate UPDATE/DELETE must preserve the same immutable declaration contract as
-- the parent and items, including explicit service-role bootstrap writers.
CREATE TRIGGER work_plan_gates_immutable BEFORE UPDATE OR DELETE ON work_plan_gates
  FOR EACH ROW EXECUTE FUNCTION app.reject_f02_append_only_mutation();
