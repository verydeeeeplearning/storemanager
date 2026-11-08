import type { Metadata } from 'next';
import Link from 'next/link';

import { AppShell } from '@/components/AppShell';
import { ManagerGoalProgressPanel } from '@/components/ManagerGoalProgressPanel';
import { displayDateTime } from '@/lib/display-date';
import { loadManagerWork, loadTodayBriefing, probeManagerConversations } from '@/lib/manager-server';
import { MANAGER_WORK_SECTIONS, managerWorkView } from '@/lib/manager-work-view';
import { loadStoreContext } from '@/lib/store-context-server';

import { managerShellGate } from '../shell-gate';

/**
 * 맡긴 일 (PLAN68 U02 · M1).
 *
 * 🔒 목표 진척 칸(PLAN_70 7.9)은 목표에 묶인 업무의 상태를 센 사실만 보여 준다. 달성은 말하지 않는다.
 *    새 라우트를 만들지 않고 이 화면에 둔 이유는 업무 목록과 같은 자리에서 업무 상세로 이동해야 하기 때문이다.
 * 업무 상세와 반복 책임은 기존 현재 상태·권한 조회를 재사용합니다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '맡긴 일' };

export default async function ManagerWorkPage() {
  const [probe, { selected }] = await Promise.all([
    probeManagerConversations(),
    loadStoreContext(),
  ]);
  const gate = await managerShellGate(probe);
  if (gate.kind === 'closed') return gate.page;
  // 판정 뒤에 조회한다. 직원이나 닫힌 사용자에게 업무 목록을 읽히지 않는다.
  const [loaded, briefing] = await Promise.all([loadManagerWork(selected?.id ?? null), loadTodayBriefing()]);
  const work = managerWorkView(loaded, briefing ? [...briefing.decision_items, ...briefing.in_progress_items] : []);
  return (
    <AppShell
      active="work"
      title="맡긴 일"
      subtitle="이번 업무의 상태를 확인해요"
      identity={{ initial: '', role: gate.role }}
      // 업무 목록 장애는 셸 안내 1곳에만 표시한다.
      degraded={gate.degraded || work.kind === 'failed'}
    >
      <ManagerGoalProgressPanel key={selected?.id ?? 'no-store'} store={selected} />
      <section className="manager-panel manager-work" aria-labelledby="manager-work-title">
        <p className="manager-work-actions">
          <Link className="button secondary" href="/manager/activity">활동 기록</Link>{' '}
          <Link className="button secondary" href="/manager/responsibilities">반복 책임</Link>
        </p>
        <h2 id="manager-work-title">
          이번 업무{selected ? '' : ' · 허용된 모든 매장'}
        </h2>
        {work.kind === 'closed' ? (
          <p className="reg-hint">{work.message}</p>
        ) : work.kind === 'failed' ? null : work.rows.length === 0 ? (
          <p className="reg-hint">아직 맡긴 업무가 없어요. 매니저 화면에서 맡길 일을 적어 주세요.</p>
        ) : (
          MANAGER_WORK_SECTIONS.map(([key, label]) => {
            const rows = work.rows.filter((row) => row.section === key);
            if (rows.length === 0) return null;
            const list = (items: typeof rows) => <ul className="manager-work-list">{items.map((row) => <li key={row.id}>
              <Link href={row.href}>{row.title}</Link>
              <div className="manager-work-meta">
                <span>{row.state}</span>
                <time dateTime={row.updatedAt}>{displayDateTime(row.updatedAt) ?? '시각 확인 불가'}</time>
              </div>
              {row.guidance && <p>필요한 판단 · {row.guidance}</p>}
              {row.dueAt && <p>기한 · {displayDateTime(row.dueAt)}</p>}
              {row.nextCheckAt && <p>등록된 다음 확인 · {displayDateTime(row.nextCheckAt)}</p>}
              {!row.guidance && !row.dueAt && !row.nextCheckAt && <p className="reg-hint">필요한 판단·기한·다음 확인은 업무 상세에서 확인해 주세요.</p>}
            </li>)}</ul>;
            return key === 'closed' ? <details key={key}><summary>{label} · {rows.length}건</summary>{list(rows)}</details>
              : <section key={key}><h3>{label} · {rows.length}건</h3>{list(rows.slice(0, 4))}
                {rows.length > 4 && <details><summary>나머지 {rows.length - 4}건 보기</summary>{list(rows.slice(4))}</details>}
              </section>;
          })
        )}
      </section>
      {/* 목표 진척은 묶인 업무의 상태를 세어 보여 준다. 판정 뒤에만 그려, 닫힌 사용자는 읽지 못한다. */}
      <section className="manager-panel" aria-labelledby="manager-watch-title">
        <h2 id="manager-watch-title">계속 살피기</h2>
        <p className="reg-hint">반복 책임의 기간·중지 상태·최근 확인은 책임 목록에서 확인해 주세요.</p>
        <Link className="button secondary" href="/manager/responsibilities">반복 책임 보기</Link>
      </section>
    </AppShell>
  );
}
