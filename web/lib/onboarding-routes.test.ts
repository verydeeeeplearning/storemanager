import { describe, expect, it } from 'vitest';

import { billingTarget, onboardingStoresTarget } from '@/lib/onboarding-routes';

/**
 * BFF 경로 허용목록 (PLAN_49 M2).
 *
 * 🔒 사용자가 준 조각이 업스트림 경로가 되면 그 라우트는 **우리 인증을 붙여주는
 *    SSRF 창구**다. 여기서 알려진 모양만 통과한다.
 */

const STORE = '11111111-1111-4111-8111-111111111111';

describe('허용된 경로', () => {
  it('🔒 공허한 통과 방지 — 정상 경로는 실제로 해소된다', () => {
    expect(onboardingStoresTarget([])).toBe('/v1/onboarding/stores');
    expect(onboardingStoresTarget([STORE, 'map-confirm'])).toBe(
      `/v1/onboarding/stores/${STORE}/map-confirm`,
    );
  });

  it.each(['map-search', 'map-confirm', 'commit'])('%s 를 허용한다', (action) => {
    expect(onboardingStoresTarget([STORE, action])).toBe(
      `/v1/onboarding/stores/${STORE}/${action}`,
    );
  });
});

describe('거부되는 경로', () => {
  it.each([
    [[STORE, 'delete'], '허용목록 밖 동작'],
    [[STORE, 'map-confirm', 'extra'], '조각 수 초과'],
    [[STORE], '동작 없음'],
    [['not-a-uuid', 'commit'], 'UUID 아님'],
    [['..', 'commit'], '상위 경로 탈출 시도'],
    [[`${STORE}/../../v1/admin`, 'commit'], '경로 주입'],
    [[STORE, '../../../v1/tick'], '동작 자리 경로 주입'],
    [['', 'commit'], '빈 매장 id'],
  ])('%s 를 막는다 (%s)', (operation) => {
    expect(onboardingStoresTarget(operation as string[])).toBeNull();
  });

  it('🔒 해소된 경로에는 경로 탈출 문자가 남지 않는다', () => {
    const resolved = onboardingStoresTarget([STORE, 'commit']);
    expect(resolved).not.toBeNull();
    expect(resolved).not.toContain('..');
    expect(resolved!.startsWith('/v1/onboarding/stores/')).toBe(true);
  });
});

describe('결제 경로 (PLAN_49 M3)', () => {
  it('🔒 공허한 통과 방지 — 허용된 조합은 실제로 해소된다', () => {
    expect(billingTarget(['subscriptions', 'current'], 'GET')).toBe(
      '/v1/billing/subscriptions/current',
    );
    expect(billingTarget(['subscriptions'], 'POST')).toBe('/v1/billing/subscriptions');
    expect(billingTarget(['payment-methods'], 'POST')).toBe('/v1/billing/payment-methods');
  });

  it('🔒 메서드가 다르면 막는다 — 경로만 보면 쓰기가 조용히 열린다', () => {
    expect(billingTarget(['subscriptions', 'current'], 'POST')).toBeNull();
    expect(billingTarget(['subscriptions'], 'GET')).toBeNull();
    expect(billingTarget(['payment-methods'], 'GET')).toBeNull();
  });

  it.each([
    // ⚠️ 예전 예시는 `subscriptions/cancel(POST)` 였다. PLAN_54 C4 Phase 5 에서 그 경로가
    //    **정당하게 열렸으므로**, 여전히 허용목록 밖인 다른 동작으로 바꾼다 — 단언을
    //    지우면 "허용목록이 실제로 막는다" 를 재는 검사가 사라진다.
    [['subscriptions', 'refund'], 'POST'],
    [['subscriptions', 'cancel'], 'GET'],
    [['..', 'admin'], 'GET'],
    [['payment-methods', '..', 'tick'], 'POST'],
    [[], 'GET'],
    [[], 'POST'],
  ])('허용목록 밖 %s(%s) 을 막는다', (operation, method) => {
    expect(billingTarget(operation as string[], method as 'GET' | 'POST')).toBeNull();
  });
});

describe('구독 해지 경로 (PLAN_54 C4 Phase 5)', () => {
  it('해지는 POST 로만 열린다', () => {
    // 🔴 BFF 는 **허용목록**이라 백엔드에 라우트를 더해도 자동으로 열리지 않는다.
    //    이 레포가 세 번 겪은 "배선이 있다 ≠ 배선이 돈다" 의 자리다.
    expect(billingTarget(['subscriptions', 'cancel'], 'POST')).toBe(
      '/v1/billing/subscriptions/cancel',
    );
  });

  it('GET 으로는 해지되지 않는다', () => {
    // 🔒 GET 이면 남의 사이트 `<img>` 하나로 피해자의 구독이 끊긴다
    //    (`/auth/signout`·초대 시작과 같은 이유).
    expect(billingTarget(['subscriptions', 'cancel'], 'GET')).toBeNull();
  });
});
