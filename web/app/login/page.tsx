import type { Metadata } from 'next';
import { cookies } from 'next/headers';
import { BrandMark } from '@/components/BrandMark';
import { LoginForm } from '@/components/LoginForm';
import { OAuthButtons } from '@/components/OAuthButtons';
import { INVITE_COOKIE } from '@/lib/invite-flow';
import { emailRouteFirst, loginJoining, loginReasonNotice, loginRouteCopy } from '@/lib/login-reason';
import { startableProviders } from '@/lib/oauth-providers';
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
  // 🔒 초대 링크를 거쳐 온 사람에게는 콜백이 하는 일(합류)을 그대로 말한다 — 같은 쿠키, 같은 판정이다(F16, R16).
  const joining = loginJoining((await cookies()).get(INVITE_COOKIE)?.value, query.reason);
  // `OAuthButtons` 와 같은 목록이다. 버튼이 없으면 처음 가입할 길도 없다.
  const quickLogin = startableProviders(process.env.NEXT_PUBLIC_OAUTH_PROVIDERS).length > 0;
  const invalidNotice = loginReasonNotice('invalid_link');
  // ⚠️ 간편 로그인이 없으면 만료된 것은 이메일 링크다 — 합류 중의 두 길 안내는 간편 로그인이 있을 때만 맞다(R12).
  const notice = returnTarget.kind === 'invalid' && invalidNotice
    ? { ...invalidNotice, next: '받은 요청 링크를 확인해 다시 열어 주세요.', retryable: false }
    : loginReasonNotice(query.reason, joining && quickLogin);
  const returnTo = returnTarget.kind === 'valid' ? returnTarget.path : undefined;

  // 🔒 링크가 만료됐거나 더 쓸 수 없어서 온 사람에게는 링크를 다시 받을 자리를 먼저 보이고, 강조도 그쪽에 둔다(F15, R11).
  //    합류 중이면 간편 로그인이 먼저다 — 콜백도 같은 사유를 보낸다(R12).
  const emailFirst = emailRouteFirst(query.reason, joining);
  const copy = loginRouteCopy(query.reason, joining);
  const quickRoute = quickLogin ? (
    <section key="quick" className="login-route" aria-labelledby="login-quick-title">
      <h3 id="login-quick-title">{copy.quickTitle}</h3>
      {/* 합류 안내의 제한 시간은 화면에 새로 쓴 정책 값이다 — 사용자가 확인하도록 표시한다(R5). */}
      <p data-confirm={copy.quickConfirm ?? undefined}>{copy.quickIntro}</p>
      {/* 🔒 직원이 간편 로그인을 누르면 되돌릴 화면이 없다 — 버튼 바로 위에 한 문장으로 두고,
          이유는 버튼 아래 보조 글로 둔다. 버튼 앞 글이 길면 점주의 주 경로가 눌린다(F15, R6).
          합류 중이면 둘 다 그리지 않는다 — 그 사람에게는 간편 로그인이 맞는 길이다(F16). */}
      {copy.staffNote ? <p className="login-staff-note">{copy.staffNote}</p> : null}
      {/* 🔒 간편 로그인이 있으면 이 버튼이 화면의 주요 버튼이다 — 점주 대부분이 이 길로 시작한다(F15). */}
      <OAuthButtons returnTo={returnTo} primary={!emailFirst} />
      {copy.staffWhy ? <p className="login-staff-why">{copy.staffWhy}</p> : null}
    </section>
  ) : null;
  const emailRoute = (
    <section key="email" className="login-route" aria-labelledby="login-email-title">
      <h3 id="login-email-title">{copy.emailTitle}</h3>
      <p>{copy.emailIntro}</p>
      <LoginForm returnTo={returnTo} quickLogin={quickLogin} joining={joining} primary={!quickLogin || emailFirst} />
      <div className="guardrail">링크는 한 번만 사용할 수 있으며 만료되면 새로 요청할 수 있습니다.</div>
    </section>
  );
  const routes = emailFirst ? [emailRoute, quickRoute] : [quickRoute, emailRoute];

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
          {/* 🔒 제목은 과업 이름이다 — '다시 만나 반가워요'는 처음 온 점주에게 '나는 대상이
              아니다'로 읽혔다(2026-10-29 critique E01). */}
          <h2>로그인</h2>
          {notice ? (
            <p
              className={`login-reason login-reason--${notice.retryable ? 'retry' : 'blocked'}`}
              role="status"
            >
              <b>{notice.what}</b> {notice.next}
            </p>
          ) : null}
          {/* 🔒 가입 경로는 OAuth 다 — 매직링크는 `shouldCreateUser:false` 라 기존 사용자
              전용이다. 신규 가입을 매직링크로 안내하면 계정이 만들어지지 않는다.
              🔒 두 길을 이름 붙은 구역으로 나눈다 — 한 카드에 섞여 있으면 처음 온 점주는
              '초대받은' 이메일 칸만 보고 자기가 대상이 아니라고 읽었다(2026-10-29 critique E01). */}
          {returnTarget.kind === 'invalid' ? null : (
            <>
              {routes}
              {quickLogin ? null : (
                <p className="login-signup-note">
                  처음 가입은 간편 로그인으로만 할 수 있습니다. 지금은 간편 로그인이 연결되어 있지 않습니다.
                </p>
              )}
            </>
          )}
        </div>
      </section>
    </main>
  );
}
