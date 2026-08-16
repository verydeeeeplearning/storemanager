import { describe, expect, it } from 'vitest';

import { decideBootstrap, FIRST_RUN_LANDING } from '@/lib/onboarding-bootstrap';
import { enabledProviders, PROVIDER_CATALOG, startableProviders } from '@/lib/oauth-providers';

/**
 * OAuth 콜백의 **판단**만 따로 잰다 (PLAN_49 M1.4 · `23` [L3]).
 *
 * 🔒 이 파일이 지키는 것
 *
 * - **토큰 갱신을 기본값으로 한다.** 필드가 없으면 갱신한다 — 불필요한 갱신은 무해하고,
 *   빠뜨린 갱신은 401 루프다(사용자에게는 "로그인 실패"로 보인다).
 * - **프로비저닝 실패로 앱에 들여보내지 않는다.** 테넌트 없는 사용자는 빈 앱이 아니라
 *   고장난 앱을 본다.
 * - **켜지지 않은 provider 버튼을 그리지 않는다.** 누르면 Supabase 가 거절하고, 그 실패는
 *   우리 로그에 남지 않는다.
 */

describe('decideBootstrap', () => {
  it('🔒 공허한 통과 방지 — 정상 응답은 실제로 성공으로 읽힌다', () => {
    const outcome = decideBootstrap(200, {
      tenantId: 'tenant-1',
      workspaceState: 'WORKSPACE_TRIAL',
      requiresTokenRefresh: true,
    });
    expect(outcome).toEqual({
      kind: 'provisioned',
      tenantId: 'tenant-1',
      requiresTokenRefresh: true,
      landing: FIRST_RUN_LANDING,
    });
  });

  it('🔒 requiresTokenRefresh 가 없으면 **갱신한다**', () => {
    const outcome = decideBootstrap(200, { tenantId: 'tenant-1' });
    expect(outcome.kind === 'provisioned' && outcome.requiresTokenRefresh).toBe(true);
  });

  it('명시적으로 false 일 때만 갱신을 건너뛴다', () => {
    const outcome = decideBootstrap(200, { tenantId: 't', requiresTokenRefresh: false });
    expect(outcome.kind === 'provisioned' && outcome.requiresTokenRefresh).toBe(false);
  });

  it.each([
    [401, 'unauthorized'],
    [403, 'unauthorized'],
    [500, 'provisioning_unavailable'],
    [503, 'provisioning_unavailable'],
    [502, 'provisioning_unavailable'],
  ])('%s 는 로그인으로 되돌린다 (%s)', (status, reason) => {
    const outcome = decideBootstrap(status, null);
    expect(outcome.kind).toBe('failed');
    expect(outcome.kind === 'failed' && outcome.reason).toBe(reason);
    expect(outcome.landing.startsWith('/login')).toBe(true);
  });

  it.each([null, undefined, 'text', 42, [], {}, { tenantId: '' }, { tenantId: 7 }])(
    '🔒 200 이어도 tenantId 가 없으면 성공이 아니다: %s',
    (body) => {
      const outcome = decideBootstrap(200, body);
      expect(outcome.kind).toBe('failed');
      expect(outcome.landing.startsWith('/login')).toBe(true);
    },
  );

  it('🔒 실패는 절대 앱 내부로 보내지 않는다', () => {
    for (const status of [401, 403, 500, 502, 503]) {
      const outcome = decideBootstrap(status, null);
      expect(outcome.landing).not.toBe(FIRST_RUN_LANDING);
      expect(outcome.landing).not.toMatch(/^\/(today|store|ops|settings|notifications)/);
    }
  });
});

describe('enabledProviders', () => {
  it('🔒 설정이 없으면 아무 버튼도 없다 — 없음을 켜짐으로 읽지 않는다', () => {
    expect(enabledProviders(undefined)).toEqual([]);
    expect(enabledProviders('')).toEqual([]);
  });

  it('켜진 것만, 선언 순서대로 준다', () => {
    expect(enabledProviders('kakao').map((p) => p.id)).toEqual(['kakao']);
    expect(enabledProviders('kakao, google').map((p) => p.id)).toEqual(['kakao', 'google']);
  });

  it('🔒 모르는 이름은 버린다 (오타가 깨진 버튼이 되지 않게)', () => {
    expect(enabledProviders('kakaoo,facebook,kakao').map((p) => p.id)).toEqual(['kakao']);
  });

  it('중복을 접는다', () => {
    expect(enabledProviders('kakao,kakao,KAKAO').map((p) => p.id)).toEqual(['kakao']);
  });

  it('🔒 네이버는 native 가 아니다 — Custom OAuth/OIDC 등록이 선행이다', () => {
    // `11` §3.3 은 "카카오·네이버 provider 추가"로 적었지만 Supabase 네이티브는 카카오뿐이다
    // (2026-08-16 공식 문서 확인 · SDK 의 `Provider` 유니온이 컴파일로도 같은 말을 한다).
    // 이 차이를 카탈로그가 들고 있어야 콘솔 작업이 빠지지 않는다.
    const naver = PROVIDER_CATALOG.find((p) => p.id === 'naver');
    const kakao = PROVIDER_CATALOG.find((p) => p.id === 'kakao');
    expect(naver?.mechanism).toBe('custom-oidc');
    expect(kakao?.mechanism).toBe('native');
  });
});

describe('startableProviders', () => {
  it('🔒 custom-oidc 는 켜도 버튼이 되지 않는다', () => {
    // 시작 경로가 없는데 버튼을 그리면 누르는 순간 Supabase 가 거절하고, 그 실패는
    // 우리 로그에 남지 않는다.
    expect(enabledProviders('naver').map((p) => p.id)).toEqual(['naver']);
    expect(startableProviders('naver')).toEqual([]);
  });

  it('네이티브는 그대로 통과한다 (공허한 통과 방지)', () => {
    const startable = startableProviders('kakao,naver,google');
    expect(startable.map((p) => p.id)).toEqual(['kakao', 'google']);
    expect(startable.map((p) => p.supabaseProvider)).toEqual(['kakao', 'google']);
  });
});
