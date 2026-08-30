/**
 * 문의 사실 확인 **생산자** (PLAN_54 C7 Phase 5 · x4 하네스).
 *
 * 🔴 지키는 사실: **고객에게 나가지 않는다.** 이 요청은 내부 질문 묶음이라
 *    (`internal_fact_request:<대상>`), 화면이 그것을 흐리면 점주는 고객에게 질문이
 *    나간 줄 안다.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { FACT_REQUEST_PURPOSE } from '@/lib/customer-intake';
import { parseCustomerReplyContext, type CustomerReplyContext } from '@/lib/customer-reply';

import { CustomerFactCheck } from './CustomerFactCheck';

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: () => {} }) }));

afterEach(() => {
  vi.unstubAllGlobals();
});

const PAYLOAD = {
  caseId: 'case-1',
  state: 'received',
  version: 2,
  channelRefs: ['naver_review'],
  interactions: [],
  drafts: [],
  manualPublishAttestations: [],
  providerReceipts: [],
  factRequests: [],
};

function context(overrides: Partial<CustomerReplyContext> = {}): CustomerReplyContext {
  const parsed = parseCustomerReplyContext(PAYLOAD);
  if (!parsed) throw new Error('fixture must parse');
  return { ...parsed, ...overrides };
}

type Call = { url: string; body: unknown };

function stubFetch() {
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
    // 🔴 **답변만 봉투가 다르다.** `fact-responses` 는 `FactResponseMutationDTO` 를
    //    통째로 돌려준다(`item` 이 없다) — 예전 대역은 전부 `{item}` 을 줘서 실물보다
    //    관대했고, 그래서 "답변이 기록되지 않는다" 를 이 파일이 못 봤다.
    if (url.includes('/fact-responses')) {
      return {
        ok: true,
        status: 201,
        json: async () => ({
          caseId: 'case-1',
          state: 'fact_checked',
          version: 3,
          factRequest: { requestId: 'fr-1' },
          factResponse: { responseId: 'fp-1' },
        }),
      } as Response;
    }
    return { ok: true, status: 200, json: async () => ({ item: { caseId: 'case-1' } }) } as Response;
  });
  return calls;
}

describe('CustomerFactCheck — 요청', () => {
  it('🔴 고객에게 나가지 않는다고 화면에서 말한다', () => {
    render(<CustomerFactCheck storeId="s1" context={context()} />);
    expect(screen.getByText(/고객에게는 나가지 않습니다/)).toBeTruthy();
  });

  it('🔴 질문을 먼저 저장하고 그 참조로 요청한다 — 목적은 고정이다', async () => {
    const calls = stubFetch();
    render(<CustomerFactCheck storeId="s1" context={context()} />);

    fireEvent.change(screen.getByLabelText('무엇을 확인해야 하나요'), {
      target: { value: '토요일 6시 예약이 접수됐는지 확인해 주세요.' },
    });
    fireEvent.click(screen.getByRole('button', { name: /확인 요청/ }));

    await waitFor(() => expect(calls).toHaveLength(2));
    expect(calls[0].url).toBe('/api/redacted-summaries');
    expect(calls[1].url).toBe('/api/customer-cases/case-1/fact-requests?storeId=s1');
    const body = calls[1].body as Record<string, unknown>;
    expect(body.questionBundleRef).toBe('redacted:note-1');
    expect(body.purposeRef).toBe(FACT_REQUEST_PURPOSE);
    expect(body.requestedFrom).toBe('staff');
  });

  it('🔒 종결된 문의에는 그리지 않는다', () => {
    const { container } = render(
      <CustomerFactCheck storeId="s1" context={context({ state: 'resolved' })} />,
    );
    expect(container.textContent).toBe('');
  });

  it('🔒 읽지 못했으면 그리지 않는다', () => {
    const { container } = render(<CustomerFactCheck storeId="s1" context={null} />);
    expect(container.textContent).toBe('');
  });
});

describe('CustomerFactCheck — 응답', () => {
  const pending = context({
    state: 'facts_requested',
    pendingFacts: [{ requestRef: 'fact-request:b', requestedFrom: 'manager', requestedAt: '' }],
  });

  it('🔴 답을 기다리는 요청이 있으면 요청 폼 대신 응답 폼을 연다', () => {
    render(<CustomerFactCheck storeId="s1" context={pending} />);
    expect(screen.queryByLabelText('무엇을 확인해야 하나요')).toBeNull();
    expect(screen.getByLabelText('확인된 사실')).toBeTruthy();
    expect(screen.getByText(/매장 관리자에게 확인 요청이/)).toBeTruthy();
  });

  it('🔴 값과 근거를 **다른** 기록으로 저장한 뒤 보낸다', async () => {
    const calls = stubFetch();
    render(<CustomerFactCheck storeId="s1" context={pending} />);

    fireEvent.change(screen.getByLabelText('확인된 사실'), {
      target: { value: '예약은 접수됐지만 시간이 7시였습니다.' },
    });
    fireEvent.change(screen.getByLabelText('무엇을 보고 확인했나요'), {
      target: { value: '예약 장부를 직접 확인했습니다.' },
    });
    fireEvent.click(screen.getByRole('button', { name: /확인 내용 기록/ }));

    await waitFor(() => expect(calls).toHaveLength(3));
    expect(calls[2].url).toBe('/api/customer-cases/case-1/fact-responses?storeId=s1');
    const body = calls[2].body as Record<string, unknown>;
    expect(body.factRequestRef).toBe('fact-request:b');
    expect(body.redactedValueRef).toBe('redacted:note-1');
    // 🔒 같은 참조를 둘 다에 실으면 둘 중 하나가 거짓이 된다.
    expect(body.redactedEvidenceRefs).toEqual(['redacted:note-2']);
  });

  it('🔴 기록에 성공하면 성공이라고 말한다 — 이 요청만 봉투가 다르다', async () => {
    stubFetch();
    render(<CustomerFactCheck storeId="s1" context={pending} />);

    fireEvent.change(screen.getByLabelText('확인된 사실'), {
      target: { value: '예약은 접수됐지만 시간이 7시였습니다.' },
    });
    fireEvent.change(screen.getByLabelText('무엇을 보고 확인했나요'), {
      target: { value: '예약 장부를 직접 확인했습니다.' },
    });
    fireEvent.click(screen.getByRole('button', { name: /확인 내용 기록/ }));

    // 🔴 `fact-responses` 만 `{item}` 이 아니라 DTO 를 통째로 돌려준다. 그것을 모르고
    //    `item` 을 찾으면 201 이 실패로 읽혀 화면에 "기록하지 못했습니다" 가 뜬다 —
    //    저장은 됐는데. 요청 본문만 확인하던 위 테스트는 그것을 볼 수 없었다.
    expect(await screen.findByText('확인 내용을 기록했습니다.')).toBeTruthy();
    expect(screen.queryByText(/기록하지 못했습니다/)).toBeNull();
  });

  it('🔒 사실과 근거가 다 차기 전에는 보낼 수 없다', () => {
    render(<CustomerFactCheck storeId="s1" context={pending} />);
    fireEvent.change(screen.getByLabelText('확인된 사실'), { target: { value: '확인됐습니다.' } });
    expect(screen.getByRole('button', { name: /확인 내용 기록/ }).hasAttribute('disabled')).toBe(
      true,
    );
  });
});
