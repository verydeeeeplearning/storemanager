-- PLAN_38 F-D Phase 4 (F-D-2) — graph_runs에 capability 컬럼 추가.
-- claim된 run을 RunContext로 하이드레이션할 때 어떤 capability(mon03·exe01·peo01·peo02 등)에
-- 속하는지 알아야 sensor 선택·정책 게이트가 가능하다(감사 F-D). nullable(기존 run 무영향).
-- RLS는 graph_runs(0003 tenant_isolation)가 행 단위로 이미 강제 — 컬럼 추가는 정책 불변.
-- 테이블-레벨 GRANT(0002·0003)가 신규 컬럼을 자동 커버하므로 재GRANT 불요.

ALTER TABLE graph_runs ADD COLUMN IF NOT EXISTS capability text;
