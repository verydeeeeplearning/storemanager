/** Customer-safe collection history. Missing amounts are never treated as zero. */
export type BillingCharge = {
  chargeId: string;
  billingPeriod: string;
  billingRevision: number;
  status: string;
  billableStores: number;
  amountMinor: number | null;
  currency: string | null;
  adjustmentRequired: boolean;
};

export type BillingDetails = {
  state: string;
  billableStores: number;
  billingRevision: number;
  /** 구독 플랜 참조. 서버가 모르면 null이다. */
  planRef: string | null;
  /** 결제수단(빌링키) 등록 여부. 응답에 없으면 모르는 것이므로 null이다. */
  hasPaymentMethod: boolean | null;
  /** 승인된 수금 일정의 다음 청구 예정일(ISO). 일정이 없으면 null이며 날짜를 만들지 않는다. */
  nextBillingAt: string | null;
  operationKind: string | null;
  operationState: string;
  pendingChargeCount: number;
  adjustmentRequiredCount: number;
  recentCharges: BillingCharge[];
};

function object(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function count(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0;
}

export function parseBillingDetails(value: unknown): BillingDetails | null {
  if (!object(value) || typeof value.state !== 'string' || !count(value.billableStores) ||
      !count(value.billingRevision) || typeof value.operationState !== 'string' ||
      !(value.operationKind === null || typeof value.operationKind === 'string') ||
      !count(value.pendingChargeCount) || !count(value.adjustmentRequiredCount) ||
      !Array.isArray(value.recentCharges)) return null;
  // 요약 필드는 서버가 항상 보내지만, 없으면 모르는 값으로 읽고 모양이 틀리면 거부한다.
  const planRef = value.planRef ?? null;
  const hasPaymentMethod = value.hasPaymentMethod ?? null;
  const nextBillingAt = value.nextBillingAt ?? null;
  if (!(planRef === null || typeof planRef === 'string') ||
      !(hasPaymentMethod === null || typeof hasPaymentMethod === 'boolean') ||
      !(nextBillingAt === null ||
        (typeof nextBillingAt === 'string' && !Number.isNaN(Date.parse(nextBillingAt))))) {
    return null;
  }
  const charges: BillingCharge[] = [];
  for (const charge of value.recentCharges) {
    if (!object(charge) || typeof charge.chargeId !== 'string' ||
        typeof charge.billingPeriod !== 'string' || !count(charge.billingRevision) ||
        typeof charge.status !== 'string' || !count(charge.billableStores) ||
        !(charge.amountMinor === null || count(charge.amountMinor)) ||
        !(charge.currency === null || typeof charge.currency === 'string') ||
        typeof charge.adjustmentRequired !== 'boolean') return null;
    charges.push({
      chargeId: charge.chargeId, billingPeriod: charge.billingPeriod,
      billingRevision: charge.billingRevision, status: charge.status,
      billableStores: charge.billableStores, amountMinor: charge.amountMinor,
      currency: charge.currency, adjustmentRequired: charge.adjustmentRequired,
    });
  }
  return {
    state: value.state, billableStores: value.billableStores,
    billingRevision: value.billingRevision, planRef, hasPaymentMethod, nextBillingAt,
    operationKind: value.operationKind,
    operationState: value.operationState, pendingChargeCount: value.pendingChargeCount,
    adjustmentRequiredCount: value.adjustmentRequiredCount, recentCharges: charges,
  };
}

export const CHARGE_LABELS: Record<string, string> = {
  PENDING: '청구 확인 중', UNKNOWN: '결제사 확인 중', SUCCEEDED: '수금 완료',
  DECLINED: '청구 거절', NOT_SENT: '청구하지 않음',
};
