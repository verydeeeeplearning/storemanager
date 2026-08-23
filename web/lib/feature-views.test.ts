import { describe, expect, it } from 'vitest';

import {
  LIST_STATE_FOR_TEST,
  parseCampaignView,
  parseGrantView,
  parseInventoryView,
  parseListView,
  parseMarginView,
} from '@/lib/feature-views';
import { VOCAB_FOR_TEST } from '@/lib/feature-vocab';

/**
 * 기능 5+ 화면의 **상태 3분기**가 지켜지는가 (PLAN_49 M4).
 *
 * 🔴 가장 위험한 실수는 `insufficient`(근거 부족 — 입력을 채워야 열림)를 `empty`(대상 0건 —
 *    기다리면 됨)로 접는 것이다. 접으면 점주는 영원히 기다린다.
 *
 * 🔴 그다음이 F05 다. 백엔드가 `calculation_status:'blocked'` 로 **판단을 거부**했는데
 *    화면이 `0원` 을 그리면 계산 실패가 아니라 **틀린 계산**이 된다.
 *
 * 픽스처는 2026-08-17 로컬 실 FastAPI 응답에서 가져왔다(형태를 지어내지 않았다).
 */

const BLOCKED_MARGIN = {
  data: {
    metric_label: '상품 직접 원재료비 기준 마진',
    excluded_costs: ['labor', 'rent', 'utilities'],
    calculation_status: 'blocked',
    missing_fields: ['sales'],
    total_direct_cost_margin_krw: null,
    direct_cost_margin_rate: null,
    lines: [],
  },
};

