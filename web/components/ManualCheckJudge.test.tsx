/**
 * 점검 판정 버튼 (PLAN_57 Phase 4).
 *
 * ## 🔒 무엇을 지키나
 *
 * 이 컴포넌트의 위험은 *"안 그려진다"* 가 아니라 **짐작한다**다. 어느 판정을 붙일 수
 * 있는지는 도메인 전이표가 정하는데, 화면이 상태를 보고 다시 계산하면 판단이 갈리는
 * 순간 **눌렀을 때 409 가 나는 버튼**이 생긴다([[ui-capability-vs-backend-authority]]).
 * 그래서 여기서는 *"봉투가 준 것만 그린다"* 를 못박는다.
 *
 * ⚠️ 멱등키도 같은 종류의 위험이다 — 난수 키는 **오류 없이** 재시도를 두 번째 판정으로
 *    만든다. 그것이 실제로 있었고(첫 구현이 `crypto.randomUUID()`), 주석은 그 반대를
 *    약속하고 있었다.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ManualCheckJudge } from './ManualCheckJudge';

const refresh = vi.fn();
vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: () => refresh() }) }));

afterEach(() => {
  vi.unstubAllGlobals();
  refresh.mockClear();
});

/** 🥇 백엔드 봉투 그대로 — `judge_manual_check_route` 는 `item` 을 실어 보낸다. */
const OK = { status: 'judged', item: { id: 'j-1', judgment: 'PASS' } };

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

const CHECK = '4f2b0a11-8c3d-4e6f-9a0b-1c2d3e4f5a6b';

describe('ManualCheckJudge — 봉투가 준 것만 그린다', () => {
  it('🔒 목록이 비면 아무것도 그리지 않는다 — 이미 끝난 판정은 배지가 말한다', () => {
    const { container } = render(<ManualCheckJudge available={[]} checkId={CHECK} />);
    expect(container.textContent).toBe('');
  });

  it('🔒 받은 판정만 버튼이 된다 — 화면이 전이표를 다시 계산하지 않는다', () => {
    render(<ManualCheckJudge available={['PASS', 'FAIL']} checkId={CHECK} />);
    expect(screen.getAllByRole('button').map((node) => node.textContent)).toEqual([
      '통과',
      '미이행',
    ]);
    // 🔒 세 번째 판정을 화면이 지어내지 않는다 — 눌러도 409 가 날 버튼이다.
    expect(screen.queryByText('재확인')).toBeNull();
  });

  it('한글 라벨을 여기서 다시 적지 않는다 — 모르는 값은 원문 그대로 보인다', () => {
    render(<ManualCheckJudge available={['UNKNOWN_CODE']} checkId={CHECK} />);
    expect(screen.getByRole('button').textContent).toBe('UNKNOWN_CODE');
  });
});

