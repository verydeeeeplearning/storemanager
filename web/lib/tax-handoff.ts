/**
 * 세무 담당자 전달 파일 화면의 순수 규칙 (P71-F027).
 *
 * 백엔드 `/v1/finance/tax-handoff` 응답을 화면이 쓰는 값으로 다시 읽고, 점검 코드를 문장으로
 * 바꾼다. 서버가 보낸 값은 믿지 않고 모양을 확인한다. 읽을 수 없으면 `null`이다.
 * 이 파일은 네트워크와 시계를 쓰지 않는다. 오늘 날짜는 호출자가 넘긴다.
 */

export const TAX_HANDOFF_MAX_DAYS = 62;

export type TaxHandoffTotals = {
  day_count: number;
  days_with_sales: number;
  sales_krw: number;
  observed_amount_krw: number | null;
  direct_ingredient_cost_krw: number;
  variable_cost_krw: number;
  purchase_krw: number;
  purchase_line_count: number;
};

export type TaxHandoffGap = { code: string; detail: string };

export type TaxHandoffRow = {
  business_date: string;
  section: string;
  item: string;
  quantity: number | null;
  amount_krw: number | null;
  compare_amount_krw: number | null;
  basis: string;
  evidence: string;
  memo: string;
};

export type TaxHandoffPreview = {
  store_id: string;
  period_start: string;
  period_end: string;
  file_name: string;
  content_sha256: string;
  byte_size: number;
  row_count: number;
  totals: TaxHandoffTotals;
  gaps: TaxHandoffGap[];
  rows: TaxHandoffRow[];
  rows_truncated: boolean;
  professional_review_done: false;
};

const DATE = /^\d{4}-\d{2}-\d{2}$/;

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}
const str = (value: unknown): value is string => typeof value === 'string';
const int = (value: unknown): value is number => typeof value === 'number' && Number.isInteger(value);
const intOrNull = (value: unknown): value is number | null => value === null || int(value);

function parseTotals(value: unknown): TaxHandoffTotals | null {
  const t = record(value);
  if (
    !t ||
    !int(t.day_count) ||
    !int(t.days_with_sales) ||
    !int(t.sales_krw) ||
    !intOrNull(t.observed_amount_krw) ||
    !int(t.direct_ingredient_cost_krw) ||
    !int(t.variable_cost_krw) ||
    !int(t.purchase_krw) ||
    !int(t.purchase_line_count)
  ) {
    return null;
  }
  return {
    day_count: t.day_count,
    days_with_sales: t.days_with_sales,
    sales_krw: t.sales_krw,
    observed_amount_krw: t.observed_amount_krw,
    direct_ingredient_cost_krw: t.direct_ingredient_cost_krw,
    variable_cost_krw: t.variable_cost_krw,
    purchase_krw: t.purchase_krw,
    purchase_line_count: t.purchase_line_count,
  };
}

function parseRow(value: unknown): TaxHandoffRow | null {
  const r = record(value);
  if (
    !r ||
    !str(r.business_date) ||
    !str(r.section) ||
    !str(r.item) ||
    !intOrNull(r.quantity) ||
    !intOrNull(r.amount_krw) ||
    !intOrNull(r.compare_amount_krw) ||
    !str(r.basis) ||
    !str(r.evidence) ||
    !str(r.memo)
  ) {
    return null;
  }
  return {
    business_date: r.business_date,
    section: r.section,
    item: r.item,
    quantity: r.quantity,
    amount_krw: r.amount_krw,
    compare_amount_krw: r.compare_amount_krw,
    basis: r.basis,
    evidence: r.evidence,
    memo: r.memo,
  };
}

