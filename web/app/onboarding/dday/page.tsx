import type { Metadata } from 'next';
import Link from 'next/link';
import { AppShell } from '@/components/AppShell';
import { BackLink } from '@/components/BackLink';
import { loadShellIdentity } from '@/lib/shell-identity';
import { formatDday, graceState } from '@/lib/onboarding-status';
import { loadOnboardingStatus } from '@/lib/onboarding-server';

/**
 * D-day 도달 안내 (PLAN_49 M1.3 · `31` §1 · `42` §4 · [D1]·[P3]).
 *
 * 🔒 **잠금이지 삭제가 아니다** [P3]. rev2 의 보수적 처리를 [D10] 이 그대로 승계했다 —
 *    *"확정 전 자동 삭제·이전 금지, `PAYMENT_REQUIRED` 유지."* 문구가 삭제를 암시하면
 *    사실이 아닌 압박이 된다.
 *
 * 🔒 **마스코트는 `I2-sideeye-shrug`** — `_설계브리프` §2 가 이 자리에 지정한 에셋이다.
 *    "예상된 상황 안내"이지 실패가 아니다. 규칙 3(실패·오류 화면에 표정 금지)에 걸리지
 *    않는 이유가 그것이다.
 */

export const metadata: Metadata = { title: '체험 기간 종료' };

export default async function DdayPage() {
  const [status, identity] = await Promise.all([loadOnboardingStatus(), loadShellIdentity()]);
  const locked = status !== null && graceState(status) === 'PAYMENT_REQUIRED';

  return (
    <AppShell active="onboarding" title="체험 기간 안내" identity={identity}>
    <BackLink href="/onboarding" label="등록 진행" />
    <section className="intro">
      <header className="intro-head">
        <h2>{locked ? '체험 기간이 끝났어요' : '체험 기간 안내'}</h2>
        <p>
          {status
            ? `유예 종료일은 ${formatDday(status.ddayAt)}입니다.`
            : '현재 상태를 불러오지 못했습니다. 잠시 후 다시 확인해 주세요.'}
        </p>
      </header>

      <section className="intro-disclaimer" aria-labelledby="dday-keep-title">
        <h2 id="dday-keep-title">기록은 그대로 있습니다</h2>
        <p>
          체험 중 기록한 매장·근무·체크리스트 내용은 <b>그대로 보관</b>됩니다. 결제를 등록하면
          잠긴 기능이 다시 열리고, 이어서 쓰던 곳에서 계속할 수 있습니다.
        </p>
      </section>

      <nav className="intro-branch" aria-label="다음 단계">
        <Link className="intro-cta intro-cta--primary" href="/onboarding">
          결제 등록하기
        </Link>
        <Link className="intro-cta" href="/today">
          나중에 하기
        </Link>
      </nav>
    </section>
    </AppShell>
  );
}
