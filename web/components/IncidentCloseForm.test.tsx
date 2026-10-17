/**
 * 사고 종결 **생산자** (PLAN_54 C7 Phase 3 · x4 하네스).
 *
 * 🔴 이 파일이 지키는 사실: **누르면 실제로 상류로 나가고, 순서가 계약대로다.**
 *    이 레포는 "쓰는 함수는 있는데 부르는 곳이 0건" 을 이미 여러 번 겪었고, 그때마다
 *    모듈 테스트가 자기를 불러 끝까지 초록이었다. 그래서 `fetch` 를 직접 붙잡는다 —
 *    경로·본문·**호출 순서**까지.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { IncidentCloseForm } from './IncidentCloseForm';

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: () => {} }) }));

afterEach(() => {
  vi.unstubAllGlobals();
});

type Call = { url: string; body: unknown };

/** 요약 저장은 매번 새 참조를 돌려주고, 사고 변경은 지정한 상태로 답한다. */
function stubFetch(action: { status: number; body?: unknown }) {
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
    return {
      ok: action.status < 400,
      status: action.status,
      json: async () => action.body ?? {},
    } as Response;
  });
  return calls;
}

const BASE = { incidentId: 'inc-1', storeId: 'store-1', role: 'owner' };

describe('IncidentCloseForm — 상태기계가 허락하는 것만 연다', () => {
  it('접수된 사고에는 확인 버튼만 있다', () => {
    render(<IncidentCloseForm {...BASE} version={1} stateCode="reported" />);
    expect(screen.getByRole('button', { name: /확인하고 맡기/ })).toBeTruthy();
    expect(screen.queryByRole('button', { name: /종결하기/ })).toBeNull();
  });

  it('확인된 사고에는 종결 폼이 있다', () => {
    render(<IncidentCloseForm {...BASE} version={2} stateCode="acknowledged" />);
    expect(screen.getByRole('button', { name: /종결하기/ })).toBeTruthy();
    expect(screen.queryByRole('button', { name: /확인하고 맡기/ })).toBeNull();
  });

  it('🔒 버전이 없으면 아무 버튼도 열지 않는다 — 눌러 봐야 422 다', () => {
    render(<IncidentCloseForm {...BASE} version={null} stateCode="acknowledged" />);
    expect(screen.queryByRole('button')).toBeNull();
    expect(screen.getByText(/조치를 열지 않았습니다/)).toBeTruthy();
  });

  it('🔒 모르는 상태에서도 열지 않는다', () => {
    render(<IncidentCloseForm {...BASE} version={2} stateCode="mitigating" />);
    expect(screen.queryByRole('button')).toBeNull();
  });
});

describe('IncidentCloseForm — 역할이 없으면 실패할 버튼을 그리지 않는다 (P71-F017)', () => {
  it('🔒 직원·감사·신원 없음에는 확인·종결·재개 어느 단계에서도 버튼이 없고 이유를 말한다', () => {
    for (const role of ['staff', 'auditor', null]) {
      for (const stateCode of ['reported', 'active', 'resolved']) {
        const { unmount } = render(
          <IncidentCloseForm {...BASE} role={role} version={2} stateCode={stateCode} />,
        );
        expect(screen.queryByRole('button')).toBeNull();
        expect(screen.getByText(/사고를 변경할 수 있는 역할이 아닙니다/)).toBeTruthy();
        unmount();
      }
    }
  });

  it('점주 계열 셋에는 기존대로 버튼이 있다', () => {
    for (const role of ['owner', 'hq_admin', 'store_manager']) {
      const { unmount } = render(
        <IncidentCloseForm {...BASE} role={role} version={1} stateCode="reported" />,
      );
      expect(screen.getByRole('button', { name: /확인하고 맡기/ })).toBeTruthy();
      unmount();
    }
  });
});

