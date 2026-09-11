import { render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { DataReturnWorkspace } from './DataReturnWorkspace';

afterEach(() => vi.unstubAllGlobals());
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
