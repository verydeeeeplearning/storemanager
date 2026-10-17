/**
 * 점주가 사고를 직접 인수하고 사실을 추가하는 화면 (P71-F017 후보 2).
 *
 * 🔴 이 파일이 지키는 사실: **누르면 정확한 BFF 경로와 본문으로 나가고, 실패 종류마다 다른
 *    안내가 나가며, 역할이 없는 사람에게는 실패할 버튼을 그리지 않는다.** 백엔드와 BFF 는
 *    두 경로를 이미 갖고 있었고 부르는 화면만 없었다(`test_case_action_callers.py`).
 *    그래서 `fetch` 를 직접 붙잡아 경로·본문·호출 순서까지 본다.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { IncidentFactTakeover } from './IncidentFactTakeover';

const refresh = vi.fn();
vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh }) }));

beforeEach(() => {
  refresh.mockClear();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

type Call = { url: string; body: unknown };

/** 요약 저장은 매번 새 참조를 돌려주고, 사고 변경은 지정한 응답을 준다. */
function stubFetch(action: { status: number; body?: unknown } | 'network-error') {
  const calls: Call[] = [];
  let issued = 0;
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    calls.push({ url, body: JSON.parse(String(init.body)) });
    if (url.startsWith('/api/redacted-summaries')) {
      issued += 1;
      return {
        ok: true,
        status: 201,
        json: async () => ({ ref: `redacted:note-${issued}` }),
      } as Response;
    }
    if (action === 'network-error') throw new TypeError('Failed to fetch');
    return {
      ok: action.status < 400,
      status: action.status,
      json: async () => action.body ?? {},
    } as Response;
  });
  return calls;
}

const BASE = { incidentId: 'inc-1', storeId: 'store-1', role: 'owner' };
const APPLIED = { status: 200, body: { item: { incidentId: 'inc-1' } } } as const;

function fillFact(status = 'known') {
  fireEvent.change(screen.getByLabelText('이 사실은 어떤 상태인가요'), { target: { value: status } });
  fireEvent.change(screen.getByLabelText('추가할 사실'), {
    target: { value: '  주방 배수구가 막혀 바닥에 물이 찬 것을 직접 확인했습니다.  ' },
  });
}

function fillTakeover() {
  fireEvent.change(screen.getByLabelText('왜 직접 맡나요'), {
    target: { value: '담당자가 현장에 없어 제가 직접 맡습니다.' },
  });
}

describe('IncidentFactTakeover — 역할이 없으면 실패할 버튼을 그리지 않는다', () => {
  it('🔒 직원·감사·모르는 역할·신원 없음에는 아무것도 그리지 않는다', () => {
    for (const role of ['staff', 'auditor', 'intern', null]) {
      const { container, unmount } = render(
        <IncidentFactTakeover {...BASE} role={role} version={2} stateCode="acknowledged" />,
      );
      expect(screen.queryByRole('button')).toBeNull();
      expect(container.textContent).toBe('');
      unmount();
    }
  });

  it('점주 계열 셋에는 버튼이 있다', () => {
    for (const role of ['owner', 'hq_admin', 'store_manager']) {
      const { unmount } = render(
        <IncidentFactTakeover {...BASE} role={role} version={2} stateCode="acknowledged" />,
      );
      expect(screen.getByRole('button', { name: /사실 추가하기/ })).toBeTruthy();
      expect(screen.getByRole('button', { name: /직접 인수하기/ })).toBeTruthy();
      unmount();
    }
  });
});

describe('IncidentFactTakeover — 상태기계가 허락하는 것만 연다', () => {
  it('접수 직후에는 사실 추가만 있고 인수는 없다 — 그 일은 확인이 한다', () => {
    render(<IncidentFactTakeover {...BASE} version={1} stateCode="reported" />);
    expect(screen.getByRole('button', { name: /사실 추가하기/ })).toBeTruthy();
    expect(screen.queryByRole('button', { name: /직접 인수하기/ })).toBeNull();
  });

  it('확인된 사고에는 둘 다 있다', () => {
    render(<IncidentFactTakeover {...BASE} version={2} stateCode="active" />);
    expect(screen.getByRole('button', { name: /사실 추가하기/ })).toBeTruthy();
    expect(screen.getByRole('button', { name: /직접 인수하기/ })).toBeTruthy();
  });

  it('🔒 종결된 사고·모르는 상태·버전 없음에는 아무것도 열지 않는다', () => {
    for (const [version, stateCode] of [
      [3, 'resolved'],
      [2, 'mitigating'],
      [null, 'acknowledged'],
    ] as const) {
      const { unmount } = render(
        <IncidentFactTakeover {...BASE} version={version} stateCode={stateCode} />,
      );
      expect(screen.queryByRole('button')).toBeNull();
      unmount();
    }
  });

  it('🔒 상태를 고르고 내용을 적기 전에는 보낼 수 없다 — 기본값이 사람의 확인을 대신하지 않는다', () => {
    render(<IncidentFactTakeover {...BASE} version={2} stateCode="acknowledged" />);
    const add = screen.getByRole('button', { name: /사실 추가하기/ });
    const take = screen.getByRole('button', { name: /직접 인수하기/ });
    expect(add.hasAttribute('disabled')).toBe(true);
    expect(take.hasAttribute('disabled')).toBe(true);

    fireEvent.change(screen.getByLabelText('추가할 사실'), { target: { value: '내용' } });
    // 내용만 적고 상태를 고르지 않으면 아직 못 보낸다.
    expect(add.hasAttribute('disabled')).toBe(true);
    fireEvent.change(screen.getByLabelText('이 사실은 어떤 상태인가요'), {
      target: { value: 'reported' },
    });
    expect(add.hasAttribute('disabled')).toBe(false);
  });
});

