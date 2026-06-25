-- PLAN_32 OKF Knowledge Plane 스키마 (kp-db: PG16+AGE+pgvector). TRAJECTORY C1.
-- ⚠️ State Plane(storeos-db) 마이그레이션과 별개 DB다 — kp-db 전용 러너로 적용한다.
-- AGE 함수는 LOAD 'age' + ag_catalog search_path 필요(initdb에서 DB 기본 search_path 설정됨).

LOAD 'age';
SET search_path = ag_catalog, public;

-- Concept graph (source of truth). 멱등: 이미 있으면 skip.
SELECT create_graph('okf')
WHERE NOT EXISTS (SELECT 1 FROM ag_graph WHERE name = 'okf');

-- 임베딩(hybrid search). cid = Concept.cid. tenant ''=전역, workspace 격리(D4).
CREATE TABLE IF NOT EXISTS okf_embeddings (
  cid       text PRIMARY KEY,
  tenant    text NOT NULL DEFAULT '',
  workspace text NOT NULL DEFAULT 'default',
  embedding vector(1536) NOT NULL          -- OpenAI text-embedding-3-small (D3/D12 확정은 PLAN_32 §0.4)
);
CREATE INDEX IF NOT EXISTS okf_emb_tenant_ws_idx ON okf_embeddings (tenant, workspace);
