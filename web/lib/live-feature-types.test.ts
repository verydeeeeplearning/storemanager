import { describe, expect, it } from 'vitest';

import { LIVE_FEATURE_FETCHABLE, parseLiveFeature } from './live-feature-types';

const envelope = (data: Record<string, unknown>, effect = 'PROPOSAL_ONLY') => ({
  data, data_source_mode: 'LIVE', delivery_evidence_level: 'LOCAL_INTEGRATED',
  effect_capability: effect, source_evidence: [],
});

describe('live feature projections', () => {
  it('normalizes the labor live surface without fixture facts', () => {
    expect(parseLiveFeature('labor', envelope({
      external_effect: false, payment_or_filing_performed: false, state: 'blocked_pending_independent_review',
      completion_language: '전문가 검수 대기',
      drafts: [], blockers: ['independent_lab01_ed25519_review_missing_or_invalid'],
    }, 'BLOCKED'))).not.toBeNull();
  });

  it('🔒 [surface] 가 스스로 조회하는 라이브 화면은 여섯이다', () => {
    // 🔴 2026-10-07 (PLAN_70 Phase 2 GS-3): 일곱 화면 중 `schedule`·`margin`·`grants`·`orders`·`reviews`·
    //    `campaigns` 는 새 셸에 같은 일을 하는 화면이 있어 이 목록과 파서에서 걷어냈다. 각 파서의
    //    정상·거절 시험도 함께 지웠다(`orders` 의 prototype drift 거절, 준비실 수동 제출 경계 포함).
    expect([...LIVE_FEATURE_FETCHABLE].sort()).toEqual(
      ['forecast', 'franchise', 'labor', 'location', 'monitoring', 'social'],
    );
  });
});

/**
 * F04 급여 화면은 점주가 가장 불안해하는 자리다. 금액이 가려진 이유를 못 읽으면 남는
 * 인상은 *"고장 났다"* 하나뿐이라, 여기서는 어휘 하나하나가 제품이다.
 */
