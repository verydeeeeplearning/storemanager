import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { ManagerConversationPanel, ManagerPanelLink, ManagerWorkspace, ManagerPanelScope } from './ManagerConversationPanel';
import { isInAppLeave } from '@/lib/leave-guard';

vi.mock('./ManagerConversationSurface', () => ({
  ManagerConversationSurface: ({ store }: { store: { name: string } | null }) => <div>
    <p>{store?.name ?? '매장 선택 필요'}</p><textarea aria-label="대화 초안" />
  </div>,
}));
const STORE = { id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', name: '성수점' };
let compact = false;
const showModal = vi.fn(function(this: HTMLDialogElement) { this.open = true; });
beforeEach(() => {
  compact = false; showModal.mockClear();
  Object.defineProperties(HTMLDialogElement.prototype, {
    show: { configurable: true, value: function(this: HTMLDialogElement) { this.open = true; } },
    showModal: { configurable: true, value: showModal },
    close: { configurable: true, value: function(this: HTMLDialogElement) { this.open = false; } },
  });
  vi.stubGlobal('matchMedia', () => ({ matches: compact, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ items: [], next_cursor: null }))));
});
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

function mount() {
  return render(<ManagerConversationPanel store={STORE} stores={[STORE]}>
    <div><label>작성 중인 업무<input defaultValue="재고 검토 중" /></label>
      <ManagerPanelLink href="/manager">매니저</ManagerPanelLink></div>
  </ManagerConversationPanel>);
}
it('opens alongside the current page with GET only and preserves both drafts across close/reopen', async () => {
  mount();
  expect(fetch).not.toHaveBeenCalled();
  const path = location.pathname;
  const opener = screen.getByRole('link', { name: '매니저' });
  fireEvent.click(opener);
  await screen.findByRole('dialog');
  await screen.findByLabelText('대화 초안');
  expect(screen.getByRole('dialog', { name: '매니저 대화' }).getAttribute('aria-modal')).toBeNull();
  expect(location.pathname).toBe(path);
  expect((screen.getByLabelText('작성 중인 업무') as HTMLInputElement).value).toBe('재고 검토 중');
  fireEvent.change(screen.getByLabelText('대화 초안'), { target: { value: '확인할 내용' } });
  fireEvent.click(screen.getByRole('button', { name: '대화 패널 닫기' }));
  await waitFor(() => expect(document.activeElement).toBe(opener));
  fireEvent.click(opener);
  await screen.findByRole('dialog');
  expect((screen.getByLabelText('대화 초안') as HTMLTextAreaElement).value).toBe('확인할 내용');
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(vi.mocked(fetch).mock.calls[0][1]?.method ?? 'GET').toBe('GET');
  fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' });
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
});

it('uses a native modal sheet in narrow viewports and returns focus after Escape', async () => {
  compact = true; mount();
  const opener = screen.getByRole('link', { name: '매니저' });
  fireEvent.click(opener);
  const panel = await screen.findByRole('dialog', { name: '매니저 대화' });
  expect(panel.getAttribute('aria-modal')).toBe('true');
  expect(showModal).toHaveBeenCalledTimes(1);
  fireEvent.keyDown(panel, { key: 'Escape' });
  await waitFor(() => expect(document.activeElement).toBe(opener));
});

it('opens and expands the conversation without leaving the current workspace', async () => {
  mount();
  const leaving: boolean[] = [];
  const capture = (event: MouseEvent) => leaving.push(isInAppLeave(event, new URL('/manager/context', location.href)));
  document.addEventListener('click', capture, true);
  try {
    fireEvent.click(screen.getByRole('link', { name: '매니저' }));
    await screen.findByRole('dialog');
    await screen.findByLabelText('대화 초안');
    expect(leaving.at(-1)).toBe(false);
    const expand = screen.getByRole('button', { name: '넓게 보기' });
    fireEvent.click(expand);
    expect(leaving.at(-1)).toBe(false);
    expect(screen.getByRole('button', { name: '폭 줄이기' }).getAttribute('aria-pressed')).toBe('true');
  } finally { document.removeEventListener('click', capture, true); }
});

