-- P71-F050 매출 파일 가져오기: 확정한 가져오기 한 건(배치)과 그때 올린 원본 파일.
--
-- 미리보기는 아무것도 저장하지 않는다. 점주가 확정한 순간에만 이 표에 한 줄이 생기고,
-- 같은 매장·같은 원천 이름·같은 파일(sha256)은 한 번만 확정된다.
--
-- 🔒 원본 바이트를 그대로 보존한다(최대 1MiB). 파싱 결과와 원본이 다르다는 의심이 생기면
--    원본을 다시 읽을 수 있어야 하기 때문이다(PLAN_69 P69-I01). 원본은 점주 자신의 매출
--    자료이며 매장 반환·파기 종류 `sales_file_import_batches`에 속한다(0256).
-- 🔒 기준은 판매(sale) 기준만 허용한다. 정산 지급(payout) 파일은 판매 원장과 의미가 달라
--    이 표에 들어오지 못한다. 정산 파일은 대표 파일을 받은 뒤 별도 원장으로 만든다.

CREATE TABLE sales_file_import_batches (
  id                    uuid PRIMARY KEY,
  tenant_id             uuid NOT NULL REFERENCES tenants(id),
  store_id              uuid NOT NULL,
  source_label          text NOT NULL CHECK (length(btrim(source_label)) BETWEEN 1 AND 64),
  source_label_key      text NOT NULL CHECK (length(source_label_key) BETWEEN 1 AND 256),
  format_key            text NOT NULL CHECK (length(format_key) BETWEEN 1 AND 100),
  format_status         text NOT NULL CHECK (format_status IN ('verified', 'draft', 'custom')),
  basis                 text NOT NULL CHECK (basis = 'sale'),
  column_mapping        jsonb NOT NULL CHECK (jsonb_typeof(column_mapping) = 'object'),
  identity_basis        text NOT NULL CHECK (identity_basis IN ('source_row_id', 'content')),
  encoding              text NOT NULL CHECK (encoding IN ('utf-8', 'cp949')),
  file_sha256           text NOT NULL CHECK (file_sha256 ~ '^[0-9a-f]{64}$'),
  byte_size             int NOT NULL CHECK (byte_size BETWEEN 1 AND 1048576),
  original_file         bytea NOT NULL,
  approval_digest       text NOT NULL CHECK (approval_digest ~ '^[0-9a-f]{64}$'),
  row_total             int NOT NULL CHECK (row_total BETWEEN 1 AND 1000),
  row_applied           int NOT NULL CHECK (row_applied >= 0),
  row_skipped_existing  int NOT NULL CHECK (row_skipped_existing >= 0),
  row_invalid           int NOT NULL CHECK (row_invalid >= 0),
  accepted_invalid_rows boolean NOT NULL,
  created_by            text NOT NULL CHECK (length(btrim(created_by)) BETWEEN 1 AND 200),
  created_at            timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, store_id, file_sha256, source_label_key),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  CHECK (octet_length(original_file) = byte_size),
  CHECK (row_applied + row_skipped_existing + row_invalid = row_total),
  CHECK (row_invalid = 0 OR accepted_invalid_rows)
);

CREATE INDEX sales_file_import_batches_store_idx
  ON sales_file_import_batches (tenant_id, store_id, created_at DESC);

ALTER TABLE sales_file_import_batches ENABLE ROW LEVEL SECURITY;
ALTER TABLE sales_file_import_batches FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON sales_file_import_batches FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());

-- 배치는 만든 뒤 고치지 않는다. 지우는 것은 매장 파기 절차(governance purge)만 한다.
GRANT SELECT, INSERT, DELETE ON sales_file_import_batches TO app;
REVOKE UPDATE, TRUNCATE ON sales_file_import_batches FROM app;

CREATE OR REPLACE FUNCTION app.reject_sales_file_import_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  RAISE EXCEPTION '% is append-only; import the corrected file as a new batch', TG_TABLE_NAME
    USING ERRCODE = 'restrict_violation';
END
$$;

REVOKE ALL ON FUNCTION app.reject_sales_file_import_update() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.reject_sales_file_import_update() TO app;

CREATE TRIGGER sales_file_import_batches_no_update
  BEFORE UPDATE ON sales_file_import_batches
  FOR EACH ROW EXECUTE FUNCTION app.reject_sales_file_import_update();

COMMENT ON TABLE sales_file_import_batches IS
  'P71-F050: confirmed sales file import and its original bytes. One row per store, source label and file hash.';
