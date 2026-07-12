-- PLAN_07 WS-7 AutomationInbox store scope for the employee-operations read model.
-- NULL remains valid for tenant-wide legacy automations; product API queries require a store.
ALTER TABLE automation_inbox ADD COLUMN store_id uuid NULL;
ALTER TABLE automation_inbox ADD CONSTRAINT automation_inbox_store_fk
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id);

CREATE INDEX automation_inbox_pending_store_idx
  ON automation_inbox (tenant_id, store_id, created_at)
  WHERE status = 'pending';

-- Product payroll creation is one draft per store/staff/month. Keep legacy tenant-wide
-- (store_id NULL) rows untouched while making store-scoped retries fail atomically.
CREATE UNIQUE INDEX payslips_store_staff_month_unique
  ON payslips (tenant_id, store_id, staff_id, month)
  WHERE store_id IS NOT NULL;
