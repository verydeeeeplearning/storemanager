import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';

import type { ManagerCaseBundle } from '@/lib/manager-types';

import { ManagerCaseDetailSurface } from './ManagerCaseDetailSurface';

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: vi.fn() }) }));

describe('ManagerCaseDetailSurface', () => {
  it('renders labelled commands, a live result region, and manual-attestation guardrails', () => {
    const html = renderToStaticMarkup(createElement(ManagerCaseDetailSurface, {
      bundle: {
        detail: {
          case: {
            case_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', store_id: null,
            feature_id: 'F01', primary_capability_id: 'int01', kind: 'task', title: '오픈 점검',
            lifecycle: 'planned', severity: 'attention', user_attention: 'decision', confidence: 0.8,
            execution_status: 'not_executed', status_basis: 'INTERNAL_STATE', retry_state: 'none',
            cancel_outcome: 'not_requested', available_actions: ['manual-result'], evidence_count: 0,
            version: 3, updated_at: '2026-07-14T08:00:00+09:00',
          },
          summary: '점검 필요', goal: '오픈 준비', state: 'planned', state_reason: '사람 확인 대기',
          plan_steps: [], canonical_facts: [], evidence: [], policy_snapshot_summary: {},
          approvals: [], execution_receipts: [], execution_status: 'not_executed', retry_state: 'none',
          status_basis: 'INTERNAL_STATE', timeline_cursor: null, available_actions: ['manual-result'],
          privacy_notice: null, completion_status: 'not_satisfied', forbidden_claims: [], limitations: [],
        },
        events: { items: [], next_cursor: null },
      },
      storeName: null, shellStoreId: null,
    }));

    expect(html).toContain('<form');
    expect(html).toContain('for="case-command"');
    expect(html).toContain('for="case-intent"');
    expect(html).toContain('for="case-attestation"');
    expect(html).toContain('aria-live="polite"');
    expect(html).toContain('provider receipt나 업무 완료 증명이 아닙니다');
  });

  it('renders plan-supersession and effectless monitoring guardrails', () => {
    const detail: ManagerCaseBundle['detail'] = {
      case: {
        case_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', store_id: null,
        feature_id: 'F01', primary_capability_id: 'int01', kind: 'task', title: '점검 케이스',
        lifecycle: 'planned', severity: 'attention', user_attention: 'decision', confidence: 0.8,
        execution_status: 'not_executed', status_basis: 'INTERNAL_STATE', retry_state: 'none',
        cancel_outcome: 'not_requested', available_actions: ['revise-plan'], evidence_count: 1,
        version: 3, updated_at: '2026-07-14T08:00:00+09:00',
      },
      summary: '계획 수정 필요', goal: '점검 준비', state: 'planned', state_reason: '사람 확인 대기',
      plan_steps: [], canonical_facts: [], evidence: [], policy_snapshot_summary: {},
      approvals: [], execution_receipts: [], execution_status: 'not_executed', retry_state: 'none',
      status_basis: 'INTERNAL_STATE', timeline_cursor: null, available_actions: ['revise-plan'],
      privacy_notice: null, completion_status: 'not_satisfied', forbidden_claims: [], limitations: [],
    };
    const reviseHtml = renderToStaticMarkup(createElement(ManagerCaseDetailSurface, {
      bundle: { detail, events: { items: [], next_cursor: null } },
      storeName: null, shellStoreId: null,
    }));
    const resumeHtml = renderToStaticMarkup(createElement(ManagerCaseDetailSurface, {
      bundle: {
        detail: {
          ...detail,
          case: { ...detail.case, lifecycle: 'needs_takeover', available_actions: ['resume-monitoring'] },
          state: 'needs_takeover',
          available_actions: ['resume-monitoring'],
        },
        events: { items: [], next_cursor: null },
      },
      storeName: null, shellStoreId: null,
    }));

    expect(reviseHtml).toContain('for="case-superseded-plan"');
    expect(reviseHtml).toContain('for="case-replacement-plan"');
    expect(reviseHtml).toContain('현재 계획 참조만 새 계획으로 교체됩니다');
    expect(resumeHtml).toContain('for="case-monitoring-ref"');
    expect(resumeHtml).toContain('for="case-monitoring-next-check"');
    expect(resumeHtml).toContain('새 실행이나 전송함 작업은 만들지 않습니다');
  });

  /*
    🔴 **리뷰 A-04** — 본문에 매장명이 0건이라, 화면에 보이는 유일한 매장명이 셸 전환기의
       **다른 매장**이었다. 그 케이스는 수성점 것이었다.
    🔒 짝으로 잰다. 이름이 없을 때 *"매장 미지정"* 같은 것을 지어내지 않는지도 함께 —
       한쪽만 재면 "항상 그린다" 로 고쳐도 초록이 된다
       (`[[hard-fail-default-needs-a-supplier]]`).
  */
  it('케이스의 매장을 eyebrow 에 적는다 — 없으면 지어내지 않는다', () => {
    const detail: ManagerCaseBundle['detail'] = {
      case: {
        case_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
        store_id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
        feature_id: 'F05', primary_capability_id: 'exe01', kind: 'decision', title: '마진 확인',
        lifecycle: 'planned', severity: 'attention', user_attention: 'decision', confidence: 0.8,
        execution_status: 'not_executed', status_basis: 'INTERNAL_STATE', retry_state: 'none',
        cancel_outcome: 'not_requested', available_actions: [], evidence_count: 0,
        version: 1, updated_at: '2026-08-26T08:00:00+09:00',
      },
      summary: '마진이 낮습니다', goal: '마진 회복', state: 'planned', state_reason: '사람 확인 대기',
      plan_steps: [], canonical_facts: [], evidence: [], policy_snapshot_summary: {},
      approvals: [], execution_receipts: [], execution_status: 'not_executed', retry_state: 'none',
      status_basis: 'INTERNAL_STATE', timeline_cursor: null, available_actions: [],
      privacy_notice: null, completion_status: 'not_satisfied', forbidden_claims: [], limitations: [],
    };
    const bundle: ManagerCaseBundle = { detail, events: { items: [], next_cursor: null } };

    const named = renderToStaticMarkup(
      createElement(ManagerCaseDetailSurface, { bundle, storeName: '수성점', shellStoreId: null }),
    );
    expect(named).toContain('수성점');

    // 🔒 음성 대조 — 이름을 모르면 그 자리를 비운다.
    const unnamed = renderToStaticMarkup(
      createElement(ManagerCaseDetailSurface, { bundle, storeName: null, shellStoreId: null }),
    );
    expect(unnamed).not.toContain('수성점');
    expect(unnamed).not.toContain('매장 미지정');
  });

  /*
    PLAN68 K05 — 다음 확인은 재개 약속 원장에 등록된 약속일 때만 '예정' 으로 보인다.
    🔒 원장에 없는 시각(기능 화면이 정한 마감, 예전 writer 의 값)을 예정처럼 보이지 않는다.
  */
  it.each([
    ['scheduled', '2026-08-26T09:00:00Z', 'cmt-1', ['다음 확인', '8월 26일 18:00', '다시 확인 예정'], ['등록되지 않았']],
    ['overdue', '2026-08-26T09:00:00Z', 'cmt-1', ['예정 시각이 지났어요'], []],
    ['unregistered', '2026-08-26T09:00:00Z', null, ['다시 확인할 일정이 등록되지 않았어요'], ['8월 26일 18:00']],
    ['mismatch', '2026-08-26T09:00:00Z', 'cmt-1', ['등록된 일정과 표시 시각이 달라요'], []],
    ['orphaned', null, 'cmt-1', ['업무에 표시된 시각이 없어요'], []],
    ['none', null, null, [], ['다음 확인']],
  ] as const)('next check state %s is shown from the ledger state', (state, at, commitment, shown, hidden) => {
    const base = {
      case: {
        case_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', store_id: null,
        feature_id: 'F05', primary_capability_id: 'exe01', kind: 'task', title: '마진 확인',
        lifecycle: 'monitoring', severity: 'attention', user_attention: 'digest', confidence: 0.8,
        execution_status: 'not_executed', status_basis: 'INTERNAL_STATE', retry_state: 'none',
        cancel_outcome: 'not_requested', available_actions: [], evidence_count: 0,
        version: 2, updated_at: '2026-08-26T08:00:00+09:00',
      },
      summary: '', goal: '마진 회복', state: 'monitoring', state_reason: '',
      plan_steps: [], canonical_facts: [], evidence: [], policy_snapshot_summary: {},
      approvals: [], execution_receipts: [], execution_status: 'not_executed', retry_state: 'none',
      status_basis: 'INTERNAL_STATE', timeline_cursor: null, available_actions: [],
      privacy_notice: null, completion_status: 'not_satisfied', forbidden_claims: [], limitations: [],
    } as ManagerCaseBundle['detail'];
    const detail: ManagerCaseBundle['detail'] = {
      ...base,
      execution_next_check_at: at,
      next_check_state: state,
      next_check_display: state,
      next_check_commitment_id: commitment,
    };
    const html = renderToStaticMarkup(
      createElement(ManagerCaseDetailSurface, {
        bundle: { detail, events: { items: [], next_cursor: null } },
        storeName: null,
        shellStoreId: null,
      }),
    );
    for (const text of shown) expect(html).toContain(text);
    for (const text of hidden) expect(html).not.toContain(text);
  });

  it('shows stop, waiting, source age and separate human and provider evidence', () => {
    const detail = {
      case: { case_id: 'case-1', feature_id: 'F05', updated_at: '2026-08-26T08:00:00Z',
        freshness: { observed_at: '2026-08-26T07:00:00Z', is_stale: true } },
      goal: '마진 회복', state: 'needs_takeover', execution_status: 'failed_takeover',
      stop_progress: { state: 'requested', delivery: 'already_sent' },
      completion_status: 'not_satisfied', status_basis: 'INTERNAL_STATE',
      next_check_state: 'scheduled', next_check_display: 'delayed',
      execution_next_check_at: '2026-08-26T09:00:00Z',
      due_at: '2026-08-27T09:00:00Z',
      waiting_for: { kind: 'APPROVE', label: '발송 승인', required_role: 'store_mgr',
        expires_at: '2026-08-26T06:00:00Z', is_expired: true },
      reassessment_pending: true,
      evidence: [{ ref: 'attestation:manual-1' }, { ref: 'evidence:source-1' }],
      execution_receipts: [{ ref: 'receipt:provider-1', status: 'normalized_linked' }],
      plan_steps: [], canonical_facts: [], available_actions: [], limitations: [],
    } as unknown as ManagerCaseBundle['detail'];
    const html = renderToStaticMarkup(createElement(ManagerCaseDetailSurface, {
      bundle: { detail, events: { items: [], next_cursor: null } },
      storeName: null, shellStoreId: null,
    }));
    for (const text of ['중단 요청됨', '현재 단계 후 중단', '이미 발송', '처리 지연',
      '판단 대기', '발송 승인', '매장 관리자', '기한이 지났습니다', '자료 확인 시각',
      '자료가 오래되어', '사람의 처리 확인', '외부 수신 확인', '새 자료로 다시 판단']) {
      expect(html).toContain(text);
    }
    expect(html).not.toContain('실패 · 사람 개입 필요');
    expect(html).not.toContain('8월 26일 18:00');
    expect(html.indexOf('사람의 처리 확인')).toBeLessThan(html.indexOf('manual-1'));
    expect(html.indexOf('외부 수신 확인')).toBeLessThan(html.indexOf('provider-1'));
  });
});
