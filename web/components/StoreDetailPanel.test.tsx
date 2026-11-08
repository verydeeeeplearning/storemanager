/**
 * `C7a` 업장 상세 — 남은 조건, 위치 찾기, 처리 결과 (2026-10-29 첫 진입 화면 개선 I17~I21).
 *
 * 🔒 재는 것: (1) 남은 조건이 완료·남음 상태와 채우러 가는 길을 갖는가, (2) 등록 확정 버튼이
 *    조건 목록 바로 뒤에서 그 목록을 설명으로 갖는가, (3) 직접 찾기가 Enter 로 검색되는가,
 *    (4) 처리 중·실패 문구가 처음부터 있는 상태 영역에 나오는가.
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { OnboardingStore } from '@/lib/onboarding-status';

import { StoreDetailPanel } from './StoreDetailPanel';

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: () => {} }) }));

afterEach(() => {
  vi.unstubAllGlobals();
});

const TRIAL: OnboardingStore = {
  id: 's1',
  name: '성수점',
  address: '서울 성동구 성수동 1',
  mapState: 'MATCH_SUGGESTED',
  onboardingState: 'STORE_DRAFT',
  mapPlaceRef: null,
  candidates: [{ placeRef: 'p-1', name: '성수점 후보 1', address: '서울 성동구 성수동 1', origin: 'AUTO_ADDRESS' }],
  mapSearchAttempted: true,
};

const READY: OnboardingStore = { ...TRIAL, mapState: 'MATCH_CONFIRMED', mapPlaceRef: 'p-1' };

type Call = { url: string; body: Record<string, unknown> };

function stubFetch(response: Promise<Response> | Response): Call[] {
  const calls: Call[] = [];
  vi.stubGlobal('fetch', (url: string, init: RequestInit) => {
    calls.push({ url, body: JSON.parse(String(init.body ?? '{}')) });
    return Promise.resolve(response);
  });
  return calls;
}

describe('남은 조건', () => {
  it('조건마다 상태와 채우러 가는 길이 있고, 결제는 결제 화면으로 간다', () => {
    render(<StoreDetailPanel store={TRIAL} paid={false} />);
    const list = screen.getByRole('list', { name: '등록 확정 조건' });
    const items = within(list).getAllByRole('listitem');
    expect(items).toHaveLength(2);
    // 🔒 세 화면(첫 안내·등록 진행·업장 상세)이 같은 조건 이름과 상태어를 쓴다.
    expect(items[0].textContent).toContain('위치 확정');
    expect(items[1].textContent).toContain('결제 등록');
    expect(items[1].textContent).toContain('필요');
    expect(within(items[1]).getByRole('link').getAttribute('href')).toBe('/settings/billing');
    expect(within(items[0]).getByRole('link').getAttribute('href')).toBe('#store-detail-map-title');
  });

  it('등록 확정 버튼은 조건 목록 바로 뒤에 있고 그 목록을 설명으로 갖는다', () => {
    render(<StoreDetailPanel store={TRIAL} paid={false} />);
    const list = screen.getByRole('list', { name: '등록 확정 조건' });
    const commit = screen.getByRole('button', { name: /^등록 확정/ });
    expect(commit.getAttribute('aria-describedby')).toBe(list.id);
    expect(list.compareDocumentPosition(commit) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe('지금 할 일이 먼저다 (webapp-upgrade F7)', () => {
  it('🔒 위치를 아직 고르지 않았으면 후보 구역이 조건 카드보다 앞에 있고, 후보 버튼은 모두 같은 무게다 [F12]', () => {
    // 첫 후보만 주 버튼으로 그리면 근거 없이 추천처럼 읽혔다 — 확정은 되돌릴 수 없다(R17).
    const two = {
      ...TRIAL,
      candidates: [
        ...TRIAL.candidates,
        { placeRef: 'p-2', name: '성수점 후보 2', address: '서울 성동구 성수동 1-2', origin: 'AUTO_ADDRESS' },
      ],
    };
    const { container } = render(<StoreDetailPanel store={two} paid={false} />);
    const candidates = container.querySelector('.reg-candidates')!;
    const list = screen.getByRole('list', { name: '등록 확정 조건' });
    expect(candidates.compareDocumentPosition(list) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const [first, second] = screen.getAllByRole('button', { name: /^여기가 맞아요/ });
    expect(first.classList.contains('reg-cta')).toBe(false);
    expect(first.className).toBe(second.className);
  });

  it('🔒 후보 위에 입력한 주소를 다시 보여 주고, 주소가 같은 후보에만 같다고 표시한다 [F12]', () => {
    const two = {
      ...TRIAL,
      candidates: [
        ...TRIAL.candidates,
        { placeRef: 'p-2', name: '성수점 후보 2', address: '서울 성동구 성수동 1-2', origin: 'AUTO_ADDRESS' },
      ],
    };
    const { container } = render(<StoreDetailPanel store={two} paid={false} />);
    const entered = screen.getByText(/^입력한 주소:/);
    expect(entered.textContent).toContain('서울 성동구 성수동 1');
    expect(entered.compareDocumentPosition(container.querySelector('.reg-candidates')!) & Node.DOCUMENT_POSITION_FOLLOWING)
      .toBeTruthy();
    const items = [...container.querySelectorAll('.reg-candidates > li')];
    expect(items[0].textContent).toContain('입력한 주소와 같음');
    expect(items[1].textContent).not.toContain('입력한 주소와 같음');
  });

  it('위치를 정했으면 조건 카드가 먼저다', () => {
    const { container } = render(<StoreDetailPanel store={READY} paid={false} />);
    const list = screen.getByRole('list', { name: '등록 확정 조건' });
    const map = container.querySelector('.store-detail-map')!;
    expect(list.compareDocumentPosition(map) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe('위치 확정 뒤 (webapp-upgrade R41)', () => {
  it('🔒 다시 고르기·후보 버튼·직접 찾기를 그리지 않고, 고른 위치만 사실로 남긴다', () => {
    const chosen = {
      ...READY,
      candidates: [
        ...READY.candidates,
        { placeRef: 'p-2', name: '성수점 후보 2', address: '서울 성동구 성수동 1-2', origin: 'AUTO_ADDRESS' },
      ],
    };
    render(<StoreDetailPanel store={chosen} paid={false} />);
    // 지도 상태표에 확정 뒤로 가는 전이가 없어 서버가 거절한다(409).
    expect(screen.queryByRole('button', { name: /위치 다시 고르기|여기가 맞아요/ })).toBeNull();
    expect(screen.queryByLabelText('지도에서 직접 찾기')).toBeNull();
    expect(screen.getByText('여기로 확정했습니다')).toBeTruthy();
    expect(screen.queryByText('성수점 후보 2')).toBeNull();
  });

  it('🔒 같은 자리에서 다음 할 일을 잇는다 — 결제 전이면 결제, 결제 뒤면 등록 확정', () => {
    const { unmount } = render(<StoreDetailPanel store={READY} paid={false} />);
    const map = within(document.querySelector('.store-detail-map') as HTMLElement);
    expect(map.getByText(/다음은 결제 등록입니다/)).toBeTruthy();
    expect(map.getByRole('link', { name: '결제 등록하기' }).getAttribute('href')).toBe('/settings/billing');
    unmount();

    render(<StoreDetailPanel store={READY} paid />);
    const after = within(document.querySelector('.store-detail-map') as HTMLElement);
    expect(after.getByRole('link', { name: '등록 확정으로 이동' }).getAttribute('href')).toBe(
      '#store-detail-blockers-title',
    );
  });

  it('🔒 위치를 고르기 전에 확정하면 바꿀 수 없다고 말하고, 확정한 뒤에는 말하지 않는다', () => {
    const { unmount } = render(<StoreDetailPanel store={TRIAL} paid={false} />);
    const warning = screen.getByText('위치를 확정하면 바꿀 수 없습니다. 주소를 확인하고 골라 주세요.');
    const candidates = document.querySelector('.reg-candidates')!;
    expect(warning.compareDocumentPosition(candidates) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    unmount();
    render(<StoreDetailPanel store={READY} paid={false} />);
    expect(screen.queryByText(/위치를 확정하면 바꿀 수 없습니다/)).toBeNull();
  });

  it('🔒 위치 확정 결과는 후보 바로 뒤(직접 찾기 앞)에 나오고, 실패는 오류 모양이다', async () => {
    stubFetch({ ok: false, status: 503, json: async () => ({}) } as Response);
    render(<StoreDetailPanel store={TRIAL} paid={false} />);
    const status = document.getElementById('store-detail-map-status')!;
    const form = document.querySelector('.store-detail-search')!;
    expect(status.compareDocumentPosition(form) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(status.getAttribute('data-tone')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: /^여기가 맞아요/ }));
    await waitFor(() => expect(status.textContent).toContain('위치를 확정하지 못했습니다'));
    expect(status.getAttribute('data-tone')).toBe('error');
  });

  it('위치 확정에 성공하면 누른 자리의 상태 영역이 결과를 말한다', async () => {
    stubFetch({ ok: true, status: 200, json: async () => ({}) } as Response);
    render(<StoreDetailPanel store={TRIAL} paid={false} />);
    fireEvent.click(screen.getByRole('button', { name: /^여기가 맞아요/ }));
    await waitFor(() =>
      expect(document.getElementById('store-detail-map-status')?.textContent).toBe('위치를 확정했습니다.'),
    );
  });
});

describe('위치 찾기', () => {
  it('직접 찾기는 보이는 라벨이 있고 Enter 로 검색한다', async () => {
    const calls = stubFetch({ ok: true, status: 200, json: async () => ({}) } as Response);
    render(<StoreDetailPanel store={TRIAL} paid={false} />);

    const input = screen.getByLabelText('지도에서 직접 찾기');
    const label = document.querySelector(`label[for="${input.id}"]`);
    expect(label?.textContent).toBe('지도에서 직접 찾기');
    expect(label?.classList.contains('sr-only')).toBe(false);
    fireEvent.change(input, { target: { value: '성수점' } });
    fireEvent.submit(input.closest('form')!);

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0]).toEqual({ url: '/api/onboarding/stores/s1/map-search', body: { query: '성수점' } });
  });

  it('🔒 검색어는 백엔드 상한(200자)을 넘겨 적을 수 없다', () => {
    render(<StoreDetailPanel store={TRIAL} paid={false} />);
    expect((screen.getByLabelText('지도에서 직접 찾기') as HTMLInputElement).maxLength).toBe(200);
  });

  it('후보가 없어도 직접 찾기를 보여 준다', () => {
    render(<StoreDetailPanel store={{ ...TRIAL, candidates: [], mapState: 'MATCH_PENDING' }} paid={false} />);
    expect(screen.getByLabelText('지도에서 직접 찾기')).toBeTruthy();
  });
});

describe('처리 중과 결과', () => {
  it('🔒 확정할 수 있으면 확정의 결과를 버튼 설명으로 말한다', () => {
    render(<StoreDetailPanel store={READY} paid />);
    const commit = screen.getByRole('button', { name: /^등록 확정/ });
    const ids = (commit.getAttribute('aria-describedby') ?? '').split(' ');
    const hint = ids.map((id) => document.getElementById(id)?.textContent ?? '').join(' ');
    expect(hint).toContain('기능이 열립니다');
    // 위치는 등록 확정이 아니라 위치 확정 때 잠긴다 — 확정 버튼 설명에서 위치를 말하지 않는다.
    expect(document.getElementById('store-detail-commit-effect')?.textContent).not.toContain('위치');
  });

  it('🔒 확정에 성공하면 조건 구역이 사라져도 결과가 상태 영역에 글로 남는다', async () => {
    stubFetch({ ok: true, status: 200, json: async () => ({}) } as Response);
    const { rerender } = render(<StoreDetailPanel store={READY} paid />);
    fireEvent.click(screen.getByRole('button', { name: /^등록 확정/ }));
    await waitFor(() =>
      expect(document.getElementById('store-detail-result')?.textContent).toContain('등록을 마쳤습니다'),
    );
    rerender(<StoreDetailPanel store={{ ...READY, onboardingState: 'STORE_ACTIVE' }} paid />);
    const result = document.getElementById('store-detail-result')!;
    expect(result.getAttribute('role')).toBe('status');
    expect(result.textContent).toContain('등록을 마쳤습니다');
  });

  it('상태 영역이 처음부터 있고, 확정 실패 문구가 다음 행동과 함께 그 안에 나온다', async () => {
    stubFetch({ ok: false, status: 503, json: async () => ({}) } as Response);
    render(<StoreDetailPanel store={READY} paid />);

    const status = document.getElementById('store-detail-commit-status')!;
    expect(status.getAttribute('role')).toBe('status');
    expect(status.textContent).toBe('');

    fireEvent.click(screen.getByRole('button', { name: /^등록 확정/ }));
    await waitFor(() => expect(status.textContent).toContain('등록을 확정하지 못했습니다'));
    expect(status.textContent).toContain('다시 시도');
  });

  it('처리 중에는 누른 버튼의 문구가 바뀐다', async () => {
    stubFetch(new Promise<Response>(() => {}));
    render(<StoreDetailPanel store={READY} paid />);

    const commit = screen.getByRole('button', { name: /^등록 확정/ });
    fireEvent.click(commit);
    await waitFor(() => expect(commit.textContent).toContain('확정하는 중'));
    expect(document.getElementById('store-detail-commit-status')?.textContent).toContain('확정하는 중');
  });
});