const STORES = [STORE, { id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', name: '강남점' }];
function WorkspacePage({ page, scopeKey = 'owner:성수점', store = STORE }: { page: string; scopeKey?: string; store?: typeof STORE }) {
  return <ManagerPanelScope scopeKey={scopeKey} store={store} stores={STORES} enabled>
    <div data-workspace-shell><h1>{page}</h1><ManagerPanelLink href="/manager">매니저</ManagerPanelLink></div>
  </ManagerPanelScope>;
}

it('retains the same conversation and draft when a page unmounts during navigation', async () => {
  const view = render(<ManagerWorkspace><WorkspacePage key="today" page="오늘" /></ManagerWorkspace>);
  fireEvent.click(screen.getByRole('link', { name: '매니저' }));
  await screen.findByRole('dialog');
  const draft = await screen.findByLabelText('대화 초안');
  fireEvent.change(draft, { target: { value: '매장을 살펴보며 작성 중' } });
  view.rerender(<ManagerWorkspace><WorkspacePage key="ops" page="운영" /></ManagerWorkspace>);
  expect(screen.getByRole('heading', { name: '운영' })).toBeTruthy();
  expect(screen.getByLabelText('대화 초안')).toBe(draft);
  expect((draft as HTMLTextAreaElement).value).toBe('매장을 살펴보며 작성 중');
  expect(fetch).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole('button', { name: '대화 패널 닫기' }));
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole('link', { name: '매니저' })));
});

it('clears private conversation state on store or identity change and on leaving the workspace', async () => {
  const view = render(<ManagerWorkspace><WorkspacePage page="오늘" /></ManagerWorkspace>);
  fireEvent.click(screen.getByRole('link', { name: '매니저' }));
  fireEvent.change(await screen.findByLabelText('대화 초안'), { target: { value: '성수점 비공개 초안' } });
  view.rerender(<ManagerWorkspace><WorkspacePage page="운영" scopeKey="owner:강남점" store={STORES[1]} /></ManagerWorkspace>);
  expect(screen.queryByLabelText('대화 초안')).toBeNull();
  expect(screen.queryByRole('dialog')).toBeNull();
  fireEvent.click(screen.getByRole('link', { name: '매니저' }));
  expect((await screen.findByLabelText('대화 초안') as HTMLTextAreaElement).value).toBe('');
  expect(screen.getByText('강남점')).toBeTruthy();
  view.rerender(<ManagerWorkspace><WorkspacePage page="오늘" scopeKey="another-owner:강남점" store={STORES[1]} /></ManagerWorkspace>);
  expect(screen.queryByLabelText('대화 초안')).toBeNull();
  view.rerender(<ManagerWorkspace><h1>로그인</h1></ManagerWorkspace>);
  expect(screen.queryByRole('dialog', { hidden: true })).toBeNull();
});

it('opens a direct conversation return in the shared panel and retains it on the next page', async () => {
  const request = { initial: { ok: true as const, page: { items: [], next_cursor: null } }, store: STORE, location: null };
  const view = render(<ManagerWorkspace><ManagerPanelScope scopeKey="owner:성수점" store={STORE} stores={STORES} enabled request={request}>
    <h1>매니저</h1>
  </ManagerPanelScope></ManagerWorkspace>);
  await screen.findByRole('dialog');
  const draft = await screen.findByLabelText('대화 초안');
  fireEvent.change(draft, { target: { value: '복귀한 대화의 초안' } });
  expect(fetch).not.toHaveBeenCalled();
  view.rerender(<ManagerWorkspace><WorkspacePage page="맡긴 일" /></ManagerWorkspace>);
  expect(screen.getByLabelText('대화 초안')).toBe(draft);
  expect((draft as HTMLTextAreaElement).value).toBe('복귀한 대화의 초안');
});

it('keeps modified clicks as ordinary links and retries a failed conversation read', async () => {
  mount();
  const opener = screen.getByRole('link', { name: '매니저' });
  fireEvent.click(opener, { ctrlKey: true });
  expect(fetch).not.toHaveBeenCalled();
  vi.mocked(fetch).mockRejectedValueOnce(new Error('offline'));
  fireEvent.click(opener);
  fireEvent.click(await screen.findByRole('button', { name: '대화 다시 불러오기' }));
  await screen.findByLabelText('대화 초안');
  expect(fetch).toHaveBeenCalledTimes(2);
});

it.each(['closed', 'unmounted'])('ignores a queued viewport change after the dialog is %s', async (state) => {
  let changed: (() => void) | undefined;
  const media = { matches: false, addEventListener: (_name: string, callback: () => void) => { changed = callback; }, removeEventListener: vi.fn() };
  vi.stubGlobal('matchMedia', () => media);
  showModal.mockImplementation(function(this: HTMLDialogElement) {
    if (!this.isConnected) throw new DOMException('The element is not in a Document.', 'InvalidStateError');
    this.open = true;
  });
  const view = mount();
  fireEvent.click(screen.getByRole('link', { name: '매니저' }));
  await screen.findByRole('dialog');
  const queued = changed!;
  if (state === 'unmounted') view.unmount();
  else fireEvent.click(screen.getByRole('button', { name: '대화 패널 닫기' }));
  media.matches = true;
  await act(async () => { queued(); await new Promise<void>((resolve) => requestAnimationFrame(() => resolve())); });
  expect(showModal).not.toHaveBeenCalled();
});
