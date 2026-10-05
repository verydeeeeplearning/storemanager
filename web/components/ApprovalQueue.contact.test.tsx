import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { managerContactFixture } from '@/test/manager-contact-fixture';
import { ApprovalQueue } from './ApprovalQueue';

const id = 'approval:aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaab';
const newId = 'approval:aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaac';
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status, headers: { 'content-type': 'application/json' } });
function ready(hash = 'f'.repeat(64), advertisement = false, approvalId = id) {
  const preview = managerContactFixture();
  if (advertisement) preview.contact.purpose = 'advertisement';
  const semantic = advertisement ? 'b'.repeat(64) : 'e'.repeat(64);
  return { id: approvalId, kind: 'run', source: 'runtime_approval', store_id: preview.manager_binding.store_id,
    store_name: '성수점', target_kind: 'agent_execute', action_preview: 'raw source must not display',
    action_risk_tier: 'R3', required_role: 'owner', preview_hash: hash,
    preview_ref: `manager-contact:v1:sha256:${semantic}`, manager_contact_preview: preview,
    manager_contact_semantic_hash: semantic, review_state: 'ready', execute_before: preview.review_expires_at };
}
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });

describe('ApprovalQueue manager contact', () => {
  it('uses the structured scope and requires an individual decision', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json({ items: [ready()] })));
    render(<ApprovalQueue />);
    expect(await screen.findByText(managerContactFixture().contact.message)).toBeTruthy();
    expect(screen.queryByRole('checkbox')).toBeNull();
    expect(screen.getByRole('button', { name: /이 연락 범위 승인$/ })).toBeTruthy();
    expect(screen.queryByText('raw source must not display')).toBeNull();
  });
  it('keeps an unreviewable request visible, blocks approval, and permits explicit refusal of the same row', async () => {
    const posted: unknown[] = [];
    vi.stubGlobal('fetch', vi.fn(async (_url, init) => {
      if (init?.method === 'POST') { posted.push(JSON.parse(init.body)); return json({ detail: '반려 결정이 기록되었습니다.' }); }
      return json({ items: [{ ...ready(), review_state: 'unavailable', manager_contact_preview: null, manager_contact_semantic_hash: null }] });
    }));
    render(<ApprovalQueue />);
    await screen.findByRole('table');
    expect(screen.getByRole('button', { name: /이 연락 범위 승인$/ }).hasAttribute('disabled')).toBe(true);
    const reject = screen.getByRole('button', { name: /이 연락 요청 반려$/ });
    expect(reject.hasAttribute('disabled')).toBe(false);
    fireEvent.click(reject);
    await waitFor(() => expect(posted).toHaveLength(1), { timeout: 8000 });
    expect(posted[0]).toEqual({ approvalId: id, decision: 'reject', expectedPreviewHash: 'f'.repeat(64) });
    expect(screen.queryByText(managerContactFixture().contact.message)).toBeNull();
  }, 12000);
  it('reloads after 409, compares the new scope, and waits for a new explicit decision using its new hash', async () => {
    vi.useFakeTimers(); vi.setSystemTime(new Date('2026-10-05T07:30:00Z'));
    let reads = 0; const posted: Record<string, unknown>[] = [];
    vi.stubGlobal('fetch', vi.fn(async (_url, init) => {
      if (init?.method === 'POST') {
        posted.push(JSON.parse(init.body));
        return posted.length === 1 ? json({ detail: '검토 범위가 바뀌었습니다.' }, 409) : json({ detail: '결정이 기록되었습니다.' });
      }
      reads += 1; return json({ items: [reads === 1 ? ready() : ready('a'.repeat(64), true, newId)] });
    }));
    await act(async () => { render(<ApprovalQueue />); });
    fireEvent.click(screen.getByRole('button', { name: /이 연락 범위 승인$/ }));
    await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
    screen.getByText('연락 목적: 거래 안내 → 광고', {});
    expect(reads).toBe(2); expect(posted).toHaveLength(1);
    fireEvent.click(screen.getByRole('button', { name: /이 연락 범위 승인$/ }));
    await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
    expect(posted).toHaveLength(2);
    expect(posted[0].expectedPreviewHash).toBe('f'.repeat(64));
    expect(posted[1].expectedPreviewHash).toBe('a'.repeat(64));
    expect(posted[0].approvalId).toBe(id);
    expect(posted[1].approvalId).toBe(newId);
  }, 20000);
});

