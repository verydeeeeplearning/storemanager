/**
 * 연결 현황 보드 (P71-F049 · `W-CONNECTIONS`).
 *
 * 🔴 원래 결함: `GET /v1/manager/connections` 의 BFF 는 있는데 부르는 화면이 없었다.
 *
 * 🔒 재는 것: ① 원장에 있는 사실(마지막 수신, 수신 건수, 격리 건수)만 보이는가 ② 없는 사실을
 *    지어내지 않는가(수신 없음을 '수신 기록 없음' 으로, 계정 연결 여부는 말하지 않음) ③ 실패·권한
 *    없음·빈 목록이 서로 다른 문장인가 ④ 320px 에서 가로로 넘치지 않을 구조인가.
 *    jsdom 에는 레이아웃이 없으므로 ④는 쓰는 CSS 규칙의 폭 보호를 문자열로 확인하는 대리 검사다.
 *    실제 320px 넘침은 브라우저에서 따로 확인해야 한다.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ConnectionsBoard } from './ConnectionsBoard';

afterEach(() => {
  vi.unstubAllGlobals();
});

const STORES = [
  { id: 's1', name: '성수점' },
  { id: 's2', name: '한남점' },
];

function row(overrides: Record<string, unknown> = {}) {
  return {
    connection_id: 'c1',
    connector: 'pos',
    store_id: 's1',
    provider: 'tossplace',
    status: 'active',
    configured_at: '2026-09-10T03:00:00Z',
    credential_configured: null,
    data_evidence: 'connection_record_only',
    delivery_evidence: 'none',
    effect_evidence: 'none',
    last_received_at: null,
    received_event_count: 0,
    quarantined_event_count: 0,
    external_ref_set: true,
    status_changed_at: '2026-09-10T03:00:00Z',
    revoked_at: null,
    status_reason: null,
    next_action: 'none',
    ...overrides,
  };
}

function stubFetch(status: number, body: unknown) {
  const calls: string[] = [];
  vi.stubGlobal('fetch', async (url: string) => {
    calls.push(url);
    return { ok: status < 400, status, json: async () => body } as Response;
  });
  return calls;
}

const ledger = {
  data_evidence: 'webhook_event_ledger',
  last_received_at: '2026-10-10T01:30:00Z',
  received_event_count: 7,
  quarantined_event_count: 2,
};

describe('연결 현황 보드', () => {
  it('BFF 를 부르고 매장별로 연결을 묶어 보여 준다', async () => {
    const calls = stubFetch(200, {
      as_of: '2026-10-10T03:00:00Z',
      items: [row(), row({ connection_id: 'c2', store_id: 's2', provider: 'codef', ...ledger })],
    });
    render(<ConnectionsBoard stores={STORES} />);

    await waitFor(() => expect(screen.getByRole('heading', { name: '성수점' })).toBeTruthy());
    expect(calls).toEqual(['/api/manager/connections']);
    expect(screen.getByRole('heading', { name: '한남점' })).toBeTruthy();
    expect(screen.getByText('토스플레이스')).toBeTruthy();
    expect(screen.getByText('코드에프(CODEF)')).toBeTruthy();
  });

  it('수신이 있으면 마지막 수신 시각과 건수와 격리 건수를 보여 준다', async () => {
    stubFetch(200, { as_of: '2026-10-10T03:00:00Z', items: [row(ledger)] });
    render(<ConnectionsBoard stores={STORES} />);

    const card = (await screen.findByText('토스플레이스')).closest('li') as HTMLElement;
    expect(within(card).getByText(/마지막 수신/)).toBeTruthy();
    expect(within(card).queryByText(/수신 기록 없음/)).toBeNull();
    expect(within(card).getByText(/수신 7건/)).toBeTruthy();
    expect(within(card).getByText(/집계 제외 2건/)).toBeTruthy();
  });

  it('수신이 없으면 시각을 지어내지 않고 수신 기록 없음이라고 적는다', async () => {
    stubFetch(200, { as_of: '2026-10-10T03:00:00Z', items: [row()] });
    render(<ConnectionsBoard stores={STORES} />);

    const card = (await screen.findByText('토스플레이스')).closest('li') as HTMLElement;
    expect(within(card).getByText(/수신 기록 없음/)).toBeTruthy();
    expect(within(card).queryByText(/집계 제외/)).toBeNull();
  });

  it('공급자 계정이 지금 연결되어 있는지는 확인하지 않는다고 밝히고, 연결됨이라고 쓰지 않는다', async () => {
    stubFetch(200, { as_of: '2026-10-10T03:00:00Z', items: [row(ledger)] });
    const { container } = render(<ConnectionsBoard stores={STORES} />);

    await screen.findByText('토스플레이스');
    expect(screen.getByText(/공급자 계정이 지금 연결되어 있는지는 확인하지 않습니다/)).toBeTruthy();
    expect(container.textContent).not.toMatch(/연결됨|미연결|정상 연결/);
  });

  it('연결 기록이 없으면 빈 상태를 말한다', async () => {
    stubFetch(200, { as_of: '2026-10-10T03:00:00Z', items: [] });
    render(<ConnectionsBoard stores={STORES} />);

    expect(await screen.findByText(/등록된 연결 기록이 없습니다/)).toBeTruthy();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('권한이 없으면 실패와 다른 문장으로 알린다', async () => {
    stubFetch(403, { error: { code: 'manager_access_denied' } });
    render(<ConnectionsBoard stores={STORES} />);

    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toMatch(/이 계정으로는 연결 현황을 볼 수 없습니다/);
  });

  it('응답 모양이 틀리면 빈 목록이 아니라 불러오지 못했다고 알린다', async () => {
    stubFetch(200, { as_of: '2026-10-10T03:00:00Z', items: [row({ received_event_count: -3 })] });
    render(<ConnectionsBoard stores={STORES} />);

    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toMatch(/불러오지 못했습니다/);
    expect(screen.queryByText(/등록된 연결 기록이 없습니다/)).toBeNull();
  });

  it('이름을 모르는 매장도 숨기지 않는다', async () => {
    stubFetch(200, { as_of: '2026-10-10T03:00:00Z', items: [row({ store_id: 'unknown' })] });
    render(<ConnectionsBoard stores={STORES} />);

    expect(await screen.findByRole('heading', { name: '이름을 확인할 수 없는 매장' })).toBeTruthy();
    expect(screen.getByText('토스플레이스')).toBeTruthy();
  });
});

const STORE_UUID = '11111111-1111-4111-8111-111111111111';
const MANAGED = [{ id: STORE_UUID, name: '성수점' }];
const AT = '2026-10-10T03:00:00Z';

type Call = { url: string; method: string; body: Record<string, unknown> | null };

/** 목록 읽기는 `list` 를 돌려주고, 쓰기는 `writes` 를 순서대로 돌려준다. 호출은 모두 기록한다. */
function stubApi(list: () => unknown, writes: Array<{ status: number; body: unknown }> = []) {
  const calls: Call[] = [];
  const queue = [...writes];
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET';
    calls.push({ url, method, body: init?.body ? JSON.parse(String(init.body)) : null });
    if (method === 'GET') return { ok: true, status: 200, json: async () => list() } as Response;
    const next = queue.shift() ?? { status: 500, body: null };
    return { ok: next.status < 400, status: next.status, json: async () => next.body } as Response;
  });
  return calls;
}

