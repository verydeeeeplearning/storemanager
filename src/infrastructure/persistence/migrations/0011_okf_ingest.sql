-- OKF 문서 인입 잡 큐 (PLAN_32 §2.1·§3).
-- enqueue가 잡을 적재(status=pending) → 인입 워커가 claim해 process_document_complete로 소비.
-- tenant 소유 → RLS(USING+WITH CHECK) + app GRANT. 멱등=UNIQUE(tenant_id, idempotency_key).

CREATE TABLE okf_ingest_jobs (
  track_id      uuid PRIMARY KEY,
  tenant_id     uuid NOT NULL REFERENCES tenants(id),
  doc_id        text NOT NULL,
  workspace     text NOT NULL,                  -- LightRAG 테넌트 격리(D3) — 빈값 거부는 앱레벨
  scope         text NOT NULL CHECK (scope IN ('tenant','global')),
  storage_key   text NOT NULL,
  content_type  text NOT NULL,
  content_hash  text NOT NULL,                  -- 중복 문서 식별
  source_type   text NOT NULL,
  trust_level   text NOT NULL,
  review_status text NOT NULL,
  sensitivity   text NOT NULL,
  uploader_actor_id text NOT NULL DEFAULT '',
  uploader_role text NOT NULL DEFAULT '',
  store_id      text,
  uploader_context text NOT NULL DEFAULT '',    -- D12 신뢰 grounding(doc 본문은 여전히 untrusted)
  idempotency_key text NOT NULL,                -- enqueue 멱등 키
  status        text NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','parsing','analyzing','processing',
                      'preprocessed','processed','failed')),
  attempts      int NOT NULL DEFAULT 0,
  lease_owner   text,
  lease_expires_at timestamptz,
  error         text,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, idempotency_key)
);

CREATE INDEX okf_ingest_jobs_due_idx ON okf_ingest_jobs (created_at) WHERE status = 'pending';

ALTER TABLE okf_ingest_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE okf_ingest_jobs FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON okf_ingest_jobs
  FOR ALL
  USING      (tenant_id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);

GRANT SELECT, INSERT, UPDATE, DELETE ON okf_ingest_jobs TO app;
