import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import {
  VOCAB_FOR_TEST,
  campaignReasonLabel,
  excludedCostLabel,
  formulaInputLabel,
  inventoryWarningLabel,
  costBasisLabel,
  evidenceRefLabel,
  marginFieldLabel,
  roundingReasonLabel,
  storeFactLabel,
} from '@/lib/feature-vocab';

/**
 * 기능 5+ 화면의 내부 어휘가 **정본과 같은 집합인가** (2026-08-21).
 *
 * 🔴 왜 필요한가: 이 화면들은 원래 403 이라 본문이 보이지 않았고, 그래서
 *    `annual_revenue_krw`·`settlement_adjustments` 같은 **내부 식별자가 그대로** 실려
 *    있었다. 신원 고정을 풀어 화면이 열리자 그것이 사용자 문장이 됐다.
 *
 * 🔒 라벨 표는 백엔드 어휘의 **사본**이다. 사본은 표류한다 — 그리고 표류의 증상은 오류가
 *    아니라 *"확인이 필요합니다 (foo_missing)"* 라는 **렌더에 성공하는 문장**이다.
 *    그래서 파이썬 원본을 읽어 대조한다(`feature-flags.test.ts` 와 같은 방식).
 *
 * ⚠️ 대조 대상은 **바깥에서 읽는다.** 센서가 어휘를 스스로 재구성하면 그것은 검사가 아니라
 *    정의가 된다.
 */

const ROOT = join(process.cwd(), '..');
const finance = readFileSync(join(ROOT, 'src/infrastructure/api/finance.py'), 'utf8');
const grants = readFileSync(join(ROOT, 'src/infrastructure/api/grants.py'), 'utf8');

/** `NAME = (\n  "a",\n  "b",\n)` 형태의 튜플에서 문자열을 뽑는다. */
function tupleOf(source: string, name: string): string[] {
  const start = source.indexOf(`${name} = (`);
  if (start < 0) throw new Error(`${name} 를 정본에서 찾지 못했다`);
  const end = source.indexOf('\n)', start);
  if (end < 0) throw new Error(`${name} 블록의 끝을 찾지 못했다`);
  return [...source.slice(start, end).matchAll(/"([a-z][a-z0-9_]*)"/g)].map((m) => m[1]);
}

describe('마진 — 제외된 비용 어휘', () => {
  const excluded = tupleOf(finance, '_EXCLUDED_COSTS');

  it('정본 추출이 비어 있지 않다 (공허한 통과 방지)', () => {
    expect(excluded.length).toBeGreaterThanOrEqual(8);
    expect(excluded).toContain('settlement_adjustments');
  });

  it('🔒 웹 라벨 표가 정본과 정확히 같은 집합이다', () => {
    expect(Object.keys(VOCAB_FOR_TEST.excludedCosts).sort()).toEqual([...excluded].sort());
  });

  it('전부 한글로 번역돼 있다 — 하나라도 빠지면 그 항목만 영문으로 샌다', () => {
    for (const cost of excluded) {
      expect(excludedCostLabel(cost), cost).not.toContain(cost);
      expect(excludedCostLabel(cost), cost).toMatch(/[가-힣]/);
    }
  });

  it('제외된 **메뉴**는 비용 어휘가 아니다', () => {
    expect(excludedCostLabel('menu:abc-123')).toBe('일부 메뉴 제외');
  });
});

describe('지원사업 — 매장 정보 어휘', () => {
  // `DossierFactField = Literal["biz_type", …]` 에서 뽑는다.
  const facts = [
    ...(campaignSafe(grants, 'DossierFactField = Literal[') ?? '').matchAll(/"([a-z_]+)"/g),
  ].map((m) => m[1]);

  it('정본 추출이 비어 있지 않다 (공허한 통과 방지)', () => {
    expect(facts.length).toBe(4);
    expect(facts).toContain('annual_revenue_krw');
  });

  it('🔒 웹 라벨 표가 정본과 정확히 같은 집합이다', () => {
    expect(Object.keys(VOCAB_FOR_TEST.storeFacts).sort()).toEqual([...facts].sort());
  });

  it('전부 한글로 번역돼 있다', () => {
    for (const fact of facts) {
      expect(storeFactLabel(fact), fact).not.toContain(fact);
      expect(storeFactLabel(fact), fact).toMatch(/[가-힣]/);
    }
  });
});

