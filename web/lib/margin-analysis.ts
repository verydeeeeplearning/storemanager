/**
 * 마진 해석 층 (PLAN_56 Phase 2).
 *
 * 🔒 **새 사실을 만들지 않는다.** 여기 있는 것은 백엔드가 이미 보낸 값의 **재배열과
 *    산술 한 번**뿐이다 — 격차(%p)를 매출에 곱해 금액으로 바꾸는 정도까지가 경계다.
 *    그 이상(공헌이익 등)은 백엔드가 낸 값을 받는다(PLAN_56 §2.1). 웹이 지표를
 *    계산하기 시작하면 같은 이름의 숫자가 화면마다 달라진다.
 *
 * 🔒 **모르면 `null` 을 낸다.** 이 파일의 모든 함수가 그렇다. 0 은 *"쟀더니 0"* 이라는
 *    뜻이라, 비교 대상이 없을 때 0 을 내면 "격차가 없다" 는 거짓 신호가 된다.
 */

/**
 * `charts.tsx` 의 `QuadrantPoint` 와 **구조가 같다** — 일부러 import 하지 않는다.
 *
 * 🔒 이 파일은 `feature-views.ts`(node 환경 파서)가 읽는다. 컴포넌트 모듈을 끌어오면
 *    파서가 JSX 런타임을 달고 다니게 되고, 그 결합은 나중에 조용히 번들로 샌다
 *    (`[[import-pulls-the-whole-file]]`). 구조 호환이면 그대로 넘길 수 있다.
 */
export type MarginQuadrantPoint = {
  readonly key: string;
  readonly label: string;
  readonly x: number;
  readonly y: number;
};

export type MarginZone = 'loss' | 'thin' | 'healthy';

export type MarginLine = {
  readonly id: string;
  readonly name: string;
  readonly unitsSold: number;
  readonly sellPrice: number;
  readonly unitCost: number;
  readonly sales: number;
  readonly ingredientCost: number;
  readonly margin: number;
  readonly rate: number;
  readonly zone: MarginZone;
  /** `recipe` | `menu_cost` — 이 원가가 레시피에서 왔나 메뉴 원가표에서 왔나. */
  readonly costBasis: string;
  /** 그 원가 행의 참조. 🔒 *"이 숫자가 어디서 왔나"* 에 답하는 자리다. */
  readonly costRef: string;
  /** 이 줄을 만든 매출 행들. */
  readonly salesRefs: readonly string[];

  /*
    ── 공헌이익 (PLAN_56 Phase 3) ──────────────────────────────────────────────

    🔴 **`null` 은 0이 아니다.** 변동비를 안 넣은 메뉴는 여기가 전부 `null` 이고
       화면은 그 칸을 **비운다**. 0원을 그리면 *"변동비가 없는 메뉴"* 라는 거짓이 되고,
       그 화면의 이익은 실제보다 커 보인다.

    🔒 **이 넷은 줄을 버리는 조건이 아니다.** 위 여덟과 달리, 없어도 그 줄은 표·
       도넛·사분면에 그대로 남는다 — 마진은 재료비만으로도 옳은 숫자이기 때문이다.
  */
  /** 단위당 변동비 합(재료비 **제외**). */
  readonly variableCost: number | null;
  readonly variableCostBreakdown: MarginVariableCostParts | null;
  /** 줄 전체 공헌이익 = (판매가 − 재료비 − 변동비) × 판매량. ⚠️ 음수일 수 있다. */
  readonly contribution: number | null;
  readonly contributionRate: number | null;
};

export type MarginVariableCostParts = {
  readonly packaging: number;
  readonly supplies: number;
  readonly other: number;
};

/**
 * 손익분기 **추정** (PLAN_56 Phase 3).
 *
 * 🔴 **영업이익이 아니다.** 점주가 직접 적은 고정비를 공헌이익률로 나눈 값이고,
 *    백엔드가 `basis` 로 그 사실을 함께 보낸다. 화면은 그 말을 그대로 옮긴다.
 */
export type MarginBreakEven = {
  readonly monthlyFixedCost: number;
  readonly monthlySales: number;
  /** 🔒 영업일수를 신고했을 때만 있다 — 30일로 짐작하지 않는다. */
  readonly dailySales: number | null;
  readonly operatingDays: number | null;
};

/**
 * 공헌이익 구획 (PLAN_56 Phase 3 · 피드백 P3).
 *
 * 🔴 **변동비 입력이 하나도 없으면 이 객체가 `null` 이다** — 0원 합계가 아니다.
 */
export type MarginContribution = {
  readonly total: number;
  readonly rate: number | null;
  /** 재료비 **제외** 변동비 합계. */
  readonly variableCost: number;
  readonly coveredMenuCount: number;
  readonly totalMenuCount: number;
  readonly breakEven: MarginBreakEven | null;
};

/**
 * 마진 화면이 **해석**하는 데 필요한 것 전부 (PLAN_56 Phase 2).
 *
 * 🔒 `FeatureView.plan`(F10)·`inventory`(F07)와 같은 자리다 — 기능 전용 맥락은
 *    generic `items`/`notes` 에 밀어 넣지 않고 이름 있는 칸에 싣는다. 그래야 화면이
 *    문자열을 되파싱하지 않는다.
 */
export type MarginAnalysisContext = {
  readonly lines: readonly MarginLine[];
  readonly totals: {
    readonly sales: number | null;
    readonly ingredientCost: number | null;
    readonly margin: number | null;
    readonly rate: number | null;
  };
  /** 🔒 또래가 없으면 `null` — 0%p 는 "표준과 같다" 는 거짓이다. */
  readonly peer: {
    readonly rate: number;
    readonly deltaPp: number;
    readonly storeCount: number;
  } | null;
  /** 🔴 변동비를 아무도 안 넣었으면 `null` — 0원 합계를 그리지 않는다. */
  readonly contribution: MarginContribution | null;
};

