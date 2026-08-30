import { describe, expect, it } from 'vitest';

import {
  entryFailureMessage,
  fixedCostBlockers,
  fixedCostBody,
  mergeBlockers,
  menuCostBlockers,
  menuCostBody,
  salesBlockers,
  salesBody,
  salesIdempotencyKey,
  variableCostBlockers,
  variableCostBody,
  variableCostIsEmpty,
} from '@/lib/margin-entry';

/**
 * 매출·원가 직접 입력의 판정 (PLAN_54 C2 Phase 4).
 *
 * 🔴 마진 화면의 빈 상태가 오래 *"POS 연동 또는 직접 입력"* 이라 말했는데 그 길이
 *    막혀 있었다 — 백엔드도 화면도 없었다.
 */

const COST = { menuId: 'm1', name: '아메리카노', unitCost: '1200', sellPrice: '4500' };
const SALE = { menuId: 'm1', units: '10' };

describe('원가 입력 판정', () => {
  it('갖춰지면 막지 않는다', () => {
    expect(menuCostBlockers(COST)).toEqual([]);
  });

  it('🔒 빈 칸은 0 이 아니다 — "입력하지 않음"과 "0원"을 섞지 않는다', () => {
    // `Number('')` 이 0 이라 그냥 받으면 원가 0원이 조용히 저장된다.
    const blockers = menuCostBlockers({ ...COST, unitCost: '' });
    expect(blockers.map((item) => item.field)).toEqual(['unitCost']);
  });

  it('숫자가 아니면 막는다', () => {
    expect(menuCostBlockers({ ...COST, sellPrice: '4,500' })).toHaveLength(1);
    expect(menuCostBlockers({ ...COST, sellPrice: '-100' })).toHaveLength(1);
    expect(menuCostBlockers({ ...COST, sellPrice: '1.5' })).toHaveLength(1);
  });

  it('🔒 원가가 판매가보다 높아도 막지 않는다 — 그게 바로 "적자" 다', () => {
    // 여기서 막으면 적자 메뉴를 기록할 수 없고, 화면은 적자를 영영 못 보여준다.
    expect(menuCostBlockers({ ...COST, unitCost: '9000', sellPrice: '4500' })).toEqual([]);
  });

  it('0원 원가는 허용한다 — 증정 메뉴가 있다', () => {
    expect(menuCostBlockers({ ...COST, unitCost: '0' })).toEqual([]);
  });

  it('막힌 초안은 본문을 만들지 않는다', () => {
    expect(menuCostBody({ ...COST, name: '  ' }, 'store-1', '2026-08-22')).toBeNull();
  });

  it('본문은 앞뒤 공백을 지우고 숫자로 보낸다', () => {
    expect(menuCostBody({ ...COST, menuId: ' m1 ' }, 'store-1', '2026-08-22')).toEqual({
      store_id: 'store-1',
      menu_id: 'm1',
      name: '아메리카노',
      unit_cost_krw: 1200,
      sell_price_krw: 4500,
      effective_from: '2026-08-22',
    });
  });
});

describe('판매량 입력 판정', () => {
  it('갖춰지면 막지 않는다', () => {
    expect(salesBlockers(SALE)).toEqual([]);
  });

  it('🔒 0개 판매는 기록할 것이 없다', () => {
    expect(salesBlockers({ ...SALE, units: '0' })).toHaveLength(1);
  });

  it('음수는 마진표를 조용히 틀리게 한다', () => {
    expect(salesBlockers({ ...SALE, units: '-3' })).toHaveLength(1);
  });

  it('본문에 금액이 들어가지 않는다 — 마진은 설정 판매가 × 수량이다', () => {
    const body = salesBody(SALE, 'store-1', '2026-08-22', 'key-1234567');
    expect(body).not.toBeNull();
    expect(Object.keys(body!)).not.toContain('amount');
    expect(Object.keys(body!)).not.toContain('amount_krw');
  });
});

describe('멱등키', () => {
  it('🔴 같은 입력은 같은 키다 — 무작위 키를 쓰면 두 번 눌러 매출이 두 배가 된다', () => {
    expect(salesIdempotencyKey('s1', '2026-08-22', 'm1')).toBe(
      salesIdempotencyKey('s1', '2026-08-22', 'm1'),
    );
  });

  it('🔒 수량은 키에 들어가지 않는다 — 정정은 409 로 드러나야 한다', () => {
    // 수량을 키에 넣으면 고쳐 보낼 때마다 **새 행**이 되어 합계가 부푼다.
    expect(salesIdempotencyKey('s1', '2026-08-22', 'm1')).not.toContain('10');
  });

  it('매장·날짜·메뉴가 다르면 다른 키다', () => {
    const base = salesIdempotencyKey('s1', '2026-08-22', 'm1');
    expect(salesIdempotencyKey('s2', '2026-08-22', 'm1')).not.toBe(base);
    expect(salesIdempotencyKey('s1', '2026-08-23', 'm1')).not.toBe(base);
    expect(salesIdempotencyKey('s1', '2026-08-22', 'm2')).not.toBe(base);
  });

  it('공백은 키를 가르지 않는다', () => {
    expect(salesIdempotencyKey('s1', '2026-08-22', ' m1 ')).toBe(
      salesIdempotencyKey('s1', '2026-08-22', 'm1'),
    );
  });

  it('백엔드 하한(8자)을 넘는다', () => {
    expect(salesIdempotencyKey('s', 'd', 'm').length).toBeGreaterThanOrEqual(8);
  });
});