describe('IncidentFactTakeover — 사실 추가 제출', () => {
  it('🔴 기록을 먼저 저장하고 그 참조로 정확한 경로·본문에 보낸다', async () => {
    const calls = stubFetch(APPLIED);
    render(<IncidentFactTakeover {...BASE} version={2} stateCode="acknowledged" />);
    fillFact('known');
    fireEvent.click(screen.getByRole('button', { name: /사실 추가하기/ }));

    await waitFor(() => expect(calls).toHaveLength(2));
    expect(calls[0].url).toBe('/api/redacted-summaries');
    expect(calls[0].body).toMatchObject({
      storeId: 'store-1',
      purpose: 'incident_summary',
      body: '주방 배수구가 막혀 바닥에 물이 찬 것을 직접 확인했습니다.',
    });
    expect(calls[1].url).toBe('/api/incidents/inc-1/facts?storeId=store-1');
    expect(calls[1].body).toMatchObject({
      expectedVersion: 2,
      factCode: 'manager_observation',
      valueRef: 'redacted:note-1',
      status: 'known',
      confidence: 1,
    });
    const body = calls[1].body as Record<string, unknown>;
    expect(String(body.sourceRef)).toMatch(/^manager_report:/);
    expect(typeof body.observedAt).toBe('string');
  });

  it('성공하면 화면을 다시 읽고 입력을 비우고 알린다', async () => {
    stubFetch(APPLIED);
    render(<IncidentFactTakeover {...BASE} version={2} stateCode="acknowledged" />);
    fillFact();
    fireEvent.click(screen.getByRole('button', { name: /사실 추가하기/ }));

    await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
    expect(screen.getByRole('status').textContent).toContain('사실을 추가했습니다');
    expect((screen.getByLabelText('추가할 사실') as HTMLTextAreaElement).value).toBe('');
  });

  it('🔴 두 번 눌러도 사고에는 한 번만 보낸다 — 멱등 키가 없고 버전만 중복을 막는다', async () => {
    const calls = stubFetch(APPLIED);
    render(<IncidentFactTakeover {...BASE} version={2} stateCode="acknowledged" />);
    fillFact();
    const button = screen.getByRole('button', { name: /사실 추가하기/ });
    fireEvent.click(button);
    fireEvent.click(button);

    await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
    expect(calls.filter((call) => call.url.includes('/facts'))).toHaveLength(1);
    expect(calls.filter((call) => call.url === '/api/redacted-summaries')).toHaveLength(1);
  });

  it('🔴 409 에는 새로 고치라고 하고 "잠시 후" 를 권하지 않는다 — 입력은 남는다', async () => {
    stubFetch({ status: 409, body: { code: 'manager_upstream_409' } });
    render(<IncidentFactTakeover {...BASE} version={2} stateCode="acknowledged" />);
    fillFact();
    fireEvent.click(screen.getByRole('button', { name: /사실 추가하기/ }));

    await waitFor(() => expect(screen.getByRole('status').textContent).toContain('새로 고쳐'));
    expect(screen.getByRole('status').textContent).not.toContain('잠시 후');
    expect(refresh).not.toHaveBeenCalled();
    expect((screen.getByLabelText('추가할 사실') as HTMLTextAreaElement).value).toContain('배수구');
  });

  it('🔴 403 에는 권한이 없다고 하고 "잠시 후" 를 권하지 않는다', async () => {
    stubFetch({ status: 403, body: {} });
    render(<IncidentFactTakeover {...BASE} version={2} stateCode="acknowledged" />);
    fillFact();
    fireEvent.click(screen.getByRole('button', { name: /사실 추가하기/ }));

    await waitFor(() => expect(screen.getByRole('status').textContent).toContain('권한이 없습니다'));
    expect(screen.getByRole('status').textContent).not.toContain('잠시 후');
  });

  it('🔴 네트워크 실패는 일시 장애로 안내하고 입력을 남긴다', async () => {
    stubFetch('network-error');
    render(<IncidentFactTakeover {...BASE} version={2} stateCode="acknowledged" />);
    fillFact();
    fireEvent.click(screen.getByRole('button', { name: /사실 추가하기/ }));

    await waitFor(() => expect(screen.getByRole('status').textContent).toContain('잠시 후'));
    expect(refresh).not.toHaveBeenCalled();
    expect((screen.getByLabelText('추가할 사실') as HTMLTextAreaElement).value).toContain('배수구');
    // 다시 누를 수 있다.
    expect(screen.getByRole('button', { name: /사실 추가하기/ }).hasAttribute('disabled')).toBe(false);
  });

  it('🔴 기록 저장 단계의 네트워크 실패도 안내한다 — 눌렀는데 아무 일도 없으면 안 된다', async () => {
    vi.stubGlobal('fetch', async () => {
      throw new TypeError('Failed to fetch');
    });
    render(<IncidentFactTakeover {...BASE} version={2} stateCode="acknowledged" />);
    fillFact();
    fireEvent.click(screen.getByRole('button', { name: /사실 추가하기/ }));

    await waitFor(() => expect(screen.getByRole('status').textContent).toContain('잠시 후'));
    expect(screen.getByRole('button', { name: /사실 추가하기/ }).hasAttribute('disabled')).toBe(false);
  });

  it('🔴 개인정보로 기록이 거부되면 사고를 건드리지 않고 입력을 남긴다', async () => {
    const calls: Call[] = [];
    vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
      calls.push({ url, body: JSON.parse(String(init.body)) });
      return { ok: false, status: 422, json: async () => ({ detail: { reason: 'identity_data' } }) } as Response;
    });
    render(<IncidentFactTakeover {...BASE} version={2} stateCode="acknowledged" />);
    fillFact();
    fireEvent.click(screen.getByRole('button', { name: /사실 추가하기/ }));

    await waitFor(() => expect(screen.getByRole('status').textContent).toContain('개인정보'));
    expect(calls).toHaveLength(1);
    expect(calls.some((call) => call.url.includes('/facts'))).toBe(false);
    expect((screen.getByLabelText('추가할 사실') as HTMLTextAreaElement).value).toContain('배수구');
  });
});

