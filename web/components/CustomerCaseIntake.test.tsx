/**
 * 문의 손 등록 **생산자** (PLAN_54 C7 Phase 5 · x4 하네스).
 *
 * 🔴 지키는 사실: **여는 문이 실제로 상류에 닿는다.** F08 목록이 늘 비어 있던 이유가
 *    "문의가 없다" 가 아니라 "받을 문이 없다" 였다.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { CustomerCaseIntake } from './CustomerCaseIntake';

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: () => {} }) }));

afterEach(() => {
  vi.unstubAllGlobals();
});

const STORE = '22222222-2222-4222-8222-222222222222';

type Call = { url: string; body: unknown };

function stubFetch(intake: { status: number; body?: unknown }, summary?: { status: number; body?: unknown }) {
  const calls: Call[] = [];
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    calls.push({ url, body: JSON.parse(String(init.body)) });
    if (url.startsWith('/api/redacted-summaries')) {
      const response = summary ?? { status: 201, body: { ref: 'redacted:note-1' } };
      return {
        ok: response.status < 400,
        status: response.status,
        json: async () => response.body ?? {},
      } as Response;
    }
    return {
      ok: intake.status < 400,
      status: intake.status,
      json: async () => intake.body ?? {},
    } as Response;
  });
  return calls;
}

function openAndFill() {
  fireEvent.click(screen.getByRole('button', { name: '문의 등록' }));
  fireEvent.change(screen.getByLabelText('어디로 들어왔나요'), {
    target: { value: '매장 전화' },
  });
  fireEvent.change(screen.getByLabelText('어떤 내용인가요'), {
    target: { value: '예약이 확인되지 않았다고 하십니다.' },
  });
}

describe('CustomerCaseIntake', () => {
  it('🔴 커넥터가 없다는 사실을 숨기지 않는다 — 목록이 비어 있던 진짜 이유다', () => {
    render(<CustomerCaseIntake storeId={STORE} />);
    expect(screen.getByText(/자동으로 들어오지 않습니다/)).toBeTruthy();
  });

  it('🔴 내용을 먼저 저장하고 그 참조로 문의를 연다', async () => {
    const calls = stubFetch({ status: 201, body: { item: { caseId: 'case-1' } } });
    render(<CustomerCaseIntake storeId={STORE} />);
    openAndFill();
    fireEvent.click(screen.getByRole('button', { name: /등록하기/ }));

    await waitFor(() => expect(calls).toHaveLength(2));
    expect(calls[0].url).toBe('/api/redacted-summaries');
    expect(calls[1].url).toBe('/api/customer-cases');
    const body = calls[1].body as Record<string, unknown>;
    expect(body.storeId).toBe(STORE);
    expect(body.redactedBodyRef).toBe('redacted:note-1');
    expect(body.channelRef).toBe('매장 전화');
    // 🔒 손 등록마다 새 상관 키 — 같은 값이면 백엔드가 두 건을 하나로 묶는다.
    expect(String(body.sourceRef)).toMatch(/^manual:/);
  });

  it('🔴 내용 저장이 거부되면 문의를 열지 않는다 — 가리킬 것 없는 참조를 만들지 않는다', async () => {
    const calls = stubFetch(
      { status: 201 },
      { status: 422, body: { detail: { reason: 'phone_number' } } },
    );
    render(<CustomerCaseIntake storeId={STORE} />);
    openAndFill();
    fireEvent.click(screen.getByRole('button', { name: /등록하기/ }));

    await waitFor(() => expect(screen.getByRole('status')).toBeTruthy());
    expect(calls).toHaveLength(1);
    // 🔒 입력은 그대로 남는다.
    expect((screen.getByLabelText('어떤 내용인가요') as HTMLTextAreaElement).value).toContain(
      '예약',
    );
  });

  it('🔒 채널과 내용이 없으면 보낼 수 없다', () => {
    render(<CustomerCaseIntake storeId={STORE} />);
    fireEvent.click(screen.getByRole('button', { name: '문의 등록' }));
    expect(screen.getByRole('button', { name: /등록하기/ }).hasAttribute('disabled')).toBe(true);
  });

  it('🔒 답변 기한을 몰래 정하지 않고 고르게 한다', () => {
    render(<CustomerCaseIntake storeId={STORE} />);
    fireEvent.click(screen.getByRole('button', { name: '문의 등록' }));
    const options = [
      ...screen.getByLabelText('언제까지 답해야 하나요').querySelectorAll('option'),
    ];
    expect(options.length).toBeGreaterThan(1);
  });
});
