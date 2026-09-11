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
    billingRevision: value.billingRevision, operationKind: value.operationKind,
    operationState: value.operationState, pendingChargeCount: value.pendingChargeCount,
    adjustmentRequiredCount: value.adjustmentRequiredCount, recentCharges: charges,
  };
}

export const CHARGE_LABELS: Record<string, string> = {
  PENDING: '청구 확인 중', UNKNOWN: '결제사 확인 중', SUCCEEDED: '수금 완료',
  DECLINED: '청구 거절', NOT_SENT: '청구하지 않음',
};
