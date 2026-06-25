-- PLAN_03 EXE-01 (T12-F5) — 렌더된 판정결과 공유상태.
-- evaluate_manual_check 산출 ManualCheckEvalResult를 run_id+tenant로 영속해 사장 후속질문 시
-- agent가 재조회한다(state_query). 테넌트 격리(RLS) — 다른 테넌트는 조회 불가.

CREATE TABLE rendered_results (
  tenant_id  uuid NOT NULL REFERENCES tenants,
  run_id     text NOT NULL,
  result     jsonb NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, run_id)        -- run_id는 테넌트 내 유일(upsert 대상키)
);

ALTER TABLE rendered_results ENABLE ROW LEVEL SECURITY;
ALTER TABLE rendered_results FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON rendered_results
  FOR ALL
  USING      (tenant_id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);

GRANT SELECT, INSERT, UPDATE, DELETE ON rendered_results TO app;
