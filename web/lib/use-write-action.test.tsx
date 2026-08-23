/**
 * 공통 쓰기 훅 (PLAN_54 x1).
 *
 * 🔒 훅이 **삼키기로 한 것만** 삼키는지 본다 — 봉투 판정·차단 문장·네트워크 예외는
 *    훅이, 성공했을 때 어디로 가는지는 화면이. 그 경계가 이 파일의 주제다.
 *
 * ⚠️ `lib/` 인데 **`.tsx`** 인 이유: vitest 갈래가 확장자로 환경을 정한다
 *    (`.test.ts`=node · `.test.tsx`=jsdom). 이것은 브라우저에서 도는 훅이라 jsdom 이
 *    필요하다 — `.ts` 로 두면 `document is not defined` 로 죽는다(실측).
 */
import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { useWriteAction } from './use-write-action';
import { WRITE_SUBJECTS } from './write-action';

afterEach(() => {
  vi.unstubAllGlobals();
});

function stub(status: number, body: unknown) {
  const calls: { url: string; init: RequestInit }[] = [];
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    return { ok: status < 400, status, json: async () => body } as Response;
  });
  return calls;
}

function hook(envelope: 'item' | 'data' | 'bare' = 'item') {
  return renderHook(() => useWriteAction({ envelope, subject: WRITE_SUBJECTS.order }));
}

describe('훅이 삼키는 것', () => {
  it('🔴 봉투로 성공을 판정하고, 실패면 **그 화면의 말로** 막는다', async () => {
    stub(409, {});
    const { result } = hook();

    await act(async () => {
      const { outcome } = await result.current.send({ url: '/api/x', body: { a: 1 } });
      expect(outcome).toEqual({ kind: 'conflict' });
    });

    expect(result.current.phase.kind).toBe('blocked');
    expect(result.current.notice).toContain('발주안이');
    expect(result.current.notice).not.toContain('잠시 후');
  });

  it('🔒 네트워크 예외만 "잠시 후" 다 — 유일하게 그것이 옳은 경우다', async () => {
    vi.stubGlobal('fetch', async () => {
      throw new Error('offline');
    });
    const { result } = hook();

    await act(async () => {
      const { outcome, payload } = await result.current.send({ url: '/api/x', body: {} });
      expect(outcome).toEqual({ kind: 'failed' });
      expect(payload).toBeNull();
    });

    expect(result.current.notice).toContain('잠시 후');
  });

  it('🔒 본문이 JSON 이 아니어도 죽지 않는다 — 실패로 읽는다', async () => {
    vi.stubGlobal('fetch', async () => ({
      ok: true,
      status: 200,
      json: async () => {
        throw new Error('not json');
      },
    }));
    const { result } = hook();

    await act(async () => {
      const { outcome } = await result.current.send({ url: '/api/x', body: {} });
      expect(outcome).toEqual({ kind: 'failed' });
    });
  });
});

describe('훅이 삼키지 않는 것', () => {
  it('🔴 성공은 화면이 처리한다 — 훅은 결과와 본문만 돌려준다', async () => {
    stub(201, { item: { id: 'x1' } });
    const { result } = hook();

    await act(async () => {
      const { outcome, payload } = await result.current.send({ url: '/api/x', body: {} });
      expect(outcome).toEqual({ kind: 'applied' });
      expect(payload).toEqual({ item: { id: 'x1' } });
    });

    // 🔒 성공해도 `done` 으로 가지 않는다. 무엇을 했는지 아는 쪽이 문장을 정한다.
    expect(result.current.phase.kind).toBe('sending');
    act(() => result.current.finish('기록했습니다.'));
    expect(result.current.notice).toBe('기록했습니다.');
  });

  it('🔒 요청마다 봉투를 덮어쓸 수 있다 — 한 화면에 두 계열이 있다', async () => {
    stub(201, { planId: 'p1' });
    const { result } = hook('item');

    await act(async () => {
      const bare = await result.current.send({ url: '/api/y', body: {}, envelope: 'bare' });
      expect(bare.outcome).toEqual({ kind: 'applied' });
    });

    await act(async () => {
      const asItem = await result.current.send({ url: '/api/y', body: {} });
      expect(asItem.outcome).toEqual({ kind: 'failed' });
    });
  });
});

describe('요청을 조립한다', () => {
  it('🔒 기본은 POST + JSON 이고, 메서드는 덮어쓸 수 있다', async () => {
    const calls = stub(200, { item: {} });
    const { result } = hook();

    await act(async () => {
      await result.current.send({ url: '/api/a', body: { k: 1 } });
      await result.current.send({ url: '/api/b', body: { k: 2 }, method: 'PUT' });
    });

    expect(calls[0].init.method).toBe('POST');
    expect(calls[0].init.headers).toEqual({ 'content-type': 'application/json' });
    expect(calls[0].init.body).toBe('{"k":1}');
    expect(calls[1].init.method).toBe('PUT');
  });

  it('🔒 어느 버튼이 보내는 중인지 남긴다 — 한 화면에 버튼이 여럿이다', async () => {
    vi.stubGlobal('fetch', async () => new Promise(() => {}));
    const { result } = hook();

    act(() => {
      void result.current.send({ url: '/api/x', body: {}, action: 'cancel' });
    });

    expect(result.current.phase).toEqual({ kind: 'sending', action: 'cancel' });
    expect(result.current.sending).toBe(true);
  });

  it('🔒 보내기 전에 막을 수도, 처음으로 돌릴 수도 있다', () => {
    const { result } = hook();

    act(() => result.current.block('먼저 채워 주세요.'));
    expect(result.current.notice).toBe('먼저 채워 주세요.');

    act(() => result.current.reset());
    expect(result.current.phase).toEqual({ kind: 'idle' });
    expect(result.current.notice).toBe('');
  });
});
