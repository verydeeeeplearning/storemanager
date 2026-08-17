-- PLAN_50 Phase 1 — 정제 요약 저장소.
--
-- 🔴 **왜 지금 생기나**: 사고·고객문의 인입 계약이 `redacted:` 참조를 **필수**로 받는데
--    그 참조가 가리키는 것을 저장하는 곳이 없었다. 에이전트 경로마저
--    `f"redacted:{dedupe_key}"` 로 가리킬 대상 없는 문자열을 만든다(`incidents.py:607`).
--    그래서 F09 는 "사고가 무엇인지" 를 아무도 모르는 상태였다.
--
-- 🔒 **복합 FK 로 매장을 건다.** `REFERENCES stores(id)` 만 걸면 다른 테넌트의 매장 id 를
--    넣어도 FK 가 통과한다 — 이 레포가 `0001_init` 부터 지켜 온 규약이다.
CREATE TABLE redacted_summaries (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  purpose text NOT NULL CHECK (purpose IN ('incident_summary','customer_case_body')),
  body text NOT NULL,
  body_sha256 text NOT NULL CHECK (body_sha256 ~ '^[0-9a-f]{64}$'),
  author_id text NOT NULL CHECK (length(author_id) BETWEEN 1 AND 200),
  author_role text NOT NULL CHECK (length(author_role) BETWEEN 1 AND 40),
  idempotency_key text NOT NULL CHECK (length(idempotency_key) BETWEEN 8 AND 200),
  created_at timestamptz NOT NULL DEFAULT now(),
  retention_until timestamptz NOT NULL,

  -- 🔒 **`octet_length` 이지 `length` 가 아니다.** `length` 는 문자 수라 한글 2000자를
  --    허용하고 그건 6000바이트다 — 도메인 한도(2000바이트)와 어긋난다. 그러면 DB 는
  --    받고 도메인은 거부하는 값이 생기고, 그 불일치는 재적재·마이그레이션에서 터진다.
  CONSTRAINT redacted_summaries_body_bounded
    CHECK (octet_length(body) BETWEEN 1 AND 2000),
  CONSTRAINT redacted_summaries_retention_after_creation
    CHECK (retention_until > created_at),
  CONSTRAINT redacted_summaries_idempotent UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);

CREATE INDEX redacted_summaries_store_idx
  ON redacted_summaries (tenant_id, store_id, created_at DESC);

COMMENT ON TABLE redacted_summaries IS
  'PLAN_50: `redacted:<id>` 참조가 가리키는 실제 텍스트. 구조화 식별자(전화·이메일·주민·사업자번호)와 자격증명은 저장 전에 거부된다. 사람 이름은 막지 못한다 — 그 자리는 RLS·멤버십·보존기한이 맡는다.';

DO $$
BEGIN
  EXECUTE 'ALTER TABLE redacted_summaries ENABLE ROW LEVEL SECURITY';
  EXECUTE 'ALTER TABLE redacted_summaries FORCE ROW LEVEL SECURITY';
  EXECUTE
    'CREATE POLICY tenant_isolation ON redacted_summaries FOR ALL TO app '
    'USING (tenant_id=app.current_tenant_id()) '
    'WITH CHECK (tenant_id=app.current_tenant_id())';
END
$$;

-- 🔒 **추가 전용이다.** 요약은 "누가 그때 무엇을 썼는가" 의 기록이라 나중에 고치면
--    사고 경위가 조용히 바뀐다. 정정이 필요하면 새 요약을 쓰고 새 참조를 단다.
--    보존기한 만료 삭제는 app 역할이 아니라 별도 purge 경로가 맡는다(이 계획 범위 밖).
GRANT SELECT, INSERT ON redacted_summaries TO app;
REVOKE UPDATE, DELETE, TRUNCATE ON redacted_summaries FROM app;
