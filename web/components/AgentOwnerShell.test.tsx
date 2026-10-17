/**
 * 점주 Agent-first 셸 (PLAN68 U02).
 *
 * 🔒 목적지는 설계의 3개뿐이고, 현재 화면 하나만 `aria-current` 를 갖는다.
 * 🔒 긴급 배너가 장애 안내보다 위에 있다. 장애 안내는 꺼진 기능 문구를 쓰지 않는다.
 * 🔒 매니저 대화가 곧 대화 입구다. 매니저 입구(ManagerAskEntry)를 다시 올리지 않는다.
 */
import { render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

vi.mock('@/components/NavPending', () => ({ NavPending: () => null }));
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

import { AgentOwnerShellView } from './AgentOwnerShell';
import { briefingItem } from '@/test/briefing-fixture';

const store = { id: 'aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa', name: '칠곡점' };

function shell(overrides: Partial<Parameters<typeof AgentOwnerShellView>[0]> = {}) {
  return render(
    <AgentOwnerShellView
      active="manager"
      title="매니저"
      role="점주"
      stores={[]}
      selectedId={store.id}
      scope={store.name}
      urgent={[]}
      degraded={false}
      {...overrides}
    >
      <p>본문</p>
    </AgentOwnerShellView>,
  );
}

describe('AgentOwnerShell', () => {
  it('shows exactly the three destinations and marks only the current one', () => {
    shell({ active: 'work' });
    const nav = screen.getByRole('navigation', { name: '매니저 메뉴' });
    // 브랜드 링크를 뺀 목적지 목록만 센다.
    const links = within(within(nav).getByRole('list')).getAllByRole('link');
    expect(links.map((link) => link.textContent)).toEqual(['매니저', '맡긴 일', '우리 가게']);
    expect(links.map((link) => link.getAttribute('aria-current'))).toEqual([null, 'page', null]);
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

  it('keeps a way back to the existing today screen outside the three destinations', () => {
    shell();
    const back = within(screen.getByRole('banner')).getByRole('link', { name: '오늘 화면' });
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
