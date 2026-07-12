'use client';

import { useState, useTransition } from 'react';
import { createClient, isSupabaseConfigured } from '@/lib/supabase/client';

export function LoginForm() {
  const [email, setEmail] = useState('');
  const [message, setMessage] = useState('');
  const [pending, startTransition] = useTransition();
  function submit(event: React.FormEvent) {
    event.preventDefault();
    startTransition(async () => {
      if (!isSupabaseConfigured()) { setMessage('인증 설정이 아직 연결되지 않았습니다. 운영 관리자에게 문의해 주세요.'); return; }
      const supabase = createClient();
      const { error } = await supabase.auth.signInWithOtp({
        email,
        options: { shouldCreateUser: false, emailRedirectTo: `${window.location.origin}/auth/confirm` },
      });
      setMessage(error ? '로그인 링크를 보내지 못했습니다. 잠시 후 다시 시도해 주세요.' : '메일함에서 일회용 로그인 링크를 확인해 주세요.');
    });
  }
  return (
    <form onSubmit={submit}>
      <div className="field"><label htmlFor="email">업무 이메일</label><input id="email" type="email" required autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="name@store.co.kr" /></div>
      <button className="button primary" disabled={pending} style={{ width: '100%' }}>{pending ? '보내는 중…' : '매직링크 받기'}</button>
      {message && <div className="toast" role="status">{message}</div>}
    </form>
  );
}
