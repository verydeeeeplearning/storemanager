-- P71-F034/F032: 수기 주문 기록은 준비본(제안 버전)마다 한 번만 허용하고,
-- 입고 기록에는 서버가 계산한 수량 상태를 남긴다. 실제 공급자 주문은 연결하지 않는다.
--
-- 0056의 세 표는 append-only라 기존 행을 고치거나 지울 수 없다. 이미 같은 준비본에
-- 주문 기록이 둘 이상 있는 데이터가 있을 수 있으므로, 유일 제약은 이 migration을
-- 실행한 시각 이후에 저장한 행에만 적용한다. 기존 중복은 그대로 두고 건수만 알린다.
-- 서비스는 같은 준비본의 첫 기록(created_at, id 순)을 정본으로 읽는다.

ALTER TABLE order_arrival_events
  ADD COLUMN IF NOT EXISTS quantity_status text
  CHECK (quantity_status IN ('complete','short','excess'));

DO $$
DECLARE
  cutoff timestamptz := now();
  legacy_groups bigint;
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_indexes
    WHERE schemaname = current_schema()
      AND indexname = 'manual_order_attestations_one_per_version'
  ) THEN
    SELECT count(*) INTO legacy_groups FROM (
      SELECT 1 FROM manual_order_attestations
      GROUP BY tenant_id, store_id, proposal_id, proposal_version
      HAVING count(*) > 1
    ) duplicated;
    RAISE NOTICE 'manual_order_attestations legacy duplicate groups kept as-is: %', legacy_groups;
    EXECUTE format(
      'CREATE UNIQUE INDEX manual_order_attestations_one_per_version '
      'ON manual_order_attestations (tenant_id, store_id, proposal_id, proposal_version) '
      'WHERE created_at >= %L',
      cutoff
    );
  END IF;
END
$$;

CREATE INDEX IF NOT EXISTS order_arrival_events_version_idx
  ON order_arrival_events (tenant_id, store_id, proposal_id, proposal_version);
CREATE INDEX IF NOT EXISTS manual_order_attestations_store_idx
  ON manual_order_attestations (tenant_id, store_id, created_at);
