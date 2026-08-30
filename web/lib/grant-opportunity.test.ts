import { describe, expect, it } from 'vitest';

import { parseGrantOpportunity } from './grant-opportunity';

/**
 * 공고 상세 (PLAN_54 C9 Phase 4).
 *
 * 픽스처의 모양은 `grants.py` 의 `GrantOpportunityDTO` 에서 가져왔다.
 */

const DATA = {
  opportunity_id: '2f7f0b3c-0f2f-4a3a-8c6f-1a2b3c4d5e6f',
  external_id: 'PBLN-2026-0001',
  title: '소상공인 경영개선 지원',
  source: '기업마당',
  source_type: 'government_portal',
  trust_level: 'official',
  source_url: 'https://www.bizinfo.go.kr/web/lay1/bbs/S1T122C128/AS/74/view.do',
  source_version: 'a'.repeat(64),
  apply_start: '2026-08-01',
  apply_end: '2026-08-28',
  deadline: '2026-08-28',
  eligibility_facts: { biz_type: 'food', region: null },
  confidence: 0.87,
  observed_at: '2026-08-22T01:00:00+00:00',
  stale_after: '2026-09-21T01:00:00+00:00',
  is_stale: false,
  citations: ['https://www.bizinfo.go.kr/web/lay1/bbs/S1T122C128/AS/74/view.do'],
  preparation_allowed: true,
  preparation_block_reasons: [],
  submission_capability: 'USER_MANUAL_ONLY',
  external_effect_count: 0,
};

function parse(extra: Record<string, unknown> = {}) {
  return parseGrantOpportunity({ data: { ...DATA, ...extra } });
}

function facts(extra: Record<string, unknown> = {}) {
  return Object.fromEntries((parse(extra)!.facts ?? []).map((fact) => [fact.label, fact.value]));
}

