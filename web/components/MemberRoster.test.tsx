/** 구성원 명부의 표·단일 소속 종료·같은 범위 역할 변경 (PLAN_66 IAM-01).
 * 일괄 변경 API는 없으므로 구성원별 확인·이유·서버 결과로 관리한다.
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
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

  it('일괄 선택 없이 구성원마다 역할 변경을 확인한다', async () => {
    stub([member(), member({ id: '22222222-2222-4222-8222-222222222222', is_self: false })]);
    const { container } = render(<MemberRoster currentRole="owner" />);

    await waitFor(() => expect(screen.getByRole('table')).toBeTruthy());
    expect(container.querySelector('.bulkbar')).toBeNull();
    expect(container.querySelectorAll('input[type="checkbox"]').length).toBe(0);
    expect(screen.getAllByRole('button', { name: /역할 변경/ })).toHaveLength(2);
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

const STAFF_ID = '22222222-2222-4222-8222-222222222222';
const STORE_ID = '33333333-3333-4333-8333-333333333333';

function staff(overrides: Record<string, unknown> = {}) {
  return member({ id: STAFF_ID, name: '박직원', role: 'staff', store_id: STORE_ID,
    store_name: '1호점', is_self: false, ...overrides });
}

describe('MemberRoster — 소속 종료', () => {
  it.each([
    [409, { code: 'last_tenant_owner' }],
    [403, { code: 'manager_upstream_403' }],
    [502, { code: 'manager_upstream_502' }],
    [200, { item: { id: 'wrong', status: 'inactive' }, changed: true, affected_memberships: 1 }],
    [0, null],
  ])('확인되지 않은 종료 결과 %s 뒤에는 명부 확인 전 재전송하지 않는다', async (status, payload) => {
    const fetcher = vi.fn(async (_url: string, init?: RequestInit) => {
      if (init?.method !== 'POST') return Response.json({ items: [member(), staff()] });
      if (status === 0) throw new TypeError('connection lost after commit');
      return Response.json(payload, { status });
    });
    vi.stubGlobal('fetch', fetcher);
    render(<MemberRoster currentRole="owner" />);
    fireEvent.click(await screen.findByRole('button', { name: '박직원 소속 종료' }));
    const reason = screen.getByLabelText('종료 이유');
    fireEvent.change(reason, { target: { value: '소속 종료' } });
    fireEvent.click(screen.getByRole('button', { name: '소속 종료하기' }));
    await screen.findByRole('alert');
    const submit = screen.getByRole('button', { name: '소속 종료하기' });
    expect(submit.hasAttribute('disabled')).toBe(true);
    expect(reason.hasAttribute('disabled')).toBe(true);
    fireEvent.click(submit);
    fireEvent.submit(submit.closest('form')!);
    expect(fetcher.mock.calls.filter(([, init]) => init?.method === 'POST')).toHaveLength(1);
    fireEvent.click(screen.getByRole('button', { name: '명부 다시 불러오기' }));
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
    await screen.findByRole('table');
    expect(fetcher.mock.calls.filter(([, init]) => init?.method !== 'POST')).toHaveLength(2);
  });

  it.each([[true, 0], [false, 1]])('종료 결과 changed=%s와 영향 수 %s가 모순되면 성공하지 않는다', async (changed, affected) => {
    vi.stubGlobal('fetch', async (_url: string, init?: RequestInit) => init?.method === 'POST'
      ? Response.json({ item: { id: STAFF_ID, status: 'inactive' }, changed, affected_memberships: affected })
      : Response.json({ items: [member(), staff()] }));
    render(<MemberRoster currentRole="owner" />);
    fireEvent.click(await screen.findByRole('button', { name: '박직원 소속 종료' }));
    fireEvent.change(screen.getByLabelText('종료 이유'), { target: { value: '소속 종료' } });
    fireEvent.click(screen.getByRole('button', { name: '소속 종료하기' }));
    await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('종료 결과를 확인하지 못했습니다'));
    expect(screen.getByRole('alertdialog')).toBeTruthy();
    expect(screen.getByRole('row', { name: /박직원/ }).getAttribute('data-unlocked')).toBe('true');
  });

  it.each(['owner', 'store_manager'])('역할 %s가 이용 중지된 직원도 정식 소속 종료한다', async (currentRole) => {
    let ended = false;
    const own = member({ role: currentRole, store_id: currentRole === 'store_manager' ? STORE_ID : null });
    const posts: RequestInit[] = [];
    vi.stubGlobal('fetch', async (_url: string, init?: RequestInit) => {
      if (init?.method === 'POST') {
        posts.push(init);
        ended = true;
        return Response.json({ status: 'ok', item: { id: STAFF_ID, status: 'inactive' },
          changed: true, affected_memberships: 1 });
      }
      return Response.json({ items: [own, staff({ status: ended ? 'inactive' : 'suspended' })] });
    });
    render(<MemberRoster currentRole={currentRole} />);
    await screen.findByText('이용 중지');
    const button = screen.getByRole('button', { name: '박직원 소속 종료' });
    expect(button.hasAttribute('disabled')).toBe(false);
    fireEvent.click(button);
    const confirmation = screen.getByRole('alertdialog', { name: '소속 종료 확인' });
    expect(confirmation.textContent).toContain('박직원');
    fireEvent.change(within(confirmation).getByLabelText('종료 이유'), {
      target: { value: '이용 중지 후 소속 종료' },
    });
    fireEvent.click(within(confirmation).getByRole('button', { name: '소속 종료하기' }));
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
    const row = screen.getByRole('row', { name: /박직원/ });
    expect(within(row).getByText('소속 종료')).toBeTruthy();
    expect(within(row).queryByRole('button')).toBeNull();
    expect(posts).toHaveLength(1);
    expect(JSON.parse(posts[0].body as string)).toEqual({ reason: '이용 중지 후 소속 종료' });
  });

  it.each(['inactive', 'unknown', 'pending', '', null, 7])('종료되었거나 지원하지 않는 상태 %s는 종료 요청을 열지 않는다', async (status) => {
    stub([member(), staff({ status })]);
    render(<MemberRoster currentRole="owner" />);
    await screen.findByRole('table');
    expect(screen.queryByRole('button', { name: '박직원 소속 종료' })).toBeNull();
  });

  it('대상과 이유를 확인하고 한 번만 보내며 실제 명부를 다시 읽는다', async () => {
    let ended = false;
    let finish!: () => void;
    const posts: RequestInit[] = [];
    const fetcher = vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === 'POST') {
        expect(url).toBe(`/api/members/${STAFF_ID}/end`);
        posts.push(init);
        await new Promise<void>((resolve) => { finish = resolve; });
        ended = true;
        return Response.json({ status: 'ok', item: { id: STAFF_ID, status: 'inactive' },
          changed: true, affected_memberships: 1 });
      }
      return Response.json({ items: [member(), staff({ status: ended ? 'inactive' : 'active' })] });
    });
    vi.stubGlobal('fetch', fetcher);
    render(<MemberRoster currentRole="owner" />);
    await waitFor(() => expect(screen.getByRole('button', { name: '박직원 소속 종료' })).toBeTruthy());
    fireEvent.click(screen.getByRole('button', { name: '박직원 소속 종료' }));
    const dialog = screen.getByRole('alertdialog', { name: '소속 종료 확인' });
    expect(dialog.textContent).toContain('박직원');
    expect(dialog.textContent).toContain('1호점');
    expect(document.activeElement).toBe(dialog);
    const submit = within(dialog).getByRole('button', { name: '소속 종료하기' });
    expect(submit.hasAttribute('disabled')).toBe(true);
    fireEvent.change(within(dialog).getByLabelText('종료 이유'), { target: { value: ' 근무 종료 ' } });
    fireEvent.click(submit);
    fireEvent.click(submit);
    expect(posts).toHaveLength(1);
    expect(JSON.parse(posts[0].body as string)).toEqual({ reason: '근무 종료' });
    expect(within(dialog).getByRole('button', { name: '종료 중…' }).hasAttribute('disabled')).toBe(true);
    finish();
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
    await waitFor(() => expect(screen.getByRole('row', { name: /박직원/ }).getAttribute('data-unlocked')).toBe('false'));
    expect(screen.queryByRole('button', { name: '박직원 소속 종료' })).toBeNull();
    expect(fetcher.mock.calls.filter(([, init]) => init?.method !== 'POST').length).toBe(2);
  });

  it('취소는 쓰기를 보내지 않는다', async () => {
    const fetcher = vi.fn(async () => Response.json({ items: [member(), staff()] }));
    vi.stubGlobal('fetch', fetcher);
    render(<MemberRoster currentRole="owner" />);
    fireEvent.click(await screen.findByRole('button', { name: '박직원 소속 종료' }));
    fireEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: '취소' }));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it('현재 역할이 매니저이면 본인 매장의 직원만 종료 대상으로 보여 준다', async () => {
    stub([
      member({ role: 'store_manager', store_id: STORE_ID, name: '매니저' }),
      staff(), staff({ id: '44444444-4444-4444-8444-444444444444', name: '다른 직원', store_id: 'other' }),
      member({ id: '55555555-5555-4555-8555-555555555555', role: 'owner', is_self: false }),
    ]);
    render(<MemberRoster currentRole="store_manager" />);
    await screen.findByRole('button', { name: '박직원 소속 종료' });
    expect(screen.getAllByRole('button', { name: /소속 종료$/ })).toHaveLength(1);
  });

  it.each([undefined, 'staff', 'auditor'])('역할 %s에는 종료 버튼이 없다', async (currentRole) => {
    stub([member(), staff()]);
    render(<MemberRoster currentRole={currentRole} />);
    await screen.findByRole('table');
    expect(screen.queryByRole('button', { name: /소속 종료$/ })).toBeNull();
  });

  it.each([
    [409, '마지막 점주 또는 관리자는 내보낼 수 없습니다.'],
    [403, '이 매장의 구성원 소속을 변경할 권한이 없습니다.'],
  ])('서버 거절 %s를 설명하고 명부를 성공 상태로 바꾸지 않는다', async (status, text) => {
    vi.stubGlobal('fetch', async (_url: string, init?: RequestInit) => init?.method === 'POST'
      ? Response.json({ code: 'manager_upstream_' + status, detail: 'private upstream detail' }, { status })
      : Response.json({ items: [member(), staff()] }));
    render(<MemberRoster currentRole="owner" />);
    fireEvent.click(await screen.findByRole('button', { name: '박직원 소속 종료' }));
    fireEvent.change(screen.getByLabelText('종료 이유'), { target: { value: '종료' } });
    fireEvent.click(screen.getByRole('button', { name: '소속 종료하기' }));
    await waitFor(() => expect(screen.getByRole('alert').textContent).toContain(text));
    expect(document.body.textContent).not.toContain('private upstream detail');
    expect(screen.getByRole('alertdialog')).toBeTruthy();
    expect(screen.getByRole('row', { name: /박직원/ }).getAttribute('data-unlocked')).toBe('true');
  });

  it('다른 대상을 가리키는 성공 응답은 완료로 표시하지 않는다', async () => {
    vi.stubGlobal('fetch', async (_url: string, init?: RequestInit) => init?.method === 'POST'
      ? Response.json({ item: { id: 'wrong', status: 'inactive' }, changed: true, affected_memberships: 1 })
      : Response.json({ items: [member(), staff()] }));
    render(<MemberRoster currentRole="owner" />);
    fireEvent.click(await screen.findByRole('button', { name: '박직원 소속 종료' }));
    fireEvent.change(screen.getByLabelText('종료 이유'), { target: { value: '종료' } });
    fireEvent.click(screen.getByRole('button', { name: '소속 종료하기' }));
    await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('종료 결과를 확인하지 못했습니다'));
    expect(screen.getByRole('alertdialog')).toBeTruthy();
  });
});

describe('MemberRoster — 같은 범위의 역할 변경', () => {
  it.each(['owner', 'hq_admin'])('%s는 직원의 같은 매장 역할만 선택한다', async (currentRole) => {
    stub([member({ role: currentRole }), staff()]);
    render(<MemberRoster currentRole={currentRole} />);
    fireEvent.click(await screen.findByRole('button', { name: '박직원 역할 변경' }));
    const dialog = screen.getByRole('alertdialog', { name: '역할 변경 확인' });
    expect(document.activeElement).toBe(dialog);
    const role = within(dialog).getByLabelText('새 역할');
    expect(within(role).getAllByRole('option').map((option) => option.getAttribute('value')))
      .toEqual(['', 'store_manager', 'auditor']);
    fireEvent.change(role, { target: { value: 'store_manager' } });
    expect(dialog.textContent).toContain('직원 → 매장 관리자');
    expect(dialog.textContent).toContain('1호점');
    expect(dialog.textContent).toContain('매장 범위는 바뀌지 않습니다');
  });

  it('소유자만 관리자 소속을 전 매장 범위로 변경하며 두 역할을 구별한다', async () => {
    stub([member(), member({ id: STAFF_ID, name: '본사 담당자', role: 'hq_admin', is_self: false })]);
    render(<MemberRoster currentRole="owner" />);
    fireEvent.click(await screen.findByRole('button', { name: '본사 담당자 역할 변경' }));
    const dialog = screen.getByRole('alertdialog');
    const role = within(dialog).getByLabelText('새 역할');
    expect(within(role).getAllByRole('option').map((option) => option.getAttribute('value'))).toEqual(['', 'owner']);
    fireEvent.change(role, { target: { value: 'owner' } });
    expect(dialog.textContent).toContain('본사 관리자 → 본사 관리자 (소유자)');
    expect(dialog.textContent).toContain('전 매장');
  });

  it('본사 관리자는 소유자·본사 관리자 변경을 열지 않는다', async () => {
    stub([member({ role: 'hq_admin' }), member({ id: STAFF_ID, is_self: false })]);
    render(<MemberRoster currentRole="hq_admin" />);
    await screen.findByRole('table');
    expect(screen.queryByRole('button', { name: /역할 변경$/ })).toBeNull();
  });

  it.each([undefined, 'staff', 'auditor', 'store_manager'])('역할 %s는 승격 화면을 열지 않는다', async (currentRole) => {
    stub([member({ role: currentRole, store_id: STORE_ID }), staff()]);
    render(<MemberRoster currentRole={currentRole} />);
    await screen.findByRole('table');
    expect(screen.queryByRole('button', { name: /역할 변경$/ })).toBeNull();
  });

  it.each(['suspended', 'inactive', 'unknown', 'pending', '', null, 7])('대상 상태 %s는 변경하지 않는다', async (status) => {
    stub([member(), staff({ status })]);
    render(<MemberRoster currentRole="owner" />);
    await screen.findByRole('table');
    expect(screen.queryByRole('button', { name: '박직원 역할 변경' })).toBeNull();
  });

  it('본인 유효 권한이나 매장 범위가 없으면 변경을 열지 않는다', async () => {
    stub([member({ status: 'suspended' }), staff(), staff({ id: 'no-store', store_id: null })]);
    render(<MemberRoster currentRole="owner" />);
    await screen.findByRole('table');
    expect(screen.queryByRole('button', { name: /역할 변경$/ })).toBeNull();
  });

  it('현재 역할·새 역할·이유를 한 번만 보내고 서버 명부로 갱신한다', async () => {
    let changed = false;
    let finish!: () => void;
    const posts: RequestInit[] = [];
    const fetcher = vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === 'POST') {
        expect(url).toBe(`/api/members/${STAFF_ID}/role`);
        posts.push(init);
        await new Promise<void>((resolve) => { finish = resolve; });
        changed = true;
        return Response.json({ item: { id: STAFF_ID, role: 'store_manager', status: 'active' },
          changed: true, affected_memberships: 1 });
      }
      return Response.json({ items: [member(), staff({ role: changed ? 'store_manager' : 'staff' })] });
    });
    vi.stubGlobal('fetch', fetcher);
    render(<MemberRoster currentRole="owner" />);
    fireEvent.click(await screen.findByRole('button', { name: '박직원 역할 변경' }));
    const dialog = screen.getByRole('alertdialog');
    const submit = within(dialog).getByRole('button', { name: '역할 변경하기' });
    expect(submit.hasAttribute('disabled')).toBe(true);
    fireEvent.change(screen.getByLabelText('새 역할'), { target: { value: 'store_manager' } });
    expect(submit.hasAttribute('disabled')).toBe(true);
    fireEvent.change(screen.getByLabelText('변경 이유'), { target: { value: ' 담당 변경 ' } });
    fireEvent.click(submit); fireEvent.click(submit);
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(screen.getByRole('alertdialog')).toBeTruthy();
    expect(posts).toHaveLength(1);
    expect(JSON.parse(posts[0].body as string)).toEqual({ expectedRole: 'staff', role: 'store_manager', reason: '담당 변경' });
    expect(within(dialog).getByRole('button', { name: '변경 중…' }).hasAttribute('disabled')).toBe(true);
    finish();
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
    const row = await screen.findByRole('row', { name: /박직원/ });
    expect(within(row).getByText('매장 관리자')).toBeTruthy();
    expect(fetcher.mock.calls.filter(([, init]) => init?.method !== 'POST')).toHaveLength(2);
    expect(document.activeElement).toBe(screen.getByRole('heading', { name: '구성원 명부' }));
  });

  it('취소하면 요청 없이 원래 버튼으로 초점을 돌려준다', async () => {
    const fetcher = vi.fn(async () => Response.json({ items: [member(), staff()] }));
    vi.stubGlobal('fetch', fetcher);
    render(<MemberRoster currentRole="owner" />);
    const button = await screen.findByRole('button', { name: '박직원 역할 변경' });
    fireEvent.click(button);
    fireEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: '취소' }));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(document.activeElement).toBe(button);
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it.each([
    ['membership_role_conflict', '현재 역할이 바뀌었습니다'],
    ['membership_not_active', '현재 소속 상태에서는 역할을 변경할 수 없습니다'],
    ['membership_scope_change_requires_explicit_grant', '소속 범위를 바꾸는 역할 변경은 지원하지 않습니다'],
    ['membership_role_already_granted', '이미 같은 범위에 새 역할의 소속이 있습니다'],
    ['last_tenant_owner', '마지막 소유자의 역할은 변경할 수 없습니다'],
  ])('충돌 %s는 명부 재확인을 안내하고 같은 요청 재전송을 막는다', async (code, copy) => {
    const fetcher = vi.fn(async (_url: string, init?: RequestInit) => init?.method === 'POST'
      ? Response.json({ code, detail: 'private upstream detail' }, { status: 409 })
      : Response.json({ items: [member(), staff()] }));
    vi.stubGlobal('fetch', fetcher);
    render(<MemberRoster currentRole="owner" />);
    fireEvent.click(await screen.findByRole('button', { name: '박직원 역할 변경' }));
    fireEvent.change(screen.getByLabelText('새 역할'), { target: { value: 'store_manager' } });
    fireEvent.change(screen.getByLabelText('변경 이유'), { target: { value: '담당 변경' } });
    fireEvent.click(screen.getByRole('button', { name: '역할 변경하기' }));
    await waitFor(() => expect(screen.getByRole('alert').textContent).toContain(copy));
    expect(document.body.textContent).not.toContain('private upstream detail');
    expect(screen.getByRole('button', { name: '역할 변경하기' }).hasAttribute('disabled')).toBe(true);
    expect(within(screen.getByRole('row', { name: /박직원/ })).getByText('직원')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: '명부 다시 불러오기' }));
    await screen.findByRole('table');
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(fetcher).toHaveBeenCalledTimes(3);
  });

  it.each([
    { id: 'wrong', role: 'store_manager', status: 'active' },
    { id: STAFF_ID, role: 'auditor', status: 'active' },
    { id: STAFF_ID, role: 'store_manager', status: 'inactive' },
  ])('다른 대상·역할·상태의 응답을 성공으로 표시하지 않는다', async (item) => {
    vi.stubGlobal('fetch', async (_url: string, init?: RequestInit) => init?.method === 'POST'
      ? Response.json({ item, changed: true, affected_memberships: 1 })
      : Response.json({ items: [member(), staff()] }));
    render(<MemberRoster currentRole="owner" />);
    fireEvent.click(await screen.findByRole('button', { name: '박직원 역할 변경' }));
    fireEvent.change(screen.getByLabelText('새 역할'), { target: { value: 'store_manager' } });
    fireEvent.change(screen.getByLabelText('변경 이유'), { target: { value: '담당 변경' } });
    fireEvent.click(screen.getByRole('button', { name: '역할 변경하기' }));
    await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('역할 변경 결과를 확인하지 못했습니다'));
    expect(screen.getByRole('alertdialog')).toBeTruthy();
  });
});

describe('MemberRoster — 다른 매장 소속 알림 (P71-F022)', () => {
  const staff = (overrides: Record<string, unknown> = {}) =>
    member({
      id: '33333333-3333-4333-8333-333333333333',
      name: '김직원',
      role: 'staff',
      store_id: '44444444-4444-4444-8444-444444444444',
      store_name: '성수점',
      is_self: false,
      ...overrides,
    });

  it('이전 소속이 자동으로 끝나지 않는다고 알리고 이름은 서버가 준 만큼만 쓴다', async () => {
    stub([
      member(),
      staff({ other_active_store_count: 1, other_active_store_names: ['2호점'] }),
    ]);
    render(<MemberRoster />);

    const notice = await screen.findByTestId('other-store-notice');
    expect(notice.textContent).toContain('2호점에도 소속돼 있습니다');
    expect(notice.textContent).toContain('이전 소속은 자동으로 끝나지 않습니다');
  });

  it('매장 이름을 받지 못하면 이름을 지어내지 않는다', async () => {
    stub([member(), staff({ other_active_store_count: 1, other_active_store_names: [] })]);
    render(<MemberRoster />);

    const notice = await screen.findByTestId('other-store-notice');
    expect(notice.textContent).toContain('다른 매장에도 소속돼 있습니다');
  });

  it('다른 소속이 없거나 이미 종료된 행에는 알림이 없다', async () => {
    stub([
      member(),
      staff({ other_active_store_count: 0 }),
      staff({
        id: '55555555-5555-4555-8555-555555555555',
        status: 'inactive',
        other_active_store_count: 1,
        other_active_store_names: ['2호점'],
      }),
    ]);
    render(<MemberRoster />);

    await waitFor(() => expect(screen.getByRole('table')).toBeTruthy());
    expect(screen.queryByTestId('other-store-notice')).toBeNull();
  });
});
