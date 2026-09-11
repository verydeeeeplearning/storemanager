// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import Page from './page';
import { getVerifiedIdentity } from '@/lib/auth';

vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: vi.fn() }));
vi.mock('@/lib/shell-identity', () => ({ loadShellIdentity: async () => ({ initial:'A', role:'점주' }) }));
vi.mock('@/lib/store-context-server', () => ({ loadStoreContext: async () => ({ status:{}, selected:{ id:'store-one', name:'1호점' } }) }));
vi.mock('@/lib/ops-deep-server', () => ({ seoulToday: () => '2026-09-10', loadAssigneeNames: async () => new Map(), loadChecklistBoard: async () => ({ kind:'ok', data:{} }) }));
vi.mock('@/components/AppShell', () => ({ AppShell: ({ children }:React.PropsWithChildren) => <main>{children}</main> }));
vi.mock('@/components/BackLink', () => ({ BackLink: () => null }));
vi.mock('@/components/GraceBanner', () => ({ GraceBanner: () => null }));
vi.mock('@/components/InspectionSessionList', () => ({ InspectionSessionList: () => null }));
vi.mock('@/components/ChecklistJudgmentBoard', () => ({ ChecklistJudgmentBoard: ({ judgeable }:{ judgeable:boolean }) => <div data-testid="judge" data-allowed={judgeable} /> }));
vi.mock('@/components/InspectionSessionCreate', () => ({ InspectionSessionCreate: () => <div data-testid="create" /> }));
afterEach(cleanup);
it.each(['owner','hq_admin','store_manager','staff','auditor'])('uses verified %s role rather than the localized shell label', async (role) => {
  vi.mocked(getVerifiedIdentity).mockResolvedValue({ role } as Awaited<ReturnType<typeof getVerifiedIdentity>>);
  render(await Page());
  const expected = ['owner','hq_admin','store_manager'].includes(role);
  expect(screen.queryByTestId('create') !== null).toBe(expected);
  expect(screen.getByTestId('judge').getAttribute('data-allowed')).toBe(String(expected));
});
