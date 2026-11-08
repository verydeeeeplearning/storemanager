/**
 * 첫 진입 단계형 안내 — 위치 확인과 다음 할 일 (PLAN_74 Phase 3).
 *
 * 🔒 재는 것: (1) 지도 검색 대기는 기존 간격·상한을 지키고, 상한 뒤에는 직접 찾기로 안내하는가,
 *    (2) 후보는 점주가 고르고, 고른 값이 기존 `map-confirm` 계약으로 가는가, (3) 확정 버튼은
 *    위치와 결제가 모두 있을 때만 보이는가, (4) 기능 상태는 서버 값만 보여 주고, 못 읽으면
 *    열린 것처럼 그리지 않는가, (5) 다시 들어온 사람은 서버 상태로 이어서 시작하는가.
 */
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { MAP_POLL_INTERVAL_MS, MAP_POLL_MAX_ATTEMPTS } from '@/lib/onboarding-status';
import type { OnboardingStatus, OnboardingStore } from '@/lib/onboarding-status';

import { FirstRunGuide } from './FirstRunGuide';

const refresh = vi.fn();
vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh }) }));

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  refresh.mockReset();
});

function store(overrides: Partial<OnboardingStore> = {}): OnboardingStore {
  return {
    id: 's1',
    name: '성수점',
    address: '서울 성동구 성수동 1',
    mapState: 'MATCH_PENDING',
    onboardingState: 'STORE_DRAFT',
    mapPlaceRef: null,
    candidates: [],
    mapSearchAttempted: true,
    ...overrides,
  };
}

function status(stores: OnboardingStore[], billingState = 'PAYMENT_NONE'): OnboardingStatus {
  return {
    workspaceState: 'WORKSPACE_TRIAL',
    ddayAt: '2026-11-12T00:00:00+09:00',
    daysRemaining: 14,
    billingState,
    billableStores: 0,
    stores,
  };
}

const CONFIRMED = { mapState: 'MATCH_CONFIRMED', mapPlaceRef: 'place-1' } as const;

type Call = { url: string; body: Record<string, unknown> };

function stubFetch(ok = true): Call[] {
  const calls: Call[] = [];
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    calls.push({ url, body: JSON.parse(String(init.body ?? '{}')) });
    return { ok, status: ok ? 200 : 503, json: async () => ({}) } as Response;
  });
  return calls;
}

function renderWith(stores: OnboardingStore[], billingState?: string, entitlements = null as never) {
  return render(
    <FirstRunGuide status={status(stores, billingState)} industries={[]} entitlements={entitlements} />,
  );
}

describe('다시 들어온 사람', () => {
  it('🔒 등록한 매장이 있으면 서버 상태로 위치 확인부터 이어 간다', () => {
    renderWith([store()]);

    expect(screen.getByText('5단계 중 4단계')).toBeTruthy();
    expect(screen.getByRole('heading', { name: '지도 위치 확인' })).toBeTruthy();
    // 등록한 매장을 서버 값으로 보여 준다 — 이 기기에 남은 기록이 아니다.
    expect(screen.getByTestId('frg-answer-store').textContent).toContain('서울 성동구 성수동 1');
    expect(screen.queryByRole('button', { name: '시작하기' })).toBeNull();
  });

  it('상태를 못 읽으면 등록 질문을 열지 않고 다시 불러오기를 준다', () => {
    render(<FirstRunGuide status={null} industries={[]} entitlements={null} />);

    expect(screen.queryByRole('button', { name: '시작하기' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '다시 불러오기' }));
    expect(refresh).toHaveBeenCalledTimes(1);
  });
});

