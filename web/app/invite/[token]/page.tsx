import type { Metadata } from 'next';
import Link from 'next/link';

import { InviteAccept } from '@/components/InviteAccept';
import { getUserScopeSession } from '@/lib/auth';
import { isInviteToken, rejectionCopy } from '@/lib/invite-flow';
import { loadInvitePreview } from '@/lib/invite-server';

/**
 * `F0` 직원 초대 수락·합류 (`SPEC_화면_배선` §3 F그룹 · 결정 D-D·D-G·D-H).
 *
 * ## 🔒 셸 밖에서 그린다
 *
 * 이 사람은 아직 역할이 없다. 점주 셸도 직원 셸도 맞지 않고, 둘 중 하나를 씌우면 이미
 * 들어온 것처럼 보인다 — `B1a` 동의 화면과 같은 이유의 같은 선택이다.
 *
 * ## 🔴 로그인 **전에** 갈래 쿠키를 심는다
 *
 * OAuth 콜백은 신규 로그인마다 `workspaces/provisional` 을 부른다. 초대받은 사람에게
 * 그것을 하면 자기 소유 TRIAL 테넌트가 생기고, 곧이어 수락은 `409
 * already_in_another_tenant` 로 막힌다 — 그리고 `users.tenant_id` 는 NOT NULL 단일 값이라
 * **되돌릴 수 없다.** 그래서 로그인을 시작하기 전에 쿠키를 심어 콜백이 프로비저닝을
 * 건너뛰게 한다(`lib/invite-flow.planCallback`).
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '초대 수락' };

function koreaToday(): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul' }).format(new Date());
}

export default async function InvitePage({ params }: { params: Promise<{ token: string }> }) {
  const { token: raw } = await params;
  const token = decodeURIComponent(raw);

  if (!isInviteToken(token)) {
    return (
      <main className="invite-page">
        <h1>초대 링크가 올바르지 않습니다</h1>
        <p className="reg-hint">
          링크가 잘린 것일 수 있습니다. 초대한 분께 링크를 다시 받아 주세요.
        </p>
      </main>
    );
  }

  const [load, session] = await Promise.all([loadInvitePreview(token), getUserScopeSession()]);

  if (load.kind === 'notfound') {
    return (
      <main className="invite-page">
        <h1>초대장을 찾을 수 없습니다</h1>
        {/* 🔒 "만료" 라고 단정하지 않는다 — 실제로는 오타이거나 취소일 수도 있다. */}
        <p className="reg-hint">
          링크가 올바르지 않거나 더 이상 유효하지 않습니다. 초대한 분께 새 링크를 요청해 주세요.
        </p>
      </main>
    );
  }
  if (load.kind === 'unavailable') {
    return (
      <main className="invite-page">
        <h1>초대장을 확인하지 못했습니다</h1>
        {/* 🔒 "없음"이 아니라 "못 읽음"이다 — 다시 열어 보면 될 수 있다고 말한다. */}
        <p className="reg-hint">
          잠시 후 이 링크를 다시 열어 주세요. 초대장이 사라진 것은 아닙니다.
        </p>
      </main>
    );
  }

  const { preview } = load;

  if (!preview.acceptable) {
    return (
      <main className="invite-page">
        <h1>{preview.storeName} 초대</h1>
        <p className="shell-warn">{rejectionCopy(preview.rejection)}</p>
        {preview.rejection === 'already_accepted' ? (
          <p className="reg-hint">
            <Link href="/">앱으로 이동</Link>
          </p>
        ) : null}
      </main>
    );
  }

  if (!session) {
    return (
      <main className="invite-page">
        <h1>{preview.storeName}에서 함께 일하자고 초대했습니다</h1>
        <p className="reg-hint">
          {preview.inviteeLabel ? `${preview.inviteeLabel}님, ` : ''}
          로그인하면 이어서 합류할 수 있습니다.
        </p>
        <p className="reg-hint">
          ⚠️ 이미 다른 워크스페이스를 쓰고 있는 계정으로는 합류할 수 없습니다. 초대받은
          계정으로 로그인해 주세요.
        </p>
        {/* 🔴 **갈래 쿠키는 여기서 심지 않는다.** 서버 컴포넌트 렌더에서 `cookies().set()`
            을 하면 Next 가 런타임에 거부한다 — `next build` 도 `tsc` 도 잡지 못한다.
            🔒 그리고 **POST 다**: GET 이면 남의 사이트 `<img>` 하나로 피해자 브라우저에
            공격자의 초대 토큰을 심을 수 있다(`/auth/signout` 과 같은 이유). */}
        <form className="actions" method="post" action="/api/invitations/start">
          <input type="hidden" name="token" value={token} />
          <button className="button" type="submit">
            로그인하고 합류하기
          </button>
        </form>
      </main>
    );
  }

  return (
    <main className="invite-page">
      <h1>합류 정보를 확인해 주세요</h1>
      <InviteAccept
        token={token}
        storeName={preview.storeName}
        role={preview.role}
        today={koreaToday()}
      />
    </main>
  );
}
