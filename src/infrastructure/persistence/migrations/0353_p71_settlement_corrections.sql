-- 정정·철회도 같은 원장에 추가한다. 기존 원본과 원천 참조는 보존한다.
ALTER TABLE settlement_ledger_entries
  ADD COLUMN replaces_entry_id uuid,
  ADD COLUMN correction_reason text,
  ADD COLUMN is_void boolean NOT NULL DEFAULT false,
  ADD CONSTRAINT settlement_entry_store_identity UNIQUE (tenant_id, store_id, id),
  ADD CONSTRAINT settlement_correction_target FOREIGN KEY (tenant_id, store_id, replaces_entry_id)
    REFERENCES settlement_ledger_entries (tenant_id, store_id, id),
  ADD CONSTRAINT settlement_correction_one_successor UNIQUE (replaces_entry_id),
  ADD CONSTRAINT settlement_correction_shape CHECK (
    (replaces_entry_id IS NULL AND correction_reason IS NULL AND NOT is_void)
    OR (replaces_entry_id IS NOT NULL AND replaces_entry_id <> id
        AND correction_reason IS NOT NULL AND length(btrim(correction_reason)) BETWEEN 1 AND 1000)
  );

-- 기존 원천의 재수신 식별은 원본 한 건에 남기고, 정정은 대상 id로 멱등 처리한다.
DO $$
DECLARE c record;
BEGIN
  FOR c IN SELECT conname FROM pg_constraint
    WHERE conrelid = 'settlement_ledger_entries'::regclass AND contype = 'u'
      AND pg_get_constraintdef(oid) = 'UNIQUE (tenant_id, store_id, entry_kind, source_label_key, source_ref)'
  LOOP
    EXECUTE format('ALTER TABLE settlement_ledger_entries DROP CONSTRAINT %I', c.conname);
  END LOOP;
END $$;
CREATE UNIQUE INDEX settlement_original_source_identity ON settlement_ledger_entries
  (tenant_id, store_id, entry_kind, source_label_key, source_ref) WHERE replaces_entry_id IS NULL;

-- 파기는 검증된 governance service 연결만 수행한다. 일반 앱 연결은 원본을 지울 수 없다.
REVOKE DELETE ON settlement_ledger_entries FROM app;

CREATE OR REPLACE FUNCTION app.guard_settlement_correction() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, public, app AS $$
DECLARE prior settlement_ledger_entries%ROWTYPE;
BEGIN
  -- 서로 다른 원천의 입금·정산도 같은 매장 락을 사용한다.
  PERFORM pg_advisory_xact_lock(hashtextextended(
    'settlement-ledger:' || NEW.tenant_id::text || ':' || NEW.store_id::text, 0));
  IF NEW.replaces_entry_id IS NOT NULL THEN
    SELECT * INTO prior FROM settlement_ledger_entries
      WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id AND id=NEW.replaces_entry_id;
    IF NOT FOUND OR prior.is_void OR
       (prior.entry_kind, prior.source_label_key, prior.source_ref, prior.currency)
       IS DISTINCT FROM (NEW.entry_kind, NEW.source_label_key, NEW.source_ref, NEW.currency)
       OR prior.cutoff_hour IS DISTINCT FROM NEW.cutoff_hour
       OR NEW.created_at < prior.created_at THEN
      RAISE EXCEPTION 'invalid settlement correction target' USING ERRCODE='check_violation';
    END IF;
    IF NEW.is_void AND
       (to_jsonb(NEW) - ARRAY['id','replaces_entry_id','correction_reason','is_void',
                              'content_hash','created_by','created_at']) IS DISTINCT FROM
       (to_jsonb(prior) - ARRAY['id','replaces_entry_id','correction_reason','is_void',
                                'content_hash','created_by','created_at']) THEN
      RAISE EXCEPTION 'a void must preserve the original evidence' USING ERRCODE='check_violation';
    END IF;
  END IF;
  IF NOT NEW.is_void AND NEW.entry_kind='expected_settlement' AND EXISTS (
    SELECT 1 FROM settlement_ledger_entries e
    WHERE e.tenant_id=NEW.tenant_id AND e.store_id=NEW.store_id
      AND e.entry_kind='expected_settlement' AND e.source_label_key=NEW.source_label_key
      AND NOT e.is_void AND e.id IS DISTINCT FROM NEW.replaces_entry_id
      AND NOT EXISTS (SELECT 1 FROM settlement_ledger_entries s WHERE s.replaces_entry_id=e.id)
      AND e.period_start_at < NEW.period_end_at AND e.period_end_at > NEW.period_start_at
  ) THEN
    RAISE EXCEPTION 'overlapping effective settlement periods' USING ERRCODE='check_violation';
  END IF;
  IF NOT NEW.is_void AND NEW.entry_kind='deposit' AND EXISTS (
    SELECT 1 FROM settlement_ledger_entries e
    WHERE e.tenant_id=NEW.tenant_id AND e.store_id=NEW.store_id
      AND NOT e.is_void AND e.id IS DISTINCT FROM NEW.replaces_entry_id
      AND NOT EXISTS (SELECT 1 FROM settlement_ledger_entries s WHERE s.replaces_entry_id=e.id)
      AND e.currency <> NEW.currency
      AND e.entry_kind='expected_settlement'
      AND (e.source_label_key,e.source_ref)=(NEW.settles_label_key,NEW.settles_ref)
  ) THEN
    -- 이미 저장한 통화 불일치 입금은 조회 경고로 유지한다. 새 입금·정정만 거절한다.
    RAISE EXCEPTION 'settlement currency mismatch' USING ERRCODE='check_violation';
  END IF;
  RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION app.guard_settlement_correction() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.guard_settlement_correction() TO app;
CREATE TRIGGER settlement_correction_guard BEFORE INSERT ON settlement_ledger_entries
  FOR EACH ROW EXECUTE FUNCTION app.guard_settlement_correction();