const empty = () => ({ as_of: AT, items: [] });
const created = { status: 201, body: { outcome: 'created', status: 'pending' } };

describe('연결 추가', () => {
  it('점주가 아니면 추가 입력도 해제 버튼도 보이지 않는다', async () => {
    stubApi(() => ({ as_of: AT, items: [row()] }));
    render(<ConnectionsBoard stores={MANAGED} />);

    await screen.findByText('토스플레이스');
    expect(screen.queryByRole('button', { name: '연결 요청' })).toBeNull();
    expect(screen.queryByRole('button', { name: '연결 해제' })).toBeNull();
    expect(screen.queryByRole('button', { name: '번호 수정' })).toBeNull();
    expect(screen.getByText(/점주나 본사 관리자 계정만 할 수 있습니다/)).toBeTruthy();
  });

  it('동의에 체크하기 전에는 요청 버튼이 닫혀 있다', async () => {
    stubApi(empty);
    render(<ConnectionsBoard stores={MANAGED} canManage />);

    const submit = (await screen.findByRole('button', { name: '연결 요청' })) as HTMLButtonElement;
    expect(submit.disabled).toBe(true);
    fireEvent.click(screen.getByLabelText(/수집하는 데 동의합니다/));
    expect(submit.disabled).toBe(false);
  });

  it('고른 값을 snake_case 본문으로 보내고, 성공하면 안내를 보이고 목록을 다시 읽는다', async () => {
    let lists = 0;
    const calls = stubApi(
      () => {
        lists += 1;
        return empty();
      },
      [created],
    );
    render(<ConnectionsBoard stores={MANAGED} canManage />);

    await screen.findByText(/등록된 연결 기록이 없습니다/);
    fireEvent.change(screen.getByLabelText('연결 종류'), { target: { value: 'review' } });
    fireEvent.change(screen.getByLabelText('공급자'), { target: { value: 'naver' } });
    fireEvent.change(screen.getByLabelText(/계정 또는 위치 번호/), { target: { value: ' acct-1 ' } });
    fireEvent.click(screen.getByLabelText(/수집하는 데 동의합니다/));
    fireEvent.click(screen.getByRole('button', { name: '연결 요청' }));

    const status = await screen.findByText(/연결을 요청했습니다/);
    expect(status.textContent).toMatch(/아직 자료를 받지 않습니다/);
    const post = calls.find((call) => call.method === 'POST');
    expect(post).toEqual({
      url: '/api/manager/connections',
      method: 'POST',
      body: {
        store_id: STORE_UUID,
        connector: 'review',
        provider: 'naver',
        external_ref: 'acct-1',
        consent_acknowledged: true,
      },
    });
    await waitFor(() => expect(lists).toBe(2));
  });

  it('번호를 비워 두면 null 로 보낸다', async () => {
    const calls = stubApi(empty, [created]);
    render(<ConnectionsBoard stores={MANAGED} canManage />);

    await screen.findByText(/등록된 연결 기록이 없습니다/);
    fireEvent.click(screen.getByLabelText(/수집하는 데 동의합니다/));
    fireEvent.click(screen.getByRole('button', { name: '연결 요청' }));

    await screen.findByText(/연결을 요청했습니다/);
    expect(calls.find((call) => call.method === 'POST')?.body).toMatchObject({
      connector: 'pos',
      provider: 'tossplace',
      external_ref: null,
    });
  });

  it('입력 칸에 키, 비밀번호, 토큰을 받는 칸이 없다', async () => {
    stubApi(empty);
    const { container } = render(<ConnectionsBoard stores={MANAGED} canManage />);

    await screen.findByRole('button', { name: '연결 요청' });
    expect(container.querySelector('input[type="password"]')).toBeNull();
    const names = Array.from(container.querySelectorAll('input, textarea')).map(
      (el) => `${el.getAttribute('id')} ${el.getAttribute('name')} ${el.getAttribute('placeholder')}`,
    );
    expect(names.join(' ')).not.toMatch(/key|secret|token|password|credential|키|비밀번호|토큰/i);
    expect(screen.getByText(/키, 비밀번호, 토큰은 입력하지 않습니다/)).toBeTruthy();
  });

  it.each([
    [409, 'connection_already_exists', /같은 공급자의 연결이 이미 있습니다/],
    [409, 'external_ref_in_use', /같은 번호를 다른 매장이 이미 쓰고 있습니다/],
    [403, undefined, /이 계정은 연결을 바꿀 수 없습니다/],
    [422, undefined, /입력한 내용을 확인한 뒤/],
    [503, undefined, /요청을 처리하지 못했습니다/],
  ])('실패 %i %s 는 서로 다른 문장으로 알린다', async (status, detail, message) => {
    stubApi(empty, [{ status, body: detail ? { detail } : { code: 'x' } }]);
    render(<ConnectionsBoard stores={MANAGED} canManage />);

    await screen.findByText(/등록된 연결 기록이 없습니다/);
    fireEvent.click(screen.getByLabelText(/수집하는 데 동의합니다/));
    fireEvent.click(screen.getByRole('button', { name: '연결 요청' }));

    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toMatch(message);
  });

  it('이미 있다는 거절을 받으면 낡은 목록을 다시 읽어 그 연결을 보여 준다', async () => {
    let lists = 0;
    stubApi(
      () => {
        lists += 1;
        return lists === 1 ? empty() : { as_of: AT, items: [row({ status: 'pending', next_action: 'wait_for_provider' })] };
      },
      [{ status: 409, body: { detail: 'connection_already_exists' } }],
    );
    render(<ConnectionsBoard stores={MANAGED} canManage />);

    await screen.findByText(/등록된 연결 기록이 없습니다/);
    fireEvent.click(screen.getByLabelText(/수집하는 데 동의합니다/));
    fireEvent.click(screen.getByRole('button', { name: '연결 요청' }));

    expect((await screen.findByRole('alert')).textContent).toMatch(/이미 있습니다/);
    expect(await screen.findByText('연결 대기')).toBeTruthy();
    expect(lists).toBe(2);
  });

  it('입력 오류나 권한 거절에는 목록을 다시 읽지 않는다', async () => {
    let lists = 0;
    stubApi(
      () => {
        lists += 1;
        return empty();
      },
      [{ status: 422, body: null }],
    );
    render(<ConnectionsBoard stores={MANAGED} canManage />);

    await screen.findByText(/등록된 연결 기록이 없습니다/);
    fireEvent.click(screen.getByLabelText(/수집하는 데 동의합니다/));
    fireEvent.click(screen.getByRole('button', { name: '연결 요청' }));

    await screen.findByRole('alert');
    expect(lists).toBe(1);
  });

  it('매장이 없으면 입력 대신 매장 등록을 안내한다', async () => {
    stubApi(empty);
    render(<ConnectionsBoard stores={[]} canManage />);

    expect(await screen.findByText(/연결을 추가할 매장이 없습니다/)).toBeTruthy();
    expect(screen.queryByRole('button', { name: '연결 요청' })).toBeNull();
  });
});