describe('ManualCheckJudge — 생산자', () => {
  it('🔴 누르면 판정 경로로 나간다 — 이것이 유일한 production 호출자다', async () => {
    const calls = stubFetch({ ok: true, status: 200, body: OK });
    render(<ManualCheckJudge available={['PASS']} checkId={CHECK} />);

    fireEvent.click(screen.getByRole('button', { name: '통과' }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].url).toBe(`/api/manual-checks/${CHECK}/judge`);
    expect(calls[0].body.judgment).toBe('PASS');
  });

  it('🔴 멱등키가 **행동의 이름**이다 — 같은 판정을 두 번 눌러도 한 키다', async () => {
    /*
      🔴 첫 구현은 `crypto.randomUUID()` 였다. 그러면 재시도가 새 키를 들고 가므로
         *"두 번 눌러도 로그가 두 줄이 되지 않는다"* 는 주석이 거짓이 된다 — 그런데
         그 거짓은 **오류를 내지 않는다**(전이표가 대신 막아 주는 동안 조용하다).

      🔒 이 키가 안전한 근거(한 증빙에 같은 판정이 두 번 붙지 못한다)는 파이썬 쪽
         `test_no_judgment_can_be_applied_twice_to_one_evidence` 가 지킨다.
    */
    const calls = stubFetch({ ok: true, status: 200, body: OK });
    render(<ManualCheckJudge available={['PASS', 'FAIL']} checkId={CHECK} />);

    fireEvent.click(screen.getByRole('button', { name: '통과' }));
    await waitFor(() => expect(calls).toHaveLength(1));
    fireEvent.click(screen.getByRole('button', { name: '통과' }));
    await waitFor(() => expect(calls).toHaveLength(2));
    fireEvent.click(screen.getByRole('button', { name: '미이행' }));
    await waitFor(() => expect(calls).toHaveLength(3));

    expect(calls[1].body.idempotencyKey).toBe(calls[0].body.idempotencyKey);
    // 🔒 다른 판정은 **다른 행동**이다 — 여기까지 같아지면 두 번째 판정이 삼켜진다.
    expect(calls[2].body.idempotencyKey).not.toBe(calls[0].body.idempotencyKey);
    expect(String(calls[0].body.idempotencyKey).length).toBeGreaterThanOrEqual(8);
  });

  it('🔒 판정이 붙으면 화면을 다시 읽는다 — 안 그러면 사라져야 할 버튼이 남는다', async () => {
    stubFetch({ ok: true, status: 200, body: OK });
    render(<ManualCheckJudge available={['PASS']} checkId={CHECK} />);

    fireEvent.click(screen.getByRole('button', { name: '통과' }));

    await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
  });

  it('🔒 거부되면 이유를 말하고 다시 읽지 않는다 — 바뀐 것이 없다', async () => {
    stubFetch({ ok: false, status: 409, body: { code: 'conflict' } });
    render(<ManualCheckJudge available={['PASS']} checkId={CHECK} />);

    fireEvent.click(screen.getByRole('button', { name: '통과' }));

    await waitFor(() => expect(screen.getByRole('status').textContent).not.toBe(''));
    expect(refresh).not.toHaveBeenCalled();
  });
});

describe('ManualCheckJudge - 재확인 사유 (P71-F016)', () => {
  it('재확인은 사유 없이 보내지 않는다 - 직원이 무엇을 고칠지 알 수 없다', async () => {
    const calls = stubFetch({ ok: true, status: 200, body: OK });
    render(<ManualCheckJudge available={['PASS', 'INVALID', 'FAIL']} checkId={CHECK} />);

    fireEvent.click(screen.getByRole('button', { name: '재확인' }));

    expect(calls).toHaveLength(0);
    expect(screen.getByRole('status').textContent).toContain('재확인 사유');
    expect(refresh).not.toHaveBeenCalled();
  });

  it('사유를 적으면 note 로 함께 보낸다', async () => {
    const calls = stubFetch({ ok: true, status: 200, body: OK });
    render(<ManualCheckJudge available={['PASS', 'INVALID', 'FAIL']} checkId={CHECK} />);

    fireEvent.change(screen.getByLabelText(/직원에게 보이는 사유/), {
      target: { value: '  바닥이 보이게 다시 찍어 주세요  ' },
    });
    fireEvent.click(screen.getByRole('button', { name: '재확인' }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].body.judgment).toBe('INVALID');
    expect(calls[0].body.note).toBe('바닥이 보이게 다시 찍어 주세요');
  });

  it('통과는 사유 없이도 보낼 수 있고 빈 note 를 만들어 보내지 않는다', async () => {
    const calls = stubFetch({ ok: true, status: 200, body: OK });
    render(<ManualCheckJudge available={['PASS', 'INVALID', 'FAIL']} checkId={CHECK} />);

    fireEvent.click(screen.getByRole('button', { name: '통과' }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect('note' in calls[0].body).toBe(false);
  });

  it('사유 입력칸은 판정할 수 있을 때만 그린다', () => {
    render(<ManualCheckJudge available={[]} checkId={CHECK} />);
    expect(screen.queryByLabelText(/직원에게 보이는 사유/)).toBeNull();
  });
});