describe('실패 문구', () => {
  it('🔒 영구 차단과 일시 장애를 같은 말로 하지 않는다', () => {
    expect(entryFailureMessage(403)).not.toContain('잠시 후');
    expect(entryFailureMessage(401)).toContain('로그인');
    expect(entryFailureMessage(503)).toContain('잠시 후');
  });

  it('409 는 재시도가 아니라 **이미 다른 값이 있다**는 사실이다', () => {
    expect(entryFailureMessage(409)).toContain('이미');
    expect(entryFailureMessage(409)).not.toContain('다시 시도');
  });
});

describe('판정 합치기', () => {
  it('🔴 같은 칸을 두 번 말하지 않는다 — 두 판정이 둘 다 메뉴 코드를 본다', () => {
    const merged = mergeBlockers(
      menuCostBlockers({ menuId: '', name: '', unitCost: '', sellPrice: '' }),
      salesBlockers({ menuId: '', units: '' }),
    );
    const fields = merged.map((item) => item.field);
    expect(new Set(fields).size).toBe(fields.length);
    expect(fields.filter((field) => field === 'menuId')).toHaveLength(1);
  });

  it('먼저 나온 문구를 남긴다', () => {
    const merged = mergeBlockers(
      [{ field: 'menuId', reason: '앞' }],
      [{ field: 'menuId', reason: '뒤' }],
    );
    expect(merged).toEqual([{ field: 'menuId', reason: '앞' }]);
  });

  it('막을 것이 없으면 빈 배열이다', () => {
    expect(mergeBlockers([], [])).toEqual([]);
  });
});

/**
 * 변동비·고정비 입력 (PLAN_56 Phase 3 · 항목 3.9·3.10).
 *
 * 🔴 **빈 칸은 0원이 아니다.** 그것이 이 두 판정이 지키는 전부다.
 */
describe('variableCost — 재료비 말고 더 나가는 돈', () => {
  const FILLED = { packaging: '300', supplies: '120', other: '0' };

  it('🔴 셀 다 비었으면 **안 적은 것**이다 — 막지도, 보내지도 않는다', () => {
    const empty = { packaging: '', supplies: '', other: '' };
    expect(variableCostIsEmpty(empty)).toBe(true);
    expect(variableCostBlockers(empty)).toEqual([]);
    expect(variableCostBody(empty, 'm1', 'store-1', '2026-08-25')).toBeNull();
  });

  it('🔴 하나라도 적으면 **나머지도 요구한다** (빈 칸을 0으로 약속하지 않는다)', () => {
    // ⚠️ 조용히 0을 채우면 *"포장비가 안 드는 메뉴"* 라는 없는 사실이 저장된다.
    const partial = { packaging: '300', supplies: '', other: '' };
    const fields = variableCostBlockers(partial).map((blocker) => blocker.field);
    expect(fields).toEqual(['supplies', 'other']);
    expect(variableCostBlockers(partial)[0].reason).toContain('0 을 적습니다');
  });

  it('🔒 음수와 숫자 아닌 것을 거부한다', () => {
    expect(variableCostBlockers({ ...FILLED, packaging: '-1' })).toHaveLength(1);
    expect(variableCostBlockers({ ...FILLED, supplies: '300원' })).toHaveLength(1);
  });

  it('다 적었으면 몸통을 만든다', () => {
    expect(variableCostBody(FILLED, ' m1 ', 'store-1', '2026-08-25')).toEqual({
      store_id: 'store-1',
      menu_id: 'm1',
      packaging_krw: 300,
      supplies_krw: 120,
      other_krw: 0,
      effective_from: '2026-08-25',
    });
  });

  it('🔒 메뉴 코드가 없으면 보내지 않는다 — 주인 없는 변동비는 쓸 데가 없다', () => {
    expect(variableCostBody(FILLED, '   ', 'store-1', '2026-08-25')).toBeNull();
  });
});

describe('fixedCost — 얼마를 팔아야 남나', () => {
  it('월 고정비만 있어도 보낼 수 있고, 영업일수는 `null` 로 나간다', () => {
    // 🔒 0 을 보내면 상류가 거부한다(1~31). "안 적음" 은 `null` 이다.
    expect(fixedCostBody({ monthly: '6000000', operatingDays: '' }, 'store-1', '2026-08-25'))
      .toEqual({
        store_id: 'store-1',
        monthly_fixed_cost_krw: 6_000_000,
        operating_days_per_month: null,
        effective_from: '2026-08-25',
      });
  });

  it('영업일수를 적으면 그대로 실린다', () => {
    const body = fixedCostBody({ monthly: '6000000', operatingDays: '25' }, 's', '2026-08-25');
    expect(body?.operating_days_per_month).toBe(25);
  });

  it('🔴 월 고정비가 비었으면 막는다 — 0원으로 대신하지 않는다', () => {
    // 0원 고정비는 손익분기를 0원으로 만들어 *"이미 흑자"* 라는 거짓이 된다.
    expect(fixedCostBlockers({ monthly: '', operatingDays: '' })).toHaveLength(1);
    expect(fixedCostBody({ monthly: '', operatingDays: '' }, 's', '2026-08-25')).toBeNull();
  });

  it('🔒 영업일수는 1~31 밖을 거부한다', () => {
    expect(fixedCostBlockers({ monthly: '6000000', operatingDays: '0' })).toHaveLength(1);
    expect(fixedCostBlockers({ monthly: '6000000', operatingDays: '32' })).toHaveLength(1);
    expect(fixedCostBlockers({ monthly: '6000000', operatingDays: '31' })).toEqual([]);
  });
});
