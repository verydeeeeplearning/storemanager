/**
 * `F0` 초대 합류 흐름 — 순수 판정 (`SPEC_화면_배선` §3 F그룹 · 결정 D-D·D-G·D-H).
 *
 * ## 🔴 초대와 가입은 **같은 문**을 지나면서 정반대를 원한다
 *
 * OAuth 콜백은 신규 로그인마다 `workspaces/provisional` 을 부른다(`onboarding-bootstrap`).
 * 그런데 초대받은 사람에게 그것을 하면:
 *
 *   1. 그 사람 계정에 **자기 소유의 TRIAL 테넌트**가 생기고
 *   2. 곧이어 수락을 부르면 백엔드가 `409 already_in_another_tenant` 로 막는다
 *   3. 사용자에게는 *"초대를 수락할 수 없습니다"* 로만 보인다 — 원인은 우리가 만든 것이다
 *
 * `users.tenant_id` 가 NOT NULL 단일 값이라 나중에 옮길 수도 없다(옮기면 그 사람이 이미
 * 만든 워크스페이스가 사라진다). 그래서 **로그인 전에** 갈래를 정해야 한다.
 *
 * 🔒 **해법은 쿠키 한 개다.** 초대 링크에서 로그인을 시작하면 토큰을 심어 두고, 콜백이
 *    그것을 보면 프로비저닝을 **건너뛴다**. 판단을 여기 순수 함수로 두어 콜백이 아니라
 *    테스트가 그 갈래를 고정한다.
 */

/** 🔒 `httpOnly` 다 — 이 값은 매장 합류 자격이므로 스크립트가 읽을 수 있으면 안 된다. */
export const INVITE_COOKIE = 'storeos_invite';

/**
 * 초대 쿠키 수명(초). 로그인 왕복 한 번을 덮을 만큼만 산다.
 *
 * 🔒 길게 두면 **나중에 다른 이유로 로그인한 사람의 프로비저닝까지 건너뛴다** — 그 계정은
 *    테넌트 없이 앱에 들어가 모든 화면에서 401 을 맞는다. 짧은 쪽의 대가는 "다시 링크를
 *    눌러 주세요" 이고, 긴 쪽의 대가는 고장난 계정이다.
 */
export const INVITE_COOKIE_MAX_AGE = 900;

/** 토큰 모양 — 백엔드 `secrets.token_urlsafe(32)` 와 같은 문자 집합·최소 길이. */
const TOKEN = /^[A-Za-z0-9_-]{22,200}$/;

export function isInviteToken(value: unknown): value is string {
  return typeof value === 'string' && TOKEN.test(value);
}

export function invitePath(token: string): string {
  return `/invite/${encodeURIComponent(token)}`;
}

export type CallbackPlan =
  | { readonly kind: 'provision' }
  /** 초대 합류 중이다 — 워크스페이스를 만들지 **않고** 수락 화면으로 보낸다. */
  | { readonly kind: 'join'; readonly landing: string };

/**
 * 콜백이 무엇을 할지.
 *
 * 🔒 **쿠키가 유효한 토큰일 때만 갈래를 바꾼다.** 쓰레기 값에 반응해 프로비저닝을
 *    건너뛰면, 그 사용자는 테넌트 없이 앱에 들어가 모든 화면에서 401 을 본다 — 빈 앱이
 *    아니라 고장난 앱이다. 의심스러우면 **가입 쪽으로** 접는다(그쪽이 멱등이라 안전하다).
 */
export function planCallback(inviteCookie: string | null | undefined): CallbackPlan {
  if (!isInviteToken(inviteCookie)) return { kind: 'provision' };
  return { kind: 'join', landing: invitePath(inviteCookie) };
}

const DATE = /^\d{4}-\d{2}-\d{2}$/;

