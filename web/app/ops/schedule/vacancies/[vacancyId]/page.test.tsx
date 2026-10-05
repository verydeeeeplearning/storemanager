import { render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { getVerifiedIdentity } from '@/lib/auth';
import { loadStoreContext } from '@/lib/store-context-server';
import VacancyReviewPage from './page';

vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: vi.fn() }));
vi.mock('@/lib/shell-identity', () => ({ loadShellIdentity: vi.fn(async () => ({ initial: '점', role: '점주' })) }));
vi.mock('@/lib/store-context-server', () => ({ loadStoreContext: vi.fn() }));
vi.mock('@/components/AppShell', () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));
vi.mock('@/components/GraceBanner', () => ({ GraceBanner: () => null }));
vi.mock('@/components/VacancyFairnessReview', () => ({ VacancyFairnessReview: ({ vacancyId, storeId }: { vacancyId: string; storeId: string }) => <p>review:{vacancyId}:{storeId}</p> }));
vi.mock('@/components/VacancyCoordination', () => ({ VacancyCoordination: ({ vacancyId, storeId }: { vacancyId: string; storeId: string }) => <p>coordination:{vacancyId}:{storeId}</p> }));
const identity = vi.mocked(getVerifiedIdentity);
const context = vi.mocked(loadStoreContext);
const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const store = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const page = (vacancyId = id) => VacancyReviewPage({ params: Promise.resolve({ vacancyId }) });
beforeEach(() => { context.mockResolvedValue({ status: null, stores: [], selected: {
  id: store, name: '합성 매장', address: null, mapState: 'MATCH_CONFIRMED', onboardingState: 'COMPLETE',
  mapPlaceRef: null, candidates: [], mapSearchAttempted: true,
} }); });
afterEach(() => vi.clearAllMocks());

describe('owner vacancy review entry', () => {
  it.each(['owner', 'hq_admin', 'store_manager'])('uses only the selected store for current verified %s', async (role) => {
    identity.mockResolvedValue({ actorId: id, tenantId: id, role, accessToken: 'synthetic-token' });
    render(await page(id.toUpperCase()));
    expect(screen.getByText(`review:${id}:${store}`)).toBeTruthy();
    expect(screen.getByText(`coordination:${id}:${store}`)).toBeTruthy();
    expect(context).toHaveBeenCalledOnce();
  });
  it.each(['staff', 'auditor'])('does not mount the shared review or read stores for unsupported %s', async (role) => {
    identity.mockResolvedValue({ actorId: id, tenantId: id, role });
    render(await page());
    expect(screen.getByText('이 계정으로 점주 검토를 볼 수 없습니다.')).toBeTruthy();
    expect(context).not.toHaveBeenCalled();
    expect(screen.queryByText(/review:/)).toBeNull();
    expect(screen.queryByText(/coordination:/)).toBeNull();
  });
  it('shows no review before login', async () => {
    identity.mockResolvedValue(null);
    render(await page());
    expect(screen.getByRole('link', { name: '로그인' }).getAttribute('href')).toBe('/login');
    expect(context).not.toHaveBeenCalled();
    expect(screen.queryByText(/review:/)).toBeNull();
    expect(screen.queryByText(/coordination:/)).toBeNull();
  });
  it('rejects malformed IDs before mounting the shared read', async () => {
    identity.mockResolvedValue({ actorId: id, tenantId: id, role: 'owner' });
    render(await page('invalid'));
    expect(screen.getByText('요청 주소를 확인해 주세요.')).toBeTruthy();
    expect(context).not.toHaveBeenCalled();
  });
});
