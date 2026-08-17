-- `E5e` 알림 수신 설정 — 저장할 곳이 없던 값.
--
-- 🔴 **왜 지금 생기나**: `InAppNotifyDriver.opt_out` 은 메커니즘이 **이미 있는데**
--    (`notify.py:106,119` — 수신거부면 `skipped_opt_out`) 조립이 그 집합을 **채워 주지
--    않아 항상 비어 있다**(`composition.py` 에 `opt_out=` 인자가 0건). 즉 사용자가
--    "이 알림 안 받을래요" 라고 말할 방법이 제품에 없고, 말했다 해도 담을 곳이 없었다.
--
--    수신거부는 선택 기능이 아니다 — 개인정보 동의와 짝이고(`consent` 의 "알림" 항목이
--    *"언제든 철회 가능"* 이라고 약속한다), 약속만 하고 철회 경로가 없으면 그 동의문이
--    거짓이 된다.
--
-- 🔒 **기본값은 "받는다" 이고, 그것을 행으로 만들지 않는다.** 행이 없으면 수신이다.
--    전원에게 기본 행을 심으면 신규 사용자마다 그것을 만들어야 하고, 그 writer 를 빠뜨리면
--    (이 레포가 방금 두 번 겪은 실패 모양) 알림이 조용히 전부 꺼진다.
--    **알림이 안 가는 쪽으로 틀리는 것이 더 나쁘다** — 근무표가 나왔는데 아무도 모른다.
CREATE TABLE notification_preferences (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  user_id text NOT NULL CHECK (length(user_id) BETWEEN 1 AND 200),

  -- 무엇에 대한 알림인가. 🔒 자유 문자열이 아니다 — 목록을 늘릴 때 화면·발신 양쪽을
  -- 함께 고치도록 강제한다.
  topic text NOT NULL CHECK (topic IN (
    'schedule_published',   -- 근무표가 확정됐다 (결정 D-E)
    'shift_reminder',       -- 다음 근무 알림
    'attendance_decision',  -- 근태 정정 승인·반려
    'incident_opened',      -- 사고가 접수됐다
    'task_assigned'         -- 업무지시
  )),

  -- 🔒 채널을 행에 담는다. "인앱은 받고 카카오는 싫다" 가 실제 요구다 — 하나로 묶으면
  --    카카오를 끄려고 인앱까지 꺼야 한다.
  channel text NOT NULL CHECK (channel IN ('inapp', 'kakao')),

  opted_out boolean NOT NULL DEFAULT false,
  updated_at timestamptz NOT NULL DEFAULT now(),

  CONSTRAINT notification_preferences_unique UNIQUE (tenant_id, user_id, topic, channel)
);

CREATE INDEX notification_preferences_user_idx
  ON notification_preferences (tenant_id, user_id) WHERE opted_out;

COMMENT ON TABLE notification_preferences IS
  'E5e: 수신거부 기록. 행이 없으면 수신(기본값을 행으로 만들지 않는다 — writer 를 빠뜨리면 알림이 전부 꺼진다). `InAppNotifyDriver.opt_out` 이 이 표를 읽는다.';

DO $$
BEGIN
  EXECUTE 'ALTER TABLE notification_preferences ENABLE ROW LEVEL SECURITY';
  EXECUTE 'ALTER TABLE notification_preferences FORCE ROW LEVEL SECURITY';
  EXECUTE
    'CREATE POLICY tenant_isolation ON notification_preferences FOR ALL TO app '
    'USING (tenant_id=app.current_tenant_id()) '
    'WITH CHECK (tenant_id=app.current_tenant_id())';
END
$$;

-- 🔒 DELETE 를 준다 — 여기서는 삭제가 곧 **"다시 받겠다"** 이고 되돌릴 수 있는 조작이다.
--    감사 대상은 "누가 무엇을 껐는가" 가 아니라 "지금 받는가" 이므로 이력을 쌓지 않는다.
GRANT SELECT, INSERT, UPDATE, DELETE ON notification_preferences TO app;
