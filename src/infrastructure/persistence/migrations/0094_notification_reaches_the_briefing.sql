-- PLAN_60 P4 (진단 A9) — 에이전트가 한 말이 **사람에게 닿는 자리**를 만든다.
--
-- 🔴 여태 에이전트의 알림은 쓰이기만 하고 아무도 읽지 않았다. writer 는 셋인데
--    (`drivers/notify.py` · `runtime/tool_execution.py` · `runtime/schedule_approval.py`)
--    `web/` reader 가 **0건**이었다. 게다가 `drivers/notify.py:64` 의 주석은
--    *"인앱은 이 행이 곧 전달이다(대시보드가 읽는다)"* 라고 적혀 있었다 — 읽는 쪽이
--    없는데 있다고 말하는 주석이라, 그 자리를 확인하러 온 사람을 되돌려 보낸다
--    ([[readers-without-a-writer]] 의 거울상).
--
-- ## 🔒 왜 컬럼이 `run_id` 하나인가 — P4.2 판정(ⓑ)의 직접적 귀결
--
-- 계획서는 두 갈래를 열어 두었다:
--
--   ⓐ 브리핑이 `notification_deliveries` 를 **원천 목록에 포함**
--   ⓑ 에이전트 알림이 **브리핑이 이미 그리는 카드에 착지**
--
-- P4.2 는 ⓑ 를 골랐고 근거는 원칙이 아니라 컬럼이었다 — ⓐ 는 중복 제거 키(`run_id`)와
-- 매장 스코프(`store_id`)가 둘 다 없어 *"같은 사건 두 카드"* 와 *"어느 매장인지 모를
-- 카드"* 를 만든다.
--
-- 🥇 **ⓑ 에서는 그 둘 중 하나만 필요하다.** 카드의 주인은 여전히 `graph_runs` 이고,
--    매장은 `run.store_id` 가 이미 가른다. 알림은 그 카드에 **문구를 얹을 뿐**이므로
--    스스로 스코프할 일이 없다.
--
-- 🔒 그래서 `store_id` 를 **일부러 넣지 않는다.** 그 부재가 곧 *"이 표는 원천이 아니라
--    부속이다"* 라는 증거다. 누가 나중에 `store_id` 를 더하면 그것은 ⓐ 로 미끄러지는
--    첫걸음이고, `test/harness/test_notification_source_of_truth.py` 가 그때 빨개진다.

-- 어느 run 이 한 말인가. 브리핑이 이 값으로 run 카드와 짝을 짓는다.
--
-- ⚠️ **NULL 을 허용한다.** 근무표 확정 알림(`schedule_approval.py`)처럼 run 없이
--    생기는 전달이 있고, 그것들은 이 경로로 뜨지 않는다. 조용한 누락이 되지 않도록
--    그 공백은 `test/unit/api/test_briefing_agent_notification.py` 가 등재한다.
ALTER TABLE notification_deliveries
  ADD COLUMN run_id uuid NULL;

-- 에이전트가 실제로 한 말. 이게 없으면 카드는 여전히 *"자동으로 처리하고 있습니다"* 만
-- 말한다 — 알림이 도착해도 **내용이 사라진 채** 도착한다.
--
-- 🔒 길이를 DB 에서도 막는다. 발신 접합부(`notifier_seam`)가 이미 `_bounded` 로 자르지만
--    그것은 **한 경로의 예의**이고, 표는 세 writer 를 받는다. 한쪽만 예의 바르면
--    나머지가 조용히 긴 값을 넣는다([[sync-list-cannot-count-itself]]).
ALTER TABLE notification_deliveries
  ADD COLUMN title text NULL CHECK (title IS NULL OR char_length(title) <= 200);
ALTER TABLE notification_deliveries
  ADD COLUMN body text NULL CHECK (body IS NULL OR char_length(body) <= 2000);

-- 🥇 **문구 없는 알림은 카드에 얹을 것이 없다.** 그런 행이 쌓이면 브리핑은 조인에
--    성공하고도 아무것도 바꾸지 못하면서, 겉보기에는 *"알림이 연결됐다"* 로 보인다.
--    한쪽만 있는 것도 막는다 — 제목 없는 본문은 화면에서 주인 없는 문단이 된다.
ALTER TABLE notification_deliveries
  ADD CONSTRAINT notification_deliveries_run_message_paired CHECK (
    run_id IS NULL
    OR (
      title IS NOT NULL
      AND btrim(title) <> ''
      AND body IS NOT NULL
      AND btrim(body) <> ''
    )
  );

-- 브리핑이 run 마다 최신 전달 하나를 LATERAL 로 집는 경로.
-- 🔒 `target_ref` 가 인덱스에 있어야 한다 — 브리핑은 **보는 사람 앞으로 온 것**만
--    고르고(다른 점주의 알림이 새면 그것은 격리 결함이다), 그 절이 인덱스 밖이면
--    run 100건마다 전체 스캔이 붙는다.
CREATE INDEX notification_deliveries_run_idx
  ON notification_deliveries (tenant_id, run_id, target_ref, created_at DESC)
  WHERE run_id IS NOT NULL;

COMMENT ON COLUMN notification_deliveries.run_id IS
  '이 전달을 만든 graph_runs.run_id. 브리핑이 run 카드와 짝짓는 키. '
  'NULL = run 밖에서 생긴 전달(예: 근무표 확정) — 브리핑에 뜨지 않는다.';
COMMENT ON COLUMN notification_deliveries.title IS
  '에이전트가 말한 제목. run_id 가 있으면 필수(빈 문자열 금지).';
COMMENT ON COLUMN notification_deliveries.body IS
  '에이전트가 말한 본문. run_id 가 있으면 필수(빈 문자열 금지).';
