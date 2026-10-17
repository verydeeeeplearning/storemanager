import type { WriteEnvelope } from '@/lib/write-action';

/**
 * 재고와 발주 정책을 **넣는** 걸음의 순수 판정 (PLAN_54 C8 Phase 4 · PLAN_18).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * 재고 화면은 *"재고 스냅샷이 아직 없습니다"* 와 *"발주 정책이 없어 판단하지
 * 못했습니다"* 를 띄우면서, 그 둘을 넣는 화면을 주지 않았다. 문(BFF)은 C8 Phase 3 에서
 * 뚫었고, 이 파일은 그 문에 넣을 본문을 만든다.
 *
 * ## 🔒 왜 화면이 미리 검사하는가
 *
 * 백엔드는 어긋난 입력을 **422 하나**로 답하고 BFF 는 그것을 *"입력한 내용을 확인한 뒤
 * 다시 시도해 주세요"* 로 접는다. 품목 열 줄을 다 적은 뒤에 그 한 줄을 받으면 어느
 * 줄이 틀렸는지 알 방법이 없다.
 *
 * ⚠️ **서버가 여전히 정본이다.** 여기 것은 예의상 미리 보기다.
 */

/**
 * 수기 입력의 출처 코드.
 *
 * 🔒 계약은 `USER_INPUT | CSV` 둘인데 이 화면은 **`USER_INPUT` 만** 쓴다. CSV 는 파일
 *    업로드 표면이 따로 필요하고, 그것 없이 코드만 고를 수 있게 하면 손으로 넣은 값이
 *    파일에서 온 것으로 기록된다 — 그 뒤의 모든 판단이 근거를 잘못 안다.
 */
export const MANUAL_SOURCE_MODE = 'USER_INPUT';

/**
 * 손으로 센 값의 확신도.
 *
 * ⚠️ `1` 은 *"오차가 없다"* 가 아니라 **"직접 센 값이다"** 라는 뜻이다. 이 제품에서
 *    가장 직접적인 증거이므로 추정치(POS 유추)와 같은 칸에 두지 않는다.
 */
export const COUNTED_CONFIDENCE = 1;

export type InventoryLineDraft = {
  readonly sku: string;
  readonly quantity: string;
  readonly unit: string;
  readonly dailyUsageUnits: string;
  readonly unitCostKrw: string;
};

export const EMPTY_LINE: InventoryLineDraft = {
  sku: '',
  quantity: '',
  unit: '',
  dailyUsageUnits: '',
  unitCostKrw: '',
};

/** `1,000` 처럼 쉼표를 넣어 적는 사람이 있다. 🔒 빈 칸과 `0` 을 섞지 않는다. */
export function amount(raw: string): number | null {
  const cleaned = raw.replace(/,/g, '').trim();
  if (!cleaned) return null;
  const value = Number(cleaned);
  return Number.isFinite(value) ? value : null;
}

function whole(raw: string): number | null {
  const value = amount(raw);
  return value !== null && Number.isInteger(value) ? value : null;
}

/** 무게·부피는 소수 9자리까지 원문 정밀도를 보존한다. */
export function stockAmount(raw: string): number | string | null {
  const cleaned = raw.replace(/,/g, '').trim();
  if (!/^\d+(?:\.\d{1,9})?$/.test(cleaned)) return null;
  const [integer, fraction = ''] = cleaned.split('.');
  const scaled = BigInt(integer) * 1_000_000_000n + BigInt(fraction.padEnd(9, '0'));
  if (scaled > 1_000_000_000_000_000_000_000n) return null;
  if (scaled % 1_000_000_000n === 0n) return Number(scaled / 1_000_000_000n);
  return `${BigInt(integer)}.${fraction.replace(/0+$/, '')}`;
}

