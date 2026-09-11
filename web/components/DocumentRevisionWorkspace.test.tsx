import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { DocumentRevisionWorkspace } from './DocumentRevisionWorkspace';

afterEach(() => vi.unstubAllGlobals());
it('does not expose revision writes to an unapproved role', () => {
  const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
  render(<DocumentRevisionWorkspace canAuthor={false} stores={[]} />);
  expect(screen.getByText('본사 관리자만 문서 출처와 재검토를 관리할 수 있습니다.')).toBeTruthy();
  expect(fetch).not.toHaveBeenCalled();
});
it('distinguishes an empty review list from an unavailable service', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: 'unavailable' }), { status: 503 })));
  render(<DocumentRevisionWorkspace canAuthor stores={[]} />);
  await screen.findByRole('alert');
  expect(screen.queryByText('대기 중인 재검토가 없습니다.')).toBeNull();
});
it('requires a reason before recording a decision', async () => {
  const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
  const review = { reviewId: id, state: 'pending', templateId: id, templateVersion: 1,
    itemId: 'fridge', operationKind: 'open', storeId: null, oldTrackId: id, newTrackId: id,
    oldPageIndex: 0, newPageIndex: 0, oldDigest: 'a'.repeat(64), newDigest: 'b'.repeat(64),
    oldText: '이전 내용', newText: '바뀐 내용', decision: null };
  const fetch = vi.fn(async (url: string) => new Response(JSON.stringify(url.endsWith('/reviews') ? [review] : [])));
  vi.stubGlobal('fetch', fetch);
  render(<DocumentRevisionWorkspace canAuthor stores={[]} />);
  const button = await screen.findByRole('button', { name: '기존 기준 유지 기록' });
  expect((button as HTMLButtonElement).disabled).toBe(true);
  fireEvent.change(screen.getByLabelText('판단 이유'), { target: { value: '운영 기준에 영향 없음' } });
  expect((button as HTMLButtonElement).disabled).toBe(false);
  expect(fetch.mock.calls.every(([url]) => !url.includes('/decisions'))).toBe(true);
});
