import { describe, expect, it } from 'vitest';

import {
  CAMPAIGN_PLAN_ERROR_DETAILS,
  CAMPAIGN_SEND_END_HOUR,
  CAMPAIGN_SEND_START_HOUR,
  campaignDraftPayload,
  factToken,
  menuRef,
  messageIssues,
  mixedUnitSummary,
  planFailureReason,
  planIssues,
  planPayload,
  referenceOnlyOf,
  scheduleIssues,
  segmentPayload,
  seoulHour,
  unitAcknowledgementPayload,
  type PlanDraft,
} from './campaign-plan';
import { featureMutation } from './manager-bff';

/**
 * 발송안 판정 (PLAN_54 C7 Phase 7).
 *
 * 🔴 백엔드 `CampaignPlanBody` 는 여섯 조건을 한꺼번에 보고 전부 **422 하나**로 답한다.
 *    BFF 는 그것을 *"입력한 내용을 확인한 뒤 다시 시도해 주세요"* 로 접는다 — 문자를 다
 *    쓴 뒤 그 한 줄을 받으면 무엇이 틀렸는지 알 방법이 없다. 그래서 화면이 미리 잡는다.
 */

const STORE = '22222222-2222-4222-8222-222222222222';
const SEGMENT = '33333333-3333-4333-8333-333333333333';
const CAMPAIGN = '44444444-4444-4444-8444-444444444444';

const DRAFT: PlanDraft = {
  campaignId: CAMPAIGN,
  templateVersion: 'kakao-template-v1',
  messageBody: '오늘 10% 혜택을 확인하세요.',
  benefitType: 'percent_discount',
  benefitValue: 10,
  menuIds: ['coffee'],
  inventoryCap: 20,
  validFrom: '2026-08-24T08:00:00+09:00',
  validUntil: '2026-08-25T08:00:00+09:00',
  budgetCapKrw: 50_000,
  marginFloorRate: 0.2,
  scheduledAt: '2026-08-24T14:00:00+09:00',
  expectedCostKrw: 10_000,
};

describe('혜택 표기', () => {
  it('할인 종류에 따라 모양이 다르다', () => {
    expect(factToken('percent_discount', 10)).toBe('10%');
    expect(factToken('amount_discount', 3000)).toBe('3000원');
  });

  it('메뉴 참조는 접두사가 붙는다 — 백엔드가 불투명 참조만 받는다', () => {
    expect(menuRef('coffee')).toBe('menu:coffee');
    // 이미 접두사가 있으면 두 번 붙이지 않는다.
    expect(menuRef('menu:coffee')).toBe('menu:coffee');
  });
});

describe('문자 본문 — 얼어붙은 숫자 말고 다른 숫자를 쓰지 않는다', () => {
  it('혜택을 그대로 적으면 통과한다', () => {
    expect(messageIssues('오늘 10% 혜택을 확인하세요.', 'percent_discount', 10)).toEqual([]);
  });

  it('🔴 혜택 표기가 없으면 막는다', () => {
    const issues = messageIssues('오늘 할인 혜택을 확인하세요.', 'percent_discount', 10);
    expect(issues[0]).toContain('10%');
  });

  it('🔴 다른 퍼센트가 섞이면 막는다 — 근거 없는 숫자가 곧 허위표시다', () => {
    const issues = messageIssues('10% 할인, 회원은 20% 더!', 'percent_discount', 10);
    expect(issues.some((item) => item.includes('20%'))).toBe(true);
  });

  it('🔴 금액 표기가 섞이면 막는다 — 이 캠페인에 없는 표기다', () => {
    const issues = messageIssues('10% 할인, 3000원 상당!', 'percent_discount', 10);
    expect(issues.some((item) => item.includes('3000원'))).toBe(true);
  });

  it('금액 할인은 반대로 본다', () => {
    expect(messageIssues('오늘 3000원 할인합니다.', 'amount_discount', 3000)).toEqual([]);
    expect(
      messageIssues('오늘 3000원 할인, 최대 50%!', 'amount_discount', 3000).some((item) =>
        item.includes('50%'),
      ),
    ).toBe(true);
  });

  it('빈 본문은 한 마디로 말한다', () => {
    expect(messageIssues('   ', 'percent_discount', 10)).toEqual(['문자 내용을 적어 주세요.']);
  });
});

