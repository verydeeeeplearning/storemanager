import { describe, expect, it } from 'vitest';

import { NOTIFICATION_CHANNELS, NOTIFICATION_TOPICS } from './notification-preferences';

/**
 * 수신 설정 채널 — **U6(카카오 제외)이 화면에서도 지켜지는가** (PLAN_60 P0.9.4).
 *
 * 🔴 이 파일을 만든 이유: 카카오를 목록에서 내렸는데 **웹 유닛 2,090건이 전부 초록이었다.**
 * 즉 그 선택지의 존재를 지키는 센서도, 부재를 지키는 센서도 없었다. 그러면 다음 사람이
 * 한 줄 되살려도 아무도 모른다 — 그리고 그 한 줄은 **100% 실패하는 스위치**다.
 *
 * ⚠️ 화면의 능력과 백엔드의 권한이 어긋나는 형태를 이 레포에서 이미 겪었다
 * (모든 동의에 철회 버튼을 달았는데 백엔드는 주체 본인만 허용 → 100% 실패하는 버튼).
 * 여기서 막는 것은 정확히 그 재발이다.
 *
 * 🔒 **백엔드가 정본이다.** `src/domain/services/notification_channel_policy.py` 의
 * `KAKAO_PILOT_TOPICS` 가 비어 있는 한, 이 목록에 카카오를 되살리는 것은 기능을 켜지
 * 않는다. 되열 때는 **백엔드부터** 고치고 그쪽 테스트가 빨개지는 것을 먼저 봐라.
 */
describe('수신 설정 채널', () => {
  it('🚨 카카오를 고를 수 있는 자리가 없다 (U6)', () => {
    const keys = NOTIFICATION_CHANNELS.map((channel) => channel.key as string);
    expect(keys).not.toContain('kakao');

    // 🔒 라벨로도 새어 나오지 않는다 — 키만 바꾸고 한글 라벨을 남기는 실수를 막는다.
    const labels = NOTIFICATION_CHANNELS.map((channel) => channel.label).join(' ');
    expect(labels).not.toContain('카카오');
  });

  it('🔒 양성 대조 — 목록이 비어서 통과하는 것이 아니다', () => {
    // 위 검사는 배열이 `[]` 여도 통과한다. 그러면 수신 설정 화면이 통째로 사라진 것을
    // "U6 이 잘 지켜졌다" 로 읽게 된다.
    expect(NOTIFICATION_CHANNELS.length).toBeGreaterThanOrEqual(1);
    expect(NOTIFICATION_CHANNELS.map((channel) => channel.key)).toContain('inapp');
  });

  it('🔒 주제는 그대로 살아 있다 — 채널을 닫은 것이지 알림을 끈 것이 아니다', () => {
    // ⚠️ U6 은 *카카오로 보내지 않는다* 이지 *알리지 않는다* 가 아니다. 주제가 함께
    //    사라지면 그건 다른 결정이고, 아무도 그렇게 정하지 않았다.
    expect(NOTIFICATION_TOPICS.length).toBeGreaterThanOrEqual(5);
    const topicKeys = NOTIFICATION_TOPICS.map((topic) => topic.key);
    for (const key of ['schedule_published', 'shift_reminder', 'attendance_decision', 'task_assigned']) {
      expect(topicKeys).toContain(key);
    }
  });
});
