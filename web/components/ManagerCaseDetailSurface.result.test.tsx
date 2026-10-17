import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { isManagerCaseDetail, type ManagerCaseBundle } from '@/lib/manager-types';
import { ManagerCaseDetailSurface } from './ManagerCaseDetailSurface';

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: vi.fn() }) }));
const detail = {
  case: { case_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', store_id: null,
    feature_id: 'F06', primary_capability_id: 'mgr01', kind: 'task', title: '지원사업 마감 확인',
    lifecycle: 'monitoring', severity: 'normal', user_attention: 'none', confidence: 0.8,
    execution_status: 'not_executed', status_basis: 'INTERNAL_STATE', retry_state: 'none',
    cancel_outcome: 'not_requested', available_actions: [], evidence_count: 0,
    version: 4, updated_at: '2026-10-09T00:00:00Z' },
  summary: '지원사업 마감 확인', goal: '지원사업 확인', state: 'monitoring', state_reason: '',
  plan_steps: [], canonical_facts: [], evidence: [], policy_snapshot_summary: {},
  approvals: [], execution_receipts: [], execution_status: 'not_executed', retry_state: 'none',
  status_basis: 'INTERNAL_STATE', timeline_cursor: null, available_actions: [], privacy_notice: null,
  completion_status: 'not_satisfied', forbidden_claims: [], limitations: [],
};
const result = { result_ref: 'manager-operational-output:bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
  body: '지원사업 마감일과 자격 조건을 확인했습니다.\n신청 서류를 직접 확인해 주세요.', created_at: '2026-10-09T00:00:00Z' };
function markup(value: unknown) {
  return renderToStaticMarkup(createElement(ManagerCaseDetailSurface, { storeName: null, shellStoreId: null,
    bundle: { detail: value as ManagerCaseBundle['detail'], events: { items: [], next_cursor: null } } }));
}
describe('retained operational result on Case detail', () => {
  it('displays the exact recorded text and time independently of current business completion', () => {
    const html = markup({ ...detail, operational_result: result });
    expect(html).toContain('기록된 확인 결과');
    expect(html).toContain(result.body);
    expect(html).toContain('기록 시각');
    expect(html).not.toContain(result.result_ref);
    expect(html).not.toContain('업무가 완료되었습니다');
  });
  it('keeps absent/null legacy results valid and creates no empty result panel', () => {
    for (const value of [detail, { ...detail, operational_result: null }]) {
      expect(isManagerCaseDetail(value)).toBe(true);
      expect(markup(value)).not.toContain('기록된 확인 결과');
    }
  });
  it('rejects malformed, oversized or leaked result data instead of rendering it', () => {
    expect(isManagerCaseDetail({ ...detail, operational_result: result })).toBe(true);
    for (const changes of [{ actor_id: 'someone' }, { run_id: 'run' }, { result_ref: 'https://outside.test' },
      { body: '가'.repeat(3000) }, { created_at: '2026-10-09T00:00:00' }]) {
      expect(isManagerCaseDetail({ ...detail, operational_result: { ...result, ...changes } })).toBe(false);
    }
  });
});
