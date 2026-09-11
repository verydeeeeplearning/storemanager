import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { GraceBanner } from './GraceBanner';

describe('subscription state takes precedence over onboarding trial copy', () => {
  it.each(['CANCELLED', 'PAYMENT_DECLINED', 'PAST_DUE'])(
    '%s does not offer a fresh trial', (billingState) => {
      render(<GraceBanner status={{
        workspaceState: 'ONBOARDING_TRIAL', ddayAt: '2026-09-24T00:00:00Z',
        daysRemaining: 14, billingState, billableStores: 3, stores: [],
      }} />);
      expect(screen.queryByText(/체험 D-/)).toBeNull();
      expect(screen.getByRole('link', { name: '결제 상태 확인' }).getAttribute('href'))
        .toBe('/settings/billing');
      expect(screen.getByText(/기록은 그대로 보관/)).toBeTruthy();
    },
  );
});
