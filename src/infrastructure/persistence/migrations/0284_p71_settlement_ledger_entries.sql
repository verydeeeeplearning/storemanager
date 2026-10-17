-- P71-F024 일 마감 정산·입금 차이 대사: 정산 예정과 입금을 담는 typed 원장.
--
-- 행은 두 종류이고 `entry_kind`가 정한다.
-- - expected_settlement: 카드사나 배달 앱 정산서 한 건. 기간, 매출 총액, 취소액, 수수료를 담고
--   `amount_minor`는 정산 예정액이다. 예정액은 총액 - 취소 - 수수료와 같아야 한다.
-- - deposit: 은행 입금 한 건. `amount_minor`는 입금액이다. 어느 정산서를 채우는 돈인지
--   (settles_label_key, settles_ref)로 가리킬 수 있다. 외래 키가 아닌 값 참조이므로 입금이
--   정산서보다 먼저 들어와도 저장되고, 조회에서 연결된다.
--
-- 금액은 최소 통화 단위 정수와 3자 통화 코드이다. 통화가 다른 금액은 합산하지 않는다.
-- 이 표는 판매 원장(`sales`)과 별개다. 판매 수량·금액을 여기에 복사하지 않는다. 정산서와 입금
-- 내역은 점주가 입력한 값이고, 공급자 연동으로 받은 값이 아니다.
--
-- 🔒 행은 추가만 한다. 잘못 입력한 정산서나 입금은 고치지 않고, 같은 참조로 내용을 바꿔 다시
--    보내면 충돌로 거절한다. 지우는 것은 매장 파기 절차(governance purge)만 한다.
-- 🔒 같은 (매장, 종류, 원천, 참조)는 한 줄이다. 입금 행을 다시 받아도 합계가 두 번 늘지 않는다.

CREATE TABLE settlement_ledger_entries (
  id                  uuid PRIMARY KEY,
  tenant_id           uuid NOT NULL REFERENCES tenants(id),
  store_id            uuid NOT NULL,
  entry_kind          text NOT NULL CHECK (entry_kind IN ('expected_settlement', 'deposit')),
  source_label        text NOT NULL CHECK (length(btrim(source_label)) BETWEEN 1 AND 64),
  source_label_key    text NOT NULL CHECK (length(source_label_key) BETWEEN 1 AND 256),
  source_ref          text NOT NULL CHECK (length(btrim(source_ref)) BETWEEN 1 AND 200),
  currency            text NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  amount_minor        bigint NOT NULL CHECK (amount_minor BETWEEN 0 AND 10000000000000),
  content_hash        text NOT NULL CHECK (content_hash ~ '^[0-9a-f]{64}$'),
  -- 정산 예정 행 전용
  gross_minor         bigint NULL CHECK (gross_minor BETWEEN 0 AND 10000000000000),
  cancel_minor        bigint NULL CHECK (cancel_minor BETWEEN 0 AND 10000000000000),
  fee_minor           bigint NULL CHECK (fee_minor BETWEEN 0 AND 10000000000000),
  period_start_at     timestamptz NULL,
  period_end_at       timestamptz NULL,
  first_business_date date NULL,
  last_business_date  date NULL,
  period_aligned      boolean NULL,
  cutoff_hour         smallint NULL CHECK (cutoff_hour BETWEEN 0 AND 11),
  expected_deposit_on date NULL,
  -- 입금 행 전용
  deposited_at        timestamptz NULL,
  deposited_on        date NULL,
  settles_label_key   text NULL CHECK (settles_label_key IS NULL OR length(settles_label_key) BETWEEN 1 AND 256),
  settles_ref         text NULL CHECK (settles_ref IS NULL OR length(btrim(settles_ref)) BETWEEN 1 AND 200),
  created_by          text NOT NULL CHECK (length(btrim(created_by)) BETWEEN 1 AND 200),
  created_at          timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, store_id, entry_kind, source_label_key, source_ref),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  CONSTRAINT settlement_expected_shape CHECK (
    entry_kind <> 'expected_settlement' OR (
      gross_minor IS NOT NULL AND cancel_minor IS NOT NULL AND fee_minor IS NOT NULL
      AND period_start_at IS NOT NULL AND period_end_at IS NOT NULL
      AND first_business_date IS NOT NULL AND last_business_date IS NOT NULL
      AND period_aligned IS NOT NULL AND cutoff_hour IS NOT NULL
      AND deposited_at IS NULL AND deposited_on IS NULL
      AND settles_label_key IS NULL AND settles_ref IS NULL
      AND cancel_minor <= gross_minor
      AND fee_minor <= gross_minor - cancel_minor
      AND amount_minor = gross_minor - cancel_minor - fee_minor
      AND period_end_at > period_start_at
      AND last_business_date >= first_business_date
      AND last_business_date - first_business_date < 62
      AND (expected_deposit_on IS NULL OR expected_deposit_on >= first_business_date)
    )
  ),
  CONSTRAINT settlement_deposit_shape CHECK (
    entry_kind <> 'deposit' OR (
      amount_minor > 0
      AND deposited_at IS NOT NULL AND deposited_on IS NOT NULL
      AND deposited_on = (deposited_at AT TIME ZONE 'Asia/Seoul')::date
      AND gross_minor IS NULL AND cancel_minor IS NULL AND fee_minor IS NULL
      AND period_start_at IS NULL AND period_end_at IS NULL
      AND first_business_date IS NULL AND last_business_date IS NULL
      AND period_aligned IS NULL AND cutoff_hour IS NULL AND expected_deposit_on IS NULL
      AND (settles_label_key IS NULL) = (settles_ref IS NULL)
    )
  )
);

CREATE INDEX settlement_ledger_expected_range_idx
  ON settlement_ledger_entries (tenant_id, store_id, first_business_date, last_business_date)
  WHERE entry_kind = 'expected_settlement';

CREATE INDEX settlement_ledger_expected_source_idx
  ON settlement_ledger_entries (tenant_id, store_id, source_label_key, period_start_at)
  WHERE entry_kind = 'expected_settlement';

CREATE INDEX settlement_ledger_deposit_day_idx
  ON settlement_ledger_entries (tenant_id, store_id, deposited_on)
  WHERE entry_kind = 'deposit';

CREATE INDEX settlement_ledger_deposit_link_idx
  ON settlement_ledger_entries (tenant_id, store_id, settles_label_key, settles_ref)
  WHERE entry_kind = 'deposit' AND settles_ref IS NOT NULL;

ALTER TABLE settlement_ledger_entries ENABLE ROW LEVEL SECURITY;
ALTER TABLE settlement_ledger_entries FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON settlement_ledger_entries FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());

GRANT SELECT, INSERT, DELETE ON settlement_ledger_entries TO app;
REVOKE UPDATE, TRUNCATE ON settlement_ledger_entries FROM app;

CREATE OR REPLACE FUNCTION app.reject_settlement_ledger_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  RAISE EXCEPTION '% is append-only; record a correction under a new reference', TG_TABLE_NAME
    USING ERRCODE = 'restrict_violation';
END
$$;

REVOKE ALL ON FUNCTION app.reject_settlement_ledger_update() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.reject_settlement_ledger_update() TO app;

CREATE TRIGGER settlement_ledger_entries_no_update
  BEFORE UPDATE ON settlement_ledger_entries
  FOR EACH ROW EXECUTE FUNCTION app.reject_settlement_ledger_update();

COMMENT ON TABLE settlement_ledger_entries IS
  'P71-F024: owner-entered settlement statements and bank deposits (typed by entry_kind). Append-only.';