describe('IncidentCloseForm — 종결 제출', () => {
  function fillClosure() {
    fireEvent.change(screen.getByLabelText('어떻게 마무리됐나요'), {
      target: { value: 'contained' },
    });
    fireEvent.change(screen.getByLabelText('무엇을 하셨나요'), {
      target: { value: '배수구를 막고 밸브를 교체했습니다.' },
    });
    fireEvent.change(screen.getByLabelText('남아 있는 위험이 있나요'), {
      target: { value: '임시 조치라 다음 주 재점검이 필요합니다.' },
    });
  }

  it('🔒 세 칸이 다 차기 전에는 보낼 수 없다', () => {
    render(<IncidentCloseForm {...BASE} version={2} stateCode="active" />);
    const button = screen.getByRole('button', { name: /종결하기/ });
    expect(button.hasAttribute('disabled')).toBe(true);

    fireEvent.change(screen.getByLabelText('어떻게 마무리됐나요'), {
      target: { value: 'restored' },
    });
    // 사유만 골라도 아직 못 보낸다 — 무엇을 했는지가 종결의 근거다.
    expect(button.hasAttribute('disabled')).toBe(true);
  });

  it('🔴 기록을 먼저 저장하고 그 참조로 종결한다 — 순서가 계약이다', async () => {
    const calls = stubFetch({ status: 200, body: { item: { incidentId: 'inc-1' } } });
    render(<IncidentCloseForm {...BASE} version={2} stateCode="active" />);
    fillClosure();
    fireEvent.click(screen.getByRole('button', { name: /종결하기/ }));

    await waitFor(() => expect(calls).toHaveLength(3));
    expect(calls[0].url).toBe('/api/redacted-summaries');
    expect(calls[1].url).toBe('/api/redacted-summaries');
    expect(calls[2].url).toBe('/api/incidents/inc-1/manual-attestations?storeId=store-1');

    const body = calls[2].body as Record<string, unknown>;
    expect(body.expectedVersion).toBe(2);
    expect(body.resolutionCode).toBe('contained');
    // 🔒 근거와 잔여 위험이 **서로 다른 기록**을 가리킨다. 같으면 둘 중 하나가 거짓이다.
    expect(body.evidenceRefs).toEqual(['redacted:note-1']);
    expect(body.residualRiskRef).toBe('redacted:note-2');
  });

  it('🔴 기록 저장이 거부되면 사고를 건드리지 않는다 — 가리킬 것 없는 참조를 만들지 않는다', async () => {
    const calls: Call[] = [];
    vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
      calls.push({ url, body: JSON.parse(String(init.body)) });
      return {
        ok: false,
        status: 422,
        json: async () => ({ detail: { reason: 'phone_number' } }),
      } as Response;
    });
    render(<IncidentCloseForm {...BASE} version={2} stateCode="active" />);
    fillClosure();
    fireEvent.click(screen.getByRole('button', { name: /종결하기/ }));

    await waitFor(() => expect(screen.getByRole('status')).toBeTruthy());
    expect(calls).toHaveLength(1);
    expect(calls.some((call) => call.url.includes('/manual-attestations'))).toBe(false);
    // 🔒 입력은 그대로 남는다 — 사고 대응 중에 쓰던 글이 사라지면 안 된다.
    expect((screen.getByLabelText('무엇을 하셨나요') as HTMLTextAreaElement).value).toContain(
      '배수구',
    );
  });

  it('🔴 기록 저장 단계의 네트워크 실패도 안내한다 — 눌렀는데 아무 일도 없으면 안 된다', async () => {
    vi.stubGlobal('fetch', async () => {
      throw new TypeError('Failed to fetch');
    });
    render(<IncidentCloseForm {...BASE} version={2} stateCode="active" />);
    fillClosure();
    fireEvent.click(screen.getByRole('button', { name: /종결하기/ }));

    await waitFor(() => expect(screen.getByRole('status').textContent).toContain('잠시 후'));
    expect((screen.getByLabelText('무엇을 하셨나요') as HTMLTextAreaElement).value).toContain(
      '배수구',
    );
  });

  it('🔴 409 에는 "잠시 후 다시" 를 권하지 않는다 — 다시 보내도 같은 409 다', async () => {
    stubFetch({ status: 409, body: { code: 'manager_upstream_409' } });
    render(<IncidentCloseForm {...BASE} version={2} stateCode="active" />);
    fillClosure();
    fireEvent.click(screen.getByRole('button', { name: /종결하기/ }));

    await waitFor(() => expect(screen.getByRole('status').textContent).toContain('새로 고쳐'));
    expect(screen.getByRole('status').textContent).not.toContain('잠시 후');
  });
});

describe('IncidentCloseForm — 확인과 재개', () => {
  it('확인은 다음 확인 시각을 함께 싣는다 — 계약이 필수로 받는다', async () => {
    const calls = stubFetch({ status: 200, body: { item: { incidentId: 'inc-1' } } });
    render(<IncidentCloseForm {...BASE} version={1} stateCode="reported" />);
    fireEvent.click(screen.getByRole('button', { name: /확인하고 맡기/ }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].url).toBe('/api/incidents/inc-1/acknowledge?storeId=store-1');
    const body = calls[0].body as Record<string, unknown>;
    expect(body.expectedVersion).toBe(1);
    expect(typeof body.nextCheckAt).toBe('string');
  });

  it('재개도 이유를 기록으로 남긴 뒤에 간다', async () => {
    const calls = stubFetch({ status: 200, body: { item: { incidentId: 'inc-1' } } });
    render(<IncidentCloseForm {...BASE} version={7} stateCode="resolved" />);
    fireEvent.change(screen.getByLabelText('왜 다시 여나요'), {
      target: { value: '같은 자리에서 다시 물이 샙니다.' },
    });
    fireEvent.click(screen.getByRole('button', { name: /다시 열기/ }));

    await waitFor(() => expect(calls).toHaveLength(2));
    expect(calls[0].url).toBe('/api/redacted-summaries');
    expect(calls[1].url).toBe('/api/incidents/inc-1/reopen?storeId=store-1');
    expect((calls[1].body as Record<string, unknown>).evidenceRef).toBe('redacted:note-1');
  });
});
