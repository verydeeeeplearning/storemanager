import type { Metadata } from 'next';
import { LoginForm } from '@/components/LoginForm';

export const metadata: Metadata = { title: '로그인' };

export default function LoginPage() {
  return (
    <main className="login-shell">
      <section className="login-story"><div className="brand"><span className="brand-mark">店</span><span>내 가게 매니저</span></div><div><p className="eyebrow" style={{ color: '#bde2c8' }}>STORE OPERATING SYSTEM</p><h1>가게가 돌아가는<br />다음 행동까지.</h1><p>출퇴근, 매뉴얼, 근무표, 마진, 지원사업과 성장 업무를 한 흐름으로 연결합니다.</p></div><small>© 2026 Store OS</small></section>
      <section className="login-form-wrap"><div className="login-card"><h2>다시 만나 반가워요</h2><p>초대받은 이메일로 일회용 로그인 링크를 보내드릴게요.</p><LoginForm /><div className="guardrail">링크는 한 번만 사용할 수 있으며 만료되면 새로 요청할 수 있습니다.</div></div></section>
    </main>
  );
}