/**
 * 🔴 **이 블록은 Python 센서로 옮겼다** (PLAN_54 C7 Phase 1).
 *
 * 여기서는 캐페인 사유를 `campaign_opportunity.py` **소스에 정규식을 대서** 뽑았다
 * (`required = {` 안의 `"key":` 들 + `append("...")` 들). 그 방식은 **리팩터 한 번에
 * 실명한다** — 사유 코드를 상수 목록으로 묶자 `required = {` 가 사라졌고, 정본
 * 추출이 11개 → 0개로 줄어 두 테스트가 한꺼번에 빨개졌다(실측 2026-08-23).
 *
 * 🥇 대체본은 더 강하다: `test/harness/test_campaign_vocabulary_parity.py` 는 정규식이
 *    아니라 **진짜 함수를 모든 분기로 돌려** 방출된 코드를 모은다. 계산식이 바뀌면
 *    그대로 따라오고, 양방향(누락·지어낸 코드) 다 본다. 뷰테이션 5종으로 확인했다.
 */

describe('🔴 근거 참조 어휘 (PLAN_56 Phase 2)', () => {
  /*
    🔴 마진 상세가 `원가 근거` 자리에 `menu_cost:c93d3fef-…-825b0a7c52dc` 를 그대로
       찍고 있었다(실측 2026-08-25 캡처). 이 레포는 **같은 규칙을 이미 적어 뒀다** —
       바로 아래 `marginFieldLabel` 이 *"행 id 를 문장에 싣지 않는다"* 를 지킨다.
       새 화면이 그 규칙을 몰랐을 뿐이다.

    🔒 짧게 줄인 id 도 싣지 않는다. 점주에게 의미가 없다는 것이 규칙의 이유이고,
       여섯 글자로 줄여도 의미가 생기지는 않는다.
  */

  it('🔒 행 id 를 싣지 않고 무엇의 기록인지만 말한다', () => {
    const ref = 'menu_cost:c93d3fef-5413-54a6-8ee4-825b0a7c52dc';
    expect(evidenceRefLabel(ref)).toMatch(/[가-힣]/);
    expect(evidenceRefLabel(ref)).not.toContain('c93d3fef');
    expect(evidenceRefLabel(ref)).not.toContain('menu_cost');
  });

  it('🔒 기준과 근거가 **같은 말이 되지 않는다**', () => {
    /*
      🔴 화면이 `원가 기준 — 레시피` / `원가 근거 — menu_cost:…` 을 나란히 그려
         스스로 모순돼 보였다. 근거 참조는 기준이 무엇이든 항상 `menu_cost:` 다.
    */
    expect(costBasisLabel('recipe')).not.toContain('메뉴 원가');
    expect(costBasisLabel('recipe')).toMatch(/[가-힣]/);
    expect(costBasisLabel('menu_cost')).toMatch(/[가-힣]/);
    expect(costBasisLabel('menu_cost')).not.toBe(costBasisLabel('recipe'));
    // 🔒 모르는 값은 감추지 않는다.
    expect(costBasisLabel('brand_new_basis')).toContain('brand_new_basis');
  });

  it('기록이 없으면 없다고 말한다 (빈 칸이 아니라)', () => {
    expect(evidenceRefLabel('')).toBe('기록 없음');
  });

  it('🔒 모르는 출처는 **종류만** 남기고 id 는 버린다', () => {
    // 조용히 버리면 무엇을 근거로 삼았는지가 사라진다 — 종류는 남긴다.
    const label = evidenceRefLabel('brand_new_source:8f14e45f-ceea-467a-9575-4b4b4b4b4b4b');
    expect(label).toContain('brand_new_source');
    expect(label).not.toContain('8f14e45f');
  });
});

