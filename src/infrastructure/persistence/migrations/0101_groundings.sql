-- PLAN_61 Phase 5.15 (0101): 선언 항목 ↔ 근거 4종.
--
-- 🔴 왜 이 표가 필요한가. 이 제품의 고객은 **기준이 없는 상태로 시작한다.** 그래서 기준을
--    입력이 아니라 **산출물**로 놓고, 그 근거를 1급 데이터로 둔다:
--
--      observed   이 매장 실측 분포        → M1   "평소와 다른데 맞나요"
--      default    업종 기본값(우리 것)     → M1   "임시 기준"
--      confirmed  사람이 한 번 ✓          → M2   판정 · **차단 가능**
--      document   문서 span               → M3   판정 · 차단 가능
--
-- 🔒 **성숙도 컬럼이 없다.** 성숙도는 `kind` 에서 파생한다 — 저장하면 언젠가 시드나
--    마이그레이션이 M2 를 박고, 그러면 **확인받지 않은 기준이 차단 권한을 갖는다.**
--
-- 🔒 **종류별 필수 필드를 DB 도 강제한다.** 도메인 생성자가 이미 막지만, API 를 우회한
--    시드·마이그레이션이 들어오는 문이 있고 그때 도메인은 관여하지 않는다. 빈 근거가
--    성숙도를 올리는 것은 곧 권한 상승이다.

CREATE TABLE work_item_groundings (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  grounding_id uuid NOT NULL,
  template_id uuid NOT NULL,
  template_version integer NOT NULL,
  item_id text NOT NULL,
  kind text NOT NULL CHECK (kind IN ('observed','default','confirmed','document')),

  -- observed — 이 매장 실측 분포
  observed_lo numeric NULL,
  observed_hi numeric NULL,
  observed_n integer NULL CHECK (observed_n IS NULL OR observed_n > 0),
  observed_window_days integer NULL CHECK (observed_window_days IS NULL OR observed_window_days > 0),

  -- default — 업종 기본값 (우리가 깔았지 사람이 고른 것이 아니다)
  default_source text NULL,

  -- confirmed — 사람이 한 번 ✓. 🔒 M2 는 차단 권한이라 익명 확인은 없다.
  confirmed_by text NULL,
  confirmed_at timestamptz NULL,

  -- document — 원문 span
  doc_id text NULL,
  page_idx integer NULL CHECK (page_idx IS NULL OR page_idx >= 0),
  excerpt_hash text NULL CHECK (excerpt_hash IS NULL OR excerpt_hash ~ '^[0-9a-f]{64}$'),

  created_at timestamptz NOT NULL DEFAULT now(),

  PRIMARY KEY (tenant_id, grounding_id),
  FOREIGN KEY (tenant_id, template_id, template_version, item_id)
    REFERENCES operation_template_items(tenant_id, template_id, template_version, item_id),

  CONSTRAINT work_item_groundings_observed_complete CHECK (
    kind <> 'observed' OR (observed_lo IS NOT NULL AND observed_hi IS NOT NULL
      AND observed_n IS NOT NULL AND observed_window_days IS NOT NULL)),
  -- 🥇 뒤집힌 범위는 조용히 **아무것도 안 맞는** 범위가 된다 — 판정이 언제나 '벗어남'.
  CONSTRAINT work_item_groundings_observed_ordered CHECK (
    observed_lo IS NULL OR observed_hi IS NULL OR observed_lo <= observed_hi),
  CONSTRAINT work_item_groundings_default_complete CHECK (
    kind <> 'default' OR default_source IS NOT NULL),
  CONSTRAINT work_item_groundings_confirmed_complete CHECK (
    kind <> 'confirmed' OR (confirmed_by IS NOT NULL AND confirmed_at IS NOT NULL)),
  -- 🔒 `doc_id` 에 '#' 이 있으면 `doc_id#p{n}` 접기가 조용히 다른 쪽을 준다(Phase 0.3).
  CONSTRAINT work_item_groundings_document_complete CHECK (
    kind <> 'document' OR (doc_id IS NOT NULL AND position('#' in doc_id) = 0
      AND page_idx IS NOT NULL AND excerpt_hash IS NOT NULL))
);

CREATE INDEX work_item_groundings_item_idx
  ON work_item_groundings (tenant_id, template_id, template_version, item_id, kind);

ALTER TABLE work_item_groundings ENABLE ROW LEVEL SECURITY;
ALTER TABLE work_item_groundings FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON work_item_groundings FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());

-- 🔒 `confirmed` 행은 `app` 이 INSERT 한다 — 사람의 확인이 제품 표면에서 오기 때문이다.
--    `UPDATE`·`DELETE` 는 주지 않는다: 확인을 **취소**하려면 행을 지우는 것이 아니라
--    **철회 행**이 필요하고(누가 언제 무엇을 되돌렸는지가 감사 대상이다), 그 설계는
--    Phase 6 이 소유한다.
GRANT SELECT, INSERT ON work_item_groundings TO app, authenticated;
REVOKE UPDATE, DELETE, TRUNCATE ON work_item_groundings FROM app, authenticated;
