import { describe, expect, it } from 'vitest';

import {
  COUNTED_CONFIDENCE,
  MANUAL_SOURCE_MODE,
  amount,
  emptyPolicy,
  lineIssues,
  policyBody,
  policyIssues,
  policyPath,
  snapshotBody,
  snapshotIssues,
  stockAmount,
  type InventoryLineDraft,
  type PolicyDraft,
} from './inventory-entry';

/**
 * 재고·발주 규칙 입력 판정 (PLAN_54 C8 Phase 4).
 *
 * 🔴 백엔드는 어긋난 입력을 **422 하나**로 답하고 BFF 는 그것을 *"입력한 내용을 확인한
 *    뒤 다시 시도해 주세요"* 로 접는다. 품목 열 줄을 다 적은 뒤 그 한 줄을 받으면
 *    어느 줄이 틀렸는지 알 방법이 없다 — 그래서 화면이 줄 번호를 붙여 미리 잡는다.
 */

const STORE = '22222222-2222-4222-8222-222222222222';

const LINE: InventoryLineDraft = {
  sku: '원두-1kg',
  quantity: '4',
  unit: 'kg',
  dailyUsageUnits: '6',
  unitCostKrw: '1000',
};

describe('숫자 읽기', () => {
  it('쉼표를 넣어 적어도 읽는다', () => {
    expect(amount('1,000')).toBe(1000);
    expect(amount(' 0.5 ')).toBe(0.5);
  });

  it('🔒 빈 칸과 0 을 섞지 않는다 — 섞으면 "안 적었다" 가 "0개다" 가 된다', () => {
    expect(amount('')).toBeNull();
    expect(amount('   ')).toBeNull();
    expect(amount('0')).toBe(0);
  });

  it('숫자가 아니면 null', () => {
    expect(amount('네 개')).toBeNull();
  });
});

describe('재고 한 줄', () => {
  it('제대로 적은 줄은 문제가 없다', () => {
    expect(lineIssues(LINE)).toEqual([]);
  });

  it('🔒 하루 0.5개씩 나가는 품목도 받는다', () => {
    expect(lineIssues({ ...LINE, dailyUsageUnits: '0.5' })).toEqual([]);
  });

  it('무게·부피의 소수 수량을 반올림하지 않는다', () => {
    expect(lineIssues({ ...LINE, quantity: '4.5' })).toEqual([]);
    expect(stockAmount('0.999999999')).toBe('0.999999999');
    for (const raw of ['', '-1', '0.0000000001', '1000000000000.1', '1e3', 'Infinity']) {
      expect(stockAmount(raw)).toBeNull();
    }
    expect(stockAmount('1000000000000')).toBe(1_000_000_000_000);
  });

  it('🔴 경로를 깨뜨리는 품목 이름은 여기서 막는다', () => {
    // 재고에는 들어가는데 규칙은 영영 못 거는 품목이 생기면, 화면은 그 품목에 대해
    // 영원히 "규칙이 없습니다" 라고만 말한다.
    expect(lineIssues({ ...LINE, sku: '원두/1kg' }).some((item) => item.includes('/'))).toBe(true);
  });

  it('단위를 빼먹으면 말한다', () => {
    expect(lineIssues({ ...LINE, unit: '' }).some((item) => item.includes('단위'))).toBe(true);
  });
});

