/**
 * 결원에서 대체 근무자를 고르고 개정 초안을 만드는 화면 (P71-F019).
 *
 * 개정 초안은 제안일 뿐이므로 화면은 확정 근무가 바뀌지 않았다고 말하고, 서버가 준 선택과 초안
 * 연결만 그린다. 읽지 못했을 때는 '선택 없음'으로 접지 않는다.
 */
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { VacancyRevisionPanel } from './VacancyRevisionPanel';
import { latestSelection, parseVacancyRevision } from '@/lib/vacancy-revision';

const VACANCY = '11111111-1111-4111-8111-111111111111';
const SELECTION = '22222222-2222-4222-8222-222222222222';
const CANDIDATES = [{ staffId: 'staff-b', name: '박대체' }];

function json(payload: unknown, status = 200) {
  return new Response(JSON.stringify(payload), { status, headers: { 'content-type': 'application/json' } });
}

function detail(over: Record<string, unknown> = {}) {
  return {
    data: {
      vacancy: { id: VACANCY },
      selection_proposals: [],
      revision_draft: null,
      ...over,
    },
  };
}

const selected = {
  artifact_kind: 'selection_proposal',
  id: SELECTION,
  subject_staff_id: 'staff-b',
  created_at: '2026-07-14T12:00:00Z',
};

afterEach(() => vi.unstubAllGlobals());

describe('결원 선택 파서', () => {
  it('다른 결원의 응답이나 모양이 어긋난 응답은 거부한다', () => {
    expect(parseVacancyRevision(detail(), VACANCY)).toEqual({ selections: [], revision: null });
    expect(parseVacancyRevision(detail(), 'other')).toBeNull();
    expect(parseVacancyRevision(detail({ selection_proposals: [{ id: 'x' }] }), VACANCY)).toBeNull();
    expect(parseVacancyRevision(detail({ revision_draft: { draft_id: 'd' } }), VACANCY)).toBeNull();
    expect(parseVacancyRevision(null, VACANCY)).toBeNull();
  });

  it('가장 최근 선택을 고른다', () => {
    const read = parseVacancyRevision(
      detail({ selection_proposals: [selected, { ...selected, id: 'later' }] }),
      VACANCY,
    )!;
    expect(latestSelection(read)?.id).toBe('later');
  });
});

describe('VacancyRevisionPanel', () => {
  it('결원을 바꾼 뒤 이전 개정 요청의 결과가 새 결원의 선택 화면을 덮지 않는다', async () => {
    const otherVacancy = '33333333-3333-4333-8333-333333333333';
    const others = [{ staffId: 'staff-c', name: '김새직원' }];
    let finishDraft!: (response: Response) => void;
    const oldDraft = new Promise<Response>((resolve) => { finishDraft = resolve; });
    let completed = false;
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === 'POST') {
        const response = await oldDraft;
        completed = true;
        return response;
      }
      if (String(input).endsWith(otherVacancy)) return json(detail({ vacancy: { id: otherVacancy } }));
      return json(detail({ selection_proposals: [selected], revision_draft: completed
        ? { draft_id: 'd1', cycle_id: 'c1', version: 3, selection_proposal_id: SELECTION } : null }));
    }));
    const { rerender } = render(<VacancyRevisionPanel vacancyId={VACANCY} candidates={CANDIDATES} />);
    fireEvent.click(await screen.findByText('근무표 개정 초안 만들기'));
    rerender(<VacancyRevisionPanel vacancyId={otherVacancy} candidates={others} />);
    await screen.findByLabelText('김새직원 선택');
    await act(async () => { finishDraft(json({ id: 'd1' }, 201)); });
    expect(screen.queryByLabelText('김새직원 선택')).not.toBeNull();
    expect(screen.queryByText(/개정 초안 3판을 만들었습니다/)).toBeNull();
  });

  it.each(['upstream', 'sync_throw'])('읽지 못하면 선택한 직원이 없다고 추정하지 않는다 (%s)', async (failure) => {
    vi.stubGlobal('fetch', vi.fn(() => {
      if (failure === 'sync_throw') throw new TypeError('synthetic network failure');
      return Promise.resolve(json({}, 500));
    }));
    render(<VacancyRevisionPanel vacancyId={VACANCY} candidates={CANDIDATES} />);
    expect(await screen.findByText(/선택한 직원이 없다고 추정하지 않습니다/)).toBeTruthy();
    expect(screen.queryByText('선택')).toBeNull();
  });

  it('직원 id 하나만 보내 선택하고 다시 읽는다', async () => {
    const posts: Array<{ url: string; body: Record<string, unknown> }> = [];
    let phase = 0;
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        if (init?.method === 'POST') {
          posts.push({ url: String(input), body: JSON.parse(String(init.body)) });
          phase = 1;
          return json({ id: SELECTION }, 201);
        }
        return json(detail(phase ? { selection_proposals: [selected] } : {}));
      }),
    );
    render(<VacancyRevisionPanel vacancyId={VACANCY} candidates={CANDIDATES} />);
    fireEvent.click(await screen.findByLabelText('박대체 선택'));

    expect(await screen.findByText('근무표 개정 초안 만들기')).toBeTruthy();
    expect(posts).toHaveLength(1);
    expect(posts[0].url).toBe(`/api/vacancies/${VACANCY}/selection-proposals`);
    expect(Object.keys(posts[0].body).sort()).toEqual(['candidate_id', 'idempotency_key']);
    expect(posts[0].body.candidate_id).toBe('staff-b');
  });

  it('선택 제안 id 하나만 보내 개정 초안을 만들고 확정 근무가 바뀌지 않았다고 말한다', async () => {
    const posts: Array<{ url: string; body: Record<string, unknown> }> = [];
    let made = false;
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        if (init?.method === 'POST') {
          posts.push({ url: String(input), body: JSON.parse(String(init.body)) });
          made = true;
          return json({ id: 'draft' }, 201);
        }
        return json(
          detail({
            selection_proposals: [selected],
            revision_draft: made
              ? { draft_id: 'd1', cycle_id: 'c1', version: 2, selection_proposal_id: SELECTION }
              : null,
          }),
        );
      }),
    );
    render(<VacancyRevisionPanel vacancyId={VACANCY} candidates={CANDIDATES} />);
    expect(await screen.findByText(/박대체/)).toBeTruthy();
    fireEvent.click(screen.getByText('근무표 개정 초안 만들기'));

    expect(await screen.findByText(/확정 근무표는 아직 바뀌지 않았습니다/)).toBeTruthy();
    expect(posts[0].url).toBe(`/api/vacancies/${VACANCY}/revision-drafts`);
    expect(posts[0].body).toEqual({ selection_proposal_id: SELECTION });
    expect(screen.queryByText('근무표 개정 초안 만들기')).toBeNull();
  });

  it('요청이 실패하면 이유를 알리고 상태를 바꾸지 않는다', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) =>
        init?.method === 'POST' ? json({}, 422) : json(detail({ selection_proposals: [selected] })),
      ),
    );
    render(<VacancyRevisionPanel vacancyId={VACANCY} candidates={CANDIDATES} />);
    fireEvent.click(await screen.findByText('근무표 개정 초안 만들기'));
    await waitFor(() => expect(screen.getByText(/개정 초안을 만들지 못했습니다/)).toBeTruthy());
    expect(screen.getByText('근무표 개정 초안 만들기')).toBeTruthy();
  });
});
