-- Durable soft-memory retention health and production readiness evidence.
--
-- A newly migrated or newly created tenant receives a short explicit bootstrap
-- grace window.  The first scheduler tick must replace that pending state with a
-- real successful sweep.  A failed sweep is unhealthy immediately; a successful
-- sweep becomes unhealthy when it is older than the configured runtime SLA.

CREATE TABLE soft_memory_retention_health (
  tenant_id uuid PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
  status text NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','healthy','failed')),
  grace_expires_at timestamptz NOT NULL
    DEFAULT (clock_timestamp() + interval '15 minutes'),
  last_attempt_at timestamptz,
  last_success_at timestamptz,
  last_failure_at timestamptz,
  consecutive_failures integer NOT NULL DEFAULT 0
    CHECK (consecutive_failures >= 0),
  last_expired_count integer
    CHECK (last_expired_count IS NULL OR last_expired_count >= 0),
  failure_code text
    CHECK (failure_code IS NULL OR failure_code ~ '^[A-Za-z0-9_.:-]{1,120}$'),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  CHECK (
    (status = 'pending'
      AND last_attempt_at IS NULL
      AND last_success_at IS NULL
      AND last_failure_at IS NULL
      AND consecutive_failures = 0
      AND last_expired_count IS NULL
      AND failure_code IS NULL)
    OR
    (status = 'healthy'
      AND last_attempt_at IS NOT NULL
      AND last_success_at = last_attempt_at
      AND consecutive_failures = 0
      AND last_expired_count IS NOT NULL
      AND failure_code IS NULL)
    OR
    (status = 'failed'
      AND last_attempt_at IS NOT NULL
      AND last_failure_at = last_attempt_at
      AND consecutive_failures > 0
      AND failure_code IS NOT NULL)
  )
);

ALTER TABLE soft_memory_retention_health ENABLE ROW LEVEL SECURITY;
ALTER TABLE soft_memory_retention_health FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON soft_memory_retention_health
  FOR SELECT
  USING (tenant_id = current_setting('app.tenant_id', true)::uuid);

CREATE OR REPLACE FUNCTION app.initialize_soft_memory_retention_health()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
BEGIN
  INSERT INTO public.soft_memory_retention_health(tenant_id)
  VALUES (NEW.id)
  ON CONFLICT (tenant_id) DO NOTHING;
  RETURN NEW;
END
$$;

REVOKE ALL ON FUNCTION app.initialize_soft_memory_retention_health() FROM PUBLIC;
DROP TRIGGER IF EXISTS initialize_soft_memory_retention_health ON tenants;
CREATE TRIGGER initialize_soft_memory_retention_health
  AFTER INSERT ON tenants
  FOR EACH ROW EXECUTE FUNCTION app.initialize_soft_memory_retention_health();

-- A production rollout may spend tens of minutes in migrations, protected
-- baseline bootstrap, image deployment, and zero-traffic smoke checks before the
-- scheduler can issue its first tick.  Existing tenants therefore get a one-time
-- rollout grace; tenants created after rollout use the tighter 15-minute default.
INSERT INTO soft_memory_retention_health(tenant_id,grace_expires_at)
SELECT id,clock_timestamp()+interval '1 hour' FROM tenants
ON CONFLICT (tenant_id) DO NOTHING;

CREATE OR REPLACE FUNCTION app.record_soft_memory_retention_success(
  p_tenant_id uuid,
  p_attempted_at timestamptz,
  p_expired_count integer
) RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF session_user <> 'app'
    OR p_tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR app.current_actor_id() <> 'soft-memory-retention-worker'
    OR app.current_actor_role() <> 'platform_service_account'
  THEN
    RAISE EXCEPTION 'soft-memory retention health authority denied'
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF p_attempted_at IS NULL
    OR p_attempted_at > clock_timestamp() + interval '1 minute'
    OR p_expired_count IS NULL
    OR p_expired_count < 0
  THEN
    RAISE EXCEPTION 'soft-memory retention success evidence invalid'
      USING ERRCODE = 'check_violation';
  END IF;
  INSERT INTO soft_memory_retention_health(
    tenant_id,status,last_attempt_at,last_success_at,consecutive_failures,
    last_expired_count,failure_code,updated_at
  ) VALUES (
    p_tenant_id,'healthy',p_attempted_at,p_attempted_at,0,
    p_expired_count,NULL,clock_timestamp()
  )
  ON CONFLICT (tenant_id) DO UPDATE SET
    status='healthy',last_attempt_at=EXCLUDED.last_attempt_at,
    last_success_at=EXCLUDED.last_success_at,consecutive_failures=0,
    last_expired_count=EXCLUDED.last_expired_count,failure_code=NULL,
    updated_at=clock_timestamp()
  WHERE soft_memory_retention_health.last_attempt_at IS NULL
     OR EXCLUDED.last_attempt_at >= soft_memory_retention_health.last_attempt_at;
