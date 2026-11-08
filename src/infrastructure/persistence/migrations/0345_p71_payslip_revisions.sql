-- F020/F021: a payslip draft is a revision chain, not one overwritten row.
--
-- 0017 allowed one draft per store/staff/month. An approved attendance correction could never
-- reach payroll because the only way to recompute was to delete the draft, so the close gate hid
-- the amounts for good. A new revision now supersedes the previous one, and the previous one is
-- kept as it was. The figures of a stored revision never change; only `superseded_at` may be set,
-- once, when a newer revision replaces it.

ALTER TABLE payslips
  ADD COLUMN revision integer NOT NULL DEFAULT 1 CHECK (revision > 0),
  ADD COLUMN input_hash text CHECK (input_hash IS NULL OR input_hash ~ '^[0-9a-f]{64}$'),
  ADD COLUMN applied_correction_ids uuid[] NOT NULL DEFAULT '{}',
  ADD COLUMN superseded_at timestamptz NULL;

DROP INDEX payslips_store_staff_month_unique;

-- At most one current revision per store/staff/month.
CREATE UNIQUE INDEX payslips_current_unique
  ON payslips (tenant_id, store_id, staff_id, month)
  WHERE store_id IS NOT NULL AND superseded_at IS NULL;

CREATE UNIQUE INDEX payslips_revision_unique
  ON payslips (tenant_id, store_id, staff_id, month, revision)
  WHERE store_id IS NOT NULL;

CREATE OR REPLACE FUNCTION app.guard_payslip_revision()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path = pg_catalog, public, app AS $$
BEGIN
  IF OLD.superseded_at IS NOT NULL THEN
    RAISE EXCEPTION 'a superseded payslip revision is immutable' USING ERRCODE = '42501';
  END IF;
  IF NEW.items IS DISTINCT FROM OLD.items
     OR NEW.deductions IS DISTINCT FROM OLD.deductions
     OR NEW.gross IS DISTINCT FROM OLD.gross
     OR NEW.net IS DISTINCT FROM OLD.net
     OR NEW.rule_ref IS DISTINCT FROM OLD.rule_ref
     OR NEW.staff_id IS DISTINCT FROM OLD.staff_id
     OR NEW.month IS DISTINCT FROM OLD.month
     OR NEW.revision IS DISTINCT FROM OLD.revision
     OR NEW.input_hash IS DISTINCT FROM OLD.input_hash
     OR NEW.applied_correction_ids IS DISTINCT FROM OLD.applied_correction_ids THEN
    RAISE EXCEPTION 'payslip revision figures are immutable; create a new revision'
      USING ERRCODE = '42501';
  END IF;
  RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION app.guard_payslip_revision() FROM PUBLIC;

CREATE TRIGGER payslips_revision_guard
  BEFORE UPDATE ON payslips
  FOR EACH ROW EXECUTE FUNCTION app.guard_payslip_revision();
