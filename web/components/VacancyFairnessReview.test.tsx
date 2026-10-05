import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { VacancyFairnessReview } from './VacancyFairnessReview';

const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const objection = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const receipt = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
const store = 'dddddddd-dddd-4ddd-8ddd-dddddddddddd';
function projection(result: string | null = null, actions = ['review_fairness']) {
  return { data: { id, store_id: store, shift_start_at: '2026-10-05T17:00:00+09:00',
    shift_end_at: '2026-10-05T21:00:00+09:00', external_effect_count: 0,
    requests: [{ id: objection, created_at: '2026-10-05T12:00:00+09:00', outcome: result,
      review_ref: result ? `state:schedule_vacancy_artifacts:${receipt}` : null }],
    available_review_outcomes: ['confirmed_fair', 'adjustment_required'] },
    available_actions: actions, effect_capability: 'PROPOSAL_ONLY', data_source_mode: 'USER_INPUT',
    projection_as_of: '2026-10-05T12:00:00+09:00' };
}
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value),
  { status, headers: { 'content-type': 'application/json' } });
const recorded = (result: string) => json({ id: receipt, artifact_kind: 'fairness_review',
  effect_capability: 'PROPOSAL_ONLY', external_effect_count: 0, payload_hash: 'a'.repeat(64),
  payload: { objection_id: objection, outcome: result } }, 201);
afterEach(() => vi.unstubAllGlobals());

describe('VacancyFairnessReview', () => {
  it('uses the minimal shared read and records an explicit result before refreshing the actual receipt', async () => {
    const calls: { url: string; init?: RequestInit }[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url, init) => {
      calls.push({ url: String(url), init });
      if (init?.method === 'POST') return recorded('adjustment_required');
      return json(projection(calls.some((call) => call.init?.method === 'POST') ? 'adjustment_required' : null));
    }));
    render(<VacancyFairnessReview vacancyId={id} storeId={store} />);
    const submit = await screen.findByRole('button', { name: '검토 결과 기록' });
    expect((submit as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole('radio', { name: '조정 필요' }));
    fireEvent.change(screen.getByLabelText('검토 내용'), { target: { value: '배정 시간을 다시 확인합니다.' } });
    fireEvent.click(submit);
    await screen.findByText('검토 결과: 조정 필요');
    const command = calls.find((call) => call.init?.method === 'POST')!;
    expect(command.url).toBe(`/api/vacancies/${id}/fairness-reviews`);
    expect(JSON.parse(String(command.init!.body))).toEqual({ objection_id: objection,
      outcome: 'adjustment_required', reason: '배정 시간을 다시 확인합니다.', idempotency_key: expect.stringMatching(/^vacancy-review:/) });
    expect(calls.filter((call) => call.init?.method !== 'POST')).toHaveLength(2);
    expect(calls[0].url).toBe(`/api/vacancies/${id}/fairness-reviews`);
    expect(calls[0].init?.cache).toBe('no-store');
    expect(screen.queryByRole('button', { name: '검토 결과 기록' })).toBeNull();
  });

  it('retains the exact command after a lost response and never claims a result before its receipt', async () => {
    const sent: string[] = [];
    vi.stubGlobal('fetch', vi.fn(async (_url, init) => {
      if (init?.method !== 'POST') return json(projection(sent.length > 1 ? 'confirmed_fair' : null));
      sent.push(String(init.body));
      if (sent.length === 1) throw new TypeError('synthetic response loss');
      return recorded('confirmed_fair');
    }));
    render(<VacancyFairnessReview vacancyId={id} storeId={store} />);
    fireEvent.click(await screen.findByRole('radio', { name: '기존 요청 유지' }));
    fireEvent.change(screen.getByLabelText('검토 내용'), { target: { value: '요청 범위를 확인했습니다.' } });
    fireEvent.click(screen.getByRole('button', { name: '검토 결과 기록' }));
    const retry = await screen.findByRole('button', { name: '같은 검토 다시 보내기' });
    expect(screen.queryByText('검토 결과: 기존 요청 유지')).toBeNull();
    expect((screen.getByLabelText('검토 내용').closest('fieldset') as HTMLFieldSetElement).disabled).toBe(true);
    fireEvent.click(retry);
    await screen.findByText('검토 결과: 기존 요청 유지');
    expect(sent).toHaveLength(2); expect(sent[1]).toBe(sent[0]);
  });

  it.each([403, 409])('refreshes changed authority/state after %s and does not submit an automatic replacement', async (status) => {
    let reads = 0; const writes = vi.fn();
    vi.stubGlobal('fetch', vi.fn(async (_url, init) => {
      if (init?.method === 'POST') { writes(); return json({}, status); }
      reads += 1; return reads === 1 ? json(projection()) : json({}, 403);
    }));
    render(<VacancyFairnessReview vacancyId={id} storeId={store} />);
    fireEvent.click(await screen.findByRole('radio', { name: '조정 필요' }));
    fireEvent.change(screen.getByLabelText('검토 내용'), { target: { value: '다시 검토합니다.' } });
    fireEvent.click(screen.getByRole('button', { name: '검토 결과 기록' }));
    await screen.findByText('이 계정과 매장으로 요청을 볼 수 없습니다.');
    expect(writes).toHaveBeenCalledOnce();
    expect(screen.queryByRole('button', { name: '검토 결과 기록' })).toBeNull();
  });

  it('keeps denied upstream payloads and controls hidden', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json({ reason: 'private reason' }, 403)));
    render(<VacancyFairnessReview vacancyId={id} storeId={store} />);
    await screen.findByText('이 계정과 매장으로 요청을 볼 수 없습니다.');
    expect(screen.queryByText('private reason')).toBeNull();
    expect(screen.queryByLabelText('검토 내용')).toBeNull();
  });

  it('does not show a previous store or a new command when the returned store does not match current selection', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json(projection())));
    render(<VacancyFairnessReview vacancyId={id} storeId={receipt} />);
    await screen.findByRole('alert');
    expect(screen.queryByLabelText('검토 내용')).toBeNull();
    expect(screen.queryByRole('radio')).toBeNull();
  });

  it('does not invent review permission from a pending request without server actions', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json(projection(null, []))));
    render(<VacancyFairnessReview vacancyId={id} storeId={store} />);
    await screen.findByText('검토를 기록할 권한이 없습니다.');
    expect(screen.queryByRole('radio')).toBeNull();
    await waitFor(() => expect(screen.queryByLabelText('검토 내용')).toBeNull());
  });
});
