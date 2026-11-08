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
  it('offers task settings for a privately verified child even without a reviewed child goal', () => {
    const html = markup({ ...detail, reviewed_goal: null, task_interaction_available: true,
      case: { ...detail.case, store_id: 'aaaaaaaa-1111-1111-1111-111111111111' } });
    expect(html).toContain('이 업무의 진행 방식');
  });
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

describe('native Case notification evidence', () => {
  it('shows native provenance as readable records instead of framework fields or a fake plan', () => {
    const ref = 'manager-run:761ccff5-8dde-5ce9-aad9-4b2cc5b4f367';
    const html = markup({ ...detail, plan_steps: [{ run_ref: ref, status: 'linked_not_inferred' }], evidence: [{ ref: 'manager-agent-case-question:12499302-b132-59f0-9fdb-ad49761c6a78' }] });
    const text = new DOMParser().parseFromString(html, 'text/html').body.textContent!;
    expect(text).toContain('연결된 처리 기록');
    expect(text).toContain('매니저 질문 기록');
    expect(text).not.toContain('run_ref');
    expect(text).not.toContain('linked_not_inferred');
    expect(text).not.toContain('761ccff5-8dde-5ce9-aad9-4b2cc5b4f367');
  });
  it('offers the existing question reply flow for this actual Case store', () => {
    const html = markup({ ...detail, state: 'needs_takeover', case: { ...detail.case, store_id: 'aaaaaaaa-1111-1111-1111-111111111111', lifecycle: 'needs_takeover' }, waiting_for: { kind: 'PROVIDE_FACTS', label: '매니저 질문 확인', required_role: 'owner', expires_at: null, is_expired: false } });
    expect(html).toContain('현재 점주 질문');
  });
  const held = { status: 'suppressed', delivery_stage: null, reason: 'cooldown', retry_at: '2026-10-19T06:00:00Z' };
  it('keeps the Case visible and states the retry time without inventing publication', () => {
    const html = markup({ ...detail, notification: held });
    expect(html).toContain('알림 간격에 따라 재알림을 보류했습니다.');
    expect(html).toContain('다음 알림 가능 시각');
    expect(html).toContain('업무는 이 화면에서 계속 확인할 수 있습니다.');
    expect(html).not.toContain('알림을 읽었습니다');
  });
  it('distinguishes actual app publication from recipient read', () => {
    const html = markup({ ...detail, notification: { status: 'app_published', delivery_stage: 'app_published', reason: null, retry_at: null } });
    expect(html).toContain('앱에 게시됨');
    expect(html).toContain('열람 여부는 아직 확인하지 못했습니다.');
  });
  it('validates status, reason, timezone and private-field boundaries', () => {
    expect(isManagerCaseDetail({ ...detail, notification: held })).toBe(true);
    for (const changes of [{ status: 'read' }, { reason: 'made_up' }, { retry_at: '2026-10-19T06:00:00' }, { actor_id: 'private-actor' }, { delivery_stage: 'read' }]) {
      expect(isManagerCaseDetail({ ...detail, notification: { ...held, ...changes } })).toBe(false);
    }
  });
});
