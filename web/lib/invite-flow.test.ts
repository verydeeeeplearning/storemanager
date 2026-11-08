import { describe, expect, it } from 'vitest';

import {
  INVITE_COOKIE_MAX_AGE,
  isInviteToken,
  invitePath,
  joinDraftIssues,
  joinOutcome,
  joinOutcomeCopy,
  parseInvitePreview,
  planCallback,
  rejectionCopy,
  requiresInviteTokenRefresh,
} from './invite-flow';

const TODAY = '2026-08-18';
const TOKEN = 'a'.repeat(43);

describe('F0 — 콜백 갈래 (가입 vs 합류)', () => {
  it('🔴 초대 쿠키가 있으면 워크스페이스를 만들지 않는다', () => {
    // 만들면 이 계정에 자기 소유 테넌트가 생기고 수락이 409 로 막힌다 —
    // `users.tenant_id` 는 NOT NULL 단일 값이라 되돌릴 수 없다.
    expect(planCallback(TOKEN)).toEqual({ kind: 'join', landing: `/invite/${TOKEN}` });
  });

  it('쿠키가 없으면 평소대로 가입 경로다', () => {
    expect(planCallback(null)).toEqual({ kind: 'provision' });
    expect(planCallback(undefined)).toEqual({ kind: 'provision' });
    expect(planCallback('')).toEqual({ kind: 'provision' });
  });

  it('🔒 쓰레기 값에 반응하지 않는다 — 의심스러우면 가입 쪽으로 접는다', () => {
    // 반응하면 그 사용자는 테넌트 없이 앱에 들어가 모든 화면에서 401 을 본다.
    for (const junk of ['short', 'has spaces!!', '../../etc', 'x'.repeat(500)]) {
      expect(planCallback(junk), junk).toEqual({ kind: 'provision' });
    }
  });

  it('🔒 갈래 쿠키는 로그인 왕복 한 번만 산다', () => {
    // 길면 나중에 다른 이유로 로그인한 사람의 프로비저닝까지 건너뛴다.
    expect(INVITE_COOKIE_MAX_AGE).toBeLessThanOrEqual(3600);
    expect(INVITE_COOKIE_MAX_AGE).toBeGreaterThanOrEqual(300);
  });

  it('토큰 모양을 백엔드와 맞춘다 (url-safe base64, 32바이트)', () => {
    expect(isInviteToken(TOKEN)).toBe(true);
    expect(isInviteToken('Ab_-9'.repeat(9))).toBe(true);
    expect(isInviteToken('토큰'.repeat(20))).toBe(false);
    expect(isInviteToken(123)).toBe(false);
  });

  it('경로를 만들 때 토큰을 인코딩한다', () => {
    expect(invitePath(TOKEN)).toBe(`/invite/${TOKEN}`);
  });
});

describe('F0 — 미리보기 파싱', () => {
  it('정상 응답을 읽는다', () => {
    expect(
      parseInvitePreview({
        storeName: '1호점',
        role: 'staff',
        inviteeLabel: '김직원',
        expiresAt: '2026-08-25T00:00:00Z',
        acceptable: true,
        rejection: null,
      }),
    ).toEqual({
      storeName: '1호점',
      role: 'staff',
      inviteeLabel: '김직원',
      expiresAt: '2026-08-25T00:00:00Z',
      acceptable: true,
      rejection: null,
      hireDate: null,
    });
  });

  it('🔒 매장 이름이나 역할이 없으면 `null` — 이름 없는 초대를 그리지 않는다', () => {
    expect(parseInvitePreview({ role: 'staff' })).toBeNull();
    expect(parseInvitePreview({ storeName: '1호점' })).toBeNull();
    expect(parseInvitePreview({ storeName: '', role: 'staff' })).toBeNull();
    expect(parseInvitePreview(null)).toBeNull();
  });

  it('🔒 `acceptable` 은 명시적 true 일 때만 참이다', () => {
    // 필드가 없거나 이상한 값이면 수락 불가로 접는다 — 열리는 쪽으로 틀리지 않는다.
    expect(parseInvitePreview({ storeName: 's', role: 'staff' })!.acceptable).toBe(false);
    expect(
      parseInvitePreview({ storeName: 's', role: 'staff', acceptable: 'yes' })!.acceptable,
    ).toBe(false);
  });
});

describe('F0 — 거절 사유별 안내', () => {
  it('🔒 셋이 서로 다른 행동을 안내한다', () => {
    expect(rejectionCopy('expired')).toContain('새 링크');
    expect(rejectionCopy('revoked')).toContain('취소');
    expect(rejectionCopy('already_accepted')).toContain('로그인');
    // 셋이 같은 문구면 사용자 셋 모두에게 틀린 안내가 된다.
    const all = ['expired', 'revoked', 'already_accepted'].map(rejectionCopy);
    expect(new Set(all).size).toBe(3);
  });

  it('모르는 사유는 일반 문구', () => {
    expect(rejectionCopy(null)).toContain('수락할 수 없습니다');
  });
});

