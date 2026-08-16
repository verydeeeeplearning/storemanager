import type { Metadata } from 'next';
import { BrandMark } from '@/components/BrandMark';
import { LoginForm } from '@/components/LoginForm';
import { OAuthButtons } from '@/components/OAuthButtons';

export const metadata: Metadata = { title: '로그인' };

export default function LoginPage() {
  return (
    <main className="login-shell">
      {/* 🔒 로그인은 마크가 아니라 **락업**을 쓴다 — 서비스명과 태그라인이 함께 붙은
          유일한 자리다(`_설계브리프` §2). 최소 120px. */}
      <section className="login-story"><div className="brand"><BrandMark symbol="lockup" label="마이파이소 — MY PIE, MY BUSINESS" /></div><div><p className="eyebrow" style={{ color: '#bde2c8' }}>STORE OPERATING SYSTEM</p><h1>가게가 돌아가는<br />다음 행동까지.</h1><p>출퇴근, 매뉴얼, 근무표, 마진, 지원사업과 성장 업무를 한 흐름으로 연결합니다.</p></div><small>© 2026 마이파이소</small></section>
      <section className="login-form-wrap">
        <div className="login-card">
          <h2>다시 만나 반가워요</h2>
          {/* 🔒 가입 경로는 OAuth 다 — 매직링크는 `shouldCreateUser:false` 라 기존 사용자
              전용이다. 신규 가입을 매직링크로 안내하면 계정이 만들어지지 않는다. */}
          <OAuthButtons />
          <p>이미 초대받으셨나요? 이메일로 일회용 로그인 링크를 보내드릴게요.</p>
          <LoginForm />
          <div className="guardrail">링크는 한 번만 사용할 수 있으며 만료되면 새로 요청할 수 있습니다.</div>
        </div>
      </section>
    </main>
  );
}
