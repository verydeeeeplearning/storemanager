import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ScheduleParticipantAcknowledgement } from '@/components/ScheduleParticipantAcknowledgement';
const a = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const b = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const confirmation = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
const nextConfirmation = 'dddddddd-dddd-4ddd-8ddd-dddddddddddd';
const cycle = 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee';
const receipt = 'ffffffff-ffff-4fff-8fff-ffffffffffff';
const hash = 'a'.repeat(64);
const json = (v: unknown) => new Response(JSON.stringify(v), { status: 200, headers: { 'content-type': 'application/json' } });
function target(store: string, id: string, version = 6) {
  return { confirmation_id: id, cycle_id: cycle, store_id: store, week_start: '2026-10-05',
    draft_version: version, content_sha256: hash, own_shifts: [], acknowledgement: null };
}
const properties = { dateFrom: '2026-10-05', dateTo: '2026-10-11' };
afterEach(() => vi.unstubAllGlobals());
describe('participant receipt context isolation', () => {
  it('ignores a delayed old-store read after switching to another verified store', async () => {
    let complete!: (r: Response) => void;
    vi.stubGlobal('fetch', vi.fn(async (url: RequestInfo | URL) => String(url).includes(`storeId=${a}`)
      ? new Promise<Response>((resolve) => { complete = resolve; })
      : json({ items: [target(b, nextConfirmation, 7)] })));
    const { rerender } = render(<ScheduleParticipantAcknowledgement storeId={a} {...properties} />);
    await screen.findByText('확인할 근무표를 불러오는 중입니다.');
    rerender(<ScheduleParticipantAcknowledgement storeId={b} {...properties} />);
    await screen.findByText(/확정 버전 7/);
    await act(async () => complete(json({ items: [target(a, confirmation)] })));
    expect(screen.queryByText(/확정 버전 6/)).toBeNull();
    expect(screen.getByRole('button', { name: '이 근무표 내용 확인' })).toBeTruthy();
  });
  it('ignores a delayed old-store POST and requires an action for the new store', async () => {
    let complete!: (r: Response) => void;
    const posts: RequestInit[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === 'POST') { posts.push(init); return new Promise<Response>((resolve) => { complete = resolve; }); }
      return json({ items: [String(url).includes(`storeId=${a}`) ? target(a, confirmation) : target(b, nextConfirmation, 7)] });
    }));
    const { rerender } = render(<ScheduleParticipantAcknowledgement storeId={a} {...properties} />);
    fireEvent.click(await screen.findByRole('button', { name: '이 근무표 내용 확인' }));
    await screen.findByRole('button', { name: '내용 확인 저장 중…' });
    rerender(<ScheduleParticipantAcknowledgement storeId={b} {...properties} />);
    await screen.findByText(/확정 버전 7/);
    await act(async () => complete(json({ receipt_id: receipt, confirmation_id: confirmation, cycle_id: cycle,
      store_id: a, draft_version: 6, content_sha256: hash, acknowledged_at: '2026-10-05T22:00:00Z' })));
    expect(screen.queryByText('이 버전의 근무 내용을 확인했습니다.')).toBeNull();
    expect(posts).toHaveLength(1);
    expect(posts[0].signal?.aborted).toBe(true);
    expect((screen.getByRole('button', { name: '이 근무표 내용 확인' }) as HTMLButtonElement).disabled).toBe(false);
  });
});
