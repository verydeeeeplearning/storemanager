-- HQ/IAM follow-up: gates are contents of a scoped WorkPlan, not a separate
-- tenant-wide catalog. Reuse the exact parent's SELECT policy as the single
-- authority, including live membership and staff notification/version scope.
-- Replace the permissive policy; adding another one would OR with the old grant.
DROP POLICY work_plan_gates_read ON work_plan_gates;
CREATE POLICY work_plan_gates_read ON work_plan_gates
  FOR SELECT TO app,authenticated
  USING (
    tenant_id=app.current_tenant_id()
    AND EXISTS (
      SELECT 1 FROM operation_templates parent
      WHERE parent.tenant_id=work_plan_gates.tenant_id
        AND parent.template_id=work_plan_gates.template_id
        AND parent.version=work_plan_gates.template_version
    )
  );
COMMENT ON POLICY work_plan_gates_read ON work_plan_gates IS
  'Gate contents follow exact parent declaration visibility; no independent tenant-wide sharing grant.';