describe('급여 마감 화면이 점주에게 하는 말', () => {
  const laborEnvelope = (data: Record<string, unknown> = {}, actions?: string[]) => ({
    ...envelope({
      external_effect: false,
      payment_or_filing_performed: false,
      state: 'blocked_pending_independent_review',
      completion_language: '전문가 검수 대기',
      drafts: [],
      blockers: [],
      ...data,
    }, 'BLOCKED'),
    ...(actions ? { available_actions: actions } : {}),
  });

  it('🔴 영문 코드를 그대로 그리지 않는다 — 상태·차단 사유·경고·검토 상태 전부', () => {
    const view = parseLiveFeature('labor', laborEnvelope({
      blockers: ['independent_lab01_ed25519_review_missing_or_invalid'],
      drafts: [{
        id: 'draft-1', staff_id: 'staff-1',
        review_status: 'blocked_pending_independent_review',
        warnings: ['attendance_correction_unresolved'],
        calculation_scope: 'deterministic_payroll_review_draft',
      }],
    }));
    const rendered = [
      ...view!.metrics.map((metric) => metric.value),
      ...view!.warnings,
      ...view!.cards.flatMap((card) => [card.status, card.body, card.meta ?? '']),
    ].join('\n');
    expect(rendered).not.toMatch(/[a-z]+_[a-z_]+/);
    expect(view!.metrics[0].value).toBe('전문가 검수 대기');
    expect(view!.cards[0].status).toBe('독립 전문가 검수 대기');
    expect(view!.warnings[0]).toContain('독립 노무 전문가의 서명 검수가 아직 없습니다');
  });

  it('🔴 무엇을 하면 열리는지 말한다 — `available_actions` 를 아무도 읽지 않고 있었다', () => {
    const view = parseLiveFeature('labor', laborEnvelope(
      { blockers: ['attendance_corrections_unresolved'] },
      ['resolve_attendance_corrections', 'obtain_independent_expert_review'],
    ));
    expect(view!.warnings).toContain('남은 근태 정정을 근태 화면에서 처리하세요.');
    expect(view!.warnings).toContain('독립 노무 전문가의 검수 서명을 받으세요.');
  });

  it('🔒 금액은 키가 없어도 null 이어도 똑같이 가린다', () => {
    const hidden = (gross: unknown) => parseLiveFeature('labor', laborEnvelope({
      drafts: [{
        id: 'draft-1', staff_id: 'staff-1', review_status: 'independent_review_verified',
        warnings: [], ...(gross === undefined ? {} : { gross, net: gross }),
      }],
    }))!.cards[0].body;
    // 🔴 JSON 은 `undefined` 를 실을 수 없다. 키 자체가 빠진 경우만 막으면, 값이 null 로
    //    실린 초안은 "총액 금액 비공개" 라는 반쪽 문장이 된다.
    expect(hidden(undefined)).toBe('독립 전문가 검수 전이라 금액을 공개하지 않습니다');
    expect(hidden(null)).toBe('독립 전문가 검수 전이라 금액을 공개하지 않습니다');
    expect(hidden(1_234_000)).toContain('1,234,000원');
  });

  it('🔴 인건비 **총액**을 낸다 — 지표 줄이 여태 개수만 세고 있었다', () => {
    // 카드는 직원별 금액을 이미 그렸는데 "다 합치면 얼마인가" 에는 아무도 답하지 않았다.
    // 그것이 점주가 이 화면에 오는 이유다(진단 A12 · S11).
    const draft = (id: string, gross: number) => ({
      id, staff_id: id, review_status: 'independent_review_verified',
      warnings: [], gross, net: gross,
    });
    const view = parseLiveFeature('labor', laborEnvelope({
      drafts: [draft('a', 1_200_000), draft('b', 800_000)],
    }));
    expect(view!.metrics.map((metric) => metric.label)).toContain('인건비 총액');
    expect(view!.metrics.find((metric) => metric.label === '인건비 총액')!.value)
      .toBe('2,000,000원');
  });

  it('🔒 한 명이라도 가려져 있으면 합계를 내지 않는다', () => {
    // 🔴 보이는 것만 더한 수는 총액이 아니라 **부분합**인데 화면에서는 똑같이 생긴다.
    //    그 차이는 사장님이 자금을 잡을 때 드러난다 — 합계가 검수 게이트를 우회하면
    //    게이트를 우회하는 것과 같다.
    const view = parseLiveFeature('labor', laborEnvelope({
      drafts: [
        { id: 'a', staff_id: 'a', review_status: 'independent_review_verified', warnings: [], gross: 1_200_000, net: 1_200_000 },
        { id: 'b', staff_id: 'b', review_status: 'blocked_pending_independent_review', warnings: [] },
      ],
    }));
    const total = view!.metrics.find((metric) => metric.label === '인건비 총액')!.value;
    expect(total).toBe('검수 전 비공개');
    expect(total).not.toMatch(/원$/);
  });

  it('🔒 초안 0건은 `0원` 이 아니라 “아직 계산 전” 이다', () => {
    // ⚠️ 둘을 같은 문자열로 말하면 "인건비가 0원인 달"과 "아직 안 돌린 달"이 구별되지 않는다.
    const view = parseLiveFeature('labor', laborEnvelope({ drafts: [] }));
    expect(view!.metrics.find((metric) => metric.label === '인건비 총액')!.value)
      .toBe('아직 계산 전');
  });

  it('🔒 상태를 모르면 아무것도 그리지 않는다 — 초안만 보이면 확정본처럼 읽힌다', () => {
    expect(parseLiveFeature('labor', laborEnvelope({ completion_language: null }))).toBeNull();
  });

  it('🔒 모르는 코드는 감추지 않고 원문을 낸다 — 번역 누락이 화면에 드러나야 한다', () => {
    const view = parseLiveFeature('labor', laborEnvelope({ blockers: ['some_future_blocker'] }));
    expect(view!.warnings).toContain('some_future_blocker');
  });
});
