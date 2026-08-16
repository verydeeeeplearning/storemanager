import { describe, expect, it } from 'vitest';

import { canRevokeConsent, consentQuery, subjectLabel } from '@/lib/consent-scope';

/**
 * 동의 화면 권한 규칙이 **백엔드 계약과 같은가** (PLAN_49 M3).
 *
 * 🔴 왜 이 파일이 생겼나 (2026-08-17): 처음 짠 `ConsentSurface` 는 모든 항목에 철회 버튼을
 *    달았다. 그런데 `revoke_consent` 는 `subject_id == actor_id` 를 요구한다 —
 *    점주가 직원 동의를 지우려 하면 **반드시 403** 이다. 그 버튼은 100% 실패하는 버튼이었다.
 *    그리고 BFF 는 목록에 `subjectId=본인` 을 하드코딩해, 점주에게는 **영원히 빈 화면**을
 *    돌려주고 있었다(그 라우트의 소비자가 0건이라 아무도 몰랐다).
 */

const OWNER = 'local-dev-owner';
const STAFF = 'staff-1';

describe('목록 범위', () => {
  it('요청이 없으면 질의를 붙이지 않는다 — 범위는 백엔드가 정한다', () => {
    expect(consentQuery(null)).toBeNull();
    expect(consentQuery('')).toBeNull();
    expect(consentQuery('   ')).toBeNull();
  });

  it('요청이 있으면 그대로 넘긴다 (인코딩 포함)', () => {
    expect(consentQuery(STAFF)).toBe('subjectId=staff-1');
    expect(consentQuery('a b&c')).toBe('subjectId=a%20b%26c');
  });
});

describe('철회 권한', () => {
  it('본인 기록만 철회할 수 있다', () => {
    expect(canRevokeConsent({ subject_id: OWNER, status: 'granted' }, OWNER)).toBe(true);
    expect(canRevokeConsent({ subject_id: STAFF, status: 'granted' }, OWNER)).toBe(false);
  });

  it('이미 철회된 기록에는 버튼을 달지 않는다', () => {
    expect(canRevokeConsent({ subject_id: OWNER, status: 'revoked' }, OWNER)).toBe(false);
  });

  it('🔒 신원을 모르면 철회할 수 없다 — 모름을 허용으로 접지 않는다', () => {
    expect(canRevokeConsent({ subject_id: OWNER, status: 'granted' }, null)).toBe(false);
    expect(canRevokeConsent({ status: 'granted' }, OWNER)).toBe(false);
  });
});

describe('주체 표시', () => {
  it('남의 기록이면 주체를 밝힌다', () => {
    expect(subjectLabel({ subject_id: STAFF }, OWNER)).toBe(STAFF);
  });

  it('본인 기록이면 군더더기를 붙이지 않는다', () => {
    expect(subjectLabel({ subject_id: OWNER }, OWNER)).toBeNull();
    expect(subjectLabel({}, OWNER)).toBeNull();
  });
});
