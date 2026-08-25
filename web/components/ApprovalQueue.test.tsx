/**
 * 승인 검토함 — 표 + 일괄 처리 (PLAN_55 Phase C2 · 정본 W-INQ·W-ATT·W-MEMBERS 관용구).
 *
 * 🔴 **제품 전체에 `<table>` 이 0개였다**(실측 2026-08-25). 정본 웹 16화면 중 12화면이
 * 표이고 5화면이 일괄 처리 바를 갖는다 — `41` §2 가 웹에 위임한 일이 *"대량·정밀 작업"*
 * 이기 때문이다. 검토함은 그중에서도 **여러 건을 한 번에 처리하는 것이 본업**인 화면이다.
 *
 * 🔒 **일괄이라고 권한이 넓어지지 않는다.** 각 건은 개별 결정과 **같은 엔드포인트·같은
 *    `expectedPreviewHash`** 로 나간다. 서버가 낡은 해시를 거절하는 성질이 그대로 유지되고,
 *    잠긴 항목(해시 없음)은 선택 자체가 불가능하다.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ApprovalQueue } from './ApprovalQueue';

const HASH = 'a'.repeat(64);

/**
 * 🔒 필드명·id 접두사는 **`lib/approval-queue.ts` 의 파서가 정본**이다.
 *    처음엔 `approval_id`·`risk_tier` 로 지어 썼고 파싱이 통째로 실패했다 — 표가 안 뜨는
 *    이유가 "표를 안 만들어서"인지 "픽스처가 계약과 달라서"인지 구별되지 않았다.
 */
const FIRST = 'approval:11111111-1111-4111-8111-111111111111';
const SECOND = 'approval:22222222-2222-4222-8222-222222222222';
const LOCKED = 'approval:33333333-3333-4333-8333-333333333333';

function item(overrides: Record<string, unknown> = {}) {
  return {
    id: FIRST,
    kind: 'run',
    store_name: '칠곡점',
    target_kind: 'orders',
    action_preview: '발주안 승인 — 원두 외 6품목',
    action_risk_tier: 'R4',
    preview_hash: HASH,
    ...overrides,
  };
}

/** 큐 응답 + 결정 응답을 함께 흉내낸다. 결정 요청 본문을 모아 돌려준다. */
function stubApi(items: unknown[], decide: (body: Record<string, unknown>) => Response) {
  const posted: Record<string, unknown>[] = [];
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
    if (typeof url === 'string' && url.startsWith('/api/approvals') && init?.method === 'POST') {
      const body = JSON.parse(String(init.body)) as Record<string, unknown>;
      posted.push(body);
      return decide(body);
    }
    return new Response(JSON.stringify({ items }), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    });
  });
  return posted;
}

const ok = () =>
  new Response(JSON.stringify({ detail: '결정이 기록되었습니다.' }), { status: 200 });

afterEach(() => vi.unstubAllGlobals());

describe('ApprovalQueue — 표', () => {
  it('검토 대기를 표로 그린다', async () => {
    stubApi([item()], ok);
    render(<ApprovalQueue />);
    expect(await screen.findByRole('table')).toBeTruthy();
    expect(screen.getByRole('columnheader', { name: '매장' })).toBeTruthy();
    expect(screen.getByRole('cell', { name: '칠곡점' })).toBeTruthy();
  });
});

describe('ApprovalQueue — 일괄 처리', () => {
  it('🔒 선택이 0건이면 일괄바가 없다', async () => {
    stubApi([item()], ok);
    render(<ApprovalQueue />);
    await screen.findByRole('table');
    expect(screen.queryByText(/건 선택됨/)).toBeNull();
  });

  it('선택하면 건수와 일괄 행동이 나타난다', async () => {
    stubApi([item(), item({ id: SECOND })], ok);
    render(<ApprovalQueue />);
    await screen.findByRole('table');
    for (const box of screen.getAllByRole('checkbox')) fireEvent.click(box);
    expect(screen.getByText('2건 선택됨')).toBeTruthy();
    expect(screen.getByRole('button', { name: /선택 2건 승인/ })).toBeTruthy();
  });

  it('🔒 잠긴 항목은 선택할 수 없다 — 눌러도 422 인 것을 일괄에 넣지 않는다', async () => {
    stubApi([item(), item({ id: LOCKED, preview_hash: null })], ok);
    render(<ApprovalQueue />);
    await screen.findByRole('table');
    // 체크박스는 결정 가능한 1건에만 있다.
    expect(screen.getAllByRole('checkbox')).toHaveLength(1);
  });

  it('일괄 승인이 선택된 건만, 각자의 해시로 보낸다', async () => {
    const posted = stubApi([item(), item({ id: SECOND })], ok);
    render(<ApprovalQueue />);
    await screen.findByRole('table');
    fireEvent.click(screen.getAllByRole('checkbox')[1]);
    fireEvent.click(screen.getByRole('button', { name: /선택 1건 승인/ }));

    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0]).toEqual({
      approvalId: SECOND,
      decision: 'approve',
      expectedPreviewHash: HASH,
    });
  });

  it('🔴 일부가 실패하면 성공한 것만 빠지고 실패 건수를 말한다', async () => {
    // 🔒 일괄의 진짜 위험은 **부분 실패를 전체 성공으로 보고하는 것**이다. 그러면 점주는
    //    처리되지 않은 건을 처리됐다고 믿고 화면을 닫는다.
    stubApi([item(), item({ id: SECOND })], (body) =>
      body.approvalId === SECOND
        ? new Response(JSON.stringify({ detail: '근거가 바뀌었습니다.' }), { status: 409 })
        : ok(),
    );
    render(<ApprovalQueue />);
    await screen.findByRole('table');
    for (const box of screen.getAllByRole('checkbox')) fireEvent.click(box);
    fireEvent.click(screen.getByRole('button', { name: /선택 2건 승인/ }));

    await waitFor(() => expect(screen.getByRole('status').textContent).toMatch(/1건 처리.*1건 실패/));
    // 실패한 행은 목록에 남는다 — 사라지면 처리된 것으로 읽힌다.
    expect(screen.getAllByRole('row')).toHaveLength(2); // 머리 1 + 실패 1
  });
});
