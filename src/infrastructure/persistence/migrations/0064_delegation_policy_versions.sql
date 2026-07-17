-- PLAN_40A/WP3: user-facing delegation policy history and safety revocations.
-- Runtime snapshots remain frozen; these rows are inputs only for new runs.

CREATE TABLE delegation_policy_versions (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  policy_id uuid NOT NULL,
  scope_kind text NOT NULL CHECK (
    scope_kind IN ('TENANT','STORE','FEATURE','STORE_FEATURE')
  ),
  store_id uuid NULL,
  feature_id text NULL CHECK (
    feature_id IS NULL OR feature_id ~ '^F(0[1-9]|10)$'
  ),
  version integer NOT NULL CHECK (version > 0),
  goal text NOT NULL CHECK (btrim(goal) <> ''),
  thresholds jsonb NOT NULL CHECK (jsonb_typeof(thresholds) = 'object'),
  digest_schedule text[] NOT NULL DEFAULT '{}',
  escalation_chain text[] NOT NULL DEFAULT '{}',
  allowed_a0_actions text[] NOT NULL DEFAULT '{}',
  a1_bundle_limits jsonb NOT NULL CHECK (jsonb_typeof(a1_bundle_limits) = 'object'),
  forbidden_actions text[] NOT NULL DEFAULT '{}',
  retention_days integer NULL CHECK (retention_days IS NULL OR retention_days > 0),
  effective_from timestamptz NOT NULL,
  expires_at timestamptz NULL CHECK (
    expires_at IS NULL OR expires_at > effective_from
  ),
  created_by text NOT NULL CHECK (btrim(created_by) <> ''),
  approved_by text NOT NULL CHECK (btrim(approved_by) <> ''),
  supersedes_version integer NULL,
  canonical_json jsonb NOT NULL CHECK (jsonb_typeof(canonical_json) = 'object'),
  canonical_hash text NOT NULL CHECK (canonical_hash ~ '^[0-9a-f]{64}$'),
  request_hash text NOT NULL CHECK (request_hash ~ '^[0-9a-f]{64}$'),
  idempotency_key text NOT NULL CHECK (btrim(idempotency_key) <> ''),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, policy_id, version),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  CHECK (array_position(digest_schedule, NULL) IS NULL),
  CHECK (array_position(escalation_chain, NULL) IS NULL),
  CHECK (array_position(allowed_a0_actions, NULL) IS NULL),
  CHECK (array_position(forbidden_actions, NULL) IS NULL),
  CHECK (
    (scope_kind = 'TENANT' AND store_id IS NULL AND feature_id IS NULL)
    OR (scope_kind = 'STORE' AND store_id IS NOT NULL AND feature_id IS NULL)
    OR (scope_kind = 'FEATURE' AND store_id IS NULL AND feature_id IS NOT NULL)
    OR (scope_kind = 'STORE_FEATURE' AND store_id IS NOT NULL AND feature_id IS NOT NULL)
  ),
  CHECK (
    (version = 1 AND supersedes_version IS NULL)
    OR (version > 1 AND supersedes_version = version - 1)
  )
);

CREATE UNIQUE INDEX delegation_policy_scope_version_unique
  ON delegation_policy_versions (
    tenant_id, scope_kind, store_id, feature_id, version
  ) NULLS NOT DISTINCT;
CREATE INDEX delegation_policy_effective_idx
  ON delegation_policy_versions (
    tenant_id, scope_kind, store_id, feature_id, effective_from, version DESC
  );

CREATE TABLE delegation_policy_revocations (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  revocation_epoch integer NOT NULL CHECK (revocation_epoch > 0),
  forbidden_actions text[] NOT NULL,
  reason_ref text NOT NULL CHECK (btrim(reason_ref) <> ''),
  created_by text NOT NULL CHECK (btrim(created_by) <> ''),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, revocation_epoch),
  CHECK (array_position(forbidden_actions, NULL) IS NULL)
);
CREATE INDEX delegation_policy_revocations_latest_idx
  ON delegation_policy_revocations (tenant_id, revocation_epoch DESC);

