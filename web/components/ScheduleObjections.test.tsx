import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ScheduleObjectionForm } from '@/components/ScheduleObjectionForm';
import { ScheduleObjectionsPanel } from '@/components/ScheduleObjectionsPanel';
import type { ParticipantPublication } from '@/lib/schedule-acknowledgement';

const CONF = '11111111-1111-4111-8111-111111111111';
const HASH = 'a'.repeat(64);

const publication: ParticipantPublication = {
  confirmationId: CONF,
  cycleId: '22222222-2222-4222-8222-222222222222',
  storeId: '33333333-3333-4333-8333-333333333333',
  weekStart: '2026-10-05',
  draftVersion: 2,
  contentSha256: HASH,
  ownShifts: [
    { assignmentId: 'a1', startAt: '2026-10-05T09:00:00Z', endAt: '2026-10-05T13:00:00Z', breakMinutes: 0, role: null },
  ],
  acknowledgement: null,
};

function objectionJson(over: Record<string, unknown> = {}) {
  return {
    objection_id: 'o1',
    confirmation_id: CONF,
    cycle_id: publication.cycleId,
    store_id: publication.storeId,
    draft_version: 2,
    staff_id: 'staff-a',
    assignment_id: null,
    reason: '수업이 있습니다',
    created_at: '2026-10-04T01:00:00Z',
    current: true,
    state: 'open',
    response: null,
    ...over,
  };
}

function json(payload: unknown, status = 200) {
  return new Response(JSON.stringify(payload), { status, headers: { 'content-type': 'application/json' } });
}

afterEach(() => vi.unstubAllGlobals());

describe('직원 이견 작성', () => {
  it('이견은 근무표를 바꾸지 않는다고 말하고, 정확한 공개본에 묶어 보낸다', async () => {
    const calls: Array<{ url: string; body: Record<string, unknown> }> = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        calls.push({ url: String(input), body: JSON.parse(String(init?.body)) });
        return json(objectionJson(), 201);
      }),
    );
    const saved: unknown[] = [];
    render(<ScheduleObjectionForm publication={publication} existing={[]} onSaved={(item) => saved.push(item)} />);
    expect(screen.getByText(/이견을 남겨도 근무표는 바뀌지 않습니다/)).toBeTruthy();

    fireEvent.change(screen.getByLabelText('이견 내용'), { target: { value: '수업이 있습니다' } });
    fireEvent.click(screen.getByRole('button', { name: '이견 남기기' }));

    await waitFor(() => expect(saved).toHaveLength(1));
    expect(calls[0]?.url).toBe(`/api/schedules/confirmations/${CONF}/objections`);
    expect(calls[0]?.body).toMatchObject({
      expected_draft_version: 2,
      expected_content_sha256: HASH,
      reason: '수업이 있습니다',
    });
    expect(calls[0]?.body).not.toHaveProperty('assignment_id');
    expect(calls[0]?.body.idempotency_key).toBeTruthy();
  });

  it('🔒 공개본이 바뀌어 409가 오면 저장된 것처럼 말하지 않는다', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json({ detail: 'x' }, 409)));
    const saved: unknown[] = [];
    render(<ScheduleObjectionForm publication={publication} existing={[]} onSaved={(item) => saved.push(item)} />);
    fireEvent.change(screen.getByLabelText('이견 내용'), { target: { value: '수업이 있습니다' } });
    fireEvent.click(screen.getByRole('button', { name: '이견 남기기' }));
    await screen.findByText(/근무표가 바뀌었습니다/);
    expect(saved).toHaveLength(0);
  });
});

describe('점주 이견 패널', () => {
  it('근무 주기를 바꾸면 이전 주기의 처리 선택을 새 이견에 적용하지 않는다', async () => {
    const otherCycle = '44444444-4444-4444-8444-444444444444';
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
      const other = String(input).includes(otherCycle);
      return json({ items: [objectionJson(other
        ? { objection_id: 'o2', cycle_id: otherCycle, reason: '새 주기 이견입니다' } : {})] });
    }));
    const { rerender } = render(<ScheduleObjectionsPanel cycleId={publication.cycleId} staffName={() => '직원 A'} />);
    await screen.findByLabelText('처리');
    fireEvent.change(screen.getByLabelText('처리'), { target: { value: 'revision_planned' } });
    rerender(<ScheduleObjectionsPanel cycleId={otherCycle} staffName={() => '직원 B'} />);
    await screen.findByText('새 주기 이견입니다');
    expect((screen.getByLabelText('처리') as HTMLSelectElement).value).toBe('noted_no_change');
  });

  it('열린 이견에만 답변 입력이 있고, 답한 이견은 답변을 보여 준다', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        json({
          items: [
            objectionJson(),
            objectionJson({
              objection_id: 'o2',
              state: 'answered',
              current: false,
              response: {
                response_id: 'r2',
                objection_id: 'o2',
                outcome: 'noted_no_change',
                note: '그대로 유지합니다',
                created_at: '2026-10-04T02:00:00Z',
              },
            }),
          ],
        }),
      ),
    );
    render(<ScheduleObjectionsPanel cycleId={publication.cycleId} staffName={() => '직원 A'} />);
    expect(await screen.findByText(/답변 대기/)).toBeTruthy();
    expect(screen.getAllByRole('button', { name: '답변 기록' })).toHaveLength(1);
    expect(screen.getByText(/그대로 유지합니다/)).toBeTruthy();
    expect(screen.getByText(/이전 공개본에 대한 이견/)).toBeTruthy();
  });

  it.each(['upstream', 'sync_throw'])('🔒 읽기에 실패하면 이견 0건으로 그리지 않는다 (%s)', async (failure) => {
    vi.stubGlobal('fetch', vi.fn(() => {
      if (failure === 'sync_throw') throw new TypeError('synthetic network failure');
      return Promise.resolve(json({ detail: 'x' }, 502));
    }));
    render(<ScheduleObjectionsPanel cycleId={publication.cycleId} staffName={() => '직원 A'} />);
    await screen.findByText(/직원 이견을 불러오지 못했습니다/);
    expect(screen.queryByText(/남겨진 직원 이견이 없습니다/)).toBeNull();
  });

  it('답변은 처리 종류와 내용을 정확한 경로로 보낸다', async () => {
    const posts: Array<{ url: string; body: Record<string, unknown> }> = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        if (init?.method === 'POST') {
          posts.push({ url: String(input), body: JSON.parse(String(init.body)) });
          return json({ response_id: 'r1' }, 201);
        }
        return json({ items: [objectionJson()] });
      }),
    );
    render(<ScheduleObjectionsPanel cycleId={publication.cycleId} staffName={() => '직원 A'} />);
    await screen.findByText(/답변 대기/);
    fireEvent.change(screen.getByLabelText('답변 내용'), { target: { value: '다음 주에 조정합니다' } });
    fireEvent.change(screen.getByLabelText('처리'), { target: { value: 'revision_planned' } });
    fireEvent.click(screen.getByRole('button', { name: '답변 기록' }));
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0]?.url).toBe('/api/schedules/objections/o1/response');
    expect(posts[0]?.body).toMatchObject({ outcome: 'revision_planned', note: '다음 주에 조정합니다' });
  });
});
