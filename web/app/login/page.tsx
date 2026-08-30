import type { Metadata } from 'next';
import { BrandMark } from '@/components/BrandMark';
import { LoginForm } from '@/components/LoginForm';
import { OAuthButtons } from '@/components/OAuthButtons';
import { loginReasonNotice } from '@/lib/login-reason';

export const metadata: Metadata = { title: '로그인' };

export default async function LoginPage({
  searchParams,
}: {
  searchParams: Promise<{ reason?: string }>;
}) {
  /*
    🔴 **왜 튕겼는지 화면에 한 줄도 없었다** (리뷰 A-23). 이유는 주소창의
       `?reason=auth_not_configured` 에만 있었고, 그 값은 사용자에게 뜻이 없는 내부
       진단 코드다 — 게다가 *"로그인이 필요하다"* 가 아니라 *"서버에 인증이 설정되지
       않았다"* 는 뜻이라 읽을 수 있었어도 틀린 안내를 읽는다.
    🔒 모르는 코드면 `null` 이다 — 없는 설명을 지어내지 않는다.
  */
  const notice = loginReasonNotice((await searchParams).reason);

  return (
    <main className="login-shell">
      {/* 🔒 로그인은 마크가 아니라 **락업**을 쓴다 — 서비스명과 태그라인이 함께 붙은
          유일한 자리다(`_설계브리프` §2). 최소 120px. */}
      <section className="login-story"><div className="brand"><BrandMark symbol="lockup" label="청솔로9 — anyone | anytime | anywhere" /></div><div><p className="eyebrow">가게 운영 시스템</p>{/*
            🔴 종전 문구는 `가게가 돌아가는 / 다음 행동까지.` 였다 — 조사로 끝나
               **문장이 끊긴 채 멈춘다.** 대신 청솔로9 자신의 말을 빌린다:
               · 1행 = 공식 슬로건 한글판(`anyone | anytime | anywhere`)
               · 2행 = BI 시트의 비전 문구 *"사시사철 **한결같은** 맛과 서비스"* 를
                 12개 가맹을 보는 본사의 말로 옮긴 것
               히어로 KV 구조(로고 → 한 줄 → 슬로건)도 그대로 빌렸다.
          */}<h1>누구나, 언제나, 어디서나<br />한결같은 매장이 되도록.</h1><p>출퇴근, 매뉴얼, 근무표, 마진, 지원사업까지 — 12개 매장을 같은 기준으로 봅니다.</p></div><small>© 2026 청솔로9</small></section>
      <section className="login-form-wrap">
        <div className="login-card">
          <h2>다시 만나 반가워요</h2>
          {notice ? (
            <p
              className={`login-reason login-reason--${notice.retryable ? 'retry' : 'blocked'}`}
              role="status"
            >
              <b>{notice.what}</b> {notice.next}
            </p>
          ) : null}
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
