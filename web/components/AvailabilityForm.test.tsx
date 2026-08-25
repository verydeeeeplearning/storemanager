/**
 * 근무 가능 입력 폼의 **렌더와 제출** (PLAN_54 C6 Phase 3 · x4 하네스).
 *
 * 🔴 이 폼이 생기기 전까지 `PUT …/availability/me` 는 소비자가 0건이었다 — 첫 소비자가
 *    결함을 다 떠안는 자리이므로 갈래를 여기서 못박는다.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { AvailabilityForm } from './AvailabilityForm';
import type { StaffAvailability } from '@/lib/staff-schedule';

const CYCLE = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';

function availability(overrides: Partial<StaffAvailability> = {}): StaffAvailability {
  return {
    cycleId: CYCLE,
    weekStart: '2026-07-13',
    timezone: 'Asia/Seoul',
    inputDeadline: null,
    version: 0,
    available: [],
    unavailable: [],
    ...overrides,
  };
}

function stubFetch(status: number) {
  const calls: { url: string; init?: RequestInit }[] = [];
  vi.stubGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ url: String(input), init });
    return { ok: status >= 200 && status < 300, status, json: async () => ({}) };
  });
  return calls;
}

function chooseAvailable(dayIndex = 1) {
  const selects = screen.getAllByRole('combobox');
  fireEvent.change(selects[dayIndex], { target: { value: 'available' } });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('AvailabilityForm', () => {
  it('주간 7일을 그리고 아직 낸 적이 없다고 말한다', () => {
    render(<AvailabilityForm availability={availability()} onSubmitted={() => {}} />);
    expect(screen.getAllByRole('combobox')).toHaveLength(7);
    expect(screen.getByText(/아직 내지 않았습니다/)).toBeTruthy();
  });

  it('🔴 **어느 주에 대한 입력인지** 제목이 말한다', () => {
    /*
      🔴 안 적고 있었다(실측 2026-08-25). 화면 제목은 *"이번 주 내 근무와 관련 공석"* 인데
         이 폼의 날짜는 보통 **다음 주**다 — 근무 가능은 앞으로 짤 주에 내기 때문이다.
      ⚠️ 오래 안 드러난 이유: 백엔드가 KST 경계 결함으로 **다음 주 주기를 한 번도
         돌려주지 않았다.** 늘 이번 주뿐이라 제목과 우연히 맞아떨어졌다.
      🥇 그래서 주가 바뀌면 **제목도 바뀌는지**를 본다. 문구를 고정하면 형식만 지키고
         값은 안 따라와도 통과한다.
    */
    const { rerender } = render(
      <AvailabilityForm
        availability={availability({ weekStart: '2026-07-13' })}
        onSubmitted={() => {}}
      />,
    );
    const heading = () => screen.getByRole('heading', { name: /근무 가능 입력/ }).textContent ?? '';
    expect(heading()).toContain('7월 13일');

    rerender(
      <AvailabilityForm
        availability={availability({ weekStart: '2026-08-31' })}
        onSubmitted={() => {}}
      />,
    );
    expect(heading()).toContain('8월 31일');
    // 🔒 두 주가 **다른** 제목을 내야 한다 — 같으면 위 두 줄이 우연히 통과할 수 있다.
    expect(heading()).not.toContain('7월 13일');
  });

  it('🔴 이미 낸 것을 되돌린다 — 없으면 매번 처음부터 채워 이전 것을 덮어쓴다', () => {
    render(
      <AvailabilityForm
        availability={availability({
          version: 2,
          available: [{ startAt: '2026-07-14T09:00:00+09:00', endAt: '2026-07-14T18:00:00+09:00' }],
        })}
        onSubmitted={() => {}}
      />,
    );
    expect(screen.getByText(/2번째 제출까지 반영돼 있습니다/)).toBeTruthy();
    expect((screen.getAllByRole('combobox')[1] as HTMLSelectElement).value).toBe('available');
    expect(screen.getByDisplayValue('09:00')).toBeTruthy();
  });

  it('🔒 새 제출이 들어오면 폼이 그것으로 따라간다', () => {
    // 🔴 뮤테이션이 알려 준 공백이다. 초기값과 `useEffect` 가 **같은 것을 계산**해서,
    //    초기값만 부수면 아무 테스트도 빨개지지 않았다. 실제로 그 `useEffect` 가
    //    책임지는 것은 **다시 읽은 뒤**다 — 같은 주기라 컴포넌트가 안 갈리므로,
    //    이것이 없으면 화면이 낡은 버전을 들고 있다가 다음 제출에서 409 를 맞는다.
    const { rerender } = render(
      <AvailabilityForm availability={availability()} onSubmitted={() => {}} />,
    );
    expect(screen.getByText(/아직 내지 않았습니다/)).toBeTruthy();

    rerender(
      <AvailabilityForm
        availability={availability({
          version: 1,
          available: [{ startAt: '2026-07-15T10:00:00+09:00', endAt: '2026-07-15T14:00:00+09:00' }],
        })}
        onSubmitted={() => {}}
      />,
    );
    expect(screen.getByText(/1번째 제출까지 반영돼 있습니다/)).toBeTruthy();
    expect((screen.getAllByRole('combobox')[2] as HTMLSelectElement).value).toBe('available');
    expect(screen.getByDisplayValue('10:00')).toBeTruthy();
  });

  it('🔒 전부 미정이면 낼 수 없다 — 빈 제출은 이전 것을 통째로 지운다', () => {
    render(<AvailabilityForm availability={availability()} onSubmitted={() => {}} />);
    const button = screen.getByRole('button', { name: '근무 가능 입력 내기' }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(screen.getByText('하루 이상 가능 또는 불가를 골라 주세요.')).toBeTruthy();
  });

  it('🔒 미정인 날에는 시각 칸을 주지 않는다 — 적어도 보내지 않는 값이다', () => {
    render(<AvailabilityForm availability={availability()} onSubmitted={() => {}} />);
    expect(screen.queryAllByDisplayValue('00:00')).toHaveLength(0);
    chooseAvailable();
    expect(screen.getAllByDisplayValue('00:00').length).toBeGreaterThan(0);
  });

  it('고른 뒤 제출하면 PUT 으로, 그 주기 경로로, snake 본문을 보낸다', async () => {
    const calls = stubFetch(200);
    const onSubmitted = vi.fn();
    render(<AvailabilityForm availability={availability({ version: 3 })} onSubmitted={onSubmitted} />);
    chooseAvailable();
    fireEvent.click(screen.getByRole('button', { name: '근무 가능 입력 내기' }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].url).toBe(`/api/schedules/cycles/${CYCLE}/availability/me`);
    expect(calls[0].init?.method).toBe('PUT');
    const body = JSON.parse(String(calls[0].init?.body));
    // 🔒 화면이 들고 있던 버전을 그대로 보낸다 — CAS 가 지키는 것이 그 값이다.
    expect(body.expected_version).toBe(3);
    expect(body.available_windows).toEqual([
      { start_at: '2026-07-14T00:00:00+09:00', end_at: '2026-07-14T23:59:00+09:00' },
    ]);
    // 🔒 다시 읽으라고 알린다. 안 하면 다음 제출이 낡은 버전으로 409 를 맞는다.
    await waitFor(() => expect(onSubmitted).toHaveBeenCalledTimes(1));
  });

  it('🔒 409 는 실패가 아니라 낡음이다 — 다시 누르라고 말하지 않는다', async () => {
    stubFetch(409);
    const onSubmitted = vi.fn();
    render(<AvailabilityForm availability={availability()} onSubmitted={onSubmitted} />);
    chooseAvailable();
    fireEvent.click(screen.getByRole('button', { name: '근무 가능 입력 내기' }));

    expect(await screen.findByText(/최신 상태를 불러온 뒤 다시 골라 주세요/)).toBeTruthy();
    // 실패했으니 성공 경로의 다시 읽기는 부르지 않는다.
    expect(onSubmitted).not.toHaveBeenCalled();
  });

  it('⚠️ 마감이 지나도 제출을 막지 않는다 — 상류가 그 시각을 강제하지 않는다', () => {
    render(
      <AvailabilityForm
        availability={availability({ inputDeadline: '2020-01-01T00:00:00+09:00' })}
        onSubmitted={() => {}}
      />,
    );
    expect(screen.getByText(/입력 마감.*지났습니다/)).toBeTruthy();
    chooseAvailable();
    const button = screen.getByRole('button', { name: '근무 가능 입력 내기' }) as HTMLButtonElement;
    expect(button.disabled).toBe(false);
  });

  it('⚠️ 선호·기피는 아직 받지 않는다고 화면이 직접 말한다', () => {
    render(<AvailabilityForm availability={availability()} onSubmitted={() => {}} />);
    expect(screen.getByText(/선호하는 시간대·피하고 싶은 시간대는 아직 받지 않습니다/)).toBeTruthy();
  });
});
