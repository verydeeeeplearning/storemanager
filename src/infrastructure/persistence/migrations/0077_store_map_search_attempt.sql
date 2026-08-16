-- PLAN_49 M2 — 자동 지도 검색을 **응답 밖으로** 옮기기 위한 시도 기록 (`31` §2.2).
--
-- 🔒 왜 컬럼이 필요한가: 비동기로 옮기는 순간 `MATCH_PENDING` 이 **두 가지 사실**을 뜻하게
--    된다 — "아직 검색이 안 돌았다"와 "돌았는데 후보가 없었다". 구분이 없으면 화면은 둘을
--    같게 보고 **영원히 폴링**한다. 실패한 검색을 기다리는 스켈레톤은 오류도 내지 않는다.
--
-- 🔒 성공/실패를 나누지 않고 **시도했다**만 기록한다. 실패해도 스탬프는 찍힌다 —
--    안 찍으면 실패가 곧 무한 폴링이 되고, 그건 장애를 진행 중으로 위장하는 것이다.
ALTER TABLE stores ADD COLUMN IF NOT EXISTS map_search_attempted_at timestamptz NULL;

COMMENT ON COLUMN stores.map_search_attempted_at IS
  'NULL = 자동 지도 검색이 아직 시도되지 않음(폴링 계속). 값 있음 = 시도 끝(성공·실패 무관).';