describe('공고 상세', () => {
  it('제목이 제목 자리에 온다 — 목록과 달리 여기는 자유 문구 제목이 있다', () => {
    expect(parse()!.kind).toBe('소상공인 경영개선 지원');
    expect(parse()!.id).toBe(DATA.opportunity_id);
  });

  it('🔴 준비 가능 여부가 상태다 — 요건 판정은 이 봉투에 없다', () => {
    expect(parse()!.stateCode).toBe('preparation_allowed');
    expect(parse({ preparation_allowed: false })!.stateCode).toBe('preparation_blocked');
    expect(parse({ preparation_allowed: false })!.state).toMatch(/없습니다|없다/);
  });

  it('🔒 `version` 은 null 이다 — 이 화면에는 쓰기가 없다', () => {
    // 0 을 넣으면 낙관적 잠금을 가진 것처럼 보여 다음 사람이 그 값으로 쓰기를 만든다.
    expect(parse()!.version).toBeNull();
  });

  it('마감과 접수 기간을 **둘 다** 싣는다 — 원문에 적힌 것을 화면에서 찾을 수 있어야 한다', () => {
    const said = facts();
    expect(said['마감']).toMatch(/2026/);
    expect(said['접수 기간']).toBe('2026-08-01 ~ 2026-08-28');
  });

  it('🔒 하이픈이 아닌 마감 원문도 지우지 않는다 (C9 Phase 1 과 같은 사실)', () => {
    // `20260828` 로 오는 공고가 실재한다. 날짜로 못 읽어도 원문은 남긴다.
    expect(facts({ apply_end: '20260828', deadline: null })['접수 기간']).toContain('20260828');
    expect(facts({ apply_end: '20260828', deadline: null })['마감']).toBeUndefined();
  });

  it('🔴 `eligibility_facts` 는 **공고가 요구하는 조건**이지 매장 사실이 아니다', () => {
    const said = facts();
    expect(said['공고 조건 — 업종']).toBe('food');
    // null 은 "정보 없음" 이 아니라 **공고가 제한하지 않는다** 는 뜻이다.
    expect(said['공고 조건 — 지역']).toBe('제한 없음');
  });

  it('막힌 이유가 사람 말로 온다', () => {
    const said = facts({
      preparation_allowed: false,
      preparation_block_reasons: ['deadline_passed', 'source_stale_or_unversioned'],
    });
    expect(said['막힌 이유']).toMatch(/[가-힣]/);
    expect(said['막힌 이유']).not.toContain('deadline_passed');
  });

  it('🔴 접수하러 갈 곳을 준다', () => {
    expect(parse()!.sourceLink?.href).toBe(DATA.source_url);
  });

  it('🔒 `javascript:` 는 링크가 아니라 실행이다 — 인용으로도 새지 않는다', () => {
    const bad = parse({ source_url: 'javascript:alert(1)', citations: ['javascript:alert(2)'] });
    expect(bad!.sourceLink).toBeNull();
  });

  it('🔒 원문 링크가 없으면 인용 첫 줄로 떨어진다 — 갈 곳을 아예 안 주지는 않는다', () => {
    const only = parse({ source_url: '', citations: ['https://example.gov/notice'] });
    expect(only!.sourceLink?.href).toBe('https://example.gov/notice');
  });

  it('🔴 "하지 않는 일" 은 **읽어서** 낸다 — 비어 있으면 "제한 없음" 으로 읽힌다', () => {
    const said = parse()!.limits;
    expect(said.length).toBeGreaterThan(0);
    expect(said.join(' ')).toMatch(/직접/);
    // 계약이 바뀌면 옛 약속을 계속 말하지 않는다.
    const widened = parse({ submission_capability: 'AUTO_SUBMIT' })!.limits;
    expect(widened.join(' ')).not.toMatch(/대신 제출하지 않습니다/);
    expect(widened.join(' ')).toMatch(/확인하지 못했습니다/);
  });

  it('🔒 준비가 막혔으면 그 사실이 한계 목록에도 남는다', () => {
    expect(parse({ preparation_allowed: false })!.limits.join(' ')).toMatch(/초안을 만들 수 없습니다/);
  });

  it('신선도 — 언제 확인했고 언제 오래된 것이 되는가', () => {
    expect(facts()['마지막 확인']).toBeTruthy();
    expect(facts()['이 정보가 오래된 것으로 바뀌는 시점']).not.toContain('이미 지났습니다');
    expect(facts({ is_stale: true })['이 정보가 오래된 것으로 바뀌는 시점']).toContain('이미 지났습니다');
  });

  it('🔒 봉투가 아니거나 id·제목이 없으면 null — 못 읽음과 비어 있음을 섞지 않는다', () => {
    expect(parseGrantOpportunity(null)).toBeNull();
    expect(parseGrantOpportunity({ data: { ...DATA, opportunity_id: '' } })).toBeNull();
    expect(parseGrantOpportunity({ data: { ...DATA, title: '' } })).toBeNull();
  });

  it('🔒 사실 라벨이 겹치지 않는다 — 겹치면 렌더 키가 중복돼 한 줄이 사라진다', () => {
    const labels = parse({
      preparation_allowed: false,
      preparation_block_reasons: ['deadline_passed'],
    })!.facts.map((fact) => fact.label);
    // '막힌 이유' 는 사유 개수만큼 반복될 수 있다 — 그 외에는 유일해야 한다.
    const others = labels.filter((label) => label !== '막힌 이유');
    expect(new Set(others).size).toBe(others.length);
  });
});

/**
 * 🔴 **파서와 버튼 사이의 이음매** (2026-08-27 리메디에이션).
 *
 * 백엔드가 `preparation_allowed: false` 를 내고, `GrantDossierStart` 는
 * `context.preparationAllowed` 가 거짓이면 버튼을 만들지 않는다 — 그 둘은 각자 테스트가
 * 있었다. 없던 것은 **그 사이를 잇는 값이 실제로 흐르는가** 였다. 위 검사들은 화면 문구
 * (`stateCode` · `막힌 이유`)만 봤으므로, `grantStart` 가 통째로 `null` 이 되거나 값이
 * 뒤집혀도 전부 초록이었다([[hard-fail-default-needs-a-supplier]] — 이음매만 무검증).
 */
describe('준비 시작 문에 넘기는 값', () => {
  it('막힌 공고는 막힌 채로 넘어간다', () => {
    expect(parse({ preparation_allowed: false })!.grantStart?.preparationAllowed).toBe(false);
  });

  it('열린 공고는 열린 채로 넘어간다', () => {
    // 🔒 양성 대조 — 전부 `false` 로 넘기면 준비실이 통째로 도달 불가가 된다.
    expect(parse()!.grantStart?.preparationAllowed).toBe(true);
  });

  it('판 번호가 없으면 문 자체를 만들지 않는다', () => {
    // ⚠️ 눌린 뒤 422 로 죽는 것보다 버튼이 없는 편이 낫다.
    expect(parse({ source_version: '' })!.grantStart).toBeNull();
  });
});