export function lineIssues(line: InventoryLineDraft): readonly string[] {
  const issues: string[] = [];
  if (!line.sku.trim()) issues.push('품목 이름을 적어 주세요.');
  if (line.sku.length > 200) issues.push('품목 이름이 너무 깁니다.');
  // 🔒 경로에 실을 수 없는 이름은 **여기서** 막는다. 재고에는 들어가는데 정책은 영영
  //    못 거는 품목이 생기면, 화면은 그 품목에 대해 영원히 "정책이 없습니다" 라고만 한다.
  if (/[\/\\]/.test(line.sku)) {
    issues.push('품목 이름에 / 나 \\ 는 쓸 수 없습니다.');
  }
  if (!line.unit.trim()) issues.push('단위를 적어 주세요 (개 · kg · L 등).');
  const quantity = stockAmount(line.quantity);
  if (quantity === null) issues.push('남은 수량을 0 이상, 소수 9자리 이내로 적어 주세요.');
  const usage = amount(line.dailyUsageUnits);
  if (usage === null || usage < 0) issues.push('하루 사용량을 적어 주세요 (0.5 처럼 소수도 됩니다).');
  const cost = whole(line.unitCostKrw);
  if (cost === null || cost < 0) issues.push('단위당 원가를 0 이상의 정수로 적어 주세요.');
  return issues;
}

/** 줄 전체의 문제 — 줄 번호를 붙여 **어느 줄인지** 말한다. */
export function snapshotIssues(lines: readonly InventoryLineDraft[]): readonly string[] {
  if (lines.length === 0) return ['품목을 한 줄 이상 적어 주세요.'];
  const issues: string[] = [];
  lines.forEach((line, index) => {
    for (const issue of lineIssues(line)) issues.push(`${index + 1}번째 줄 — ${issue}`);
  });
  // 🔒 서버가 `snapshot sku must be unique` 로 막는다. 같은 것을 미리 말한다 —
  //    그 422 는 화면에서 어느 줄이 겹쳤는지 전혀 알려 주지 않는다.
  const seen = new Set<string>();
  for (const line of lines) {
    const sku = line.sku.trim();
    if (sku && seen.has(sku)) issues.push(`품목 "${sku}" 가 두 번 적혀 있습니다.`);
    seen.add(sku);
  }
  return issues;
}

export function snapshotBody(input: {
  storeId: string;
  observedAt: string;
  lines: readonly InventoryLineDraft[];
  idempotencyKey: string;
  ledgerRevision?: number;
}): Record<string, unknown> {
  return {
    storeId: input.storeId,
    observedAt: input.observedAt,
    sourceMode: MANUAL_SOURCE_MODE,
    sourceWatermark: `수기 입력 ${input.observedAt}`,
    idempotencyKey: input.idempotencyKey,
    ...(input.ledgerRevision === undefined ? {} : {
      snapshotBasis: 'physical_count', expectedLedgerRevision: input.ledgerRevision,
    }),
    lines: input.lines.map((line) => ({
      sku: line.sku.trim(),
      quantity: stockAmount(line.quantity),
      unit: line.unit.trim(),
      dailyUsageUnits: amount(line.dailyUsageUnits) ?? 0,
      unitCostKrw: whole(line.unitCostKrw) ?? 0,
      confidence: COUNTED_CONFIDENCE,
    })),
  };
}

export type PolicyDraft = {
  readonly sku: string;
  readonly unit: string;
  readonly supplierId: string;
  readonly leadTimeDays: string;
  readonly targetCoverDays: string;
  readonly safetyStockUnits: string;
  readonly packSize: string;
  readonly minOrderQty: string;
  readonly freshnessMaxHours: string;
  /**
   * 지금 저장된 정책의 버전. **처음 등록이면 `0`** 이다.
   *
   * 🔴 서버는 `current_version != expected_version` 이면 409 다. 화면이 이 값을
   *    지어내면 두 번째 저장부터 전부 *"다른 사람이 먼저 바꿨습니다"* 가 된다 —
   *    아무도 안 바꿨는데.
   */
  readonly expectedVersion: number;
};

