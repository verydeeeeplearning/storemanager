import { fireEvent, render, screen, waitFor, cleanup } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import InspectionSessionPage from '@/app/ops/sessions/[sessionId]/page';

const state = vi.hoisted(() => ({
  selected: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
  stores: [{ id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', name: 'A 매장' }, { id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', name: 'B 매장' }],
  refresh: vi.fn(),
}));
vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: state.refresh }), notFound: () => { throw new Error('notFound'); } }));
vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: async () => ({ role: 'owner' }) }));
vi.mock('@/lib/shell-identity', () => ({ loadShellIdentity: async () => ({}) }));
vi.mock('@/lib/store-context-server', () => ({ loadStoreContext: async () => ({ status: null,
  selected: state.stores.find((store) => store.id === state.selected), stores: state.stores }) }));
vi.mock('@/components/AppShell', () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));
vi.mock('@/components/GraceBanner', () => ({ GraceBanner: () => null }));
vi.mock('@/components/InspectionSession', () => ({ InspectionSession: ({ storeId }: { storeId: string }) => <p>inspection:{storeId}</p> }));
const A = state.stores[0]; const B = state.stores[1];
beforeEach(() => { state.selected = A.id; state.refresh.mockClear(); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const page = (storeId?: string | string[]) => InspectionSessionPage({
  params: Promise.resolve({ sessionId: '11111111-1111-4111-8111-111111111111' }), searchParams: Promise.resolve({ storeId }),
});

it('keeps the existing selection without a query and gates a different authorized store until explicit selection', async () => {
  const fetch = vi.fn(async (_url: string, _init: RequestInit) => new Response('{}', { status: 200 })); vi.stubGlobal('fetch', fetch);
  render(await page()); expect(screen.getByText(`inspection:${A.id}`)).toBeTruthy(); cleanup();
  render(await page(B.id));
  expect(screen.queryByText(`inspection:${B.id}`)).toBeNull();
  expect(screen.getByText('현재 선택 매장: A 매장')).toBeTruthy();
  expect(fetch).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: 'B 매장 선택 후 점검 열기' }));
  await waitFor(() => expect(state.refresh).toHaveBeenCalledOnce());
  expect(JSON.parse(String(fetch.mock.calls[0][1].body))).toEqual({ storeId: B.id });
  cleanup(); state.selected = B.id; render(await page(B.id));
  expect(screen.getByText(`inspection:${B.id}`)).toBeTruthy();
  expect(screen.queryByRole('region', { name: '점검 매장 확인' })).toBeNull();
});

it.each(['invalid', 'cccccccc-cccc-4ccc-8ccc-cccccccccccc', [B.id, B.id]])('rejects malformed, unauthorized and repeated store queries: %s', async (value) => {
  await expect(page(value)).rejects.toThrow('notFound');
});

it('keeps the current store and permits a retry when selection is denied', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 403 })));
  render(await page(B.id));
  const button = screen.getByRole('button', { name: 'B 매장 선택 후 점검 열기' }) as HTMLButtonElement;
  fireEvent.click(button);
  await screen.findByRole('alert');
  expect(button.disabled).toBe(false);
  expect(state.refresh).not.toHaveBeenCalled();
  expect(screen.queryByText(`inspection:${B.id}`)).toBeNull();
});
