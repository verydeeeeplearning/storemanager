-- P71-F050 매출 파일 가져오기: 배치가 읽은 행과 행별 결과.
--
-- 오류 행도 남긴다. 점주가 오류 행을 빼고 가져오기를 선택했다면 무엇이 빠졌는지 이력에서
-- 볼 수 있어야 한다.
--
-- 🔒 `sale_id`에는 외래 키를 걸지 않는다. 매장 파기는 `sales` 행과 이 이력을 각각 지우므로,
--    한쪽이 먼저 지워져도 다른 쪽 삭제가 막히면 안 된다. 이 열은 추적용 참조이고 정합성의
--    기준은 `sales.idempotency_key = idempotency_key`이다.

CREATE TABLE sales_file_import_rows (
  tenant_id        uuid NOT NULL,
  store_id         uuid NOT NULL,
  batch_id         uuid NOT NULL,
  row_no           int NOT NULL CHECK (row_no BETWEEN 2 AND 1001),
  source_row_id    text NULL,
  business_date    date NULL,
  menu_id          text NULL CHECK (menu_id IS NULL OR length(menu_id) <= 200),
  units_sold       int NULL CHECK (units_sold IS NULL OR units_sold > 0),
  amount_krw       bigint NULL CHECK (amount_krw IS NULL OR amount_krw >= 0),
  idempotency_key  text NULL,
  status           text NOT NULL CHECK (status IN ('applied', 'skipped_existing', 'invalid')),
  error_codes      text[] NOT NULL DEFAULT '{}',
  sale_id          uuid NULL,
  created_at       timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, batch_id, row_no),
  FOREIGN KEY (tenant_id, batch_id)
    REFERENCES sales_file_import_batches(tenant_id, id) ON DELETE CASCADE,
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  CHECK ((status = 'invalid') = (cardinality(error_codes) > 0)),
  CHECK (status <> 'applied' OR sale_id IS NOT NULL),
  CHECK (status = 'invalid' OR (business_date IS NOT NULL AND menu_id IS NOT NULL
    AND units_sold IS NOT NULL AND idempotency_key IS NOT NULL))
);

CREATE INDEX sales_file_import_rows_key_idx
  ON sales_file_import_rows (tenant_id, store_id, idempotency_key)
  WHERE idempotency_key IS NOT NULL;

ALTER TABLE sales_file_import_rows ENABLE ROW LEVEL SECURITY;
ALTER TABLE sales_file_import_rows FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON sales_file_import_rows FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());

GRANT SELECT, INSERT, DELETE ON sales_file_import_rows TO app;
REVOKE UPDATE, TRUNCATE ON sales_file_import_rows FROM app;

CREATE TRIGGER sales_file_import_rows_no_update
  BEFORE UPDATE ON sales_file_import_rows
  FOR EACH ROW EXECUTE FUNCTION app.reject_sales_file_import_update();

COMMENT ON TABLE sales_file_import_rows IS
  'P71-F050: per-row result of a confirmed sales file import (applied, skipped_existing, invalid).';
