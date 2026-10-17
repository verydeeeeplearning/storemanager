import { describe, expect, it } from 'vitest';

import { featureMutation } from './manager-bff';
import {
  arrivalBody,
  arrivalIssues,
  arrivalOpen,
  attestationBody,
  attestationIssues,
  orderActionsOpen,
  recommendationBody,
  recommendationIssues,
  versionBody,
  versionIssues,
  type OrderProposalContext,
} from './order-actions';

/**
 * 발주안 쓰기 판정 (PLAN_54 C8 Phase 6).
 *
 * 🔴 주문·도착 기록은 줄마다 단위가 **판의 것과 글자까지** 같아야 하고, 판에 없는 sku 는
 *    `None != unit` 이라 역시 422 다. 그 422 는 화면에서 *"입력을 확인해 주세요"* 한
 *    줄이 되므로, 손으로 적게 두면 무엇이 틀렸는지 알 방법이 없다.
 */

const STORE = '22222222-2222-4222-8222-222222222222';

const CONTEXT: OrderProposalContext = {
  proposalVersion: 2,
  lines: [
    { sku: '원두-1kg', unit: 'kg', quantity: 40, unitCostKrw: 1000 },
    { sku: '컵-소', unit: '개', quantity: 200, unitCostKrw: 50 },
  ],
  exported: false,
  attested: false,
  arrived: false,
};

describe('무엇을 열 것인가', () => {
  it('🔴 판이 없으면 아무것도 열지 않는다 — 눌러 봐야 전부 422 다', () => {
    expect(orderActionsOpen({ ...CONTEXT, proposalVersion: null })).toBe(false);
    expect(orderActionsOpen({ ...CONTEXT, lines: [] })).toBe(false);
    expect(orderActionsOpen(null)).toBe(false);
    expect(orderActionsOpen(CONTEXT)).toBe(true);
  });

  it('🔒 주문했다고 적기 전에는 도착을 열지 않는다', () => {
    expect(arrivalOpen(CONTEXT)).toBe(false);
    expect(arrivalOpen({ ...CONTEXT, attested: true })).toBe(true);
  });
});

describe('새 판 — 수량만 고친다', () => {
  it('🔴 지금 판 번호를 그대로 싣는다 — 지어내면 409 다', () => {
    const body = versionBody(CONTEXT, { '원두-1kg': '50' }, 'order-version-abc12345');
    expect(body.expectedVersion).toBe(2);
  });

  it('🔴 단위와 원가는 판의 것이 그대로 간다 — 다르면 뒤의 기록이 전부 422 다', () => {
    const lines = versionBody(CONTEXT, { '원두-1kg': '50' }, 'k').itemLines as Record<
      string,
      unknown
    >[];
    expect(lines).toHaveLength(2);
    expect(lines[0]).toEqual({ sku: '원두-1kg', unit: 'kg', quantity: 50, unitCostKrw: 1000 });
    // 🔒 안 고친 줄은 원래 수량 그대로 — 빠뜨리면 그 품목이 발주안에서 사라진다.
    expect(lines[1]).toEqual({ sku: '컵-소', unit: '개', quantity: 200, unitCostKrw: 50 });
  });

  it('숫자가 아니면 막는다', () => {
    expect(versionIssues({ '원두-1kg': '많이' }).length).toBeGreaterThan(0);
    expect(versionIssues({ '원두-1kg': '50' })).toEqual([]);
  });

  it('🔴 본문이 BFF 검사를 통과한다', () => {
    expect(
      featureMutation('order-version', versionBody(CONTEXT, {}, 'order-version-abc12345')),
    ).not.toBeNull();
  });
});

describe('주문했다고 적기', () => {
  it('실제 주문에서 바꾼 줄만 원래 단위와 원가로 남긴다', () => {
    const body = attestationBody(CONTEXT, { reference: '전화 주문', orderedAt: '2026-08-23T14:00',
      expectedArrival: '', quantityEdits: { '원두-1kg': '5', '컵-소': '200' } }, 'actual-smaller');
    expect(body.editedLines).toEqual([{ sku: '원두-1kg', unit: 'kg', quantity: 5, unitCostKrw: 1000 }]);
    expect(featureMutation('order-manual-attestation', body)).not.toBeNull();
    expect(attestationIssues({ reference: '전화 주문', orderedAt: '2026-08-23T14:00',
      quantityEdits: { '원두-1kg': '1000001' } })).not.toEqual([]);
  });
  it('🔴 어디에 주문했는지가 없으면 막는다 — 접수증이 없으니 그 한 줄이 유일한 근거다', () => {
    const issues = attestationIssues({ reference: '', orderedAt: '2026-08-23T14:00' });
    expect(issues.some((item) => item.includes('어디에'))).toBe(true);
  });

  it('🔒 줄을 고치지 않았으면 빈 배열이다 — 복사해 실으면 "고쳤다" 는 기록이 된다', () => {
    const body = attestationBody(
      CONTEXT,
      { reference: '카톡 주문', orderedAt: '2026-08-23T14:00', expectedArrival: '' },
      'order-attestation-abc12345',
    );
    expect(body.editedLines).toEqual([]);
    expect(body.proposalVersion).toBe(2);
    // 선택 항목은 비었으면 아예 싣지 않는다(빈 문자열은 422 다).
    expect(Object.hasOwn(body, 'expectedArrival')).toBe(false);
  });

  it('도착 예정을 적으면 실린다', () => {
    const body = attestationBody(
      CONTEXT,
      {
        reference: '전화 주문',
        orderedAt: '2026-08-23T14:00',
        expectedArrival: '2026-08-25T09:00',
      },
      'order-attestation-abc12345',
    );
    expect(typeof body.expectedArrival).toBe('string');
  });

  it('🔴 본문이 BFF 검사를 통과한다', () => {
    const body = attestationBody(
      CONTEXT,
      { reference: '카톡 주문', orderedAt: '2026-08-23T14:00', expectedArrival: '' },
      'order-attestation-abc12345',
    );
    expect(featureMutation('order-manual-attestation', body)).not.toBeNull();
  });
});

