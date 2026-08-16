import { describe, expect, it } from 'vitest';

import { parseLiveFeature } from './live-feature-types';

/**
 * `franchise`(EXE-03) 표면의 live 배선 — PLAN_47 Phase 3.
 *
 *   backend `/v1/ops/franchise-roadmaps` (internal_operations.py:2090)
 *   BFF     `/api/ops/franchise-roadmaps` (이번에 신설)
 *
 * `franchise_roadmaps` 행을 그대로 돌려준다 —
 * `stages: [{name, exit_criteria[]}]` · `checklist: [{metric, label, passed, observed}]`.
 *
 * 🔒 EXE-03의 값은 "몇 단계인가"가 아니라 **"무엇이 아직 안 됐는가"** 다. 통과 항목만 세고
 * 미충족을 안 보여주면 준비가 끝난 것처럼 읽힌다.
 */

const roadmap = (over: Record<string, unknown> = {}) => ({
  id: 'r1', tenant_id: 't1', store_id: 's1', source_location_ref: 'brief-1', status: 'draft',
  stages: [
    { name: '표준화', exit_criteria: ['운영 매뉴얼 8종', '레시피 계량화'] },
    { name: '2호점', exit_criteria: ['입지 후보 3곳'] },
  ],
  checklist: [
    { metric: 'manual_coverage', label: '운영 매뉴얼', passed: true, observed: 7 },
    { metric: 'location_shortlist', label: '입지 후보', passed: false, observed: 1 },
  ],
  ...over,
});

const listing = (items: unknown[]) => ({ status: 'ok', items });

describe('franchise surface (EXE-03)', () => {
  it('projects roadmaps into cards', () => {
    const view = parseLiveFeature('franchise', listing([roadmap()]));
    expect(view).not.toBeNull();
    expect(view!.cards).toHaveLength(1);
    expect(view!.cards[0].id).toBe('r1');
  });

  it('counts unmet checklist items rather than only the passed ones', () => {
    // 🔒 통과만 세면 준비가 끝난 것처럼 읽힌다.
    const view = parseLiveFeature('franchise', listing([roadmap()]));
    const unmet = view!.metrics.find((m) => m.label === '미충족');
    expect(unmet!.value).toBe('1');
    expect(unmet!.tone).toBe('warn');
  });

  it('names the unmet items so the owner knows what is left', () => {
    const view = parseLiveFeature('franchise', listing([roadmap()]));
    expect(JSON.stringify(view!.cards[0])).toContain('입지 후보');
  });

  it('marks a roadmap with no unmet items as ready', () => {
    const view = parseLiveFeature('franchise', listing([roadmap({
      checklist: [{ metric: 'manual_coverage', label: '운영 매뉴얼', passed: true, observed: 8 }],
    })]));
    const unmet = view!.metrics.find((m) => m.label === '미충족');
    expect(unmet!.value).toBe('0');
    expect(unmet!.tone).toBe('good');
  });

  it('accepts an empty list — no roadmap yet is a real answer', () => {
    const view = parseLiveFeature('franchise', listing([]));
    expect(view).not.toBeNull();
    expect(view!.cards).toHaveLength(0);
  });

  it('refuses a roadmap whose checklist is missing', () => {
    expect(parseLiveFeature('franchise', listing([roadmap({ checklist: null })]))).toBeNull();
  });

  it('refuses prototype/fixture payloads', () => {
    expect(parseLiveFeature('franchise', listing([roadmap({ static_prototype: true })]))).toBeNull();
  });

  it('reports read-only provenance', () => {
    const view = parseLiveFeature('franchise', listing([roadmap()]));
    expect(view!.effectCapability).toBe('READ_ONLY_SURFACE');
  });
});
