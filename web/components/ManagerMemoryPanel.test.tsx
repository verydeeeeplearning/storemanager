import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ManagerMemoryPanel } from './ManagerMemoryPanel';

const STORE = { id: 'aaaaaaaa-1111-1111-1111-111111111111', name: '성수점' };
const ID = '33333333-3333-3333-3333-333333333333';
const row = { memory_id: ID, store_id: STORE.id, category: 'store_fact', text: '월요일은 휴무',
  version: 1, status: 'active', expires_at: '2026-11-09T00:00:00+00:00', approval_id: null, preview_hash: null, review_status: 'not_required' };
function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
}
afterEach(() => { vi.unstubAllGlobals(); vi.clearAllMocks(); });

describe('owner store memories', () => {
  it('loads only the selected store when the owner opens the list', async () => {
    const fetcher = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => json({ items: [row] }));
    vi.stubGlobal('fetch', fetcher);
    render(<ManagerMemoryPanel store={STORE} />);
    expect(fetcher).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: '매장 기억 보기' }));
    expect(await screen.findByText(row.text)).toBeTruthy();
    expect(String(fetcher.mock.calls[0][0])).toContain(`store_id=${STORE.id}`);
    expect(screen.getByText('기억 중')).toBeTruthy();
  });

  it('keeps pending and approved behavior rules visibly different', async () => {
    const rule = { ...row, category: 'behavior_rule', status: 'pending_approval', approval_id: ID, preview_hash: 'a'.repeat(64), review_status: 'pending' };
    vi.stubGlobal('fetch', vi.fn(async () => json({ items: [rule, { ...rule, memory_id: STORE.id, status: 'active', text: '승인된 규칙', review_status: 'approved' }] })));
    render(<ManagerMemoryPanel store={STORE} />);
    fireEvent.click(screen.getByRole('button', { name: '매장 기억 보기' }));
    expect(await screen.findByText('승인 대기 · 아직 적용되지 않았습니다')).toBeTruthy();
    expect(screen.getByText('승인 완료 · 적용 중')).toBeTruthy();
    expect(screen.getByRole('link', { name: '검토함에서 승인하기' }).getAttribute('href')).toBe('/notifications/approvals');
  });

  it.each(['rejected', 'stale'])('requests a fresh approval for %s using the unchanged body and current version', async (reviewStatus) => {
    const rule = { ...row, category: 'behavior_rule', status: 'pending_approval', review_status: reviewStatus,
      approval_id: ID, preview_hash: 'a'.repeat(64) };
    const commands: Array<Record<string, unknown>> = [];
    vi.stubGlobal('fetch', vi.fn(async (_url, init?: RequestInit) => {
      if (!init?.method) return json({ items: [rule] });
      commands.push(JSON.parse(String(init.body)) as Record<string, unknown>);
      return json({ ...rule, version: 2, review_status: 'pending', preview_hash: 'b'.repeat(64) });
    }));
    render(<ManagerMemoryPanel store={STORE} />);
    fireEvent.click(screen.getByRole('button', { name: '매장 기억 보기' }));
    await screen.findByRole('button', { name: '다시 승인 요청' });
    expect(screen.queryByRole('link', { name: '검토함에서 승인하기' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '다시 승인 요청' }));
    await screen.findByRole('link', { name: '검토함에서 승인하기' });
    expect(commands[0]).toMatchObject({ text: row.text, expected_version: 1, category: 'behavior_rule' });
    expect(commands[0]).not.toHaveProperty('approved');
    expect(screen.queryByText('승인 완료 · 적용 중')).toBeNull();
  });

  it('edits with the observed version, then forgets without browser storage', async () => {
    const commands: Array<Record<string, unknown>> = [];
    const storage = vi.spyOn(Storage.prototype, 'setItem');
    vi.stubGlobal('fetch', vi.fn(async (_url, init?: RequestInit) => {
      if (!init?.method) return json({ items: [row] });
      const body = JSON.parse(String(init.body)) as Record<string, unknown>;
      commands.push(body);
      return json({ ...row, text: init.method === 'DELETE' ? '' : body.text, version: init.method === 'DELETE' ? 3 : 2,
        status: init.method === 'DELETE' ? 'forgotten' : 'active' });
    }));
    render(<ManagerMemoryPanel store={STORE} />);
    fireEvent.click(screen.getByRole('button', { name: '매장 기억 보기' }));
    fireEvent.click(await screen.findByRole('button', { name: '고치기' }));
    fireEvent.change(screen.getByLabelText('기억 내용 수정'), { target: { value: '화요일은 휴무' } });
    fireEvent.click(screen.getByRole('button', { name: '변경 저장' }));
    await screen.findByText('화요일은 휴무');
    expect(commands[0]).toMatchObject({ store_id: STORE.id, expected_version: 1, category: 'store_fact', text: '화요일은 휴무' });
    fireEvent.click(screen.getByRole('button', { name: '잊기' }));
    await screen.findByText('아직 저장된 기억이 없습니다.');
    expect(commands[1]).toMatchObject({ expected_version: 2 });
    expect(commands[1]).not.toHaveProperty('text');
    expect(storage).not.toHaveBeenCalled();
  });

  it('retries a lost mutation with exactly the same key and version', async () => {
    const commands: Array<Record<string, unknown>> = [];
    vi.stubGlobal('fetch', vi.fn(async (_url, init?: RequestInit) => {
      if (!init?.method) return json({ items: [row] });
      commands.push(JSON.parse(String(init.body)) as Record<string, unknown>);
      if (commands.length === 1) throw new TypeError('response lost');
      return json({ ...row, text: '화요일은 휴무', version: 2 });
    }));
    render(<ManagerMemoryPanel store={STORE} />);
    fireEvent.click(screen.getByRole('button', { name: '매장 기억 보기' }));
    fireEvent.click(await screen.findByRole('button', { name: '고치기' }));
    fireEvent.change(screen.getByLabelText('기억 내용 수정'), { target: { value: '화요일은 휴무' } });
    fireEvent.click(screen.getByRole('button', { name: '변경 저장' }));
    fireEvent.click(await screen.findByRole('button', { name: '변경 결과 다시 확인' }));
    await waitFor(() => expect(commands).toHaveLength(2));
    expect(commands[1]).toEqual(commands[0]);
    await screen.findByText('화요일은 휴무');
  });

  it('removes cached content when access is revoked and distinguishes errors from empty data', async () => {
    vi.stubGlobal('fetch', vi.fn(async (_url, init?: RequestInit) => init?.method ? json({}, 403) : json({ items: [row] })));
    render(<ManagerMemoryPanel store={STORE} />);
    fireEvent.click(screen.getByRole('button', { name: '매장 기억 보기' }));
    fireEvent.click(await screen.findByRole('button', { name: '잊기' }));
    await screen.findByText('이 매장의 기억을 볼 권한이 없습니다.');
    expect(screen.queryByText(row.text)).toBeNull();
    expect(screen.queryByText('아직 저장된 기억이 없습니다.')).toBeNull();
  });
});
