/**
 * OAuth 로그인 provider 카탈로그 (PLAN_49 M1.4 · `11` §3.3 · `31` §1).
 *
 * ## 🔒 네이버는 Supabase 네이티브가 아니다 (2026-08-16 공식 문서 확인)
 *
 * `11` §3.3 은 *"Supabase Auth + 카카오·네이버 provider 추가"* 로 적었지만, 실제로는
 * **카카오만 네이티브**다(`signInWithOAuth({ provider: 'kakao' })`). 네이버는 Supabase 의
 * **Custom OAuth/OIDC Provider** 로 따로 등록해야 붙는다 — 콘솔 설정이 다르고, 그
 * 설정을 할지 자체가 사람 판단이다.
 *
 * 그래서 버튼을 **미리 그려두지 않는다.** 콘솔에서 켜지지 않은 provider 버튼은 누르면
 * Supabase 가 거절하고, 사용자에게는 "로그인이 고장났다"로 보인다. 켜진 것만 그린다.
 *
 * ## 🔒 목록은 env 가 정하고, 모르는 이름은 버린다
 *
 * `NEXT_PUBLIC_OAUTH_PROVIDERS` 가 비면 **아무 버튼도 없다**(매직링크만 남는다). 기본값을
 * "전부 켬"으로 두면 설정 누락이 곧 깨진 버튼이 된다 — 없음을 켜짐으로 읽지 않는다.
 */

import type { Provider } from '@supabase/supabase-js';

export type ProviderId = 'kakao' | 'naver' | 'google' | 'apple';

/**
 * 🔒 **타입이 "네이티브가 아님"을 강제한다.**
 *
 * `native` 만 `supabaseProvider` 를 갖는다 — SDK 의 `Provider` 유니온에 실제로 있는
 * 값이다. `custom-oidc` 에는 그 필드가 **없으므로** `signInWithOAuth` 에 넘길 수가 없다.
 * 처음엔 `provider: id` 로 그냥 넘겼다가 `'naver' is not assignable to type 'Provider'`
 * 로 컴파일이 막혔다 — 문서 확인과 컴파일러가 같은 말을 했다.
 */
export type ProviderDefinition =
  | {
      readonly id: ProviderId;
      readonly label: string;
      readonly mechanism: 'native';
      readonly supabaseProvider: Provider;
    }
  | { readonly id: ProviderId; readonly label: string; readonly mechanism: 'custom-oidc' };

export const PROVIDER_CATALOG: readonly ProviderDefinition[] = [
  { id: 'kakao', label: '카카오로 시작하기', mechanism: 'native', supabaseProvider: 'kakao' },
  // 🔒 custom-oidc — Supabase 콘솔의 Custom OAuth/OIDC Provider 로 등록해야 동작한다.
  //    SDK 의 `Provider` 유니온에 없으므로 이 버튼 컴포넌트로는 시작할 수 없다.
  { id: 'naver', label: '네이버로 시작하기', mechanism: 'custom-oidc' },
  { id: 'google', label: 'Google로 시작하기', mechanism: 'native', supabaseProvider: 'google' },
  { id: 'apple', label: 'Apple로 시작하기', mechanism: 'native', supabaseProvider: 'apple' },
];

const BY_ID = new Map(PROVIDER_CATALOG.map((provider) => [provider.id, provider]));

/**
 * 켜진 provider만. 모르는 이름·빈 값은 조용히 버린다.
 *
 * 오타를 통과시키면 존재하지 않는 provider 로 리다이렉트하는 버튼이 생기고, 그 실패는
 * Supabase 쪽에서 나므로 우리 로그에는 안 남는다.
 */
export function enabledProviders(raw: string | undefined): readonly ProviderDefinition[] {
  if (!raw) return [];
  const seen = new Set<ProviderId>();
  const enabled: ProviderDefinition[] = [];
  for (const token of raw.split(',')) {
    const definition = BY_ID.get(token.trim().toLowerCase() as ProviderId);
    if (definition && !seen.has(definition.id)) {
      seen.add(definition.id);
      enabled.push(definition);
    }
  }
  return enabled;
}

/**
 * 버튼으로 **시작할 수 있는** provider — 네이티브만.
 *
 * 🔒 `custom-oidc` 를 env 로 켜도 버튼이 생기지 않는다. 시작 경로가 아직 없는데 버튼을
 *    그리면 누르는 순간 실패하고, 그 실패는 Supabase 쪽에서 나므로 우리 로그에 안 남는다.
 *    네이버를 열려면 콘솔 등록 + 시작 경로 구현이 **함께** 와야 한다.
 */
export function startableProviders(
  raw: string | undefined,
): readonly Extract<ProviderDefinition, { mechanism: 'native' }>[] {
  return enabledProviders(raw).filter(
    (provider): provider is Extract<ProviderDefinition, { mechanism: 'native' }> =>
      provider.mechanism === 'native',
  );
}
