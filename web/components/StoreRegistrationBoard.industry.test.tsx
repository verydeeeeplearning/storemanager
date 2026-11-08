/**
 * 매장 등록 폼의 업종 선택 (P71-F052).
 *
 * 🔴 원래 결함: 폼이 `bizType` 을 보내지 않아 제품 화면으로 만든 매장은 `stores.biz_type`
 *    이 비었고, 업종 기본 구성(`/standards` 의 임시 기준)이 심기지 않았다.
 *
 * 🔒 재는 것: (1) 서버가 준 선택지가 한국어 라벨로 보이는가, (2) 고른 값이 요청 본문의
 *    `bizType` 으로 가는가, (3) 고르지 않으면 **키 자체를 보내지 않는가**(기존 동작 유지),
 *    (4) "별도 매장" 재시도가 고른 업종을 잃지 않는가.
 *    jsdom 에는 레이아웃이 없다. 320px 에서 넘치지 않는지는 CSS 규칙 센서가 따로 본다.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { StoreRegistrationBoard } from './StoreRegistrationBoard';

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: () => {} }) }));

afterEach(() => {
  vi.unstubAllGlobals();
});

const CAFE = [{ value: 'cafe', label: '카페' }];

type Call = { url: string; body: Record<string, unknown> };

function stubFetch(similar: { id: string; name: string; address: string | null }[] = []) {
  const calls: Call[] = [];
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    const body = JSON.parse(String(init.body ?? '{}'));
    calls.push({ url, body });
    // 🔒 후보가 있으면 서버는 아직 만들지 않는다(PLAN_75). '별도 매장' 재요청에서만 만든다.
    const asked = similar.length > 0 && !body.confirmedDistinct;
    const payload = asked ? { store: null, similar } : { store: { id: 's1' }, similar: [] };
    return { ok: true, status: 200, json: async () => payload } as Response;
  });
  return calls;
}

function fillRequired() {
  fireEvent.change(screen.getByLabelText('상호'), { target: { value: '성수점' } });
  fireEvent.change(screen.getByLabelText('주소'), { target: { value: '서울 성동구 성수동 1' } });
}

describe('매장 등록 폼 — 업종 선택', () => {
  it('서버가 준 업종이 한국어 라벨로 보이고, 선택 안 함이 기본이다', () => {
    render(<StoreRegistrationBoard stores={[]} paid={false} industries={CAFE} />);

    const select = screen.getByLabelText('업종 (선택)') as HTMLSelectElement;
    expect(select.value).toBe('');
    expect(Array.from(select.options).map((option) => option.textContent)).toEqual([
      '선택 안 함',
      '카페',
    ]);
  });

  it('선택지를 못 받았으면 업종 칸을 그리지 않는다(등록은 막지 않는다)', () => {
    render(<StoreRegistrationBoard stores={[]} paid={false} industries={[]} />);

    expect(screen.queryByLabelText('업종 (선택)')).toBeNull();
    expect(screen.getByLabelText('상호')).toBeTruthy();
  });

  it('고른 업종의 정본 값이 bizType 으로 간다', async () => {
    const calls = stubFetch();
    render(<StoreRegistrationBoard stores={[]} paid={false} industries={CAFE} />);
    fillRequired();
    fireEvent.change(screen.getByLabelText('업종 (선택)'), { target: { value: 'cafe' } });
    fireEvent.click(screen.getByRole('button', { name: '매장 추가' }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].url).toBe('/api/onboarding/stores');
    expect(calls[0].body).toEqual({
      name: '성수점',
      address: '서울 성동구 성수동 1',
      bizType: 'cafe',
    });
  });

  it('업종을 고르지 않으면 bizType 키를 보내지 않는다', async () => {
    const calls = stubFetch();
    render(<StoreRegistrationBoard stores={[]} paid={false} industries={CAFE} />);
    fillRequired();
    fireEvent.click(screen.getByRole('button', { name: '매장 추가' }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].body).toEqual({ name: '성수점', address: '서울 성동구 성수동 1' });
  });

  it('"별도 매장" 재시도도 고른 업종을 함께 보낸다', async () => {
    const calls = stubFetch([{ id: 'old', name: '성수점', address: '서울 성동구 성수동 1' }]);
    render(<StoreRegistrationBoard stores={[]} paid={false} industries={CAFE} />);
    fillRequired();
    fireEvent.change(screen.getByLabelText('업종 (선택)'), { target: { value: 'cafe' } });
    fireEvent.click(screen.getByRole('button', { name: '매장 추가' }));
    await waitFor(() => expect(screen.getByText('이미 등록한 매장인가요?')).toBeTruthy());

    const distinct = screen.getByRole('button', { name: /아니요/ }) as HTMLButtonElement;
    // The question can render while the first transition still holds its request lock.
    await waitFor(() => expect(distinct.disabled).toBe(false));
    fireEvent.click(distinct);

    await waitFor(() => expect(calls).toHaveLength(2));
    expect(calls[1].body).toMatchObject({ bizType: 'cafe', confirmedDistinct: true });
  });

  it('🔒 같은 매장이면 다시 요청하지 않고, 같은 매장을 또 만들지 않도록 입력을 비운다', async () => {
    const calls = stubFetch([{ id: 'old', name: '성수점', address: '서울 성동구 성수동 1' }]);
    render(<StoreRegistrationBoard stores={[]} paid={false} industries={CAFE} />);
    fillRequired();
    fireEvent.click(screen.getByRole('button', { name: '매장 추가' }));
    await waitFor(() => expect(screen.getByText('이미 등록한 매장인가요?')).toBeTruthy());

    fireEvent.click(screen.getByRole('button', { name: /^네/ }));

    expect(screen.queryByText('이미 등록한 매장인가요?')).toBeNull();
    expect((screen.getByLabelText('상호') as HTMLInputElement).value).toBe('');
    expect((screen.getByLabelText('주소') as HTMLInputElement).value).toBe('');
    expect(calls).toHaveLength(1);
  });

  it('업종을 고르지 않으면 기준이 만들어지지 않는다는 사실을 안내한다', () => {
    render(<StoreRegistrationBoard stores={[]} paid={false} industries={CAFE} />);

    expect(screen.getByText(/업종을 고르면 .*기본 점검 기준/)).toBeTruthy();
    expect(screen.getByText(/고르지 않아도 등록할 수 있습니다/)).toBeTruthy();
  });
});
