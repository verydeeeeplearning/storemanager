import 'server-only';

import { cache } from 'react';
import { getVerifiedIdentity } from '@/lib/auth';
import { parseBillingDetails, type BillingDetails } from '@/lib/billing-details';

export const loadBillingDetails = cache(async (): Promise<BillingDetails | null> => {
  const identity = await getVerifiedIdentity();
  const apiUrl = process.env.STOREOS_API_URL;
  if (!identity?.accessToken || !apiUrl) return null;
  try {
    const response = await fetch(`${apiUrl.replace(/\/$/, '')}/v1/billing/subscriptions/current`, {
      headers: { authorization: `Bearer ${identity.accessToken}` },
      cache: 'no-store',
      signal: AbortSignal.timeout(10_000),
    });
    return response.ok ? parseBillingDetails(await response.json()) : null;
  } catch {
    return null;
  }
});