describe('상태별 안내와 수정, 해제', () => {
  const pending = row({
    connection_id: 'c-pending',
    status: 'pending',
    next_action: 'wait_for_provider',
    external_ref_set: false,
  });

  it('연결 대기는 자료를 받지 않는다고 말하고 파일 대체는 준비 중이라고 말한다', async () => {
    stubApi(() => ({ as_of: AT, items: [pending] }));
    render(<ConnectionsBoard stores={MANAGED} />);

    const card = (await screen.findByText('토스플레이스')).closest('li') as HTMLElement;
    expect(within(card).getByText('연결 대기')).toBeTruthy();
    expect(within(card).getByText(/확인이 끝나기 전에는 자료를 받지 않습니다/)).toBeTruthy();
    expect(within(card).getByText(/파일로 대신 올리는 기능은 준비 중입니다/)).toBeTruthy();
    expect(within(card).getByText('외부 번호 미등록')).toBeTruthy();
    expect(within(card).queryByRole('link')).toBeNull();
  });

  it('리뷰 연결은 대체 방법을 약속하지 않는다', async () => {
    stubApi(() => ({
      as_of: AT,
      items: [
        row({
          connector: 'review',
          provider: 'google',
          status: 'pending',
          next_action: 'wait_for_provider',
        }),
      ],
    }));
    render(<ConnectionsBoard stores={MANAGED} />);

    const card = (await screen.findByText('구글')).closest('li') as HTMLElement;
    expect(within(card).queryByText(/파일/)).toBeNull();
    expect(within(card).queryByText(/직접 입력/)).toBeNull();
  });

  it('오류는 이유 코드와 대체 안내를, 해제는 해제 시각과 이력 보존을 말한다', async () => {
    stubApi(() => ({
      as_of: AT,
      items: [
        row({
          connection_id: 'c-err',
          status: 'error',
          status_reason: 'credential_rejected',
          next_action: 'fix_or_use_alternative',
        }),
        row({
          connection_id: 'c-rev',
          provider: 'codef',
          status: 'revoked',
          revoked_at: '2026-10-09T01:00:00Z',
          next_action: 'reconnect',
        }),
      ],
    }));
    render(<ConnectionsBoard stores={MANAGED} />);

    const error = (await screen.findByText('토스플레이스')).closest('li') as HTMLElement;
    expect(within(error).getByText('오류')).toBeTruthy();
    expect(within(error).getByText(/오류 코드 · credential_rejected/)).toBeTruthy();
    const revoked = screen.getByText('코드에프(CODEF)').closest('li') as HTMLElement;
    expect(within(revoked).getByText('해제됨')).toBeTruthy();
    expect(within(revoked).getByText(/이전 수신 기록은 남아 있습니다/)).toBeTruthy();
    expect(within(revoked).getByText(/다시 연결하려면/)).toBeTruthy();
  });

  it('해제는 확인 문구를 거쳐야 하고, 취소하면 아무것도 보내지 않는다', async () => {
    const calls = stubApi(() => ({ as_of: AT, items: [pending] }));
    render(<ConnectionsBoard stores={MANAGED} canManage />);

    fireEvent.click(await screen.findByRole('button', { name: '연결 해제' }));
    const group = screen.getByRole('group', { name: '연결 해제 확인' });
    expect(group.textContent).toMatch(/이미 받은 자료와 기록은 남습니다/);
    expect(group.textContent).toMatch(/공급자 쪽 권한은 이 화면에서 회수되지 않으므로/);
    fireEvent.click(within(group).getByRole('button', { name: '취소' }));

    expect(calls.filter((call) => call.method !== 'GET')).toEqual([]);
    expect(screen.queryByRole('group', { name: '연결 해제 확인' })).toBeNull();
  });

  it('해제 확인을 누르면 confirmed 본문으로 해제 경로를 부른다', async () => {
    const calls = stubApi(
      () => ({ as_of: AT, items: [pending] }),
      [{ status: 200, body: { outcome: 'revoked', status: 'revoked' } }],
    );
    render(<ConnectionsBoard stores={MANAGED} canManage />);

    fireEvent.click(await screen.findByRole('button', { name: '연결 해제' }));
    fireEvent.click(screen.getByRole('button', { name: '해제 확인' }));

    expect((await screen.findByText(/연결을 해제했습니다/)).textContent).toMatch(/기록은 남습니다/);
    expect(calls.find((call) => call.method === 'POST')).toEqual({
      url: '/api/manager/connections/pos/c-pending/revoke',
      method: 'POST',
      body: { confirmed: true },
    });
  });

  it('번호 수정은 PATCH 로 보내고, 입력한 값은 앞뒤 공백을 지운다', async () => {
    const calls = stubApi(
      () => ({ as_of: AT, items: [pending] }),
      [{ status: 200, body: { outcome: 'updated', status: 'pending' } }],
    );
    render(<ConnectionsBoard stores={MANAGED} canManage />);

    fireEvent.click(await screen.findByRole('button', { name: '번호 수정' }));
    fireEvent.change(screen.getByLabelText('가맹점 번호'), { target: { value: ' M-77 ' } });
    fireEvent.click(screen.getByRole('button', { name: '저장' }));

    await screen.findByText(/번호를 저장했습니다/);
    expect(calls.find((call) => call.method === 'PATCH')).toEqual({
      url: '/api/manager/connections/pos/c-pending',
      method: 'PATCH',
      body: { external_ref: 'M-77' },
    });
  });

  it('확인된 연결의 번호를 바꾸면 다시 확인할 때까지 자료를 받지 않는다고 미리 알린다', async () => {
    stubApi(() => ({ as_of: AT, items: [row({ status: 'active' })] }));
    render(<ConnectionsBoard stores={MANAGED} canManage />);

    fireEvent.click(await screen.findByRole('button', { name: '번호 수정' }));
    expect(screen.getByText(/다시 확인할 때까지 자료를 받지 않습니다/)).toBeTruthy();
  });

  it('해제된 연결은 다시 연결 버튼으로 추가 입력을 같은 값으로 채운다', async () => {
    stubApi(() => ({
      as_of: AT,
      items: [
        row({
          provider: 'codef',
          status: 'revoked',
          revoked_at: '2026-10-09T01:00:00Z',
          next_action: 'reconnect',
        }),
      ],
    }));
    render(<ConnectionsBoard stores={MANAGED} canManage />);

    fireEvent.click(await screen.findByRole('button', { name: '다시 연결' }));

    expect((screen.getByLabelText('공급자') as HTMLSelectElement).value).toBe('codef');
    expect((screen.getByLabelText('연결 종류') as HTMLSelectElement).value).toBe('pos');
    expect((screen.getByLabelText(/수집하는 데 동의합니다/) as HTMLInputElement).checked).toBe(false);
  });

  it('새 문구도 연결됨이나 미연결이라고 쓰지 않는다', async () => {
    stubApi(() => ({
      as_of: AT,
      items: [
        pending,
        row({ connection_id: 'c2', status: 'revoked', revoked_at: AT, next_action: 'reconnect' }),
      ],
    }));
    const { container } = render(<ConnectionsBoard stores={MANAGED} canManage />);

    await screen.findAllByText('토스플레이스');
    expect(container.textContent).not.toMatch(/연결됨|미연결|정상 연결/);
  });
});

