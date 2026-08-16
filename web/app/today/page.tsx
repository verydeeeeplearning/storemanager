import type { Metadata } from 'next';
import { AppShell } from '@/components/AppShell';
import { BriefingBoard } from '@/components/BriefingBoard';
import { GraceBanner } from '@/components/GraceBanner';
import { UrgentInterrupt } from '@/components/UrgentInterrupt';
import { autoClosedCount, triage } from '@/lib/briefing-triage';
import { getVerifiedIdentity } from '@/lib/auth';
import { loadManagerBriefing } from '@/lib/manager-server';
import { loadOnboardingStatus } from '@/lib/onboarding-server';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * 오늘 — F01 브리핑 (PLAN_49 M4 · 데모 `W-TODAY` · `42` §1.1 탭1).
 *
 * 🔒 **긴급이 배너 위에 온다.** `42` §3 — *"F09·F01 긴급 카드는 어느 화면에서든 상단
 *    배너로 침투. 탭 이동 없이 1탭 진입."* 유예 배너보다 위다: 결제 안내가 사고 알림을
 *    가리면 안 된다.
 *
 * 🔒 **자동 종결을 숨기지 않는다** (L4 투명 노출). 사람 판단 없이 끝난 일을 감추면
 *    점주는 시스템이 무엇을 했는지 모른 채 책임만 진다. 서버가 값을 안 주면 **그 사실을**
 *    적는다 — 0 으로 떨어뜨리면 "없었다"는 주장이 된다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '오늘' };

export default async function TodayPage() {
  const [identity, shellIdentity, status] = await Promise.all([
    getVerifiedIdentity(),
    loadShellIdentity(),
    loadOnboardingStatus(),
  ]);
  const briefing = await loadManagerBriefing(identity);
  const { urgent } = triage(briefing);
  const autoClosed = autoClosedCount(briefing);

  return (
    <AppShell
      active="today"
      title="오늘"
      subtitle="긴급 · 승인 대기 · 결정 카드 · 자동 종결"
      identity={shellIdentity}
      banner={
        <>
          {/* 🔒 순서가 계약이다 — 긴급이 유예 안내보다 위다. */}
          <UrgentInterrupt items={urgent} />
          <GraceBanner status={status} />
        </>
      }
    >
      <BriefingBoard briefing={briefing} />
      <section className="auto-closed" aria-labelledby="auto-closed-title">
        <h2 id="auto-closed-title">자동 종결</h2>
        <p className="reg-hint">
          {autoClosed === null
            ? '자동 종결 건수를 확인하지 못했습니다.'
            : `사람 판단 없이 시스템이 끝낸 일 ${autoClosed}건입니다. 숨기지 않고 그대로 보여드려요.`}
        </p>
      </section>
    </AppShell>
  );
}
