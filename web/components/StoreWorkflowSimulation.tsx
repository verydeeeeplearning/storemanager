'use client';

import { useEffect, useRef, useState, type FormEvent } from 'react';
import { seoulToday } from '@/lib/business-date';
import { displayDateTime } from '@/lib/display-date';
import { WORKFLOW_BLOCKS, workflowRequest, type WorkflowDecisionAnswer, type WorkflowNodeType, type WorkflowTrial } from '@/lib/store-workflow';

const DECISION: Record<WorkflowDecisionAnswer, string> = { yes: '예', no: '아니요', unavailable: '받지 못함' };

function assumed(snapshot: WorkflowTrial['input_snapshot']): string {
  const base = typeof snapshot.shortage_count === 'number' ? `가정 부족 품목 ${snapshot.shortage_count.toLocaleString('ko-KR')}개`
    : `가정 매출 ${(snapshot.sales_krw ?? 0).toLocaleString('ko-KR')}원 · 가정 직접원가 ${(snapshot.direct_cost_krw ?? 0).toLocaleString('ko-KR')}원`;
  return snapshot.decision ? `${base} · 가정 Decision 답: ${DECISION[snapshot.decision]}` : base;
}

export function StoreWorkflowSimulation({ storeId, workflowId, revision, disabled, source = 'store_margin', decides = false }: {
  storeId: string; workflowId: string; revision: number; disabled: boolean; source?: string; decides?: boolean;
}) {
  const inventory = source === 'store_inventory';
  const [trials, setTrials] = useState<WorkflowTrial[]>([]);
  const [date, setDate] = useState(seoulToday);
  const [sales, setSales] = useState('100000');
  const [cost, setCost] = useState('30000');
  const [shortage, setShortage] = useState('1');
  const [decision, setDecision] = useState<WorkflowDecisionAnswer>('yes');
  const [scenario, setScenario] = useState('complete');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [reload, setReload] = useState(0);
  const command = useRef<{ key: string; id: string } | null>(null);
  useEffect(() => {
    const abort = new AbortController();
    void workflowRequest<{ trials: WorkflowTrial[] }>(storeId, `/${workflowId}/trials`, undefined, 'GET', abort.signal)
      .then((result) => { if (!abort.signal.aborted) { setTrials(result.trials); setError(''); } })
      .catch((e: Error) => { if (!abort.signal.aborted) setError(e.message); });
    return () => abort.abort();
  }, [storeId, workflowId, revision, reload]);

  async function simulate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || disabled) return;
    if (inventory ? !(shortage.trim() !== '' && Number.isSafeInteger(Number(shortage)) && Number(shortage) >= 0 && Number(shortage) <= 2000)
      : ![sales, cost].every((value) => value.trim() !== '' && Number.isSafeInteger(Number(value)) && Number(value) >= 0 && Number(value) <= 1e12)) {
      setError(inventory ? '시험할 부족 품목 수는 0~2,000개의 정수로 입력해 주세요.' : '시험 금액은 0~1조 원의 정수로 입력해 주세요.'); return;
    }
    const amounts = inventory ? { shortage_count: Number(shortage) } : { sales_krw: Number(sales), direct_cost_krw: Number(cost) };
    const body = { draft_revision: revision, business_date: date, synthetic_inputs: { ...amounts,
      incomplete: scenario === 'incomplete', stale: scenario === 'stale', ...(decides ? { decision } : {}) } };
    const key = JSON.stringify(body);
    if (command.current?.key !== key) command.current = { key, id: crypto.randomUUID() };
    setBusy(true); setError('');
    try {
      const trial = await workflowRequest<WorkflowTrial>(storeId, `/${workflowId}/trials`, { ...body, command_id: command.current.id });
      command.current = null;
      setTrials((items) => [trial, ...items.filter((item) => item.trial_id !== trial.trial_id)]);
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  return <section className="store-workflow-review" aria-label="모의 실행" data-companion-obstacle>
    <h3>가정한 자료로 먼저 시험하기</h3>
    <p>저장한 초안 {revision}차를 {inventory ? '가정한 재고 부족 품목 수' : '가정한 매출과 원가'}로 실행합니다.{decides ? ' Decision 답도 가정한 값을 쓰고 모델을 부르지 않습니다.' : ''} 실제 매장 자료나 운영 실행 기록을 바꾸지 않습니다.</p>
    <form onSubmit={(event) => void simulate(event)}>
      <fieldset className="store-workflow-editor" disabled={disabled || busy}><legend className="sr-only">모의 실행 입력</legend>
        <div className="store-workflow-settings">
          <label>시험 영업일<input type="date" required value={date} onChange={(e) => setDate(e.target.value)} /></label>
          {inventory ? <label>가정 부족 품목 수(개)<input type="number" required min="0" max="2000" step="1" value={shortage} onChange={(e) => setShortage(e.target.value)} /></label> : <>
            <label>가정 매출(원)<input type="number" required min="0" max="1000000000000" step="1" value={sales} onChange={(e) => setSales(e.target.value)} /></label>
            <label>가정 직접원가(원)<input type="number" required min="0" max="1000000000000" step="1" value={cost} onChange={(e) => setCost(e.target.value)} /></label></>}
          {decides && <label>가정 Decision 답<select value={decision} onChange={(e) => setDecision(e.target.value as WorkflowDecisionAnswer)}>
            <option value="yes">예</option><option value="no">아니요</option><option value="unavailable">받지 못함</option></select></label>}
          <label>시험할 자료 상태<select value={scenario} onChange={(e) => setScenario(e.target.value)}>
            <option value="complete">자료가 모두 있음</option><option value="incomplete">일부 자료가 빠짐</option><option value="stale">자료가 오래됨</option>
          </select></label>
        </div>
        <button className="button secondary" type="submit">{busy ? '모의 실행 중…' : '모의 실행하기'}</button>
      </fieldset>
    </form>
    {disabled && <p>초안을 저장하고 설정을 확인하면 시험할 수 있습니다.</p>}
    {error && <p role="alert">{error}</p>}
    <div className="store-workflow-toolbar"><h4>모의 실행 기록</h4><button type="button" className="button secondary" disabled={busy} onClick={() => setReload((value) => value + 1)}>모의 기록 새로 조회</button></div>
    {!trials.length && <p>저장된 모의 실행 기록이 없습니다.</p>}
    {trials.map((trial) => <article className="store-workflow-run" key={trial.trial_id}>
      <h4>모의 결과 · {trial.revision}차 · {trial.simulation_result.simulated_verified ? '가정 자료 대조 완료' : trial.status === 'failed' ? '시험 실패' : '자료 확인 필요'}</h4>
      <p>{trial.business_date} 영업일 · {displayDateTime(trial.created_at)} 시험</p>
      <p>{assumed(trial.input_snapshot)}</p>
      {typeof trial.simulation_result.shortage?.count === 'number' && <p>재주문 시점이 된 가정 품목 {trial.simulation_result.shortage.count.toLocaleString('ko-KR')}개</p>}
      {trial.simulation_result.margin?.total_direct_cost_margin_krw != null && <p>가정 직접원가 마진 {trial.simulation_result.margin.total_direct_cost_margin_krw.toLocaleString('ko-KR')}원</p>}
      <p>{trial.simulation_result.message ?? '가정 자료로 시험한 결과이며 실제 운영 결과가 아닙니다.'}</p>
      {trial.simulation_result.reason_codes?.length ? <p>입력한 자료의 누락·확인 시점·조건을 확인해 주세요. 이 결과를 실제 운영 성과로 사용하지 않습니다.</p> : null}
      <details><summary>시험한 단계 {trial.steps.length}개</summary><ol>{trial.steps.map((step) => <li key={step.ordinal}>{WORKFLOW_BLOCKS[step.node_type as WorkflowNodeType]?.label ?? '업무 단계'}</li>)}</ol></details>
    </article>)}
  </section>;
}