describe('F0 — 합류 폼 제출 판정 (D-G)', () => {
  const valid = { name: '김직원', birthDate: '2000-03-05', hireDate: '2026-08-01', consented: true };

  it('모두 채우면 통과', () => {
    expect(joinDraftIssues(valid, TODAY)).toEqual([]);
  });

  it('🔒 생년월일이 없으면 막는다 — 없으면 연소자 보호가 조용히 꺼진다', () => {
    const issues = joinDraftIssues({ ...valid, birthDate: '' }, TODAY);
    expect(issues.some((issue) => issue.includes('생년월일'))).toBe(true);
  });

  it('🔒 입사일이 없으면 막는다 — 없으면 연차·퇴직금 판정이 영영 fail-closed', () => {
    const issues = joinDraftIssues({ ...valid, hireDate: '' }, TODAY);
    expect(issues.some((issue) => issue.includes('입사일'))).toBe(true);
  });

  it('🔒 동의 없이는 제출할 수 없다 (개인정보보호법 D6)', () => {
    const issues = joinDraftIssues({ ...valid, consented: false }, TODAY);
    expect(issues.some((issue) => issue.includes('동의'))).toBe(true);
  });

  it('미래 날짜를 막는다 — 계속근로기간이 음수가 된다', () => {
    expect(joinDraftIssues({ ...valid, hireDate: '2026-12-31' }, TODAY)[0]).toContain('입사일');
    expect(joinDraftIssues({ ...valid, birthDate: '2027-01-01' }, TODAY)[0]).toContain('생년월일');
  });

  it('오늘은 미래가 아니다 — 오늘 입사한 사람을 막지 않는다', () => {
    expect(joinDraftIssues({ ...valid, hireDate: TODAY }, TODAY)).toEqual([]);
  });
});

describe('F0 — 수락 결과', () => {
  it('🔒 requiresTokenRefresh 는 명시적으로 false 일 때만 건너뛴다', () => {
    expect(requiresInviteTokenRefresh({ requiresTokenRefresh: false })).toBe(false);
    expect(requiresInviteTokenRefresh({ requiresTokenRefresh: true })).toBe(true);
    expect(requiresInviteTokenRefresh({})).toBe(true);
    expect(requiresInviteTokenRefresh(null)).toBe(true);
  });
  it('소속 종료 이전 링크에는 새 초대를 요청하도록 안내한다', () => {
    const code = 'membership_reactivation_requires_new_invitation';
    const outcome = joinOutcome(409, { detail: code });
    expect(outcome).toEqual({ kind: 'rejected', reason: code });
    const copy = joinOutcomeCopy(outcome);
    expect(copy.text).toContain('새 초대');
    expect(copy.text).not.toContain(code);
    expect(copy.retryable).toBe(false);
  });
  it('200 은 합류다', () => {
    expect(joinOutcome(200, { tenantId: 't', storeId: 's', role: 'staff' })).toEqual({
      kind: 'joined',
    });
  });

  it('🔴 409 가 두 가지 뜻을 갖는다 — 사용자가 할 일이 완전히 다르다', () => {
    // 계정 문제: 다른 계정으로 로그인해야 한다.
    expect(joinOutcome(409, { detail: 'already_in_another_tenant' })).toEqual({
      kind: 'other_tenant',
    });
    // 초대 문제: 새 링크를 받아야 한다.
    expect(joinOutcome(409, { detail: 'expired' })).toEqual({ kind: 'rejected', reason: 'expired' });
  });

  it('🔒 "다른 계정" 안내는 로그아웃을 명시한다', () => {
    // 여기 걸린 사람은 대개 링크를 열기 전에 그냥 로그인부터 한 사람이고,
    // 원인을 모르면 영원히 못 들어온다.
    const copy = joinOutcomeCopy({ kind: 'other_tenant' });
    expect(copy.text).toContain('로그아웃');
    expect(copy.retryable).toBe(false);
  });

  it('동의 누락(422)은 무엇이 빠졌는지 말한다', () => {
    expect(joinOutcome(422, { detail: 'self_consent_required' })).toEqual({
      kind: 'invalid',
      detail: '개인정보 수집·이용 동의가 필요합니다.',
    });
  });

  it('404 는 링크 문제로 접는다 — 재시도를 권하지 않는다', () => {
    expect(joinOutcome(404, { detail: 'invitation_not_found' }).kind).toBe('rejected');
    expect(joinOutcomeCopy(joinOutcome(404, {})).retryable).toBe(false);
  });

  it('🔒 재시도를 권하는 문구는 `retryable` 이 참일 때뿐이다', () => {
    expect(joinOutcomeCopy({ kind: 'failed' }).retryable).toBe(true);
    for (const outcome of [
      { kind: 'joined' } as const,
      { kind: 'other_tenant' } as const,
      { kind: 'signed_out' } as const,
    ]) {
      const copy = joinOutcomeCopy(outcome);
      expect(copy.retryable).toBe(false);
      expect(copy.text).not.toContain('잠시 후');
    }
  });
});

describe('F023 — 점주가 확정한 입사일', () => {
  const valid = { name: '김직원', birthDate: '2000-03-05', hireDate: '', consented: true };

  it('🔒 확정 입사일이 있으면 수락자 입사일이 비어 있어도 통과한다', () => {
    expect(joinDraftIssues(valid, TODAY, '2026-07-01')).toEqual([]);
  });

  it('확정 입사일이 없으면 여전히 입사일을 요구한다 (옛 초대)', () => {
    expect(joinDraftIssues(valid, TODAY).some((issue) => issue.includes('입사일'))).toBe(true);
  });

  it('미리보기가 확정 입사일을 읽는다', () => {
    const base = { storeName: '성수점', role: 'staff', acceptable: true };
    expect(parseInvitePreview({ ...base, hireDate: '2026-07-01' })?.hireDate).toBe('2026-07-01');
    expect(parseInvitePreview(base)?.hireDate).toBeNull();
    expect(parseInvitePreview({ ...base, hireDate: '내일' })?.hireDate).toBeNull();
  });
});
