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

  it('🔒 갈래만으로는 안 된다 — E2E_MOCK 이 꺼져 있으면 무시한다', () => {
    // 쿠키는 사용자가 만들 수 있다. 스위치가 꺼진 서버에서 쿠키 하나로 fixture 가
    // 열리면, 그건 그냥 아무나 켤 수 있는 스위치다.
    const off = { NODE_ENV: 'development', E2E_MOCK: undefined };

    expect(shouldServeFixture('onboarding:trial', off)).toBe(false);
  });
});
