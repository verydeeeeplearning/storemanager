/**
 * 게시 채널 안내 (P71-F037 Google 리뷰 답글, F039 Meta 게시).
 *
 * 🔒 재는 것: ① 세 채널이 모두 '승인 대기 중'이고 ② 모두 점주의 '직접 게시' 대체 경로를 말하며
 *    ③ 문구가 게시가 이미 된다고 약속하지 않고 ④ 연결 상태 문구('연결됨' 등)를 쓰지 않는가.
 *    백엔드 `PublicationChannel`(channel_publishing.py)과 키가 같아야 한다.
 */
import { describe, expect, it } from 'vitest';

import {
  PUBLISHING_CHANNELS,
  PUBLISHING_CHANNEL_KEYS,
  PUBLISHING_REVIEW_NOTE,
  approvalStatusLabel,
} from './publishing-channels';

describe('게시 채널 안내', () => {
  it('백엔드 게시 채널과 같은 세 채널을 순서대로 안내한다', () => {
    expect(PUBLISHING_CHANNEL_KEYS).toEqual(['google_review_reply', 'instagram_post', 'facebook_post']);
    expect(PUBLISHING_CHANNELS.map((channel) => channel.key)).toEqual([
      ...PUBLISHING_CHANNEL_KEYS,
    ]);
  });

  it('모든 채널이 공급자 승인 대기 상태이고 라벨은 승인 대기 중이다', () => {
    for (const channel of PUBLISHING_CHANNELS) {
      expect(channel.approval).toBe('pending');
      expect(approvalStatusLabel(channel.approval)).toBe('승인 대기 중');
    }
  });

  it('모든 채널이 직접 게시 대체 경로를 말하고, 서비스가 대신 올리지 않는다고 밝힌다', () => {
    for (const channel of PUBLISHING_CHANNELS) {
      expect(channel.alternative).toMatch(/직접 게시/);
      expect(channel.waiting).toMatch(/대신 올리지 않습니다/);
    }
  });

  it('구글은 사업 프로필 승인을, Meta 두 채널은 같은 앱 심사를 기다린다고 적는다', () => {
    const [google, instagram, facebook] = PUBLISHING_CHANNELS;
    expect(google.waiting).toMatch(/구글/);
    expect(instagram.waiting).toMatch(/Meta/);
    expect(facebook.waiting).toMatch(/Meta/);
  });

  it('리뷰를 받는 연결이 사용 중이어도 답글 게시는 별도 승인이 필요하다고 밝힌다', () => {
    expect(PUBLISHING_REVIEW_NOTE).toMatch(/리뷰를 받는 연결/);
    expect(PUBLISHING_REVIEW_NOTE).toMatch(/별도/);
  });

  it('게시가 되었거나 곧 된다고 약속하는 문구와 연결 상태 문구를 쓰지 않는다', () => {
    const text = [
      PUBLISHING_REVIEW_NOTE,
      ...PUBLISHING_CHANNELS.flatMap((channel) => [
        channel.label,
        channel.waiting,
        channel.alternative,
      ]),
    ].join('\n');
    expect(text).not.toMatch(/연결됨|미연결|정상 연결|곧 |자동으로 (게시|올립)|게시되었|게시됩니다/);
  });

  it('알 수 없는 승인 상태는 승인 대기 중이라고 우기지 않고 원문을 보인다', () => {
    expect(approvalStatusLabel('granted' as never)).toBe('상태 확인 불가 (granted)');
  });
});
