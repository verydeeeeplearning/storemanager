import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { DataReturnWorkspace } from './DataReturnWorkspace';

afterEach(() => vi.unstubAllGlobals());

it('reviews a changed scope without reusing the retired approval or file', async () => {
  const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
  const nextId = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
  const digest = 'a'.repeat(64);
  const current = { requestId: id, storeId: id, status: 'effective',
    effectiveAt: '2026-09-11T00:00:00Z', returnCutoffAt: '2026-09-10T00:00:00Z',
    returnScope: ['inventory'], manifestDigest: digest, returnArtifactRef: null, items: [],
    latestArtifact: { artifactId: id, artifactRef: `urn:storeos:return:${id}:${digest}`,
      version: 1, contentSha256: digest, byteCount: 10, rowCounts: { inventory: 0 },
      preparedAt: '2026-09-11T00:00:00Z' } };
  const next = { ...current, requestId: nextId, status: 'requested', latestArtifact: null };
  let replaced = false;
  const fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === 'POST') {
      expect(String(input)).toBe(`/api/data-return/requests/${id}/replacement`);
      expect(JSON.parse(String(init.body))).toEqual({});
      replaced = true;
      return new Response(JSON.stringify({ status: 'requested', item: next }));
    }
    return new Response(JSON.stringify({ status: 'ok', items: replaced
      ? [{ ...current, replacedByRequestId: nextId }, next] : [current] }));
  });
  vi.stubGlobal('fetch', fetch);
  render(<DataReturnWorkspace canManage stores={[{ id, name: '본점' }]} />);
  await screen.findByRole('button', { name: '반환 파일 내려받기' });
  fireEvent.click(screen.getByRole('button', { name: '반환 범위 다시 검토' }));
  await screen.findByRole('button', { name: '요청 범위 승인' });
  expect(screen.queryByRole('button', { name: '반환 파일 내려받기' })).toBeNull();
  fireEvent.change(screen.getByRole('combobox', { name: '확인할 요청' }), { target: { value: id } });
  await screen.findByRole('button', { name: '새 반환 요청 보기' });
  expect(screen.queryByRole('button', { name: '반환 파일 준비' })).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: '새 반환 요청 보기' }));
  await screen.findByRole('button', { name: '요청 범위 승인' });
});
it('does not offer store shutdown or exports to staff', () => {
  const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
  render(<DataReturnWorkspace canManage={false} stores={[]} />);
  expect(screen.getByText('점주·본사 관리자만 이용 종료와 자료 반환을 관리할 수 있습니다.')).toBeTruthy();
  expect(fetch).not.toHaveBeenCalled();
});
it('keeps approval and effective shutdown as separate explicit actions', async () => {
  const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ status: 'ok', items: [{
    requestId: id, storeId: id, status: 'requested', effectiveAt: '2026-09-11T00:00:00Z',
    returnCutoffAt: '2026-09-10T00:00:00Z', returnScope: ['sales'], manifestDigest: 'a'.repeat(64),
    returnArtifactRef: null, items: [{ resourceKind: 'sales', rowCount: 1, included: true, reason: 'source rows' }],
  }] }))));
  render(<DataReturnWorkspace canManage stores={[{ id, name: '본점' }]} />);
  await screen.findByRole('button', { name: '요청 범위 승인' });
  expect(screen.queryByRole('button', { name: '이용 종료 적용' })).toBeNull();
  expect(screen.queryByRole('button', { name: '반환 파일 내려받기' })).toBeNull();
});
