import { beforeEach, describe, expect, it, vi } from 'vitest';
import { FeatureScreenShell } from './FeatureScreenShell';

const { loadFeatureView } = vi.hoisted(() => ({ loadFeatureView: vi.fn() }));
vi.mock('@/lib/feature-server', () => ({ loadFeatureView }));
vi.mock('@/lib/ops-deep-server', () => ({ seoulToday: () => '2026-09-10' }));
vi.mock('@/lib/shell-identity', () => ({ loadShellIdentity: async () => ({ initial: 'B', role: 'owner' }) }));
vi.mock('@/lib/store-context-server', () => ({
  loadStoreContext: async () => ({ status: null, selected: { id: 'store-a', name: 'A' } }),
}));
vi.mock('@/components/AppShell', () => ({ AppShell: () => null }));

beforeEach(() => vi.clearAllMocks());

describe('paid feature action reachability', () => {
  it.each([
    { kind: 'unavailable', reason: 'denied' },
    { kind: 'unavailable', reason: 'signed_out' },
    { kind: 'gated', flag: 'F05_MARGIN_GUARD' },
  ])('does not render executable footer after $kind / $reason', async (load) => {
    loadFeatureView.mockResolvedValue(load);
    const footer = vi.fn(() => null);
    await FeatureScreenShell({ feature: 'F05', title: 'Margin', subtitle: 'Today', parse: () => null, footer });
    expect(footer).not.toHaveBeenCalled();
  });

  it('preserves input recovery for an authorized but incomplete read model', async () => {
    loadFeatureView.mockResolvedValue({ kind: 'ok', data: { status: 'blocked' } });
    const footer = vi.fn(() => null);
    await FeatureScreenShell({ feature: 'F05', title: 'Margin', subtitle: 'Today', parse: () => null, footer });
    expect(footer).toHaveBeenCalledOnce();
  });
});