describe('F05 마진', () => {
  it('🔴 계산이 거부되면 숫자를 그리지 않는다', () => {
    const view = parseMarginView(BLOCKED_MARGIN);
    expect(view?.status).toBe('insufficient');
    // 🔒 사유는 **사람 말**이다. 내부 필드명(`sales`)이 그대로 나가면 안 된다 —
    //    이 화면은 원래 403 이라 그 누수가 오래 가려져 있었다(2026-08-21).
    expect(view?.reasons).toHaveLength(1);
    expect(view?.reasons[0]).toMatch(/[가-힣]/);
    expect(view?.reasons[0]).not.toBe('sales');
    // 0원이 어디에도 나오면 안 된다.
    expect(JSON.stringify(view)).not.toContain('0원');
  });

  it('🔒 제외된 비용을 항상 밝힌다 — 인건비 뺀 값을 "마진"으로 읽으면 안 된다', () => {
    const view = parseMarginView(BLOCKED_MARGIN);
    const excluded = view?.notes.find((note) => note.label === '제외된 비용');
    expect(excluded?.value).toContain('인건비');
    expect(excluded?.value).toContain('임대료');
    // 🔒 원문 식별자가 함께 새지 않는다.
    expect(excluded?.value).not.toContain('labor');
  });

  it('계산되면 금액과 비율을 함께 준다', () => {
    const view = parseMarginView({
      data: {
        metric_label: '마진',
        excluded_costs: [],
        calculation_status: 'complete',
        missing_fields: [],
        total_direct_cost_margin_krw: 1234567,
        direct_cost_margin_rate: 0.421,
        lines: [
          { name: '아메리카노', direct_cost_margin_krw: 2500, zone: 'healthy' },
        ],
      },
    });
    expect(view?.status).toBe('ready');
    expect(view?.notes[0].value).toBe('1,234,567원 (42.1%)');
    expect(view?.items).toEqual([
      { id: '아메리카노', title: '아메리카노', detail: '정상 · 2,500원', tone: 'done' },
    ]);
  });

  /*
   * PLAN_54 C2 Phase 1 — **백엔드가 낸 값을 화면이 버리고 있었다**(진단 §4-④).
   * 계약에는 있는데 파서가 읽지 않던 필드들. 픽스처는 `finance.py` 의
   * `MarginReadModelDTO` 를 그대로 따른다(형태를 지어내지 않았다).
   */
  const FULL_MARGIN = {
    data: {
      metric_label: '상품 직접 원재료비 기준 마진',
      excluded_costs: ['labor'],
      calculation_status: 'partial',
      missing_fields: [],
      totals_scope: 'included_lines_only',
      total_sales_krw: 1632500,
      total_direct_ingredient_cost_krw: 602000,
      total_direct_cost_margin_krw: 1030500,
      direct_cost_margin_rate: 0.631,
      input_quality_score: 0.75,
      accuracy_warnings: [
        'incomplete_inputs_totals_cover_included_lines_only',
        'sales_amount_differs_from_configured_price:menu-7',
      ],
      lines: [
        { name: '아메리카노', direct_cost_margin_krw: 2500, direct_cost_margin_rate: 0.71, zone: 'healthy' },
        { name: '수제버거', direct_cost_margin_krw: -400, direct_cost_margin_rate: -0.08, zone: 'loss' },
        { name: '감자튀김', direct_cost_margin_krw: 300, direct_cost_margin_rate: 0.12, zone: 'thin' },
      ],
    },
  };

  it('🔴 "매출 분석"이라 부르면서 매출 금액이 없었다', () => {
    const notes = parseMarginView(FULL_MARGIN)?.notes ?? [];
    expect(notes.find((note) => note.label === '매출')?.value).toBe('1,632,500원');
    expect(notes.find((note) => note.label === '직접 재료비')?.value).toBe('602,000원');
  });

  it('🔴 "이 숫자 언제 것이냐"에 답한다 — 충실도와 정확도 주의', () => {
    const notes = parseMarginView(FULL_MARGIN)?.notes ?? [];
    expect(notes.find((note) => note.label === '자료 충실도')?.value).toBe('75%');
    const warning = notes.find((note) => note.label === '정확도 주의')?.value ?? '';
    expect(warning).toContain('합계가 일부만 덮습니다');
    // 🔒 메뉴 id 가 뒤에 붙는 형태도 사람 말로 떨어진다 — 통째 대조는 영원히 안 맞는다.
    expect(warning).toContain('설정된 판매가와 다릅니다');
    expect(warning).not.toContain('menu-7');
  });

  it('🔒 합계가 일부만 덮는다는 것을 말한다 — 부분 합계를 전체 매출로 읽으면 안 된다', () => {
    const notes = parseMarginView(FULL_MARGIN)?.notes ?? [];
    expect(notes.find((note) => note.label === '합계 범위')?.value).toContain('빠진 메뉴는 합계에서 제외');
  });

  it('🔴 **어느 메뉴가 적자인가** — 이 화면을 여는 이유였는데 버려지고 있었다', () => {
    const items = parseMarginView(FULL_MARGIN)?.items ?? [];
    expect(items.map((item) => item.tone)).toEqual(['done', 'blocked', 'waiting']);
    expect(items[1].detail).toContain('적자');
    // 🔒 적자 메뉴가 정상 메뉴와 **같은 색**이면 목록을 훑는 사람은 색을 믿는다.
    expect(items[1].tone).not.toBe('done');
  });

  /*
   * PLAN_54 C2 Phase 2 — **표준 대비**. 브리핑 카드가 "표준 대비 4.2%p 낮습니다" 라고
   * 말하는데 그 표준이 이 화면에 없었다. 백엔드 `peer_baseline` 계약을 읽는다.
   */
  it('🔴 "표준은 어디 나오나요" 에 답한다', () => {
    const notes =
      parseMarginView({
        data: {
          calculation_status: 'complete',
          missing_fields: [],
          lines: [],
          direct_cost_margin_rate: 0.631,
          peer_baseline: {
            basis: 'tenant_peer_median',
            store_count: 2,
            direct_cost_margin_rate: 0.673,
            delta_pp: -4.2,
          },
        },
      })?.notes ?? [];
    const standard = notes.find((note) => note.label.startsWith('표준'))?.value ?? '';
    expect(standard).toContain('67.3%');
    expect(standard).toContain('4.2%p');
    expect(standard).toContain('낮습니다');
    // 🔒 한 곳과 비교한 "표준" 과 열한 곳과 비교한 "표준" 은 같은 무게가 아니다.
    expect(standard).toContain('다른 매장 2곳');
  });

  it('표준보다 높으면 낮다고 말하지 않는다', () => {
    const notes =
      parseMarginView({
        data: {
          calculation_status: 'complete',
          missing_fields: [],
          lines: [],
          peer_baseline: { store_count: 1, direct_cost_margin_rate: 0.6, delta_pp: 3.1 },
        },
      })?.notes ?? [];
    expect(notes.find((note) => note.label.startsWith('표준'))?.value).toContain('높습니다');
  });

  it('🔒 또래가 없으면 그 줄을 아예 그리지 않는다 — 0%p 는 "표준과 같다"는 거짓 신호다', () => {
    const notes =
      parseMarginView({
        data: {
          calculation_status: 'complete',
          missing_fields: [],
          lines: [],
          peer_baseline: null,
        },
      })?.notes ?? [];
    expect(notes.find((note) => note.label.startsWith('표준'))).toBeUndefined();
    expect(JSON.stringify(notes)).not.toContain('0.0%p');
  });

  it('🔒 모르는 구역은 "정상"으로 넘기지 않는다', () => {
    const view = parseMarginView({
      data: {
        calculation_status: 'complete',
        missing_fields: [],
        lines: [{ name: '신메뉴', direct_cost_margin_krw: 100, zone: 'experimental' }],
      },
    });
    expect(view?.items[0].tone).toBe('neutral');
  });

  it('봉투가 아니면 null — 못 읽음과 비어 있음을 섞지 않는다', () => {
    expect(parseMarginView(null)).toBeNull();
    expect(parseMarginView({ items: [] })).toBeNull();
  });
});

