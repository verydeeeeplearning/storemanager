import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { StoreWorkflowRunResult } from './StoreWorkflowRunResult';
import type { WorkflowRun, WorkflowRunStep } from '@/lib/store-workflow';
const run: WorkflowRun = { run_id: 'run', store_id: 'store', workflow_id: 'workflow', revision: 3, status: 'completed', business_date: '2026-10-25',
  conversation_id: 'conversation', message_id: 'message', agent_run_id: 'agent-run', result: { status: 'completed', verified: true,
    business_date: '2026-10-25', source_refs: ['margin-source:1'], reason_codes: [], margin: { total_sales_krw: 100000,
      total_direct_ingredient_cost_krw: 30000, total_direct_cost_margin_krw: 70000, direct_cost_margin_rate: 0.7 } } };
describe('actual workflow result projection', () => {
  it('shows the verified amounts, direct-cost boundary, executed revision and same conversation', () => {
    render(<StoreWorkflowRunResult run={run} />);
    expect(screen.getByText('70,000원')).toBeTruthy(); expect(screen.getByText('70%')).toBeTruthy();
    expect(screen.getByText(/실행한 업무 방식 3차/)).toBeTruthy(); expect(screen.getByText(/인건비·임대료 등은 포함하지 않았습니다/)).toBeTruthy();
    expect(screen.getByRole('link', { name: '이 실행의 대화와 결과 보기' }).getAttribute('href')).toContain('conversation_id=conversation');
    expect(screen.getByRole('link', { name: '이 실행의 대화와 결과 보기' }).getAttribute('href')).toContain('message_id=message');
  });
  it('withholds stale or incomplete amounts and explains the actual reason', () => {
    render(<StoreWorkflowRunResult run={{ ...run, status: 'withheld', result: { ...run.result, status: 'withheld', verified: false,
      margin: null, reason_codes: ['stale_evidence', 'incomplete_evidence'] } }} />);
    expect(screen.getByText('결과 확정 보류')).toBeTruthy(); expect(screen.getByText('원천 자료의 확인 시점이 오래되었습니다.')).toBeTruthy();
    expect(screen.queryByText('0원')).toBeNull(); expect(screen.queryByText('70,000원')).toBeNull();
  });
  it('refuses a claimed completed result with a missing amount or a different business date', () => {
    const view = render(<StoreWorkflowRunResult run={{ ...run, result: { ...run.result, margin: { total_sales_krw: 100000 } } }} />);
    expect(screen.queryByText('원천 자료와 결과 대조 완료')).toBeNull(); expect(screen.queryByText('0원')).toBeNull();
    view.rerender(<StoreWorkflowRunResult run={{ ...run, business_date: '2026-10-24' }} />);
    expect(screen.queryByText('70,000원')).toBeNull();
  });
  it('lists every recorded step in time order with its status, reasons and sources', () => {
    const steps: WorkflowRunStep[] = [
      { node_id: 'n0', node_type: 'start', ordinal: 1, output: {}, status: 'completed', reason_codes: [], source_refs: [], branch: null,
        started_at: '2026-10-25T09:00:00.000+09:00', finished_at: '2026-10-25T09:00:00.020+09:00', duration_ms: 20 },
      { node_id: 'n1', node_type: 'read', ordinal: 2, output: {}, status: 'withheld', reason_codes: ['stale_evidence'], source_refs: ['sales:1', 'cost:2'], branch: null,
        started_at: '2026-10-25T09:00:00.030+09:00', finished_at: '2026-10-25T09:00:00.330+09:00', duration_ms: 300 },
      { node_id: 'low', node_type: 'condition', ordinal: 3, output: {}, status: 'completed', reason_codes: [], source_refs: [], branch: 'no',
        started_at: '2026-10-25T09:00:00.340+09:00', finished_at: '2026-10-25T09:00:00.350+09:00', duration_ms: 10 },
    ];
    render(<StoreWorkflowRunResult run={{ ...run, steps }} />);
    const timeline = screen.getByRole('list', { name: '단계별 실행 기록' });
    const items = timeline.querySelectorAll(':scope > li');
    expect(items).toHaveLength(3);
    expect(items[1].textContent).toContain('자료 확인');
    expect(items[1].textContent).toContain('확정 보류');
    expect(items[1].textContent).toContain('원천 자료의 확인 시점이 오래되었습니다.');
    expect(items[1].textContent).toContain('원천 2건');
    expect(items[1].textContent).toContain('0.3초');
    expect(items[2].textContent).toContain('그 외 경로');
    // A 20ms step must not read as "0초"; below the shown precision it says so.
    expect(items[0].textContent).toContain('0.1초 미만');
    expect(items[0].textContent).not.toMatch(/· 0초/);
  });
  it('omits the timeline for runs recorded before step timing existed', () => {
    render(<StoreWorkflowRunResult run={{ ...run, steps: [{ node_id: 'n0', node_type: 'start', ordinal: 1, output: {} }] }} />);
    expect(screen.queryByRole('list', { name: '단계별 실행 기록' })).toBeNull();
  });
});

