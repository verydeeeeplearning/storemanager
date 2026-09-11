import type { ReactNode } from 'react';
import { render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { getVerifiedIdentity } from '@/lib/auth';
import { loadStoreContext } from '@/lib/store-context-server';
import StoreStandardsPage from './page';
import StaffStandardsPage from '../../work/standards/page';
import HeadquartersDistributionsPage from '../../ops/distributions/page';

vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: vi.fn() }));
vi.mock('@/lib/shell-identity', () => ({ loadShellIdentity: vi.fn(async () => ({ initial: 'A', role: '직원' })) }));
vi.mock('@/lib/store-context-server', () => ({ loadStoreContext: vi.fn() }));
vi.mock('next/navigation', () => ({ redirect: (url: string) => { throw new Error(`REDIRECT ${url}`); } }));
vi.mock('@/components/AppShell', () => ({ AppShell: ({ children }: { children: ReactNode }) => <main>{children}</main> }));
vi.mock('@/components/StaffShell', () => ({ StaffShell: ({ children }: { children: ReactNode }) => <main>{children}</main> }));
vi.mock('@/components/OperationDistributionInbox', () => ({ OperationDistributionInbox: (props: Record<string, unknown>) => <output aria-label="수신함 연결">{JSON.stringify(props)}</output> }));
const identity = vi.mocked(getVerifiedIdentity);
const ID = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const STORE = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
beforeEach(() => {
  identity.mockResolvedValue({ actorId: 'real-actor', tenantId: ID, role: 'owner' });
  vi.mocked(loadStoreContext).mockResolvedValue({ status: null, stores: [], selected: null });
});
afterEach(() => vi.clearAllMocks());
describe('HQ02 authenticated route bindings', () => {
  it('passes explicit store and distribution from direct URL rather than replacing them with shell selection', async () => {
    render(await StoreStandardsPage({ searchParams: Promise.resolve({ storeId: STORE, distribution: ID }) }));
    expect(JSON.parse(screen.getByLabelText('수신함 연결').textContent!)).toMatchObject({ actorId: 'real-actor', role: 'owner', initialStoreId: STORE, distributionId: ID, mode: 'store' });
  });
  it('preserves explicit no-store for manager screen and auto resolution for staff screen', async () => {
    const view = render(await StoreStandardsPage({ searchParams: Promise.resolve({}) }));
    expect(JSON.parse(screen.getByLabelText('수신함 연결').textContent!).initialStoreId).toBeNull();
    view.unmount();
    render(await StaffStandardsPage({ searchParams: Promise.resolve({}) }));
    expect(JSON.parse(screen.getByLabelText('수신함 연결').textContent!)).not.toHaveProperty('initialStoreId');
  });
  it('keeps staff deep links in the staff shell and requires authenticated identity', async () => {
    identity.mockResolvedValue({ actorId: 'real-staff', tenantId: ID, role: 'staff' });
    await expect(StoreStandardsPage({ searchParams: Promise.resolve({ storeId: STORE, distribution: ID }) })).rejects.toThrow(`REDIRECT /work/standards?storeId=${STORE}&distribution=${ID}`);
    await expect(StoreStandardsPage({ searchParams: Promise.resolve({ distribution: 'invalid' }) })).rejects.toThrow('REDIRECT /work/standards?distribution=invalid');
    await expect(HeadquartersDistributionsPage({ searchParams: Promise.resolve({ distribution: ID }) })).rejects.toThrow(`REDIRECT /work/standards?distribution=${ID}`);
    identity.mockResolvedValue(null);
    await expect(StaffStandardsPage({ searchParams: Promise.resolve({}) })).rejects.toThrow('REDIRECT /login');
  });
  it('invalid selectors never mount a fetching inbox; HQ overview never silently consumes a store query', async () => {
    const view = render(await StoreStandardsPage({ searchParams: Promise.resolve({ distribution: [ID, ID] }) }));
    expect(screen.queryByLabelText('수신함 연결')).toBeNull();
    expect(screen.getByRole('alert')).toBeTruthy(); view.unmount();
    render(await HeadquartersDistributionsPage({ searchParams: Promise.resolve({ storeId: STORE }) }));
    expect(screen.queryByLabelText('수신함 연결')).toBeNull();
  });
});
