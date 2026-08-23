/**
 * 확정 승인 요청 버튼의 **렌더와 제출** (PLAN_54 C6 Phase 5 · x4 하네스).
 *
 * 🔴 이 버튼이 생기기 전까지 `POST …/approval-request` 는 소비자가 0건이었고, 확정
 *    보드는 *"확정 가능"* 이라는 초록 배지를 그려 놓고 **할 수 있는 일이 없는** 화면이었다.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ScheduleApprovalRequest } from './ScheduleApprovalRequest';

const DRAFT = 'dddddddd-dddd-4ddd-8ddd-dddddddddddd';

function preparation(overrides: Record<string, unknown> = {}) {
  return {
    id: 'prep-1',
    draft_id: DRAFT,
    draft_version: 2,
    aggregate_payload_hash: 'a'.repeat(64),
    runtime_linkage_status: 'awaiting_approval',
    runtime_linkage_reason: '',
    usable: true,
    approval_request_id: 'approval-1',
    ...overrides,
  };
}

function stubFetch(status: number, body: unknown) {
  const sent: { url: string; init?: RequestInit }[] = [];
  vi.stubGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
    sent.push({ url: String(input), init });
    return { ok: status >= 200 && status < 300, status, json: async () => body };
  });
  return sent;
}

function press() {
  fireEvent.click(screen.getByRole('button', { name: '확정 승인 요청 보내기' }));
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('ScheduleApprovalRequest', () => {
  it('🔒 누르기 전에도 무엇이 일어나는지 말한다 — 확정이 아니라 요청이다', () => {
    render(<ScheduleApprovalRequest draftId={DRAFT} />);
    expect(screen.getByText(/승인 검토함으로 올라갑니다/)).toBeTruthy();
    expect(screen.getByText(/검토함에서 승인해야/)).toBeTruthy();
  });

  it('초안 경로로, 마감과 멱등키만 보낸다', async () => {
    const sent = stubFetch(201, preparation());
    render(<ScheduleApprovalRequest draftId={DRAFT} />);
    press();

    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0].url).toBe(`/api/schedules/drafts/${DRAFT}/approval-request`);
    const body = JSON.parse(String(sent[0].init?.body));
    expect(Object.keys(body).sort()).toEqual(['execute_before', 'idempotency_key']);
    // 🔒 초안 하나당 한 번이다 — 두 번 눌러도 같은 준비가 되어야 한다.
    expect(body.idempotency_key).toBe(`f03:approval-request:${DRAFT}`);
  });

  it('🔴 run 큐에만 올랐으면 검토함 링크를 주지 않는다 — 열어 봐야 없다', async () => {
    stubFetch(201, preparation({ runtime_linkage_status: 'queued' }));
    render(<ScheduleApprovalRequest draftId={DRAFT} />);
    press();

    expect(await screen.findByText(/아직 승인 검토함에는 올라가지 않았습니다/)).toBeTruthy();
    expect(screen.queryByRole('link', { name: '승인 검토함 열기' })).toBeNull();
  });

  it('검토함에 실제로 올라갔으면 그리로 가는 길을 준다', async () => {
    stubFetch(201, preparation());
    render(<ScheduleApprovalRequest draftId={DRAFT} />);
    press();

    expect(await screen.findByText(/승인 검토함에 올라갔습니다/)).toBeTruthy();
    expect(screen.getByRole('link', { name: '승인 검토함 열기' }).getAttribute('href'))
      .toBe('/notifications/approvals');
  });

  it('🔴 201 이라고 검토함에 올라간 것이 아니다 — 막혔으면 그렇게 말한다', async () => {
    stubFetch(201, preparation({
      runtime_linkage_status: 'blocked',
      runtime_linkage_reason: 'kakao_alimtalk connector is not bound',
      usable: false,
    }));
    render(<ScheduleApprovalRequest draftId={DRAFT} />);
    press();

    expect(await screen.findByText(/집행 연결이 열리지 않았습니다/)).toBeTruthy();
    // 🔒 막혔을 때 검토함 링크를 주지 않는다 — 가 봐야 없다.
    expect(screen.queryByRole('link', { name: '승인 검토함 열기' })).toBeNull();
  });

  it('🔒 응답을 못 읽으면 성공이라고 말하지 않는다', async () => {
    stubFetch(201, { id: 'prep-1' });
    render(<ScheduleApprovalRequest draftId={DRAFT} />);
    press();
    expect(await screen.findByText(/확정 요청을 보내지 못했습니다/)).toBeTruthy();
  });

  it('🔒 409 는 낡음이다 — 다시 누르라고 하지 않는다', async () => {
    stubFetch(409, null);
    render(<ScheduleApprovalRequest draftId={DRAFT} />);
    press();
    expect(await screen.findByText(/새로 고친 뒤 다시 요청해 주세요/)).toBeTruthy();
  });
});
