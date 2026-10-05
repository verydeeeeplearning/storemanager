import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { StaffAvailabilityReply } from './StaffAvailabilityReply';
const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const window = { start_at: '2026-10-05T09:00:00.000Z', end_at: '2026-10-05T12:00:00.000Z' };
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status });
function projection(sent = false) { return { data: { id, vacancy_ref: `state:schedule_vacancies:${id}`, shift_start_at: '2026-10-05T17:00:00+09:00', shift_end_at: '2026-10-05T21:00:00+09:00', relations: ['candidate'], candidate_eligible: true,
  response_state: sent ? 'partially_available' : 'not_responded', available_windows: sent ? [window] : [], available_response_options: ['available', 'partially_available', 'unavailable', 'question'], objection_state: 'none' },
  data_source_mode: 'USER_INPUT', effect_capability: 'PROPOSAL_ONLY', available_actions: ['submit_response', ...(sent ? ['withdraw_response'] : [])], projection_as_of: '2026-10-05T12:00:00+09:00' }; }
const receipt = { id, artifact_kind: 'candidate_response', payload_hash: 'a'.repeat(64), effect_capability: 'PROPOSAL_ONLY', external_effect_count: 0 };
afterEach(() => vi.unstubAllGlobals());
async function enterTimes() {
  fireEvent.click(await screen.findByRole('button', { name: '일부 시간 가능' }));
  fireEvent.change(screen.getByLabelText('가능 시작'), { target: { value: '2026-10-05T18:00' } });
  fireEvent.change(screen.getByLabelText('가능 종료'), { target: { value: '2026-10-05T21:00' } });
}
describe('partial reply explicit intent', () => {
  it('sends exact Korean-time subset only after an explicit save without collecting a personal reason', async () => {
    const bodies: string[] = [];
    vi.stubGlobal('fetch', vi.fn(async (_url, init) => {
      if (init?.method === 'POST') { bodies.push(String(init.body)); return json(receipt, 201); }
      return json(projection(bodies.length > 0));
    }));
    render(<StaffAvailabilityReply vacancyId={id} />); await enterTimes();
    expect(bodies).toHaveLength(0);
    fireEvent.click(screen.getByRole('button', { name: '일부 가능 시간 기록' }));
    await screen.findByText('일부 시간 가능으로 응답했습니다');
    expect(JSON.parse(bodies[0])).toMatchObject({ response: 'partially_available', available_windows: [window] });
    expect(Object.keys(JSON.parse(bodies[0])).sort()).toEqual(['available_windows', 'idempotency_key', 'response']);
    expect(screen.queryByLabelText(/사유/)).toBeNull();
  });
  it('keeps empty/full/outside windows unsendable', async () => {
    const post = vi.fn(); vi.stubGlobal('fetch', vi.fn(async (_url, init) => { if (init?.method === 'POST') post(); return json(projection()); }));
    render(<StaffAvailabilityReply vacancyId={id} />);
    fireEvent.click(await screen.findByRole('button', { name: '일부 시간 가능' }));
    const save = screen.getByRole('button', { name: '일부 가능 시간 기록' }); expect((save as HTMLButtonElement).disabled).toBe(true);
    for (const start of ['2026-10-05T17:00', '2026-10-05T16:00', '2026-10-05T22:00']) {
      fireEvent.change(screen.getByLabelText('가능 시작'), { target: { value: start } });
      fireEvent.change(screen.getByLabelText('가능 종료'), { target: { value: '2026-10-05T21:00' } });
      expect((save as HTMLButtonElement).disabled).toBe(true); fireEvent.click(save);
    }
    expect(post).not.toHaveBeenCalled();
  });
  it('locks the exact time command after a lost response and replays the same body/key', async () => {
    const bodies: string[] = []; vi.stubGlobal('fetch', vi.fn(async (_url, init) => {
      if (init?.method !== 'POST') return json(projection()); bodies.push(String(init.body));
      if (bodies.length === 1) throw new TypeError('lost'); return json(receipt, 201);
    }));
    render(<StaffAvailabilityReply vacancyId={id} />); await enterTimes();
    fireEvent.click(screen.getByRole('button', { name: '일부 가능 시간 기록' }));
    const retry = await screen.findByRole('button', { name: '같은 응답 다시 보내기' });
    expect((screen.getByLabelText('가능 시작') as HTMLInputElement).disabled).toBe(true); expect((screen.getByLabelText('가능 종료') as HTMLInputElement).disabled).toBe(true);
    fireEvent.click(retry); await screen.findByText(/응답이 기록되었습니다/);
    expect(bodies).toHaveLength(2); expect(bodies[1]).toBe(bodies[0]);
  });
});
