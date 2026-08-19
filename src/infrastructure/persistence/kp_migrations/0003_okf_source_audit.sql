-- 원본 업로드의 **암호화 보관본** (PLAN_32 D9/A10 · 사용자 지시 2026-08-19).
--
-- 🔴 왜 이 마이그레이션이 이제야 생겼나: 테이블 DDL 이 `at_rest.py` 안의 런타임 함수
--    (`ensure_source_audit_table`)에만 있었고 그 함수를 **프로덕션에서 아무도 부르지
--    않았다.** 조문 1,780건을 넣은 뒤에도 이 테이블은 0행이었다. `at_rest.py` 주석이
--    "운영은 kp_migrations로 승급" 이라고 적어 둔 그 승급이 이 파일이다.
--
-- 🔒 **읽기 역할(kp_app)에게 주지 않는다.** kp_app 은 공개 검색 경로가 쓰는
--    NOBYPASSRLS reader 다. 이 테이블은 복호 가능한 원본이라, 검색 경로가 닿을 이유가
--    전혀 없다. 0002 가 `GRANT SELECT ON ALL TABLES IN SCHEMA ag_catalog` 를 했으므로
--    (그 시점 존재 테이블 한정) **명시적으로 회수**한다 — 순서에 기대지 않는다.
--
-- ⚠️ 암호문이라 안전하다고 보지 않는다. 키는 env(`AT_REST_KEY`) 하나뿐이고 유출되면
--    전부 풀린다. RLS 는 그 가정이 깨졌을 때를 위한 두 번째 벽이다.

LOAD 'age';
SET search_path = ag_catalog, public;

CREATE TABLE IF NOT EXISTS okf_source_audit (
  doc_id         text NOT NULL,
  tenant         text NOT NULL DEFAULT '',
  content_cipher bytea NOT NULL,               -- pgp_sym_encrypt(원본, AT_REST_KEY)
  -- 🔒 **평문의 해석 방법을 함께 적는다.** 텍스트 문서는 그대로, PDF·이미지 같은 바이너리는
  --    base64 로 담는다. 판별자 없이 두 인코딩을 한 컬럼에 섞으면 복호한 쪽이 그것이
  --    본문인지 base64 인지 알 수 없다 — 그리고 대개 **본문으로 읽어 버린다**.
  --    바이너리를 빼는 선택지도 있었지만, PII 를 가장 많이 나르는 것이 PDF 다.
  content_encoding text NOT NULL DEFAULT 'utf-8'
    CHECK (content_encoding IN ('utf-8', 'base64')),
  created_at     timestamptz NOT NULL DEFAULT now()
);

-- 이 마이그레이션 이전에 만들어진 테이블에도 컬럼을 더한다(런타임 DDL 로 생겼을 수 있다).
ALTER TABLE okf_source_audit
  ADD COLUMN IF NOT EXISTS content_encoding text NOT NULL DEFAULT 'utf-8';

-- ⚠️ `ADD COLUMN` 만으로는 **CHECK 이 따라오지 않는다.** 위 CREATE 를 탄 새 DB 에만 제약이
--    생기고, 런타임 DDL 로 먼저 만들어진 테이블은 판별자에 아무 값이나 받는다 — 그러면
--    복호한 쪽이 인코딩을 믿을 수 없게 되어 컬럼을 둔 의미가 없어진다.
--    PG 는 `ADD CONSTRAINT IF NOT EXISTS` 가 없으므로 존재를 직접 본다.
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'okf_source_audit_content_encoding_check'
  ) THEN
    ALTER TABLE okf_source_audit
      ADD CONSTRAINT okf_source_audit_content_encoding_check
      CHECK (content_encoding IN ('utf-8', 'base64'));
  END IF;
END
$$;

-- 멱등 upsert 의 충돌 대상. 같은 문서를 다시 올리면 덮어쓴다.
-- ⚠️ doc_id 단독 PK 이면 **다른 테넌트의 같은 doc_id 가 서로를 덮어쓴다**(감사 원문 유출).
ALTER TABLE okf_source_audit DROP CONSTRAINT IF EXISTS okf_source_audit_pkey;
ALTER TABLE okf_source_audit
  ADD CONSTRAINT okf_source_audit_pkey PRIMARY KEY (tenant, doc_id);

ALTER TABLE okf_source_audit ENABLE ROW LEVEL SECURITY;
ALTER TABLE okf_source_audit FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS kp_source_audit_tenant_isolation ON okf_source_audit;
CREATE POLICY kp_source_audit_tenant_isolation ON okf_source_audit
  FOR ALL
  USING (
    current_setting('app.tenant_id', true) IS NOT NULL
    AND current_setting('app.tenant_id', true) <> ''
    AND tenant = current_setting('app.tenant_id', true)
  );

-- 🔒 reader 는 이 테이블을 **볼 수 없다**. RLS 정책보다 앞선 방어선이다.
REVOKE ALL ON okf_source_audit FROM kp_app;
