import { describe, expect, it } from 'vitest';
import { parseBillingDetails } from './billing-details';

const payload = {
  state: 'CANCELLED', billableStores: 5, billingRevision: 6,
  operationKind: 'SUBSCRIPTION_CANCEL', operationState: 'UNKNOWN',
  pendingChargeCount: 0, adjustmentRequiredCount: 1,
  recentCharges: [{ chargeId: 'c1', billingPeriod: '2026-08', billingRevision: 4,
    status: 'SUCCEEDED', billableStores: 3, amountMinor: null, currency: null,
    adjustmentRequired: true, provider_ref: 'must-not-reach-client' }],
};

describe('billing details boundary', () => {
  it('preserves unknown amounts, historical quantity, and strips provider fields', () => {
    const parsed = parseBillingDetails(payload);
    expect(parsed?.recentCharges[0].amountMinor).toBeNull();
    expect(parsed?.recentCharges[0].billableStores).toBe(3);
    expect(JSON.stringify(parsed)).not.toContain('must-not-reach-client');
  });

  it.each([null, {}, { ...payload, pendingChargeCount: -1 },
    { ...payload, recentCharges: [...payload.recentCharges, {}] }])(
    'rejects missing or partial history rather than silently dropping rows', (value) => {
      expect(parseBillingDetails(value)).toBeNull();
    },
  );
});
