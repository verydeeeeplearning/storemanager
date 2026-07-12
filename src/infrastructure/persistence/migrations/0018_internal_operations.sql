-- PLAN_15/16/18/19 + PLAN_37 internal operations read-model completion.
-- No vendor execution fields are added: orders remain recommendation proposals only.

ALTER TABLE forecasts
  ADD COLUMN payload jsonb NOT NULL DEFAULT '{}'::jsonb;

ALTER TABLE orders
  ADD COLUMN proposal jsonb NOT NULL DEFAULT '{}'::jsonb;
CREATE UNIQUE INDEX orders_tenant_idempotency_unique
  ON orders (tenant_id, idempotency_key)
  WHERE idempotency_key IS NOT NULL;

ALTER TABLE franchise_roadmaps
  ADD COLUMN store_id uuid NULL;
ALTER TABLE franchise_roadmaps
  ADD CONSTRAINT franchise_roadmaps_store_fk
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id);

ALTER TABLE inquiry_threads
  ADD COLUMN store_id uuid NULL,
  ADD COLUMN from_role text NULL,
  ADD COLUMN to_role text NULL;
ALTER TABLE inquiry_threads
  ADD CONSTRAINT inquiry_threads_store_fk
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id);

CREATE UNIQUE INDEX store_metrics_source_measurement_unique
  ON store_metrics (tenant_id, store_id, metric, measured_at, source_ref);
CREATE INDEX forecasts_store_created_idx
  ON forecasts (tenant_id, store_id, created_at DESC);
CREATE INDEX orders_store_recommended_idx
  ON orders (tenant_id, store_id, recommended_at DESC)
  WHERE status = 'recommended';
CREATE INDEX franchise_roadmaps_store_created_idx
  ON franchise_roadmaps (tenant_id, store_id, created_at DESC);
CREATE INDEX inquiry_threads_store_created_idx
  ON inquiry_threads (tenant_id, store_id, created_at DESC);

-- The routing model now has store/from/to scope, so replace the legacy role-light policies.
DROP POLICY IF EXISTS inquiry_self_read ON inquiry_threads;
DROP POLICY IF EXISTS inquiry_self_insert ON inquiry_threads;

CREATE POLICY inquiry_self_read ON inquiry_threads
  FOR SELECT TO authenticated
  USING (
    tenant_id = app.current_tenant_id()
    AND (
      actor_id = app.current_actor_id()
      OR (
        app.current_actor_role() IN ('owner','store_manager')
        AND to_role = 'store_manager'
        AND EXISTS (
          SELECT 1 FROM tenant_memberships membership
          WHERE membership.tenant_id = inquiry_threads.tenant_id
            AND membership.store_id = inquiry_threads.store_id
            AND membership.user_id = app.current_actor_id()
            AND membership.role = app.current_actor_role()
            AND membership.status = 'active'
        )
      )
      OR (
        app.current_actor_role() = 'hq_admin'
        AND to_role = 'hq_admin'
        AND EXISTS (
          SELECT 1 FROM tenant_memberships membership
          WHERE membership.tenant_id = inquiry_threads.tenant_id
            AND membership.user_id = app.current_actor_id()
            AND membership.role = 'hq_admin'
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
    AND from_role = app.current_actor_role()
    AND store_id IS NOT NULL
    AND (
      (
        app.current_actor_role() = 'staff'
        AND to_role = 'store_manager'
        AND EXISTS (
          SELECT 1 FROM tenant_memberships membership
          WHERE membership.tenant_id = inquiry_threads.tenant_id
            AND membership.store_id = inquiry_threads.store_id
            AND membership.user_id = app.current_actor_id()
            AND membership.role = 'staff'
            AND membership.status = 'active'
        )
      )
      OR (
        app.current_actor_role() IN ('owner','store_manager')
        AND to_role = 'hq_admin'
        AND EXISTS (
          SELECT 1 FROM tenant_memberships membership
          WHERE membership.tenant_id = inquiry_threads.tenant_id
            AND membership.store_id = inquiry_threads.store_id
            AND membership.user_id = app.current_actor_id()
            AND membership.role = app.current_actor_role()
            AND membership.status = 'active'
        )
      )
      OR (
        app.current_actor_role() = 'hq_admin'
        AND to_role = 'platform'
        AND EXISTS (
          SELECT 1 FROM tenant_memberships membership
          WHERE membership.tenant_id = inquiry_threads.tenant_id
            AND membership.user_id = app.current_actor_id()
            AND membership.role = 'hq_admin'
            AND membership.status = 'active'
        )
      )
    )
  );
