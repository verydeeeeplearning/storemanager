'use client';

import Link from 'next/link';
import { useCallback, useEffect, useRef, useState } from 'react';
import { displayDateTime } from '@/lib/display-date';
import {
  parseGoalProgress,
  type GoalDerivedRow,
  type GoalItemRow,
  type GoalOutcomeRow,
  type GoalRow,
} from '@/lib/manager-goal-progress';

async function readGoals(storeId: string) {
  const query = new URLSearchParams({ store_id: storeId, limit: '20' });
  try {
    const response = await fetch(`/api/manager/goals?${query}`, { cache: 'no-store' });
    return { ok: response.ok, status: response.status, payload: await response.json().catch(() => null) };
  } catch {
    return { ok: false, status: 0, payload: null };
  }
}

function ItemLine({ item }: { item: GoalItemRow }) {
  return (
    <li data-state={item.state}>
      <Link href={item.href}>{item.summary ?? '업무 보기'}</Link>
      <span className="reg-hint">
        {item.kindLabel} · {item.stateLabel} · {displayDateTime(item.updatedAt) ?? '시각 확인 불가'}
      </span>
      {item.resultLabel ? <span className="reg-hint">{item.resultLabel}</span> : null}
      {item.confirmationLabel ? <span className="reg-hint">{item.confirmationLabel}</span> : null}
      {item.roundsLabel ? <span className="reg-hint">{item.roundsLabel}</span> : null}
    </li>
  );
}

function OutcomeBlock({ outcome }: { outcome: GoalOutcomeRow }) {
  return (
    <div data-outcome-verdict={outcome.verdict ?? 'none'}>
      <h4>목표 기준</h4>
      <p>{outcome.statement}</p>
      <p className="reg-hint">{outcome.versionLabel} · {outcome.windowLabel}</p>
      <ul className="manager-work-list">
        {outcome.metrics.map((metric) => (
          <li key={metric.key}>
            <span>{metric.label}</span>
            <span className="reg-hint">
              {metric.roleLabel} · {metric.directionLabel} · 기준값 {metric.reference}
            </span>
            <span className="reg-hint">{metric.definition}</span>
          </li>
        ))}
      </ul>
      <p>{outcome.verdictLabel}</p>
      {outcome.verdictDetail ? <p className="reg-hint">{outcome.verdictDetail}</p> : null}
      {outcome.verdictAt ? (
        <p className="reg-hint">{displayDateTime(outcome.verdictAt) ?? '시각 확인 불가'}에 판정했어요.</p>
      ) : null}
      {outcome.staleNote ? <p className="reg-hint">{outcome.staleNote}</p> : null}
      <p className="reg-hint">{outcome.note}</p>
    </div>
  );
}

function DerivedLine({ work }: { work: GoalDerivedRow }) {
  return (
    <li data-state={work.state}>
      <Link href={work.href}>{work.summary}</Link>
      <span className="reg-hint">
        {work.featureLabel} · {work.stateLabel} · {work.planLabel} · {displayDateTime(work.updatedAt) ?? '시각 확인 불가'}
      </span>
    </li>
  );
}

function GoalCard({ goal }: { goal: GoalRow }) {
  return (
    <section className="manager-panel" aria-label={goal.heading} data-own={goal.own ? 'true' : 'false'}>
      <h3>{goal.heading}</h3>
      {goal.outcome ? <OutcomeBlock outcome={goal.outcome} /> : null}
      <p>{goal.progressLabel}</p>
      {goal.breakdown.length ? <p className="reg-hint">{goal.breakdown.join(' · ')}</p> : null}
      {goal.unmatchedLabel ? <p className="reg-hint">{goal.unmatchedLabel}</p> : null}
      <p className="reg-hint">{goal.disclaimer}</p>
      {goal.openItems.length ? (
        <>
          <h4>남은 일</h4>
          <ul className="manager-work-list">{goal.openItems.map((item) => <ItemLine key={item.key} item={item} />)}</ul>
        </>
      ) : <p className="reg-hint">남은 일이 없어요.</p>}
      {goal.closedItems.length ? (
        <details>
          <summary>끝난 일 {goal.closedItems.length}개</summary>
          <ul className="manager-work-list">{goal.closedItems.map((item) => <ItemLine key={item.key} item={item} />)}</ul>
        </details>
      ) : null}
      {goal.derived.length ? (
        <details>
          <summary>
            매니저가 이 목표를 위해 연 업무 {goal.derived.length}개{goal.planLabel ? ` · ${goal.planLabel}` : ''}
          </summary>
          <ul className="manager-work-list">{goal.derived.map((work) => <DerivedLine key={work.key} work={work} />)}</ul>
        </details>
      ) : null}
    </section>
  );
}

export function ManagerGoalProgressPanel({ store }: { store: { id: string; name: string } | null }) {
  const [goals, setGoals] = useState<GoalRow[]>([]);
  const [busy, setBusy] = useState(store !== null);
  const [error, setError] = useState<string | null>(null);
  const requestId = useRef(0);
  const storeId = store?.id ?? null;
  const apply = useCallback((result: Awaited<ReturnType<typeof readGoals>>, current: number) => {
    if (current !== requestId.current || !storeId) return;
    const parsed = result.ok ? parseGoalProgress(result.payload, storeId) : null;
    if (!parsed) {
      // 오래된 목표를 남기지 않는다. 권한이 바뀐 뒤에도 이전 화면이 보이면 안 된다.
      setGoals([]);
      setError('목표 진척을 불러오지 못했어요. 다시 확인해 주세요.');
    } else {
      setGoals(parsed.goals);
    }
    setBusy(false);
  }, [storeId]);
  async function reload() {
    if (!storeId) return;
    const current = ++requestId.current;
    setBusy(true); setError(null);
    apply(await readGoals(storeId), current);
  }
  useEffect(() => {
    if (!storeId) return undefined;
    const current = ++requestId.current;
    void readGoals(storeId).then((result) => apply(result, current));
    return () => { requestId.current += 1; };
  }, [storeId, apply]);
  if (!store) return <p className="reg-hint">목표 진척을 볼 매장을 선택해 주세요.</p>;
  const empty = !busy && !error && goals.length === 0;
  return (
    <section className="manager-panel manager-goals" data-empty={empty} aria-labelledby="manager-goal-title">
      <div className="manager-goals-heading">
      <h2 id="manager-goal-title">{empty ? '목표로 묶은 일' : `${store.name} 목표 진척`}</h2>
      <button className="button secondary" type="button" aria-label="목표 진척 다시 확인하기" disabled={busy} onClick={() => { void reload(); }}>
        {empty ? '다시 확인' : '목표 진척 다시 확인하기'}
      </button>
      </div>
      {!empty && <p className="reg-hint">목표로 묶어 맡긴 업무가 지금 어떤 상태인지 세어 보여 줘요.</p>}
      {error ? <p role="alert">{error}</p> : null}
      {busy ? <p role="status" aria-busy="true">목표 진척을 불러오고 있어요.</p> : null}
      {empty ? <p className="reg-hint">아직 목표로 묶어 맡긴 일이 없어요.</p> : null}
      {goals.map((goal) => <GoalCard key={goal.key} goal={goal} />)}
    </section>
  );
}
