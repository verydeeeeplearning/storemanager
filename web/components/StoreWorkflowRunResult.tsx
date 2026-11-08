'use client';
import Link from 'next/link';
import { displayDate, displayDateTime } from '@/lib/display-date';
import { managerReturnHref } from '@/lib/manager-return-context';
import { WORKFLOW_BLOCKS, type WorkflowNodeType, type WorkflowRun, type WorkflowRunStep, type WorkflowShortage } from '@/lib/store-workflow';

const STATUS: Record<string, string> = { queued: '실행 접수', pending: '실행 접수', running: '진행 중', completed: '실행 종료',
  succeeded: '실행 종료', withheld: '결과 확정 보류', failed: '실행 실패', cancelled: '실행 취소', waiting_for_facts: '필요한 사실 대기' };
const REASON: Record<string, string> = { stale_evidence: '원천 자료의 확인 시점이 오래되었습니다.', incomplete_evidence: '매출이나 직접원가 자료가 빠져 있습니다.',
  source_changed: '계산 후 원천 자료가 바뀌었습니다.', workflow_stopped: '업무 방식이 중지되어 실행을 끝냈습니다.',
  decision_unavailable: 'Decision 답을 받지 못했습니다.', decision_uncertain: 'Decision 답이 확실하지 않았습니다.' };
// Inventory runs miss counts or policies rather than sales and costs.
const INVENTORY_REASON: Record<string, string> = { incomplete_evidence: '재고 수량이나 재주문 기준이 빠져 계산할 수 없는 품목이 있습니다.' };
const reasonText = (code: string, inventory: boolean) => (inventory && INVENTORY_REASON[code]) || REASON[code];
// Same words as the engine's notice: when only Decision withheld the result, the data was not the problem.
const DECISION_REASONS = new Set(['decision_unavailable', 'decision_uncertain']);
const DECISION_WITHHELD = 'Decision 판단을 받지 못했거나 확실하지 않아 결과를 확정하지 않았습니다.';
const STEP_STATUS: Record<string, string> = { completed: '완료', withheld: '확정 보류' };
const STEP_BRANCH: Record<string, string> = { yes: '조건에 맞는 경로', no: '그 외 경로' };
const DECISION_STEP_BRANCH: Record<string, string> = { yes: 'Decision 예 경로', no: 'Decision 아니요 경로' };
const money = (value: number) => `${value.toLocaleString('ko-KR')}원`;
const secondsFormat = new Intl.NumberFormat('ko-KR', { maximumFractionDigits: 1 });
const seconds = (ms: number) => ms < 100 ? '0.1초 미만' : `${secondsFormat.format(ms / 1000)}초`;

/** Only steps recorded with timing are listed; older runs keep their result summary only. */
function StepTimeline({ steps, inventory }: { steps: WorkflowRunStep[]; inventory: boolean }) {
  const timed = steps.filter((step) => step.started_at && step.status);
  if (!timed.length) return null;
  return <ol className="store-workflow-timeline" aria-label="단계별 실행 기록">{timed.map((step) => <li key={step.ordinal}>
    <b>{String(step.ordinal).padStart(2, '0')} · {WORKFLOW_BLOCKS[step.node_type as WorkflowNodeType]?.label ?? '업무 단계'}</b>
    <span> · {STEP_STATUS[step.status ?? ''] ?? '상태 확인 필요'}</span>
    {step.branch && <span> · {(step.node_type === 'decide' ? DECISION_STEP_BRANCH : STEP_BRANCH)[step.branch]}</span>}
    <span> · <time dateTime={step.started_at!}>{displayDateTime(step.started_at)}</time>{typeof step.duration_ms === 'number' ? ` · ${seconds(step.duration_ms)}` : ''}</span>
    {(step.source_refs?.length ?? 0) > 0 && <span> · 원천 {step.source_refs!.length}건</span>}
    {(step.reason_codes?.length ?? 0) > 0 && <ul>{step.reason_codes!.map((reason) => <li key={reason}>{reasonText(reason, inventory) ?? '확인되지 않은 실행 사유가 있습니다.'}</li>)}</ul>}
  </li>)}</ol>;
}
const percent = new Intl.NumberFormat('ko-KR', { style: 'percent', maximumFractionDigits: 2 });

function ShortageList({ shortage }: { shortage: WorkflowShortage }) {
  const items = Array.isArray(shortage.items) ? shortage.items : [];
  return <>
    <p><b>재주문 시점이 된 재고 품목 {shortage.count}개</b></p>
    {shortage.as_of && <p>재고 현황 기준일 {displayDate(shortage.as_of) ?? '확인 필요'}에 재주문 시점이 된 품목입니다.</p>}
    {items.length > 0 && <ul>{items.map((item) => <li key={item.sku}>{`${item.sku} · 가용 ${item.available_quantity ?? '확인 필요'}${item.unit ?? ''}`
      + ` · 재주문일 ${displayDate(item.reorder_on ?? undefined) ?? '확인 필요'}`}</li>)}</ul>}
    {Number(shortage.count) > items.length && <p>나머지 {Number(shortage.count) - items.length}개 품목은 재고 화면에서 확인해 주세요.</p>}
  </>;
}