describe('PLAN_72 Phase 6 results', () => {
  const at = (ms: number) => new Date(Date.parse('2026-10-25T09:00:00+09:00') + ms).toISOString();
  it('shows a verified inventory shortage without any margin values', () => {
    render(<StoreWorkflowRunResult run={{ run_id: 'run', status: 'completed', business_date: '2026-10-24', revision: 2,
      result: { result_kind: 'inventory_shortage', status: 'completed', verified: true, business_date: '2026-10-24', reason_codes: [],
        source_refs: ['state:inventory_snapshots:1'], margin: null,
        shortage: { count: 2, as_of: '2026-10-25', items: [
          { sku: 'beans', unit: 'kg', available_quantity: '1', reorder_on: '2026-10-25', depletion_on: '2026-10-26' },
          { sku: 'milk', unit: 'L', available_quantity: '0', reorder_on: '2026-10-24', depletion_on: '2026-10-25' }] } } }} />);
    expect(screen.getByText('원천 자료와 결과 대조 완료')).toBeTruthy();
    expect(screen.getByText('재주문 시점이 된 재고 품목 2개')).toBeTruthy();
    expect(screen.getByText(/beans · 가용 1kg · 재주문일/)).toBeTruthy();
    // Reorder timing is judged on the stock snapshot date, which can differ from the run's business date.
    expect(screen.getByText(/재고 현황 기준일 .*25일에 재주문 시점이 된 품목입니다/)).toBeTruthy();
    expect(screen.queryByText('직접원가 마진')).toBeNull();
    expect(screen.queryByText('확인한 자료가 충분하지 않아 금액을 확정해 표시하지 않습니다.')).toBeNull();
  });
  it('explains a withheld Decision and labels the Decision branch', () => {
    const steps: WorkflowRunStep[] = [{ node_id: 'ask', node_type: 'decide', ordinal: 1, output: {}, status: 'withheld',
      reason_codes: ['decision_unavailable'], source_refs: [], branch: 'no', started_at: at(0), finished_at: at(5), duration_ms: 5 }];
    render(<StoreWorkflowRunResult run={{ run_id: 'run', status: 'withheld', business_date: '2026-10-24', steps,
      result: { result_kind: 'inventory_shortage', status: 'withheld', verified: false, business_date: '2026-10-24',
        reason_codes: ['decision_unavailable'], source_refs: [], margin: null, shortage: null } }} />);
    expect(screen.getAllByText('Decision 답을 받지 못했습니다.').length).toBeGreaterThan(0);
    // 2026-10-25 live run: the data was complete, so the headline must not blame the data.
    expect(screen.getByText('Decision 판단을 받지 못했거나 확실하지 않아 결과를 확정하지 않았습니다.')).toBeTruthy();
    expect(screen.queryByText(/확인한 자료가 충분하지 않아/)).toBeNull();
    const timeline = screen.getByRole('list', { name: '단계별 실행 기록' });
    expect(timeline.textContent).toContain('Decision 분기');
    expect(timeline.textContent).toContain('Decision 아니요 경로');
  });
});
