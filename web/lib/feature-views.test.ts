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
      {
        id: '아메리카노',
        title: '아메리카노',
        detail: '정상 · 2,500원',
        tone: 'done',
        // 🔒 줄에 비율이 없어도 **라벨은 실린다.** 라벨이 행마다 달라지면 열이 무너지고,
        //    무너지면 목록 전체가 배지로 떨어진다 — 한 행 때문에 열두 행이 손해를 본다.
        metrics: [
          { label: '판매량', value: '—' },
          { label: '판매가', value: '—' },
          { label: '개당 재료비', value: '—' },
          { label: '매출', value: '—' },
          { label: '재료비', value: '—' },
          { label: '마진', value: '2,500원' },
          { label: '마진율', value: '—' },
        ],
      },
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

  /*
    🔴 **줄마다 오는 13필드 중 4개만 읽고 있었다** (PLAN_56 Phase 2 · 실측 2026-08-25).
       `units_sold`·`sell_price_krw`·`direct_ingredient_cost_per_unit_krw`·`sales_krw`·
       `direct_ingredient_cost_krw`·`cost_basis_kind`·`cost_input_ref`·`sales_input_refs`
       여덟이 화면 앞까지 와서 버려졌다. 그래서 *"원가도 쪼갤 수 있잖아"* 라는 질문에
       화면이 답할 재료가 **이미 있는데** 없다고 보였다.

    🔒 **숫자는 숫자로 싣는다.** 서식된 문자열만 남기면 도넛·사분면이 그것을 다시
       파싱해야 하고, 그 재파싱이 반올림 오차와 통화 기호 처리라는 새 결함면을 연다.
  */
  const RICH_MARGIN = {
    data: {
      ...FULL_MARGIN.data,
      peer_baseline: { basis: 'tenant_peer_median', store_count: 11, direct_cost_margin_rate: 0.673, delta_pp: -4.2 },
      lines: [
        {
          menu_id: 'menu-1',
          name: '아메리카노',
          units_sold: 120,
          sell_price_krw: 4000,
          direct_ingredient_cost_per_unit_krw: 1424,
          sales_krw: 480000,
          direct_ingredient_cost_krw: 170880,
          direct_cost_margin_krw: 309120,
          direct_cost_margin_rate: 0.644,
          zone: 'healthy',
          cost_basis_kind: 'menu_cost',
          cost_input_ref: 'menu_costs:menu-1',
          sales_input_refs: ['sales:row-1'],
        },
        {
          menu_id: 'menu-2',
          name: '수제버거',
          units_sold: 5,
          sell_price_krw: 9000,
          direct_ingredient_cost_per_unit_krw: 9720,
          sales_krw: 45000,
          direct_ingredient_cost_krw: 48600,
          direct_cost_margin_krw: -3600,
          direct_cost_margin_rate: -0.08,
          zone: 'loss',
          cost_basis_kind: 'recipe',
          cost_input_ref: 'recipes:menu-2',
          sales_input_refs: ['sales:row-2'],
        },
      ],
    },
  };

  it('🔴 줄의 숫자 여덟을 숫자로 보존한다 (해석 층이 다시 파싱하지 않게)', () => {
    const margin = parseMarginView(RICH_MARGIN)?.margin;
    expect(margin, '마진 해석 맥락이 실리지 않았다').toBeTruthy();
    const first = margin?.lines[0];
    expect(first?.unitsSold).toBe(120);
    expect(first?.sellPrice).toBe(4000);
    expect(first?.unitCost).toBe(1424);
    expect(first?.sales).toBe(480000);
    expect(first?.ingredientCost).toBe(170880);
    expect(first?.margin).toBe(309120);
    expect(first?.rate).toBeCloseTo(0.644, 6);
    expect(first?.zone).toBe('healthy');
  });

  it('🔴 합계와 또래 기준을 숫자로 싣는다 — 격차를 금액으로 바꿀 재료', () => {
    const margin = parseMarginView(RICH_MARGIN)?.margin;
    expect(margin?.totals.sales).toBe(1632500);
    expect(margin?.totals.margin).toBe(1030500);
    expect(margin?.peer?.deltaPp).toBeCloseTo(-4.2, 6);
    expect(margin?.peer?.storeCount).toBe(11);
  });

  it('🔒 또래가 없으면 `peer` 는 `null` — 0%p 를 지어내지 않는다', () => {
    const margin = parseMarginView(FULL_MARGIN)?.margin;
    expect(margin?.peer).toBeNull();
  });

  it('🔒 계산이 막히면 해석 맥락 자체가 없다', () => {
    // 표를 못 그리는 상태에서 그림만 그리면 근거 없는 그림이 된다.
    expect(parseMarginView(BLOCKED_MARGIN)?.margin).toBeUndefined();
  });

  it('🔴 표의 수치 열이 일곱이다 (판매량·판매가·단가·매출·재료비·마진·마진율)', () => {
    const items = parseMarginView(RICH_MARGIN)?.items ?? [];
    const labels = items[0]?.metrics?.map((metric) => metric.label) ?? [];
    expect(labels).toEqual(['판매량', '판매가', '개당 재료비', '매출', '재료비', '마진', '마진율']);
  });

  /*
    ── 공헌이익 (PLAN_56 Phase 3 · 항목 3.6) ────────────────────────────────────

    🔴 **`null` 은 0이 아니다.** 변동비를 안 넣은 메뉴는 그 칸을 **비운다**.
       0원을 그리면 *"변동비가 없는 메뉴"* 라는 거짓이 되고, 그 화면의 이익은
       실제보다 커 보인다.
  */
  const CONTRIBUTION_MARGIN = {
    data: {
      ...RICH_MARGIN.data,
      lines: [
        {
          ...RICH_MARGIN.data.lines[0],
          variable_cost_krw: 420,
          variable_cost_breakdown: { packaging_krw: 300, supplies_krw: 120, other_krw: 0 },
          contribution_margin_krw: 259_920,
          contribution_margin_rate: 0.539,
        },
        RICH_MARGIN.data.lines[1],
      ],
      contribution: {
        metric_scope: 'sales_minus_ingredient_and_declared_variable_cost',
        included_costs: ['direct_ingredient_cost', 'packaging', 'supplies', 'other_variable'],
        total_contribution_margin_krw: 259_920,
        contribution_margin_rate: 0.539,
        total_variable_cost_krw: 50_400,
        covered_menu_count: 1,
        total_menu_count: 2,
        totals_scope: 'included_lines_only',
        break_even: {
          monthly_fixed_cost_krw: 6_000_000,
          monthly_break_even_sales_krw: 11_131_725,
          daily_break_even_sales_krw: 445_269,
          operating_days_per_month: 25,
          basis: 'declared_fixed_costs',
        },
      },
    },
  };

  it('🔴 변동비를 안 넣은 줄은 그 칸이 `null` 이다 (0원이 아니다)', () => {
    const lines = parseMarginView(CONTRIBUTION_MARGIN)?.margin?.lines ?? [];
    expect(lines[1]?.variableCost).toBeNull();
    expect(lines[1]?.contribution).toBeNull();
    expect(lines[1]?.variableCostBreakdown).toBeNull();
  });

  it('🔴 변동비가 없어도 **그 줄은 살아남는다** — 마진은 그것만으로도 옷다', () => {
    // ⚠️ 이 네을 "숫자가 아니면 줄을 버린다" 규칙에 넣었다면,
    //    변동비를 안 넣은 매장의 표가 **통째로 사라졌을** 것이다.
    expect(parseMarginView(CONTRIBUTION_MARGIN)?.margin?.lines).toHaveLength(2);
  });

  it('🔴 입력한 줄은 분해까지 실어 나른다 (도넛 다섯 조각의 재료)', () => {
    const first = parseMarginView(CONTRIBUTION_MARGIN)?.margin?.lines[0];
    expect(first?.variableCost).toBe(420);
    expect(first?.variableCostBreakdown).toEqual({ packaging: 300, supplies: 120, other: 0 });
    expect(first?.contribution).toBe(259_920);
  });

  it('🔴 아무도 안 넣었으면 공헌이익 구획 자체가 `null`', () => {
    // 0원 합계를 내면 *"변동비가 없다"* 로 읽힐다.
    expect(parseMarginView(RICH_MARGIN)?.margin?.contribution).toBeNull();
  });

  it('🔴 구획은 **몇 개 중 몇 개**를 함께 실는다', () => {
    const contribution = parseMarginView(CONTRIBUTION_MARGIN)?.margin?.contribution;
    expect(contribution?.total).toBe(259_920);
    expect(contribution?.coveredMenuCount).toBe(1);
    expect(contribution?.totalMenuCount).toBe(2);
    expect(contribution?.variableCost).toBe(50_400);
  });

  it('🔒 손익분기는 고정비를 적었을 때만 실린다', () => {
    const withFixed = parseMarginView(CONTRIBUTION_MARGIN)?.margin?.contribution?.breakEven;
    expect(withFixed?.monthlySales).toBe(11_131_725);
    expect(withFixed?.dailySales).toBe(445_269);

    const withoutFixed = parseMarginView({
      data: {
        ...CONTRIBUTION_MARGIN.data,
        contribution: { ...CONTRIBUTION_MARGIN.data.contribution, break_even: null },
      },
    })?.margin?.contribution;
    expect(withoutFixed?.total).toBe(259_920);
    expect(withoutFixed?.breakEven).toBeNull();
  });

  it('🔴 근거 세 필드를 줄에 붙인다 — "이 숫자가 어디서 왔나"', () => {
    const margin = parseMarginView(RICH_MARGIN)?.margin;
    expect(margin?.lines[0].costBasis).toBe('menu_cost');
    expect(margin?.lines[1].costBasis).toBe('recipe');
    expect(margin?.lines[0].costRef).toBe('menu_costs:menu-1');
    expect(margin?.lines[0].salesRefs).toEqual(['sales:row-1']);
  });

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

  it('🔴 금액 지표에는 tile 이 붙고 문장 설명에는 붙지 않는다 (PLAN_55 C6)', () => {
    const notes = parseMarginView(FULL_MARGIN)?.notes ?? [];
    const tiled = notes.filter((note) => note.tile).map((note) => note.label);
    // 🔒 점주가 화면을 열고 3초 안에 읽는 것이 이 셋이다. 정본 W-MARGIN 도 이 셋을
    //    타일로 먼저 보여 준다.
    expect(tiled).toEqual(['직접원가 기준 마진', '매출', '직접 재료비']);
    // 🔒 **문장은 타일이 아니다.** 타일의 값 자리에 문장을 넣으면 줄바꿈으로 무너지고,
    //    그 무너짐은 jsdom 유닛도 타입체크도 잡지 못한다.
    for (const label of ['표준(다른 매장 중앙값)', '합계 범위', '제외된 비용']) {
      expect(notes.find((note) => note.label === label)?.tile).toBeUndefined();
    }
  });

  it('🔴 수치를 문자열로 합쳐 보내지 않는다 — 화면이 열로 가른다 (PLAN_55 C6)', () => {
    const items = parseMarginView(FULL_MARGIN)?.items ?? [];
    // 🔒 라벨이 **모든 행에서 같아야** 열이 된다. 하나만 달라도 화면은 배지로 떨어진다.
    for (const item of items) {
      expect(item.metrics?.map((metric) => metric.label)).toEqual(['판매량', '판매가', '개당 재료비', '매출', '재료비', '마진', '마진율']);
    }
    // 🔴 열이 둘(마진·마진율)일 때는 *"왜 이 메뉴가 나쁜가"* 에 답할 수 없었다 —
    //    적게 팔려서인지·원가가 높아서인지·판매가가 낮아서인지가 전부 다른 처방이다
    //    (PLAN_56 Phase 2). 백엔드는 그 셋을 줄마다 이미 보내고 있었다.
    expect(items[0].metrics?.at(-2)?.value).toMatch(/원$/);
    expect(items[0].metrics?.at(-1)?.value).toMatch(/%$/);
    // 🔒 합친 문자열도 남긴다 — 표가 아닌 자리(요약·대화 근거)가 아직 그것을 읽는다.
    // 🔴 기본값을 **맨 NUL 바이트**로 적어 둔 탓에 깃이 이 파일을 **바이너리로** 보고 있었다
    //    (`git diff` 가 내용을 한 줄도 보여주지 않는다). 있을 수 없는 값이 필요했던 것이 아니라
    //    **값이 있어야 한다**가 맞는 단언이다.
    // 🔒 대조할 칸은 **마진**이다(`at(-2)`). 열이 일곱으로 늘며 `[0]` 이 판매량이 됐고,
    //    FULL_MARGIN 픽스처에는 판매량이 없어 `—` 였다 — 위치로 집으면 이렇게 어긋난다.
    const marginCell = items[0].metrics?.at(-2)?.value;
    expect(marginCell).toBeTruthy();
    expect(items[0].detail).toContain(marginCell);
  });

  it('🔒 금액을 못 읽은 줄도 라벨을 지키고 값만 비운다 — 열이 무너지면 전부 배지로 떨어진다', () => {
    const items =
      parseMarginView({
        data: {
          calculation_status: 'complete',
          missing_fields: [],
          lines: [{ name: '신메뉴', zone: 'healthy' }],
        },
      })?.items ?? [];
    expect(items[0].metrics?.map((metric) => metric.label)).toEqual(['판매량', '판매가', '개당 재료비', '매출', '재료비', '마진', '마진율']);
    // 🔒 값이 없는 칸은 `—` 이고 마진 칸만 "금액 없음" 이다 — 둘은 다른 말이다.
    //    `—` 는 *안 실렸다*, "금액 없음" 은 *계산이 안 됐다*.
    expect(items[0].metrics?.slice(0, 5).map((metric) => metric.value)).toEqual([
      '—', '—', '—', '—', '—',
    ]);
    expect(items[0].metrics?.at(-2)?.value).toBe('금액 없음');
    expect(items[0].tone).toBe('blocked');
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
    expect(item.detail).toContain('확인 필요');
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

  it('다른 기간의 점유와 현재 기간 발주 근거를 함께 보여준다', () => {
    const item = viewOf([{ ...READY_ITEM, quantity: 2, recommended_quantity: 5,
      formula_inputs: { target_period_demand: 7, safety_stock: 0, usable_on_hand: 2,
        confirmed_inbound: 5, supplier_confirmed_inbound: 1, potential_inbound: 4,
        recorded_order_balance_quantity: 5, uncovered_without_potential_inbound: 5,
        other_period_inbound_quantity: 5, period_occupied_inbound_quantity: 0,
        period_confirmed_inbound_quantity: 0, period_potential_inbound_quantity: 0 } }])?.items[0];
    expect(item?.lines).toContainEqual({ label: '다른 기간 수요에 배분한 미입고 물량', value: '5 kg' });
    expect(item?.lines).toContainEqual({ label: '이번 계산의 새 발주를 막는 미입고 물량', value: '0 kg' });
    expect(item?.lines).toContainEqual({ label: '이번 기간의 가용 재고·수락 미입고로 부족한 양', value: '5 kg' });
    expect(item?.lines).toContainEqual({ label: '수락한 미입고 물량', value: '1 kg' });
  });

  it('확인 전 공급을 확정 입고로 표시하지 않고 추가 주문 0의 이유를 보여준다', () => {
    const item = viewOf([{ ...READY_ITEM, quantity: 2, recommended_quantity: 0,
      warnings: ['supplier_confirmation_pending'], formula_inputs: {
        target_period_demand: 7, safety_stock: 0, usable_on_hand: 2,
        confirmed_inbound: 5, supplier_confirmed_inbound: 1, potential_inbound: 4,
        recorded_order_balance_quantity: 5, uncovered_without_potential_inbound: 4,
      } }])?.items[0];
    expect(item?.lines).toContainEqual({ label: '수락한 미입고 물량', value: '1 kg' });
    expect(item?.lines).toContainEqual({ label: '확인 전 미입고 물량', value: '4 kg' });
    expect(item?.lines?.some(line => line.label === '확인할 공급')).toBe(true);
    expect(item?.lines?.some(line => line.label === '막힌 이유')).toBe(false);
    expect(item?.lines?.some(line => line.label === '기록된 주문의 남은 물량')).toBe(false);
    const legacy = viewOf([READY_ITEM])?.items[0];
    expect(legacy?.lines?.some(line => line.label === '기록된 주문의 남은 물량')).toBe(true);
    expect(legacy?.lines?.some(line => line.label === '수락한 미입고 물량')).toBe(false);
  });

  it('발주 기간 밖의 물량과 납기 미확인을 구별해 보여준다', () => {
    const item = viewOf([{ ...READY_ITEM, supply_timing: {
      period_start: '2026-10-16', period_end_exclusive: '2026-10-23',
      confirmed_in_period_quantity: '1', scheduled_after_period_quantity: '2',
      scheduled_before_period_quantity: '0.5',
      arrival_unknown_quantity: '3', overdue_quantity: '4',
      uncovered_within_period_quantity: '6', delivery_guaranteed: false,
    } }])?.items[0];
    expect(item?.lines).toContainEqual({ label: '이번 기간의 수락 미입고', value: '1 kg' });
    expect(item?.lines).toContainEqual({ label: '이번 기간 전에 올 예정인 물량', value: '0.5 kg' });
    expect(item?.lines).toContainEqual({ label: '이번 기간 뒤에 올 예정인 물량', value: '2 kg' });
    expect(item?.lines).toContainEqual({ label: '입고 예정일을 모르는 물량', value: '3 kg' });
    expect(item?.lines).toContainEqual({ label: '예정일이 지났지만 받지 못한 물량', value: '4 kg' });
    expect(item?.lines).toContainEqual({ label: '이번 기간에 아직 확보하지 못한 양', value: '6 kg' });
    expect(item?.lines?.some(line => line.label === '발주 계산 기간')).toBe(true);
    expect(item?.lines?.some(line => line.value.includes('도착 보장'))).toBe(true);
  });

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
    // 🔴 모양이 `8. 24.` 였다 — A-14 로 `display-date` 한 벌에 모았다. 지키는 사실은
    //    바뀌지 않았다: **서울 날짜**(23일이 아니라 24일)이고 없는 시각을 붙이지 않는다.
    expect(said).toContain('소진 예상=8월 24일');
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

  describe('단위가 섞인 재고 (P71-F040b)', () => {
    const mixedFacts = {
      inventory_summable: false,
      inventory_unit: null,
      inventory_totals_by_unit: { kg: 100, ea: 500 },
      inventory_unsummable_skus: [],
      inventory_unit_fingerprint: 'b'.repeat(64),
    };

    it('🔴 추천이어도 단위가 섞였으면 확인할 구성과 안내를 싣는다', () => {
      const view = parseCampaignView({
        data: {
          id: 'opp-1',
          outcome: 'recommend_campaign',
          reasons: ['deterministic_gates_passed'],
          causal_claim_allowed: false,
          facts: mixedFacts,
        },
      });

      expect(view?.plan?.mixedUnits).toEqual({
        fingerprint: 'b'.repeat(64),
        totalsByUnit: { kg: 100, ea: 500 },
      });
      const note = view?.notes.find((item) => item.label === '재고 단위');
      expect(note?.value).toContain('단위가 섞여 재고 비교는 참고용');
      expect(note?.value).toContain('ea 500');
      expect(note?.value).toContain('kg 100');
    });

    it('🔒 단위가 하나이면 확인 대상도 안내도 없다', () => {
      const view = parseCampaignView({
        data: {
          id: 'opp-1',
          outcome: 'recommend_campaign',
          reasons: [],
          causal_claim_allowed: false,
          facts: {
            ...mixedFacts,
            inventory_summable: true,
            inventory_unit: 'kg',
            inventory_totals_by_unit: { kg: 100 },
          },
        },
      });

      expect(view?.plan?.mixedUnits).toBeUndefined();
      expect(view?.notes.some((item) => item.label === '재고 단위')).toBe(false);
    });

    it('🔒 정책 단위와 어긋난 줄이 있으면 확인으로 열 수 없으므로 확인 대상이 아니다', () => {
      const view = parseCampaignView({
        data: {
          id: 'opp-1',
          outcome: 'recommend_campaign',
          reasons: [],
          causal_claim_allowed: false,
          facts: { ...mixedFacts, inventory_unsummable_skus: ['cups'] },
        },
      });

      expect(view?.plan?.mixedUnits).toBeUndefined();
    });

    it('🔒 구성 지문이 없는 옛 기회는 확인 대상이 아니다 — 기회를 다시 조회해야 한다', () => {
      const legacy = { ...mixedFacts, inventory_unit_fingerprint: undefined };
      const view = parseCampaignView({
        data: {
          id: 'opp-1',
          outcome: 'recommend_campaign',
          reasons: [],
          causal_claim_allowed: false,
          facts: legacy,
        },
      });

      expect(view?.plan?.mixedUnits).toBeUndefined();
    });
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

describe('F06 지원사업 — 공고 요건을 읽지 못한 공고 (P71-F030)', () => {
  const AXES = ['biz_type', 'region', 'annual_revenue_krw', 'employee_count'];
  const rule = (field: string, requirementKnown: boolean, profileFactPresent = true) => ({
    field,
    status: 'unknown',
    profile_fact_present: profileFactPresent,
    requirement_known: requirementKnown,
  });
  const UNREAD = {
    opportunity_id: '2f7f0b3c-0f2f-4a3a-8c6f-1a2b3c4d5e6f',
    external_id: 'PBLN-2026-0009',
    title: '요건을 읽지 못한 공고',
    eligibility_status: 'unknown',
    likelihood_label: 'uncertain',
    matched_rules: [],
    failed_rules: [],
    unknown_rules: AXES,
    rules: AXES.map((field) => rule(field, false)),
    draft_allowed: false,
    draft_block_reasons: ['eligibility_unknown', 'grant_requirements_unconfirmed'],
  };

  function only(payload: Record<string, unknown>) {
    const view = parseGrantView({ data: { missing_profile_facts: [], items: [payload] } });
    return view!.items[0];
  }
  function said(payload: Record<string, unknown>) {
    return Object.fromEntries((only(payload).lines ?? []).map((line) => [line.label, line.value]));
  }

  it('🔴 `unknown` 은 "확인 필요" 로 보이고 초록(적합)으로 칠해지지 않는다', () => {
    const item = only(UNREAD);
    expect(item.detail).toContain('확인 필요');
    expect(item.detail).not.toContain('걸리는 조건 없음');
    expect(item.tone).toBe('neutral');
  });

  it('🔴 공고에서 읽지 못한 조건을 매장 정보 탓으로 돌리지 않는다', () => {
    const lines = said(UNREAD);
    expect(lines['공고에서 확인하지 못한 조건']).toBe('업종 · 지역 · 연 매출 · 직원 수');
    expect(lines['매장 정보가 없어 못 본 조건']).toBeUndefined();
  });

  it('두 원인이 섞이면 각자의 줄로 나뉜다', () => {
    const lines = said({
      ...UNREAD,
      unknown_rules: ['region', 'employee_count'],
      rules: [rule('region', true, false), rule('employee_count', false)],
    });
    expect(lines['매장 정보가 없어 못 본 조건']).toBe('지역');
    expect(lines['공고에서 확인하지 못한 조건']).toBe('직원 수');
  });

  it('🔒 막힌 이유가 사람 말로 나가고 영문 값이 새지 않는다', () => {
    const lines = said(UNREAD);
    expect(lines['막힌 이유']).toContain('자격 조건을 확인하지 못했습니다');
    expect(JSON.stringify(lines)).not.toContain('grant_requirements_unconfirmed');
    expect(JSON.stringify(only(UNREAD))).not.toContain('requirement_known');
  });

  it('🔒 서류 초안은 아직 만들 수 없다고 말한다', () => {
    expect(said(UNREAD)['서류 초안']).toContain('아직 만들 수 없습니다');
  });

  it('🔒 `rules` 를 받지 못하면 원인을 공고 쪽이라 단정하지 않는다', () => {
    const { rules: _drop, ...older } = UNREAD;
    const lines = said(older);
    expect(lines['공고에서 확인하지 못한 조건']).toBeUndefined();
    expect(lines['매장 정보가 없어 못 본 조건']).toBe('업종 · 지역 · 연 매출 · 직원 수');
    expect(only(older).detail).toContain('확인 필요');
  });
});

describe('F06 지원사업 - 점주가 원문으로 확인한 공고 (P71-F030 후보 3)', () => {
  const AXES = ['biz_type', 'region', 'annual_revenue_krw', 'employee_count'];
  const CONFIRMED = {
    opportunity_id: '2f7f0b3c-0f2f-4a3a-8c6f-1a2b3c4d5e6f',
    external_id: 'PBLN-2026-0010',
    title: '점주가 원문을 확인한 공고',
    eligibility_status: 'pass',
    likelihood_label: 'candidate',
    matched_rules: AXES,
    failed_rules: [],
    unknown_rules: [],
    rules: AXES.map((field) => ({
      field,
      status: 'pass',
      profile_fact_present: true,
      requirement_known: true,
      owner_confirmed: true,
    })),
    draft_allowed: true,
    draft_block_reasons: [],
  };

  function lines(payload: Record<string, unknown>) {
    const view = parseGrantView({ data: { missing_profile_facts: [], items: [payload] } });
    return Object.fromEntries((view!.items[0].lines ?? []).map((line) => [line.label, line.value]));
  }

  it('🔴 점주가 확인한 조건은 공고에서 읽은 조건과 구별되어 보인다', () => {
    const said = lines(CONFIRMED);
    expect(said['점주가 원문으로 확인한 조건']).toBe('업종 · 지역 · 연 매출 · 직원 수');
    // 공고에서 읽지 못한 조건으로 다시 세지 않는다.
    expect(said['공고에서 확인하지 못한 조건']).toBeUndefined();
    expect(said['서류 초안']).toContain('지금 만들 수 있습니다');
  });

  it('공고에서 읽은 조건이 하나라도 있으면 그 줄은 확인한 조건만 싣는다', () => {
    const said = lines({
      ...CONFIRMED,
      rules: [
        { field: 'region', status: 'pass', profile_fact_present: true, requirement_known: true, owner_confirmed: false },
        { field: 'employee_count', status: 'pass', profile_fact_present: true, requirement_known: true, owner_confirmed: true },
      ],
    });
    expect(said['점주가 원문으로 확인한 조건']).toBe('직원 수');
  });

  it('🔒 `rules` 를 받지 못하면 점주가 확인했다고 말하지 않는다', () => {
    const { rules: _drop, ...older } = CONFIRMED;
    expect(lines(older)['점주가 원문으로 확인한 조건']).toBeUndefined();
  });

  it('🔒 내부 필드 이름이 화면에 새지 않는다', () => {
    expect(JSON.stringify(lines(CONFIRMED))).not.toContain('owner_confirmed');
  });
});