export function parseTaxHandoff(value: unknown): TaxHandoffPreview | null {
  const b = record(value);
  const totals = b ? parseTotals(b.totals) : null;
  if (
    !b ||
    !totals ||
    !str(b.store_id) ||
    !str(b.period_start) ||
    !DATE.test(b.period_start) ||
    !str(b.period_end) ||
    !DATE.test(b.period_end) ||
    !str(b.file_name) ||
    !str(b.content_sha256) ||
    !int(b.byte_size) ||
    !int(b.row_count) ||
    !Array.isArray(b.gaps) ||
    !Array.isArray(b.rows) ||
    typeof b.rows_truncated !== 'boolean' ||
    b.professional_review_done !== false
  ) {
    return null;
  }
  const gaps: TaxHandoffGap[] = [];
  for (const item of b.gaps) {
    const g = record(item);
    if (!g || !str(g.code) || !str(g.detail)) return null;
    gaps.push({ code: g.code, detail: g.detail });
  }
  const rows: TaxHandoffRow[] = [];
  for (const item of b.rows) {
    const row = parseRow(item);
    if (!row) return null;
    rows.push(row);
  }
  return {
    store_id: b.store_id,
    period_start: b.period_start,
    period_end: b.period_end,
    file_name: b.file_name,
    content_sha256: b.content_sha256,
    byte_size: b.byte_size,
    row_count: b.row_count,
    totals,
    gaps,
    rows,
    rows_truncated: b.rows_truncated,
    professional_review_done: false,
  };
}

/** 점검 코드의 앞부분(날짜·품목 앞)을 문장으로 바꾼다. 모르는 코드는 서버 설명을 그대로 쓴다. */
const GAP_LABELS: Record<string, string> = {
  no_sales_day: '매출 기록이 없는 날',
  partial_day: '일부만 계산된 날',
  invalid_sales_rows: '계산에서 제외된 판매 기록이 있는 날',
  menu_not_priced: '원가나 판매가가 없는 메뉴',
  amount_missing_rows: '금액이 없는 판매 기록이 있는 날',
  sales_amount_differs: '기록된 결제 금액과 판매가 기준 매출이 다른 날',
  purchase_cost_missing: '단가가 없는 입고 품목',
  arrival_discrepancy: '입고 불일치로 기록된 건',
  no_purchase_records: '입고 기록이 없는 기간',
  fixed_cost_not_set: '월 고정비가 설정되지 않음',
};

export function describeGap(gap: TaxHandoffGap): string {
  const [prefix, ...rest] = gap.code.split(':');
  const label = GAP_LABELS[prefix];
  if (!label) return gap.detail;
  const target = rest.join(':');
  return target ? `${label}: ${target}` : label;
}

export function formatKrw(value: number | null): string {
  return value === null ? '' : `${value.toLocaleString('ko-KR')}원`;
}

function shiftDays(day: string, days: number): string {
  const [y, m, d] = day.split('-').map(Number);
  return new Date(Date.UTC(y, m - 1, d + days)).toISOString().slice(0, 10);
}

/** 오늘(서울 날짜) 기준 지난달 1일부터 말일까지. 세무 자료는 보통 월 단위로 넘긴다. */
export function previousMonthPeriod(today: string): { start: string; end: string } {
  const [y, m] = today.split('-').map(Number);
  const firstOfThisMonth = new Date(Date.UTC(y, m - 1, 1)).toISOString().slice(0, 10);
  const end = shiftDays(firstOfThisMonth, -1);
  return { start: `${end.slice(0, 8)}01`, end };
}

/** 입력한 기간을 확인한다. 문제가 없으면 빈 배열이다. */
export function periodProblems(start: string, end: string, today: string): string[] {
  if (!DATE.test(start) || !DATE.test(end)) return ['시작일과 종료일을 모두 입력해 주세요.'];
  const problems: string[] = [];
  if (start > end) problems.push('시작일이 종료일보다 늦습니다.');
  else if (shiftDays(start, TAX_HANDOFF_MAX_DAYS - 1) < end) {
    problems.push(`기간은 ${TAX_HANDOFF_MAX_DAYS}일 이하로 지정해 주세요.`);
  }
  if (end > today) problems.push('아직 지나지 않은 날짜는 포함할 수 없습니다.');
  return problems;
}

export function taxHandoffQuery(storeId: string, start: string, end: string): string {
  const query = new URLSearchParams({ store_id: storeId, period_start: start, period_end: end });
  return query.toString();
}

export function taxHandoffFailureMessage(status: number): string {
  if (status === 403) {
    return '이 매장의 세무 전달 파일을 볼 권한이 없습니다. 점주, 본사 관리자, 매장 관리자, 감사 역할만 볼 수 있습니다.';
  }
  if (status === 422) return '기간을 확인해 주세요. 62일 이하이고 오늘 이전이어야 합니다.';
  if (status === 503) return '세무 전달 파일 기능이 아직 연결되지 않았습니다. 잠시 후 다시 시도해 주세요.';
  return '요청을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.';
}
