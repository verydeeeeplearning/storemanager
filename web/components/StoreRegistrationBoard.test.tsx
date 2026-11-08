/**
 * 등록 진행 보드 — 매장 행의 단계·결과·이름 (2026-10-29 첫 진입 화면 개선 I13~I16).
 *
 * 🔒 재는 것: (1) 매장 행마다 등록 3단계와 현재 단계가 보이는가, (2) 결과와 오류가 행동한
 *    매장 행 안에 매장 이름과 함께 나오는가, (3) 한 매장을 처리하는 동안 다른 매장을 막지
 *    않는가(`31` §2), (4) 버튼만 훑어도 어느 매장의 버튼인지 구별되는가.
 *    jsdom 에는 레이아웃이 없다. 첫 화면 위치와 캐릭터 겹침은 브라우저 측정이 본다.
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { OnboardingStore } from '@/lib/onboarding-status';

import { StoreRegistrationBoard } from './StoreRegistrationBoard';

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: () => {} }) }));

afterEach(() => {
  vi.unstubAllGlobals();
});

function candidate(placeRef: string, name: string) {
  return { placeRef, name, address: '서울 성동구 성수동 1', origin: 'AUTO_ADDRESS' };
}

function store(id: string, name: string, patch: Partial<OnboardingStore> = {}): OnboardingStore {
  return {
    id,
    name,
    address: '서울 성동구 성수동 1',
    mapState: 'MATCH_SUGGESTED',
    onboardingState: 'STORE_DRAFT',
    mapPlaceRef: null,
    candidates: [],
    mapSearchAttempted: true,
    ...patch,
  };
}

const SEONGSU = store('s1', '성수점', {
  candidates: [candidate('p-1', '성수점 후보 1'), candidate('p-2', '성수점 후보 2')],
});
const HANNAM = store('s2', '한남점', {
  mapState: 'MATCH_CONFIRMED',
  mapPlaceRef: 'p-9',
  candidates: [candidate('p-9', '한남점 후보 1'), candidate('p-8', '한남점 후보 2')],
});
const HAPJEONG = store('s3', '합정점', {
  candidates: [candidate('p-7', '합정점 후보 1'), candidate('p-6', '합정점 후보 2')],
});

function row(name: string) {
  return screen.getByRole('link', { name }).closest('li.reg-row') as HTMLElement;
}

function renderBoard(stores: OnboardingStore[] = [SEONGSU, HANNAM]) {
  return render(<StoreRegistrationBoard stores={stores} paid={false} industries={[]} />);
}

describe('매장 행의 등록 단계', () => {
  it('행마다 위치·결제·확정 3단계가 있고 현재 단계가 하나 표시된다', () => {
    renderBoard();
    for (const name of ['성수점', '한남점']) {
      expect(row(name).querySelectorAll('ol.reg-steps > li')).toHaveLength(3);
      expect(row(name).querySelectorAll('[aria-current="step"]')).toHaveLength(1);
    }
    expect(row('성수점').querySelector('[aria-current="step"]')?.textContent).toContain('위치 확정');
    expect(row('한남점').querySelector('[aria-current="step"]')?.textContent).toContain('결제 등록');
  });

  it('결제가 남은 매장은 막힌 확정 버튼 옆에서 같은 화면의 결제 영역으로 가는 길을 준다', () => {
    renderBoard();
    // 단계 목록의 '결제 등록' 도 같은 곳으로 간다(아래 '결제 단계의 위치'). 여기서는 버튼 옆 안내를 본다.
    const link = within(row('한남점')).getByRole('link', { name: '결제 등록으로 이동, 한남점' });
    expect(link.getAttribute('href')).toBe('#billing-title');
  });
});

describe('위치 확정 뒤 (webapp-upgrade R41·R16)', () => {
  it('🔒 위치를 확정한 매장은 후보 버튼과 검색을 그리지 않고, 고른 위치를 사실로 남긴다', () => {
    renderBoard();
    const scope = within(row('한남점'));
    // 지도 상태표에 확정 뒤로 가는 전이가 없다 — 눌러도 서버가 거절할 조작은 그리지 않는다.
    expect(scope.queryAllByRole('button', { name: /^여기가 맞아요/ })).toHaveLength(0);
    expect(scope.queryByRole('button', { name: /^찾기/ })).toBeNull();
    expect(row('한남점').textContent).toContain('지도 위치를 확정했습니다. 고른 위치는 한남점 후보 1(서울 성동구 성수동 1)입니다.');
    // 아직 고르는 매장은 그대로 고를 수 있다.
    expect(within(row('성수점')).getAllByRole('button', { name: /^여기가 맞아요/ })).toHaveLength(2);
  });

  it('🔒 주소가 입력한 주소와 같은 후보에만 같다고 표시한다 [F12]', () => {
    const mixed = store('s9', '망원점', {
      candidates: [
        candidate('p-same', '망원점 후보 1'),
        { placeRef: 'p-other', name: '망원점 후보 2', address: '서울 마포구 망원동 2', origin: 'AUTO_ADDRESS' },
      ],
    });
    renderBoard([mixed]);
    const items = [...row('망원점').querySelectorAll('.reg-candidates > li')];
    expect(items).toHaveLength(2);
    expect(items[0].textContent).toContain('입력한 주소와 같음');
    expect(items[1].textContent).not.toContain('입력한 주소와 같음');
  });

  it('🔒 후보 바로 위에 입력한 주소를 후보 주소와 같은 줄 모양으로 다시 보여 준다 — 업장 상세와 같다 [R12]', () => {
    renderBoard();
    const seongsu = row('성수점');
    const entered = within(seongsu).getByText(/^입력한 주소:/);
    expect(entered.textContent).toBe('입력한 주소: 서울 성동구 성수동 1');
    expect(entered.classList.contains('reg-entered')).toBe(true);
    expect(entered.nextElementSibling?.classList.contains('reg-candidates')).toBe(true);
    // 고를 후보가 없는 매장(위치를 확정한 매장)에는 견줄 줄도 없다.
    expect(within(row('한남점')).queryByText(/^입력한 주소:/)).toBeNull();
  });

  it('주소를 적지 않은 매장은 후보가 있어도 입력한 주소 줄을 그리지 않는다 [R12]', () => {
    renderBoard([store('s8', '연남점', { address: null, candidates: [candidate('p-5', '연남점 후보 1')] })]);
    expect(within(row('연남점')).queryByText(/^입력한 주소:/)).toBeNull();
  });

  it('🔒 후보를 고르기 전에 위치 확정을 되돌릴 수 없다고 말한다 — 업장 상세와 같은 문장이다 [R14]', () => {
    renderBoard();
    const warning = '위치를 확정하면 바꿀 수 없습니다. 주소를 확인하고 골라 주세요.';
    expect(row('성수점').textContent).toContain(warning);
    // 이미 확정한 매장에는 고를 후보가 없으므로 말하지 않는다.
    expect(row('한남점').textContent).not.toContain(warning);
  });

  it('🔒 확정에 실패한 매장은 배지가 지도 상태가 아니라 확정 실패이고, 사유는 본문색 행동 안내다', () => {
    const failed = store('s5', '망원점', {
      mapState: 'MATCH_CONFIRMED',
      mapPlaceRef: 'p-5',
      onboardingState: 'STORE_FAILED_RETRYABLE',
      candidates: [candidate('p-5', '망원점 후보 1')],
    });
    renderBoard([failed]);
    const badge = row('망원점').querySelector('.reg-row-head .state-badge')!;
    expect(badge.textContent).toBe('확정 실패');
    expect(badge.classList.contains('state-badge--error')).toBe(true);
    const reason = within(row('망원점')).getByText(/등록 확정에 실패했습니다/);
    expect(reason.classList.contains('reg-next')).toBe(true);
  });

  it('🔒 좌표 참조가 빈 확정 매장도 업장 상세처럼 결제 뒤 등록을 확정할 수 있다', () => {
    const orphan = store('s4', '연남점', { mapState: 'MATCH_CONFIRMED', mapPlaceRef: null });
    render(<StoreRegistrationBoard stores={[orphan]} paid industries={[]} />);
    const commit = within(row('연남점')).getByRole('button', { name: /^등록 확정/ }) as HTMLButtonElement;
    expect(commit.disabled).toBe(false);
    expect(row('연남점').querySelector('[aria-current="step"]')?.textContent).toContain('등록 확정');
  });
});

describe('보드 순서', () => {
  it('확인할 매장이 있으면 매장 목록을 새 매장 폼보다 앞에 둔다', () => {
    const { container } = renderBoard();
    const order = [...container.querySelectorAll('section')].map((section) => section.className);
    expect(order.indexOf('reg-stores')).toBeLessThan(order.indexOf('reg-form'));
  });

  it('매장이 없으면 폼이 먼저다', () => {
    const { container } = renderBoard([]);
    const order = [...container.querySelectorAll('section')].map((section) => section.className);
    expect(order.indexOf('reg-form')).toBeLessThan(order.indexOf('reg-stores'));
  });
});

describe('버튼 이름과 글자', () => {
  it('후보·찾기·확정 버튼은 보이는 글자로 시작하고 매장 이름을 담는다', () => {
    renderBoard();
    const scope = within(row('성수점'));
    const choose = scope.getAllByRole('button', { name: /^여기가 맞아요/ });
    expect(choose[0].textContent).toContain('성수점');
    expect(choose[0].textContent).toContain('성수점 후보 1');
    expect(scope.getByRole('button', { name: /^찾기/ }).textContent).toContain('성수점');
    expect(scope.getByRole('button', { name: /^등록 확정/ }).textContent).toContain('성수점');
  });

  it("'을(를)' 같은 조사 병기를 쓰지 않는다", () => {
    const { container } = renderBoard([]);
    expect(container.textContent).toContain('적어 주세요');
    expect(container.textContent).not.toContain('을(를)');
  });
});

describe('결제 단계의 위치', () => {
  it('🔒 확인할 매장이 있으면 결제 영역이 매장 목록 바로 뒤, 새 매장 폼보다 앞에 온다', () => {
    render(
      <StoreRegistrationBoard
        stores={[SEONGSU]}
        paid={false}
        industries={[]}
        billing={<section aria-label="결제 영역" />}
      />,
    );
    const list = screen.getByRole('region', { name: '등록 중인 매장' });
    const billing = screen.getByRole('region', { name: '결제 영역' });
    const form = screen.getByRole('region', { name: '매장 추가' });
    expect(list.compareDocumentPosition(billing) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(billing.compareDocumentPosition(form) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('결제가 남았으면 단계 목록의 결제 등록이 결제 영역으로 가는 링크다', () => {
    renderBoard([SEONGSU]);
    // 매장마다 같은 링크가 반복되므로 목록과 링크 이름에 매장 이름이 붙는다.
    const steps = within(row('성수점')).getByRole('list', { name: '성수점 등록 단계' });
    expect(within(steps).getByRole('link', { name: '결제 등록, 성수점' }).getAttribute('href')).toBe('#billing-title');
  });
});

describe('행동 안내', () => {
  it('🔒 버튼을 막는 이유는 흐린 보조 글자가 아니라 본문색 행동 안내로 보인다(계획 I2)', () => {
    const { container } = renderBoard();
    const hints = [...container.querySelectorAll('[id^="reg-commit-hint-"], #reg-cta-missing')];
    expect(hints.length).toBeGreaterThan(1);
    for (const hint of hints) expect(hint.classList.contains('reg-next')).toBe(true);
  });
});

describe('입력 길이', () => {
  it('🔒 상호·주소·검색어는 백엔드 상한(200·500·200자)을 넘겨 적을 수 없다', () => {
    const { container } = renderBoard();
    const [name, address] = container.querySelectorAll<HTMLInputElement>('.reg-fields input');
    expect(name.maxLength).toBe(200);
    expect(address.maxLength).toBe(500);
    const [search] = within(row('성수점')).getAllByRole<HTMLInputElement>('textbox');
    expect(search.maxLength).toBe(200);
  });
});

describe('매장별 결과와 오류', () => {
  it('행 동작이 실패하면 그 매장 행 안에 매장 이름과 함께 알린다', async () => {
    vi.stubGlobal('fetch', async () => ({ ok: false, status: 503, json: async () => ({}) }) as Response);
    renderBoard();

    fireEvent.click(within(row('성수점')).getAllByRole('button', { name: /^여기가 맞아요/ })[0]);

    const alert = await within(row('성수점')).findByRole('alert');
    expect(alert.textContent).toContain('성수점');
    expect(alert.textContent).toContain('위치를 확정하지 못했습니다');
    expect(within(row('한남점')).queryByRole('alert')).toBeNull();
  });

  it('🔒 한 매장을 처리하는 동안 다른 매장의 버튼은 잠그지 않는다', async () => {
    let release: (value: Response) => void = () => {};
    vi.stubGlobal('fetch', () => new Promise<Response>((resolve) => { release = resolve; }));
    // 다른 매장도 아직 위치를 고르는 중이어야 비교할 버튼이 있다 — 확정한 매장은 후보 버튼을 그리지 않는다.
    renderBoard([SEONGSU, HAPJEONG]);

    const [first, second] = within(row('성수점')).getAllByRole('button', { name: /^여기가 맞아요/ });
    fireEvent.click(first);

    await waitFor(() => expect(first.textContent).toContain('확정하는 중'));
    expect((second as HTMLButtonElement).disabled).toBe(true);
    for (const button of within(row('합정점')).getAllByRole('button', { name: /^여기가 맞아요/ })) {
      expect((button as HTMLButtonElement).disabled).toBe(false);
    }
    release({ ok: true, status: 200, json: async () => ({}) } as Response);
  });

  it('🔒 비슷한 매장 질문의 두 선택지는 같은 무게다 — 새 과금 대상을 만드는 쪽을 권하지 않는다 [R8]', async () => {
    vi.stubGlobal('fetch', async () => ({ ok: true, status: 200,
      json: async () => ({ store: null, similar: [{ id: 'x', name: '연남점', address: '서울 마포구 연남동 2', reason: 'same_address' }] }) }) as Response);
    renderBoard([]);
    fireEvent.change(screen.getByLabelText('상호'), { target: { value: '연남점' } });
    fireEvent.change(screen.getByLabelText('주소'), { target: { value: '서울 마포구 연남동 2' } });
    fireEvent.click(screen.getByRole('button', { name: '매장 추가' }));

    const dialog = await screen.findByRole('alertdialog', { name: '이미 등록한 매장인가요?' });
    const buttons = within(dialog).getAllByRole('button');
    expect(buttons.map((button) => button.textContent?.trim())).toEqual(['네, 같은 매장입니다', '아니요, 별도 매장입니다']);
    for (const button of buttons) expect(button.className).toBe('');
  });

  it('새 매장 폼의 오류는 폼 안에 알린다', async () => {
    vi.stubGlobal('fetch', async () => ({ ok: false, status: 503, json: async () => ({}) }) as Response);
    renderBoard([]);
    fireEvent.change(screen.getByLabelText('상호'), { target: { value: '연남점' } });
    fireEvent.change(screen.getByLabelText('주소'), { target: { value: '서울 마포구 연남동 2' } });
    fireEvent.click(screen.getByRole('button', { name: '매장 추가' }));

    const form = screen.getByRole('region', { name: '매장 추가' });
    expect((await within(form).findByRole('alert')).textContent).toContain('매장을 추가하지 못했습니다');
  });
});