END
$$;

CREATE OR REPLACE FUNCTION app.record_soft_memory_retention_failure(
  p_tenant_id uuid,
  p_attempted_at timestamptz,
  p_failure_code text
) RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF session_user <> 'app'
    OR p_tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR app.current_actor_id() <> 'soft-memory-retention-worker'
    OR app.current_actor_role() <> 'platform_service_account'
  THEN
    RAISE EXCEPTION 'soft-memory retention health authority denied'
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF p_attempted_at IS NULL
    OR p_attempted_at > clock_timestamp() + interval '1 minute'
    OR p_failure_code IS NULL
    OR p_failure_code !~ '^[A-Za-z0-9_.:-]{1,120}$'
  THEN
    RAISE EXCEPTION 'soft-memory retention failure evidence invalid'
      USING ERRCODE = 'check_violation';
  END IF;
  INSERT INTO soft_memory_retention_health(
    tenant_id,status,last_attempt_at,last_failure_at,consecutive_failures,
    failure_code,updated_at
  ) VALUES (
    p_tenant_id,'failed',p_attempted_at,p_attempted_at,1,
    p_failure_code,clock_timestamp()
  )
  ON CONFLICT (tenant_id) DO UPDATE SET
    status='failed',last_attempt_at=EXCLUDED.last_attempt_at,
    last_failure_at=EXCLUDED.last_failure_at,
    consecutive_failures=soft_memory_retention_health.consecutive_failures+1,
    failure_code=EXCLUDED.failure_code,updated_at=clock_timestamp()
  WHERE soft_memory_retention_health.last_attempt_at IS NULL
     OR EXCLUDED.last_attempt_at >= soft_memory_retention_health.last_attempt_at;
END
$$;

CREATE OR REPLACE FUNCTION app.soft_memory_retention_ready(
  p_max_age_seconds integer
) RETURNS boolean
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
BEGIN
  IF session_user <> 'app'
    OR p_max_age_seconds < 60
    OR p_max_age_seconds > 86400
  THEN
    RETURN false;
  END IF;
  RETURN NOT EXISTS (
    SELECT 1
    FROM tenants AS tenant
    LEFT JOIN soft_memory_retention_health AS health
      ON health.tenant_id=tenant.id
    WHERE health.tenant_id IS NULL
      OR (health.status='pending' AND health.grace_expires_at < statement_timestamp())
      OR health.status='failed'
      OR (health.status='healthy' AND health.last_success_at <
          statement_timestamp() - make_interval(secs => p_max_age_seconds))
  );
END
$$;

REVOKE ALL ON FUNCTION app.record_soft_memory_retention_success(uuid,timestamptz,integer)
  FROM PUBLIC;
REVOKE ALL ON FUNCTION app.record_soft_memory_retention_failure(uuid,timestamptz,text)
  FROM PUBLIC;
REVOKE ALL ON FUNCTION app.soft_memory_retention_ready(integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.record_soft_memory_retention_success(uuid,timestamptz,integer)
  TO app;
GRANT EXECUTE ON FUNCTION app.record_soft_memory_retention_failure(uuid,timestamptz,text)
  TO app;
GRANT EXECUTE ON FUNCTION app.soft_memory_retention_ready(integer) TO app;
GRANT SELECT ON soft_memory_retention_health TO app;

COMMENT ON TABLE soft_memory_retention_health IS
  'Durable per-tenant retention sweep SLA evidence; never stores memory values';
