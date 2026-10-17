/**
 * 발주안 **쓰기 다섯**의 순수 판정 (PLAN_54 C8 Phase 6 · PLAN_18 Ph2).
 *
 * ## 🔴 왜 화면이 미리 검사하는가 (실측 2026-08-23)
 *
 * 주문 기록과 도착 기록은 줄마다 **단위가 발주안 판의 것과 글자까지 같아야** 한다
 * (`attest_manual_order` · `record_order_arrival` → `allowed_units.get(sku) != unit` → 422).
 * 판에 없는 sku 를 적으면 `None != unit` 이라 **역시 422** 다. 그 422 는 BFF 를 지나며
 * *"입력한 내용을 확인해 주세요"* 한 줄이 되므로, 손으로 적게 두면 무엇이 틀렸는지
 * 알 방법이 없다 — 그래서 **고르게만 한다.**
 *
 * 🔒 새 판(`versions`)은 `expected_version` 이 **지금 최신 판과 같아야** 한다
 *    (`previous_row["version"] != expected_version` → 409). 화면이 지어내면 그 409 는
 *    *"다른 사람이 먼저 바꿨습니다"* 로 보인다 — 아무도 안 바꿨는데.
 */

import type { WriteEnvelope } from '@/lib/write-action';
import { stockAmount } from '@/lib/inventory-entry';

export type OrderLine = {
  readonly sku: string;
  readonly unit: string;
  readonly quantity: number;
  readonly unitCostKrw: number;
};

/**
 * 발주안 상세가 **조치에 넘겨주는 재료**.
 *
 * 🔒 사람 말과 따로 싣는다 — 무엇을 열지는 계약 값으로 판단해야 하고, 문구로 판단하면
 *    문구를 다듬는 순간 조치가 사라진다.
 */
export type OrderProposalContext = {
  /** 지금 최신 판. **없으면 어떤 쓰기도 불가**하다(모든 쓰기가 판 번호를 요구한다). */
  readonly proposalVersion: number | null;
  readonly lines: readonly OrderLine[];
  readonly exported: boolean;
  readonly attested: boolean;
  readonly arrived: boolean;
};

export const EXPORT_FORMATS: readonly { readonly value: string; readonly label: string }[] = [
  { value: 'csv', label: '표 파일 (CSV)' },
  { value: 'text', label: '글 (텍스트)' },
];

export const ARRIVAL_EVENT_TYPES: readonly {
  readonly value: string;
  readonly label: string;
  readonly hint: string;
}[] = [
  { value: 'received', label: '전부 받음', hint: '주문한 대로 다 왔습니다' },
  { value: 'partial', label: '일부만 받음', hint: '일부만 오고 나머지는 아직입니다' },
  { value: 'discrepancy', label: '주문과 다르게 옴', hint: '수량이나 물건이 다릅니다' },
];

/**
 * 지금 무엇을 할 수 있는가.
 *
 * 🔴 **판이 없으면 아무것도 못 한다.** 옛 방식으로 만들어진 제안(`legacy_unversioned`)이
 *    그렇다 — 버튼을 두면 눌러 봐야 전부 422 이고, 그 422 는 사용자 입력을 의심하게 한다.
 */
export function orderActionsOpen(context: OrderProposalContext | null | undefined): boolean {
  return !!context && context.proposalVersion !== null && context.lines.length > 0;
}

/** 도착을 기록할 수 있는가. 🔒 주문했다고 적기 **전에는** 열지 않는다. */
export function arrivalOpen(context: OrderProposalContext): boolean {
  return orderActionsOpen(context) && context.attested;
}

export function lineLabel(line: OrderLine): string {
  return `${line.sku} · ${line.quantity.toLocaleString('ko-KR')}${line.unit}`;
}

function positiveInt(raw: string): number | null {
  const cleaned = raw.replace(/,/g, '').trim();
  if (!cleaned) return null;
  const value = Number(cleaned);
  return Number.isInteger(value) && value >= 0 ? value : null;
}

/** 수량만 고쳐 **새 판**을 만든다. 🔒 sku·단위는 고르는 것이지 적는 것이 아니다. */
export function versionIssues(edits: Readonly<Record<string, string>>): readonly string[] {
  const issues: string[] = [];
  const entries = Object.entries(edits);
  if (entries.length === 0) issues.push('고칠 줄이 없습니다.');
  for (const [sku, raw] of entries) {
    if (positiveInt(raw) === null) issues.push(`${sku} — 수량을 0 이상의 정수로 적어 주세요.`);
  }
  return issues;
}