export function emptyPolicy(sku: string, unit: string): PolicyDraft {
  return {
    sku,
    unit,
    supplierId: '',
    leadTimeDays: '2',
    targetCoverDays: '3',
    safetyStockUnits: '0',
    packSize: '1',
    minOrderQty: '0',
    freshnessMaxHours: '24',
    expectedVersion: 0,
  };
}

export function policyIssues(draft: PolicyDraft): readonly string[] {
  const issues: string[] = [];
  if (!draft.sku.trim()) issues.push('어떤 품목의 정책인지 골라 주세요.');
  if (!draft.unit.trim()) issues.push('단위를 적어 주세요.');
  // 🔴 **재고의 단위와 같아야 한다.** 다르면 서버가 환산을 거부하고
  //    (`unit_conversion_unavailable`) 그 품목은 정책이 있는데도 판단 불가가 된다.
  //    그 경고는 이 화면이 만든 결과인데 화면에는 원인이 안 보인다.
  if (!draft.supplierId.trim()) issues.push('공급처를 적어 주세요.');
  const pack = whole(draft.packSize);
  if (pack === null || pack < 1) issues.push('한 묶음 수량은 1 이상이어야 합니다.');
  const minimum = whole(draft.minOrderQty);
  if (minimum === null || minimum < 0) issues.push('최소 주문 수량은 0 이상이어야 합니다.');
  for (const [label, raw] of [
    ['들여오는 데 걸리는 날수', draft.leadTimeDays],
    ['버틸 날수', draft.targetCoverDays],
    ['안전 재고', draft.safetyStockUnits],
  ] as const) {
    const value = whole(raw);
    if (value === null || value < 0) issues.push(`${label}는 0 이상의 정수로 적어 주세요.`);
  }
  const freshness = whole(draft.freshnessMaxHours);
  if (freshness === null || freshness < 1) {
    issues.push('재고 기록을 며칠까지 믿을지는 1시간 이상으로 적어 주세요.');
  }
  return issues;
}

export function policyBody(
  draft: PolicyDraft,
  storeId: string,
  idempotencyKey: string,
): Record<string, unknown> {
  return {
    storeId,
    expectedVersion: draft.expectedVersion,
    unit: draft.unit.trim(),
    targetCoverDays: whole(draft.targetCoverDays) ?? 0,
    safetyStockUnits: whole(draft.safetyStockUnits) ?? 0,
    leadTimeDays: whole(draft.leadTimeDays) ?? 0,
    packSize: whole(draft.packSize) ?? 1,
    minOrderQty: whole(draft.minOrderQty) ?? 0,
    supplierId: draft.supplierId.trim(),
    freshnessMaxHours: whole(draft.freshnessMaxHours) ?? 24,
    idempotencyKey,
  };
}

/** 정책 저장이 어디로 가는가. 🔒 경로를 조립하지 않고 **통째로** 적는다. */
export function policyPath(sku: string): string {
  return `/api/inventory/policies/${encodeURIComponent(sku.trim())}`;
}

/**
 * 결과 → 점주에게 할 말.
 *
 * ⚠️ 판정(`incidentActionOutcome`)은 사고 파일에 있지만 **하는 일은 상태코드 해석뿐**이라
 *    그대로 쓴다. 문구만 이 화면 것으로 바꾼다 — 재고를 저장하다 실패한 사람에게
 *    *"사고 상태가 바뀌었습니다"* 라고 말하면 무슨 사고인지 찾으러 간다.
 *
 * 🔒 **영구 차단에 "잠시 후" 를 붙이지 않는다.** 기능이 잠겨 있으면 기다려도 안 열린다.
 */
/** 🔴 이 화면에서 409 는 대개 **정책 버전**이다 — 새로 고치면 지금 버전을 다시 읽는다. */
/** 🔒 재고 입력과 정책 저장 둘 다 `{item: …}` 이다(스냅샷 POST · 정책 PUT). */
export const INVENTORY_ENVELOPE: WriteEnvelope = 'item';
