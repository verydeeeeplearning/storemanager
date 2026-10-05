import { render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { getVerifiedIdentity } from '@/lib/auth';
import VacancyRequestPage from './page';

vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: vi.fn() }));
vi.mock('@/lib/shell-identity', () => ({ loadShellIdentity: vi.fn(async () => ({ initial: '직', role: '직원' })) }));
vi.mock('@/components/StaffShell', () => ({ StaffShell: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));
vi.mock('@/components/StaffAvailabilityReply', () => ({ StaffAvailabilityReply: ({ vacancyId }: { vacancyId: string }) => <p>own-request:{vacancyId}</p> }));
const identity = vi.mocked(getVerifiedIdentity);
const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const page = (vacancyId = id) => VacancyRequestPage({ params: Promise.resolve({ vacancyId }) });
afterEach(() => vi.clearAllMocks());

describe('staff vacancy request entry', () => {
  it('opens the same staff request with canonical ID and without the owner onboarding path', async () => {
    identity.mockResolvedValue({ actorId: id, tenantId: id, role: 'staff', accessToken: 'staff-token' });
    render(await page(id.toUpperCase()));
    expect(screen.getByText(`own-request:${id}`)).toBeTruthy();
    expect(screen.getByRole('link', { name: '내 근무표로 돌아가기' }).getAttribute('href')).toBe('/work/schedule');
  });
  it.each(['owner', 'store_manager', 'hq_admin'])('does not load staff request details for %s', async (role) => {
    identity.mockResolvedValue({ actorId: id, tenantId: id, role });
    render(await page());
    expect(screen.queryByText(`own-request:${id}`)).toBeNull();
    expect(screen.getByText(/직원 계정과 요청받은 매장을 확인해 주세요/)).toBeTruthy();
  });
  it('shows no request details before login', async () => {
    identity.mockResolvedValue(null);
    render(await page());
    expect(screen.queryByText(`own-request:${id}`)).toBeNull();
    expect(screen.getByRole('link', { name: '로그인' }).getAttribute('href')).toBe('/login');
  });
  it('refuses malformed request IDs without rendering a client read', async () => {
    identity.mockResolvedValue({ actorId: id, tenantId: id, role: 'staff' });
    render(await page('not-a-request'));
    expect(screen.getByText(/요청 주소를 확인해 주세요/)).toBeTruthy();
    expect(screen.queryByText(/own-request:/)).toBeNull();
  });
});
