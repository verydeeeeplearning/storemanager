/**
 * 업무 지시 — **자동배정의 생산자** (PLAN_57 Phase 5).
 *
 * ## 🔴 이 파일이 지키는 사실
 *
 * 자동배정 라우트는 백엔드에도 BFF 에도 있지만, **누르는 곳이 없으면 0건**이다. 이 레포는
 * 그 모양을 반복해 겪었다 — `web_upload`·`receive_manual_photo` 가 완성된 채로 호출자
 * 0건이었고, 그래서 점검 판정 표가 영구 공백이었다([[readers-without-a-writer]]).
 *
 * ## 🔒 그리고 여기서만 드러나는 결함이 하나 더 있다
 *
 * 상류는 *"정책이 없다"* 를 **200 + `status:"refused"`** 로 돌려준다. 그것을 일반 성공
 * 경로에 태우면 화면은 *"저장했다"* 로 읽고 **아무 일도 안 일어났는데 폼을 비운다** —
 * 점주는 지시가 나간 줄 안다. 오류도 안 난다.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { StaffTaskBoard } from './StaffTaskBoard';

afterEach(() => {
  vi.unstubAllGlobals();
});

/**
 * 🥇 **상류 봉투 그대로** — `snake_case` 다(`parseAssignableMembers`).
 *
 * 🔴 처음엔 `assigneeId`/`displayName` 으로 적었는데, 파서가 그것을 **조용히 버려**
 *    명부가 0명이 됐고 폼 자체가 렌더되지 않았다. 실패는 *"`누구에게` 라벨이 없다"* 로
 *    보여서 원인이 증상을 전혀 닮지 않았다([[empty-table-hides-a-false-green]]).
 */
const MEMBERS = {
  items: [
    { assignee_id: 'staff-1', name: '최민지', role: 'staff', is_self: false },
    { assignee_id: 'staff-2', name: '이서연', role: 'staff', is_self: false },
  ],
};

type Posted = { url: string; body: Record<string, unknown> };

/**
 * `GET` 은 목록·명부를 돌려주고, `POST` 는 `reply` 가 정한다.
 *
 * 🥇 반환 봉투를 백엔드 모양 그대로 둔다 — 자동배정은 `{status, item, refusal}` 이고,
 *    화면이 그중 **`status` 를 보고** 갈라야 한다.
 */
function stubFetch(reply: { ok: boolean; status: number; body: unknown }) {
  const posted: Posted[] = [];
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
    if (!init || init.method === undefined) {
      const body = url.includes('assignable-members') ? MEMBERS : { items: [] };
      return { ok: true, status: 200, json: async () => body } as Response;
    }
    posted.push({ url, body: JSON.parse(String(init.body)) });
    return {
      ok: reply.ok,
      status: reply.status,
      json: async () => reply.body,
    } as Response;
  });
  return posted;
}

async function pickAuto(): Promise<void> {
  await waitFor(() => expect(screen.getByLabelText('누구에게')).toBeTruthy());
  fireEvent.change(screen.getByLabelText('누구에게'), { target: { value: '__auto__' } });
  fireEvent.change(screen.getByLabelText('무엇을 할지'), { target: { value: '마감 점검' } });
}

const ASSIGNED = { status: 'assigned', refusal: null, item: { id: 't-1' } };
const REFUSED = { status: 'refused', refusal: 'policy_absent', item: null };

