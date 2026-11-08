import type { ReactNode } from 'react';
import { render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { getVerifiedIdentity } from '@/lib/auth';
import StorePage from './page';
import ContextPage from '../manager/context/page';

vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: vi.fn() }));
vi.mock('@/lib/shell-identity', () => ({ loadShellIdentity: async () => ({ initial: 'O', role: '점주' }) }));
vi.mock('@/lib/store-context-server', () => ({ loadStoreContext: async () => ({ status: null,
  selected: { id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', name: '선택한 두 번째 매장' } }) }));
vi.mock('@/lib/onboarding-server', () => ({ loadEntitlements: async () => [
  { feature: 'F05', state: 'UNLOCKED' }, { feature: 'F07', state: 'LOCKED_POLICY' },
] }));
vi.mock('@/components/AppShell', () => ({ AppShell: ({ title, children }: { title: string; children: ReactNode }) => <main><h1>{title}</h1>{children}</main> }));
vi.mock('@/components/ManagerMemoryPanel', () => ({ ManagerMemoryPanel: ({ store }: { store: { name: string } }) => <section aria-label="매장 기억">{store.name}</section> }));
vi.mock('@/components/ManagerTaskInteraction', () => ({ ManagerInteractionDefault: ({ storeId }: { storeId: string }) => <p>진행 방식: {storeId}</p> }));

it.each(['owner', 'hq_admin', 'store_manager'])('retains feature gates and adds only authorized store memory for %s', async (role) => {
  vi.mocked(getVerifiedIdentity).mockResolvedValue({ tenantId: 'tenant', actorId: 'actor', role });
  render(await StorePage());
  expect(screen.getByRole('heading', { name: '우리 가게' })).toBeTruthy();
  expect(screen.getByRole('link', { name: '마진 분석' }).getAttribute('href')).toBe('/store/margin');
  expect(screen.queryByRole('link', { name: '재고·발주' })).toBeNull();
  expect(screen.getByText(/권한이 필요합니다 — 계정 관리자에게 요청하세요/)).toBeTruthy();
  expect(screen.getByText('진행 방식: bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb')).toBeTruthy();
  expect(screen.queryByRole('region', { name: '매장 기억' }) !== null).toBe(role !== 'store_manager');
});

it('uses the same store implementation for the previous manager context address', () => {
  expect(ContextPage).toBe(StorePage);
});