describe('보내는 시각', () => {
  it('🔴 밤에는 보낼 수 없다', () => {
    const issues = scheduleIssues({
      scheduledAt: '2026-08-24T22:00:00+09:00',
      validFrom: '2026-08-24T08:00:00+09:00',
      validUntil: '2026-08-25T08:00:00+09:00',
      localHour: 22,
    });
    expect(issues.some((item) => item.includes('밤에는'))).toBe(true);
  });

  it('허용 시간대의 양 끝을 정확히 가른다', () => {
    const at = (hour: number) =>
      scheduleIssues({
        scheduledAt: '2026-08-24T10:00:00+09:00',
        validFrom: '2026-08-24T08:00:00+09:00',
        validUntil: '2026-08-25T08:00:00+09:00',
        localHour: hour,
      }).some((item) => item.includes('밤에는'));
    expect(at(CAMPAIGN_SEND_START_HOUR)).toBe(false);
    expect(at(CAMPAIGN_SEND_START_HOUR - 1)).toBe(true);
    expect(at(CAMPAIGN_SEND_END_HOUR - 1)).toBe(false);
    // 🔒 21시 **정각은 이미 야간**이다 — 반열림 경계.
    expect(at(CAMPAIGN_SEND_END_HOUR)).toBe(true);
  });

  it('🔴 혜택 기간 밖은 막는다', () => {
    const issues = scheduleIssues({
      scheduledAt: '2026-08-26T14:00:00+09:00',
      validFrom: '2026-08-24T08:00:00+09:00',
      validUntil: '2026-08-25T08:00:00+09:00',
      localHour: 14,
    });
    expect(issues.some((item) => item.includes('혜택 기간 밖'))).toBe(true);
  });

  it('종료가 시작보다 빠르면 막는다', () => {
    const issues = scheduleIssues({
      scheduledAt: '2026-08-24T14:00:00+09:00',
      validFrom: '2026-08-25T08:00:00+09:00',
      validUntil: '2026-08-24T08:00:00+09:00',
      localHour: 14,
    });
    expect(issues.some((item) => item.includes('종료가 시작보다'))).toBe(true);
  });

  it('🔒 서울 기준으로 시를 읽는다 — 보는 사람 시간대를 따르지 않는다', () => {
    // UTC 05:00 은 서울 14:00 이다.
    expect(seoulHour('2026-08-24T05:00:00Z')).toBe(14);
    // UTC 13:00 은 서울 22:00 — 야간이다.
    expect(seoulHour('2026-08-24T13:00:00Z')).toBe(22);
  });
});

describe('planIssues — 보내기 전에 전부 보여 준다', () => {
  it('올바른 초안은 문제가 없다', () => {
    expect(planIssues(DRAFT)).toEqual([]);
  });

  it('🔴 예상 비용이 예산 상한을 넘으면 막는다', () => {
    const issues = planIssues({ ...DRAFT, expectedCostKrw: 90_000 });
    expect(issues.some((item) => item.includes('예산 상한'))).toBe(true);
  });

  it('메뉴를 안 고르면 막는다', () => {
    expect(planIssues({ ...DRAFT, menuIds: [] }).some((item) => item.includes('메뉴'))).toBe(true);
  });

  it('🔒 캠페인 초안이 없어도 막지 않는다 — 같은 제출 흐름이 만든다', () => {
    // 여기서 막으면 아무도 **첫** 발송안을 만들 수 없다. 처음에 그렇게 적었고,
    // 컴포넌트 테스트가 "호출 0건" 으로 잡았다.
    expect(planIssues({ ...DRAFT, campaignId: '' })).toEqual([]);
  });
});

describe('본문이 BFF 검증을 통과한다', () => {
  it('🔴 발송안', () => {
    const body = planPayload(DRAFT, 'campaign-plan-abc12345');
    expect(featureMutation('campaign-plan', body)).not.toBeNull();
    // 🔒 미리보기까지만 — 이 화면은 외부로 아무것도 보내지 않는다.
    expect(body.status).toBe('preview');
    expect((body.offer as Record<string, unknown>).menu_scope).toEqual(['menu:coffee']);
    expect((body.offer as Record<string, unknown>).message_fact_token).toBe('10%');
  });

  it('🔴 고객 세그먼트', () => {
    const body = segmentPayload({ storeId: STORE, name: '단골', minVisits: 3, frequencyCap: 1 });
    expect(featureMutation('customer-segment', body)).not.toBeNull();
  });

  it('🔴 캠페인 초안 — 심사 통과를 주장하지 않는다', () => {
    const body = campaignDraftPayload({
      storeId: STORE,
      segmentId: SEGMENT,
      name: '단골 캠페인',
      templateId: 'kakao-template-v1',
      message: '오늘 10% 혜택을 확인하세요.',
      frequencyCap: 1,
      idempotencyKey: 'campaign-draft-abc12345',
    });
    expect(featureMutation('campaign-draft', body)).not.toBeNull();
    expect(body.templateApproved).toBe(false);
    // 🔒 검증기도 `true` 를 받지 않는다 — 심사는 사람이 하는 외부 절차다.
    expect(featureMutation('campaign-draft', { ...body, templateApproved: true })).toBeNull();
  });

  it('🔒 양성 대조 — 검증기는 아무 본문이나 받지 않는다', () => {
    expect(featureMutation('customer-segment', { storeId: STORE })).toBeNull();
    expect(featureMutation('campaign-plan', { campaign_id: CAMPAIGN })).toBeNull();
  });
});

