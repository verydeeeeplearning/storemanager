import { render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { getVerifiedIdentity } from '@/lib/auth';
import VacancyRequestPage from './page';

vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: vi.fn() }));
vi.mock('@/lib/shell-identity', () => ({ loadShellIdentity: vi.fn(async () => ({ initial: '직', role: '직원' })) }));
vi.mock('@/components/StaffShell', () => ({ StaffShell: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));
vi.mock('@/components/StaffAvailabilityReply', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/components/StaffAvailabilityReply')>();
  return { StaffAvailabilityReply: ({ vacancyId }: { vacancyId: string }) =>
    realReply.enabled ? <actual.StaffAvailabilityReply vacancyId={vacancyId} /> : <p>own-request:{vacancyId}</p> };
});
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
    expect(screen.getByRole('link', { name: '로그인' }).getAttribute('href')).toBe(`/login?next=%2Fwork%2Fvacancies%2F${id}`);
  });
  it('refuses malformed request IDs without rendering a client read', async () => {
    identity.mockResolvedValue({ actorId: id, tenantId: id, role: 'staff' });
    render(await page('not-a-request'));
    expect(screen.getByText(/요청 주소를 확인해 주세요/)).toBeTruthy();
    expect(screen.queryByText(/own-request:/)).toBeNull();
  });
});

const realReply = vi.hoisted(() => ({ enabled: false }));
afterEach(() => { realReply.enabled = false; vi.unstubAllGlobals(); });

describe('U07 request page current-authority boundary', () => {
  it('does not read private request fields for a verified owner even when the actual child is available', async () => {
    realReply.enabled = true;
    const fetcher = vi.fn(); vi.stubGlobal('fetch', fetcher);
    identity.mockResolvedValue({ actorId: id, tenantId: id, role: 'owner', accessToken: 'synthetic-owner-token' });
    render(await page());
    expect(screen.getByText(/직원 계정과 요청받은 매장을 확인해 주세요/)).toBeTruthy();
    expect(screen.queryByRole('button')).toBeNull();
    expect(screen.queryByRole('textbox')).toBeNull();
    expect(fetcher).not.toHaveBeenCalled();
  });

  it('uses the actual client no-store read and closes a wrong-store 403 before parsing private fields or offering actions', async () => {
    realReply.enabled = true;
    const response = new Response(JSON.stringify({ private_reason: 'synthetic-hidden-private-field', other_staff: ['synthetic-other-staff'] }), { status: 403 });
    const json = vi.spyOn(response, 'json');
    const fetcher = vi.fn().mockResolvedValue(response); vi.stubGlobal('fetch', fetcher);
    identity.mockResolvedValue({ actorId: id, tenantId: id, role: 'staff', accessToken: 'synthetic-other-store-token' });
    render(await page());
    expect(await screen.findByText(/이 계정으로 요청을 볼 수 없습니다/)).toBeTruthy();
    expect(fetcher).toHaveBeenCalledOnce();
    expect(fetcher.mock.calls[0][0]).toBe(`/api/vacancies/${id}/me`);
    expect(fetcher.mock.calls[0][1]).toMatchObject({ cache: 'no-store' });
    expect(fetcher.mock.calls[0][1].method).toBeUndefined();
    expect(json).not.toHaveBeenCalled();
    expect(screen.queryByRole('button')).toBeNull();
    expect(screen.queryByRole('textbox')).toBeNull();
    expect(document.body.textContent).not.toMatch(/synthetic-hidden-private-field|synthetic-other-staff/);
  });
});
