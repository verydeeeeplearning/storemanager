-- 공헌이익 · 손익분기 입력 (PLAN_56 Phase 3 · 피드백 P3).
--
-- 🔴 무엇이 없었나
--
--   F05 는 매출에서 **재료비 하나만** 뺀다(`sales_minus_direct_ingredient_cost`). 커피 한
--   잔에 같이 나가는 컵·뚜껑·홀더는 어디에도 없다. 그래서 마진이 실제보다 높게 보이고,
--   점주가 그 숫자로 가격을 정하면 손해를 본다. 고정비(임대료·인건비)는 아예 개념이 없어
--   *"얼마를 팔아야 남나"* 에 답할 수 없었다.
--
-- 🔒 재료비를 쪼개지 않는다 (D2a)
--
--   `menu_costs.unit_cost_krw` 는 **손대지 않는다.** 그 컬럼을 읽는 경로 전부와 F05 계산·
--   시드·테스트가 그대로 산다. 변동비는 **옆의 표**로 더한다.
--
-- 🔴 왜 `menu_costs` 에 컬럼을 붙이지 않았나
--
--   `menu_costs` 는 이력이고 읽기는 `DISTINCT ON (menu_id) … effective_from DESC` 로 **가장
--   최근 한 행**만 집는다. 변동비를 같은 행에 두면, 점주가 나중에 *재료비만* 새로 입력하는
--   순간 그 행의 변동비가 `NULL` 인 채로 최신이 되어 **앞서 넣은 변동비가 조용히 사라진다.**
--   같은 화면이 계속 렌더되므로 아무도 못 알아챈다. 두 사실은 서로 다른 때에 서로 다른
--   이유로 바뀐다(재료비=매입가, 포장비=용기 거래처) — 그러므로 이력도 따로 간다.
--
-- ⚠️ 새 컬럼·표는 전부 nullable/선택이다. 롤백은 드롭 없이 **무시**로 가능하다(PLAN_56 §7).

-- ── 메뉴별 변동비 (재료비 제외) ────────────────────────────────────────────────
--
-- 🔒 `store_id` 의 NULL 의미와 우선순위를 `menu_costs` 와 **똑같이** 맞춘다
--    (매장 지정 행이 테넌트 기본 행을 이긴다). 두 표를 메뉴별로 나란히 읽으므로
--    한쪽만 다른 규칙을 쓰면 같은 메뉴에서 서로 다른 매장의 값이 짝지어진다.
CREATE TABLE menu_variable_costs (
  id             uuid PRIMARY KEY,
  tenant_id      uuid NOT NULL REFERENCES tenants,
  store_id       uuid NULL,
  menu_id        text NOT NULL CHECK (btrim(menu_id) <> ''),
  -- 🔒 세 항목은 **0 이상**이다. 음수 변동비는 비용이 아니라 수익이고, 그런 입력은 실수다.
  --    도메인 값객체(`VariableCost`)가 같은 불변식을 갖는다 — 여기는 마지막 방어선이다.
  packaging_krw  int NOT NULL CHECK (packaging_krw >= 0),
  supplies_krw   int NOT NULL CHECK (supplies_krw  >= 0),
  other_krw      int NOT NULL CHECK (other_krw     >= 0),
  -- 🔴 **미입력은 0이 아니다.** 안 넣은 메뉴는 이 표에 **행이 없다** — 0원 행을 심으면
  --    "변동비가 없는 메뉴" 가 되어 합계가 실제보다 커진다. 그 구분이 이 표의 존재 이유다.
  source         text NOT NULL DEFAULT 'user_input',
  source_ref     text NULL,
  effective_from date NOT NULL,
  created_at     timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);

-- 읽기는 메뉴별 최신 한 행을 집는다 — `menu_costs` 와 같은 정렬.
CREATE INDEX menu_variable_costs_lookup_idx
  ON menu_variable_costs (tenant_id, menu_id, effective_from DESC, created_at DESC);

ALTER TABLE menu_variable_costs ENABLE ROW LEVEL SECURITY;
ALTER TABLE menu_variable_costs FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON menu_variable_costs
  FOR ALL
  USING      (tenant_id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);

GRANT SELECT, INSERT, UPDATE, DELETE ON menu_variable_costs TO app;

-- ── 매장 월 고정비 ─────────────────────────────────────────────────────────────
--
-- 임대료·인건비·공과금의 **합계 한 칸**. 쪼개지 않는 이유는 쪼갠 값을 아무도 안 채우면
-- 손익분기 구획이 통째로 안 나오기 때문이다 — 한 칸이면 점주가 5초에 답한다.
--
-- 🔴 **0원 기본값을 두지 않는다.** 미신고 상태에서 0을 그리면 손익분기가 0원이 되어
--    *"이미 흑자"* 라는 거짓이 된다. 신고가 없으면 행이 없고, 화면은 구획 자체를 안 낸다.
CREATE TABLE store_fixed_costs (
  id                       uuid PRIMARY KEY,
  tenant_id                uuid NOT NULL REFERENCES tenants,
  store_id                 uuid NOT NULL,
  monthly_fixed_cost_krw   int NOT NULL CHECK (monthly_fixed_cost_krw >= 0),
  -- 🔒 영업일수는 **짐작하지 않는다.** 30일로 가정하면 주 5일 매장의 일 목표가 조용히
  --    틀어진다. 안 적었으면 일 목표를 안 그린다.
  operating_days_per_month int NULL CHECK (
    operating_days_per_month IS NULL
    OR (operating_days_per_month BETWEEN 1 AND 31)
  ),
  source_ref               text NULL,
  effective_from           date NOT NULL,
  created_at               timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id) ON DELETE CASCADE
);

CREATE INDEX store_fixed_costs_lookup_idx
  ON store_fixed_costs (tenant_id, store_id, effective_from DESC, created_at DESC);

ALTER TABLE store_fixed_costs ENABLE ROW LEVEL SECURITY;
ALTER TABLE store_fixed_costs FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON store_fixed_costs
  FOR ALL
  USING      (tenant_id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);

GRANT SELECT, INSERT, UPDATE, DELETE ON store_fixed_costs TO app;
