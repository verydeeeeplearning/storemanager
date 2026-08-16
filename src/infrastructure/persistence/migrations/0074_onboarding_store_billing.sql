-- PLAN_47 Phase 1.2 · PLAN_48 [D10] — 온보딩 수직 슬라이스의 스키마.
--
-- D10으로 온보딩 인증이 제거되면서 계획됐던 신규 테이블 8종(legal_holders·
-- business_verifications·holder_store_proofs·canonical_stores·registration_items·
-- store_claims·consent_requests·consent_grants)이 **전부 사라졌다**. 남은 것은
-- 기존 테이블 확장 2건 + 신규 1건뿐이다. 계약 정본은 `docs/application/20_아키텍처/24` §3.
--
-- 🔒 **여기서 UNIQUE 를 만들지 않는 것이 설계의 핵심이다.**
--    `canonical_key`(매장)·`phone_hash`(직원)에 UNIQUE 를 걸면 분점·양수도·가족 공용
--    번호가 **등록 불가**가 되고, 그 실패는 우리 테스트가 아니라 고객 등록 화면에서 난다.
--    유사 탐지는 **조회**로 한다 — 서버가 후보를 알려주고 사용자가 정한다(D3·D4).
--    `test/harness/test_no_blocking_uniqueness.py` 가 이 결정을 코드로 강제한다.

-- ---------------------------------------------------------------------------
-- 1) stores 확장 — 자기신고 주소와 온보딩 진행 상태
-- ---------------------------------------------------------------------------
ALTER TABLE stores
  ADD COLUMN address            text NULL,
  ADD COLUMN address_normalized text NULL,
  ADD COLUMN map_place_ref      text NULL,
  ADD COLUMN map_state          text NOT NULL DEFAULT 'MATCH_PENDING',
  ADD COLUMN onboarding_state   text NOT NULL DEFAULT 'STORE_ACTIVE';

-- 기존 행은 이미 쓰이고 있는 매장이다 — 새 상태머신의 최종 상태로 둔다.
-- (신규 행만 `STORE_DRAFT` 로 시작한다. 애플리케이션이 명시 지정한다.)

ALTER TABLE stores
  ADD CONSTRAINT stores_map_state_check
    CHECK (map_state IN ('MATCH_PENDING','MATCH_SUGGESTED','MATCH_CONFIRMED','MATCH_MANUAL_REVIEW')),
  ADD CONSTRAINT stores_onboarding_state_check
    CHECK (onboarding_state IN ('STORE_DRAFT','STORE_ACTIVE','STORE_FAILED_RETRYABLE','REVIEW_REQUIRED'));

COMMENT ON COLUMN stores.address IS
  'D10: 자기신고 주소. 사업자등록 진위확인을 하지 않으므로 이 값이 지도 검색·유사 확인의 유일한 입력이다.';
COMMENT ON COLUMN stores.address_normalized IS
  'D3: 유사 매장 조회용 정규화형. 🔒 UNIQUE 를 걸지 않는다 — 분점·양수도가 정상 경로다.';

-- 🔒 NON-UNIQUE. 유사 매장은 차단 대상이 아니라 질문 대상이다.
CREATE INDEX ix_stores_similar ON stores (tenant_id, address_normalized);

-- ---------------------------------------------------------------------------
-- 2) staff 확장 — 같은 사람의 다중 사번 감지 (D4)
-- ---------------------------------------------------------------------------
-- 기존 UNIQUE (tenant_id, staff_id) 는 **사번 중복만** 막는다. 같은 사람을 다른 사번으로
-- 두 번 등록하는 것은 못 막고, 그러면 원장이 staff_id 로 갈라져 10h+10h 가 각각 15h 미달로
-- 잡혀 **주휴수당이 빠진다**(5인 기준도 4명+4명으로 분리). 그걸 잡는 것이 이 컬럼이다.
ALTER TABLE staff ADD COLUMN phone_hash text NULL;

COMMENT ON COLUMN staff.phone_hash IS
  'D4: 동일인 판정 전용 해시. 🔒 원문 전화번호는 저장하지 않는다(PLAN_06 PII). UNIQUE 아님 — 감지하되 차단하지 않는다.';

-- 🔒 NON-UNIQUE. 가족·부부가 한 번호를 쓰는 경우가 실제로 있다.
CREATE INDEX ix_staff_phone_hash ON staff (tenant_id, phone_hash);

-- ---------------------------------------------------------------------------
-- 3) billing_subscriptions — D-day 게이트 (D1)
-- ---------------------------------------------------------------------------
-- 과금 단위 = 매장, 청구 주체 = account group(tenant). 요금·플랜 수치는 B1 소관이라
-- 여기서는 **게이트가 읽는 상태**만 갖는다.
CREATE TABLE billing_subscriptions (
  id              uuid PRIMARY KEY,
  tenant_id       uuid NOT NULL REFERENCES tenants,
  state           text NOT NULL,
  billable_stores integer NOT NULL DEFAULT 0,
  -- 🔒 PG 토큰만 저장한다. 카드 원문은 서버에 오지 않는다.
  pg_customer_ref text NULL,
  plan_ref        text NULL,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id),
  CHECK (state IN ('PAYMENT_PENDING','PAYMENT_ACTIVE','PAYMENT_DECLINED','PAST_DUE','CANCELLED')),
  CHECK (billable_stores >= 0)
);

COMMENT ON TABLE billing_subscriptions IS
  'PLAN_48 [D1]: D-day 게이트. 기능 5+ 는 STORE_ACTIVE + PAYMENT_ACTIVE 로 열린다. 요금·PG 는 B1.';

ALTER TABLE billing_subscriptions ENABLE ROW LEVEL SECURITY;
ALTER TABLE billing_subscriptions FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON billing_subscriptions
  FOR ALL
  USING      (tenant_id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);

-- 🔒 app 롤은 읽기만 한다. 구독 상태를 바꾸는 것은 결제 웹훅/서비스 경로의 몫이고,
--    에이전트 경로가 스스로 PAYMENT_ACTIVE 를 쓸 수 있으면 게이트가 무의미해진다.
GRANT SELECT ON billing_subscriptions TO app;