describe('F06 지원사업', () => {
  it('매장 정보가 없으면 insufficient — 공고가 없는 것이 아니다', () => {
    const view = parseGrantView({
      data: { missing_profile_facts: ['biz_type', 'region'], items: [] },
    });
    expect(view?.status).toBe('insufficient');
    expect(view?.reasons).toHaveLength(2);
  });

  it('정보가 다 있고 결과가 0건이면 empty', () => {
    const view = parseGrantView({ data: { missing_profile_facts: [], items: [] } });
    expect(view?.status).toBe('empty');
    expect(view?.reasons).toEqual([]);
  });

  // ── PLAN_54 C9 Phase 2 — 두 어휘 분리 · 요건 정직화 ──────────────────────────
  const MATCHED = {
    opportunity_id: '2f7f0b3c-0f2f-4a3a-8c6f-1a2b3c4d5e6f',
    external_id: 'PBLN-2026-0001',
    title: '소상공인 경영개선 지원',
    eligibility_status: 'pass',
    draft_allowed: true,
    draft_block_reasons: [],
  };

  function only(payload: Record<string, unknown>) {
    const view = parseGrantView({ data: { missing_profile_facts: [], items: [payload] } });
    return view!.items[0];
  }

  it('🔴 `pass` 를 "요건 충족" 이라 말하지 않는다 — 같은 봉투가 금지한 주장이다', () => {
    // `forbidden_claims` 에 `eligibility_confirmed` 가 실려 온다. 화면이 그 주장을 하면
    // 백엔드가 막아 둔 것을 프론트가 되살리는 셈이다.
    const item = only(MATCHED);
    expect(item.detail).not.toContain('충족');
    expect(item.detail).toMatch(/[가-힣]/);
  });

  it('🔴 `pass` 에 초록 완료 배지를 달지 않는다 — 색으로도 같은 주장을 한다', () => {
    expect(only(MATCHED).tone).toBe('waiting');
    expect(only({ ...MATCHED, eligibility_status: 'fail' }).tone).toBe('blocked');
    expect(only({ ...MATCHED, eligibility_status: 'unknown' }).tone).toBe('neutral');
  });

  it('🔴 준비 가능 여부가 요건 판정과 **따로** 보인다', () => {
    // 요건은 맞는데(`pass`) 공고 정보가 오래돼 아무것도 준비할 수 없는 공고.
    const stale = only({
      ...MATCHED,
      draft_allowed: false,
      draft_block_reasons: ['source_stale_or_unversioned', 'confidence_below_draft_threshold'],
    });
    const labels = (stale.lines ?? []).map((line) => line.label);
    const values = (stale.lines ?? []).map((line) => line.value);
    expect(labels).toContain('서류 초안');
    expect(values.some((value) => value.includes('아직 만들 수 없습니다'))).toBe(true);
    // 🔒 막힌 이유가 **사람 말**로 두 줄. 영문 enum 이 새면 안 된다.
    expect(values.filter((value) => value.includes('오래') || value.includes('신뢰도'))).toHaveLength(2);
    for (const value of values) expect(value).not.toContain('source_stale_or_unversioned');
  });

  it('🔒 배지가 이미 한 말은 아래에서 반복하지 않는다 — 같은 사실, 두 어휘', () => {
    // 백엔드는 요건 판정을 준비 차단 사유로 **다시** 싣는다(`eligibility_unknown`).
    const item = only({
      ...MATCHED,
      eligibility_status: 'unknown',
      draft_allowed: false,
      draft_block_reasons: ['eligibility_unknown', 'deadline_missing_or_invalid'],
    });
    const values = (item.lines ?? []).map((line) => line.value);
    expect(values.filter((value) => value.includes('막힌')).length).toBe(0);
    expect(values.some((value) => value.includes('마감일'))).toBe(true);
    // 판정 자체는 배지에 있다.
    expect(item.detail).toContain('판정 불가');
    expect(values.filter((value) => value.includes('판정하지 못했습니다'))).toHaveLength(0);
  });

  it('🔴 id 는 `opportunity_id` 다 — `notice_id` 는 이 계약에 없는 키였다', () => {
    expect(only(MATCHED).id).toBe(MATCHED.opportunity_id);
    // id 가 없으면 external_id → 제목 순으로 떨어진다(상세로 갈 수 없는 행은 남긴다).
    const { opportunity_id: _drop, ...noId } = MATCHED;
    expect(only(noId).id).toBe('PBLN-2026-0001');
  });

  it('🔒 준비 가능 여부를 **모르면** 말하지 않는다 — 없는 boolean 을 false 로 읽지 않는다', () => {
    const { draft_allowed: _drop, ...noFlag } = MATCHED;
    const values = (only(noFlag).lines ?? []).map((line) => line.value);
    expect(values.some((value) => value.includes('만들 수'))).toBe(false);
  });

  it('🔒 대신 접수하지 않는다는 사실이 목록에 남는다', () => {
    const view = parseGrantView({
      data: {
        missing_profile_facts: [],
        items: [MATCHED],
        preparation_boundary: 'draft_only_no_external_submission',
      },
    });
    const said = view!.notes.map((note) => note.value).join(' ');
    expect(said).toMatch(/직접/);
  });

  // ── PLAN_54 C9 Phase 3 — 화면이 다 읽는다 ──────────────────────────────────
  const FULL = {
    ...MATCHED,
    eligibility_status: 'fail',
    failed_rules: ['region'],
    unknown_rules: ['annual_revenue_krw', 'employee_count'],
    matched_rules: ['biz_type'],
    confidence: 0.87,
    deadline: '2026-08-28',
    days_to_deadline: 5,
    urgent: true,
    source: '기업마당',
    source_url: 'https://www.bizinfo.go.kr/web/lay1/bbs/S1T122C128/AS/74/view.do',
    observed_at: '2026-08-22T01:00:00+00:00',
    is_stale: false,
    draft_allowed: false,
    draft_block_reasons: ['eligibility_fail'],
  };

  function lines(payload: Record<string, unknown>) {
    const item = only(payload);
    return Object.fromEntries((item.lines ?? []).map((line) => [line.label, line.value]));
  }

  it('🔴 마감이 보인다 — 서버가 마감 순으로 정렬해 보내는데 날짜가 화면에 없었다', () => {
    const said = lines(FULL);
    expect(said['마감 임박']).toContain('5일 남음');
    expect(said['마감 임박']).toMatch(/2026/);
    // 긴급이 아니면 라벨이 다르다.
    expect(lines({ ...FULL, urgent: false })['마감']).toContain('5일 남음');
  });

  it('🔒 남은 날을 브라우저에서 다시 세지 않는다 — 서버 값을 그대로 쓴다', () => {
    // 서버가 보낸 값과 다른 날짜를 줘도 화면은 서버 값을 말한다(시계 의존 제거).
    expect(lines({ ...FULL, days_to_deadline: 41 })['마감 임박']).toContain('41일 남음');
  });

  it('🔴 어느 조건이 안 맞는지 말한다 — "조건에 맞지 않음" 만으론 고칠 수 없다', () => {
    const said = lines(FULL);
    expect(said['맞지 않는 조건']).toBe('지역');
    expect(said['매장 정보가 없어 못 본 조건']).toContain('연 매출');
    expect(said['매장 정보가 없어 못 본 조건']).toContain('직원 수');
  });

  it('🔒 `matched_rules` 는 "맞는 조건" 으로 싣지 않는다 — pass 는 "제한 없음" 도 포함한다', () => {
    const said = Object.keys(lines(FULL));
    expect(said.some((label) => label === '맞는 조건')).toBe(false);
  });

  it('🔴 접수하러 갈 곳을 준다 — "직접 하셔야 합니다" 는 갈 곳이 없으면 떠넘기기다', () => {
    const item = only(FULL);
    expect(item.sourceLink?.href).toBe(FULL.source_url);
    expect(item.sourceLink?.label).toMatch(/[가-힣]/);
    expect(lines(FULL)['출처']).toBe('기업마당');
  });

  it('🔒 `javascript:` 링크는 만들지 않는다 — 이 값은 DB 에서 온다', () => {
    expect(only({ ...FULL, source_url: 'javascript:alert(1)' }).sourceLink).toBeUndefined();
    expect(only({ ...FULL, source_url: 'ftp://x/y' }).sourceLink).toBeUndefined();
  });

  it('신뢰도는 **공고 해석**의 신뢰도라고 라벨에 박는다', () => {
    const label = Object.keys(lines(FULL)).find((key) => key.includes('신뢰도'));
    expect(label).toContain('공고');
    expect(lines(FULL)[label!]).toBe('87%');
  });

  it('마지막 확인 시각이 보인다 — 예측·재고와 같은 질문("언제 것인가")이다', () => {
    expect(lines(FULL)['마지막 확인']).toBeTruthy();
  });

  it('🔴 목록이 조용히 줄지 않는다 — 마감으로 뺀 건수를 말한다', () => {
    const view = parseGrantView({
      data: { missing_profile_facts: [], items: [MATCHED], excluded_expired_count: 3 },
    });
    const said = view!.notes.map((note) => note.value).join(' ');
    expect(said).toContain('3건');
    // 0 건이면 말하지 않는다 — 0 을 띄우면 무슨 일이 있었던 것처럼 읽힌다.
    const none = parseGrantView({
      data: { missing_profile_facts: [], items: [MATCHED], excluded_expired_count: 0 },
    });
    expect(none!.notes.map((note) => note.label)).not.toContain('목록에서 뺀 공고');
  });

  it('🔒 경계 문장은 **읽어서** 낸다 — 값이 다르면 옛 약속을 계속 말하지 않는다', () => {
    const view = parseGrantView({
      data: { missing_profile_facts: [], items: [], preparation_boundary: 'external_submission' },
    });
    const said = view!.notes.map((note) => note.value).join(' ');
    expect(said).not.toContain('직접 하셔야');
    expect(said).toContain('확인하지 못했습니다');
  });

  // ── PLAN_54 C9 Phase 4 — 상세로 가는 길 ────────────────────────────────────
  function withPath(payload: Record<string, unknown>) {
    const view = parseGrantView(
      { data: { missing_profile_facts: [], items: [payload] } },
      { detailPath: '/store/grants' },
    );
    return view!.items[0];
  }

  it('🔴 상세로 가는 링크가 붙는다 — 붙기 전에는 눌러 들어갈 곳이 없었다', () => {
    expect(withPath(MATCHED).href).toBe(`/store/grants/${MATCHED.opportunity_id}`);
  });

  it('🔒 `detailPath` 를 안 넘기면 링크를 만들지 않는다 — 목록마다 갈 곳이 다르다', () => {
    expect(only(MATCHED).href).toBeUndefined();
  });

  it('🔴 제목으로 떨어진 행에는 링크를 만들지 않는다 — 착지 못 하는 링크는 404 다', () => {
    const { opportunity_id: _a, external_id: _b, ...noKey } = MATCHED;
    const item = withPath(noKey);
    expect(item.id).toBe(MATCHED.title);
    expect(item.href).toBeUndefined();
  });

  it('🔒 식별자에 슬래시가 와도 경로가 갈라지지 않는다', () => {
    const item = withPath({ ...MATCHED, opportunity_id: undefined, external_id: 'A/B' });
    expect(item.href).toBe('/store/grants/A%2FB');
  });

  it('🔒 없는 값은 줄을 만들지 않는다 — 빈 줄이 "0" 으로 읽히면 안 된다', () => {
    const said = Object.keys(lines(MATCHED));
    for (const absent of ['마감', '마감 임박', '맞지 않는 조건', '출처', '마지막 확인']) {
      expect(said, absent).not.toContain(absent);
    }
    expect(only(MATCHED).sourceLink).toBeUndefined();
  });
});