describe('받았다고 적기', () => {
  const INPUT = {
    eventType: 'received',
    arrivedAt: '2026-08-25T09:00',
    evidenceRef: '거래명세서',
    received: { '원두-1kg': '40', '컵-소': '200' },
  };

  it('🔴 단위는 판의 것이 간다 — 손으로 적게 두면 100% 422 다', () => {
    const lines = arrivalBody(CONTEXT, INPUT, 'order-arrival-abc12345').receivedLines as Record<
      string,
      unknown
    >[];
    expect(lines).toEqual([
      { sku: '원두-1kg', unit: 'kg', quantity: 40 },
      { sku: '컵-소', unit: '개', quantity: 200 },
    ]);
  });

  it('🔒 비운 줄은 빼고 보낸다 — 일부만 받은 경우다', () => {
    const partial = { ...INPUT, eventType: 'partial', received: { '원두-1kg': '20' } };
    const lines = arrivalBody(CONTEXT, partial, 'k').receivedLines as Record<string, unknown>[];
    expect(lines).toHaveLength(1);
    expect(arrivalIssues({ ...partial, lines: CONTEXT.lines })).toEqual([]);
  });

  it('🔴 한 줄도 안 적으면 막는다 — 서버가 빈 목록을 거부한다', () => {
    const empty = { ...INPUT, received: {} };
    expect(
      arrivalIssues({ ...empty, lines: CONTEXT.lines }).some((item) => item.includes('한 줄')),
    ).toBe(true);
  });

  it('일부 입고의 소수 수량을 정수로 바꾸지 않는다', () => {
    const partial = { ...INPUT, eventType: 'partial', received: { '원두-1kg': '0.999999999' } };
    expect(arrivalIssues({ ...partial, lines: CONTEXT.lines })).toEqual([]);
    const body = arrivalBody(CONTEXT, partial, 'fractional-arrival');
    expect(body.receivedLines).toEqual([{ sku: '원두-1kg', unit: 'kg', quantity: '0.999999999' }]);
    expect(featureMutation('order-arrival', body)).toEqual(body);
  });

  it('근거를 안 적으면 막는다', () => {
    expect(
      arrivalIssues({ ...INPUT, evidenceRef: '  ', lines: CONTEXT.lines }).length,
    ).toBeGreaterThan(0);
  });

  it('🔴 본문이 BFF 검사를 통과한다', () => {
    expect(
      featureMutation('order-arrival', arrivalBody(CONTEXT, INPUT, 'order-arrival-abc12345')),
    ).not.toBeNull();
  });
});

describe('발주안 만들기', () => {
  const INPUT = {
    storeId: STORE,
    sku: '원두-1kg',
    name: '원두 1kg',
    onHandUnits: '4',
    dailyUsageUnits: '0.5',
    unitCostKrw: '1,000',
    leadTimeDays: 2,
    targetCoverDays: 3,
    asOf: '2026-08-23',
  };

  it('🔴 본문이 BFF 검사를 통과한다 — 이 문이 없어서 목록이 영원히 비었다', () => {
    const body = recommendationBody(INPUT, 'order-recommendation-abc12345');
    expect(featureMutation('order-recommendation', body)).not.toBeNull();
    expect(body.unitCostKrw).toBe(1000);
    // 🔒 하루 0.5개씩 나가는 품목도 받는다.
    expect(body.dailyUsageUnits).toBe(0.5);
  });

  it('덜 적은 채로는 보내지 않는다', () => {
    expect(recommendationIssues({ ...INPUT, dailyUsageUnits: '' }).length).toBeGreaterThan(0);
    expect(recommendationIssues({ ...INPUT, unitCostKrw: '' }).length).toBeGreaterThan(0);
    expect(recommendationIssues(INPUT)).toEqual([]);
  });

  it('🔒 양성 대조 — 검사기는 아무 본문이나 받지 않는다', () => {
    expect(featureMutation('order-recommendation', { storeId: STORE })).toBeNull();
    expect(featureMutation('order-arrival', { proposalVersion: 1 })).toBeNull();
  });
});

/**
 * ⚠️ **결과 판정·문구 테스트는 여기 없다** (2026-08-23, PLAN_54 x1). 그 규칙은
 *    `write-action.test.ts` 가 **주어 등록부 전체를 돌며** 확인한다 — 예전에는 파일마다
 *    자기 함수만 봤고, 그래서 나중에 생긴 문장 4벌은 아무도 확인하지 않았다. 함수 자체도
 *    없앴다(잘못된 문은 표시하지 않고 **없앤다**).
 */
