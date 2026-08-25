/**
 * 점검 사진의 **생산자** (PLAN_57 Phase 3).
 *
 * ## 🔴 이 파일이 지키는 사실
 *
 * `manual_checks` 는 오랫동안 **읽는 쪽만** 있었다. 업로드 드라이버도 수신 use case 도
 * 완성돼 있었는데 **부르는 곳이 0건**이라, 점주의 판정 표는 시연 시드가 채우지 않으면
 * 영구 공백이었다([[readers-without-a-writer]]). 그 빈 칸은 오류가 아니라 정상 갈래처럼
 * 보였고, 그래서 아무도 세지 않았다.
 *
 * 그러니 여기서 확인하는 것은 *"컴포넌트가 그려진다"* 가 아니라 **무엇이 상류로 나가는가**다 —
 * 경로·본문·바이트까지.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ManualCheckSubmit } from './ManualCheckSubmit';

afterEach(() => {
  vi.unstubAllGlobals();
});

/**
 * 🥇 **백엔드 봉투에서 출발한다.** 손으로 지어낸 성공 응답은 화면을 무조건 초록으로
 *    만든다 — 실제 라우트는 `{"status": "created", "item": …}` 을 **201** 로 돌려주고
 *    (`operations.py:submit_manual_check_route`), `writeOutcome` 은 `item` 이 없으면
 *    성공을 성공으로 읽지 않는다([[empty-table-hides-a-false-green]]).
 */
const OK = {
  status: 'created',
  item: { id: 'mc-1', manual_id: '마감 냉장고 온도', status: 'received' },
};

function stubFetch(response: { ok: boolean; status: number; body?: unknown }) {
  const calls: { url: string; body: Record<string, unknown> }[] = [];
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    calls.push({ url, body: JSON.parse(String(init.body)) });
    return {
      ok: response.ok,
      status: response.status,
      json: async () => response.body ?? {},
    } as Response;
  });
  return calls;
}

/** jsdom 의 `input.files` 는 읽기 전용 getter 라 대입으로는 안 바뀐다. */
function choose(file: File): void {
  const input = screen.getByLabelText('사진');
  Object.defineProperty(input, 'files', { value: [file], configurable: true });
  fireEvent.change(input);
}

function what(): HTMLInputElement {
  return screen.getByLabelText('점검 항목') as HTMLInputElement;
}

function fill(value: string): void {
  fireEvent.change(what(), { target: { value } });
}

function decode(base64: string): Uint8Array {
  const binary = atob(base64);
  return Uint8Array.from(binary, (character) => character.charCodeAt(0));
}

