-- PLAN_61 Phase 6.3 (0102): 관측 근거가 **무엇을 쟀는지** 말한다.
--
-- 🔴 `0101` 의 observed 행은 `lo`·`hi`·`n`·`window` 만 들었다. 그러면 `lo=2, hi=4` 가
--    **2~4도인지 2~4분인지** 알 수 없다. 그리고 그 모호함은 곧 화면에 나온다 —
--    확인 카드(6.4)가 *"지난 30일 2~4℃였어요"* 를 그려야 하는데, 첫 관측 계열은 실제로는
--    **기한 대비 분**이다(`operation_item_evidence` 에 값 컬럼이 없어 온도는 아직 못 쌓는다).
--    단위를 안 적으면 분(minute) 분포를 섭씨로 읽는 화면이 나온다.
--
-- 🔒 **`observed` 행은 반드시 말해야 한다.** 나머지 종류는 잴 것이 없으므로 NULL 이다.
--    컬럼을 NOT NULL 로 두면 default·confirmed·document 행이 통째로 막힌다.
--
-- 🔒 값 목록을 CHECK 로 고정한다 — 도메인 `ObservedMetric` 과 **함께** 자라야 한다.
--    한쪽만 늘리면 도메인은 만들고 DB 가 거부하거나(집행 실패), DB 는 받고 도메인이
--    읽을 때 죽는다. 어느 쪽이든 증상이 원인과 안 닮는다.

ALTER TABLE work_item_groundings
  ADD COLUMN observed_metric text NULL
    CHECK (observed_metric IS NULL OR observed_metric IN
      ('minutes_from_due', 'degrees_celsius')),
  ADD CONSTRAINT work_item_groundings_observed_names_its_metric
    CHECK (kind <> 'observed' OR observed_metric IS NOT NULL);
