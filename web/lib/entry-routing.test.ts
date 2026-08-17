import { describe, expect, it } from 'vitest';

import { entryDestination } from './entry-routing';

/**
 * 진입 분기 `B0` (`22` §2 라우팅 가드).
 *
 * 🔴 왜 생겼나 (2026-08-17): `/` 가 역할과 무관하게 `/today`(점주 셸)로 보내고 있었다.
 *    직원 표면 `/work` 을 만들었는데 **앱 코드에 그 링크가 0건**이라, 직원은 URL 을 아는
 *    사람만 자기 화면에 갈 수 있었다. 만들어 놓고 닿지 못하는 상태였다.
 */

const status = (workspaceState: string, storeCount: number) => ({
  workspaceState,
  stores: Array.from({ length: storeCount }, (_, i) => ({ id: `s${i}`, name: `매장${i}` })),
});

describe('entryDestination', () => {
  it('세션이 없으면 로그인으로 보낸다', () => {
    expect(entryDestination(null, null)).toBe('/login');
    expect(entryDestination(null, status('ONBOARDING_ACTIVE', 1))).toBe('/login');
  });

  it('🔒 직원은 온보딩 분기보다 **먼저** 자기 홈으로 간다', () => {
    // 온보딩(등록·결제)은 점주의 여정이다. 직원을 그 흐름에 태우면 자기가 할 수 없는
    // 일을 요구받는다 — 매장 등록도 결제도 직원 권한이 아니다.
    for (const state of ['WORKSPACE_TRIAL', 'PAYMENT_REQUIRED', 'ONBOARDING_ACTIVE']) {
      expect(entryDestination('staff', status(state, 0)), state).toBe('/work');
    }
    expect(entryDestination('staff', null)).toBe('/work');
  });

  it('점주 계열은 점주 홈으로 간다', () => {
    for (const role of ['owner', 'hq_admin', 'store_manager']) {
      expect(entryDestination(role, status('ONBOARDING_ACTIVE', 1)), role).toBe('/today');
    }
  });

  it('결제가 필요하면 D-day 화면으로 보낸다', () => {
    expect(entryDestination('owner', status('PAYMENT_REQUIRED', 1))).toBe('/onboarding/dday');
  });

  it('매장이 하나도 없는 체험 사용자는 기능 소개로 보낸다', () => {
    expect(entryDestination('owner', status('WORKSPACE_TRIAL', 0))).toBe('/onboarding/intro');
    // 매장이 생기면 더 이상 신규가 아니다.
    expect(entryDestination('owner', status('WORKSPACE_TRIAL', 1))).toBe('/today');
  });

  it('🔒 온보딩 상태를 **모르면** 신규로 취급하지 않는다', () => {
    // `loadOnboardingStatus()` 는 "신규"와 "못 읽음"을 **둘 다 null** 로 준다.
    // null 을 신규로 읽으면 API 가 한 번 삐끗할 때 기존 점주가 기능 소개 화면으로 떨어진다.
    // 역할 홈은 안전하다 — 그 화면들이 스스로 3상태로 로드하고, 실제 게이트는 서버가 잡는다.
    expect(entryDestination('owner', null)).toBe('/today');
  });

  it('🔒 역할을 모르면 홈으로 보내지 않는다', () => {
    // 모름을 점주로 접으면 권한 없는 사용자가 점주 셸을 본다(데이터는 백엔드가 막지만,
    // 화면이 열린다는 것 자체가 잘못된 신호다).
    expect(entryDestination('', status('ONBOARDING_ACTIVE', 1))).toBe('/login');
    expect(entryDestination('알 수 없는 역할', status('ONBOARDING_ACTIVE', 1))).toBe('/login');
  });

  it('목적지는 전부 실재하는 라우트다', () => {
    // 공허한 통과 방지 — 오타 난 경로를 반환해도 위 단언들은 통과한다.
    const destinations = new Set([
      entryDestination(null, null),
      entryDestination('staff', null),
      entryDestination('owner', null),
      entryDestination('owner', status('PAYMENT_REQUIRED', 1)),
      entryDestination('owner', status('WORKSPACE_TRIAL', 0)),
    ]);
    expect([...destinations].sort()).toEqual(
      ['/login', '/onboarding/dday', '/onboarding/intro', '/today', '/work'].sort(),
    );
  });
});