describe('StaffTaskBoard — 자동배정 생산자', () => {
  it('🔴 "시스템이 고르게 하기" 를 고르면 자동배정 경로로 나간다', async () => {
    const posted = stubFetch({ ok: true, status: 200, body: ASSIGNED });
    render(<StaffTaskBoard storeId="1a2b3c4d-0000-4000-8000-000000000001" />);

    await pickAuto();
    fireEvent.click(screen.getByRole('button', { name: /담당을 골라 지시하기/ }));

    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0].url).toBe('/api/staff-tasks/auto-assign');
    expect(posted[0].body.title).toBe('마감 점검');
    // 🔒 담당자를 담지 않는다 — 담으면 `assignment_origin='auto'` 라는 기록이 거짓이 된다.
    expect(posted[0].body).not.toHaveProperty('assigneeId');
  });

  it('🔒 마감 시각이 23:59 가 아니다 — 그러면 언제나 근무자 없음으로 거절된다', async () => {
    const posted = stubFetch({ ok: true, status: 200, body: ASSIGNED });
    render(<StaffTaskBoard storeId="1a2b3c4d-0000-4000-8000-000000000001" />);

    await pickAuto();
    fireEvent.change(screen.getByLabelText('언제까지 (시각)'), { target: { value: '18:00' } });
    fireEvent.click(screen.getByRole('button', { name: /담당을 골라 지시하기/ }));

    await waitFor(() => expect(posted).toHaveLength(1));
    // 서울 18:00 = 09:00 UTC.
    expect(String(posted[0].body.dueAt)).toContain('T09:00:00');
  });

  it('🔴 거절을 "저장했다" 로 읽지 않는다 — 폼이 그대로 남는다', async () => {
    const posted = stubFetch({ ok: true, status: 200, body: REFUSED });
    render(<StaffTaskBoard storeId="1a2b3c4d-0000-4000-8000-000000000001" />);

    await pickAuto();
    fireEvent.click(screen.getByRole('button', { name: /담당을 골라 지시하기/ }));

    await waitFor(() => expect(posted).toHaveLength(1));
    // 🔒 이유를 그대로 말한다. 셋을 한 문장으로 뭉치면 점주는 무엇을 할지 알 수 없다.
    await waitFor(() =>
      expect(document.body.textContent).toContain('자동배정을 위임한 적이 없습니다'),
    );
    expect((screen.getByLabelText('무엇을 할지') as HTMLInputElement).value).toBe('마감 점검');
  });

  it('🔒 거절은 오류가 아니다 — 붉은 경고로 그리지 않는다', async () => {
    stubFetch({ ok: true, status: 200, body: REFUSED });
    const { container } = render(
      <StaffTaskBoard storeId="1a2b3c4d-0000-4000-8000-000000000001" />,
    );

    await pickAuto();
    fireEvent.click(screen.getByRole('button', { name: /담당을 골라 지시하기/ }));

    await waitFor(() => expect(container.textContent).toContain('위임한 적이 없습니다'));
    expect(container.querySelector('.shell-warn')).toBeNull();
  });

  it('성공하면 제목을 비운다 — 같은 지시를 두 번 내지 않게', async () => {
    stubFetch({ ok: true, status: 200, body: ASSIGNED });
    render(<StaffTaskBoard storeId="1a2b3c4d-0000-4000-8000-000000000001" />);

    await pickAuto();
    fireEvent.click(screen.getByRole('button', { name: /담당을 골라 지시하기/ }));

    await waitFor(() =>
      expect((screen.getByLabelText('무엇을 할지') as HTMLInputElement).value).toBe(''),
    );
  });

  it('🔒 직접 고르면 여전히 원래 경로로 간다', async () => {
    const posted = stubFetch({ ok: true, status: 201, body: { status: 'created', item: {} } });
    render(<StaffTaskBoard storeId="1a2b3c4d-0000-4000-8000-000000000001" />);

    await waitFor(() => expect(screen.getByLabelText('누구에게')).toBeTruthy());
    fireEvent.change(screen.getByLabelText('누구에게'), { target: { value: 'staff-2' } });
    fireEvent.change(screen.getByLabelText('무엇을 할지'), { target: { value: '직접 지시' } });
    fireEvent.click(screen.getByRole('button', { name: /^업무 지시하기$/ }));

    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0].url).toBe('/api/staff-tasks');
    expect(posted[0].body.assigneeId).toBe('staff-2');
  });

  it('🔒 마감 시각 칸은 자동배정일 때만 뜬다', async () => {
    stubFetch({ ok: true, status: 200, body: ASSIGNED });
    render(<StaffTaskBoard storeId="1a2b3c4d-0000-4000-8000-000000000001" />);

    await waitFor(() => expect(screen.getByLabelText('누구에게')).toBeTruthy());
    expect(screen.queryByLabelText('언제까지 (시각)')).toBeNull();

    fireEvent.change(screen.getByLabelText('누구에게'), { target: { value: '__auto__' } });
    expect(screen.getByLabelText('언제까지 (시각)')).toBeTruthy();
  });
});

describe('StaffTaskBoard — 완료 기록 표시 (P71-F022)', () => {
  it('점주 목록이 직원이 직접 완료한 것과 점주가 대신 표시한 것을 구별해 보여준다', async () => {
    vi.stubGlobal('fetch', async (url: string) => {
      const body = url.includes('assignable-members')
        ? MEMBERS
        : {
            items: [
              {
                id: 't-1', title: '오픈 점검', status: 'done', assignee_id: 'staff-1',
                completed_by: 'staff-1', completed_at: '2026-10-10T05:05:00Z',
              },
              {
                id: 't-2', title: '마감 점검', status: 'done', assignee_id: 'staff-2',
                completed_by: 'owner-1', completed_at: '2026-10-10T06:10:00Z',
              },
              { id: 't-3', title: '재고 확인', status: 'done', assignee_id: 'staff-2' },
            ],
          };
      return { ok: true, status: 200, json: async () => body } as Response;
    });
    render(<StaffTaskBoard storeId="1a2b3c4d-0000-4000-8000-000000000001" />);

    await waitFor(() => expect(document.body.textContent).toContain('담당자가 14:05에 완료 표시'));
    expect(document.body.textContent).toContain('관리자가 15:10에 대신 완료 표시');
    // 기록 도입 전의 완료에는 문장을 지어 붙이지 않는다.
    expect(document.body.textContent?.match(/완료 표시/g)).toHaveLength(2);
  });
});
