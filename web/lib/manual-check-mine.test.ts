import { describe, expect, it } from 'vitest';

import { parseMyManualChecks, recheckRequested } from './manual-check-mine';

const item = (overrides: Record<string, unknown> = {}) => ({
  id: 'c-1',
  manual_id: '마감 사진',
  captured_at: '2026-10-05T03:00:00Z',
  status: 'INVALID',
  note: '바닥이 보이게 다시 찍어 주세요',
  judged_at: '2026-10-06T01:00:00Z',
  has_photo: true,
  ...overrides,
});

describe('parseMyManualChecks', () => {
  it('백엔드 목록을 화면 모양으로 옮기고 판정 코드는 그대로 둔다', () => {
    const parsed = parseMyManualChecks({ status: 'ok', items: [item()] });
    expect(parsed).toEqual([
      {
        id: 'c-1',
        manualId: '마감 사진',
        capturedAt: '2026-10-05T03:00:00Z',
        status: 'INVALID',
        note: '바닥이 보이게 다시 찍어 주세요',
        judgedAt: '2026-10-06T01:00:00Z',
      },
    ]);
  });

  it('판정 전 제출은 note 와 judgedAt 이 null 이다', () => {
    const parsed = parseMyManualChecks({
      status: 'ok',
      items: [item({ status: 'received', note: null, judged_at: null })],
    });
    expect(parsed?.[0]).toMatchObject({ status: 'received', note: null, judgedAt: null });
  });

  it('빈 목록은 빈 배열이고 형식이 틀리면 null 이다 - 둘을 구별한다', () => {
    expect(parseMyManualChecks({ status: 'ok', items: [] })).toEqual([]);
    expect(parseMyManualChecks({ status: 'ok' })).toBeNull();
    expect(parseMyManualChecks(null)).toBeNull();
    expect(parseMyManualChecks({ status: 'ok', items: [{ manual_id: '이름만' }] })).toBeNull();
  });

  it('저장소 경로나 URL 같은 알 수 없는 필드는 옮기지 않는다', () => {
    const parsed = parseMyManualChecks({
      status: 'ok',
      items: [item({ photo_object_path: 'tenant/store/x.png', signed_url: 'https://x' })],
    });
    expect(JSON.stringify(parsed)).not.toContain('tenant/store');
    expect(JSON.stringify(parsed)).not.toContain('https://x');
  });
});

describe('recheckRequested', () => {
  it('재확인 판정만 다시 올릴 것을 요청하는 상태다', () => {
    expect(recheckRequested('INVALID')).toBe(true);
    expect(recheckRequested('PASS')).toBe(false);
    expect(recheckRequested('FAIL')).toBe(false);
    expect(recheckRequested('received')).toBe(false);
  });
});
