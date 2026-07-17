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
    }));

    expect(reviseHtml).toContain('for="case-superseded-plan"');
    expect(reviseHtml).toContain('for="case-replacement-plan"');
    expect(reviseHtml).toContain('현재 계획 참조만 새 계획으로 교체됩니다');
    expect(resumeHtml).toContain('for="case-monitoring-ref"');
    expect(resumeHtml).toContain('for="case-monitoring-next-check"');
    expect(resumeHtml).toContain('새 실행이나 전송함 작업은 만들지 않습니다');
  });
});
