import { render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

vi.mock('@/components/NavPending', () => ({ NavPending: () => null }));
vi.mock('@/components/ManagerSessionRefresh', () => ({ ManagerSessionRefresh: () => null }));
vi.mock('@/components/StoreSwitcher', () => ({
  StoreSwitcher: ({ selectedId }: { selectedId: string | null }) => (
    <span data-testid="store-switcher">{selectedId ?? 'none'}</span>
  ),
}));
vi.mock('@/components/StoreScopeNotice', () => ({ StoreScopeNotice: () => null }));
vi.mock('@/lib/manager-server', () => ({ loadTodayBriefing: async () => null }));
vi.mock('@/lib/store-context-server', () => ({
  loadStoreContext: async () => ({ stores: [], selected: null }),
}));

import { AppShellView } from './AppShell';
import { briefingItem } from '@/test/briefing-fixture';

const store = { id: 'aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa', name: '칠곡점' };

function shell(overrides: Partial<Parameters<typeof AppShellView>[0]> = {}) {
  return render(
    <AppShellView
      active="manager"
      title="매니저"
      identity={{ initial: '', role: '점주' }}
      sessionKey="owner:store"
      managerEnabled
      stores={[]}
      selectedId={store.id}
      scope={store.name}
      urgent={[]}
      degraded={false}
      {...overrides}
    >
      <p>본문</p>
    </AppShellView>,
  );
}

describe('AppShell', () => {
  it('shares all existing destinations with the manager and marks only the current one', () => {
    shell({ active: 'work' });
    const nav = screen.getByRole('navigation', { name: '주요 메뉴' });
    // 브랜드 링크를 뺀 목적지 목록만 센다.
    const links = within(within(nav).getAllByRole('list')[0]).getAllByRole('link');
    expect(links.map((link) => link.textContent)).toEqual(['매니저', '맡긴 일', '오늘', '알림함', '운영', '우리 가게', '등록 진행', '설정']);
    expect(links.filter((link) => link.getAttribute('aria-current') === 'page').map((link) => link.textContent)).toEqual(['맡긴 일']);
  });

  it('🔒 marks focus mode only when asked, and keeps the menu for wide screens (webapp-upgrade F1)', () => {
    const plain = shell();
    expect(plain.container.querySelector('.pos-shell')?.getAttribute('data-focus')).toBeNull();
    plain.unmount();

    const focused = shell({ focus: true });
    expect(focused.container.querySelector('.pos-shell')?.getAttribute('data-focus')).toBe('true');
    // 숨김은 768px 이하 CSS 가 맡는다. 넓은 화면의 왼쪽 메뉴는 그대로 그린다.
    expect(screen.getByRole('navigation', { name: '주요 메뉴' })).toBeTruthy();
  });

  it('starts with a skip link to the main landmark', () => {
    shell();
    const skip = screen.getAllByRole('link')[0];
    expect(skip.textContent).toBe('본문으로 건너뛰기');
    expect(skip.getAttribute('href')).toBe('#pos-content');
    expect(screen.getByRole('main').id).toBe('pos-content');
  });

  it('keeps role and selected store at the top of the screen', () => {
    shell();
    const header = screen.getByRole('banner');
    expect(within(header).getByText('점주')).toBeTruthy();
    expect(within(header).getByText('칠곡점')).toBeTruthy();
  });

  it('shows the scope label it is given instead of implying all stores', () => {
    shell({ selectedId: null, scope: '매장 정보를 불러오지 못했어요' });
    expect(within(screen.getByRole('banner')).getByText('매장 정보를 불러오지 못했어요')).toBeTruthy();
  });

  it('keeps today in the same shared navigation', () => {
    shell();
    const back = within(screen.getByRole('navigation', { name: '주요 메뉴' })).getByRole('link', { name: '오늘' });
    expect(back.getAttribute('href')).toBe('/today');
  });

  it('puts urgent cases above the backend failure notice', () => {
    shell({
      degraded: true,
      urgent: [briefingItem({ id: 'u1', case_id: 'c1', title: '냉장고 고장' })],
    });
    const alert = screen.getByRole('alert');
    const status = screen.getByRole('status');
    expect(alert.compareDocumentPosition(status) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(status.textContent).toContain('불러오지 못했어요');
    expect(status.textContent).not.toContain('열리지 않은');
  });

  it('does not show a failure notice when the backend answered', () => {
    shell();
    expect(screen.queryByRole('status')).toBeNull();
  });

});