describe('IncidentFactTakeover — 인수 제출', () => {
  it('🔴 사유를 먼저 저장하고 그 참조로 정확한 경로·본문에 보낸다', async () => {
    const calls = stubFetch(APPLIED);
    render(<IncidentFactTakeover {...BASE} version={5} stateCode="active" />);
    fillTakeover();
    fireEvent.click(screen.getByRole('button', { name: /직접 인수하기/ }));

    await waitFor(() => expect(calls).toHaveLength(2));
    expect(calls[0].url).toBe('/api/redacted-summaries');
    expect(calls[0].body).toMatchObject({
      purpose: 'incident_summary',
      body: '담당자가 현장에 없어 제가 직접 맡습니다.',
    });
    expect(calls[1].url).toBe('/api/incidents/inc-1/take-over?storeId=store-1');
    const body = calls[1].body as Record<string, unknown>;
    expect(body.expectedVersion).toBe(5);
    expect(body.reasonRef).toBe('redacted:note-1');
    expect(typeof body.occurredAt).toBe('string');
    expect(new Date(String(body.nextCheckAt)).getTime()).toBeGreaterThan(Date.now());
    // 인수는 호출자 본인이 담당이 된다. 인계 대상 사람을 고르는 필드는 계약에 없다.
    expect(Object.keys(body).sort()).toEqual(
      ['expectedVersion', 'nextCheckAt', 'occurredAt', 'reasonRef'],
    );
  });

  it('성공하면 화면을 다시 읽고 알린다', async () => {
    stubFetch(APPLIED);
    render(<IncidentFactTakeover {...BASE} version={5} stateCode="active" />);
    fillTakeover();
    fireEvent.click(screen.getByRole('button', { name: /직접 인수하기/ }));

    await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
    expect(screen.getByRole('status').textContent).toContain('직접 맡았습니다');
  });

  it('🔴 409·403·네트워크 실패에 각각 다른 안내가 나간다', async () => {
    const cases: [Parameters<typeof stubFetch>[0], string, string | null][] = [
      [{ status: 409, body: {} }, '새로 고쳐', '잠시 후'],
      [{ status: 403, body: {} }, '권한이 없습니다', '잠시 후'],
      ['network-error', '잠시 후', null],
    ];
    for (const [action, expected, forbidden] of cases) {
      stubFetch(action);
      const { unmount } = render(<IncidentFactTakeover {...BASE} version={5} stateCode="active" />);
      fillTakeover();
      fireEvent.click(screen.getByRole('button', { name: /직접 인수하기/ }));
      await waitFor(() => expect(screen.getByRole('status').textContent).toContain(expected));
      if (forbidden) expect(screen.getByRole('status').textContent).not.toContain(forbidden);
      expect(refresh).not.toHaveBeenCalled();
      unmount();
    }
  });
});
