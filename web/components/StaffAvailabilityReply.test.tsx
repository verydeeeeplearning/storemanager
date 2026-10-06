import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { StaffAvailabilityReply } from './StaffAvailabilityReply';

const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
function projection(overrides: Record<string, unknown> = {}, actions = ['submit_response', 'submit_objection']) {
  return { data: { id, vacancy_ref: `state:schedule_vacancies:${id}`, shift_ref: `state:shifts:${id}`,
    shift_start_at: '2026-10-05T17:00:00+09:00', shift_end_at: '2026-10-05T21:00:00+09:00',
    relations: ['candidate'], candidate_eligible: true, response_state: 'not_responded', objection_state: 'none',
    available_response_options: ['available', 'unavailable', 'question'], external_effect_count: 0, ...overrides },
  available_actions: actions, data_source_mode: 'USER_INPUT', effect_capability: 'PROPOSAL_ONLY', projection_as_of: '2026-10-05T12:00:00+09:00' };
}
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
afterEach(() => vi.unstubAllGlobals());

describe('StaffAvailabilityReply', () => {
  it('accepts unavailable without collecting a private reason; recorded response is separate from confirmed schedule', async () => {
    const calls: { url: string; init?: RequestInit }[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url, init) => {
      calls.push({ url: String(url), init });
      if (init?.method === 'POST') return json({ id, artifact_kind: 'candidate_response', payload_hash: 'a'.repeat(64), effect_capability: 'PROPOSAL_ONLY', external_effect_count: 0 }, 201);
      return json(projection({ response_state: calls.some((call) => call.init?.method === 'POST') ? 'unavailable' : 'not_responded' }));
    }));
    render(<StaffAvailabilityReply vacancyId={id} />);
    fireEvent.click(await screen.findByRole('button', { name: '불가' }));
    await screen.findByText('응답이 기록되었습니다. 근무표 확정이나 외부 연락 완료를 뜻하지 않습니다.');
    const body = JSON.parse(calls.find((call) => call.init?.method === 'POST')!.init!.body as string);
    expect(Object.keys(body).sort()).toEqual(['idempotency_key', 'response']);
    expect(body.response).toBe('unavailable');
    expect(body.idempotency_key).toMatch(/^vacancy-self:/);
    expect(screen.queryByLabelText(/사유/)).toBeNull();
  });
  it('preserves the same body and key when the response is lost, and does not claim success', async () => {
    const sent: string[] = [];
    vi.stubGlobal('fetch', vi.fn(async (_url, init) => {
      if (init?.method !== 'POST') return json(projection());
      sent.push(String(init.body));
      if (sent.length === 1) throw new TypeError('response lost');
      return json({ id, artifact_kind: 'candidate_response', payload_hash: 'a'.repeat(64), effect_capability: 'PROPOSAL_ONLY', external_effect_count: 0 }, 201);
    }));
    render(<StaffAvailabilityReply vacancyId={id} />);
    fireEvent.click(await screen.findByRole('button', { name: '가능' }));
    fireEvent.click(await screen.findByRole('button', { name: '같은 응답 다시 보내기' }));
    await screen.findByText(/응답이 기록되었습니다/);
    expect(sent).toHaveLength(2); expect(sent[1]).toBe(sent[0]);
  });
  it('refreshes changed server actions after 409 and does not send another command automatically', async () => {
    let reads = 0; const writes = vi.fn();
    vi.stubGlobal('fetch', vi.fn(async (_url, init) => {
      if (init?.method === 'POST') { writes(); return json({ code: 'manager_upstream_409' }, 409); }
      reads += 1; return json(projection({}, reads > 1 ? [] : ['submit_response']));
    }));
    render(<StaffAvailabilityReply vacancyId={id} />);
    fireEvent.click(await screen.findByRole('button', { name: '가능' }));
    await screen.findByText(/요청 상태가 바뀌었습니다/);
    await waitFor(() => expect(screen.queryByRole('button', { name: '가능' })).toBeNull());
    expect(writes).toHaveBeenCalledOnce();
  });
  it('does not expose data or controls when the current account cannot read the request', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json({ private_note: 'must not display' }, 403)));
    render(<StaffAvailabilityReply vacancyId={id} />);
    await screen.findByText(/이 계정으로 요청을 볼 수 없습니다/);
    expect(screen.queryByRole('button', { name: '가능' })).toBeNull();
    expect(screen.queryByText('must not display')).toBeNull();
  });
  it('keeps the latest denial when an older retry read returns later', async () => {
    let finishOld!: (value: Response) => void;
    const oldRead = new Promise<Response>((resolve) => { finishOld = resolve; });
    vi.stubGlobal('fetch', vi.fn()
      .mockResolvedValueOnce(json({}, 500))
      .mockReturnValueOnce(oldRead)
      .mockResolvedValueOnce(json({}, 403)));
    render(<StaffAvailabilityReply vacancyId={id} />);
    const retry = await screen.findByRole('button', { name: '다시 확인' });
    fireEvent.click(retry);
    fireEvent.click(retry);
    await screen.findByText(/이 계정으로 요청을 볼 수 없습니다/);
    await act(async () => { finishOld(json(projection())); });
    expect(screen.getByText(/이 계정으로 요청을 볼 수 없습니다/)).toBeTruthy();
    expect(screen.queryByRole('button', { name: '가능' })).toBeNull();
  });
  it('offers withdrawal only when the server permits it and records the explicit withdrawal command', async () => {
    const bodies: unknown[] = [];
    vi.stubGlobal('fetch', vi.fn(async (_url, init) => {
      if (init?.method === 'POST') { bodies.push(JSON.parse(init.body)); return json({ id, artifact_kind: 'withdrawal', payload_hash: 'b'.repeat(64), effect_capability: 'PROPOSAL_ONLY', external_effect_count: 0 }, 201); }
      return json(projection({ response_state: 'available' }, ['withdraw_response']));
    }));
    render(<StaffAvailabilityReply vacancyId={id} />);
    fireEvent.click(await screen.findByRole('button', { name: '지원 응답 철회' }));
    await screen.findByText(/응답이 기록되었습니다/);
    expect(bodies[0]).toMatchObject({ reason: '지원 응답을 철회합니다.' });
  });
});

