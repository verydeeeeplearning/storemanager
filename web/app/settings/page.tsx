import type { Metadata } from 'next';
import { BLOCKED } from '@/lib/hint-glyph';
import Link from 'next/link';
import { AppShell } from '@/components/AppShell';
import { GraceBanner } from '@/components/GraceBanner';
import { Icon } from '@/components/Icon';
import { loadOnboardingStatus } from '@/lib/onboarding-server';
import { groupedEntries } from '@/lib/settings-nav';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * 설정 허브 — 데모 `W-SET` (PLAN_49 M3 · `_설계브리프` §4.1 E5).
 *
 * 🔒 **막힌 항목도 자리를 지킨다.** 링크만 빼고 사유·해제조건을 그린다 — 목록에서 아예
 *    지우면 점주는 "없는 기능"으로 이해한다(`/store` 게이트 허브와 같은 규칙).
 *
 * 🔒 여기서 판정하지 않는다. 무엇이 열렸는지는 `settings-nav` 레지스트리가 소유하고,
 *    화면은 그것을 **그대로** 그린다. 링크를 손으로 적으면 레지스트리와 화면이 갈라진다.
 *
 * 🔴 **2026-08-26: 여덟 줄짜리 평면 목록이었다.** 전부 같은 높이·같은 색·같은 모양이라
 *    화면을 열었을 때 눈이 멈출 자리가 없었고, 본문을 전폭으로 넓히자 그 한 줄이 1204px
 *    이 되면서 오히려 더 읽기 어려워졌다. 묶음(3·2·3)과 아이콘으로 계층을 준다.
 *    🔒 **분류는 여기서 하지 않는다** — `groupedEntries()` 가 레지스트리 순서대로 준다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '설정' };

export default async function SettingsPage() {
  const [identity, status] = await Promise.all([loadShellIdentity(), loadOnboardingStatus()]);

  return (
    <AppShell
      active="settings"
      title="설정"
      subtitle="매장 · 구성원 · 동의 · 정책 · 결제"
      identity={identity}
      banner={<GraceBanner status={status} />}
    >
      {groupedEntries().map((group) => (
        <section key={group.id} className="hub-group" aria-labelledby={`settings-${group.id}`}>
          <h2 id={`settings-${group.id}`}>{group.label}</h2>
          <ul className="hub-grid">
            {group.entries.map((entry) => {
              const ready = entry.state.kind === 'ready';
              return (
                <li key={entry.id} className="hub-card" data-unlocked={ready}>
                  {/* 🔒 라벨이 옆에 있으므로 아이콘은 장식이다 — 스크린리더가 두 번 읽지 않는다. */}
                  <span className="hub-card-icon">
                    <Icon name={entry.icon} size={20} />
                  </span>
                  <b>{ready ? <Link href={entry.href}>{entry.label}</Link> : entry.label}</b>
                  <span
                    className={`state-badge state-badge--${ready ? 'done' : 'wait'}`}
                  >
                    {ready ? '열림' : '준비 전'}
                  </span>
                  <p className="hub-card-desc">{entry.description}</p>
                  {entry.state.kind === 'blocked' && (
                    <p className="hub-card-lock">
                      {BLOCKED} {entry.state.reason} — {entry.state.unblock}
                    </p>
                  )}
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </AppShell>
  );
}
