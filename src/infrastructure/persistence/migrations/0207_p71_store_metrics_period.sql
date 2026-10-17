-- P71-F044: 매장 지표에 비교 기간(서울 날짜 기준 시작일·종료일)을 둔다.
--
-- 이 기능 이전의 행과 기간 없이 직접 넣은 행은 기간이 비어 있다. store_metrics에는
-- 폐업 매장 쓰기 차단 트리거(BEFORE INSERT OR UPDATE)가 있으므로 기존 행을 UPDATE로
-- 채우지 않는다. 읽는 쪽이 `COALESCE(period_start, 측정 시각의 서울 날짜)`로 같은
-- 하루 기간을 계산하므로 기존 행도 같은 규칙으로 비교된다.
-- 새 행은 서비스가 항상 기간을 채운다. 기간은 둘 다 있거나 둘 다 없어야 하고,
-- 끝이 시작보다 빠를 수 없다.

ALTER TABLE store_metrics
  ADD COLUMN IF NOT EXISTS period_start date,
  ADD COLUMN IF NOT EXISTS period_end date;

ALTER TABLE store_metrics DROP CONSTRAINT IF EXISTS store_metrics_period_valid;
ALTER TABLE store_metrics ADD CONSTRAINT store_metrics_period_valid CHECK (
  (period_start IS NULL AND period_end IS NULL)
  OR (period_start IS NOT NULL AND period_end IS NOT NULL AND period_end >= period_start)
);

CREATE INDEX IF NOT EXISTS store_metrics_period_idx
  ON store_metrics (tenant_id, store_id, period_end DESC, period_start DESC);