export function StoreWorkflowRunResult({ run }: { run: WorkflowRun }) {
  const result = run.result; const margin = result?.margin; const shortage = result?.shortage;
  const inventory = result?.result_kind === 'inventory_shortage';
  const sourceRefs = Array.isArray(result?.source_refs) ? result.source_refs.filter((ref) => typeof ref === 'string') : [];
  const values = inventory ? Boolean(shortage) && Number.isSafeInteger(shortage?.count) && Number(shortage?.count) >= 0
    : Boolean(margin) && [margin?.total_sales_krw, margin?.total_direct_ingredient_cost_krw, margin?.total_direct_cost_margin_krw, margin?.direct_cost_margin_rate]
      .every((value) => typeof value === 'number' && Number.isFinite(value));
  const confirmed = run.status === 'completed' && result?.status === 'completed' && result.verified === true && sourceRefs.length > 0
    && result.business_date === run.business_date && Boolean(run.business_date) && values;
  const reasons = Array.isArray(result?.reason_codes) ? result.reason_codes.filter((value) => typeof value === 'string') : [];
  return <article className="store-workflow-run">
    <div className="store-workflow-toolbar"><b>{confirmed ? '원천 자료와 결과 대조 완료' : STATUS[run.status ?? run.state ?? ''] ?? '실행 상태 확인 필요'}</b>
      {run.created_at && <time dateTime={run.created_at}>{displayDateTime(run.created_at)}</time>}</div>
    <p>{run.business_date ? `${displayDate(run.business_date, { year: 'always' }) ?? '날짜 확인 필요'} 영업일` : '영업일 확인 필요'} · {run.revision ? `실행한 업무 방식 ${run.revision}차` : '실행 버전 확인 필요'}</p>
    {run.trigger_kind === 'schedule' && <p>자동 예약 실행 · {displayDateTime(run.scheduled_for_at) ?? '예약 시각 확인 필요'}{run.coalesced_from_at && run.coalesced_from_at !== run.scheduled_for_at ? ` · ${displayDateTime(run.coalesced_from_at)}부터 밀린 예약은 이 회차로 모았습니다.` : ''}</p>}
    {confirmed && inventory && shortage ? <>
      <ShortageList shortage={shortage} />
      <p>재고 원천 {sourceRefs.length}건과 대조했습니다. 이 업무는 발주하지 않습니다. 발주는 재고 화면에서 따로 검토합니다.</p>
    </> : confirmed && margin ? <>
      <dl className="store-workflow-run-values"><div><dt>매출</dt><dd>{money(margin.total_sales_krw!)}</dd></div>
        <div><dt>직접원재료비</dt><dd>{money(margin.total_direct_ingredient_cost_krw!)}</dd></div>
        <div><dt>직접원가 마진</dt><dd>{money(margin.total_direct_cost_margin_krw!)}</dd></div>
        <div><dt>직접원가 마진율</dt><dd>{percent.format(margin.direct_cost_margin_rate!)}</dd></div></dl>
      <p>원천 {sourceRefs.length}건과 대조했습니다. 직접 원재료비만 뺀 금액입니다. 인건비·임대료 등은 포함하지 않았습니다.</p>
    </> : run.status === 'withheld' || result?.verified === false || run.status === 'completed' ? <p>{
      reasons.length > 0 && reasons.every((reason) => DECISION_REASONS.has(reason)) ? DECISION_WITHHELD
        : `확인한 자료가 충분하지 않아 ${inventory ? '결과' : '금액'}를 확정해 표시하지 않습니다.`}</p> : null}
    {reasons.length > 0 && <ul>{reasons.map((reason) => <li key={reason}>{reasonText(reason, inventory) ?? '확인되지 않은 실행 사유가 있습니다. 같은 업무의 대화에서 확인해 주세요.'}</li>)}</ul>}
    {run.steps && <StepTimeline steps={run.steps} inventory={inventory} />}
    {run.conversation_id && run.store_id && <Link href={managerReturnHref({ conversation_id: run.conversation_id, store_id: run.store_id,
      ...(run.message_id ? { message_id: run.message_id } : {}) })}>이 실행의 대화와 결과 보기</Link>}
    {run.case_id && <Link href={`/cases/${encodeURIComponent(run.case_id)}?from=manager`}>같은 업무의 결과 보기</Link>}
    <details><summary>확인 근거</summary>{sourceRefs.length > 0 && <ul>{sourceRefs.map((ref) => <li key={ref}>{ref}</li>)}</ul>}
      <p>실행 참조: {run.run_id ?? '확인 필요'}</p>{run.agent_run_id && <p>매니저 실행 참조: {run.agent_run_id}</p>}{run.trace_id && <p>추적 참조: {run.trace_id}</p>}</details>
  </article>;
}
