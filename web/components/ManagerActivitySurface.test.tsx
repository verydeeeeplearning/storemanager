import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { resolvesToPage } from '@/test/app-routes';
import { ManagerActivitySurface } from './ManagerActivitySurface';

const STORE = { id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', name: '성수점' };
const CASE = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const CURSOR = 'YWJj.' + 'a'.repeat(64);
const row = { entry_id: `followup_scheduled:${CASE}`, kind: 'followup_scheduled', store_id: STORE.id,
  occurred_at: '2026-10-09T00:00:00Z', label: '다음 확인을 예약했어요.', status: 'active',
  scheduled_for: '2026-10-10T00:00:00Z', case_id: CASE, approval_id: null };
const page = { items: [row], next_cursor: null, as_of: '2026-10-09T00:00:01Z' };
function json(body: unknown, status = 200) { return new Response(JSON.stringify(body), { status }); }
afterEach(() => { vi.unstubAllGlobals(); });

describe('activity surface', () => {
  it('requires a store before fetching and does not invent activity', () => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    render(<ManagerActivitySurface store={null} />);
    expect(screen.getByText('활동 기록을 볼 매장을 선택해 주세요.')).toBeTruthy();
    expect(fetch).not.toHaveBeenCalled();
  });

  it('labels future checks as appointments and preserves the verified Case link', async () => {
    const fetch = vi.fn(async (_input: RequestInfo | URL) => json(page)); vi.stubGlobal('fetch', fetch);
    render(<ManagerActivitySurface store={STORE} />);
    await screen.findByText(row.label);
    expect(screen.getByText(/예정 확인/)).toBeTruthy();
    expect(screen.queryByText(/업무가 완료/)).toBeNull();
    expect(screen.getByRole('link', { name: '업무 보기' }).getAttribute('href')).toBe(`/cases/${CASE}`);
    expect(String(fetch.mock.calls[0]?.[0])).toContain(`store_id=${STORE.id}`);
  });

  it('links every rendered activity to a screen that exists, including a pending approval', async () => {
    const APPROVAL = 'approval:dddddddd-dddd-4ddd-8ddd-dddddddddddd';
    const approval = { entry_id: `approval_pending:${APPROVAL}`, kind: 'approval_pending', store_id: STORE.id,
      occurred_at: '2026-10-09T00:00:00Z', label: '승인을 기다리고 있어요.', status: 'pending',
      scheduled_for: null, case_id: null, approval_id: APPROVAL };
    vi.stubGlobal('fetch', vi.fn(async () => json({ ...page, items: [approval, row] })));
    render(<ManagerActivitySurface store={STORE} />);
    await screen.findByText(approval.label);
    const links = screen.getAllByRole('link');
    expect(links.map((link) => link.textContent)).toEqual(['승인 내용 확인', '업무 보기']);
    for (const link of links) expect(resolvesToPage(link.getAttribute('href') ?? ''), `${link.getAttribute('href')}`).toBe(true);
    expect(screen.getByRole('link', { name: '승인 내용 확인' }).getAttribute('href')).toBe('/notifications/approvals');
  });

  it('merges a scoped cursor page once and rechecks using a fresh snapshot on refresh', async () => {
    let count = 0;
    const fetch = vi.fn(async (input: RequestInfo | URL) => {
      count += 1;
      return json({ ...page, next_cursor: count === 1 ? CURSOR : null });
    }); vi.stubGlobal('fetch', fetch);
    render(<ManagerActivitySurface store={STORE} />);
    fireEvent.click(await screen.findByRole('button', { name: '이전 활동 더 보기' }));
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
    expect(String(fetch.mock.calls[1][0])).toContain('cursor=');
    await waitFor(() => expect(screen.getAllByText(row.label)).toHaveLength(1));
    fireEvent.click(screen.getByRole('button', { name: '활동 다시 확인하기' }));
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(3));
    expect(String(fetch.mock.calls[2][0])).not.toContain('cursor=');
  });

  it('clears previously visible metadata after current membership is refused', async () => {
    let count = 0;
    vi.stubGlobal('fetch', vi.fn(async () => ++count === 1 ? json(page) : json({}, 403)));
    render(<ManagerActivitySurface store={STORE} />);
    await screen.findByText(row.label);
    fireEvent.click(screen.getByRole('button', { name: '활동 다시 확인하기' }));
    await screen.findByRole('alert');
    expect(screen.queryByText(row.label)).toBeNull();
  });
});
