'use client';

import type { Provider } from '@supabase/supabase-js';
import { useState, useTransition } from 'react';
import { startableProviders } from '@/lib/oauth-providers';
import { createClient, isSupabaseConfigured } from '@/lib/supabase/client';
import { staffRequestAuthPath, staffRequestReturnTarget } from '@/lib/staff-vacancy';

/**
 * OAuth 가입·로그인 버튼 (PLAN_49 M1.4 · `31` §1 · `11` §3.3).
 *
 * 🔒 **켜진 provider만 그린다.** 콘솔에서 켜지지 않은 버튼은 누르면 Supabase 가 거절하고,
 *    사용자에게는 "로그인이 고장났다"로 보인다. 목록은 `NEXT_PUBLIC_OAUTH_PROVIDERS` 다.
 *
 * 🔒 **콜백은 `/auth/callback` 하나다.** 거기서 Provisional Workspace 생성과 토큰 갱신이
 *    일어난다(`23` [L3]) — provider 마다 다른 목적지를 주면 그 절차가 한쪽에만 붙는다.
 */

/** 🔒 결과 세 갈래 — 성공 · 일시 장애 · 영구 차단. 색과 `role` 이 뜻을 따라간다. */
type Notice = { text: string; tone: 'done' | 'error' | 'blocked' };

export function OAuthButtons({ returnTo, primary = false }: { returnTo?: unknown; primary?: boolean } = {}) {
  const [notice, setNotice] = useState<Notice | null>(null);
  const [pending, startTransition] = useTransition();
  // 클라이언트 컴포넌트라 공개 env 는 빌드 시 치환된다.
  // 🔒 `startable` — 네이티브만. 네이버(custom-oidc)는 시작 경로가 아직 없어서 버튼도 없다.
  const providers = startableProviders(process.env.NEXT_PUBLIC_OAUTH_PROVIDERS);
  // 🔒 주요 버튼은 하나다 — 카카오가 켜져 있으면 카카오, 아니면 첫 공급자(webapp-upgrade F15·R5).
  const primaryId = primary ? (providers.find((provider) => provider.id === 'kakao') ?? providers[0])?.id : undefined;

  if (providers.length === 0) return null;

  function start(provider: Provider) {
    startTransition(async () => {
      const returnTarget = staffRequestReturnTarget(returnTo);
      if (returnTarget.kind === 'invalid') {
        setNotice({ text: '요청 링크를 사용할 수 없습니다. 받은 요청 링크를 확인해 다시 열어 주세요.', tone: 'blocked' });
        return;
      }
      // ⚠️ **영구 차단이다.** 다시 눌러도 열리지 않으므로 성공색(초록)으로 그리면
      //    누른 사람이 "됐구나" 로 읽는다 — 로그인 화면에서 실제로 그랬다.
      if (!isSupabaseConfigured()) {
        setNotice({
          text: '인증 설정이 아직 연결되지 않았습니다. 운영 관리자에게 문의해 주세요.',
          tone: 'blocked',
        });
        return;
      }
      const supabase = createClient();
      const { error } = await supabase.auth.signInWithOAuth({
        provider,
        options: { redirectTo: `${window.location.origin}${staffRequestAuthPath('/auth/callback', returnTarget)}` },
      });
      if (error) {
        setNotice({ text: '로그인을 시작하지 못했습니다. 잠시 후 다시 시도해 주세요.', tone: 'error' });
      }
    });
  }

  return (
    <div className="oauth-buttons">
      {providers.map((provider) => (
        <button
          key={provider.id}
          type="button"
          className={provider.id === primaryId ? 'oauth-button oauth-button--primary' : 'oauth-button'}
          data-provider={provider.id}
          disabled={pending}
          onClick={() => start(provider.supabaseProvider)}
        >
          {provider.label}
        </button>
      ))}
      {notice && (
        <div className="toast" data-tone={notice.tone} role="alert">
          {notice.text}
        </div>
      )}
    </div>
  );
}