/**
 * 손익분기까지 **얼마 남았나**.
 *
 * 🔴 목표 금액만 그리면 *"그래서 오늘은?"* 에 답하지 못한다. 백엔드가 목표와 오늘
 *    매출을 둘 다 보내므로 **뺄셈 한 번**이면 된다(§0.4 원칙 ①: 절대값 → 비교값).
 *
 * 🔒 **넘었으면 음수가 아니라 `0` 이다** — "−12만원 남았다" 는 읽는 사람을 멈추게
 *    한다. 넘었다는 사실은 `reached` 가 따로 말한다.
 */
export function breakEvenProgress({
  target,
  sales,
}: {
  target: number | null;
  sales: number | null;
}): { readonly remaining: number; readonly reached: boolean; readonly ratio: number } | null {
  if (target === null || sales === null) return null;
  if (!Number.isFinite(target) || !Number.isFinite(sales) || target <= 0) return null;
  const remaining = Math.max(0, target - sales);
  return { remaining, reached: sales >= target, ratio: sales / target };
}

/**
 * *"표준 대비 4.2%p 낮다"* 를 **하루 얼마**로 바꾼다.
 *
 * 🔴 %p 는 그 자체로 결정을 만들지 못한다 — 점주가 다음에 할 일을 정하려면 금액이어야
 *    한다. 백엔드가 `peer_baseline.delta_pp` 와 `total_sales_krw` 를 둘 다 보내고
 *    있으므로 **곱셈 한 번**이면 된다. 그 한 번을 아무도 하지 않아서, 화면은 격차를
 *    말하면서 그것이 얼마인지는 말하지 않았다.
 *
 * 부호를 유지한다 — 음수면 "그만큼 덜 남았다", 양수면 "그만큼 더 남았다".
 */
export function gapAmount({
  deltaPp,
  sales,
}: {
  deltaPp: number | null;
  sales: number | null;
}): number | null {
  if (deltaPp === null || sales === null) return null;
  if (!Number.isFinite(deltaPp) || !Number.isFinite(sales)) return null;
  return Math.round((deltaPp / 100) * sales);
}

/**
 * 격차 %p 를 화면에 **금액으로 적을 만한가**.
 *
 * 🔴 **0.0%p 로 반올림되는 격차에 금액을 붙이면 무의미한 숫자가 된다.** 표준 원가를 그대로
 *    쓰는 매장은 격차가 사실상 0인데, 화면이 *"표준만큼 남겼다면 오늘 **154원**이 더
 *    남았습니다"* 라고 말하고 있었다(실측 2026-08-25). 참이지만 결정을 만들지 못하고,
 *    그런 숫자가 옆에 있으면 그 화면의 다른 금액도 **같은 무게로 읽힌다**.
 *
 * 🔒 임계값은 API 한계가 아니라 **표시 기준**이다(`[[whose-limit-is-this]]`). `DeltaBar` 가
 *    %p 를 소수 첫째 자리로 그리므로, 거기서 `0.0` 으로 보이는 것과 **같은 경계**로 둔다 —
 *    막대가 `0.0%p` 라고 말하는데 문장만 금액을 말하면 두 줄이 서로를 반박한다.
 */
export const MEANINGFUL_GAP_PP = 0.05;

export function isMeaningfulGap(deltaPp: number | null): boolean {
  if (deltaPp === null || !Number.isFinite(deltaPp)) return false;
  return Math.abs(deltaPp) >= MEANINGFUL_GAP_PP;
}

export type ParetoRow = {
  readonly line: MarginLine;
  /** 이 줄까지의 누적 기여 비율 (0~1). */
  readonly cumulative: number;
};

/**
 * 마진 기여 내림차순 + 누적.
 *
 * 🔒 **적자 줄은 뺀다.** 음수를 누적에 섞으면 누적이 100% 를 넘었다가 내려와,
 *    *"상위 3개가 90%"* 같은 문장이 성립하지 않는다. 적자는 기여 순위가 답하는 질문의
 *    대상이 아니라 **별도 경고**다(표에서 `zone='loss'` 색띠가 그 일을 한다).
 */
export function pareto(lines: readonly MarginLine[]): ParetoRow[] {
  const positive = lines.filter((line) => Number.isFinite(line.margin) && line.margin > 0);
  if (positive.length === 0) return [];
  const sorted = [...positive].sort((a, b) => b.margin - a.margin);
  const total = sorted.reduce((acc, line) => acc + line.margin, 0);
  let running = 0;
  return sorted.map((line) => {
    running += line.margin;
    return { line, cumulative: running / total };
  });
}

/**
 * 판매량 × 마진율 사분면.
 *
 * 🔒 **축이 아무것도 가르지 못하면 `null`.** 줄이 하나면 중앙값이 자기 자신이고,
 *    마진율이 전부 같으면 세로축이 죽는다 — 그때 그리면 "네 구역" 이라 말하면서
 *    두 구역만 쓰는 그림이 된다. 빈 구역은 *"문제 없음"* 으로 읽힌다.
 */
export function marginQuadrant(lines: readonly MarginLine[]): MarginQuadrantPoint[] | null {
  if (lines.length < 2) return null;
  const rates = new Set(lines.map((line) => line.rate));
  const units = new Set(lines.map((line) => line.unitsSold));
  if (rates.size < 2 || units.size < 2) return null;
  return lines.map((line) => ({
    key: line.id,
    label: line.name,
    x: line.unitsSold,
    y: line.rate,
  }));
}
