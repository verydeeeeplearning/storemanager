import { describe, expect, it } from 'vitest';

import { parseLiveFeature } from './live-feature-types';

/**
 * 온보딩 상태 파서 (PLAN_47 2.2 · 백엔드 `/v1/onboarding/status`).
 *
 * 🔒 이 파일이 지키는 것
 *
 * - **결제 필요를 숨기지 않는다.** 필드가 하나라도 빠지면 부분 렌더링 대신 `null` 을
 *   돌려 정적 정의로 떨어진다 — 반쯤 그린 화면이 "진행 중"처럼 보이면 점주는 잠금을
 *   모른 채 D-day 를 넘긴다.
 * - **D-day 를 여기서 계산하지 않는다.** 서버가 준 절대시각을 그대로 보여준다
 *   (`23` §2.1 "클라이언트 계산 금지") — 브라우저가 세면 기기 시계로 유예가 늘어난다.
 * - **매장 0건이 오류가 아니다.** 이 화면의 대상이 바로 그 사용자다.
 */

const base = {
  workspaceState: 'WORKSPACE_TRIAL',
  ddayAt: '2026-08-30T00:00:00+09:00',
  daysRemaining: 14,
  billing: { state: 'PAYMENT_PENDING', billableStores: 1 },
  stores: [
    {
      id: 'store-1',
      name: '성수점',
      address: '서울 성동구 성수동 1',
      mapState: 'MATCH_PENDING',
      onboardingState: 'STORE_DRAFT',
    },
  ],
};

function parse(payload: unknown) {
  return parseLiveFeature('store-onboarding', payload);
}

function metric(view: ReturnType<typeof parse>, label: string): string | undefined {
  return view?.metrics.find((item) => item.label === label)?.value;
}

describe('onboarding status projection', () => {
  it('shows the server-supplied deadline verbatim', () => {
    // 🔒 다시 세지 않는다 — 브라우저가 계산하면 기기 시계로 유예가 늘어난다.
    expect(metric(parse(base), 'D-day')).toBe(base.ddayAt);
    expect(metric(parse(base), '유예 남은 일수')).toBe('14');
  });

  it('warns while payment is missing', () => {
    const view = parse(base);
    expect(view?.warnings.join(' ')).toContain('결제 등록 전까지');
    expect(metric(view, '결제')).toBe('PAYMENT_PENDING');
  });

  it('drops the warning once payment is active', () => {
    // 공허한 통과 방지 — 항상 경고하는 구현도 위 테스트를 통과한다.
    const view = parse({ ...base, billing: { state: 'PAYMENT_ACTIVE', billableStores: 1 } });
    expect(view?.warnings).toEqual([]);
    expect(metric(view, '결제')).toBe('PAYMENT_ACTIVE');
  });

  it('escalates tone as the deadline approaches', () => {
    const tone = (days: number) =>
      parse({ ...base, daysRemaining: days })?.metrics.find(
        (item) => item.label === '유예 남은 일수',
      )?.tone;
    expect(tone(14)).toBe('good');
    expect(tone(3)).toBe('warn');
    expect(tone(1)).toBe('risk');
  });

  it('accepts a tenant with no stores yet', () => {
    // 🔒 이 화면의 대상이 바로 그 사용자다 — 0건을 실패로 읽으면 신규 가입자가 빈 화면을 본다.
    const view = parse({ ...base, stores: [] });
    expect(view).not.toBeNull();
    expect(view?.cards).toEqual([]);
    expect(metric(view, '등록 매장')).toBe('0');
  });

  it('lists each store with its map progress', () => {
    const view = parse(base);
    expect(view?.cards).toEqual([
      {
        id: 'store-1',
        title: '성수점',
        status: 'STORE_DRAFT',
        body: '서울 성동구 성수동 1',
        meta: '지도 MATCH_PENDING',
      },
    ]);
  });

  it('carries the workspace state through as execution status', () => {
    expect(parse(base)?.executionStatus).toBe('WORKSPACE_TRIAL');
  });

  describe('refuses to render a partial answer', () => {
    it.each([
      ['workspaceState', { ...base, workspaceState: undefined }],
      ['ddayAt', { ...base, ddayAt: undefined }],
      ['daysRemaining', { ...base, daysRemaining: 'soon' }],
      ['billing', { ...base, billing: undefined }],
      ['billing.state', { ...base, billing: { billableStores: 1 } }],
      ['stores', { ...base, stores: undefined }],
    ])('returns null when %s is missing', (_label, payload) => {
      // 반쯤 그린 화면이 "진행 중"처럼 보이면 점주는 잠금을 모른 채 D-day 를 넘긴다.
      expect(parse(payload)).toBeNull();
    });

    it('returns null when a store row is incomplete', () => {
      expect(parse({ ...base, stores: [{ id: 's', name: '성수점' }] })).toBeNull();
    });

    it('returns null for a non-object payload', () => {
      expect(parse(null)).toBeNull();
      expect(parse([])).toBeNull();
      expect(parse('ok')).toBeNull();
    });
  });

  it('is not routed through the store-scoped live surface', async () => {
    /**
     * 🔒 `LiveFeatureSurface` 는 `if (!selectedStore) return;` 라 매장이 0건이면 **아예
     * fetch 하지 않는다.** 온보딩을 거기 태우면 신규 가입자 — 정확히 이 화면의 대상 —
     * 이 영원히 빈 화면을 본다. 그래서 `isLiveSurface` 목록에 넣지 않았고, 이 테스트가
     * 그 결정을 고정한다(다음 사람이 "빠졌네" 하고 추가하는 것을 막는다).
     *
     * 🔴 **예전에는 `[surface]/page.tsx` 소스를 정규식으로 긁었다** — 그 자리에 목록이
     *    손으로 적혀 있었기 때문이다. PLAN_60 P6.2 가 목록을 `live-feature-types.ts` 의
     *    상수 하나로 옮기면서 이 센서가 그 자리에서 빨개졌고, 이제 **소스 문자열이 아니라
     *    값 자체**를 본다 — 배열을 어떻게 적든(여러 줄, 상수 참조) 판정이 흔들리지 않는다.
     */
    const { LIVE_FEATURE_FETCHABLE } = await import('@/lib/live-feature-types');
    // 공허한 통과 방지: 목록이 실제로 채워져 있는가.
    expect(LIVE_FEATURE_FETCHABLE).toContain('margin');
    expect(LIVE_FEATURE_FETCHABLE.some((key) => key.includes('onboarding'))).toBe(false);
  });
});
