-- PLAN_36 LAB-01 production review provenance.
-- Existing rows become draft and cannot be consumed until an independent reviewer approves the
-- exact effective period and source digest. Global rows remain service-role managed by the
-- policies created in 0008/0013.

ALTER TABLE labor_rate_set
  ADD COLUMN effective_to text NULL,
  ADD COLUMN source_url text NULL,
  ADD COLUMN source_sha256 text NULL,
  ADD COLUMN approval_file_sha256 text NULL,
  ADD COLUMN review_target_sha256 text NULL,
  ADD COLUMN reviewer_credential_ref text NULL,
  ADD COLUMN reviewer_key_id text NULL,
  ADD COLUMN review_status text NOT NULL DEFAULT 'draft',
  ADD COLUMN reviewed_by text NULL,
  ADD COLUMN reviewed_at timestamptz NULL;

ALTER TABLE labor_rate_set
  ADD CONSTRAINT labor_rate_set_review_status_valid
    CHECK (review_status IN ('draft', 'approved', 'retired')),
  ADD CONSTRAINT labor_rate_set_source_sha256_valid
    CHECK (source_sha256 IS NULL OR source_sha256 ~ '^[0-9a-f]{64}$'),
  ADD CONSTRAINT labor_rate_set_approval_file_sha256_valid
    CHECK (approval_file_sha256 IS NULL OR approval_file_sha256 ~ '^[0-9a-f]{64}$'),
  ADD CONSTRAINT labor_rate_set_review_target_sha256_valid
    CHECK (review_target_sha256 IS NULL OR review_target_sha256 ~ '^[0-9a-f]{64}$'),
  ADD CONSTRAINT labor_rate_set_approved_provenance_complete
    CHECK (
      review_status <> 'approved'
      OR (
        effective_to IS NOT NULL
        AND source_url IS NOT NULL
        AND source_url ~ '^https://'
        AND source_sha256 IS NOT NULL
        AND approval_file_sha256 IS NOT NULL
        AND review_target_sha256 IS NOT NULL
        AND reviewer_credential_ref IS NOT NULL
        AND length(btrim(reviewer_credential_ref)) > 0
        AND reviewer_key_id IS NOT NULL
        AND reviewer_key_id ~ '^[A-Za-z0-9._:-]{3,120}$'
        AND reviewed_by IS NOT NULL
        AND length(btrim(reviewed_by)) > 0
        AND reviewed_at IS NOT NULL
      )
    );

CREATE UNIQUE INDEX labor_rate_set_global_effective_from_unique
  ON labor_rate_set (effective_from)
  WHERE tenant_id IS NULL;
CREATE UNIQUE INDEX labor_rate_set_tenant_effective_from_unique
  ON labor_rate_set (tenant_id, effective_from)
  WHERE tenant_id IS NOT NULL;

ALTER TABLE holiday_calendar
  ADD COLUMN source_url text NULL,
  ADD COLUMN source_sha256 text NULL,
  ADD COLUMN approval_file_sha256 text NULL,
  ADD COLUMN review_target_sha256 text NULL,
  ADD COLUMN reviewer_credential_ref text NULL,
  ADD COLUMN reviewer_key_id text NULL,
  ADD COLUMN review_status text NOT NULL DEFAULT 'draft',
  ADD COLUMN reviewed_by text NULL,
  ADD COLUMN reviewed_at timestamptz NULL;

ALTER TABLE holiday_calendar
  ADD CONSTRAINT holiday_calendar_review_status_valid
    CHECK (review_status IN ('draft', 'approved', 'retired')),
  ADD CONSTRAINT holiday_calendar_source_sha256_valid
    CHECK (source_sha256 IS NULL OR source_sha256 ~ '^[0-9a-f]{64}$'),
  ADD CONSTRAINT holiday_calendar_approval_file_sha256_valid
    CHECK (approval_file_sha256 IS NULL OR approval_file_sha256 ~ '^[0-9a-f]{64}$'),
  ADD CONSTRAINT holiday_calendar_review_target_sha256_valid
    CHECK (review_target_sha256 IS NULL OR review_target_sha256 ~ '^[0-9a-f]{64}$'),
  ADD CONSTRAINT holiday_calendar_approved_provenance_complete
    CHECK (
      review_status <> 'approved'
      OR (
        source_url IS NOT NULL
        AND source_url ~ '^https://'
        AND source_sha256 IS NOT NULL
        AND approval_file_sha256 IS NOT NULL
        AND review_target_sha256 IS NOT NULL
        AND reviewer_credential_ref IS NOT NULL
        AND length(btrim(reviewer_credential_ref)) > 0
        AND reviewer_key_id IS NOT NULL
        AND reviewer_key_id ~ '^[A-Za-z0-9._:-]{3,120}$'
        AND reviewed_by IS NOT NULL
        AND length(btrim(reviewed_by)) > 0
        AND reviewed_at IS NOT NULL
      )
    );

CREATE UNIQUE INDEX holiday_calendar_global_date_kind_unique
  ON holiday_calendar (calendar_date, kind)
  WHERE tenant_id IS NULL;
CREATE UNIQUE INDEX holiday_calendar_tenant_date_kind_unique
  ON holiday_calendar (tenant_id, calendar_date, kind)
  WHERE tenant_id IS NOT NULL;

CREATE OR REPLACE FUNCTION app.reject_untrusted_labor_review_change()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  IF current_user IN ('app', 'authenticated') THEN
    IF TG_OP = 'DELETE' AND OLD.review_status <> 'draft' THEN
      RAISE EXCEPTION 'approved labor review evidence is service-role immutable'
        USING ERRCODE = '42501';
    END IF;
    IF TG_OP = 'INSERT' AND NEW.review_status <> 'draft' THEN
      RAISE EXCEPTION 'labor review approval requires service role'
        USING ERRCODE = '42501';
    END IF;
    IF TG_OP = 'UPDATE'
       AND (OLD.review_status <> 'draft' OR NEW.review_status <> 'draft') THEN
      RAISE EXCEPTION 'labor review approval requires service role'
        USING ERRCODE = '42501';
    END IF;
  END IF;
  IF TG_OP = 'DELETE' THEN
    RETURN OLD;
  END IF;
  RETURN NEW;
END
$$;

REVOKE ALL ON FUNCTION app.reject_untrusted_labor_review_change() FROM PUBLIC;

CREATE TRIGGER labor_rate_set_review_service_role_only
  BEFORE INSERT OR UPDATE OR DELETE ON labor_rate_set
  FOR EACH ROW EXECUTE FUNCTION app.reject_untrusted_labor_review_change();

CREATE TRIGGER holiday_calendar_review_service_role_only
  BEFORE INSERT OR UPDATE OR DELETE ON holiday_calendar
  FOR EACH ROW EXECUTE FUNCTION app.reject_untrusted_labor_review_change();