describe('마진 — 없는 입력 어휘', () => {
  /** `missing.append(f"sales.row:{…}` / `missing.append("sales")` 양쪽을 본다. */
  const appended = [...finance.matchAll(/missing\.append\(f?"([a-z_]+)[.:"]/g)].map((m) => m[1]);

  it('정본 추출이 비어 있지 않다 (공허한 통과 방지)', () => {
    expect(new Set(appended)).toEqual(new Set(['sales', 'menu_cost', 'recipe_or_menu_cost']));
  });

  it('🔒 행 id 가 붙는 형태도 한글로 떨어진다 — 통째 대조는 영원히 안 맞는다', () => {
    const rowScoped = 'sales.row:8f14e45f-ceea-467a-9575-4b4b4b4b4b4b.menu_id_or_units_sold';
    expect(marginFieldLabel(rowScoped)).toMatch(/[가-힣]/);
    // 🔒 행 id 를 문장에 싣지 않는다 — 점주에게 의미가 없다.
    expect(marginFieldLabel(rowScoped)).not.toContain('8f14e45f');
  });

  it('단순 형태도 한글이다', () => {
    expect(marginFieldLabel('sales')).toMatch(/[가-힣]/);
    expect(marginFieldLabel('sales')).not.toBe('sales');
  });

  it('🔒 모르는 값은 감추지 않고 원문을 남긴다', () => {
    // 조용히 버리면 무엇이 막고 있는지 사라지고, 빈 화면과 구별되지 않는다.
    expect(marginFieldLabel('brand_new_field')).toContain('brand_new_field');
    expect(campaignReasonLabel('brand_new_reason')).toContain('brand_new_reason');
    expect(storeFactLabel('brand_new_fact')).toContain('brand_new_fact');
  });
});

/** 블록의 시작부터 닫는 줄까지 — 못 찾으면 `null` 이라 위 "공허한 통과 방지"가 잡는다. */
function campaignSafe(source: string, marker: string): string | null {
  const start = source.indexOf(marker);
  if (start < 0) return null;
  const end = source.indexOf('\n    }', start);
  return source.slice(start, end < 0 ? source.indexOf(']', start) + 1 : end);
}


/**
 * 물건 — 재고가 **왜 막혔는지**, 발주 수량이 **어떻게 나왔는지** (PLAN_54 C8 Phase 1).
 *
 * 🔴 어휘 집합의 대조는 파이썬 쪽 센서
 *    (`test/harness/test_contract_enum_label_parity.py`)가 한다. 여기서는 **함수가
 *    실제로 무엇을 돌려주는지** 를 본다 — 집합이 맞아도 조각을 못 가르면 무의미하다.
 */
describe('재고 사정·계산 근거', () => {
  it('재고 경고는 각각 다른 문장으로 사유를 구별한다', () => {
    const said = Object.keys(VOCAB_FOR_TEST.inventoryWarnings).map(inventoryWarningLabel);
    expect(new Set(said).size).toBe(Object.keys(VOCAB_FOR_TEST.inventoryWarnings).length);
    for (const line of said) expect(line).toMatch(/[가-힣]/);
    // 🔒 **정책이 없다고 말하는 코드는 하나뿐이다.** 나머지는 정책이 있는데도
    //    막힌 경우라, 같은 문장을 쓰면 점주가 이미 있는 정책을 다시 만들러 간다.
    for (const [code, line] of Object.entries(VOCAB_FOR_TEST.inventoryWarnings)) {
      if (code === 'policy_missing') continue;
      expect(line).not.toContain('정책이 없');
    }
  });

  it('계산 근거 네 칸이 전부 한글이다', () => {
    for (const key of Object.keys(VOCAB_FOR_TEST.formulaInputs)) {
      expect(formulaInputLabel(key)).toMatch(/[가-힣]/);
      expect(formulaInputLabel(key)).not.toBe(key);
    }
  });

  it('🔴 반올림 근거는 조각을 갈라 읽는다 — 통째로는 영원히 안 맞는다', () => {
    const said = roundingReasonLabel('pack_size=10;min_order_qty=20');
    expect(said).toContain('한 묶음 수량 10');
    expect(said).toContain('최소 주문 수량 20');
    expect(said).not.toContain('pack_size');
  });

  it('옛 경로의 통짜 코드도 사람 말이 된다', () => {
    expect(roundingReasonLabel('legacy_unpacked_recommendation')).toMatch(/[가-힣]/);
    expect(roundingReasonLabel('legacy_unpacked_recommendation')).not.toContain('legacy');
  });

  it('🔒 모르는 값은 감추지 않고 원문을 남긴다', () => {
    expect(inventoryWarningLabel('brand_new_warning')).toContain('brand_new_warning');
    expect(formulaInputLabel('brand_new_input')).toContain('brand_new_input');
    // 조각 모양이지만 모르는 키 → 키를 남긴다.
    expect(roundingReasonLabel('brand_new_factor=3')).toContain('brand_new_factor');
    // 조각도 통짜도 아닌 값 → 통째로 남긴다.
    expect(roundingReasonLabel('무슨소리')).toContain('무슨소리');
  });
});
