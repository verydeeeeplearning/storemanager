-- Managed PostgreSQL: retention functions must work without a superuser owner.
-- Runtime app receives no membership, direct DML, or RLS bypass.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='soft_memory_retention_owner') THEN
    CREATE ROLE soft_memory_retention_owner NOLOGIN NOSUPERUSER NOBYPASSRLS
      NOCREATEDB NOCREATEROLE NOREPLICATION;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='soft_memory_retention_owner'
      AND (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication))
    OR EXISTS (SELECT 1 FROM pg_auth_members
      WHERE member='soft_memory_retention_owner'::regrole)
    OR pg_has_role('app','soft_memory_retention_owner','MEMBER')
    OR pg_has_role('authenticated','soft_memory_retention_owner','MEMBER') THEN
    RAISE EXCEPTION 'unsafe retention function owner privileges';
  END IF;
END $$;
GRANT soft_memory_retention_owner TO CURRENT_USER WITH INHERIT FALSE;
GRANT soft_memory_retention_owner TO CURRENT_USER WITH SET TRUE;
GRANT USAGE ON SCHEMA public, app TO soft_memory_retention_owner;
GRANT SELECT ON tenants, soft_memory_retention_health TO soft_memory_retention_owner;
GRANT INSERT, UPDATE ON soft_memory_retention_health TO soft_memory_retention_owner;
GRANT EXECUTE ON FUNCTION app.current_tenant_id(), app.current_actor_id(), app.current_actor_role()
  TO soft_memory_retention_owner;
CREATE POLICY retention_owner_tenants_read ON tenants FOR SELECT
  TO soft_memory_retention_owner USING (true);
CREATE POLICY retention_owner_health_read ON soft_memory_retention_health FOR SELECT
  TO soft_memory_retention_owner USING (true);
CREATE POLICY retention_owner_health_initialize ON soft_memory_retention_health FOR INSERT
  TO soft_memory_retention_owner WITH CHECK (true);
CREATE POLICY retention_owner_health_update ON soft_memory_retention_health FOR UPDATE
  TO soft_memory_retention_owner USING (tenant_id=app.current_tenant_id())
  WITH CHECK (tenant_id=app.current_tenant_id());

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
    OR app.current_actor_id() IS DISTINCT FROM 'soft-memory-retention-worker'
    OR app.current_actor_role() IS DISTINCT FROM 'platform_service_account'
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
    OR app.current_actor_id() IS DISTINCT FROM 'soft-memory-retention-worker'
    OR app.current_actor_role() IS DISTINCT FROM 'platform_service_account'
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
    OR p_max_age_seconds IS NULL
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

GRANT CREATE ON SCHEMA app TO soft_memory_retention_owner;
ALTER FUNCTION app.initialize_soft_memory_retention_health() OWNER TO soft_memory_retention_owner;
ALTER FUNCTION app.record_soft_memory_retention_success(uuid,timestamptz,integer)
  OWNER TO soft_memory_retention_owner;
ALTER FUNCTION app.record_soft_memory_retention_failure(uuid,timestamptz,text)
  OWNER TO soft_memory_retention_owner;
ALTER FUNCTION app.soft_memory_retention_ready(integer) OWNER TO soft_memory_retention_owner;
REVOKE CREATE ON SCHEMA app FROM soft_memory_retention_owner;

-- Repair only missing evidence; preserve real healthy/failed sweep records.
SET LOCAL ROLE soft_memory_retention_owner;
INSERT INTO soft_memory_retention_health(tenant_id,grace_expires_at)
SELECT id,clock_timestamp()+interval '1 hour' FROM tenants
ON CONFLICT (tenant_id) DO NOTHING;
RESET ROLE;
