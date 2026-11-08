'use client';

import { useState, useTransition } from 'react';
import { magicLinkFailureText } from '@/lib/login-reason';
import { createClient, isSupabaseConfigured } from '@/lib/supabase/client';
import { staffRequestAuthPath, staffRequestReturnTarget } from '@/lib/staff-vacancy';

/**
 * 🔒 **결과는 세 갈래다** — 보냈다(성공) · 못 보냈다(일시 장애) · 설정이 없다(영구 차단).
 *    셋을 한 색으로 그리면 가장 나쁜 조합이 생긴다: *설정이 없다* 가 초록으로 떠서
 *    *"메일 갔구나"* 로 읽힌다(실측 2026-08-25). 색과 `role` 을 뜻에 맞춘다.
 */
type Notice = { text: string; tone: 'done' | 'error' | 'blocked'; sentTo?: string };

export function LoginForm({
  returnTo,
  quickLogin = false,
  joining = false,
  primary = !quickLogin,
}: { returnTo?: unknown; quickLogin?: boolean; joining?: boolean; primary?: boolean } = {}) {
  const [email, setEmail] = useState('');
  const [notice, setNotice] = useState<Notice | null>(null);
  const [pending, startTransition] = useTransition();
  const sent = notice?.tone === 'done';
  function submit(event: React.FormEvent) {
    event.preventDefault();
    startTransition(async () => {
      const returnTarget = staffRequestReturnTarget(returnTo);
      if (returnTarget.kind === 'invalid') {
        setNotice({ text: '요청 링크를 사용할 수 없습니다. 받은 요청 링크를 확인해 다시 열어 주세요.', tone: 'blocked' });
        return;
      }
      // ⚠️ 다시 눌러도 열리지 않는다 — "잠시 후 다시" 로 안내하지 않는다.
      if (!isSupabaseConfigured()) {
        setNotice({
          text: '인증 설정이 아직 연결되지 않았습니다. 운영 관리자에게 문의해 주세요.',
          tone: 'blocked',
        });
        return;
      }
      const supabase = createClient();
      const { error } = await supabase.auth.signInWithOtp({
        email,
        options: {
          shouldCreateUser: false,
          emailRedirectTo: `${window.location.origin}${staffRequestAuthPath('/auth/confirm', returnTarget)}`,
        },
      });
      setNotice(
        error
          ? { text: magicLinkFailureText(error.status, quickLogin, joining), tone: 'error' }
          : { text: '메일함에서 일회용 로그인 링크를 확인해 주세요.', tone: 'done', sentTo: email },
      );
    });
  }
  const done = notice?.tone === 'done';
  const failed = notice !== null && !done;
  return (
    <form onSubmit={submit}>
      {/* 🔒 입력칸 이름은 구역 이름과 같은 사람을 가리킨다 — 이메일 링크는 이미 가입한 계정의 길이다(R3, R10). */}
      <div className="field"><label htmlFor="email">가입한 이메일</label><input id="email" type="email" required autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="name@store.co.kr" /></div>
      {/* 간편 로그인이 있으면 대개 그쪽이 주요 버튼이다 — 링크를 다시 받으러 온 사람에게는 이 버튼이 주요 버튼이다(F15, R11). */}
      <button className={primary ? 'button primary' : 'button secondary'} disabled={pending} style={{ width: '100%' }}>
        {pending ? '보내는 중…' : sent ? '링크 다시 받기' : '로그인 링크 받기'}
      </button>
      {/* 🔒 알림 영역은 처음부터 둔다 — 나중에 생긴 영역은 읽기 프로그램이 알리지 못한다.
          전송 결과는 status, 실패는 alert 영역이고, 내용이 있을 때만 알림 모양(`toast`)을 입힌다. */}
      <div role="status" className={done ? 'toast' : undefined} data-tone={done ? notice.tone : undefined}>
        {/* 🔒 메일을 기다리는 동안 어느 주소로 보냈는지 화면에 남긴다 — 메일 앱으로 넘어가면
            사용자가 기억에 의존하게 된다. 다시 받는 조작은 기존 버튼 하나로 충분하다. */}
        {done && notice.sentTo ? (
          <>
            <b className="login-sent-to">{notice.sentTo}</b> 주소로 일회용 로그인 링크를 보냈습니다.
            메일함과 스팸함을 확인해 주세요. 주소가 틀렸다면 위에서 고친 뒤 다시 받을 수 있습니다.
          </>
        ) : done ? notice.text : null}
      </div>
      <div role="alert" className={failed ? 'toast' : undefined} data-tone={failed ? notice.tone : undefined}>
        {failed ? notice.text : null}
      </div>
    </form>
  );
}