export function versionBody(
  context: OrderProposalContext,
  edits: Readonly<Record<string, string>>,
  idempotencyKey: string,
): Record<string, unknown> {
  return {
    // 🔒 지금 최신 판이 그대로 나간다 — 지어내면 409 다.
    expectedVersion: context.proposalVersion ?? 0,
    itemLines: context.lines.map((line) => ({
      sku: line.sku,
      // 🔴 단위는 **판의 것**을 그대로 싣는다. 다르면 도착·주문 기록이 전부 422 가 된다.
      unit: line.unit,
      quantity: positiveInt(edits[line.sku] ?? '') ?? line.quantity,
      unitCostKrw: line.unitCostKrw,
    })),
    idempotencyKey,
  };
}

export function exportBody(
  context: OrderProposalContext,
  format: string,
  idempotencyKey: string,
  /** P71-F034: 이카운트용 파일의 열 설정. 없으면 서버가 추정 기본값을 쓴다. */
  ecountColumns?: readonly { readonly field: string; readonly header: string }[],
): Record<string, unknown> {
  const body: Record<string, unknown> = {
    proposalVersion: context.proposalVersion ?? 0,
    format,
    idempotencyKey,
  };
  if (ecountColumns && ecountColumns.length > 0) {
    body.ecountColumns = ecountColumns.map((column) => ({ field: column.field, header: column.header }));
  }
  return body;
}

export function attestationIssues(input: {
  reference: string;
  orderedAt: string;
  quantityEdits?: Readonly<Record<string, string>>;
}): readonly string[] {
  const issues: string[] = [];
  if (!input.reference.trim()) {
    // 🔒 참조가 없으면 나중에 *"어디에 주문했더라"* 를 답할 수 없다. 이 제품에는
    //    공급사 접수증이 없으므로 이 한 줄이 **유일한 근거**다.
    issues.push('어디에 어떻게 주문했는지 적어 주세요 (예: 카톡 주문, 전화).');
  }
  if (Number.isNaN(Date.parse(input.orderedAt))) issues.push('주문한 시각을 확인해 주세요.');
  for (const [sku, raw] of Object.entries(input.quantityEdits ?? {})) {
    const quantity = positiveInt(raw);
    if (quantity === null || quantity > 1_000_000) issues.push(`${sku} — 실제 주문 수량을 0~1,000,000 사이의 정수로 적어 주세요.`);
  }
  return issues;
}

export function attestationBody(
  context: OrderProposalContext,
  input: { reference: string; orderedAt: string; expectedArrival: string;
    quantityEdits?: Readonly<Record<string, string>> },
  idempotencyKey: string,
): Record<string, unknown> {
  const body: Record<string, unknown> = {
    proposalVersion: context.proposalVersion ?? 0,
    orderedAt: new Date(input.orderedAt).toISOString(),
    reference: input.reference.trim(),
    // 🔒 **줄을 고치지 않았으면 빈 배열**이다. 판의 줄을 그대로 복사해 실으면 "고쳤다"
    //    는 기록이 되고, 나중에 무엇을 바꿨는지 알 수 없어진다.
    editedLines: context.lines.flatMap(line => {
      const raw = input.quantityEdits?.[line.sku];
      if (raw === undefined) return [];
      const quantity = positiveInt(raw);
      if (quantity === null || quantity > 1_000_000) throw new Error('실제 주문 수량을 확인해 주세요.');
      return quantity === line.quantity ? [] : [{ ...line, quantity }];
    }),
    idempotencyKey,
  };
  if (input.expectedArrival && !Number.isNaN(Date.parse(input.expectedArrival))) {
    body.expectedArrival = new Date(input.expectedArrival).toISOString();
  }
  return body;
}

export function arrivalIssues(input: {
  eventType: string;
  arrivedAt: string;
  evidenceRef: string;
  received: Readonly<Record<string, string>>;
  lines: readonly OrderLine[];
}): readonly string[] {
  const issues: string[] = [];
  if (!ARRIVAL_EVENT_TYPES.some((item) => item.value === input.eventType)) {
    issues.push('어떻게 받았는지 골라 주세요.');
  }
  if (Number.isNaN(Date.parse(input.arrivedAt))) issues.push('받은 시각을 확인해 주세요.');
  if (!input.evidenceRef.trim()) issues.push('무엇을 보고 확인했는지 적어 주세요 (예: 거래명세서).');
  const counted = input.lines.filter((line) => stockAmount(input.received[line.sku] ?? '') !== null);
  // 🔒 서버가 빈 줄 목록을 거부한다(`jsonb_array_length > 0`).
  if (counted.length === 0) issues.push('받은 수량을 한 줄 이상 적어 주세요.');
  for (const line of input.lines) {
    const raw = input.received[line.sku];
    if (raw !== undefined && raw.trim() !== '' && stockAmount(raw) === null) {
      issues.push(`${line.sku} — 받은 수량을 0 이상, 소수 9자리 이내로 적어 주세요.`);
    }
  }
  return issues;
}

