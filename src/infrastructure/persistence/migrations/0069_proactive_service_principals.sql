-- PLAN_40A/F WP2: tenant-scoped logical service identity for trusted automation runs.
-- Only the backend app role may read the current identity/audit chain. Provision,
-- rotation, and revocation remain operator-owned database operations.

CREATE TABLE proactive_service_principals (
  tenant_id uuid PRIMARY KEY REFERENCES tenants,
  principal_id uuid NOT NULL,
  credential_version text NOT NULL
    CHECK (credential_version ~ '^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$'),
  revocation_epoch bigint NOT NULL CHECK (revocation_epoch >= 0),
  active boolean NOT NULL DEFAULT true,
  change_reason_ref text NOT NULL
    CHECK (length(btrim(change_reason_ref)) BETWEEN 1 AND 500),
  created_at timestamptz NOT NULL DEFAULT now(),
  rotated_at timestamptz NOT NULL DEFAULT now(),
  revoked_at timestamptz NULL,
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, principal_id),
  CHECK (
    (active AND revoked_at IS NULL)
    OR (NOT active AND revoked_at IS NOT NULL)
  )
);

CREATE TABLE proactive_service_principal_audit (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants,
  principal_id uuid NOT NULL,
  action text NOT NULL CHECK (action IN ('provisioned','rotated','revoked')),
  credential_version text NOT NULL,
  revocation_epoch bigint NOT NULL CHECK (revocation_epoch >= 0),
  reason_ref text NOT NULL,
  recorded_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, principal_id)
    REFERENCES proactive_service_principals(tenant_id, principal_id),
  UNIQUE (tenant_id, revocation_epoch)
);

CREATE OR REPLACE FUNCTION app.guard_proactive_service_principal_transition()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'proactive service principals must be revoked, not deleted';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF NOT NEW.active OR NEW.revoked_at IS NOT NULL THEN
      RAISE EXCEPTION 'proactive service principal must be provisioned active';
    END IF;
    RETURN NEW;
  END IF;

  IF NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
     OR NEW.principal_id IS DISTINCT FROM OLD.principal_id
     OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
    RAISE EXCEPTION 'proactive service principal identity is immutable';
  END IF;
  IF NEW.revocation_epoch <> OLD.revocation_epoch + 1 THEN
    RAISE EXCEPTION 'proactive service principal epoch must advance exactly once';
  END IF;
  IF length(btrim(NEW.change_reason_ref)) = 0 THEN
    RAISE EXCEPTION 'proactive service principal change requires a reason ref';
  END IF;

  IF NEW.active THEN
    IF NEW.credential_version = OLD.credential_version THEN
      RAISE EXCEPTION 'credential rotation requires a new version';
    END IF;
    NEW.revoked_at := NULL;
    NEW.rotated_at := clock_timestamp();
  ELSE
    IF NOT OLD.active OR NEW.credential_version <> OLD.credential_version THEN
      RAISE EXCEPTION 'revocation must deactivate the current credential';
    END IF;
    NEW.revoked_at := clock_timestamp();
    NEW.rotated_at := OLD.rotated_at;
  END IF;
  NEW.updated_at := clock_timestamp();
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION app.audit_proactive_service_principal_transition()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  INSERT INTO proactive_service_principal_audit(
    tenant_id, principal_id, action, credential_version,
    revocation_epoch, reason_ref, recorded_at
  ) VALUES (
    NEW.tenant_id,
    NEW.principal_id,
    CASE
      WHEN TG_OP = 'INSERT' THEN 'provisioned'
      WHEN NEW.active THEN 'rotated'
      ELSE 'revoked'
    END,
    NEW.credential_version,
    NEW.revocation_epoch,
    NEW.change_reason_ref,
    NEW.updated_at
  );
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION app.reject_proactive_service_principal_audit_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  RAISE EXCEPTION 'proactive service principal audit is append-only';
END;
$$;

CREATE TRIGGER proactive_service_principal_transition_guard
BEFORE INSERT OR UPDATE OR DELETE ON proactive_service_principals
FOR EACH ROW EXECUTE FUNCTION app.guard_proactive_service_principal_transition();

CREATE TRIGGER proactive_service_principal_audit_append
AFTER INSERT OR UPDATE ON proactive_service_principals
FOR EACH ROW EXECUTE FUNCTION app.audit_proactive_service_principal_transition();

CREATE TRIGGER proactive_service_principal_audit_immutable
BEFORE UPDATE OR DELETE ON proactive_service_principal_audit
FOR EACH ROW EXECUTE FUNCTION app.reject_proactive_service_principal_audit_mutation();

ALTER TABLE proactive_service_principals ENABLE ROW LEVEL SECURITY;
ALTER TABLE proactive_service_principals FORCE ROW LEVEL SECURITY;
CREATE POLICY proactive_service_principal_tenant_read
  ON proactive_service_principals FOR SELECT TO app
  USING (tenant_id = app.current_tenant_id());

ALTER TABLE proactive_service_principal_audit ENABLE ROW LEVEL SECURITY;
ALTER TABLE proactive_service_principal_audit FORCE ROW LEVEL SECURITY;
CREATE POLICY proactive_service_principal_audit_tenant_read
  ON proactive_service_principal_audit FOR SELECT TO app
  USING (tenant_id = app.current_tenant_id());

-- SELECT ... FOR SHARE requires UPDATE privilege on the locked table.  Keep the
-- application role read-only and expose only this tenant-checked lock function;
-- the row lock remains held by the caller's surrounding run-creation transaction.
CREATE OR REPLACE FUNCTION app.lock_proactive_service_principal(
  requested_tenant_id uuid
)
RETURNS TABLE (
  tenant_id text,
  principal_id text,
  credential_version text,
  revocation_epoch bigint,
  active boolean,
  audit_principal_id text,
  audit_credential_version text,
  audit_revocation_epoch bigint,
  audit_action text,
  human_membership boolean
)
LANGUAGE sql
SECURITY DEFINER
SET search_path = pg_catalog, public, app
AS $$
  SELECT p.tenant_id::text,p.principal_id::text,p.credential_version,
    p.revocation_epoch,p.active,a.principal_id::text,a.credential_version,
    a.revocation_epoch,a.action,
    EXISTS(
      SELECT 1 FROM public.tenant_memberships m
      WHERE m.tenant_id=p.tenant_id AND m.user_id=p.principal_id::text
        AND m.status='active'
    )
  FROM public.proactive_service_principals p
  JOIN LATERAL (
    SELECT audit.principal_id,audit.credential_version,
      audit.revocation_epoch,audit.action
    FROM public.proactive_service_principal_audit audit
    WHERE audit.tenant_id=p.tenant_id
    ORDER BY audit.revocation_epoch DESC LIMIT 1
  ) a ON TRUE
  WHERE p.tenant_id=requested_tenant_id
    AND requested_tenant_id = NULLIF(
      pg_catalog.current_setting('app.tenant_id', true), ''
    )::uuid
  FOR SHARE OF p
$$;

REVOKE ALL ON proactive_service_principals,
  proactive_service_principal_audit FROM PUBLIC, app, authenticated;
GRANT SELECT ON proactive_service_principals,
  proactive_service_principal_audit TO app;

REVOKE ALL ON FUNCTION app.guard_proactive_service_principal_transition(),
  app.audit_proactive_service_principal_transition(),
  app.reject_proactive_service_principal_audit_mutation() FROM PUBLIC;
REVOKE ALL ON FUNCTION app.lock_proactive_service_principal(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.lock_proactive_service_principal(uuid) TO app;
