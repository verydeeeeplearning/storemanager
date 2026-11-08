import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ScheduleAuthoring } from '@/components/ScheduleAuthoring';
import type { ScheduleCycleView } from '@/lib/ops-deep';

const storeId = '00000000-0000-4000-8000-000000000001';
const id = '00000000-0000-4000-8000-000000000002';
const cycle: ScheduleCycleView = {
  id,
  weekStart: '2026-10-05',
  status: 'confirmed',
  currentDraftVersion: 1,
  inputDeadline: null,
};
const members = {
  status: 'ok',
  items: [
    { assignee_id: 'staff-a', role: 'staff', is_self: false, name: '직원 A' },
    { assignee_id: 'staff-b', role: 'staff', is_self: false, name: '직원 B' },
  ],
};
const status = {
  confirmation_id: 'c1',
  cycle_id: id,
  store_id: storeId,
  week_start: '2026-10-05',
  draft_version: 1,
  acknowledged_count: 1,
  pending_count: 1,
  recipients: [
    { staff_id: 'staff-a', acknowledged: true, acknowledged_at: '2026-10-04T01:00:00Z' },
    { staff_id: 'staff-b', acknowledged: false, acknowledged_at: null },
  ],
};
const detail = {
  data: {
    cycle: { id, store_id: storeId, current_draft_version: 1, confirmed_version: 1 },
    versions: [{ version: 1, uncovered_slots: [], assignments: [] }],
  },
};

function json(payload: unknown, statusCode = 200) {
  return new Response(JSON.stringify(payload), {
    status: statusCode,
    headers: { 'content-type': 'application/json' },
  });
}

afterEach(() => vi.unstubAllGlobals());

describe('근무표 직원 확인 현황', () => {
  it('확인한 사람 수와 아직 확인하지 않은 사람 이름을 보여 준다', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.startsWith('/api/assignable-members')) return json(members);
        if (url.endsWith('/acknowledgements')) return json(status);
        return json(detail);
      }),
    );
    render(<ScheduleAuthoring storeId={storeId} cycles={[cycle]} />);
    const box = await screen.findByTestId('ack-status');
    expect(box.textContent).toContain('직원 확인 1/2명');
    await waitFor(() => expect(box.textContent).toContain('직원 B'));
    expect(box.textContent).not.toContain('직원 A · 아직');
  });

  it('🔒 읽기에 실패하면 확인 0명으로 그리지 않고 실패를 알린다', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.startsWith('/api/assignable-members')) return json(members);
        if (url.endsWith('/acknowledgements')) return json({ detail: 'x' }, 502);
        return json(detail);
      }),
    );
    render(<ScheduleAuthoring storeId={storeId} cycles={[cycle]} />);
    await screen.findByText(/직원 확인 현황을 불러오지 못했습니다/);
    expect(screen.queryByTestId('ack-status')).toBeNull();
  });
});