/**
 * 단위가 섞인 재고의 점주 확인 (P71-F040b).
 *
 * 🔴 백엔드는 확인 없이 만든 계획을 422 로 거절하고 이유 코드(`detail`)를 준다. BFF 는
 *    허용 목록에 있는 코드만 화면까지 전하고, 화면은 그 코드를 보고 확인 버튼을 보여 준다.
 *    코드가 목록에서 빠지면 점주는 *"입력을 확인해 주세요"* 한 줄만 보고 무엇을 해야 하는지
 *    알 수 없다.
 */
const FINGERPRINT = 'a'.repeat(64);

describe('단위 확인 요청 본문', () => {
  it('🔒 구성 지문과 확인 문장 코드만 싣는다 — 검증기가 받는 모양이다', () => {
    const body = unitAcknowledgementPayload(FINGERPRINT);
    expect(body).toEqual({
      unit_fingerprint: FINGERPRINT,
      statement: 'mixed_unit_inventory_reference_only',
    });
    expect(featureMutation('campaign-inventory-unit-acknowledgement', body)).toEqual(body);
  });

  it('🔒 검증기는 아무 본문이나 받지 않는다', () => {
    const kind = 'campaign-inventory-unit-acknowledgement';
    const body = unitAcknowledgementPayload(FINGERPRINT);
    expect(featureMutation(kind, { ...body, actorId: 'forged' })).toBeNull();
    expect(featureMutation(kind, { ...body, unit_fingerprint: 'not-a-hash' })).toBeNull();
    expect(featureMutation(kind, { ...body, statement: 'something_else' })).toBeNull();
    expect(featureMutation(kind, { statement: body.statement })).toBeNull();
  });
});

describe('발송안 거절 이유', () => {
  it('🔴 이유 코드 둘이 BFF 허용 목록에 있다 — 없으면 화면까지 오지 못한다', () => {
    expect(CAMPAIGN_PLAN_ERROR_DETAILS.has('inventory_unit_acknowledgement_required')).toBe(true);
    expect(CAMPAIGN_PLAN_ERROR_DETAILS.has('inventory_unit_composition_changed')).toBe(true);
  });

  it('확인이 필요하다는 코드와 구성이 바뀌었다는 코드를 구분한다', () => {
    expect(planFailureReason({ detail: 'inventory_unit_acknowledgement_required' })).toBe(
      'acknowledgement_required',
    );
    expect(planFailureReason({ detail: 'inventory_unit_composition_changed' })).toBe(
      'composition_changed',
    );
  });

  it('🔒 모르는 코드, 본문 없음, 다른 모양은 이유로 읽지 않는다', () => {
    expect(planFailureReason({ detail: 'invalid_growth_input' })).toBeNull();
    expect(planFailureReason({ code: 'manager_upstream_422' })).toBeNull();
    expect(planFailureReason(null)).toBeNull();
    expect(planFailureReason('inventory_unit_acknowledgement_required')).toBeNull();
  });
});

describe('참고용 표시', () => {
  it('단위별 수량을 단위 순서대로 한 줄로 말한다', () => {
    expect(mixedUnitSummary({ kg: 100, ea: 500 })).toBe('ea 500 · kg 100');
  });

  it('🔒 계획 응답이 참고용이라고 할 때만 참고용으로 읽는다', () => {
    expect(referenceOnlyOf({ inventory_reference_only: true })).toBe(true);
    expect(referenceOnlyOf({ inventory_reference_only: false })).toBe(false);
    expect(referenceOnlyOf({})).toBe(false);
    expect(referenceOnlyOf(null)).toBe(false);
    expect(referenceOnlyOf({ inventory_reference_only: 'true' })).toBe(false);
  });
});
