-- PLAN_01 Phase 4/6 · PLAN_27 Task 1/3 · SPEC §3.0.2·§5.5.2 — Durable runtime + approval/outbox.
-- 전부 tenant 소유 → RLS(USING+WITH CHECK) 적용. app role GRANT 재적용(신규 테이블 커버).

CREATE TABLE graph_runs (
  run_id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  run_version int NOT NULL DEFAULT 0,        -- CAS 버전
  status text NOT NULL,
  lease_owner text,                          -- worker-owned 전이 lease
  lease_expires_at timestamptz,
  termination_reason text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, run_id)
);

CREATE TABLE graph_checkpoints (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants,
  run_id uuid NOT NULL,
  event_name text NOT NULL,                  -- context_loaded|planned|model.turn.before|tool_result.after|...
  payload_ref text,
  seq bigint GENERATED ALWAYS AS IDENTITY,   -- 경계 순서
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, run_id) REFERENCES graph_runs(tenant_id, run_id)
);

-- SPEC §5.5.2 approval/outbox lifecycle DDL.
CREATE TABLE approval_requests (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  run_id uuid NOT NULL,
  tool_call_id uuid NOT NULL,
  requester_actor_id uuid NOT NULL,
  required_role text NOT NULL,
  action_risk_tier text NOT NULL CHECK (action_risk_tier IN ('R2','R3','R4')),
  target_kind text NOT NULL,
  target_id text NOT NULL,
  action_hash text NOT NULL,
  preview_hash text NOT NULL,
  idempotency_key text NOT NULL,
  status text NOT NULL CHECK (status IN ('pending','approved','rejected','expired','cancelled')),
  created_at timestamptz NOT NULL DEFAULT now(),
  decided_at timestamptz,
  decided_by uuid,
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, idempotency_key),
  UNIQUE (tenant_id, target_kind, target_id, action_hash),
  FOREIGN KEY (tenant_id, run_id) REFERENCES graph_runs(tenant_id, run_id)
);

CREATE TABLE graph_resumes (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  run_id uuid NOT NULL,
  approval_request_id uuid NOT NULL REFERENCES approval_requests(id),
  resume_nonce text NOT NULL,
  consumed_at timestamptz,
  UNIQUE (tenant_id, approval_request_id),
  UNIQUE (tenant_id, resume_nonce),
  FOREIGN KEY (tenant_id, run_id) REFERENCES graph_runs(tenant_id, run_id),
  FOREIGN KEY (tenant_id, approval_request_id) REFERENCES approval_requests(tenant_id, id)
);

CREATE TABLE outbox (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  approval_request_id uuid REFERENCES approval_requests(id),
  idempotency_key text NOT NULL,
  job_type text NOT NULL,
  payload_ref text NOT NULL,
  status text NOT NULL CHECK (status IN ('pending','leased','dispatched','failed','dead_letter')),
  attempts int NOT NULL DEFAULT 0,
  lease_owner text,
  lease_expires_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, idempotency_key),
  UNIQUE (approval_request_id),
  FOREIGN KEY (tenant_id, approval_request_id) REFERENCES approval_requests(tenant_id, id)
);

-- 외부 호출 raw/normalized 분리 저장 (provider delivery dedupe — SPEC §5.5.2 driver_calls).
CREATE TABLE driver_calls (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants,
  outbox_id uuid,
  idempotency_key text NOT NULL,
  raw_response_ref text,                     -- 외부 응답 원본
  normalized_ref text,                       -- 정규화 산출물
  status text,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, outbox_id) REFERENCES outbox(tenant_id, id)
);

-- RLS: 전부 tenant 소유. USING + WITH CHECK.
DO $$
DECLARE
  t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'graph_runs','graph_checkpoints','approval_requests','graph_resumes','outbox','driver_calls'
  ]
  LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($f$
      CREATE POLICY tenant_isolation ON %I
        FOR ALL
        USING      (tenant_id = current_setting('app.tenant_id', true)::uuid)
        WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid)
    $f$, t);
  END LOOP;
END
$$;

-- 신규 테이블에도 app role 권한 부여(0002 GRANT는 이 테이블 생성 전이라 미포함).
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app;