describe('F07 재고', () => {
  it('스냅샷이 없으면 insufficient', () => {
    const view = parseInventoryView({ snapshot: null, items: [], effect_capability: 'PROPOSAL_ONLY' });
    expect(view?.status).toBe('insufficient');
  });

  it('🔒 제안 전용이라는 사실을 화면에 남긴다', () => {
    const view = parseInventoryView({ snapshot: null, items: [], effect_capability: 'PROPOSAL_ONLY' });
    // 🔒 **사실이 남는지**를 묻지, 원시 enum 이 남는지를 묻지 않는다. 예전엔
    //    `=== 'PROPOSAL_ONLY'` 로 고정해서, 화면에 대문자 영문이 그대로 뜨는 상태를
    //    테스트가 **요구**하고 있었다 — 하필 이 값이 "제안만 하고 실행하지 않는다" 라는
    //    이 제품의 핵심 주장이라, 은어로 두면 그 주장이 전달되지 않는다.
    expect(view?.notes.some((note) => note.label === '실행 범위')).toBe(true);
    expect(view?.notes.some((note) => note.value.includes('제안만'))).toBe(true);
  });

  it('스냅샷이 있고 품목이 0건이면 empty', () => {
    const view = parseInventoryView({ snapshot: {}, items: [], effect_capability: 'PROPOSAL_ONLY' });
    expect(view?.status).toBe('empty');
  });

  /**
   * 숫자는 `recommend_order_with_policy` 를 **실제로 돌려서** 얻었다(2026-08-23):
   * 하루 6개씩 나가고 리드타임 2일 + 커버 3일 → 기간 수요 30, 안전재고 5, 남은 재고 4,
   * 입고 예정 0 → 필요 31 → 묶음 10 · 최소 20 규칙으로 40. 형태를 지어내지 않았다.
   */
  const READY_ITEM = {
    sku: '원두-1kg',
    unit: 'kg',
    quantity: 4,
    depletion_on: '2026-08-24',
    reorder_on: '2026-08-23',
    recommended_quantity: 40,
    expected_cost_krw: 40000,
    formula_inputs: {
      target_period_demand: 30,
      safety_stock: 5,
      usable_on_hand: 4,
      confirmed_inbound: 0,
    },
    rounding_reason: 'pack_size=10;min_order_qty=20',
    policy_version: 3,
    supplier_id: 'sup-1',
    status: 'proposal_ready',
    warnings: [],
  };

  const SNAPSHOT = { id: 'snap-1', observed_at: '2026-08-23T02:00:00+00:00', source_mode: 'MANUAL' };

  function viewOf(items: unknown[]) {
    return parseInventoryView({
      store_id: 's',
      snapshot: SNAPSHOT,
      items,
      effect_capability: 'PROPOSAL_ONLY',
    });
  }

  it('🔴 제안 수량과 그 근거를 함께 그린다 — 근거 없는 제안은 명령과 구별되지 않는다', () => {
    const item = viewOf([READY_ITEM])?.items[0];
    const said = (item?.lines ?? []).map((line) => `${line.label}=${line.value}`);
    expect(said).toContain('제안 수량=40 kg');
    expect(said).toContain('예상 비용=40,000원');
    // 🔒 계산 입력 넷이 전부 있어야 산식이 맞는다 — 하나 빠지면 남은 셋이 안 맞는다.
    //    ⚠️ 라벨 **문구**를 여기 적지 않는다. 문구를 다듬으면 무관한 테스트가 빨개진다.
    const inputLabels = new Set(Object.values(VOCAB_FOR_TEST.formulaInputs));
    expect((item?.lines ?? []).filter((line) => inputLabels.has(line.label))).toHaveLength(4);
    // 🔒 **영문 키가 새지 않는다.**
    expect(JSON.stringify(item?.lines)).not.toContain('target_period_demand');
    expect(JSON.stringify(item?.lines)).not.toContain('pack_size');
  });

  it('🔒 0 인 입력도 싣는다 — 빼면 산식이 맞지 않는다', () => {
    const said = (viewOf([READY_ITEM])?.items[0].lines ?? []).map((line) => line.value);
    expect(said).toContain('0 kg');
  });

  it('🔴 날짜는 서울 기준이고 없는 시각을 붙이지 않는다', () => {
    const said = (viewOf([READY_ITEM])?.items[0].lines ?? []).map(
      (line) => `${line.label}=${line.value}`,
    );
    // `2026-08-24` 는 UTC 자정 → 서울 오전 9시다. 날짜만 그린다.
    expect(said).toContain('소진 예상=8. 24.');
    expect(said.join(' ')).not.toContain('09:00');
  });

  it('🔴 막힌 이유를 그린다 — 상태 배지는 "판단 불가" 까지만 말할 수 있다', () => {
    const blocked = {
      sku: '우유-1L',
      unit: 'L',
      quantity: 2,
      status: 'blocked',
      warnings: ['policy_missing', 'unit_conversion_unavailable'],
    };
    const item = viewOf([blocked])?.items[0];
    expect(item?.tone).toBe('blocked');
    expect(item?.lines).toHaveLength(2);
    for (const line of item?.lines ?? []) {
      expect(line.label).toBe('막힌 이유');
      expect(line.value).toMatch(/[가-힣]/);
    }
  });

  it('🔴 판단이 서지 않은 항목에 숫자를 그리지 않는다 — 기록이 오래된 항목도 숫자를 싣고 온다', () => {
    // 백엔드는 `blocked` 이면서 제안 수량을 **함께** 보낸다(`inventory_status`).
    // 그대로 그리면 배지는 "판단 불가" 인데 옆에 40개가 뜬다.
    const stale = { ...READY_ITEM, status: 'blocked', warnings: ['inventory_stale'] };
    const item = viewOf([stale])?.items[0];
    expect(item?.lines).toHaveLength(1);
    expect(item?.lines?.[0].label).toBe('막힌 이유');
    expect(JSON.stringify(item)).not.toContain('40');
  });

  it('🔴 정책 폼 재료를 함께 싣는다 — 버전을 지어내면 두 번째 저장부터 전부 409 다', () => {
    const blocked = { sku: '우유-1L', unit: 'L', quantity: 2, status: 'blocked', warnings: ['policy_missing'] };
    const context = viewOf([READY_ITEM, blocked])?.inventory;
    expect(context?.items).toEqual([
      // 🔒 지금 저장된 버전이 그대로 실린다.
      { sku: '원두-1kg', unit: 'kg', policyVersion: 3 },
      // 🔒 `policy_version` 키가 아예 없는 품목은 0 — 그것이 첫 등록의 expectedVersion 이다.
      { sku: '우유-1L', unit: 'L', policyVersion: 0 },
    ]);
  });

  it('🔒 언제 기준인지 말한다 — "기록이 오래됐다" 는 말은 기준 시각 없이는 못 고친다', () => {
    const view = viewOf([READY_ITEM]);
    expect(view?.notes.some((note) => note.label === '재고 기준 시각')).toBe(true);
    // 남은 재고도 행에 보인다.
    expect(view?.items[0].meta).toBe('남은 재고 4 kg');
  });
});

