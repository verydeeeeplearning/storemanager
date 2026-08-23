import type { Metadata } from 'next';
import Link from 'next/link';
import { AppShell } from '@/components/AppShell';
import { GraceBanner } from '@/components/GraceBanner';
import { UrgentInterrupt } from '@/components/UrgentInterrupt';
import { getVerifiedIdentity } from '@/lib/auth';
import { triage } from '@/lib/briefing-triage';
import { loadManagerBriefing } from '@/lib/manager-server';
import { loadOnboardingStatus } from '@/lib/onboarding-server';
import { groupByArea } from '@/lib/ops-areas';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * 운영 — F02 체크리스트 · F03 근무표 · F04 근태 (PLAN_49 M4 · `42` §1.1 탭2 · 데모 `W-OPS`).
 *
 * 🔒 **승인 경계를 매 영역에 적는다** (`_설계브리프` §6-3). 근무표 확정·결근 확정 같은
 *    일이 "자동 실행됨"으로 보이면 점주는 자기가 결정한 적 없는 일을 자기가 한 것으로
 *    믿는다.
 *
 * 🔒 **지표를 지어내지 않는다.** 영역별 숫자는 브리핑이 준 항목 수뿐이다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '운영' };

export default async function OpsPage() {
  const [identity, shellIdentity, status] = await Promise.all([
    getVerifiedIdentity(),
    loadShellIdentity(),
    loadOnboardingStatus(),
  ]);
  const briefing = await loadManagerBriefing(identity);
  const groups = groupByArea(briefing);

  return (
    <AppShell
      active="ops"
      title="운영"
      subtitle="체크리스트 · 근무표 · 근태"
      identity={shellIdentity}
      banner={
        <>
          <UrgentInterrupt items={triage(briefing).urgent} />
          <GraceBanner status={status} />
        </>
      }
    >
      <div className="ops-areas">
        {groups.map(({ area, items }) => (
          <section key={area.id} className="ops-area" aria-labelledby={`ops-${area.id}`}>
            <header>
              <h2 id={`ops-${area.id}`}>{area.label}</h2>
              {/*
                🔴 여기엔 `{area.id}` 가 배지로 걸려 있었다 — 화면에 **`F02`** 가 그대로
                   떴다. 내부 feature id 는 `key`·`aria-labelledby` 로 쓰라고 있는 것이지
                   사용자에게 보일 값이 아니다. 대신 이 영역에 지금 몇 건이 있는지를
                   말한다(브리핑이 준 수 그대로 — 지어내지 않는다).
              */}
              {items.length > 0 && (
                <span className="state-badge state-badge--sys">{items.length}건</span>
              )}
            </header>

            {/* 🔒 승인 경계 — 이 영역에서 사람 승인 없이 일어나지 않는 일. */}
            <p className="ops-boundary">🔒 {area.approvalBoundary}</p>

            {briefing === null ? (
              <p className="reg-hint">운영 자료를 불러오지 못했습니다.</p>
            ) : items.length === 0 ? (
              <p className="reg-hint">지금 확인할 일이 없습니다.</p>
            ) : (
              <ul>
                {items.map((item) => (
                  <li key={item.id}>
                    <Link href={`/cases/${item.case_id}`}>{item.title}</Link>
                    <span className="reg-hint">
                      {item.store?.name ?? '매장 미지정'} · {item.user_attention}
                    </span>
                  </li>
                ))}
              </ul>
            )}

            <Link className="ops-more" href={area.href}>
              심화 화면 열기
            </Link>
            {/* 🔴 C5 Phase 6 — **행동** 화면으로 들어가는 문. 조회 링크 하나만 있던 동안
                업무 지시 화면은 주소를 직접 쳐야만 도달할 수 있었다. */}
            {area.actions?.map((action) => (
              <Link className="ops-more" href={action.href} key={action.href}>
                {action.label}
              </Link>
            ))}
          </section>
        ))}
      </div>
    </AppShell>
  );
}
