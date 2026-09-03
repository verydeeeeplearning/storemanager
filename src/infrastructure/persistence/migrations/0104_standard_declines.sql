-- PLAN_61 Phase 6.4 (0104): "나중에" 도 사건이다.
--
-- 🔴 **거절은 철회가 아니다.** ✗ 는 *"이 기준은 우리 매장과 안 맞는다"* 이고, 철회는
--    *"확인했던 것을 되돌린다"* 다. 둘을 한 값으로 접으면 카드를 한 번 넘긴 것이
--    **확인해 둔 기준을 강등**시킨다.
--
-- 🔒 그래서 이 마이그레이션은 **혼자 오지 않는다.** `_SQL_LATEST_EVENT` 를
--    `event IN ('confirm','withdraw')` 로 함께 좁힌다 — 안 그러면 거절이 최신 사건이
--    되어 위 문장이 그대로 실현된다. 그 두 줄은 같은 커밋에 있다.

ALTER TABLE standard_confirmations
  DROP CONSTRAINT standard_confirmations_event_check,
  ADD CONSTRAINT standard_confirmations_event_check
    CHECK (event IN ('confirm','withdraw','decline'));

COMMENT ON COLUMN standard_confirmations.event IS
  'confirm=M2 로 올린다 · withdraw=되돌린다 · decline=이번엔 안 한다(성숙도 불변). '
  '읽는 쪽은 confirm/withdraw 만 보고 "지금 확인 상태인가" 를 정한다.';