export function arrivalBody(
  context: OrderProposalContext,
  input: {
    eventType: string;
    arrivedAt: string;
    evidenceRef: string;
    received: Readonly<Record<string, string>>;
  },
  idempotencyKey: string,
): Record<string, unknown> {
  return {
    proposalVersion: context.proposalVersion ?? 0,
    arrivedAt: new Date(input.arrivedAt).toISOString(),
    eventType: input.eventType,
    receivedLines: context.lines.flatMap((line) => {
      const quantity = stockAmount(input.received[line.sku] ?? '');
      if (quantity === null) return [];
      // 🔴 `unit` 은 **판의 것**이다. 다르면 서버가 422 로 막는다.
      return [{ sku: line.sku, unit: line.unit, quantity }];
    }),
    evidenceRef: input.evidenceRef.trim(),
    idempotencyKey,
  };
}

/**
 * 발주안을 **만드는** 본문 (`POST /v1/ops/order-recommendations`).
 *
 * 🔴 이 문이 없으면 발주안 목록은 영원히 비어 있다 — 그리고 빈 목록은 *"발주할 것이
 *    없다"* 로 읽힌다. 실제로는 **만들 문이 없었다.**
 *
 * ⚠️ 재고 조회는 `daily_usage_units`·`unit_cost_krw` 를 내려 주지 않는다(수량과 단위만
 *    싣는다). 그래서 이 둘은 점주가 다시 적어야 한다 — 그 사실을 화면이 숨기지 않는다.
 * 🔒 `leadTimeDays`·`targetCoverDays` 는 **발주 규칙이 있으면 규칙이 이긴다**
 *    (`create_order_recommendation` 이 정책을 먼저 읽는다). 여기 값은 규칙이 없을 때만 쓰인다.
 */
export function recommendationIssues(input: {
  sku: string;
  name: string;
  onHandUnits: string;
  dailyUsageUnits: string;
  unitCostKrw: string;
}): readonly string[] {
  const issues: string[] = [];
  if (!input.sku.trim()) issues.push('어떤 품목인지 골라 주세요.');
  if (!input.name.trim()) issues.push('품목 이름을 적어 주세요.');
  if (positiveInt(input.onHandUnits) === null) issues.push('지금 남은 수량을 적어 주세요.');
  const usage = Number(input.dailyUsageUnits.replace(/,/g, '').trim());
  if (!input.dailyUsageUnits.trim() || !Number.isFinite(usage) || usage < 0) {
    issues.push('하루에 쓰는 양을 적어 주세요 (0.5 처럼 소수도 됩니다).');
  }
  if (positiveInt(input.unitCostKrw) === null) issues.push('단위당 원가를 적어 주세요.');
  return issues;
}

export function recommendationBody(
  input: {
    storeId: string;
    sku: string;
    name: string;
    onHandUnits: string;
    dailyUsageUnits: string;
    unitCostKrw: string;
    leadTimeDays: number;
    targetCoverDays: number;
    asOf: string;
  },
  idempotencyKey: string,
): Record<string, unknown> {
  return {
    storeId: input.storeId,
    sku: input.sku.trim(),
    name: input.name.trim(),
    onHandUnits: positiveInt(input.onHandUnits) ?? 0,
    dailyUsageUnits: Number(input.dailyUsageUnits.replace(/,/g, '').trim()),
    unitCostKrw: positiveInt(input.unitCostKrw) ?? 0,
    leadTimeDays: input.leadTimeDays,
    targetCoverDays: input.targetCoverDays,
    asOf: input.asOf,
    idempotencyKey,
  };
}

/**
 * 결과 → 점주에게 할 말.
 *
 * ⚠️ 판정(`incidentActionOutcome`)은 사고 파일에 있지만 하는 일은 **상태코드 해석뿐**이라
 *    그대로 쓴다. 문구만 이 화면 것으로 바꾼다.
 */
/** 🔒 발주안 네 문은 전부 본문에서 `{item: …}` 을 만든다(`internal_operations.py`). */
export const ORDER_ENVELOPE: WriteEnvelope = 'item';