describe('위치 확인', () => {
  it('🔒 찾는 중이면 기존 간격으로 다시 조회하고, 상한 뒤에는 직접 찾기로 안내한다', async () => {
    vi.useFakeTimers();
    renderWith([store({ mapSearchAttempted: false })]);

    expect(screen.getByRole('status').textContent).toContain('위치를 찾고 있습니다');
    expect(screen.queryByLabelText('지도에서 직접 찾기')).toBeNull();

    for (let attempt = 0; attempt < MAP_POLL_MAX_ATTEMPTS; attempt += 1) {
      await act(async () => {
        vi.advanceTimersByTime(MAP_POLL_INTERVAL_MS);
      });
    }
    expect(refresh).toHaveBeenCalledTimes(MAP_POLL_MAX_ATTEMPTS);

    // 상한에 닿으면 더 두드리지 않는다.
    await act(async () => {
      vi.advanceTimersByTime(MAP_POLL_INTERVAL_MS * 3);
    });
    expect(refresh).toHaveBeenCalledTimes(MAP_POLL_MAX_ATTEMPTS);
    expect(screen.getByLabelText('지도에서 직접 찾기')).toBeTruthy();
  });

  it('후보를 고르면 기존 map-confirm 계약으로 보낸다', async () => {
    const calls = stubFetch();
    const candidate = { placeRef: 'p-9', name: '성수점', address: '서울 성동구 성수동 1', origin: 'AUTO_ADDRESS' };
    renderWith([store({ mapState: 'MATCH_SUGGESTED', candidates: [candidate] })]);

    fireEvent.click(screen.getByRole('button', { name: /^여기가 맞아요/ }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0]).toEqual({ url: '/api/onboarding/stores/s1/map-confirm', body: { placeRef: 'p-9' } });
    await waitFor(() => expect(refresh).toHaveBeenCalled());
  });

  it('🔒 후보를 고르기 전에 위치 확정을 되돌릴 수 없다고 말한다 — 업장 상세와 같은 문장이다 [R13]', () => {
    const candidate = { placeRef: 'p-9', name: '성수점', address: '서울 성동구 성수동 1', origin: 'AUTO_ADDRESS' };
    const found = renderWith([store({ mapState: 'MATCH_SUGGESTED', candidates: [candidate] })]);
    const warning = screen.getByText('위치를 확정하면 바꿀 수 없습니다. 주소를 확인하고 골라 주세요.');
    // 문장이 후보 버튼보다 앞에 있어야 누르기 전에 읽힌다.
    const button = screen.getByRole('button', { name: /^여기가 맞아요/ });
    expect(warning.compareDocumentPosition(button) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    found.unmount();

    renderWith([store({ mapState: 'MATCH_NOT_FOUND' })]);
    expect(screen.queryByText(/위치를 확정하면 바꿀 수 없습니다/)).toBeNull();
  });

  it('🔒 주소가 입력한 주소와 같은 후보에만 같다고 표시한다 [F12]', () => {
    const candidates = [
      { placeRef: 'p-1', name: '성수점', address: '서울 성동구 성수동 1', origin: 'AUTO_ADDRESS' },
      { placeRef: 'p-2', name: '성수점 2층', address: '서울 성동구 성수동 1-2', origin: 'AUTO_ADDRESS' },
    ];
    const { container } = renderWith([store({ mapState: 'MATCH_SUGGESTED', candidates })]);
    const items = [...container.querySelectorAll('.frg-candidates > li')];
    expect(items).toHaveLength(2);
    expect(items[0].textContent).toContain('입력한 주소와 같음');
    expect(items[1].textContent).not.toContain('입력한 주소와 같음');
  });

  it("🔒 매장 이름 뒤에 '이(가)'·'을(를)' 같은 조사 병기를 쓰지 않는다", () => {
    const candidate = { placeRef: 'p-1', name: '성수점', address: null, origin: 'AUTO_ADDRESS' };
    const found = renderWith([store({ mapState: 'MATCH_SUGGESTED', candidates: [candidate] })]);
    expect(found.container.textContent).toContain('성수점의 위치를 골라 주세요');
    found.unmount();

    const missing = renderWith([store({ mapState: 'MATCH_NOT_FOUND' })]);
    expect(missing.container.textContent).toContain('성수점의 위치를 찾지 못했습니다');
    expect(missing.container.textContent).not.toMatch(/이\(가\)|을\(를\)/);
    // 직접 찾기 검색어도 백엔드 상한(200자)을 넘겨 적을 수 없다.
    expect((screen.getByLabelText('지도에서 직접 찾기') as HTMLInputElement).maxLength).toBe(200);
  });

  it('후보 버튼 이름은 보이는 글자로 시작하고 후보 이름을 담는다', () => {
    const candidates = [
      { placeRef: 'p-1', name: '성수점', address: '서울 성동구 성수동 1', origin: 'AUTO_ADDRESS' },
      { placeRef: 'p-2', name: '성수점 2층', address: '서울 성동구 성수동 1-2', origin: 'AUTO_ADDRESS' },
    ];
    renderWith([store({ mapState: 'MATCH_SUGGESTED', candidates })]);

    const names = screen.getAllByRole('button', { name: /^여기가 맞아요/ }).map((button) => button.textContent);
    expect(names).toEqual([expect.stringContaining('성수점'), expect.stringContaining('성수점 2층')]);
    expect(new Set(names).size).toBe(2);
  });

  it('🔒 위치 확정이 실패하면 알림으로 포커스를 옮긴다', async () => {
    stubFetch(false);
    const candidate = { placeRef: 'p-9', name: '성수점', address: '서울 성동구 성수동 1', origin: 'AUTO_ADDRESS' };
    renderWith([store({ mapState: 'MATCH_SUGGESTED', candidates: [candidate] })]);

    fireEvent.click(screen.getByRole('button', { name: /^여기가 맞아요/ }));
    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain('위치를 확정하지 못했습니다');
    await waitFor(() => expect(document.activeElement).toBe(alert));
  });

  it('후보가 없으면 직접 찾기를 기존 map-search 계약으로 보낸다', async () => {
    const calls = stubFetch();
    renderWith([store()]);

    fireEvent.change(screen.getByLabelText('지도에서 직접 찾기'), { target: { value: '성수점' } });
    fireEvent.click(screen.getByRole('button', { name: '찾기' }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0]).toEqual({ url: '/api/onboarding/stores/s1/map-search', body: { query: '성수점' } });
  });

  it('실패하면 이유를 알린다', async () => {
    stubFetch(false);
    renderWith([store()]);

    fireEvent.change(screen.getByLabelText('지도에서 직접 찾기'), { target: { value: '성수점' } });
    fireEvent.click(screen.getByRole('button', { name: '찾기' }));

    expect((await screen.findByRole('alert')).textContent).toContain('검색하지 못했습니다');
  });

  it('나중에 확인할게요는 위치 확인이 등록 확정 전에 필요하다고 함께 말한다', () => {
    renderWith([store()]);
    const later = screen.getByRole('button', { name: '나중에 확인할게요' });
    const hint = document.getElementById(later.getAttribute('aria-describedby') ?? '');
    expect(hint?.textContent).toContain('등록을 확정하기 전에');
  });

  it('나중에 확인할게요를 고르면 다음 할 일로 넘어가고, 위치가 필요하다고 말한다', () => {
    renderWith([store()]);
    fireEvent.click(screen.getByRole('button', { name: '나중에 확인할게요' }));

    expect(screen.getByRole('heading', { name: '등록 확정까지 남은 일' })).toBeTruthy();
    expect(screen.getByTestId('frg-need-location').textContent).toContain('필요');
    expect(screen.queryByRole('button', { name: '등록 확정' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '위치 확인으로 돌아가기' }));
    expect(screen.getByRole('heading', { name: '지도 위치 확인' })).toBeTruthy();
  });
});

describe('열리는 기능과 다음 할 일', () => {
  it('🔒 결제가 없으면 확정 버튼 대신 결제 등록으로 안내한다', () => {
    renderWith([store(CONFIRMED)]);

    expect(screen.getByText('5단계 중 5단계')).toBeTruthy();
    expect(screen.getByTestId('frg-need-location').textContent).toContain('완료');
    expect(screen.getByTestId('frg-need-payment').textContent).toContain('필요');
    expect(screen.queryByRole('button', { name: '등록 확정' })).toBeNull();
    expect(screen.getByRole('link', { name: '결제 등록하기' }).getAttribute('href')).toBe(
      '/settings/billing',
    );
  });

  it('위치와 결제가 모두 있으면 기존 commit 계약으로 확정한다', async () => {
    const calls = stubFetch();
    renderWith([store(CONFIRMED)], 'PAYMENT_ACTIVE');

    fireEvent.click(screen.getByRole('button', { name: '등록 확정' }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].url).toBe('/api/onboarding/stores/s1/commit');
    await waitFor(() => expect(refresh).toHaveBeenCalled());
  });

  it('직원 초대와 오늘 화면으로 가는 길이 있다 [C4]', () => {
    renderWith([store(CONFIRMED)]);

    expect(screen.getByRole('link', { name: '직원 초대하기' }).getAttribute('href')).toBe(
      '/settings/members',
    );
    expect(screen.getByRole('link', { name: '오늘 화면으로' }).getAttribute('href')).toBe('/today');
  });

  it.each([
    ['위치와 결제가 모두 없을 때', [store()], 'PAYMENT_NONE', '위치 확인으로 돌아가기'],
    ['결제만 없을 때', [store(CONFIRMED)], 'PAYMENT_NONE', '결제 등록하기'],
    ['모두 준비됐을 때', [store(CONFIRMED)], 'PAYMENT_ACTIVE', '등록 확정'],
  ])('%s 지금 할 일 하나만 주요 버튼이고, 조작은 4개 이하다', (_case, stores, billing, primary) => {
    const { container } = renderWith(stores, billing);
    if (!stores[0].mapPlaceRef) fireEvent.click(screen.getByRole('button', { name: '나중에 확인할게요' }));

    const primaries = [...container.querySelectorAll('.frg .intro-cta--primary')];
    expect(primaries.map((element) => element.textContent)).toEqual([primary]);
    expect(container.querySelectorAll('.frg a[href], .frg button').length).toBeLessThanOrEqual(4);
    // 🔒 등록 확정 전의 다른 길은 글자 링크다 — 주요 버튼과 무게를 겨루지 않는다.
    expect(screen.getByRole('link', { name: '직원 초대하기' }).classList.contains('intro-cta')).toBe(false);
    expect(screen.getByRole('link', { name: '오늘 화면으로' }).classList.contains('intro-cta')).toBe(false);
  });

  it('기능 상태는 서버 값 그대로 보여 준다', () => {
    render(
      <FirstRunGuide
        status={status([store(CONFIRMED)])}
        industries={[]}
        entitlements={[
          { feature: 'F05', state: 'LOCKED_PAYMENT' },
          { feature: 'F09', state: 'UNLOCKED' },
        ]}
      />,
    );

    const items = screen.getAllByRole('listitem').filter((item) => item.closest('[data-testid="frg-features"]'));
    expect(items.map((item) => item.textContent)).toEqual([
      expect.stringContaining('사고 현황'),
      expect.stringContaining('마진 분석'),
    ]);
    expect(items[0].textContent).toContain('지금 열림');
    expect(items[1].textContent).toContain('결제를 등록하면 열립니다');
  });

  it('🔒 기능 상태를 못 읽으면 열린 것처럼 그리지 않는다', () => {
    renderWith([store(CONFIRMED)]);

    expect(screen.getByText(/기능 상태를 지금 확인하지 못했습니다/)).toBeTruthy();
    expect(screen.queryByText('지금 열림')).toBeNull();
  });

  it('모든 매장이 등록을 마쳤으면 오늘 화면으로 안내한다', () => {
    renderWith([store({ ...CONFIRMED, onboardingState: 'STORE_ACTIVE' })]);

    expect(screen.getByRole('heading', { name: '등록을 마쳤습니다' })).toBeTruthy();
    expect(screen.getByRole('link', { name: '오늘 화면으로' }).getAttribute('href')).toBe('/today');
  });
});
