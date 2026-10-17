-- P71-F014: 알림 전달 단계를 구별해 저장한다.
--
-- 지금까지 `notification_deliveries.status` 하나가 준비, 게시, 도달을 모두 말했다. 인앱 행은
-- 'delivered' 가 곧 앱 저장소 게시였는데, 점주 화면에서는 그것이 '전달됨'으로 읽혔다. 게시는
-- 점주가 보았다는 뜻이 아니다. 외부 채널을 열 때는 발송 수락과 도달도 따로 말해야 한다.
--
-- 단계 어휘와 판정 규칙의 정본은 `src/domain/value_objects/delivery_stage.py` 다. 이 마이그레이션은
-- 그 어휘를 단계별 증거 시각 컬럼 다섯 개로 저장한다. 새 표를 만들지 않으므로 RLS, 격리 목록,
-- 거버넌스 분류는 그대로 적용된다.
--
-- `store_id` 를 더하지 않는다. 이 표는 브리핑의 원천이 아니라 run 카드의 부속이다
-- (`test/harness/test_notification_source_of_truth.py`).

ALTER TABLE notification_deliveries ADD COLUMN published_at timestamptz NULL;
ALTER TABLE notification_deliveries ADD COLUMN accepted_at timestamptz NULL;
ALTER TABLE notification_deliveries ADD COLUMN reached_at timestamptz NULL;
ALTER TABLE notification_deliveries ADD COLUMN read_at timestamptz NULL;
ALTER TABLE notification_deliveries ADD COLUMN unknown_since timestamptz NULL;

COMMENT ON COLUMN notification_deliveries.published_at IS
  '앱 저장소에 게시된 시각. 점주가 보았다는 뜻이 아니다. 앱 채널 행만 가질 수 있다.';
COMMENT ON COLUMN notification_deliveries.accepted_at IS
  '외부 공급자가 발송 요청을 받은 시각. 단말에 닿았다는 뜻이 아니다. 외부 채널 행만 가질 수 있다.';
COMMENT ON COLUMN notification_deliveries.reached_at IS
  '수신자 단말이나 앱에 닿았다는 확인 시각. 게시나 발송 수락 없이 존재할 수 없다.';
COMMENT ON COLUMN notification_deliveries.read_at IS
  '수신자가 열어 본 시각. 도달 시각이 있어야 존재할 수 있다.';
COMMENT ON COLUMN notification_deliveries.unknown_since IS
  '게시나 발송 뒤 결과를 확인하지 못한 시점. 도달이 확인되면 지우며, 도달과 함께 존재할 수 없다.';

-- 단계를 건너뛰거나 모순되는 조합을 저장하지 못하게 한다. 기존 행은 새 컬럼이 모두 NULL 이라
-- 이 제약을 만족한다.
ALTER TABLE notification_deliveries
  ADD CONSTRAINT notification_deliveries_stage_order CHECK (
    (reached_at IS NULL OR published_at IS NOT NULL OR accepted_at IS NOT NULL)
    AND (read_at IS NULL OR reached_at IS NOT NULL)
    AND (
      unknown_since IS NULL
      OR (
        reached_at IS NULL
        AND read_at IS NULL
        AND (published_at IS NOT NULL OR accepted_at IS NOT NULL)
      )
    )
    AND (published_at IS NULL OR channel IN ('app', 'web', 'magiclink'))
    AND (accepted_at IS NULL OR channel NOT IN ('app', 'web', 'magiclink'))
  );

-- 앱에 게시된 행은 쓰는 쪽이 누구든 게시 시각을 갖게 한다. 쓰는 쪽이 여럿이라(에이전트
-- 알림, 마감 알림, 근무표 알림, 직원 연락) 한쪽만 시각을 기록하면 나머지가 조용히 빠진다.
-- 한 번 기록한 단계 시각은 지우거나 바꾸지 못한다. 결과 불명 표시(unknown_since)만 도달이
-- 확인되면 지울 수 있다.
CREATE OR REPLACE FUNCTION app.stamp_notification_delivery_stage()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path = pg_catalog, public, app AS $$
BEGIN
  IF TG_OP = 'UPDATE' THEN
    IF (OLD.published_at IS NOT NULL AND NEW.published_at IS DISTINCT FROM OLD.published_at)
       OR (OLD.accepted_at IS NOT NULL AND NEW.accepted_at IS DISTINCT FROM OLD.accepted_at)
       OR (OLD.reached_at IS NOT NULL AND NEW.reached_at IS DISTINCT FROM OLD.reached_at)
       OR (OLD.read_at IS NOT NULL AND NEW.read_at IS DISTINCT FROM OLD.read_at) THEN
      RAISE EXCEPTION 'a recorded notification delivery stage cannot be cleared or changed'
        USING ERRCODE = '23514';
    END IF;
  END IF;
  IF NEW.published_at IS NULL
     AND NEW.status IN ('delivered', 'app_available')
     AND NEW.channel IN ('app', 'web', 'magiclink') THEN
    NEW.published_at := CASE WHEN TG_OP = 'INSERT' THEN NEW.created_at ELSE now() END;
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER notification_delivery_stage_stamp
  BEFORE INSERT OR UPDATE ON notification_deliveries
  FOR EACH ROW EXECUTE FUNCTION app.stamp_notification_delivery_stage();

-- 이미 쌓인 앱 게시 행은 행 생성 시각을 게시 시각으로 본다. 이 값은 실제 게시 시각의 근사다.
UPDATE notification_deliveries
  SET published_at = created_at
  WHERE published_at IS NULL
    AND status IN ('delivered', 'app_available')
    AND channel IN ('app', 'web', 'magiclink');
