import { DELIVERY_STAGE_LABEL } from '@/lib/case-labels';
import { displayDateTime } from '@/lib/display-date';
import type { ManagerCaseNotification } from '@/lib/manager-types';

const reasonCopy: Record<NonNullable<ManagerCaseNotification['reason']>, string> = {
  cooldown: '알림 간격에 따라 재알림을 보류했습니다.',
  repeat_limit: '재알림 횟수에 도달해 추가 알림을 보류했습니다.',
  pending_outcome: '이전 알림의 결과가 확인되지 않아 추가 알림을 보류했습니다.',
  legacy_outcome: '이전 알림의 결과가 확인되지 않아 추가 알림을 보류했습니다.',
  publication_failed: '앱 알림을 게시하지 못했습니다.',
  opt_out: '수신 설정에 따라 앱 알림을 보내지 않았습니다.',
};

export function CaseNotificationNotice({ notification }: { notification?: ManagerCaseNotification | null }) {
  if (!notification) return null;
  const suppressed = notification.status === 'suppressed';
  return <p className="case-notice" aria-label="알림 상태">
    {suppressed && notification.reason
      ? reasonCopy[notification.reason]
      : `알림 · ${DELIVERY_STAGE_LABEL[notification.status]}`}
    {notification.status === 'app_published' && <> 열람 여부는 아직 확인하지 못했습니다.</>}
    {suppressed && <> 업무는 이 화면에서 계속 확인할 수 있습니다.</>}
    {notification.retry_at && <> 다음 알림 가능 시각 · {displayDateTime(notification.retry_at)}</>}
  </p>;
}