describe('F08 · F09 목록형', () => {
  const labels = { empty: '없음', ready: '있음' };

  it('빈 목록은 empty', () => {
    expect(parseListView({ items: [] }, labels)?.status).toBe('empty');
  });

  it('items 가 없으면 null — 못 읽은 것이다', () => {
    expect(parseListView({}, labels)).toBeNull();
    expect(parseListView(null, labels)).toBeNull();
  });

  it('제목 후보를 순서대로 찾는다', () => {
    const view = parseListView({ items: [{ subject: '환불 문의', state: 'OPEN' }] }, labels);
    expect(view?.items).toEqual([
      {
        // ⚠️ id 가 없는 행은 제목으로 떨어지고 **링크가 붙지 않는다** — 갈 곳이 없는
        //    링크를 주면 누를 때 404 가 되고, 그것은 없는 것보다 나쁘다.
        id: '환불 문의',
        title: '환불 문의',
        detail: 'OPEN',
        tone: 'neutral',
        meta: undefined,
        href: undefined,
      },
    ]);
  });

  it('🔴 같은 종류 두 건이 서로 다른 키를 갖는다', () => {
    // 요약 DTO 에는 자유 문구 제목이 없다 — 제목은 둘 다 '고객 문의' 다. 제목을 키로
    // 쓰면 React 가 두 행을 같은 것으로 본다.
    const view = parseListView(
      {
        items: [
          { caseId: 'a', caseType: 'inquiry', state: 'received' },
          { caseId: 'b', caseType: 'inquiry', state: 'received' },
        ],
      },
      labels,
    );
    expect(view?.items.map((item) => item.title)).toEqual(['고객 문의', '고객 문의']);
    expect(view?.items.map((item) => item.id)).toEqual(['a', 'b']);
  });

  it('🔴 detailPath 가 있으면 행마다 상세로 가는 길이 생긴다', () => {
    const view = parseListView(
      { items: [{ incidentId: 'inc-1', incidentType: 'safety_or_medical', state: 'reported' }] },
      { ...labels, detailPath: '/store/incidents' },
    );
    expect(view?.items[0]?.href).toBe('/store/incidents/inc-1');
  });

  it('🔒 detailPath 가 있어도 id 가 없으면 링크를 붙이지 않는다', () => {
    // 갈 곳이 없는 링크는 없는 것보다 나쁘다 — 누르면 404 다.
    const view = parseListView(
      { items: [{ subject: '환불 문의', state: 'received' }] },
      { ...labels, detailPath: '/store/inquiries' },
    );
    expect(view?.items[0]?.href).toBeUndefined();
  });

  it('접수 시각을 서울 기준으로 곁들인다', () => {
    // 🔒 UTC 01:00 은 서울 10:00 이다. 브라우저 기본 시간대로 그리면 사람마다 달라진다.
    const view = parseListView(
      {
        items: [
          { caseId: 'a', caseType: 'inquiry', state: 'received', openedAt: '2026-08-22T01:00:00Z' },
        ],
      },
      labels,
    );
    expect(view?.items[0]?.meta).toContain('10:00');
  });
});

