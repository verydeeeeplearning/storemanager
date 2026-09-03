-- PLAN_61 Phase 7 (0105): 배포 대상·발효·도달, 그리고 문서 개정의 재승인.
--
-- ⚠️ **번호가 두 번 밀렸다.** 계획서는 `0103` 을 적었는데 `0103` 은 6.12
--    (`standard_confirmations`), `0104` 는 6.4(`standard_declines`) 가 썼다.
--
-- 🔴 **배포는 복사가 아니다.** 매장은 브랜드 선언을 상속한다(Phase 1). 그러니 이 표들이
--    담는 것은 매장별 사본이 아니라 **수신인 명부와 도달 증거**다. 대상 목록은 상속을
--    거르지 않는다 — 그 결정과 근거는 `test/integration/test_declaration_distribution.py`
--    머리말에 있고, `test_a_store_outside_the_target_list_still_inherits` 가 고정한다.

CREATE TABLE declaration_distributions (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  distribution_id uuid NOT NULL,
  template_id uuid NOT NULL,
  template_version integer NOT NULL CHECK (template_version > 0),
  -- 🔒 예약이다. `effective_from` 이 미래면 아직 적용되지 않는다 — 그 판단은
  --    `operation_templates.effective_from` 을 읽는 쪽이 하고, 여기 값은 그 사본이다.
  effective_from timestamptz NOT NULL,
  -- 🥇 **둘 다 옳은 답이 있는 상황이다.** 위생 점검은 유지가 맞고 법령 변경은 전환이
  --    맞다. 그래서 코드가 정하지 않고 **배포가 정한다**.
  in_flight_policy text NOT NULL CHECK (in_flight_policy IN ('keep','switch')),
  distributed_by text NOT NULL CHECK (btrim(distributed_by) <> ''),
  distributed_at timestamptz NOT NULL DEFAULT now(),

  PRIMARY KEY (tenant_id, distribution_id),
  FOREIGN KEY (tenant_id, template_id, template_version)
    REFERENCES operation_templates(tenant_id, template_id, version)
);

CREATE TABLE declaration_distribution_targets (
  tenant_id uuid NOT NULL,
  distribution_id uuid NOT NULL,
  store_id uuid NOT NULL,
  -- 🔴 **`NULL` 로 시작한다.** *"보냈다"* 와 *"닿았다"* 는 다른 사실이고, 둘을 같은
  --    순간에 적으면 도달 확인이라는 개념이 사라진다(분쟁 시 그것이 유일한 증거다).
  reached_at timestamptz NULL,

  PRIMARY KEY (tenant_id, distribution_id, store_id),
  FOREIGN KEY (tenant_id, distribution_id)
    REFERENCES declaration_distributions(tenant_id, distribution_id),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);

-- 재승인 대기 — 문서 개정이 만든다 (7.3).
--
-- 🥇 **지목하지 않는 쪽이 더 중요하다.** 같은 문서의 다른 쪽만 바뀌었는데 전 항목을
--    재승인 대기로 올리면 아무도 안 본다 — 그때부터 이 표는 장식이다.
CREATE TABLE standard_revision_reviews (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  review_id uuid NOT NULL,
  template_id uuid NOT NULL,
  template_version integer NOT NULL CHECK (template_version > 0),
  item_id text NOT NULL CHECK (btrim(item_id) <> '' AND char_length(item_id) <= 100),
  doc_id text NOT NULL CHECK (btrim(doc_id) <> '' AND position('#' IN doc_id) = 0),
  page_idx integer NOT NULL CHECK (page_idx >= 0),
  old_excerpt_hash text NOT NULL CHECK (old_excerpt_hash ~ '^[0-9a-f]{64}$'),
  new_excerpt_hash text NOT NULL CHECK (new_excerpt_hash ~ '^[0-9a-f]{64}$'),
  -- 🔒 바뀐 것이 없으면 재승인이 아니다. 같은 해시로 행을 만들면 목록이 소음이 된다.
  CHECK (old_excerpt_hash <> new_excerpt_hash),
  state text NOT NULL DEFAULT 'pending' CHECK (state IN ('pending','accepted','rejected')),
  created_at timestamptz NOT NULL DEFAULT now(),

  PRIMARY KEY (tenant_id, review_id),
  -- 🔒 같은 개정을 두 번 감지해도 대기가 둘이 되지 않는다 — id 는 값에서 파생하지만
  --    유일성은 DB 가 말해야 한다(파생이 흔들려도 표가 안 무너진다).
  UNIQUE (tenant_id, template_id, template_version, item_id, new_excerpt_hash),
  FOREIGN KEY (tenant_id, template_id, template_version, item_id)
    REFERENCES operation_template_items(tenant_id, template_id, template_version, item_id)
);

CREATE INDEX standard_revision_reviews_pending_idx
  ON standard_revision_reviews (tenant_id, state, created_at DESC);

-- ── RLS ────────────────────────────────────────────────────────────────────
--
-- 🔴 **브랜드 배포는 테넌트의 모든 매장을 바꾼다.** 그러니 쓰는 쪽은 본사뿐이다 —
--    `store_manager` 는 자기 매장을 운영하지만 남의 매장 기준을 정하지 않는다.
--    (use case 도 같은 경계를 건다: `commit` 게이트 + 테넌트 층위 확인. 한 겹만 두면
--     다른 쪽이 조용히 열려도 초록이다.)

