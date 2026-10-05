import type { Metadata } from 'next';
import { BrandMark } from '@/components/BrandMark';
import { LoginForm } from '@/components/LoginForm';
import { OAuthButtons } from '@/components/OAuthButtons';
import { loginReasonNotice } from '@/lib/login-reason';
import { staffRequestReturnTarget } from '@/lib/staff-vacancy';

export const metadata: Metadata = { title: '로그인' };

export default async function LoginPage({
  searchParams,
}: {
  searchParams: Promise<{ reason?: string; next?: string | string[] }>;
}) {
  /*
    🔴 **왜 튕겼는지 화면에 한 줄도 없었다** (리뷰 A-23). 이유는 주소창의
       `?reason=auth_not_configured` 에만 있었고, 그 값은 사용자에게 뜻이 없는 내부
       진단 코드다 — 게다가 *"로그인이 필요하다"* 가 아니라 *"서버에 인증이 설정되지
       않았다"* 는 뜻이라 읽을 수 있었어도 틀린 안내를 읽는다.
    🔒 모르는 코드면 `null` 이다 — 없는 설명을 지어내지 않는다.
  */
  const query = await searchParams;
  const returnTarget = staffRequestReturnTarget(query.next);
  const invalidNotice = loginReasonNotice('invalid_link');
  const notice = returnTarget.kind === 'invalid' && invalidNotice
    ? { ...invalidNotice, next: '받은 요청 링크를 확인해 다시 열어 주세요.', retryable: false }
    : loginReasonNotice(query.reason);
  const returnTo = returnTarget.kind === 'valid' ? returnTarget.path : undefined;

  return (
    <main className="login-shell">
      {/* 🔒 로그인은 마크가 아니라 **락업**을 쓴다 — 서비스명과 태그라인이 함께 붙은
          유일한 자리다(`_설계브리프` §2). 최소 120px. */}
      <section className="login-story"><div className="brand"><BrandMark symbol="lockup" label="마이파이소, MY PIE, MY BUSINESS" /></div><div><p className="eyebrow">가게 운영 시스템</p>{/*
            🔴 2026-08-21 이전 문구 `가게가 돌아가는 / 다음 행동까지.` 는 조사로 끝나
               문장이 완결되지 않았다. 이후 고객사 슬로건을 차용했으나, 고객사 시연 프로젝트가
               종료되어(2026-09-14) 슬로건을 제거했다. 따라서 `layout.tsx` 의 소개 문장과 같은
               완결 문장을 쓴다.
          */}<h1>가게 운영의 다음 행동을<br />한곳에서 관리합니다.</h1><p>출퇴근, 매뉴얼, 근무표, 마진, 지원사업과 성장 업무를 한 흐름으로 연결합니다.</p></div><small>© 2026 마이파이소</small></section>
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
          {returnTarget.kind === 'invalid' ? null : (
            <>
              <OAuthButtons returnTo={returnTo} />
              <p>이미 초대받으셨나요? 이메일로 일회용 로그인 링크를 보내드릴게요.</p>
              <LoginForm returnTo={returnTo} />
              <div className="guardrail">링크는 한 번만 사용할 수 있으며 만료되면 새로 요청할 수 있습니다.</div>
            </>
          )}
        </div>
      </section>
    </main>
  );
}
