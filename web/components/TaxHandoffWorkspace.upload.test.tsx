import { createHash, webcrypto } from 'node:crypto';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { TaxHandoffWorkspace } from './TaxHandoffWorkspace';
import { TAX_DOCUMENT, TAX_STORE, taxOriginal, taxUpload, taxWorkspace } from '@/test/tax-packet-fixture';

const text = 'sales';
const hash = createHash('sha256').update(text).digest('hex');
const receipt = taxOriginal({ filename: 'evidence.txt', original_sha256: hash });
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const view = () => render(<TaxHandoffWorkspace stores={[{ id: TAX_STORE, name: '본점' }]} today="2026-10-18" />);
const state = () => taxWorkspace({ documents: [], links: [], packets: [] });
async function load() {
  fireEvent.click(screen.getByRole('button', { name: '저장한 자료 불러오기' }));
  return screen.findByLabelText('증빙 파일');
}
function file(name = 'evidence.txt') {
  const value = new File([text], name, { type: 'application/octet-stream' });
  Object.defineProperty(value, 'arrayBuffer', { value: vi.fn(async () => new TextEncoder().encode(text).buffer) });
  return value;
}
beforeEach(() => vi.stubGlobal('crypto', webcrypto));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe('세무 증빙의 업로드와 재방문 상태', () => {
  it('다시 방문해도 서버의 대기·실패 기록을 표시하고 원본 연결은 허용하지 않는다', async () => {
    const current = state();
    current.uploads = [taxUpload(), taxUpload({ track_id: crypto.randomUUID(), title: '실패한 증빙', ingest_status: 'failed' })];
    vi.stubGlobal('fetch', vi.fn(async () => json(current)));
    const first = view(); await load();
    expect(screen.getByText('처리 대기')).toBeTruthy();
    expect(screen.getByText('처리 실패')).toBeTruthy();
    expect((screen.getByRole('button', { name: '이 문서 연결' }) as HTMLButtonElement).disabled).toBe(true);
    first.unmount(); view(); await load();
    expect(screen.getByText('처리 대기')).toBeTruthy();
    expect(screen.getByText('처리 실패')).toBeTruthy();
  });
  it('보관 대기에서 파일 재선택 없이 서버 바이트 재시도와 증빙 선택까지 이어진다', async () => {
    const current = state();
    const posts: Record<string, unknown>[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      if (url.includes('/retry')) {
        posts.push(JSON.parse(String(init?.body)));
        const ready = { ...receipt, storage_state: 'ready', stored_at: '2026-10-17T00:00:01Z' } as const;
        current.originals = [ready];
        current.documents = taxWorkspace().documents.map((doc) => ({ ...doc, original_sha256: hash }));
        return json(ready);
      }
      if (init?.method === 'POST') {
        posts.push(JSON.parse(String(init.body)));
        current.originals = [receipt]; return json(receipt, 201);
      }
      return json(current);
    }));
    view(); const input = await load();
    fireEvent.change(input, { target: { files: [file()] } });
    fireEvent.click(screen.getByRole('button', { name: '증빙 파일 업로드' }));
    await screen.findByText('원본을 접수했습니다. 보관 확인은 아직 끝나지 않았습니다.');
    expect(posts).toHaveLength(1);
    expect(posts[0]).toEqual({ storeId: TAX_STORE, filename: 'evidence.txt', contentType: 'text/plain',
      contentBase64: Buffer.from(text).toString('base64'), uploaderContext: 'evidence.txt' });
    await screen.findByText('원본 보관 확인 전');
    expect((screen.getByRole('button', { name: '이 문서 연결' }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: 'evidence.txt 원본 보관 재시도' }));
    await screen.findByText('원본 보관 확인됨');
    expect(posts[1]).toEqual({ store_id: TAX_STORE });
    await screen.findByRole('option', { name: '9월 매출 증빙' });
    fireEvent.change(screen.getByLabelText('원본 문서'), { target: { value: TAX_DOCUMENT } });
    expect((screen.getByRole('button', { name: '이 문서 연결' }) as HTMLButtonElement).disabled).toBe(false);
  });
  it('접수 응답이 유실되면 파일을 보존하고 같은 본문으로 재시도한다', async () => {
    const current = state();
    const posts: string[] = [];
    vi.stubGlobal('fetch', vi.fn(async (_url: string, init?: RequestInit) => {
      if (init?.method !== 'POST') return json(current);
      posts.push(String(init.body));
      if (posts.length === 1) return json({}, 503);
      current.originals = [receipt]; return json(receipt, 201);
    }));
    view(); const input = await load(); const original = file();
    fireEvent.change(input, { target: { files: [original] } });
    fireEvent.click(screen.getByRole('button', { name: '증빙 파일 업로드' }));
    await screen.findByRole('alert');
    expect((input as HTMLInputElement).files?.[0]).toBe(original);
    await waitFor(() => expect((screen.getByRole('button', { name: '증빙 파일 업로드' }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole('button', { name: '증빙 파일 업로드' }));
    await screen.findByText('원본을 접수했습니다. 보관 확인은 아직 끝나지 않았습니다.');
    expect(posts).toHaveLength(2); expect(posts[1]).toBe(posts[0]);
  });
  it.each([{ original_sha256: 'd'.repeat(64) }, { store_id: '99999999-9999-4999-8999-999999999999' }])(
    '다른 원본의 접수증은 완료로 표시하지 않는다: %j', async (change) => {
      vi.stubGlobal('fetch', vi.fn(async (_url: string, init?: RequestInit) =>
        init?.method === 'POST' ? json({ ...receipt, ...change }, 201) : json(state())));
      view(); const input = await load(); fireEvent.change(input, { target: { files: [file()] } });
      fireEvent.click(screen.getByRole('button', { name: '증빙 파일 업로드' }));
      await screen.findByRole('alert');
      expect(screen.queryByText('원본 보관을 확인했습니다.')).toBeNull();
    },
  );
  it('잘못된 확장자나 초과 크기는 파일 읽기와 접수 전에 거절한다', async () => {
    const fetcher = vi.fn(async (_url: string, _init?: RequestInit) => json(state())); vi.stubGlobal('fetch', fetcher);
    view(); const input = await load();
    for (const original of [file('bad.exe'), Object.defineProperty(file(), 'size', { value: 21 * 1024 * 1024 })]) {
      fireEvent.change(input, { target: { files: [original] } });
      fireEvent.click(screen.getByRole('button', { name: '증빙 파일 업로드' }));
      await screen.findByRole('alert');
      expect(original.arrayBuffer).not.toHaveBeenCalled();
    }
    expect(fetcher.mock.calls.every((args) => !args[1] || args[1].method !== 'POST')).toBe(true);
  });
  it('다른 잡의 처리 완료 응답을 거절하고 기존 대기 기록을 보존한다', async () => {
    const current = state(); current.uploads = [taxUpload()];
    vi.stubGlobal('fetch', vi.fn(async (url: string) => url.includes('/jobs/')
      ? json({ trackId: crypto.randomUUID(), storeId: TAX_STORE, ingestStatus: 'processed' }) : json(current)));
    view(); await load();
    fireEvent.click(screen.getByRole('button', { name: '9월 매출 증빙 처리 상태 확인' }));
    await screen.findByRole('alert');
    expect(screen.getByText('처리 대기')).toBeTruthy();
    expect(screen.queryByText('처리 완료')).toBeNull();
  });
  it('조회 중 목록에서 사라진 잡의 거절 이유도 화면에 남긴다', async () => {
    const current = state(); current.uploads = [taxUpload()];
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      if (url.includes('/jobs/')) { current.uploads = []; return json({}, 404); }
      return json(current);
    }));
    view(); await load();
    fireEvent.click(screen.getByRole('button', { name: '9월 매출 증빙 처리 상태 확인' }));
    await screen.findByRole('alert');
    expect(screen.getByText('표시할 업로드 처리 기록이 없습니다.')).toBeTruthy();
  });
  it('재방문한 세무 원본은 매장·해시·manifest가 다른 재시도 응답을 거절한다', async () => {
    const current = state(); current.originals = [receipt];
    vi.stubGlobal('fetch', vi.fn(async (url: string) => url.includes('/retry')
      ? json({ ...receipt, manifest_sha256: 'e'.repeat(64), storage_state: 'ready', stored_at: '2026-10-17T00:00:01Z' })
      : json(current)));
    const first = view(); await load();
    expect(screen.getByText('원본 보관 확인 전')).toBeTruthy();
    first.unmount(); view(); await load();
    fireEvent.click(screen.getByRole('button', { name: 'evidence.txt 원본 보관 재시도' }));
    await screen.findByRole('alert');
    expect(screen.getByText('원본 보관 확인 전')).toBeTruthy();
    expect(screen.queryByText('원본 보관 확인됨')).toBeNull();
  });
  it('보관 상태 조회가 거절되고 목록에서 사라져도 오류를 남긴다', async () => {
    const current = state(); current.originals = [receipt];
    const fetcher = vi.fn(async (url: string, init?: RequestInit) => {
      if (url.includes(`/originals/${TAX_DOCUMENT}`)) {
        expect(init?.method).toBeUndefined();
        expect(url).toContain(`?store_id=${TAX_STORE}`);
        current.originals = []; return json({}, 404);
      }
      return json(current);
    });
    vi.stubGlobal('fetch', fetcher);
    view(); await load();
    fireEvent.click(screen.getByRole('button', { name: 'evidence.txt 보관 상태 확인' }));
    await screen.findByRole('alert');
    expect(screen.getByText('보관한 세무 원본이 없습니다.')).toBeTruthy();
  });
});