ALTER TABLE declaration_distributions ENABLE ROW LEVEL SECURITY;
ALTER TABLE declaration_distributions FORCE ROW LEVEL SECURITY;

-- 🔒 `store_id` 가 없으므로 `NULL` 로 묻는다 — `0098` 이 그 분기를 *"이 테넌트의 활성
--    멤버"* 로 정의했다. 본사 표준을 **실행하는 사람**도 무엇이 내려왔는지는 봐야 한다.
CREATE POLICY declaration_distributions_read ON declaration_distributions
  FOR SELECT TO app, authenticated
  USING (
    tenant_id = app.current_tenant_id()
    AND app.f02_has_store_role(NULL, ARRAY['owner','hq_admin','store_manager','auditor'])
  );

CREATE POLICY declaration_distributions_write ON declaration_distributions
  FOR INSERT TO app, authenticated
  WITH CHECK (
    tenant_id = app.current_tenant_id()
    AND app.f02_has_store_role(NULL, ARRAY['owner','hq_admin'])
  );

GRANT SELECT, INSERT ON declaration_distributions TO app, authenticated;
-- 🔒 배포 이력은 고칠 수 없다 — 고칠 수 있으면 *"언제 무엇을 내렸나"* 가 증거가 아니다.
REVOKE UPDATE, DELETE, TRUNCATE ON declaration_distributions FROM app, authenticated;

ALTER TABLE declaration_distribution_targets ENABLE ROW LEVEL SECURITY;
ALTER TABLE declaration_distribution_targets FORCE ROW LEVEL SECURITY;

CREATE POLICY declaration_distribution_targets_read ON declaration_distribution_targets
  FOR SELECT TO app, authenticated
  USING (
    tenant_id = app.current_tenant_id()
    AND app.f02_has_store_role(store_id, ARRAY['owner','hq_admin','store_manager','auditor'])
  );

CREATE POLICY declaration_distribution_targets_write ON declaration_distribution_targets
  FOR INSERT TO app, authenticated
  WITH CHECK (
    tenant_id = app.current_tenant_id()
    AND app.f02_has_store_role(NULL, ARRAY['owner','hq_admin'])
  );

-- 🔴 **이 표만 UPDATE 를 준다** — `reached_at` 하나뿐이다. 도달은 *나중에* 확정되는
--    사실이라 append-only 로는 표현할 수 없다. 열 단위 GRANT 로 그 하나만 연다.
CREATE POLICY declaration_distribution_targets_reach ON declaration_distribution_targets
  FOR UPDATE TO app, authenticated
  USING (
    tenant_id = app.current_tenant_id()
    AND app.f02_has_store_role(store_id, ARRAY['owner','hq_admin','store_manager'])
  )
  WITH CHECK (tenant_id = app.current_tenant_id());

GRANT SELECT, INSERT ON declaration_distribution_targets TO app, authenticated;
GRANT UPDATE (reached_at) ON declaration_distribution_targets TO app, authenticated;
REVOKE DELETE, TRUNCATE ON declaration_distribution_targets FROM app, authenticated;

ALTER TABLE standard_revision_reviews ENABLE ROW LEVEL SECURITY;
ALTER TABLE standard_revision_reviews FORCE ROW LEVEL SECURITY;

CREATE POLICY standard_revision_reviews_read ON standard_revision_reviews
  FOR SELECT TO app, authenticated
  USING (
    tenant_id = app.current_tenant_id()
    AND app.f02_has_store_role(NULL, ARRAY['owner','hq_admin','store_manager','auditor'])
  );

CREATE POLICY standard_revision_reviews_write ON standard_revision_reviews
  FOR INSERT TO app, authenticated
  WITH CHECK (
    tenant_id = app.current_tenant_id()
    AND app.f02_has_store_role(NULL, ARRAY['owner','hq_admin'])
  );

-- 🔒 상태 전이(pending → accepted/rejected)는 사람이 한다. 그것만 연다.
CREATE POLICY standard_revision_reviews_decide ON standard_revision_reviews
  FOR UPDATE TO app, authenticated
  USING (
    tenant_id = app.current_tenant_id()
    AND app.f02_has_store_role(NULL, ARRAY['owner','hq_admin'])
  )
  WITH CHECK (tenant_id = app.current_tenant_id());

GRANT SELECT, INSERT ON standard_revision_reviews TO app, authenticated;
GRANT UPDATE (state) ON standard_revision_reviews TO app, authenticated;
REVOKE DELETE, TRUNCATE ON standard_revision_reviews FROM app, authenticated;

COMMENT ON TABLE declaration_distributions IS
  'PLAN_61 P4 — 본사 선언 배포 한 건. append-only.';
COMMENT ON COLUMN declaration_distribution_targets.reached_at IS
  '도달 확인 (분쟁 시 증거). NULL = 아직 닿지 않았다 — "보냈다"와 다른 사실이다.';
COMMENT ON TABLE standard_revision_reviews IS
  'PLAN_61 7.3 — 문서 개정이 만든 재승인 대기. 영향받은 항목만 올라온다.';
