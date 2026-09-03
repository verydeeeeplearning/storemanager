/**
 * 토스페이먼츠 결제창(자동결제·빌링) 연동의 **순수 부분** (B1 결정 2026-09-04).
 *
 * 흐름은 두 단계다(`docs.tosspayments.com/guides/v2/billing/integration`, 09-04 확인):
 *
 *   1. 브라우저: `TossPayments(clientKey).payment({ customerKey }).requestBillingAuth({...})`
 *      → 토스가 카드 인증을 받고 `successUrl?customerKey=…&authKey=…` 또는
 *        `failUrl?code=…&message=…` 로 되돌린다.
 *   2. 서버: `authKey` 를 빌링키로 바꾼다(`POST /v1/billing/subscriptions` → 백엔드가
 *      토스 `/v1/billing/authorizations/issue` 를 부른다).
 *
 * 🔒 **`customerKey` 는 서버가 준다** (`GET /api/billing/subscriptions/current` 의
 *    `paymentCustomerKey`). 결제창과 빌링키 발급이 같은 값을 써야 하고, 브라우저가 값을
 *    고르면 남의 테넌트 이름으로 등록하는 길이 생긴다. 되돌아온 `customerKey` 가 서버 값과
 *    다르면 `authKey` 를 보내지 않는다.
 *
 * 🔒 여기에는 DOM·SDK 호출이 없다 — 네트워크 없이 검증하는 부분만 둔다. SDK 를 여는
 *    쪽은 `components/BillingPanel.tsx`, 되돌아온 뒤 처리는 `components/TossBillingReturn.tsx`.
 */

/** 토스 결제창 SDK v2 (스크립트 태그 방식). 전역 `window.TossPayments` 를 만든다. */
export const TOSS_SDK_URL = 'https://js.tosspayments.com/v2/standard';

/** 토스가 카드 인증 뒤 되돌아오는 자리. `/settings/billing` 아래라 로그인 보호를 받는다. */
export const TOSS_RETURN_PATH = '/settings/billing/toss-return';

/**
 * 구독 플랜 참조.
 *
 * ⚠️ **요금 수치는 아직 사람 결정이다**(PLAN_60 P1.4 · B1 은 벤더만 정했다). 이 값은
 *    백엔드 `billing_subscriptions.plan_ref` 에 라벨로 저장될 뿐이고, 청구 경로는 아직
 *    코드에 없다. 요금이 정해지면 값과 화면 문구를 함께 바꾼다.
 */
export const SUBSCRIPTION_PLAN_REF = 'plan_standard';

/** 되돌아온 URL 의 해석 결과. */
export type TossReturn =
  | { readonly kind: 'success'; readonly authKey: string; readonly customerKey: string }
  | { readonly kind: 'fail'; readonly code: string; readonly message: string }
  | { readonly kind: 'invalid' };

/**
 * 토스 API 개별 연동 **클라이언트 키** 모양인가 (`test_ck_…` / `live_ck_…`).
 *
 * 🔒 시크릿 키(`sk`)·위젯 키(`gck`/`gsk`)는 여기서 거른다. 시크릿 키는 브라우저 번들에
 *    들어가면 안 되고, 위젯 키는 자동결제 결제창을 열지 못한다(토스 API 키 가이드).
 */
export function isTossClientKey(key: string): boolean {
  return /^(test|live)_ck_[A-Za-z0-9_-]{8,}$/.test(key.trim());
}

/** 토스가 붙여 주는 쿼리를 해석한다. 성공·실패·알 수 없음 셋으로만 가른다. */
export function parseTossReturn(params: URLSearchParams): TossReturn {
  const authKey = (params.get('authKey') ?? '').trim();
  const customerKey = (params.get('customerKey') ?? '').trim();
  if (authKey && customerKey) return { kind: 'success', authKey, customerKey };

  const code = (params.get('code') ?? '').trim();
  if (code) return { kind: 'fail', code, message: (params.get('message') ?? '').trim() };

  return { kind: 'invalid' };
}

/**
 * 실패 코드 → 점주가 읽을 문장.
 *
 * 🔒 토스의 `message` 를 그대로 보여 주지 않는다 — 카드 정보 조각이 섞일 수 있고, 문구의
 *    주인이 우리가 아니게 된다. 코드로 우리 문장을 고른다.
 */
export function tossFailureMessage(code: string): string {
  switch (code) {
    case 'PAY_PROCESS_CANCELED':
      return '카드 등록을 취소했습니다. 준비되면 다시 시도해 주세요.';
    case 'PAY_PROCESS_ABORTED':
      return '카드 등록이 진행되지 못했습니다. 잠시 후 다시 시도해 주세요.';
    case 'REJECT_CARD_COMPANY':
      return '카드사가 등록을 거절했습니다. 다른 카드로 다시 시도해 주세요.';
    default:
      return '카드 등록에 실패했습니다. 다시 시도해 주세요.';
  }
}

/** 결제창에 넘길 되돌아올 주소 둘. 토스는 origin 이 포함된 절대 URL 을 요구한다. */
export function tossReturnUrls(origin: string): { successUrl: string; failUrl: string } {
  const base = `${origin.replace(/\/$/, '')}${TOSS_RETURN_PATH}`;
  return { successUrl: base, failUrl: base };
}

/**
 * 되돌아온 `customerKey` 가 서버가 준 값과 같은가.
 *
 * 🔒 다르면 `authKey` 를 서버로 보내지 않는다. 서버는 자기 값으로 발급을 시도해 토스에서
 *    거절당하겠지만, 그 거절은 화면에서 *카드 문제*로 읽힌다 — 여기서 먼저 막는다.
 */
export function customerKeyMatches(returned: string, expected: string): boolean {
  const cleaned = returned.trim();
  return cleaned.length > 0 && cleaned === expected.trim();
}

// ── SDK 전역 타입 (스크립트 태그 방식) ───────────────────────────────────────

export type TossBillingAuthRequest = {
  readonly method: 'CARD';
  readonly successUrl: string;
  readonly failUrl: string;
  readonly customerEmail?: string;
  readonly customerName?: string;
};

export type TossPaymentInstance = {
  requestBillingAuth(request: TossBillingAuthRequest): Promise<void>;
};

export type TossPaymentsSdk = {
  payment(options: { customerKey: string }): TossPaymentInstance;
};

declare global {
  interface Window {
    TossPayments?: (clientKey: string) => TossPaymentsSdk;
  }
}
