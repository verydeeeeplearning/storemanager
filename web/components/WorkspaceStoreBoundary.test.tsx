import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
vi.mock('./NavPending', () => ({ NavPending: () => null }));
vi.mock('./ManagerSessionRefresh', () => ({ ManagerSessionRefresh: () => null }));
vi.mock('./StoreScopeNotice', () => ({ StoreScopeNotice: () => null }));
vi.mock('./StoreSwitcher', () => ({ StoreSwitcher: () => null }));
vi.mock('./ScrollMemory', () => ({ ScrollMemory: () => null }));
vi.mock('@/lib/manager-server', () => ({ loadTodayBriefing: async () => null }));
vi.mock('@/lib/store-context-server', () => ({ loadStoreContext: async () => ({ stores: [], selected: null }) }));
import { AppShellView } from './AppShell';

function workspace(sessionKey: string) {
  return <AppShellView active="store" title="우리 가게" identity={{ initial: 'O', role: '점주' }}
    stores={[]} selectedId={null} scope="매장" urgent={[]} sessionKey={sessionKey} managerEnabled>
    <input aria-label="업무 입력" defaultValue="새 입력" />
  </AppShellView>;
}
it.each(['owner:second-store', 'another-owner:first-store'])('clears previous workspace input when its verified scope changes to %s', (next) => {
  const view = render(workspace('owner:first-store'));
  const input = screen.getByLabelText('업무 입력');
  fireEvent.change(input, { target: { value: '이전 문맥의 입력' } });
  view.rerender(workspace('owner:first-store'));
  expect(screen.getByLabelText('업무 입력')).toBe(input);
  view.rerender(workspace(next));
  expect((screen.getByLabelText('업무 입력') as HTMLInputElement).value).toBe('새 입력');
  expect(input.isConnected).toBe(false);
});
