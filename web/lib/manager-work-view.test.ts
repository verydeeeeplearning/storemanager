import { describe, expect, it } from 'vitest';

import { managerWorkRows, managerWorkView } from '@/lib/manager-work-view';
import { briefingItem } from '@/test/briefing-fixture';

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
        section: 'waiting',
        guidance: null, dueAt: null, nextCheckAt: null,
      },
    ]);
  });

  it('keeps an unknown lifecycle visible instead of calling it done', () => {
    const [row] = managerWorkRows({ items: [{ ...summary, lifecycle: 'new_state' }] }) ?? [];
    expect(row.state).toBe('상태를 확인하지 못했습니다');
    expect(row.section).toBe('unknown');
  });

  it('separates a human decision, ongoing assessment, and closed history using raw states', () => {
    const rows = managerWorkRows({ items: [
      { ...summary, case_id: 'decision', lifecycle: 'planned', user_attention: 'decision' },
      { ...summary, case_id: 'progress', lifecycle: 'assessing' },
      { ...summary, case_id: 'closed', lifecycle: 'resolved', user_attention: 'immediate' },
      { ...summary, case_id: 'takeover', lifecycle: 'monitoring', execution_status: 'failed_takeover' },
    ] });
    expect(Object.fromEntries(rows!.map((row) => [row.id, row.section]))).toEqual({
      decision: 'attention', progress: 'progress', closed: 'closed', takeover: 'attention',
    });
  });
  it('uses only the same store and Case head for a decision, deadline and registered promise', () => {
    const row = { ...summary, store_id: 's1' };
    const item = briefingItem({ case_id: row.case_id, case_version: row.version, store: { id: 's1', name: '성수점' },
      next_user_action: { kind: 'REVIEW', label: '적용할 기준 확인', approval_contract: 'A0',
        inaction_behavior: '현재 상태 유지', required_role: 'owner', risk_tier: 'R0' }, due_at: '2026-10-14T01:00:00Z',
      next_check_state: 'scheduled', next_check_at: '2026-10-13T11:00:00Z' });
    expect(managerWorkRows({ items: [row] }, [item])?.[0]).toMatchObject({ guidance: '적용할 기준 확인',
      dueAt: item.due_at, nextCheckAt: item.next_check_at });
    for (const wrong of [{ ...item, case_version: 2 }, { ...item, store: { id: 'other', name: '다른 매장' } }]) {
      expect(managerWorkRows({ items: [row] }, [wrong])?.[0]).toMatchObject({ guidance: null, dueAt: null, nextCheckAt: null });
    }
    expect(managerWorkRows({ items: [row] }, [{ ...item, next_check_state: 'unregistered' }])?.[0].nextCheckAt).toBeNull();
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