export type InvitePreview = {
  readonly storeName: string;
  readonly role: string;
  readonly inviteeLabel: string | null;
  readonly expiresAt: string | null;
  readonly acceptable: boolean;
  readonly rejection: string | null;
  /** 점주가 확정한 입사일. 있으면 수락자는 입사일을 입력하지 않는다. */
  readonly hireDate: string | null;
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

/** 🔒 모르는 모양은 `null` — 빈 미리보기를 그리면 "매장 이름 없는 초대"가 된다. */
export function parseInvitePreview(payload: unknown): InvitePreview | null {
  const body = record(payload);
  if (!body) return null;
  const storeName = body.storeName;
  const role = body.role;
  if (typeof storeName !== 'string' || !storeName || typeof role !== 'string' || !role) {
    return null;
  }
  return {
    storeName,
    role,
    inviteeLabel: typeof body.inviteeLabel === 'string' ? body.inviteeLabel : null,
    expiresAt: typeof body.expiresAt === 'string' ? body.expiresAt : null,
    acceptable: body.acceptable === true,
    rejection: typeof body.rejection === 'string' ? body.rejection : null,
    hireDate: typeof body.hireDate === 'string' && DATE.test(body.hireDate) ? body.hireDate : null,
  };
}

/**
 * 왜 수락할 수 없는지 — **사용자가 할 일이 셋 다 다르다.**
 *
 * 🔒 하나로 접으면 셋 모두에게 틀린 안내가 된다: 만료는 재발급 요청, 취소는 문의,
 *    이미수락은 **그냥 로그인**이다.
 */
export function rejectionCopy(reason: string | null): string {
  switch (reason) {
    case 'expired':
      return '초대장이 만료되었습니다. 초대한 분께 새 링크를 요청해 주세요.';
    case 'revoked':
      return '취소된 초대장입니다. 초대한 분께 확인해 주세요.';
    case 'already_accepted':
      return '이미 수락한 초대장입니다. 로그인하면 바로 이용할 수 있습니다.';
    case 'membership_reactivation_requires_new_invitation':
      return '소속이 종료되어 이전 초대로 합류할 수 없습니다. 관리자에게 새 초대를 요청해 주세요.';
    default:
      return '지금은 이 초대를 수락할 수 없습니다.';
  }
}

export type JoinDraft = {
  readonly name: string;
  readonly birthDate: string;
  readonly hireDate: string;
  readonly consented: boolean;
};

/**
 * 합류 폼이 제출 가능한가 — 아니면 **무엇 때문인지** (결정 D-G).
 *
 * 🔒 **생년월일과 동의는 선택이 아니다.** 생년월일이 없으면 `is_minor` 가 기본 `False` 로
 *    굳어 **연소자 야간근로 금지(제70조)가 조용히 꺼진다.** 동의가 없으면 개인정보보호법
 *    D6 게이트가 서버에서 422 를 준다 — 그걸 여기서 먼저 말해 주는 편이 낫다.
 *
 * 🔒 **입사일은 미상으로 두지 않는다.** `None` 이면 LAB-01 계속근로기간 판정이 fail-closed
 *    하고, 그 직원은 연차·퇴직금 자격을 영영 못 받는다 — 오류 없이.
 */
export function joinDraftIssues(
  draft: JoinDraft,
  today: string,
  confirmedHireDate: string | null = null,
): readonly string[] {
  const issues: string[] = [];
  if (!draft.name.trim()) issues.push('이름을 입력해 주세요.');
  if (!DATE.test(draft.birthDate)) issues.push('생년월일을 입력해 주세요.');
  else if (draft.birthDate > today) issues.push('생년월일이 오늘보다 뒤입니다.');
  // 점주가 입사일을 확정한 초대에서는 수락자가 입사일을 정하지 않는다.
  if (confirmedHireDate === null) {
    if (!DATE.test(draft.hireDate)) issues.push('입사일을 입력해 주세요.');
    else if (draft.hireDate > today) issues.push('입사일이 오늘보다 뒤입니다.');
  }
  if (!draft.consented) issues.push('개인정보 수집·이용 동의가 필요합니다.');
  return issues;
}

export type JoinOutcome =
  | { readonly kind: 'joined' }
  /** 이미 다른 워크스페이스 소속 — **다른 계정으로 로그인**해야 한다. */
  | { readonly kind: 'other_tenant' }
  | { readonly kind: 'rejected'; readonly reason: string }
  | { readonly kind: 'invalid'; readonly detail: string }
  | { readonly kind: 'signed_out' }
  | { readonly kind: 'failed' };

/**
 * 수락 API가 소속 claim을 갱신했는지 판정한다.
 *
 * 🔒 필드가 없거나 응답 모양이 깨졌으면 갱신한다. 서버가 방금 provider
 * metadata를 썼는데 갱신을 생략하면, 성공 직후 tenant-scope 호출이 401이 된다.
 * 명시적으로 `false`일 때만 이미 최신 토큰이라고 간주한다.
 */
export function requiresInviteTokenRefresh(payload: unknown): boolean {
  const body = record(payload);
  return body?.requiresTokenRefresh !== false;
}

const REJECTIONS = new Set([
  'expired', 'revoked', 'already_accepted', 'membership_reactivation_requires_new_invitation',
]);

/**
 * 수락 응답 → 결과.
 *
 * 🔒 **409 가 두 가지 뜻을 갖는다.** 초대 상태 문제(만료·취소·이미수락)와 계정 상태 문제
 *    (다른 테넌트 소속)는 사용자가 할 일이 완전히 다르다 — 전자는 새 링크, 후자는 다른
 *    계정으로 로그인. `detail` 로 가른다.
 */
export function joinOutcome(status: number, payload: unknown): JoinOutcome {
  const body = record(payload);
  const detail = typeof body?.detail === 'string' ? body.detail : '';
  if (status === 200) return { kind: 'joined' };
  if (status === 401) return { kind: 'signed_out' };
  if (status === 409) {
    if (detail === 'already_in_another_tenant') return { kind: 'other_tenant' };
    if (REJECTIONS.has(detail)) return { kind: 'rejected', reason: detail };
    return { kind: 'rejected', reason: '' };
  }
  if (status === 404) return { kind: 'rejected', reason: '' };
  if (status === 422) {
    return {
      kind: 'invalid',
      detail:
        detail === 'self_consent_required'
          ? '개인정보 수집·이용 동의가 필요합니다.'
          : '입력한 내용을 다시 확인해 주세요.',
    };
  }
  return { kind: 'failed' };
}

export function joinOutcomeCopy(outcome: JoinOutcome): {
  readonly text: string;
  readonly retryable: boolean;
} {
  switch (outcome.kind) {
    case 'joined':
      // 🔒 "잠시 후" 를 쓰지 않는다 — 이 레포에서 그 표현은 **재시도 권유**의 어휘다
      //    (`error-surface` 의 `transient`). 성공 문구가 빌려 쓰면 두 신호가 섞인다.
      return { text: '합류했습니다. 내 화면으로 이동합니다.', retryable: false };
    case 'other_tenant':
      return {
        // 🔒 이 문구가 이 화면에서 가장 중요하다 — 여기 걸린 사람은 대개 초대 링크를 열기
        //    전에 그냥 로그인부터 한 사람이고, 원인을 모르면 영원히 못 들어온다.
        text:
          '이 계정은 이미 다른 워크스페이스에 소속되어 있어 합류할 수 없습니다. ' +
          '로그아웃한 뒤 초대받은 계정으로 다시 로그인해 주세요.',
        retryable: false,
      };
    case 'rejected':
      return { text: rejectionCopy(outcome.reason || null), retryable: false };
    case 'invalid':
      return { text: outcome.detail, retryable: false };
    case 'signed_out':
      return { text: '로그인이 필요합니다. 다시 로그인한 뒤 링크를 열어 주세요.', retryable: false };
    default:
      return { text: '합류하지 못했습니다. 잠시 후 다시 시도해 주세요.', retryable: true };
  }
}
