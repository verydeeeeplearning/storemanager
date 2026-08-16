import type { Metadata } from 'next';
import Link from 'next/link';
import { AppShell } from '@/components/AppShell';
import { GraceBanner } from '@/components/GraceBanner';
import { loadOnboardingStatus } from '@/lib/onboarding-server';
import { SETTINGS_ENTRIES } from '@/lib/settings-nav';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * 설정 허브 — 데모 `W-SET` (PLAN_49 M3 · `_설계브리프` §4.1 E5).
 *
 * 🔒 **막힌 항목도 자리를 지킨다.** 링크만 빼고 사유·해제조건을 그린다 — 목록에서 아예
 *    지우면 점주는 "없는 기능"으로 이해한다(`/store` 게이트 허브와 같은 규칙).
 *
 * 🔒 여기서 판정하지 않는다. 무엇이 열렸는지는 `settings-nav` 레지스트리가 소유하고,
 *    화면은 그것을 **그대로** 그린다. 링크를 손으로 적으면 레지스트리와 화면이 갈라진다.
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
      <ul className="gate-list">
        {SETTINGS_ENTRIES.map((entry) => (
          <li key={entry.id} className="gate-row" data-unlocked={entry.state.kind === 'ready'}>
            <div>
              {entry.state.kind === 'ready' ? (
                <b>
                  <Link href={entry.href}>{entry.label}</Link>
                </b>
              ) : (
                <b>{entry.label}</b>
              )}
              <span className="reg-hint">{entry.description}</span>
              {entry.state.kind === 'blocked' && (
                <>
                  <span className="reg-hint">🔒 {entry.state.reason}</span>
                  <span className="reg-hint">{entry.state.unblock}</span>
                </>
              )}
            </div>
            <span
              className={`state-badge state-badge--${entry.state.kind === 'ready' ? 'done' : 'wait'}`}
            >
              {entry.state.kind === 'ready' ? '열림' : '준비 전'}
            </span>
          </li>
        ))}
      </ul>
    </AppShell>
  );
}