// U08 objection UI slice. Existing six regression cases above are byte-identical.
const reviewButton = '근무 요청 검토 요청';
const reviewReason = '근무 요청 검토를 요청합니다.';
const reviewRecorded = '검토 요청이 기록되었습니다. 근무표 변경이나 검토 처리 완료를 뜻하지 않습니다.';
const reviewRetry = '같은 검토 요청 다시 보내기';
const reviewStates = {
  none: '검토 요청 기록이 없습니다',
  pending: '검토 요청이 기록되어 있습니다',
  reviewed: '검토 결과가 기록되어 있습니다',
};
function objectionReceipt(overrides: Record<string, unknown> = {}) {
  return { id, artifact_kind: 'employee_objection', payload_hash: 'c'.repeat(64),
    effect_capability: 'PROPOSAL_ONLY', external_effect_count: 0, ...overrides };
}

describe('StaffAvailabilityReply — explicit own-request review', () => {
  it('offers server-advertised review to affected staff without candidate options and records only an explicit fixed command', async () => {
    const sent: { url: string; body: Record<string, string> }[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url, init) => {
      if (init?.method === 'POST') {
        sent.push({ url: String(url), body: JSON.parse(String(init.body)) });
        return json(objectionReceipt(), 201);
      }
      return json(projection({ relations: ['affected_staff'], candidate_eligible: null,
        available_response_options: [], objection_state: sent.length ? 'pending' : 'none' }, ['submit_objection']));
    }));
    render(<StaffAvailabilityReply vacancyId={id} />);
    const button = await screen.findByRole('button', { name: reviewButton });
    expect(sent).toHaveLength(0);
    expect(screen.queryByRole('textbox')).toBeNull();
    expect(screen.queryByRole('combobox')).toBeNull();
    fireEvent.click(button);
    await screen.findByText(reviewRecorded);
    await screen.findByText(reviewStates.pending);
    expect(sent).toHaveLength(1);
    expect(sent[0].url).toBe(`/api/vacancies/${id}/objections/me`);
    expect(Object.keys(sent[0].body).sort()).toEqual(['idempotency_key', 'reason']);
    expect(sent[0].body.reason).toBe(reviewReason);
    expect(sent[0].body.idempotency_key).toMatch(/^vacancy-self:/);
    expect(screen.queryByRole('button', { name: '가능' })).toBeNull();
  });

  it('keeps review unavailable when the current server does not advertise submit_objection', async () => {
    const writes = vi.fn();
    vi.stubGlobal('fetch', vi.fn(async (_url, init) => {
      if (init?.method === 'POST') writes();
      return json(projection({}, ['submit_response']));
    }));
    render(<StaffAvailabilityReply vacancyId={id} />);
    await screen.findByText(reviewStates.none);
    expect(screen.queryByRole('button', { name: reviewButton })).toBeNull();
    expect(writes).not.toHaveBeenCalled();
  });

  it.each(['none', 'pending', 'reviewed'] as const)('shows only the current %s review record without inferring fairness or schedule completion', async (state) => {
    vi.stubGlobal('fetch', vi.fn(async () => json(projection({ objection_state: state,
      private_note: 'private review must not display' }, ['submit_objection']))));
    render(<StaffAvailabilityReply vacancyId={id} />);
    await screen.findByText(reviewStates[state]);
    expect(screen.getByRole('button', { name: reviewButton })).toBeTruthy();
    expect(screen.queryByText('private review must not display')).toBeNull();
    expect(screen.queryByText(/공정성이 인정되었습니다|근무표가 변경되었습니다|검토가 완료되었습니다/)).toBeNull();
  });

  it('recovers a lost review result using the complete original body and operation while all new commands remain locked', async () => {
    const sent: { url: string; body: string }[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url, init) => {
      if (init?.method !== 'POST') return json(projection({ response_state: 'available',
        objection_state: sent.length > 1 ? 'pending' : 'none' }, ['submit_response', 'withdraw_response', 'submit_objection']));
      sent.push({ url: String(url), body: String(init.body) });
      if (sent.length === 1) throw new TypeError('actual request result not received');
      return json(objectionReceipt(), 201);
    }));
    render(<StaffAvailabilityReply vacancyId={id} />);
    fireEvent.click(await screen.findByRole('button', { name: reviewButton }));
    await screen.findByText(/저장 결과를 확인하지 못했습니다/);
    expect(screen.queryByText(reviewRecorded)).toBeNull();
    for (const label of [reviewButton, '가능', '불가', '시간 확인 필요', '지원 응답 철회']) {
      expect((screen.getByRole('button', { name: label }) as HTMLButtonElement).disabled).toBe(true);
    }
    fireEvent.click(screen.getByRole('button', { name: reviewRetry }));
    await screen.findByText(reviewRecorded);
    await screen.findByText(reviewStates.pending);
    expect(sent).toHaveLength(2);
    expect(sent[1]).toEqual(sent[0]);
    expect(sent[1].url).toBe(`/api/vacancies/${id}/objections/me`);
  });

  it('reads action withdrawal after a current 409 and does not automatically publish a new review command', async () => {
    let reads = 0;
    const writes: string[] = [];
    vi.stubGlobal('fetch', vi.fn(async (_url, init) => {
      if (init?.method === 'POST') { writes.push(String(init.body)); return json({ code: 'manager_upstream_409' }, 409); }
      reads += 1;
      return json(projection({}, reads > 1 ? [] : ['submit_objection']));
    }));
    render(<StaffAvailabilityReply vacancyId={id} />);
    fireEvent.click(await screen.findByRole('button', { name: reviewButton }));
    await screen.findByText(/요청 상태가 바뀌었습니다/);
    await waitFor(() => expect(screen.queryByRole('button', { name: reviewButton })).toBeNull());
    await screen.findByText(reviewStates.none);
    expect(reads).toBe(2);
    expect(writes).toHaveLength(1);
    expect(screen.queryByRole('button', { name: reviewRetry })).toBeNull();
    expect(screen.queryByText(reviewRecorded)).toBeNull();
  });

  it.each([
    { artifact_kind: 'candidate_response' },
    { payload_hash: 'invalid hash' },
    { external_effect_count: 1 },
  ])('does not accept a wrong or non-proposal objection receipt %j as recorded success', async (badReceipt) => {
    const writes = vi.fn();
    vi.stubGlobal('fetch', vi.fn(async (_url, init) => {
      if (init?.method !== 'POST') return json(projection());
      writes(); return json(objectionReceipt(badReceipt), 201);
    }));
    render(<StaffAvailabilityReply vacancyId={id} />);
    fireEvent.click(await screen.findByRole('button', { name: reviewButton }));
    await screen.findByText(/저장 결과를 확인하지 못했습니다/);
    expect(screen.queryByText(reviewRecorded)).toBeNull();
    expect(screen.queryByText(reviewStates.pending)).toBeNull();
    expect((screen.getByRole('button', { name: reviewButton }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByRole('button', { name: reviewRetry })).toBeTruthy();
    expect(writes).toHaveBeenCalledOnce();
  });

  it('publishes one command for a double click and creates a distinct key only for a later explicit new request', async () => {
    const sent: string[] = [];
    let reads = 0;
    let firstSettled = false;
    let resolveFirst!: (value: Response) => void;
    const first = new Promise<Response>((resolve) => { resolveFirst = resolve; });
    const settleFirst = () => {
      if (!firstSettled) { firstSettled = true; resolveFirst(json(objectionReceipt(), 201)); }
    };
    vi.stubGlobal('fetch', vi.fn(async (_url, init) => {
      if (init?.method !== 'POST') {
        reads += 1;
        return json(projection({ objection_state: sent.length ? 'pending' : 'none' }, ['submit_objection']));
      }
      sent.push(String(init.body));
      return sent.length === 1 ? first : json(objectionReceipt({ id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb' }), 201);
    }));
    const view = render(<StaffAvailabilityReply vacancyId={id} />);
    try {
      const button = await screen.findByRole('button', { name: reviewButton });
      fireEvent.click(button); fireEvent.click(button);
      expect(sent).toHaveLength(1);
      await act(async () => { settleFirst(); });
      await screen.findByText(reviewStates.pending);
      await waitFor(() => expect((screen.getByRole('button', { name: reviewButton }) as HTMLButtonElement).disabled).toBe(false));
      expect(sent).toHaveLength(1);
      fireEvent.click(screen.getByRole('button', { name: reviewButton }));
      await screen.findByText(reviewRecorded);
      await waitFor(() => {
        expect(reads).toBe(3);
        expect((screen.getByRole('button', { name: reviewButton }) as HTMLButtonElement).disabled).toBe(false);
      });
      expect(sent).toHaveLength(2);
      expect(JSON.parse(sent[1]).reason).toBe(reviewReason);
      expect(JSON.parse(sent[1]).idempotency_key).not.toBe(JSON.parse(sent[0]).idempotency_key);
    } finally {
      view.unmount();
      await act(async () => { settleFirst(); await first; });
    }
  });

  it.each([
    { status: 403, body: { private_note: 'private review must not display' }, alert: /이 계정으로 요청을 볼 수 없습니다/ },
    { status: 200, body: projection({ objection_state: 'invalid', private_note: 'private review must not display' }), alert: /요청을 확인하지 못했습니다/ },
  ])('closes review state and controls for unreadable projection status $status', async ({ status, body, alert }) => {
    const writes = vi.fn();
    vi.stubGlobal('fetch', vi.fn(async (_url, init) => {
      if (init?.method === 'POST') writes();
      return json(body, status);
    }));
    render(<StaffAvailabilityReply vacancyId={id} />);
    await screen.findByText(alert);
    expect(screen.queryByRole('button', { name: reviewButton })).toBeNull();
    expect(screen.queryByText(reviewStates.none)).toBeNull();
    expect(screen.queryByText(reviewStates.pending)).toBeNull();
    expect(screen.queryByText(reviewStates.reviewed)).toBeNull();
    expect(screen.queryByText('private review must not display')).toBeNull();
    expect(writes).not.toHaveBeenCalled();
  });
});

describe('PLAN68 own recorded review result', () => {
  it.each(['confirmed_fair', 'adjustment_required'] as const)('renders the saved %s outcome with no reviewer/private text', async (outcome) => {
    const fetch = vi.fn(async (_url: unknown) => json(projection({ objection_state: 'reviewed',
      latest_objection_ref: `state:schedule_vacancy_artifacts:${id}`,
      latest_review_ref: `state:schedule_vacancy_artifacts:${id}`, latest_review_outcome: outcome,
      reason: 'private-hidden', reviewer_id: 'private-hidden' })));
    vi.stubGlobal('fetch', fetch);
    render(<StaffAvailabilityReply vacancyId={id} />);
    await screen.findByText(outcome === 'confirmed_fair' ? '검토 결과: 기존 요청 유지' : '검토 결과: 조정 필요');
    expect(document.body.textContent).not.toContain('private-hidden');
    expect(fetch).toHaveBeenCalledOnce();
    expect(fetch.mock.calls[0][0]).toBe(`/api/vacancies/${id}/me`);
  });
});


it('shows the own approved APP body with publication time and keeps response controls', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => json(projection({ contact_messages: [{ id, phase: 'initial',
    message: '가능한 시간을 응답해 주세요.', channel: 'app', sender_label: '점주 요청',
    availability_state: 'available', published_at: '2026-10-05T11:00:00+09:00' }] }))));
  render(<StaffAvailabilityReply vacancyId={id} />);
  await screen.findByRole('heading', { name: '점주 요청' });
  expect(screen.getByText('가능한 시간을 응답해 주세요.')).toBeTruthy();
  expect(screen.getByText(/게시:/)).toBeTruthy();
  expect((screen.getByRole('button', { name: '가능' }) as HTMLButtonElement).disabled).toBe(false);
  expect(screen.queryByText(/읽음|열람 완료/)).toBeNull();
});
