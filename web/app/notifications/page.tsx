import type { Metadata } from 'next';
import Link from 'next/link';
import { AppShell } from '@/components/AppShell';
import { DeadlineNoticeList } from '@/components/DeadlineNoticeList';
import { GraceBanner } from '@/components/GraceBanner';
import { InboxInfoPanel } from '@/components/InboxInfoPanel';
import { InboxItemCard } from '@/components/InboxItemCard';
import { briefingScope } from '@/lib/briefing-scope';
import { loadTodayBriefing } from '@/lib/manager-server';
import { dueSoonCount, inboxItemView } from '@/lib/inbox-item';
import { inboxInfo, inboxSections } from '@/lib/notification-inbox';
import { loadOnboardingStatus } from '@/lib/onboarding-server';
import { loadShellIdentity } from '@/lib/shell-identity';
import { getVerifiedIdentity } from '@/lib/auth';
import { canReadDistributionOverview, canReadDistributions } from '@/lib/operation-distributions';

/**
 * 알림함 — 4분류 (PLAN_49 M4 · `42` §5 · 데모 `W-NOTIF`).
 *
 * 🔒 **브리핑과 같은 원천을 쓴다.** 별도 알림 저장소를 만들면 같은 사건이 브리핑에 한 번,
 *    알림함에 한 번 — 두 개의 할 일로 보인다(`42` §5 동일 사건 1카드 원칙).
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '알림함' };

const TONE: Record<string, string> = {
  urgent: 'error',
  decision: 'user',
  waiting: 'wait',
};

export default async function NotificationsPage() {
  const [shellIdentity, status, identity] = await Promise.all([loadShellIdentity(), loadOnboardingStatus(), getVerifiedIdentity()]);
  // 🔒 셸이 긴급 배너를 그리려고 읽는 것과 **같은 호출**이다 (리뷰 A-20).
  const briefing = await loadTodayBriefing();
  const sections = inboxSections(briefing);
  const info = inboxInfo(briefing);
  // 🔒 매장 수의 단일 출처. `/today` 의 `BriefingBoard` 가 부르는 것과 같은 함수다.
  const scope = briefingScope(briefing);
  /*
    🔒 **시각은 서버에서 한 번 고정한다.** 섹션마다 `new Date()` 를 부르면 같은
       화면 안에서 "임박" 의 기준이 조금씩 달라지고, 그 어긋남은 재현이 안 된다.
  */
  const now = briefing?.as_of ?? new Date().toISOString();

  return (
    <AppShell
      active="notifications"
      title="알림함"
      subtitle="긴급 · 결정 · 대기 · 정보"
      identity={shellIdentity}
      banner={<GraceBanner status={status} />}
    >
      {/*
        🔒 브리핑 조건문 **바깥**에 둔다. 안에 두면 브리핑이 한 번 실패할 때 승인함 입구까지
           같이 사라진다 — 승인 대기는 브리핑과 다른 원천이라 브리핑이 죽어도 살아 있다.
      */}
      <p className="pending-wiring-owner">
        <Link href="/notifications/approvals">승인 검토함 — 제안 채택·반려 · 실행 승인 →</Link>
      </p>
      {identity && canReadDistributions(identity.role) ? <p className="pending-wiring-owner">
        <Link href={identity.role === 'staff' ? '/work/standards' : '/notifications/standards'}>본사 기준 수신함 — 배포 내용·내 수신 확인 →</Link>
      </p> : null}
      {identity && canReadDistributionOverview(identity.role) ? <p className="pending-wiring-owner">
        <Link href="/ops/distributions">본사 배포 목록 — 매장별 수신 확인 현황 →</Link>
      </p> : null}
      {!briefing ? (
        <section className="pending-wiring" role="status">
          <p className="pending-wiring-what">알림을 불러오지 못했습니다.</p>
          <p className="pending-wiring-owner">
            정적 예시를 운영 사실처럼 표시하지 않습니다. 연결이 복구되면 다시 조회합니다.
          </p>
        </section>
      ) : (
        <div className="inbox">
          {sections.map((section) => (
            <section
              key={section.category}
              className="inbox-section"
              aria-labelledby={`inbox-${section.category}`}
            >
              <h2 id={`inbox-${section.category}`}>
                {section.label}
                <span className={`state-badge state-badge--${TONE[section.category] ?? 'sys'}`}>
                  {section.items.length}
                </span>
                {/*
                  🔴 **기한은 계약에 있었는데 화면이 못 읽었다** — `ManagerBriefingItem`
                     타입이 `due_at` 을 빼고 있었다. 그래서 *"오늘 안에 정해야 하는 일이
                     몇 건인가"* 를 이 제품이 구조적으로 말할 수 없었다.
                  🔒 **있을 때만** 단다. 0을 항상 그리면 급한 것이 없다는 사실이
                     급한 것이 있다는 신호와 같은 무게로 보인다.
                */}
                {dueSoonCount(section.items, now) > 0 ? (
                  <span className="state-badge state-badge--error">
                    기한 {dueSoonCount(section.items, now)}건
                  </span>
                ) : null}
              </h2>
              {section.items.length === 0 ? (
                <p className="reg-hint">{section.empty}</p>
              ) : (
                <ul className="inbox-cards">
                  {section.items.map((item) => (
                    <InboxItemCard key={item.id} view={inboxItemView(item, now)} />
                  ))}
                </ul>
              )}
            </section>
          ))}

          {/*
            🔒 정보는 카드로 펼치지 않는다 — 정상 운영이 개별 알림이 되면 소음이다.

            🔴 **여기가 `/today` 와 정면으로 충돌하고 있었다** (2026-08-21 실측).
               이 자리는 `normal_summary.store_count` 를 읽어 "정상 운영 매장 12곳" 이라
               말했는데, 그 필드는 *정상* 매장 수가 아니라 **접근 가능한 전체 매장 수**다.
               같은 시각 `/today` 는 "12곳 중 3곳만 확인하면 됩니다" 라고 말했다 —
               한 화면군의 두 장이 정상 매장 수를 9와 12로 다르게 셌다.

            🔒 이제 두 화면이 `briefingScope()` **하나**를 부른다. 그 함수를 흔들면
               둘이 함께 빨개진다(`InboxInfoPanel.test.tsx` · `BriefingBoard.test.tsx`).
          */}
          {/* PLAN_70 6.9 — 매니저 없이 보낸 마감 알림. Case 가 없는 읽기 전용 카드다. */}
          <DeadlineNoticeList notices={briefing.deadline_notices} />
          <InboxInfoPanel scope={scope} />
          {info.connectionWarnings.length > 0 && (
            <p className="reg-hint">연결 경고 {info.connectionWarnings.length}건</p>
          )}
        </div>
      )}
    </AppShell>
  );
}
