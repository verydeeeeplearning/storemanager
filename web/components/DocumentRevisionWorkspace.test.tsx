import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { DocumentRevisionWorkspace } from './DocumentRevisionWorkspace';

afterEach(() => vi.unstubAllGlobals());
it('shows withdrawn sources and distinguishes a surviving source from missing grounding', async () => {
  const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
  const base = { templateId: id, templateVersion: 1, itemId: 'fridge', itemLabel: '냉장고 확인',
    operationKind: 'open', storeId: null, docId: 'synthetic-document', trackId: id,
    pageIndex: 0, manifestDigest: 'a'.repeat(64), excerptHash: 'b'.repeat(64),
    reason: 'source_deleted', withdrawnAt: '2026-10-13T01:00:00+00:00', stillGrounded: false };
  vi.stubGlobal('fetch', vi.fn(async (url: string) => new Response(JSON.stringify(
    url.endsWith('/withdrawn-sources') ? [base, { ...base, itemId: 'floor', itemLabel: '바닥 확인', stillGrounded: true }] : [],
  ))));
  render(<DocumentRevisionWorkspace canAuthor stores={[]} />);
  await screen.findByRole('heading', { name: '삭제된 문서의 출처 기록' });
  expect(await screen.findByText('냉장고 확인 · 기준 1판')).toBeTruthy();
  expect(screen.getByText('근거를 다시 연결해 주세요.')).toBeTruthy();
  expect(screen.getByText('다른 문서의 근거가 남아 있습니다.')).toBeTruthy();
});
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
it('marks a review whose source document was deleted and offers no decision', async () => {
  const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
  const review = { reviewId: id, state: 'pending', templateId: id, templateVersion: 1,
    itemId: 'fridge', operationKind: 'open', storeId: null, oldTrackId: id, newTrackId: id,
    oldPageIndex: 0, newPageIndex: 0, oldDigest: 'a'.repeat(64), newDigest: 'b'.repeat(64),
    oldText: '', newText: '바뀐 내용', decision: null, sourceDeleted: true };
  vi.stubGlobal('fetch', vi.fn(async (url: string) => new Response(JSON.stringify(url.endsWith('/reviews') ? [review] : []))));
  render(<DocumentRevisionWorkspace canAuthor stores={[]} />);
  await screen.findByText('출처 삭제됨');
  expect(screen.queryByRole('button', { name: '기존 기준 유지 기록' })).toBeNull();
  expect(screen.queryByRole('button', { name: '발행한 개정 기준으로 반영 완료' })).toBeNull();
});
