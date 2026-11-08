import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { StoreWorkflowSimulation } from './StoreWorkflowSimulation';

afterEach(() => vi.unstubAllGlobals());
it('persists a synthetic trial, retains the command on uncertain retry, and reloads without creating a live run', async () => {
  let receipt: unknown = null; let attempt = 0;
  const calls: { path: string; body: Record<string, unknown> }[] = [];
  vi.stubGlobal('fetch', vi.fn(async (path: string, init: RequestInit) => {
    if (init.method === 'GET') return Response.json({ trials: receipt ? [receipt] : [] });
    const body = JSON.parse(String(init.body)); calls.push({ path, body });
    if (++attempt === 1) throw new Error('response lost');
    receipt = { trial_id: 'trial', workflow_id: 'workflow', revision: 3, business_date: body.business_date, created_at: '2026-10-25T00:00:00Z',
      simulation_only: true, status: 'completed', input_snapshot: body.synthetic_inputs, steps: [], error_code: null,
      simulation_result: { simulated_verified: true, margin: { total_direct_cost_margin_krw: 70000 }, message: '가정 자료입니다.' } };
    return Response.json(receipt);
  }));
  const view = render(<StoreWorkflowSimulation storeId="store" workflowId="workflow" revision={3} disabled={false} />);
  await screen.findByText('저장된 모의 실행 기록이 없습니다.');
  fireEvent.click(screen.getByRole('button', { name: '모의 실행하기' }));
  await screen.findByRole('alert');
  fireEvent.click(screen.getByRole('button', { name: '모의 실행하기' }));
  await screen.findByText('가정 직접원가 마진 70,000원');
  expect(calls).toHaveLength(2);
  expect(calls[1].body.command_id).toBe(calls[0].body.command_id);
  expect(calls.every((call) => call.path.includes('/trials?'))).toBe(true);
  view.unmount();
  render(<StoreWorkflowSimulation storeId="store" workflowId="workflow" revision={4} disabled />);
  await screen.findByText('모의 결과 · 3차 · 가정 자료 대조 완료');
  expect(screen.getByRole('button', { name: '모의 실행하기' }).closest('fieldset')?.disabled).toBe(true);
  expect(calls).toHaveLength(2);
});

it('tests an inventory flow with a shortage count and a synthetic Decision answer', async () => {
  const calls: Record<string, unknown>[] = [];
  vi.stubGlobal('fetch', vi.fn(async (path: string, init: RequestInit) => {
    if (init.method === 'GET') return Response.json({ trials: [] });
    const body = JSON.parse(String(init.body)); calls.push(body);
    return Response.json({ trial_id: 'trial', workflow_id: 'workflow', revision: 2, business_date: body.business_date,
      created_at: '2026-10-25T00:00:00Z', simulation_only: true, status: 'completed', input_snapshot: body.synthetic_inputs, steps: [],
      error_code: null, simulation_result: { simulated_verified: true, result_kind: 'inventory_shortage', shortage: { count: 4, items: [] },
        message: '합성 자료로 시험한 결과입니다.' } });
  }));
  render(<StoreWorkflowSimulation storeId="store" workflowId="workflow" revision={2} disabled={false} source="store_inventory" decides />);
  await screen.findByText('저장된 모의 실행 기록이 없습니다.');
  expect(screen.queryByLabelText('가정 매출(원)')).toBeNull();
  fireEvent.change(screen.getByLabelText('가정 부족 품목 수(개)'), { target: { value: '4' } });
  fireEvent.change(screen.getByLabelText('가정 Decision 답'), { target: { value: 'unavailable' } });
  fireEvent.click(screen.getByRole('button', { name: '모의 실행하기' }));
  await screen.findByText('가정 부족 품목 4개 · 가정 Decision 답: 받지 못함');
  expect(calls[0].synthetic_inputs).toEqual({ shortage_count: 4, incomplete: false, stale: false, decision: 'unavailable' });
  expect(screen.getByText('재주문 시점이 된 가정 품목 4개')).toBeTruthy();
});
