-- PLAN_61 Phase 6.12 (0103): 확인·철회 이력 — append-only.
--
-- ⚠️ **번호가 밀렸다**: 계획서는 `0102` 라고 적었지만 그 번호는 6.3 이
--    `observed_metric` 으로 썼다.
--
-- 🔴 **왜 별도 표인가.** `work_item_groundings` 는 `REVOKE UPDATE, DELETE` 다(`0101`).
--    그래서 철회를 *"확인 행을 지운다"* 로 할 수 없고, 지울 수 있게 열면 **누가 언제
--    무엇을 되돌렸는지가 사라진다** — 그것이 정확히 분쟁 자료다.
--    ⇒ 확인도 철회도 **사건**으로 쌓고, *"지금 확인 상태인가"* 는 읽는 쪽이 판단한다.
--
-- 🔒 **M2 는 차단 권한이다.** ✓ 하나가 그 항목의 `BLOCK` 게이트를 살리므로 누가 누를 수
--    있는지는 UX 가 아니라 인가 문제다. 쓰기 정책은 이 레포의 기존 쓰기 경계와 **같다**
--    (`0062` 의 정책 12곳): `owner`·`hq_admin`·`store_manager`. 감사자는 읽는 사람이다.
--
-- ⚠️ **`actor_role` 에는 허용 목록 CHECK 을 걸지 않는다.** 그러면 같은 허용 목록이
--    세 곳(use case · RLS · CHECK)이 되고, 갱신 때 한 곳만 바뀌면 증상이 갈린다
--    (한쪽은 조용히 넓어지고 한쪽은 INSERT 가 죽는다). 인가는 **RLS 와 use case** 가
--    소유하고, 이 컬럼은 *"그때 어떤 자격으로 눌렀나"* 를 남기는 감사 필드다.
--
-- 🔒 `store_id` 는 nullable 이다 — 브랜드 층위 선언의 확인이 있을 수 있다. `0098` 이
--    `f02_has_store_role(NULL, ...)` 을 이 테넌트의 활성 멤버로 열어 뒀다.

CREATE TABLE standard_confirmations (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  confirmation_id uuid NOT NULL,
  store_id uuid NULL,
  template_id uuid NOT NULL,
  template_version integer NOT NULL,
  item_id text NOT NULL,
  event text NOT NULL CHECK (event IN ('confirm','withdraw')),
  actor_id text NOT NULL CHECK (btrim(actor_id) <> ''),
  actor_role text NOT NULL CHECK (btrim(actor_role) <> ''),
  decided_at timestamptz NOT NULL,
  -- 철회 사유. 🔒 원문이 아니라 **정제 참조**다(PLAN_50) — 사유에 사람 이름이 들어온다.
  reason_ref text NULL CHECK (
    reason_ref IS NULL
    OR (char_length(reason_ref) BETWEEN 3 AND 500 AND position(':' IN reason_ref) > 1)
  ),
  created_at timestamptz NOT NULL DEFAULT now(),

  PRIMARY KEY (tenant_id, confirmation_id),
  FOREIGN KEY (tenant_id, template_id, template_version, item_id)
    REFERENCES operation_template_items(tenant_id, template_id, template_version, item_id),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);

-- 🥇 읽는 쪽의 유일한 질의가 *"이 항목의 가장 최근 사건"* 이다.
CREATE INDEX standard_confirmations_latest_idx
  ON standard_confirmations (tenant_id, template_id, template_version, item_id, decided_at DESC);

ALTER TABLE standard_confirmations ENABLE ROW LEVEL SECURITY;
ALTER TABLE standard_confirmations FORCE ROW LEVEL SECURITY;

CREATE POLICY standard_confirmations_read ON standard_confirmations
  FOR SELECT TO app, authenticated
  USING (
    tenant_id = app.current_tenant_id()
    AND app.f02_has_store_role(store_id, ARRAY['owner','hq_admin','store_manager','auditor'])
  );

-- 🔒 **여기가 성숙도 승격의 문이다.** 직원이 스스로 확인해 자기 영업을 막는 기준을
--    세울 수 있으면 그것은 권한 상승이고, 자율 run 의 주체
--    (`platform_service_account`)도 이 목록에 없다 — Q3: 권한은 사람이다.
CREATE POLICY standard_confirmations_write ON standard_confirmations
  FOR INSERT TO app, authenticated
  WITH CHECK (
    tenant_id = app.current_tenant_id()
    AND app.f02_has_store_role(store_id, ARRAY['owner','hq_admin','store_manager'])
  );

GRANT SELECT, INSERT ON standard_confirmations TO app, authenticated;
-- 🔒 이력은 고칠 수도 지울 수도 없다 — 고칠 수 있으면 분쟁 자료가 아니다.
REVOKE UPDATE, DELETE, TRUNCATE ON standard_confirmations FROM app, authenticated;