describe('F10 캠페인', () => {
  it('근거가 부족하면 이유를 전부 말한다', () => {
    const view = parseCampaignView({
      data: {
        candidate_window: '14:00-17:00 Asia/Seoul',
        outcome: 'insufficient_data',
        reasons: ['forecast_quality_missing', 'capacity_missing'],
        causal_claim_allowed: false,
      },
    });
    expect(view?.status).toBe('insufficient');
    expect(view?.reasons).toHaveLength(2);
  });

  it('🔴 세 가지 거절을 한 문장으로 접지 않는다', () => {
    // 예전에는 `recommend_campaign` 이 아니면 전부 *"근거가 부족합니다"* 였다.
    // 그 말이 참인 것은 `insufficient_data` 하나뿐이고, 나머지 둘은 점주가 할 일이
    // 서로 다르다 — 특히 `do_not_campaign` 을 "데이터가 없다" 로 읽으면 점주는
    // 데이터를 채우려 든다(반대 방향이다).
    const headline = (outcome: string, reasons: string[]) =>
      parseCampaignView({
        data: { outcome, reasons, causal_claim_allowed: false },
      })?.headline;

    expect(headline('do_not_campaign', ['opt_out_rate_too_high']))
      .toBe('지금은 캠페인을 보내지 않는 편이 좋습니다.');
    expect(headline('observe_only', ['demand_gap_below_threshold']))
      .toBe('지금은 관찰만 권합니다 — 여유 수량이 기준에 못 미칩니다.');
    expect(headline('insufficient_data', ['capacity_missing']))
      .toBe('지금은 캠페인을 추천할 근거가 부족합니다.');
  });

  it('🔒 모르는 판정은 추천으로 접지 않는다', () => {
    const view = parseCampaignView({
      data: { outcome: 'brand_new_outcome', reasons: [], causal_claim_allowed: false },
    });
    expect(view?.status).toBe('insufficient');
    expect(view?.headline).toBe('캠페인 판정을 읽지 못했습니다.');
  });

  it('🔒 인과로 읽히지 않게 한계를 명시한다', () => {
    const view = parseCampaignView({
      data: { outcome: 'insufficient_data', reasons: [], causal_claim_allowed: false },
    });
    expect(view?.notes.some((note) => note.label === '해석 한계')).toBe(true);
  });

  it('🔴 몇 명이 왜 빠졌는지 말한다 — 백엔드가 세어 보내는데 읽는 곳이 0건이었다', () => {
    const view = parseCampaignView({
      data: {
        outcome: 'do_not_campaign',
        reasons: ['no_consented_audience'],
        excluded_counts_by_reason: {
          consent_missing_or_revoked: 12,
          opted_out: 3,
          frequency_cap_reached: 0,
        },
      },
    });
    const note = view?.notes.find((item) => item.label === '보낼 수 없는 고객');
    expect(note?.value).toBe('연락 동의 없음 12명 · 수신거부 3명');
    // 🔒 0명은 싣지 않는다 — 전부 0인 줄은 "제외된 사람이 있다" 는 인상만 남긴다.
    expect(note?.value).not.toContain('최근에 이미 보냄');
  });

  it('🔒 전부 0이면 그 줄 자체가 없다', () => {
    const view = parseCampaignView({
      data: {
        outcome: 'recommend_campaign',
        reasons: [],
        limitations: [],
        excluded_counts_by_reason: { consent_missing_or_revoked: 0, opted_out: 0 },
      },
    });
    expect(view?.notes.some((item) => item.label === '보낼 수 없는 고객')).toBe(false);
  });

  it('🔴 여유 수량을 말한다 — 기회의 크기가 화면에 없었다', () => {
    const view = parseCampaignView({
      data: { outcome: 'recommend_campaign', reasons: [], limitations: [], demand_gap_units: 1200 },
    });
    expect(view?.notes.find((item) => item.label === '여유 수량')?.value).toBe('1,200개');
  });

  it('🔒 여유 수량이 없으면 0으로 지어내지 않는다', () => {
    const view = parseCampaignView({
      data: { outcome: 'observe_only', reasons: [], demand_gap_units: null },
    });
    expect(view?.notes.some((item) => item.label === '여유 수량')).toBe(false);
  });

  it('🔒 숫자가 아닌 값을 숫자처럼 그리지 않는다', () => {
    // 문자열에도 `toLocaleString` 이 있어서 타입 검사를 느슨하게 하면 `'1200'` 이
    // 그대로 "1200개" 로 뜬다 — 계산된 숫자처럼 보이지만 서식조차 적용되지 않는다.
    const view = parseCampaignView({
      data: { outcome: 'observe_only', reasons: [], demand_gap_units: '1200' },
    });
    expect(view?.notes.some((item) => item.label === '여유 수량')).toBe(false);
  });
});

