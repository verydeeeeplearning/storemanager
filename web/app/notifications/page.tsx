import type { Metadata } from 'next';
import Link from 'next/link';
import { AppShell } from '@/components/AppShell';
import { GraceBanner } from '@/components/GraceBanner';
import { UrgentInterrupt } from '@/components/UrgentInterrupt';
import { getVerifiedIdentity } from '@/lib/auth';
import { featureLabel } from '@/lib/entitlements';
import { triage } from '@/lib/briefing-triage';
import { loadManagerBriefing } from '@/lib/manager-server';
import { inboxInfo, inboxSections } from '@/lib/notification-inbox';
import { loadOnboardingStatus } from '@/lib/onboarding-server';
import { loadShellIdentity } from '@/lib/shell-identity';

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
  const [identity, shellIdentity, status] = await Promise.all([
    getVerifiedIdentity(),
    loadShellIdentity(),
    loadOnboardingStatus(),
  ]);
  const briefing = await loadManagerBriefing(identity);
  const sections = inboxSections(briefing);
  const info = inboxInfo(briefing);

  return (
    <AppShell
      active="notifications"
      title="알림함"
      subtitle="긴급 · 결정 · 대기 · 정보"
      identity={shellIdentity}
      banner={
        <>
          <UrgentInterrupt items={triage(briefing).urgent} />
          <GraceBanner status={status} />
        </>
      }
    >
      {/*
        🔒 브리핑 조건문 **바깥**에 둔다. 안에 두면 브리핑이 한 번 실패할 때 승인함 입구까지
           같이 사라진다 — 승인 대기는 브리핑과 다른 원천이라 브리핑이 죽어도 살아 있다.
      */}
      <p className="pending-wiring-owner">
        <Link href="/notifications/approvals">승인 검토함 — 제안 채택·반려 · 실행 승인 →</Link>
      </p>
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
              </h2>
              {section.items.length === 0 ? (
                <p className="reg-hint">{section.empty}</p>
              ) : (
                <ul>
                  {section.items.map((item) => (
                    <li key={item.id}>
                      <Link href={`/cases/${item.case_id}`}>{item.title}</Link>
                      <span className="reg-hint">
                        {item.store?.name ?? '매장 미지정'} · {featureLabel(item.feature_id)}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          ))}

          {/* 🔒 정보는 카드로 펼치지 않는다 — 정상 운영이 개별 알림이 되면 소음이다. */}
          <section className="inbox-section" aria-labelledby="inbox-info">
            <h2 id="inbox-info">정보</h2>
            <p className="reg-hint">
              {info.storeCount === null || info.metricCount === null
                ? '정상 운영 요약을 확인하지 못했습니다.'
                : `정상 운영 매장 ${info.storeCount}곳 · 관측 지표 ${info.metricCount}개는 한 줄로 접었습니다.`}
            </p>
            {info.connectionWarnings.length > 0 && (
              <p className="reg-hint">연결 경고 {info.connectionWarnings.length}건</p>
            )}
          </section>
        </div>
      )}
    </AppShell>
  );
}
