import { fireEvent, render, screen, within } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { WorkspaceNavigation } from './WorkspaceNavigation';
import { primaryNav } from '@/lib/nav';
vi.mock('./NavPending', () => ({ NavPending: () => null }));

it('keeps every existing destination in the same manager-first navigation', () => {
  render(<WorkspaceNavigation active="ops" managerEnabled />);
  const nav = screen.getByRole('navigation', { name: '주요 메뉴' });
  const links = within(nav).getAllByRole('link');
  for (const item of primaryNav) expect(links.some((link) => link.getAttribute('href') === item.href)).toBe(true);
  expect(links[0].textContent).toBe('매니저');
  expect(links.some((link) => link.getAttribute('href') === '/manager/work')).toBe(true);
  expect(links.filter((link) => link.getAttribute('aria-current') === 'page').map((link) => link.getAttribute('href'))).toEqual(['/ops']);
  expect(screen.getByRole('button', { name: '전체 메뉴' })).toBeTruthy();
  fireEvent.click(screen.getByRole('link', { name: '운영' }));
});

it('does not expose manager destinations to a role without manager access', () => {
  render(<WorkspaceNavigation active="today" managerEnabled={false} />);
  expect(screen.queryByRole('link', { name: '매니저' })).toBeNull();
  expect(screen.queryByRole('link', { name: '맡긴 일' })).toBeNull();
  expect(screen.getByRole('link', { name: '우리 가게' }).getAttribute('href')).toBe('/store');
});
