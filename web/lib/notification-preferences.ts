/**
 * `E5e` 알림 수신 설정 — 순수 판정.
 *
 * 🔒 **없는 행 = 수신.** 서버가 수신거부만 돌려주므로 화면이 "없음" 을 "받는 중" 으로
 *    그려야 한다. 반대로 읽으면 아무것도 안 건드린 사용자에게 전부 꺼진 것처럼 보인다.
 */

export type NotificationTopic = {
  readonly key: string;
  readonly label: string;
  /** 왜 이 알림을 보내는지 — 끌지 말지 판단할 근거를 준다. */
  readonly why: string;
  /** 🔒 끄면 위험한 알림은 그렇게 말한다. 막지는 않는다 — 결정은 사용자 것이다. */
  readonly safetyRelevant?: boolean;
};

/** 🔒 키는 백엔드 `NOTIFICATION_TOPICS`·DB CHECK 와 **같아야** 한다. */
export const NOTIFICATION_TOPICS: readonly NotificationTopic[] = [
  {
    key: 'schedule_published',
    label: '근무표 확정',
    why: '근무표가 확정되면 알려 드립니다. 끄면 직접 확인해야 합니다.',
  },
  { key: 'shift_reminder', label: '근무 시작 알림', why: '다음 근무 시작 전에 알려 드립니다.' },
  {
    key: 'attendance_decision',
    label: '근태 정정 결과',
    why: '정정 요청이 승인·반려되면 알려 드립니다.',
  },
  {
    key: 'incident_opened',
    label: '사고 접수',
    why: '매장에 사고가 접수되면 알려 드립니다.',
    safetyRelevant: true,
  },
  { key: 'task_assigned', label: '업무 지시', why: '새 업무가 배정되면 알려 드립니다.' },
];

export const NOTIFICATION_CHANNELS = [
  { key: 'inapp', label: '앱 알림' },
  // 🔴 **카카오를 내렸다 — 결정 U6(2026-08-27)** (PLAN_60 P0.9.4).
  //
  // 전에는 *"심사가 끝나면 켤 테니 설정만 미리 받아 두자"* 였다. U6 이 카카오를 범위에서
  // 뺐으므로 그 전제가 사라졌다. 남겨 두면 **켤 수 있는데 100% 실패하는 스위치**가 된다 —
  // 백엔드 `KAKAO_PILOT_TOPICS` 가 비어 있어 어느 주제도 나가지 않기 때문이다
  // ([[ui-capability-vs-backend-authority]]: 화면의 능력과 백엔드의 권한이 어긋나는 형태).
  //
  // 🔒 되열 때는 **백엔드부터**다. 여기 한 줄을 되살리는 것이 기능을 켜지 않는다.
  //    `web/lib/notification-preferences.test.ts` 의 센서가 그 순서를 고정한다.
] as const;

export type ChannelKey = (typeof NOTIFICATION_CHANNELS)[number]['key'];

/** `topic:channel` → 수신거부 여부. 🔒 없는 키는 **수신**이다. */
export type OptOutMap = ReadonlyMap<string, boolean>;

export function preferenceKey(topic: string, channel: string): string {
  return `${topic}:${channel}`;
}

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

/**
 * 응답 → 수신거부 맵.
 *
 * 🔒 **모르는 모양은 `null`** 이다(빈 맵이 아니다). 빈 맵으로 접으면 파싱 실패가
 *    "전부 받는 중" 으로 보이고, 사용자는 자기가 끈 알림이 되살아난 줄 안다.
 */
export function parseOptOuts(payload: unknown): OptOutMap | null {
  const body = record(payload);
  if (!body || !Array.isArray(body.items)) return null;
  const map = new Map<string, boolean>();
  for (const raw of body.items) {
    const item = record(raw);
    if (!item || typeof item.topic !== 'string' || typeof item.channel !== 'string') continue;
    map.set(preferenceKey(item.topic, item.channel), item.optedOut === true);
  }
  return map;
}

/** 지금 이 조합을 받고 있는가. 🔒 기록이 없으면 **받는다**. */
export function isSubscribed(optOuts: OptOutMap, topic: string, channel: string): boolean {
  return optOuts.get(preferenceKey(topic, channel)) !== true;
}

/**
 * 끄기 직전에 보여줄 경고 — 없으면 `null`.
 *
 * 🔒 **막지 않는다.** 사고 알림을 끄는 것은 사용자 결정이고, 우리가 할 일은 그 결정의
 *    결과를 정확히 말해 주는 것뿐이다.
 */
export function optOutWarning(topicKey: string): string | null {
  const topic = NOTIFICATION_TOPICS.find((item) => item.key === topicKey);
  if (!topic?.safetyRelevant) return null;
  return '안전과 관련된 알림입니다. 끄면 매장에 사고가 나도 앱에서 알려 드리지 않습니다.';
}
