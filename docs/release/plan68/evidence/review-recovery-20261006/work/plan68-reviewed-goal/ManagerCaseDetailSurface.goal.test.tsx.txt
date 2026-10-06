import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';

import type { ManagerCaseBundle } from '@/lib/manager-types';

import { ManagerCaseDetailSurface } from './ManagerCaseDetailSurface';

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: vi.fn() }) }));

const REF = 'accepted-intent:cccccccc-cccc-4ccc-8ccc-cccccccccccc';
const GOAL = '이번 주 금요일 근무 공백을 검토합니다.';

function markup(reviewed: string | null, goal = REF) {
  const detail = {
    case: {
      case_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', store_id: null,
      feature_id: 'F03', primary_capability_id: 'exe01', kind: 'task', title: '맡긴 업무',
      lifecycle: 'monitoring', severity: 'normal', user_attention: 'none', confidence: 0.8,
      execution_status: 'not_executed', status_basis: 'INTERNAL_STATE', retry_state: 'none',
      cancel_outcome: 'not_requested', available_actions: [], evidence_count: 0,
      version: 2, updated_at: '2026-10-06T08:00:00Z',
    },
    summary: '맡긴 업무', goal, reviewed_goal: reviewed, state: 'monitoring', state_reason: '',
    plan_steps: [], canonical_facts: [], evidence: [], policy_snapshot_summary: {},
    approvals: [], execution_receipts: [], execution_status: 'not_executed', retry_state: 'none',
    status_basis: 'INTERNAL_STATE', timeline_cursor: null, available_actions: [],
    privacy_notice: null, completion_status: 'not_satisfied', forbidden_claims: [], limitations: [],
  } as ManagerCaseBundle['detail'];
  return renderToStaticMarkup(createElement(ManagerCaseDetailSurface, {
    bundle: { detail, events: { items: [], next_cursor: null } },
    storeName: null, shellStoreId: null,
  }));
}

describe('accepted work goal', () => {
  it('displays the actual reviewed operational goal', () => {
    const html = markup(GOAL);
    expect(html).toContain(`<dt>목표</dt><dd>${GOAL}</dd>`);
    expect(html).not.toContain(REF);
  });

  it('uses the readable case title when the authorized retained goal is absent', () => {
    const html = markup(null);
    expect(html).toContain('<dt>목표</dt><dd>맡긴 업무</dd>');
    expect(html).not.toContain(REF);
    expect(html).not.toContain(GOAL);
  });

  it('keeps existing registered goal labels', () => {
    const html = markup(null, 'goal:restore-schedule-coverage');
    expect(html).toContain('근무 공백을 메웁니다');
  });
});