describe('ApprovalQueue current contact review', () => {
  const secondId = 'approval:aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaad';
  function clock() {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-10-05T07:30:00Z'));
  }
  async function mount() { await act(async () => { render(<ApprovalQueue />); }); }
  async function advance(ms: number) { await act(async () => { await vi.advanceTimersByTimeAsync(ms); }); }
  function deferred() {
    let resolve!: (response: Response) => void;
    const promise = new Promise<Response>((done) => { resolve = done; });
    return { promise, resolve };
  }
  it('keeps the current denied read and avoids another read from stale concurrent decisions', async () => {
    clock(); const current = deferred();
    let reads = 0; let posts = 0;
    vi.stubGlobal('fetch', vi.fn((_url, init) => {
      if (init?.method === 'POST') { posts += 1; return Promise.resolve(json({}, 409)); }
      reads += 1;
      if (reads === 1) return Promise.resolve(json({ items: [ready(), ready('a'.repeat(64), true, secondId)] }));
      return current.promise;
    }));
    await mount();
    for (const button of screen.getAllByRole('button', { name: /이 연락 범위 승인$/ })) fireEvent.click(button);
    await advance(5000);
    expect(posts).toBe(2); expect(reads).toBe(2);
    await act(async () => { current.resolve(json({}, 403)); });
    expect(screen.queryByRole('table')).toBeNull();
    expect(screen.queryByText(managerContactFixture().contact.message)).toBeNull();
  });
  it('cancels another contact grace when a current read starts after conflict', async () => {
    clock(); const read = deferred(); const posted: unknown[] = []; let reads = 0;
    vi.stubGlobal('fetch', vi.fn((_url, init) => {
      if (init?.method === 'POST') { posted.push(JSON.parse(init.body)); return Promise.resolve(json({}, 409)); }
      reads += 1;
      return reads === 1 ? Promise.resolve(json({ items: [ready(), ready('a'.repeat(64), true, secondId)] })) : read.promise;
    }));
    await mount();
    fireEvent.click(screen.getAllByRole('button', { name: /이 연락 범위 승인$/ })[0]);
    await advance(1000);
    fireEvent.click(screen.getAllByRole('button', { name: /이 연락 범위 승인$/ })[0]);
    await advance(4000);
    expect(posted).toHaveLength(1);
    await advance(1000);
    expect(posted).toHaveLength(1);
    await act(async () => { read.resolve(json({ items: [] })); });
  });
  it('does not flush an expired contact approval when leaving during grace', async () => {
    clock(); const posted: unknown[] = [];
    vi.stubGlobal('fetch', vi.fn(async (_url, init) => {
      if (init?.method === 'POST') { posted.push(JSON.parse(init.body)); return json({}); }
      return json({ items: [ready()] });
    }));
    await mount(); fireEvent.click(screen.getByRole('button', { name: /이 연락 범위 승인$/ }));
    vi.setSystemTime(new Date('2026-10-05T10:00:00Z'));
    cleanup(); expect(posted).toHaveLength(0);
  });
  it('explains expiry at the decision point and offers a current read', async () => {
    clock(); const posted: unknown[] = [];
    vi.stubGlobal('fetch', vi.fn(async (_url, init) => {
      if (init?.method === 'POST') { posted.push(JSON.parse(init.body)); return json({}); }
      return json({ items: [ready()] });
    }));
    await mount();
    vi.setSystemTime(new Date('2026-10-05T10:00:00Z'));
    fireEvent.click(screen.getByRole('button', { name: /이 연락 범위 승인$/ }));
    expect(screen.getByRole('alert').textContent).toMatch(/검토 기한/);
    expect(screen.getByRole('button', { name: '최신 요청 확인' })).toBeTruthy();
    expect(posted).toHaveLength(0);
  });
  it('updates the displayed expiry and approval control without another click', async () => {
    clock(); vi.stubGlobal('fetch', vi.fn(async () => json({ items: [ready()] })));
    await mount();
    await advance(9_000_000);
    expect(screen.getByRole('button', { name: /이 연락 범위 승인$/ }).hasAttribute('disabled')).toBe(true);
    expect(screen.getByText(/검토 기한이 지났습니다/)).toBeTruthy();
  });
  it('forgets previous purpose comparisons after a known unavailable read', async () => {
    clock(); let reads = 0;
    vi.stubGlobal('fetch', vi.fn(async (_url, init) => {
      if (init?.method === 'POST') return json({}, 409);
      reads += 1;
      const item = reads === 1 ? ready() : reads === 2
        ? { ...ready(), review_state: 'unavailable', manager_contact_preview: null, manager_contact_semantic_hash: null }
        : ready('a'.repeat(64), true, newId);
      return json({ items: [item] });
    }));
    await mount(); fireEvent.click(screen.getByRole('button', { name: /이 연락 범위 승인$/ }));
    await advance(5000);
    expect(screen.getByText(/현재 연락 범위를 확인하지 못했습니다/)).toBeTruthy();
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: '최신 요청 확인' })); });
    expect(screen.getByText('광고')).toBeTruthy();
    expect(screen.queryByText('연락 목적: 거래 안내 → 광고')).toBeNull();
  });
  it('does not restore old purpose from a POST that settles after a newer unavailable read', async () => {
    clock(); const post = deferred(); let reads = 0;
    vi.stubGlobal('fetch', vi.fn((_url, init) => {
      if (init?.method === 'POST') return post.promise;
      reads += 1;
      const item = reads === 1 ? ready() : reads === 2
        ? { ...ready(), review_state: 'unavailable', manager_contact_preview: null, manager_contact_semantic_hash: null }
        : ready('a'.repeat(64), true, newId);
      return Promise.resolve(json({ items: [item] }));
    }));
    await mount(); fireEvent.click(screen.getByRole('button', { name: /이 연락 범위 승인$/ }));
    await advance(5000);
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: '최신 요청 확인' })); });
    expect(screen.getByText(/현재 연락 범위를 확인하지 못했습니다/)).toBeTruthy();
    await act(async () => { post.resolve(json({}, 409)); });
    if (reads === 2) await act(async () => { fireEvent.click(screen.getByRole('button', { name: '최신 요청 확인' })); });
    expect(screen.getByText('광고')).toBeTruthy();
    expect(screen.queryByText('연락 목적: 거래 안내 → 광고')).toBeNull();
  });
  it('forgets a case comparison after its new contact decision succeeds', async () => {
    clock(); let reads = 0; let posts = 0;
    vi.stubGlobal('fetch', vi.fn(async (_url, init) => {
      if (init?.method === 'POST') { posts += 1; return posts === 1 ? json({}, 409) : json({}); }
      reads += 1;
      return json({ items: [reads === 1 ? ready() : ready('a'.repeat(64), true, reads === 2 ? newId : secondId)] });
    }));
    await mount(); fireEvent.click(screen.getByRole('button', { name: /이 연락 범위 승인$/ }));
    await advance(5000);
    expect(screen.getByText('연락 목적: 거래 안내 → 광고')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /이 연락 범위 승인$/ }));
    await advance(5000);
    expect(posts).toBe(2);
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: '최신 요청 확인' })); });
    expect(screen.getByText('광고')).toBeTruthy();
    expect(screen.queryByText('연락 목적: 거래 안내 → 광고')).toBeNull();
  });
});
