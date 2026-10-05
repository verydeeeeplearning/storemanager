import { describe, expect, it } from 'vitest';

import { managerWorkRows, managerWorkView } from '@/lib/manager-work-view';

const summary = {
  case_id: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
  store_id: null,
  feature_id: 'F05',
  primary_capability_id: 'f05_margin',
  kind: 'task',
  title: '오늘 상품별 마진 확인',
  lifecycle: 'planned',
  severity: 'normal',
  user_attention: 'none',
  confidence: 0.5,
  execution_status: 'not_executed',
  status_basis: 'unknown',
  retry_state: 'none',
  cancel_outcome: 'none',
  available_actions: [],
  evidence_count: 0,
  version: 1,
  updated_at: '2026-10-04T05:00:00Z',
};

describe('managerWorkRows', () => {
  it('turns the server case list into rows that link to the canonical case detail', () => {
    const rows = managerWorkRows({ items: [summary] });
    expect(rows).toEqual([
      {
        id: summary.case_id,
        title: '오늘 상품별 마진 확인',
        state: '계획 수립됨',
        updatedAt: '2026-10-04T05:00:00Z',
        href: `/cases/${summary.case_id}?from=work`,
      },
    ]);
  });

  it('keeps an unknown lifecycle visible instead of calling it done', () => {
    const [row] = managerWorkRows({ items: [{ ...summary, lifecycle: 'new_state' }] }) ?? [];
    expect(row.state).toBe('상태를 확인하지 못했습니다');
  });

  it('rejects a payload that is not a case list', () => {
    expect(managerWorkRows(null)).toBeNull();
    expect(managerWorkRows({ items: [{ case_id: 1 }] })).toBeNull();
  });
});

describe('managerWorkView', () => {
  it('shows rows when the server returns a case list', () => {
    const view = managerWorkView({ ok: true, page: { items: [summary] } });
    expect(view.kind).toBe('rows');
  });

  it('treats a closed case list as closed, not as a backend failure', () => {
    const view = managerWorkView({
      ok: false,
      status: 503,
      payload: { code: 'manager_upstream_feature_disabled' },
    });
    expect(view).toEqual({ kind: 'closed', message: '업무 목록은 아직 열리지 않았어요.' });
  });

  it('treats a store outside the actor scope as closed', () => {
    expect(managerWorkView({ ok: false, status: 403, payload: {} }).kind).toBe('closed');
  });

  it.each([
    { ok: false as const, status: 502, payload: null },
    { ok: false as const, status: 503, payload: {} },
    { ok: true as const, page: { items: [{ case_id: 1 }] } },
  ])('reports a failure for %j', (load) => {
    expect(managerWorkView(load)).toEqual({ kind: 'failed' });
  });
});
