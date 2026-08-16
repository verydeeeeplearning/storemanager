-- PLAN_49 M3 · `23` §2.5 — `GET /v1/billing/subscriptions/current` 이 돌려줘야 하는
-- *"현재 구독·플랜·**다음 청구일**"* 중 마지막 항목의 자리.
--
-- 🔒 **우리가 계산하지 않는다.** 다음 청구일은 PG 가 정한다(수금 주기·프로레이션·재시도
--    정책이 전부 벤더 소관이다). 우리가 계산해 화면에 띄우면 실제 청구와 어긋나는 날짜를
--    점주에게 약속하게 된다.
--
-- 🔒 **모르면 NULL 이다.** 모의 PG 는 이 값을 채우지 않는다 — 지어낸 날짜를 넣으면
--    화면은 그럴듯해지지만 그 숫자는 거짓이다. 화면은 NULL 을 "연동 후 표시"로 그린다.
--    (`web/lib/surfaces.test.ts` 가 고정한 "지어낸 수치 금지"와 같은 규칙이다.)

ALTER TABLE billing_subscriptions ADD COLUMN next_billing_at timestamptz NULL;

COMMENT ON COLUMN billing_subscriptions.next_billing_at IS
  'PLAN_49 M3: PG 가 알려준 다음 청구일. 🔒 서버가 계산하지 않는다 — 모르면 NULL 이고 화면은 그렇게 그린다.';