describe('게시 채널 안내 (F037, F039)', () => {
  it('연결 목록이 어떤 상태여도 승인 대기 안내와 직접 게시 경로가 보인다', async () => {
    for (const [status, body] of [
      [200, { as_of: '2026-10-10T03:00:00Z', items: [] }],
      [200, { as_of: '2026-10-10T03:00:00Z', items: [row()] }],
      [500, {}],
      [403, {}],
    ] as const) {
      stubFetch(status, body);
      const view = render(<ConnectionsBoard stores={STORES} />);
      const region = await screen.findByRole('region', { name: '답글과 게시물 올리기' });
      expect(within(region).getAllByText('승인 대기 중')).toHaveLength(3);
      expect(within(region).getAllByText(/직접 게시/).length).toBeGreaterThanOrEqual(3);
      view.unmount();
    }
  });

  it('안내 구획 문구도 연결 상태 문구를 쓰지 않는다', async () => {
    stubFetch(200, { as_of: '2026-10-10T03:00:00Z', items: [] });
    render(<ConnectionsBoard stores={STORES} />);
    const region = await screen.findByRole('region', { name: '답글과 게시물 올리기' });
    expect(region.textContent).not.toMatch(/연결됨|미연결|정상 연결/);
  });
});

describe('좁은 화면 보호 (대리 검사)', () => {
  const css = readFileSync(join(process.cwd(), 'app/globals.css'), 'utf8');

  it('보드가 쓰는 목록 규칙은 100% 로 폭을 묶는 minmax 를 갖는다', () => {
    const rule = css.match(/\.reg-list\s*\{[^}]*\}/)?.[0] ?? '';
    expect(rule).toMatch(/minmax\(min\(\d+px,\s*100%\)/);
  });

  it('컴포넌트는 고정 폭 인라인 스타일을 쓰지 않는다', () => {
    const source = readFileSync(join(process.cwd(), 'components/ConnectionsBoard.tsx'), 'utf8');
    expect(source).not.toMatch(/style=\{\{[^}]*(width|minWidth)/);
  });
});
