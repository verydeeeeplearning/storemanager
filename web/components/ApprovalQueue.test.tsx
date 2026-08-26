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

  /*
    🔴 **리뷰 A-06 · WCAG 2.2 AA 3.3.4** — 일괄 승인이 한 번 누르면 곧바로 나갔다.
       확인도(`dialog` 0건) 되돌리기도 없었다.
    🔒 확인 단계가 **실제로 막는지**를 먼저 잰다. 확인 패널이 떠 있는 것만 보고 통과시키면,
       패널을 그리면서 요청도 함께 보내는 구현이 초록이 된다.
  */
  it('🔒 일괄은 확인 단계 전에는 아무것도 보내지 않는다 (리뷰 A-06)', async () => {
    const posted = stubApi([item(), item({ id: SECOND })], ok);
    render(<ApprovalQueue />);
    await screen.findByRole('table');
    fireEvent.click(screen.getAllByRole('checkbox')[1]);
    fireEvent.click(screen.getByRole('button', { name: /선택 1건 승인/ }));

    expect(screen.getByRole('alertdialog', { name: '일괄 결정 확인' })).toBeTruthy();
    expect(posted).toHaveLength(0);

    // 🔒 그만두면 정말로 그만둔다.
    fireEvent.click(screen.getByRole('button', { name: '그만두기' }));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(posted).toHaveLength(0);
  });

  it('확인하면 선택된 건만, 각자의 해시로 보낸다', async () => {
    const posted = stubApi([item(), item({ id: SECOND })], ok);
    render(<ApprovalQueue />);
    await screen.findByRole('table');
    fireEvent.click(screen.getAllByRole('checkbox')[1]);
    fireEvent.click(screen.getByRole('button', { name: /선택 1건 승인/ }));
    fireEvent.click(screen.getByRole('button', { name: '1건 승인하기' }));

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
    fireEvent.click(screen.getByRole('button', { name: '2건 승인하기' }));

    await waitFor(() => expect(screen.getByRole('status').textContent).toMatch(/1건 처리.*1건 실패/));
    // 실패한 행은 목록에 남는다 — 사라지면 처리된 것으로 읽힌다.
    expect(screen.getAllByRole('row')).toHaveLength(2); // 머리 1 + 실패 1
  });
});

/**
 * **낱건 결정의 5초 유예** (PLAN_59 Phase 6 · 리뷰 A-06 · DC-05 ②).
 *
 * ⚠️ **접근 이름이 보이는 글자와 다르다** (PLAN_59 Phase 8 · 리뷰 A-21). 같은 이름의
 *    버튼 둘을 구별하려고 `aria-label` 에 대상을 붙였으므로, 여기서는 **끝자리**로
 *    찾는다. 보이는 글자는 그대로다 — 바뀐 것은 스크린리더가 읽는 이름뿐이다.
 *
 * 🔴 `실행 승인 (재개 대기)` 를 **한 번 누르면 곧바로** `POST /api/approvals` 가 나갔다.
 *    확인 다이얼로그도(`dialogNodes: []`) 되돌리는 조작도 없었다. 이 화면에서 가장
 *    되돌리기 어려운 조작인데 그렇다 — WCAG 2.2 AA **3.3.4** 는 되돌리기·검증·확인 중
 *    하나를 요구한다.
 */
describe('ApprovalQueue — 낱건 유예 (리뷰 A-06)', () => {
  it('🔒 누른 즉시 보내지 않고, 되돌릴 시간을 준다', async () => {
    const posted = stubApi([item()], ok);
    render(<ApprovalQueue />);
    await screen.findByRole('table');
    fireEvent.click(screen.getByRole('button', { name: /실행 승인 \(재개 대기\)$/ }));

    expect(posted).toHaveLength(0);
    expect(screen.getByText(/초 뒤 승인합니다/)).toBeTruthy();
    // 🔒 유예 중에는 결정 버튼이 사라진다 — 두 번 눌러 두 결정이 쌓이는 것을 막는다.
    expect(screen.queryByRole('button', { name: /실행 승인 \(재개 대기\)$/ })).toBeNull();
  });

  it('되돌리면 아무것도 보내지 않고 결정 버튼이 돌아온다', async () => {
    const posted = stubApi([item()], ok);
    render(<ApprovalQueue />);
    await screen.findByRole('table');
    fireEvent.click(screen.getByRole('button', { name: /실행 승인 \(재개 대기\)$/ }));
    fireEvent.click(screen.getByRole('button', { name: '되돌리기' }));

    expect(posted).toHaveLength(0);
    expect(screen.getByRole('button', { name: /실행 승인 \(재개 대기\)$/ })).toBeTruthy();
  });

  /*
    🔴 **처음엔 셋 다 유예를 줬고, 그것이 같은 잘못의 반대 방향이었다.** 리뷰의 지적은
       *"확인이 없다"* 가 아니라 **"위험이 다른데 대우가 같다"** 였다 — `제안 채택` 은
       화면 스스로 *"실제 실행은 하지 않습니다"* 라고 적는다.
    🔒 이 음성 대조가 없으면 *"모든 결정에 5초"* 로 되돌아가도 위 두 테스트는 초록이다.
  */
  it('🔒 실행이 없는 제안은 기다리게 하지 않는다 (음성 대조)', async () => {
    // 🔒 id 접두사가 종류의 정본이다 —  이 아니면 파서가 통째로 버린다.
    const posted = stubApi(
      [item({ id: 'proposal:44444444-4444-4444-8444-444444444444', kind: 'proposal' })],
      ok,
    );
    render(<ApprovalQueue />);
    await screen.findByRole('table');
    fireEvent.click(screen.getByRole('button', { name: /제안 채택 \(실행 없음\)$/ }));

    await waitFor(() => expect(posted).toHaveLength(1));
    expect(screen.queryByText(/초 뒤/)).toBeNull();
  });

  it('🔒 유예가 지나면 실제로 보낸다 — 삼키지 않는다', async () => {
    /*
      ⚠️ **이 단언이 없으면 "안 보낸다" 만 지켜진다.** 마찰을 더하다가 결정을 통째로
         잃어버리는 구현이 위 두 테스트를 통과한다([[red-gate-hides-defects]]).
    */
    const posted = stubApi([item()], ok);
    render(<ApprovalQueue />);
    await screen.findByRole('table');
    fireEvent.click(screen.getByRole('button', { name: /실행 승인 \(재개 대기\)$/ }));

    await waitFor(() => expect(posted).toHaveLength(1), { timeout: 8_000 });
    expect(posted[0]).toEqual({
      approvalId: FIRST,
      decision: 'approve',
      expectedPreviewHash: HASH,
    });
  }, 12_000);
});
