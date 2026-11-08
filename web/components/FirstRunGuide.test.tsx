/**
 * 첫 진입 단계형 안내 — 질문과 매장 등록 (PLAN_74 Phase 2).
 *
 * 🔒 재는 것: (1) 한 번에 질문 1개만 보이는가, (2) 답이 사용자 말풍선으로 남고 다음 질문으로
 *    포커스가 가는가, (3) 등록 요청 본문이 기존 보드와 같은 계약인가, (4) 비슷한 매장이 있으면
 *    **'별도 매장'만 1번 다시 보내고 '같은 매장'은 보내지 않는가**(서버는 묻기만 하고 아직
 *    만들지 않았다, PLAN_75),
 *    (5) 실패해도 입력이 남는가, (6) 등록 전에는 이전 답을 고칠 수 있는가.
 *    jsdom 에는 레이아웃이 없다. 좁은 화면의 넘침은 E2E 캡처가 본다.
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { OnboardingStatus } from '@/lib/onboarding-status';

import { FirstRunGuide } from './FirstRunGuide';

const refresh = vi.fn();
vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh }) }));

afterEach(() => {
  vi.unstubAllGlobals();
  refresh.mockReset();
});

const TRIAL: OnboardingStatus = {
  workspaceState: 'WORKSPACE_TRIAL',
  ddayAt: '2026-11-12T00:00:00+09:00',
  daysRemaining: 14,
  billingState: 'PAYMENT_NONE',
  billableStores: 0,
  stores: [],
};

const CAFE = [{ value: 'cafe', label: '카페' }];

type Call = { url: string; body: Record<string, unknown> };

function stubFetch(
  response: { ok?: boolean; status?: number; payload?: unknown } = {},
): Call[] {
  const calls: Call[] = [];
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    calls.push({ url, body: JSON.parse(String(init.body ?? '{}')) });
    return {
      ok: response.ok ?? true,
      status: response.status ?? 200,
      json: async () => response.payload ?? { store: { id: 's1' }, similar: [] },
    } as Response;
  });
  return calls;
}

function renderGuide(industries = CAFE) {
  return render(<FirstRunGuide status={TRIAL} industries={industries} entitlements={null} />);
}

function answer(label: string, value: string) {
  const input = screen.getByLabelText(label);
  fireEvent.change(input, { target: { value } });
  fireEvent.submit(input.closest('form')!);
}

function reachAddress() {
  renderGuide();
  fireEvent.click(screen.getByRole('button', { name: '시작하기' }));
  answer('가게 이름', ' 성수점 ');
}

describe('첫 화면', () => {
  it('매니저 인사 1개와 시작·건너뛰기만 있다', () => {
    renderGuide();

    expect(screen.getByText('5단계 중 1단계')).toBeTruthy();
    expect(screen.getByText(/가게 등록부터 함께 진행하겠습니다/)).toBeTruthy();
    expect(screen.getByRole('button', { name: '시작하기' })).toBeTruthy();
    expect(screen.getByRole('link', { name: '나중에 할게요' }).getAttribute('href')).toBe('/today');
    // 🔒 질문은 아직 하나도 열리지 않았다.
    expect(screen.queryByLabelText('가게 이름')).toBeNull();
  });

  it('인사에서 매장 등록이 결제 뒤에 확정된다는 사실을 먼저 말한다', () => {
    renderGuide();
    expect(screen.getByText('매장 등록은 결제를 등록한 뒤 확정할 수 있습니다.')).toBeTruthy();
  });

  it('매니저 그림은 머리글이 아니라 말풍선 옆에 있다', () => {
    const { container } = renderGuide();
    expect(container.querySelector('.frg-head .frg-avatar')).toBeNull();
    expect(container.querySelector('.frg-say > .frg-avatar + .frg-turn')).not.toBeNull();
  });
});

describe('가게 이름 질문', () => {
  it('답을 보내면 사용자 말풍선으로 남고, 주소 질문으로 포커스가 간다', () => {
    reachAddress();

    expect(screen.getByText('5단계 중 3단계')).toBeTruthy();
    expect(screen.getByTestId('frg-answer-name').textContent).toContain('성수점');
    // 🔒 이전 질문의 입력칸은 사라진다 — 한 번에 하나만 묻는다.
    expect(screen.queryByLabelText('가게 이름')).toBeNull();
    expect(document.activeElement).toBe(screen.getByLabelText('주소'));
  });

  it('빈 이름은 넘어가지 않고 이유를 말한다', () => {
    renderGuide();
    fireEvent.click(screen.getByRole('button', { name: '시작하기' }));
    answer('가게 이름', '   ');

    expect(screen.getByText('가게 이름을 적어 주세요.')).toBeTruthy();
    expect(screen.getByLabelText('가게 이름')).toBeTruthy();
    expect(screen.queryByLabelText('주소')).toBeNull();
  });

  it('🔒 빈 칸으로 넘어가려 하면 그 칸으로 포커스를 옮기고, 칸이 오류 문장을 설명으로 갖는다', () => {
    renderGuide();
    fireEvent.click(screen.getByRole('button', { name: '시작하기' }));
    fireEvent.click(screen.getByRole('button', { name: '다음' }));
    const input = screen.getByLabelText('가게 이름');
    // 포커스가 누른 버튼에 남으면 읽기 프로그램 사용자는 멈춘 줄 안다(critique E03 문제 2).
    expect(document.activeElement).toBe(input);
    expect(input.getAttribute('aria-invalid')).toBe('true');
    expect(document.getElementById(input.getAttribute('aria-describedby')!)?.textContent).toBe('가게 이름을 적어 주세요.');
  });

  it('🔒 입력칸에서 Enter 로 빈 칸을 제출해도 오류가 알림으로 나온다 [R15]', () => {
    renderGuide();
    fireEvent.click(screen.getByRole('button', { name: '시작하기' }));
    // Enter 제출은 포커스가 이미 입력칸이라 포커스 이동이 읽기 계기가 되지 못한다.
    fireEvent.submit(screen.getByLabelText('가게 이름').closest('form')!);
    expect(screen.getByRole('alert').textContent).toBe('가게 이름을 적어 주세요.');
  });

  it('🔒 이름과 주소는 백엔드 상한(200·500자)을 넘겨 적을 수 없다', () => {
    reachAddress();
    expect((screen.getByLabelText('주소') as HTMLInputElement).maxLength).toBe(500);
    fireEvent.click(screen.getByRole('button', { name: '가게 이름 수정' }));
    expect((screen.getByLabelText('가게 이름') as HTMLInputElement).maxLength).toBe(200);
  });

  it('등록 전에는 이전 답을 고칠 수 있다', () => {
    reachAddress();
    fireEvent.click(screen.getByRole('button', { name: '가게 이름 수정' }));

    const input = screen.getByLabelText('가게 이름') as HTMLInputElement;
    expect(input.value).toBe('성수점');
    expect(screen.getByText('5단계 중 2단계')).toBeTruthy();
  });
});

describe('주소 질문과 등록', () => {
  it('기존 보드와 같은 본문으로 등록한다 — 고른 업종만 bizType 으로 간다', async () => {
    const calls = stubFetch();
    reachAddress();
    fireEvent.change(screen.getByLabelText('업종 (선택)'), { target: { value: 'cafe' } });
    answer('주소', ' 서울 성동구 성수동 1 ');

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].url).toBe('/api/onboarding/stores');
    expect(calls[0].body).toEqual({ name: '성수점', address: '서울 성동구 성수동 1', bizType: 'cafe' });
    await waitFor(() => expect(refresh).toHaveBeenCalled());
  });

  it("등록을 마치면 '을(를)' 병기 없이 등록했다고 말한다", async () => {
    stubFetch();
    reachAddress();
    answer('주소', '서울 성동구 성수동 1');
    await screen.findByText('성수점 매장을 추가했습니다. 지도에서 위치를 찾고 있습니다.');
  });

  it("🔒 매장을 만드는 버튼은 '등록'이 아니라 '매장 추가'라고 부른다 — 결제 등록·등록 확정과 구별한다", () => {
    reachAddress();
    expect(screen.getByRole('button', { name: '매장 추가하기' })).toBeTruthy();
    expect(screen.queryByRole('button', { name: '등록하기' })).toBeNull();
  });

  it('🔒 매장 추가 버튼 바로 앞에서 고지의 핵심 사실을 다시 말하고, 버튼의 설명으로 잇는다 [C3-a]', () => {
    reachAddress();
    const button = screen.getByRole('button', { name: '매장 추가하기' });
    const notice = document.getElementById('frg-legal-notice')!;
    expect(notice.textContent).toContain('체험용 임시 공간');
    expect(notice.textContent).toContain('법적 명의나 관리 권한을 부여하지 않습니다');
    expect(button.getAttribute('aria-describedby')).toBe('frg-legal-notice');
    expect(notice.compareDocumentPosition(button) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    // 🔒 고지는 실패 알림이 아니다 — 알림의 이름(`frg-notice`)과 역할을 빌려 쓰지 않는다.
    expect(notice.classList.contains('frg-notice')).toBe(false);
    expect(notice.getAttribute('role')).toBeNull();
  });

  it('업종을 고르지 않으면 bizType 키를 보내지 않는다', async () => {
    const calls = stubFetch();
    reachAddress();
    answer('주소', '서울 성동구 성수동 1');

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].body).toEqual({ name: '성수점', address: '서울 성동구 성수동 1' });
  });

  it('업종 선택지가 없으면 업종 칸을 그리지 않는다', () => {
    render(<FirstRunGuide status={TRIAL} industries={[]} entitlements={null} />);
    fireEvent.click(screen.getByRole('button', { name: '시작하기' }));
    answer('가게 이름', '성수점');

    expect(screen.queryByLabelText('업종 (선택)')).toBeNull();
  });

  it('빈 주소는 요청하지 않는다', () => {
    const calls = stubFetch();
    reachAddress();
    answer('주소', ' ');

    expect(screen.getByText('주소를 적어 주세요.')).toBeTruthy();
    expect(calls).toHaveLength(0);
  });

  it('실패하면 이유를 알리고 입력을 남긴다', async () => {
    stubFetch({ ok: false, status: 503, payload: { detail: 'down' } });
    reachAddress();
    answer('주소', '서울 성동구 성수동 1');

    expect(await screen.findByRole('alert')).toBeTruthy();
    expect(screen.getByRole('alert').textContent).toContain('매장을 추가하지 못했습니다');
    expect((screen.getByLabelText('주소') as HTMLInputElement).value).toBe('서울 성동구 성수동 1');
    expect(refresh).not.toHaveBeenCalled();
  });

  it('🔒 실패 알림으로 포커스를 옮기고, 알림을 낭독 영역 안에 겹쳐 두지 않는다', async () => {
    stubFetch({ ok: false, status: 503, payload: { detail: 'down' } });
    reachAddress();
    answer('주소', '서울 성동구 성수동 1');

    const alert = await screen.findByRole('alert');
    await waitFor(() => expect(document.activeElement).toBe(alert));
    expect(alert.closest('[aria-live]')).toBeNull();
  });
});

describe('비슷한 매장', () => {
  const similar = [{ id: 'old', name: '성수점', address: '서울 성동구 성수동 1' }];

  // 🔒 후보가 있으면 서버는 아직 매장을 만들지 않았다(PLAN_75) — 응답의 store 가 null 이다.
  function stubAsked(): Call[] {
    const calls: Call[] = [];
    vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
      const body = JSON.parse(String(init.body ?? '{}'));
      calls.push({ url, body });
      const payload = body.confirmedDistinct ? { store: { id: 's2' }, similar: [] } : { store: null, similar };
      return { ok: true, status: 200, json: async () => payload } as Response;
    });
    return calls;
  }

  it('후보만 오면 매장을 추가했다고 말하지 않고 한 번 묻는다', async () => {
    stubAsked();
    reachAddress();
    answer('주소', '서울 성동구 성수동 1');

    const dialog = await screen.findByRole('alertdialog', { name: '이미 등록한 매장인가요?' });
    expect(dialog.textContent).toContain('서울 성동구 성수동 1');
    expect(screen.queryByText(/매장을 추가했습니다/)).toBeNull();
  });

  it('🔒 별도 매장이면 그때 한 번만 다시 요청해 매장을 추가한다', async () => {
    const calls = stubAsked();
    reachAddress();
    answer('주소', '서울 성동구 성수동 1');
    await screen.findByRole('alertdialog');

    // 첫 요청이 끝날 때까지 버튼은 잠겨 있다 — 두 번 보내지 않게 하는 장치다.
    const distinct = screen.getByRole('button', { name: '아니요, 별도 매장입니다' }) as HTMLButtonElement;
    await waitFor(() => expect(distinct.disabled).toBe(false));
    fireEvent.click(distinct);

    await screen.findByText('성수점 매장을 추가했습니다. 지도에서 위치를 찾고 있습니다.');
    expect(calls).toHaveLength(2);
    expect(calls[1].body).toEqual({ name: '성수점', address: '서울 성동구 성수동 1', confirmedDistinct: true });
    expect(screen.queryByRole('alertdialog')).toBeNull();
  });

  it('🔒 두 선택지는 같은 무게다 — 새 매장을 만드는 쪽을 주요 버튼으로 권하지 않는다 [R7]', async () => {
    stubAsked();
    reachAddress();
    answer('주소', '서울 성동구 성수동 1');
    const dialog = await screen.findByRole('alertdialog');
    const buttons = within(dialog).getAllByRole('button');
    expect(buttons.map((button) => button.textContent?.trim())).toEqual(['네, 같은 매장입니다', '아니요, 별도 매장입니다']);
    for (const button of buttons) expect(button.className).toBe('');
  });

  it('🔒 같은 매장이면 다시 요청하지 않고, 새 매장을 만들지 않았다고 말한다', async () => {
    const calls = stubAsked();
    reachAddress();
    answer('주소', '서울 성동구 성수동 1');
    await screen.findByRole('alertdialog');

    fireEvent.click(screen.getByRole('button', { name: '네, 같은 매장입니다' }));

    expect(screen.getByText(/새 매장은 만들지 않았습니다/)).toBeTruthy();
    expect(screen.getByRole('link', { name: '등록 진행으로 가기' }).getAttribute('href')).toBe(
      '/onboarding',
    );
    expect(calls).toHaveLength(1);
  });
});
