'use client';

import { useState, useTransition } from 'react';
import { createClient, isSupabaseConfigured } from '@/lib/supabase/client';
import { staffRequestAuthPath, staffRequestReturnTarget } from '@/lib/staff-vacancy';

/**
 * 🔒 **결과는 세 갈래다** — 보냈다(성공) · 못 보냈다(일시 장애) · 설정이 없다(영구 차단).
 *    셋을 한 색으로 그리면 가장 나쁜 조합이 생긴다: *설정이 없다* 가 초록으로 떠서
 *    *"메일 갔구나"* 로 읽힌다(실측 2026-08-25). 색과 `role` 을 뜻에 맞춘다.
 */
type Notice = { text: string; tone: 'done' | 'error' | 'blocked' };

export function LoginForm({ returnTo }: { returnTo?: unknown } = {}) {
  const [email, setEmail] = useState('');
  const [notice, setNotice] = useState<Notice | null>(null);
  const [pending, startTransition] = useTransition();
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
          ? { text: '로그인 링크를 보내지 못했습니다. 잠시 후 다시 시도해 주세요.', tone: 'error' }
          : { text: '메일함에서 일회용 로그인 링크를 확인해 주세요.', tone: 'done' },
      );
    });
  }
  return (
    <form onSubmit={submit}>
      <div className="field"><label htmlFor="email">업무 이메일</label><input id="email" type="email" required autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="name@store.co.kr" /></div>
      <button className="button primary" disabled={pending} style={{ width: '100%' }}>{pending ? '보내는 중…' : '매직링크 받기'}</button>
      {notice && (
        <div
          className="toast"
          data-tone={notice.tone}
          role={notice.tone === 'done' ? 'status' : 'alert'}
        >
          {notice.text}
        </div>
      )}
    </form>
  );
}
