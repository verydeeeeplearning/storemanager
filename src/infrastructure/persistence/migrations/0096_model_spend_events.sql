-- PLAN_60 P5.3 · 진단 §12.2-3 — run 이 없는 모델 호출의 **지출 원장**.
--
-- 🔴 왜 새 표인가
--
-- `model_budget_reservations` 는 `FOREIGN KEY (tenant_id, run_id) REFERENCES graph_runs`
-- 이고 PK 에 `run_id` 가 들어간다. 대화 한 번은 run 이 아니라서 그 표에 들어갈 수 없다.
-- 넣으려고 질문마다 `graph_runs` 행을 만들면 브리핑의 *"자동 처리 중"* 이 질문 수만큼
-- 올라간다 — 회계를 얻으려다 제품 화면을 거짓말하게 만드는 교환이다.
--
-- 🔒 **`actor_id` 를 두지 않는다.** 지출의 단위는 테넌트이고, 이 레포는 관측 경로에서
--    `actor_id` 를 내보내지 않기로 이미 결정했다(`test_trace_schema.py`). 회계를 구실로
--    그 표면을 넓히지 않는다 — 그 부재가 여기서는 **증거**다.
--
-- 🔒 PK 가 `(tenant_id, request_id)` 다. 같은 요청이 재시도로 두 번 정산돼도 지출이
--    두 배가 되지 않는다 — 멱등은 애플리케이션 규율이 아니라 제약이어야 한다.

CREATE TABLE model_spend_events (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  request_id text NOT NULL CHECK (length(btrim(request_id)) BETWEEN 1 AND 200),
  purpose text NOT NULL CHECK (length(btrim(purpose)) BETWEEN 1 AND 100),
  model_name text NOT NULL CHECK (length(btrim(model_name)) BETWEEN 1 AND 200),
  input_tokens bigint NOT NULL CHECK (input_tokens >= 0),
  output_tokens bigint NOT NULL CHECK (output_tokens >= 0),
  cost_krw bigint NOT NULL CHECK (cost_krw >= 0),
  occurred_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, request_id)
);

-- 월 합산이 이 인덱스를 탄다. `occurred_at DESC` 는 최근 구간을 먼저 훑는다.
CREATE INDEX model_spend_events_tenant_period_idx
  ON model_spend_events (tenant_id, occurred_at DESC);

ALTER TABLE model_spend_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE model_spend_events FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON model_spend_events
  FOR ALL
  TO app
  USING      (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());

-- 🔒 UPDATE·DELETE 를 주지 않는다. 지출 기록은 **추가만** 된다 — 고칠 수 있으면
--    청구 근거가 아니라 메모가 된다.
GRANT SELECT, INSERT ON model_spend_events TO app;

COMMENT ON TABLE model_spend_events IS
  'PLAN_60 P5.3: run 이 없는 모델 호출(대화 표면 등)의 정산 지출. 월 합산의 두 원천 중 하나.';
