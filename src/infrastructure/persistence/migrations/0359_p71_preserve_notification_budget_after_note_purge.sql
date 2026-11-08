-- 질문 본문·도구 영수증의 보존기한이 끝나도 열린 Case의 재알림 횟수는 초기화하지 않습니다.
-- 실제 원천은 INSERT trigger가 검증합니다. 표시 조회는 현재 영수증에 다시 JOIN하므로
-- 원천이 사라진 과거 부속을 현재 질문이나 실행 권한으로 되살리지 않습니다.
ALTER TABLE notification_reminder_attempts DROP CONSTRAINT notification_reminder_native_source;
COMMENT ON COLUMN notification_reminder_attempts.native_receipt_id IS
  'INSERT 시 실제 원천을 검증한 과거 영수증 참조. 본문 파기 뒤에도 접촉 횟수를 보존하며 현재 권한이 아님.';
