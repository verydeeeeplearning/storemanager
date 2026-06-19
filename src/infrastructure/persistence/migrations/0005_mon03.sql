-- PLAN_04 Phase 2 (MON-03) — grants_catalog 비정형 추출 추적 메타 확장.
-- 0001의 최소 grants_catalog(id, tenant_id NULL, source, biz_type, region, deadline)에
-- 공고 추적 메타를 더한다: source_url·공고ID(external_id)·추출일·confidence + 소스유형/신뢰/주입정책.
-- RLS(tenant_or_global)는 0002에서 이미 적용됨 — 컬럼 추가는 정책에 영향 없음.

ALTER TABLE grants_catalog
  ADD COLUMN IF NOT EXISTS external_id      text,
  ADD COLUMN IF NOT EXISTS title            text,
  ADD COLUMN IF NOT EXISTS source_url       text,
  ADD COLUMN IF NOT EXISTS source_type      text,
  ADD COLUMN IF NOT EXISTS trust_level      text,
  ADD COLUMN IF NOT EXISTS injection_policy text,
  ADD COLUMN IF NOT EXISTS confidence       numeric,
  ADD COLUMN IF NOT EXISTS ttl_days         int,
  ADD COLUMN IF NOT EXISTS extracted_at     timestamptz,
  ADD COLUMN IF NOT EXISTS apply_start      text,
  ADD COLUMN IF NOT EXISTS apply_end        text;

-- 공고ID 전역 유일 — 중복 수집 idempotent 보장(같은 external_id 재적재 차단).
ALTER TABLE grants_catalog
  ADD CONSTRAINT grants_catalog_external_id_key UNIQUE (external_id);