CREATE OR REPLACE FUNCTION app.enforce_delegation_policy_insert_cas()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
DECLARE
  current_version integer;
  current_policy_id uuid;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended(
    concat_ws(':', NEW.tenant_id::text, NEW.scope_kind,
      coalesce(NEW.store_id::text, '*'), coalesce(NEW.feature_id, '*')), 0
  ));
  SELECT version, policy_id
    INTO current_version, current_policy_id
    FROM delegation_policy_versions
    WHERE tenant_id = NEW.tenant_id
      AND scope_kind = NEW.scope_kind
      AND store_id IS NOT DISTINCT FROM NEW.store_id
      AND feature_id IS NOT DISTINCT FROM NEW.feature_id
    ORDER BY version DESC
    LIMIT 1;
  IF NEW.version <> coalesce(current_version, 0) + 1 THEN
    RAISE EXCEPTION 'delegation policy insert requires next-version CAS'
      USING ERRCODE='40001';
  END IF;
  IF current_policy_id IS NOT NULL AND NEW.policy_id <> current_policy_id THEN
    RAISE EXCEPTION 'delegation policy stream identity is immutable'
      USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END
$$;

CREATE OR REPLACE FUNCTION app.enforce_delegation_revocation_insert_cas()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
DECLARE
  current_epoch integer;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended(
    NEW.tenant_id::text || ':delegation-revocation', 0
  ));
  SELECT max(revocation_epoch) INTO current_epoch
    FROM delegation_policy_revocations
    WHERE tenant_id = NEW.tenant_id;
  IF NEW.revocation_epoch <> coalesce(current_epoch, 0) + 1 THEN
    RAISE EXCEPTION 'delegation revocation requires next-epoch CAS'
      USING ERRCODE='40001';
  END IF;
  RETURN NEW;
END
$$;

CREATE OR REPLACE FUNCTION app.reject_delegation_policy_mutation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  RAISE EXCEPTION 'delegation policy history is append-only'
    USING ERRCODE='42501';
END
$$;

CREATE TRIGGER delegation_policy_insert_cas
  BEFORE INSERT ON delegation_policy_versions
  FOR EACH ROW EXECUTE FUNCTION app.enforce_delegation_policy_insert_cas();
CREATE TRIGGER delegation_revocation_insert_cas
  BEFORE INSERT ON delegation_policy_revocations
  FOR EACH ROW EXECUTE FUNCTION app.enforce_delegation_revocation_insert_cas();
CREATE TRIGGER delegation_policy_versions_append_only
  BEFORE UPDATE OR DELETE ON delegation_policy_versions
  FOR EACH ROW EXECUTE FUNCTION app.reject_delegation_policy_mutation();
CREATE TRIGGER delegation_policy_revocations_append_only
  BEFORE UPDATE OR DELETE ON delegation_policy_revocations
  FOR EACH ROW EXECUTE FUNCTION app.reject_delegation_policy_mutation();

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'delegation_policy_versions', 'delegation_policy_revocations'
  ] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY tenant_isolation ON %I FOR ALL TO app '
      'USING (tenant_id = app.current_tenant_id()) '
      'WITH CHECK (tenant_id = app.current_tenant_id())', t
    );
  END LOOP;
END
$$;

GRANT SELECT,INSERT ON delegation_policy_versions TO app;
GRANT SELECT ON delegation_policy_revocations TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON delegation_policy_versions,
  delegation_policy_revocations FROM app;
REVOKE ALL ON FUNCTION app.enforce_delegation_policy_insert_cas() FROM PUBLIC;
REVOKE ALL ON FUNCTION app.enforce_delegation_revocation_insert_cas() FROM PUBLIC;
REVOKE ALL ON FUNCTION app.reject_delegation_policy_mutation() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.enforce_delegation_policy_insert_cas() TO app;
GRANT EXECUTE ON FUNCTION app.enforce_delegation_revocation_insert_cas() TO app;
GRANT EXECUTE ON FUNCTION app.reject_delegation_policy_mutation() TO app;

COMMENT ON TABLE delegation_policy_versions IS
  'Explicit user policy versions compiled only into newly-created frozen snapshots';
COMMENT ON TABLE delegation_policy_revocations IS
  'Operator-controlled immediate deny overlay; never written by product or soft memory';
