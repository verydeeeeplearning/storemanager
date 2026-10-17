/**
 * 문의 답변 **생산자** (PLAN_54 C7 Phase 4 · x4 하네스).
 *
 * 🔴 지키는 사실: **누르면 상류로 나가고, 게시했다고 말하지 않는다.** 이 제품에는
 *    리뷰 채널 커넥터가 없어서 화면이 "보냈습니다" 라고 말하면 그것이 가장 비싼
 *    거짓말이 된다.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { parseCustomerReplyContext, type CustomerReplyContext } from '@/lib/customer-reply';

import { CustomerReplyForm } from './CustomerReplyForm';

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: () => {} }) }));

afterEach(() => {
  vi.unstubAllGlobals();
});

const PAYLOAD = {
  caseId: 'case-1',
  state: 'draft_ready',
  version: 4,
  channelRefs: ['naver_review'],
  interactions: [{ channel: 'kakao' }],
  drafts: [{ version: 1, channel: 'naver_review' }],
  manualPublishAttestations: [],
  providerReceipts: [],
};

function context(overrides: Partial<CustomerReplyContext> = {}): CustomerReplyContext {
  const parsed = parseCustomerReplyContext(PAYLOAD);
  if (!parsed) throw new Error('fixture must parse');
  return { ...parsed, ...overrides };
}

type Call = { url: string; body: unknown };

function stubFetch(action: { status: number; body?: unknown }) {
  const calls: Call[] = [];
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    calls.push({ url, body: JSON.parse(String(init.body)) });
    if (url.startsWith('/api/redacted-summaries')) {
      return { ok: true, status: 201, json: async () => ({ ref: 'redacted:note-1' }) } as Response;
    }
    return {
      ok: action.status < 400,
      status: action.status,
      json: async () => action.body ?? {},
    } as Response;
  });
  return calls;
}

const OK = { status: 200, body: { item: { caseId: 'case-1' } } };

describe('CustomerReplyForm — 게시하지 않는다는 사실을 먼저 말한다', () => {
  it('🔴 자동으로 가지 않는다고 맨 위에서 말한다', () => {
    render(<CustomerReplyForm storeId="s1" context={context({ drafts: [] })} />);
    expect(screen.getByText(/자동으로 가지 않습니다/)).toBeTruthy();
  });

  it('🔒 읽지 못했으면 아무 버튼도 열지 않는다', () => {
    render(<CustomerReplyForm storeId="s1" context={null} />);
    expect(screen.queryByRole('button')).toBeNull();
    expect(screen.getByText(/조치를 열지 않았습니다/)).toBeTruthy();
  });

  it('종결된 문의에는 조치가 없다', () => {
    render(<CustomerReplyForm storeId="s1" context={context({ state: 'resolved' })} />);
    expect(screen.queryByRole('button')).toBeNull();
  });
});

describe('CustomerReplyForm — 초안', () => {
  it('🔴 기록을 먼저 저장하고 그 참조로 초안을 만든다', async () => {
    const calls = stubFetch(OK);
    render(<CustomerReplyForm storeId="s1" context={context({ drafts: [] })} />);

    fireEvent.change(screen.getByLabelText('어디에 답하나요'), {
      target: { value: 'kakao' },
    });
    fireEvent.change(screen.getByLabelText('답변 내용'), {
      target: { value: '불편을 드려 죄송합니다.' },
    });
    fireEvent.click(screen.getByRole('button', { name: /초안 저장/ }));

    await waitFor(() => expect(calls).toHaveLength(2));
    expect(calls[0].url).toBe('/api/redacted-summaries');
    expect((calls[0].body as Record<string, unknown>).purpose).toBe('customer_case_body');
    expect(calls[1].url).toBe('/api/customer-cases/case-1/drafts?storeId=s1');
    const body = calls[1].body as Record<string, unknown>;
    expect(body.bodyRef).toBe('redacted:note-1');
    expect(body.channel).toBe('kakao');
    expect(String(body.bodySha256)).toMatch(/^[0-9a-f]{64}$/);
  });

  it('🔴 채널은 고르기다 — 자유 입력이면 백엔드가 422 로 막는다', () => {
    render(<CustomerReplyForm storeId="s1" context={context({ drafts: [] })} />);
    const select = screen.getByLabelText('어디에 답하나요');
    expect(select.tagName).toBe('SELECT');
    // 백엔드가 보는 두 곳(`channelRefs`·상호작용)에서 온 값만 있다.
    expect([...select.querySelectorAll('option')].map((item) => item.getAttribute('value'))).toEqual(
      ['', 'naver_review', 'kakao'],
    );
  });

  it('🔒 연결된 채널이 없으면 초안을 열지 않고 이유를 말한다', () => {
    render(
      <CustomerReplyForm
        storeId="s1"
        context={context({ drafts: [], channels: [] })}
      />,
    );
    expect(screen.queryByRole('button', { name: /초안 저장/ })).toBeNull();
    expect(screen.getByText(/연결된 채널이 없어/)).toBeTruthy();
  });
});

describe('CustomerReplyForm — 게시 진술', () => {
  it('🔴 저장된 초안의 판번호와 채널을 함께 싣는다', async () => {
    const calls = stubFetch(OK);
    render(<CustomerReplyForm storeId="s1" context={context()} />);

    fireEvent.change(screen.getByLabelText('어떻게 전하셨나요'), {
      target: { value: 'publish' },
    });
    fireEvent.change(screen.getByLabelText('어디에 남기셨나요'), {
      target: { value: 'https://example.test/review/1' },
    });
    fireEvent.click(screen.getByRole('button', { name: /답변했다고 기록/ }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].url).toBe('/api/customer-cases/case-1/manual-publish-attestations?storeId=s1');
    const body = calls[0].body as Record<string, unknown>;
    expect(body.draftVersion).toBe(1);
    expect(body.channel).toBe('naver_review');
  });

  it('🔒 이미 쓴 게시 위치는 미리 막는다 — 보내면 422 다', () => {
    render(
      <CustomerReplyForm
        storeId="s1"
        context={context({ attestedReferences: ['https://example.test/review/1'] })}
      />,
    );
    fireEvent.change(screen.getByLabelText('어떻게 전하셨나요'), { target: { value: 'publish' } });
    fireEvent.change(screen.getByLabelText('어디에 남기셨나요'), {
      target: { value: 'https://example.test/review/1' },
    });
    expect(screen.getByText(/이미 기록한 곳입니다/)).toBeTruthy();
    expect(
      screen.getByRole('button', { name: /답변했다고 기록/ }).hasAttribute('disabled'),
    ).toBe(true);
  });
});

describe('CustomerReplyForm — 종결', () => {
  it('🔴 근거가 없으면 답변류 사유가 목록에 없다', () => {
    render(<CustomerReplyForm storeId="s1" context={context()} />);
    const values = [...screen.getByLabelText('어떻게 마무리됐나요').querySelectorAll('option')].map(
      (item) => item.getAttribute('value'),
    );
    expect(values).toEqual(['', 'invalid']);
    expect(screen.getByText(/기록하기 전에는/)).toBeTruthy();
  });

  it('🔴 게시 진술만 있으면 답변류가 닫혀 있고 회신 없음이 열린다', () => {
    render(
      <CustomerReplyForm
        storeId="s1"
        context={context({ hasManualAttestation: true, state: 'waiting_customer' })}
      />,
    );
    const values = [...screen.getByLabelText('어떻게 마무리됐나요').querySelectorAll('option')].map(
      (item) => item.getAttribute('value'),
    );
    expect(values).toEqual(['', 'no_response', 'invalid']);
    expect(screen.getByText(/고객 회신을 기다리는 중입니다/)).toBeTruthy();
  });

  it('고객 회신이 기록되면 답변류가 열린다', () => {
    render(
      <CustomerReplyForm
        storeId="s1"
        context={context({ hasManualAttestation: true, customerRepliedSinceResponse: true })}
      />,
    );
    const values = [...screen.getByLabelText('어떻게 마무리됐나요').querySelectorAll('option')].map(
      (item) => item.getAttribute('value'),
    );
    expect(values).toContain('answered');
  });

  it('🔴 마무리 기록을 먼저 저장하고 그 참조를 사람 진술로 싣는다', async () => {
    const calls = stubFetch(OK);
    render(
      <CustomerReplyForm
        storeId="s1"
        context={context({ hasManualAttestation: true, customerRepliedSinceResponse: true })}
      />,
    );

    fireEvent.change(screen.getByLabelText('어떻게 마무리됐나요'), {
      target: { value: 'answered' },
    });
    fireEvent.change(screen.getByLabelText('마무리 기록'), {
      target: { value: '전화로 사과드렸습니다.' },
    });
    fireEvent.click(screen.getByRole('button', { name: /종결하기/ }));

    await waitFor(() => expect(calls).toHaveLength(2));
    expect(calls[1].url).toBe('/api/customer-cases/case-1/resolve?storeId=s1');
    expect((calls[1].body as Record<string, unknown>).humanAttestationRef).toBe('redacted:note-1');
  });

  it('🔴 409 에는 "잠시 후 다시" 를 권하지 않는다', async () => {
    stubFetch({ status: 409, body: { code: 'manager_upstream_409' } });
    render(<CustomerReplyForm storeId="s1" context={context({ hasManualAttestation: true })} />);
    fireEvent.change(screen.getByLabelText('어떻게 마무리됐나요'), { target: { value: 'invalid' } });
    fireEvent.change(screen.getByLabelText('마무리 기록'), { target: { value: '스팸입니다.' } });
    fireEvent.click(screen.getByRole('button', { name: /종결하기/ }));

    await waitFor(() => expect(screen.getByRole('status').textContent).toContain('새로 고쳐'));
    expect(screen.getByRole('status').textContent).not.toContain('잠시 후');
  });
});
