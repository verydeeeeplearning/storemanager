import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import {
  VOCAB_FOR_TEST,
  campaignReasonLabel,
  excludedCostLabel,
  marginFieldLabel,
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
const campaign = readFileSync(
  join(ROOT, 'src/domain/services/campaign_opportunity.py'),
  'utf8',
);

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

describe('캠페인 — 판정 사유 어휘', () => {
  /** `required = { "forecast_quality": …, }` 의 키 + 각 분기가 append 하는 리터럴. */
  const requiredKeys = [
    ...(campaignSafe(campaign, 'required = {') ?? '').matchAll(/"([a-z_]+)":/g),
  ].map((m) => `${m[1]}_missing`);
  const appended = [...campaign.matchAll(/append\("([a-z_]+)"\)/g)].map((m) => m[1]);
  /** `CampaignOpportunityDecision(\n  "...",\n  ("reason",)` 형태의 단일 사유. */
  const inlined = [...campaign.matchAll(/\(\s*"([a-z_]+)",\s*\)/g)].map((m) => m[1]);
  const reasons = [...new Set([...requiredKeys, ...appended, ...inlined])];

  it('정본 추출이 비어 있지 않다 (공허한 통과 방지)', () => {
    expect(requiredKeys.length).toBe(11);
    expect(appended.length).toBeGreaterThanOrEqual(9);
    expect(reasons).toContain('forecast_quality_missing');
    expect(reasons).toContain('quiet_hours_blocked');
    expect(reasons).toContain('demand_gap_below_threshold');
  });

  it('🔒 정본의 모든 사유에 한글 라벨이 있다', () => {
    const untranslated = reasons.filter((reason) => campaignReasonLabel(reason).includes(reason));
    expect(
      untranslated,
      `한글 라벨이 없어 내부 식별자가 그대로 노출된다:\n  ${untranslated.join('\n  ')}`,
    ).toEqual([]);
  });

  it('🔒 웹 표에 정본에 없는 사유를 지어내지 않았다', () => {
    const invented = Object.keys(VOCAB_FOR_TEST.campaignReasons).filter(
      (key) => !reasons.includes(key),
    );
    expect(invented, `정본에 없는 사유: ${invented.join(' · ')}`).toEqual([]);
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
