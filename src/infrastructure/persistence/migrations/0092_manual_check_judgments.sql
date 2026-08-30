-- 점검 사진 판정 로그 (PLAN_57 Phase 2).
--
-- 🔴 왜 `manual_checks.status` 를 UPDATE 하지 않는가
--
--   `manual_checks` 는 **감사 대상 증빙**이고 `receive_manual_photo` 가
--   *"insert만 한다(append-only, 진단 §D-3)"* 라고 계약을 적어 뒀다. 판정을 그 행에
--   덮어쓰면 *"원래 무엇이 제출됐고 그때 상태가 무엇이었나"* 가 사라진다 —
--   되돌릴 수 없는 손실이고, 하필 이 표가 감사용이다.
--
--   ⇒ 증빙은 그대로 두고 **판정을 따로 쌓는다.** 판정도 append-only 다: 재확인이
--      통과로 바뀐 것 자체가 기록되어야 하기 때문이다.
--
-- 🔒 어느 판정 다음에 어느 판정이 올 수 있는지는 **도메인이 소유한다**
--    (`src/domain/value_objects/manual_check.py`). SQL 에 CHECK 로 또 적으면 규칙이
--    두 곳에 살고, 바뀔 때 한쪽만 고쳐진다. 여기서는 **어휘만** 못박는다.
--
-- ⚠️ 복합 FK 로 건다. `manual_check_id` 만 참조하면 다른 테넌트의 증빙에 판정을 붙일 수
--    있는 길이 열린다 — 이 레포가 `(tenant_id, id)` 짝으로 거는 이유가 그것이다.

-- 복합 FK 의 대상이 되려면 참조 대상에 그 짝의 UNIQUE 가 있어야 한다.
ALTER TABLE manual_checks
  ADD CONSTRAINT manual_checks_tenant_id_id_key UNIQUE (tenant_id, id);

-- 🔴 **제품이 쓸 수 없는 타입이었다** (실측 2026-08-25).
--
--    `manual_checks.submitted_by` 는 `uuid` 인데, 이 제품의 actor 참조는 **어디서나 text**다:
--
--      staff_tasks.assignee_id          text
--      tenant_memberships.user_id       text
--      attendance_records.staff_id      text
--      operation_session_items.assignee_id  text
--
--    이 컬럼만 0001 시절 모양으로 남아 있었다. 즉 *"쓰는 쪽이 없다"* 는 사실 위에
--    **"쓰려고 해도 타입이 안 맞는다"** 가 한 겹 더 있었다 — 배선을 붙이자마자
--    `invalid input syntax for type uuid` 로 드러났다([[readers-without-a-writer]]).
--
-- 🔒 `uuid → text` 는 무손실이다. 기존 값(데모 시드가 넣은 uuid5)은 문자열로 그대로 남고,
--    이름표 조인(`tenant_memberships.user_id`)은 오히려 **타입이 맞아진다**.
ALTER TABLE manual_checks
  ALTER COLUMN submitted_by TYPE text USING submitted_by::text;

CREATE TABLE manual_check_judgments (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  manual_check_id uuid NOT NULL,
  -- 어휘는 도메인과 화면(`CHECK_JUDGMENT_LABEL`)이 함께 쓰는 것이다. 모르는 값을 받으면
  -- 화면이 오류가 아니라 조용히 `확인 필요` 로 떨어지므로 DB 에서 먼저 막는다.
  judgment text NOT NULL CHECK (judgment IN ('PASS','INVALID','FAIL')),
  -- 판정 직전의 상태. 되돌림 금지를 **사후에 감사**할 수 있게 남긴다(판단은 도메인이 한다).
  previous_status text NOT NULL CHECK (btrim(previous_status) <> ''),
  -- 🔒 위와 같은 이유로 **text** 다. 이 제품의 actor id 는 uuid 가 아니다.
  judged_by text NOT NULL CHECK (btrim(judged_by) <> ''),
  judged_at timestamptz NOT NULL DEFAULT now(),
  -- 왜 그렇게 봤는지. 재확인·미이행에서 특히 중요하다 — 사유 없는 거부는 직원에게
  -- 무엇을 고치라는 말인지 알려 주지 못한다.
  note text NULL,
  -- 🔒 같은 요청을 두 번 받아도 판정이 두 줄이 되지 않는다.
  idempotency_key text NOT NULL CHECK (btrim(idempotency_key) <> ''),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, manual_check_id) REFERENCES manual_checks(tenant_id, id),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);

-- 최신 판정 조회용. 화면은 *"이 증빙의 지금 판정"* 만 묻는다.
CREATE INDEX manual_check_judgments_latest_idx
  ON manual_check_judgments (tenant_id, manual_check_id, judged_at DESC, id DESC);
-- 영업일 단위 집계(운영 허브)용.
CREATE INDEX manual_check_judgments_store_day_idx
  ON manual_check_judgments (tenant_id, store_id, judged_at);

ALTER TABLE manual_check_judgments ENABLE ROW LEVEL SECURITY;
ALTER TABLE manual_check_judgments FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON manual_check_judgments
  FOR ALL
  USING      (tenant_id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);

COMMENT ON TABLE manual_check_judgments IS
  '점검 사진 판정 로그(append-only). 증빙(manual_checks)은 건드리지 않는다 — '
  '전이 규칙은 src/domain/value_objects/manual_check.py 가 소유한다.';

-- 🔒 **append-only 를 권한으로 강제한다.** `UPDATE`·`DELETE` 를 아예 주지 않는다.
--
--    `0002_rls.sql` 의 `GRANT ... ON ALL TABLES` 는 그 시점의 표에만 걸리므로, 이후에
--    만든 표는 여기서 명시적으로 준다. 그래서 이 줄은 **잊으면 조용히 실패하는 종류가
--    아니다** — 없으면 `permission denied` 로 즉시 터진다(실제로 그렇게 발견했다).
--
--    🥇 그리고 그 사실을 이용한다: 필요한 두 가지만 주면 *"판정을 수정하거나 지운다"* 는
--       코드는 **작성 시점이 아니라 실행 시점에** 막히는 것이 아니라 아예 못 돈다.
--       주석으로 적은 append-only 는 다음 사람이 지나칠 수 있지만 권한은 그렇지 않다.
GRANT SELECT, INSERT ON manual_check_judgments TO app;