describe('스냅샷 전체', () => {
  it('🔴 어느 줄이 틀렸는지 번호로 말한다', () => {
    const issues = snapshotIssues([LINE, { ...LINE, sku: '우유', unit: '' }]);
    expect(issues.some((item) => item.startsWith('2번째 줄'))).toBe(true);
    expect(issues.some((item) => item.startsWith('1번째 줄'))).toBe(false);
  });

  it('🔴 같은 품목을 두 번 적으면 미리 막는다 — 서버의 422 는 어느 줄인지 말하지 않는다', () => {
    const issues = snapshotIssues([LINE, { ...LINE, quantity: '9' }]);
    expect(issues.some((item) => item.includes('두 번'))).toBe(true);
  });

  it('빈 목록은 한 마디로', () => {
    expect(snapshotIssues([])).toEqual(['품목을 한 줄 이상 적어 주세요.']);
  });

  it('본문은 손으로 넣었다는 사실을 그대로 기록한다', () => {
    const body = snapshotBody({
      storeId: STORE,
      observedAt: '2026-08-23T11:00:00+09:00',
      lines: [LINE],
      idempotencyKey: 'inventory-count-1',
    });
    expect(body.sourceMode).toBe(MANUAL_SOURCE_MODE);
    expect(body.sourceMode).toBe('USER_INPUT');
    const lines = body.lines as Record<string, unknown>[];
    expect(lines[0]).toEqual({
      sku: '원두-1kg',
      quantity: 4,
      unit: 'kg',
      dailyUsageUnits: 6,
      unitCostKrw: 1000,
      confidence: COUNTED_CONFIDENCE,
    });
  });

  it('실사에 포함된 이동 기준과 소수 수량을 보존한다', () => {
    const body = snapshotBody({ storeId: STORE, observedAt: '2026-10-16T00:00:00Z',
      lines: [{ ...LINE, quantity: '1.000000001' }], idempotencyKey: 'stock-count-new', ledgerRevision: 7 });
    expect(body).toMatchObject({ snapshotBasis: 'physical_count', expectedLedgerRevision: 7,
      lines: [{ quantity: '1.000000001' }] });
  });

  it('🔒 쉼표를 넣어 적은 원가도 숫자로 나간다', () => {
    const body = snapshotBody({
      storeId: STORE,
      observedAt: '2026-08-23T11:00:00+09:00',
      lines: [{ ...LINE, unitCostKrw: '12,000' }],
      idempotencyKey: 'inventory-count-2',
    });
    expect((body.lines as Record<string, unknown>[])[0].unitCostKrw).toBe(12000);
  });
});

describe('발주 규칙', () => {
  const DRAFT: PolicyDraft = { ...emptyPolicy('원두-1kg', 'kg'), supplierId: '동네 유통' };

  it('기본값은 그대로 저장할 수 있다 — 처음 여는 화면이 빨간 채로 시작하지 않는다', () => {
    expect(policyIssues(DRAFT)).toEqual([]);
  });

  it('🔴 한 묶음 0 은 막는다 — 0 으로 나누는 계산이 된다', () => {
    expect(policyIssues({ ...DRAFT, packSize: '0' }).some((item) => item.includes('묶음'))).toBe(
      true,
    );
  });

  it('공급처를 빼먹으면 말한다', () => {
    expect(policyIssues({ ...DRAFT, supplierId: '' }).length).toBeGreaterThan(0);
  });

  it('신선도는 1시간 이상', () => {
    expect(policyIssues({ ...DRAFT, freshnessMaxHours: '0' }).length).toBeGreaterThan(0);
  });

  it('🔴 첫 등록의 버전은 0 이다 — 지어내면 두 번째 저장부터 전부 409 다', () => {
    expect(DRAFT.expectedVersion).toBe(0);
    const body = policyBody(DRAFT, STORE, 'inventory-policy-1');
    expect(body.expectedVersion).toBe(0);
    expect(policyBody({ ...DRAFT, expectedVersion: 3 }, STORE, 'k').expectedVersion).toBe(3);
  });

  it('🔒 경로를 조립하지 않고 통째로 만든다 — 조립하면 부르는 곳을 아무도 못 찾는다', () => {
    expect(policyPath('원두-1kg')).toBe(`/api/inventory/policies/${encodeURIComponent('원두-1kg')}`);
    expect(policyPath('  원두-1kg  ')).toBe(policyPath('원두-1kg'));
  });
});

/**
 * ⚠️ **결과 판정·문구 테스트는 여기 없다** (2026-08-23, PLAN_54 x1). 그 규칙은
 *    `write-action.test.ts` 가 **주어 등록부 전체를 돌며** 확인한다 — 예전에는 파일마다
 *    자기 함수만 봤고, 그래서 나중에 생긴 문장 4벌은 아무도 확인하지 않았다. 함수 자체도
 *    없앴다(잘못된 문은 표시하지 않고 **없앤다**).
 */