describe('ManualCheckSubmit — 생산자', () => {
  it('🔴 누르면 점검 사진 경로로 나간다 — 이것이 유일한 production 호출자다', async () => {
    const calls = stubFetch({ ok: true, status: 201, body: OK });
    render(<ManualCheckSubmit storeId="store-1" />);

    fill('마감 냉장고 온도');
    choose(new File([new Uint8Array([1, 2, 3])], 'fridge.jpg', { type: 'image/jpeg' }));
    fireEvent.click(screen.getByRole('button', { name: /사진 보내기/ }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].url).toBe('/api/manual-checks');
    expect(calls[0].body.storeId).toBe('store-1');
    expect(calls[0].body.manualId).toBe('마감 냉장고 온도');
    expect(calls[0].body.filename).toBe('fridge.jpg');
    expect(calls[0].body.contentType).toBe('image/jpeg');
  });

  it('🔒 촬영 시각을 브라우저가 정하지 않는다 — 본문에 시각이 없다', async () => {
    /*
      서버가 `captured_at` 을 찍는다(`receive_manual_photo`). 브라우저가 시각을 보내면
      기기 시계를 되돌려 **마감 뒤에 찍은 사진을 마감 전으로** 만들 수 있고, 그러면
      점검 판정이 무의미해진다. 그래서 *"안 보낸다"* 를 본문 키 집합으로 못박는다 —
      필드가 하나 늘어나면 이 단언이 먼저 빨개진다.
    */
    const calls = stubFetch({ ok: true, status: 201, body: OK });
    render(<ManualCheckSubmit storeId="store-1" />);

    fill('홀 청소 상태');
    choose(new File([new Uint8Array([9])], 'hall.png', { type: 'image/png' }));
    fireEvent.click(screen.getByRole('button', { name: /사진 보내기/ }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(Object.keys(calls[0].body).sort()).toEqual(
      ['contentBase64', 'contentType', 'filename', 'manualId', 'storeId'].sort(),
    );
  });

  it('🔒 청크 경계를 넘는 사진도 바이트가 그대로 간다', async () => {
    /*
      ⚠️ `btoa(String.fromCharCode(...bytes))` 는 인자 개수 상한에 걸려 **RangeError 로
         죽는다** — 그런데 실제 사진은 전부 그 상한을 넘는다. 즉 작은 픽스처로만
         검사하면 *"모든 테스트가 초록인데 진짜 사진은 하나도 못 올리는"* 화면이 된다.

      그래서 여기서는 청크 크기(0x8000)의 여섯 배가 넘는 바이트를 넣고 **되돌려 디코드해
      원본과 대조**한다. 청크를 없애면 이 테스트가 예외로 죽고, 청크 경계를 잘못
      이어 붙이면 대조에서 어긋난다.
    */
    const size = 200_000;
    const bytes = new Uint8Array(size);
    for (let index = 0; index < size; index += 1) bytes[index] = (index * 7 + 13) % 256;

    const calls = stubFetch({ ok: true, status: 201, body: OK });
    render(<ManualCheckSubmit storeId="store-1" />);

    fill('원두 보관 상태');
    choose(new File([bytes], 'beans.webp', { type: 'image/webp' }));
    fireEvent.click(screen.getByRole('button', { name: /사진 보내기/ }));

    await waitFor(() => expect(calls).toHaveLength(1), { timeout: 10_000 });
    const sent = decode(String(calls[0].body.contentBase64));
    expect(sent.length).toBe(size);
    expect(Array.from(sent.subarray(0x7ffe, 0x8002))).toEqual(
      Array.from(bytes.subarray(0x7ffe, 0x8002)),
    );
    expect(Array.from(sent.subarray(size - 4))).toEqual(Array.from(bytes.subarray(size - 4)));
  });

  it('항목과 사진이 둘 다 있어야 보낼 수 있다', () => {
    stubFetch({ ok: true, status: 201, body: OK });
    render(<ManualCheckSubmit storeId="store-1" />);

    const button = screen.getByRole('button', { name: /사진 보내기/ });
    expect(button.hasAttribute('disabled')).toBe(true);

    fill('마감 냉장고 온도');
    expect(button.hasAttribute('disabled')).toBe(true);

    choose(new File([new Uint8Array([1])], 'a.jpg', { type: 'image/jpeg' }));
    expect(button.hasAttribute('disabled')).toBe(false);
  });

  it('🔒 거부되면 입력을 지우지 않는다 — 다시 찍으러 가라고 하는 셈이 된다', async () => {
    const calls = stubFetch({ ok: false, status: 403, body: { detail: 'forbidden' } });
    render(<ManualCheckSubmit storeId="store-1" />);

    fill('폐기물 분리 상태');
    choose(new File([new Uint8Array([1])], 'waste.jpg', { type: 'image/jpeg' }));
    fireEvent.click(screen.getByRole('button', { name: /사진 보내기/ }));

    await waitFor(() => expect(calls).toHaveLength(1));
    await waitFor(() => expect(screen.getByRole('status').textContent).not.toBe(''));
    expect(what().value).toBe('폐기물 분리 상태');
  });

  it('보내고 나면 입력을 비운다 — 같은 사진을 두 번 올리지 않게', async () => {
    stubFetch({ ok: true, status: 201, body: OK });
    render(<ManualCheckSubmit storeId="store-1" />);

    fill('손 세정제 잔량');
    choose(new File([new Uint8Array([1])], 'gel.jpg', { type: 'image/jpeg' }));
    fireEvent.click(screen.getByRole('button', { name: /사진 보내기/ }));

    await waitFor(() => expect(what().value).toBe(''));
    expect(screen.getByRole('button', { name: /사진 보내기/ }).hasAttribute('disabled')).toBe(true);
    expect(screen.getByRole('status').textContent).toContain('손 세정제 잔량');
  });
});
