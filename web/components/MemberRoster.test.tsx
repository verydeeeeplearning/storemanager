/**
 * 구성원 명부 — 표 (PLAN_55 Phase C8 · 정본 `W-MEMBERS`).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-25)
 *
 * 이름·역할·범위·합류일·상태 **다섯 값**이 한 줄에 ` · ` 로 이어 붙어 있었다.
 * 구성원이 12명이면 그 문장이 12줄이고, *"매니저가 몇 명인가"* 를 세려면 눈으로
 * 문장을 읽어 내려가야 한다. 정본 `W-MEMBERS` 는 표다.
 *
 * ## 🔒 일괄 역할 변경은 만들지 않는다 — 백엔드에 그 문이 없다
 *
 * 계획서 C8 은 *"member table + bulk role change"* 였다. 그런데
 * `src/infrastructure/api/control_plane.py` 의 `/members` 는 **GET 하나뿐**이고
 * 멤버십을 바꾸는 production 경로가 없다(이 컴포넌트의 docstring 이 이미 등재한 사실).
 * 없는 능력에 버튼을 달면 누른 사람이 100% 실패한다 — 이 레포가 동의 철회 버튼에서
 * 이미 겪은 모양이다(`ui-capability-vs-backend-authority`).
 *
 * 🔒 이 단언들은 그 결정을 **센서로** 고정한다. 백엔드에 쓰기 문이 생기면 여기가
 *    빨개지고, 그때 열면 된다(`register-gaps-as-sensors`).
 */
import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { MemberRoster } from './MemberRoster';

function member(overrides: Record<string, unknown> = {}) {
  return {
    // 🔒 필드명은 `lib/member-roster.ts` 파서가 정본이다 — `id`·`name` 이지
    //    `membership_id`·`display_name` 이 아니다. 틀리면 행이 **조용히 건너뛰어진다**.
    id: '11111111-1111-4111-8111-111111111111',
    name: '김점주',
    role: 'owner',
    store_id: null,
    store_name: null,
    status: 'active',
    joined_at: '2026-06-01T00:00:00Z',
    is_self: true,
    ...overrides,
  };
}

function stub(members: unknown[]) {
  vi.stubGlobal('fetch', async () =>
    new Response(JSON.stringify({ items: members }), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    }),
  );
}

afterEach(() => vi.unstubAllGlobals());

describe('MemberRoster — 명부가 표가 된다', () => {
  it('🔴 다섯 값이 각자 열을 갖는다', async () => {
    stub([member()]);
    render(<MemberRoster />);

    await waitFor(() => expect(screen.getByRole('table')).toBeTruthy());
    for (const header of ['구성원', '역할', '범위', '합류']) {
      expect(screen.getByRole('columnheader', { name: header }), `${header} 열이 없다`).toBeTruthy();
    }
  });

  it('🔒 본인은 표시가 남는다 — 명부에서 자기를 못 찾으면 목록을 의심하게 된다', async () => {
    stub([
      member(),
      member({
        id: '22222222-2222-4222-8222-222222222222',
        name: '박알바',
        role: 'staff',
        is_self: false,
      }),
    ]);
    render(<MemberRoster />);

    await waitFor(() => expect(screen.getByRole('table')).toBeTruthy());
    expect(screen.getByText(/김점주/).textContent).toContain('(나)');
    expect(screen.getByText(/박알바/).textContent).not.toContain('(나)');
  });

  it('🔒 `active` 는 열을 만들지 않는다 — 전부 같은 값이면 소음이다', async () => {
    stub([member()]);
    render(<MemberRoster />);

    await waitFor(() => expect(screen.getByRole('table')).toBeTruthy());
    expect(screen.queryByRole('columnheader', { name: '상태' })).toBeNull();
    expect(screen.queryByText('active')).toBeNull();
  });

  it('🔴 `active` 가 아닌 사람이 하나라도 있으면 상태 열이 생긴다', async () => {
    stub([
      member(),
      member({
        id: '22222222-2222-4222-8222-222222222222',
        name: '박알바',
        role: 'staff',
        status: 'suspended',
        is_self: false,
      }),
    ]);
    render(<MemberRoster />);

    await waitFor(() => expect(screen.getByRole('table')).toBeTruthy());
    expect(screen.getByRole('columnheader', { name: '상태' })).toBeTruthy();
    const row = screen.getByText(/박알바/).closest('tr');
    expect(row?.getAttribute('data-unlocked')).toBe('false');
  });

  it('🔒 일괄 역할 변경을 만들지 않는다 — 백엔드에 그 문이 없다', async () => {
    stub([member(), member({ id: '22222222-2222-4222-8222-222222222222', is_self: false })]);
    const { container } = render(<MemberRoster />);

    await waitFor(() => expect(screen.getByRole('table')).toBeTruthy());
    expect(container.querySelector('.bulkbar')).toBeNull();
    expect(container.querySelectorAll('input[type="checkbox"]').length).toBe(0);
    // 🔒 없는 것을 **말한다**. 문장이 사라지면 점주는 버튼을 찾다가 못 찾는다.
    expect(screen.getByText(/내보내는 기능은 아직 없습니다/)).toBeTruthy();
  });

  /*
    🔴 이 검사는 원래 **문구**(`확인하지 못한 것입니다`)를 붙잡고 있었다. 실패 표현을
       한 뼈대로 모으며(PLAN_59 Phase 5) 문구가 `failureCopy` 소유로 옮겨 가자 빨개졌는데,
       **지키려던 사실은 그대로 참이었다** — 못 불러온 것을 "아무도 없다" 로 그리지 않는다.
    🔒 그래서 새 문구로 갈아 끼우지 않고 **사실로 다시 적는다**([[refactor-blinds-the-sensor]]):
       ① 표를 그리지 않는다 ② 실패 표면이 선다 ③ 다시 시도할 길이 있다.
  */
  it('🔒 못 불러온 것을 "아무도 없다"로 그리지 않는다', async () => {
    vi.stubGlobal('fetch', async () => new Response('', { status: 500 }));
    const { container } = render(<MemberRoster />);

    await waitFor(() =>
      expect(container.querySelector('[data-surface-state="failed"]')).toBeTruthy(),
    );
    // ① 빈 표를 그리면 "아무도 없다" 가 된다.
    expect(screen.queryByRole('table')).toBeNull();
    // ② 실패는 낭독기에도 도달한다.
    expect(screen.getByRole('alert')).toBeTruthy();
    // ③ 다시 시도하면 열릴 수 있는 실패이므로 그 길이 있어야 한다.
    expect(screen.getByRole('button', { name: /다시 불러오기/ })).toBeTruthy();
  });

  it('🔒 게이트(503)는 장애와 다른 화면을 낸다 — 재시도를 권하지 않는다', async () => {
    /* 🔒 이 구별이 없으면 점주는 **열리지 않을 새로고침**을 반복한다. 판정은 본문의
       명시 신호(`code`)로만 한다 — 503 전체를 게이트로 접으면 진짜 장애가 "준비 중" 으로
       위장된다. */
    vi.stubGlobal('fetch', async () =>
      new Response(JSON.stringify({ code: 'manager_upstream_feature_disabled' }), {
        status: 503,
        headers: { 'content-type': 'application/json' },
      }),
    );
    const { container } = render(<MemberRoster />);

    await waitFor(() =>
      expect(container.querySelector('[data-surface-state="gated"]')).toBeTruthy(),
    );
    expect(screen.queryByRole('button', { name: /다시 불러오기/ })).toBeNull();
  });
});
