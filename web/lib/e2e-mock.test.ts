import { describe, expect, it } from 'vitest';

import { isE2EMockEnabled, shouldServeFixture } from './e2e-mock';

const DEV = { NODE_ENV: 'development', E2E_MOCK: '1' };

describe('E2E 표면 스위치와 fixture 스위치는 다르다', () => {
  it('production 에서는 어느 쪽도 열리지 않는다', () => {
    const prod = { NODE_ENV: 'production', E2E_MOCK: '1' };

    expect(isE2EMockEnabled(prod)).toBe(false);
    expect(shouldServeFixture('onboarding:trial', prod)).toBe(false);
  });

  it('🔒 갈래를 심지 않았으면 fixture 를 내보내지 않는다 — 실 백엔드가 이긴다', () => {
    // 로컬 개발: 세션 쿠키를 받으려고 E2E_MOCK=1 을 켠 상태.
    expect(isE2EMockEnabled(DEV)).toBe(true);
    expect(shouldServeFixture(undefined, DEV)).toBe(false);
    expect(shouldServeFixture('', DEV)).toBe(false);
    expect(shouldServeFixture(null, DEV)).toBe(false);
  });

  it('갈래를 심으면 fixture 를 내보낸다 — E2E 결정성은 그대로다', () => {
    expect(shouldServeFixture('onboarding:trial', DEV)).toBe(true);
    expect(shouldServeFixture('briefing:urgent-incident', DEV)).toBe(true);
  });

  it('🔒 실 백엔드가 붙어 있으면 갈래가 있어도 fixture 를 안 낸다 (PLAN_53 Phase 3)', () => {
    // 🔴 F3: 갈래 쿠키가 살아 있는 채로 실 백엔드를 붙이면 **한 화면 안에서 신원이
    //    갈렸다.** `loadOnboardingStatus` 는 fixture 매장(1111…)을 주고,
    //    `MemberInvites` 의 `/api/invitations` 는 그 id 로 실 백엔드를 쳐서 403 을 받았다.
    //    화면에는 "이 매장의 초대를 볼 권한이 없습니다" 가 떴다 — 인가 결함과 구별되지 않는다.
    //    게다가 fixture 매장 이름도 시드 매장 이름도 "성수점" 이라 눈으로는 아무 이상이 없었다.
    //
    // 🔒 그래서 **상류가 붙어 있으면 fixture 를 아예 안 낸다.** 섞이는 상태를 보고하는
    //    대신 발생 자체를 막는다. 이 규칙은 새 것이 아니다 — `onboarding/stores` 라우트가
    //    이미 `&& !process.env.STOREOS_API_URL` 로 혼자 하고 있었다. 한 곳에만 있던 것을 넓힌다.
    const withUpstream = { ...DEV, STOREOS_API_URL: 'http://127.0.0.1:8080' };

    expect(shouldServeFixture('onboarding:trial', withUpstream)).toBe(false);
    expect(shouldServeFixture('briefing:urgent-incident', withUpstream)).toBe(false);
    // 빈 문자열은 "미설정" 이다 — 상류가 없으면 fixture 가 다시 이긴다(E2E 의 정상 상태).
    expect(shouldServeFixture('onboarding:trial', { ...DEV, STOREOS_API_URL: '' })).toBe(true);
  });

  it('🔒 갈래만으로는 안 된다 — E2E_MOCK 이 꺼져 있으면 무시한다', () => {
    // 쿠키는 사용자가 만들 수 있다. 스위치가 꺼진 서버에서 쿠키 하나로 fixture 가
    // 열리면, 그건 그냥 아무나 켤 수 있는 스위치다.
    const off = { NODE_ENV: 'development', E2E_MOCK: undefined };

    expect(shouldServeFixture('onboarding:trial', off)).toBe(false);
  });
});
