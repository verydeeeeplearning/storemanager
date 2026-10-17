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

describe('billing details: subscription summary fields', () => {
  it('keeps the plan, card status and the approved next billing date', () => {
    const parsed = parseBillingDetails({
      ...payload, state: 'PAYMENT_ACTIVE', planRef: 'plan_standard', hasPaymentMethod: true,
      nextBillingAt: '2027-01-01T00:00:00Z',
    });
    expect(parsed?.planRef).toBe('plan_standard');
    expect(parsed?.hasPaymentMethod).toBe(true);
    expect(parsed?.nextBillingAt).toBe('2027-01-01T00:00:00Z');
  });

  it('reads an unknown summary as unknown, never as a card or a date', () => {
    const parsed = parseBillingDetails(payload);
    expect(parsed?.planRef).toBeNull();
    expect(parsed?.hasPaymentMethod).toBeNull();
    expect(parsed?.nextBillingAt).toBeNull();
  });

  it.each([{ nextBillingAt: 'not a date' }, { nextBillingAt: 20270101 }, { planRef: 5 },
    { hasPaymentMethod: 'yes' }])('rejects a malformed summary field %j', (extra) => {
    expect(parseBillingDetails({ ...payload, ...extra })).toBeNull();
  });
});