describe('🔒 세 상태가 실제로 갈린다 — 공허한 통과 방지', () => {
  it('같은 파서가 세 값을 다 낸다', () => {
    const statuses = new Set([
      parseMarginView(BLOCKED_MARGIN)?.status,
      parseMarginView({
        data: { calculation_status: 'complete', missing_fields: [], lines: [], excluded_costs: [] },
      })?.status,
      parseMarginView({
        data: {
          calculation_status: 'complete',
          missing_fields: [],
          excluded_costs: [],
          lines: [{ name: 'x', direct_cost_margin_krw: 1 }],
        },
      })?.status,
    ]);
    expect(statuses).toEqual(new Set(['insufficient', 'empty', 'ready']));
  });
});

/**
 * 🔒 **한 값을 만드는 코드가 둘이면 테스트도 둘이어야 한다** (PLAN_54 x4).
 *
 * 목록 항목의 문구는 `LIST_STATE_LABEL`, 색은 `LIST_STATE_TONE` 이 정한다. 새 상태에
 * 라벨만 더하면 색은 조용히 `neutral` 로 떨어지는데, 그건 "사람이 처리해야 함"을
 * 회색으로 그리는 것이라 결함이다. 두 표의 **키 집합이 같은지**를 여기서 못박는다.
 */
describe('목록 상태 — 문구 표와 색 표가 갈라지지 않는다', () => {
  const { labels, tones } = LIST_STATE_FOR_TEST;

  it('추출이 비어 있지 않다 (공허한 통과 방지)', () => {
    expect(Object.keys(labels).length).toBeGreaterThan(15);
  });

  it('문구가 있는 상태에는 전부 색이 있다', () => {
    const missing = Object.keys(labels).filter((key) => !(key in tones));
    expect(missing).toEqual([]);
  });

  it('색만 있고 문구가 없는 상태를 지어내지 않았다', () => {
    const orphan = Object.keys(tones).filter((key) => !(key in labels));
    expect(orphan).toEqual([]);
  });
});
