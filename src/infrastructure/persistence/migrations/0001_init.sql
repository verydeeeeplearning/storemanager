-- PLAN_01 Phase 2 · SPEC §7.1 — State Plane 핵심 DDL.
-- 테넌시 불변식(MUST): 모든 테넌트 소유 테이블은 tenant_id uuid NOT NULL을 직접 컬럼으로 보유한다.
-- store_id 보유 테이블은 (tenant_id, store_id) 복합 FK로 "그 매장이 그 테넌트 소속"을 DB가 강제한다.
-- 이를 위해 stores에 UNIQUE (tenant_id, id)를 둔다.

CREATE TABLE tenants (
  id uuid PRIMARY KEY,
  name text,
  plan text,
  status text,
  created_at timestamptz DEFAULT now()
);

CREATE TABLE stores (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  name text,
  biz_type text,
  region text,
  UNIQUE (tenant_id, id)                 -- 복합 FK 대상키
);

CREATE TABLE users (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NULL,
  role text NOT NULL,
  channel_ids jsonb DEFAULT '{}',
  UNIQUE (tenant_id, id),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
                                         -- store_id NULL(본사 사용자)이면 MATCH SIMPLE로 미검증
);

CREATE TABLE manual_checks (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  manual_id text,
  submitted_by uuid,
  photo_object_path text,
  captured_at timestamptz NOT NULL,
  received_at timestamptz NOT NULL DEFAULT now(),
  content_sha256 text,
  status text,
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);

CREATE TABLE shifts (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  user_id uuid,
  start_at timestamptz,
  end_at timestamptz,
  role text,
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  FOREIGN KEY (tenant_id, user_id) REFERENCES users(tenant_id, id)
);

CREATE TABLE sales (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  sold_at timestamptz,
  menu_id text,
  qty int,
  amount numeric,
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);

CREATE TABLE pending_writes (
  id uuid PRIMARY KEY,
  tenant_id uuid NULL,                   -- NULL = platform 전역 자산(MutabilityTier T0/T1)
  kind text,
  target text,
  diff jsonb,
  proposer text,
  rationale text,
  status text DEFAULT 'staged',
  created_at timestamptz DEFAULT now()
);

CREATE TABLE autonomy_state (
  tenant_id uuid NOT NULL,
  capability text,
  level int,
  PRIMARY KEY (tenant_id, capability)
);

CREATE TABLE telemetry (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid,
  capability text,
  metric text,
  value numeric,
  ts timestamptz
);

-- 전역(platform) 행을 허용하는 카탈로그성 테이블 (tenant_id NULL = 전역).
CREATE TABLE grants_catalog (
  id uuid PRIMARY KEY,
  tenant_id uuid NULL,
  source text,
  biz_type text,
  region text,
  deadline timestamptz
);

-- ── capability 테이블 (SPEC §2.2·§7.1 "동일 패턴") — 전부 tenant_id NOT NULL ──
CREATE TABLE labor_calcs (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  shift_id uuid,
  gross numeric,
  allowances jsonb,
  insurance jsonb,
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);

CREATE TABLE grant_applications (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  grant_id uuid,
  draft jsonb,
  status text,
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);

CREATE TABLE reviews (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  platform text,
  body text,
  rating int,
  UNIQUE (tenant_id, id),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);

CREATE TABLE review_replies (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  review_id uuid,
  draft text,
  status text,
  published_at timestamptz,
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  FOREIGN KEY (tenant_id, review_id) REFERENCES reviews(tenant_id, id)
);

CREATE TABLE campaigns (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  name text,
  kind text,
  status text,
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);

CREATE TABLE orders (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  item text,
  qty int,
  recommended_at timestamptz,
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);

CREATE TABLE forecasts (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  type text,
  horizon text,
  value numeric,
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);

CREATE TABLE locations (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  address text,
  brief text
);

CREATE TABLE sessions (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid,
  actor_id uuid,
  started_at timestamptz,
  UNIQUE (tenant_id, id),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
                                         -- store_id NULL(본사 세션) → MATCH SIMPLE 미검증
);

CREATE TABLE messages (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  session_id uuid,
  role text,
  content text,
  ts timestamptz,
  FOREIGN KEY (tenant_id, session_id) REFERENCES sessions(tenant_id, id)
);

CREATE TABLE audit_log (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  actor_id uuid,
  action text,
  target text,
  ts timestamptz,
  diff_ref text
);
