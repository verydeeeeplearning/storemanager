-- PLAN_05B MON-02 State Plane 정합 — menu_costs 테이블 + sales(units 판매량) 보강.
-- walking skeleton(PLAN_37): MON-02 use case가 실 PostgresStateRepository로 동작하도록 스키마 일치.
-- 전부 tenant 소유 → RLS(USING+WITH CHECK) 적용, app role GRANT.

CREATE TABLE menu_costs (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  menu_id text,
  name text,
  unit_cost_krw int,
  sell_price_krw int,
  priced boolean
);

-- sales: USER-INPUT 판매량(units_sold)·source 보강. POS 모델(store_id·amount)과 공존하도록
-- store_id를 nullable로 완화(USER-INPUT 판매는 매장 미지정 가능). 기존 행/시드 호환(additive).
ALTER TABLE sales ALTER COLUMN store_id DROP NOT NULL;
ALTER TABLE sales ADD COLUMN units_sold int;
ALTER TABLE sales ADD COLUMN source text;

-- RLS: menu_costs (0002 패턴 동일)
ALTER TABLE menu_costs ENABLE ROW LEVEL SECURITY;
ALTER TABLE menu_costs FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON menu_costs
  FOR ALL
  USING      (tenant_id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);

GRANT SELECT, INSERT, UPDATE, DELETE ON menu_costs TO app;
