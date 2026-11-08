import type { Metadata } from 'next';
import Link from 'next/link';
import { AppShell } from '@/components/AppShell';
import { ManagerPanelLink } from '@/components/ManagerConversationPanel';
import { BriefingBoard } from '@/components/BriefingBoard';
import { GraceBanner } from '@/components/GraceBanner';
import { managerAvailability, showManagerEntry } from '@/lib/agent-entry-routing';
import { getVerifiedIdentity } from '@/lib/auth';
import { autoClosedCount, triage } from '@/lib/briefing-triage';
import { loadTodayBriefing, probeManagerConversations } from '@/lib/manager-server';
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
  const [shellIdentity, status, briefing, identity, managerProbe] = await Promise.all([
    loadShellIdentity(),
    loadOnboardingStatus(),
    // 🔒 셸이 긴급 배너를 그리려고 읽는 것과 **같은 호출**이다 (리뷰 A-20).
    loadTodayBriefing(),
    getVerifiedIdentity(),
    probeManagerConversations(),
  ]);
  // PLAN68 U02: 서버가 매니저 대화 열림을 확인한 점주에게만 진입 링크를 보인다.
  const managerEntry = showManagerEntry(identity?.role, managerAvailability(managerProbe));
  const autoClosed = autoClosedCount(briefing);

  return (
    <AppShell
      active="today"
      title="오늘"
      subtitle="긴급 · 승인 대기 · 결정 카드 · 자동 종결"
      identity={shellIdentity}
      banner={<GraceBanner status={status} />}
    >
      <BriefingBoard briefing={briefing} />
      {managerEntry ? (
        <p className="manager-entry">
          <ManagerPanelLink className="button" href="/manager">
            매니저에게 일 맡기기
          </ManagerPanelLink>
        </p>
      ) : null}
      <section className="auto-closed" aria-labelledby="auto-closed-title">
        <h2 id="auto-closed-title">
          자동 종결{autoClosed === null ? '' : ` ${autoClosed}건`}
        </h2>
        <p className="reg-hint">
          {autoClosed === null
            ? '자동 종결 건수를 확인하지 못했습니다.'
            : '사람 판단 없이 시스템이 끝낸 일이에요. 숨기지 않고 그대로 보여드려요.'}
        </p>
        {/*
          정본(`웹버전` W-TODAY)은 이 구획에서 **자동화 범위로 나가는 길**을 준다
          (`btn('자동화 범위 바꾸기','W-POLICY')`). 종결을 보여 주기만 하고 바꿀 길을
          안 주면 점주는 "그래서 어쩌라고"로 읽는다.
        */}
        <p className="auto-closed-act">
          <Link className="button secondary" href="/settings/policy">
            자동 처리 권한 바꾸기
          </Link>
        </p>
      </section>
    </AppShell>
  );
}
