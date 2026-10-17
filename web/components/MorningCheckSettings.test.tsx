import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { MorningCheckSettings } from './MorningCheckSettings';

const STORE = { id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', name: '성수점' };
const OTHER = { id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', name: '합정점' };
const LIMITS = { earliest_time: '05:00', latest_time: '11:30', step_minutes: 30, max_monthly_budget_krw: 300000 };
const OFF = {
  store_id: STORE.id, configured: false, state: 'off', version: 0, epoch: 0, check_time: null, next_check_time: null,
  next_check_from: null, starts_on: null, monthly_budget_krw: null, spent_krw: 0, last_check: null,
  changed_at: null, changed_by_role: null, changed_by_self: false, basis_confirmed_at: null,
  basis_confirmed_role: null, basis_confirmed_by_self: false, can_change: true, feature_available: true, limits: LIMITS,
};
const ON = {
  ...OFF, configured: true, state: 'on', version: 2, epoch: 1, check_time: '09:30', monthly_budget_krw: 30000,
  spent_krw: 1200, last_check: { business_date: '2026-10-09', outcome: 'opened' },
  changed_at: '2026-10-09T01:00:00Z', changed_by_role: 'hq_admin', changed_by_self: false,
  basis_confirmed_at: '2026-10-09T01:00:00Z', basis_confirmed_role: 'hq_admin', basis_confirmed_by_self: false,
};
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

async function openOff(extra = {}) {
  const fetch = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) =>
    init?.method === 'POST' ? reply({ ...ON, ...extra }) : reply({ ...OFF, ...extra }));
  vi.stubGlobal('fetch', fetch);
  render(<MorningCheckSettings stores={[STORE]} />);
  await screen.findByText('꺼짐');
  return fetch;
}
const box = (name: RegExp) => screen.getByRole('checkbox', { name }) as HTMLInputElement;
const posts = (fetch: ReturnType<typeof vi.fn>) => fetch.mock.calls.filter(([, init]) => (init as RequestInit | undefined)?.method === 'POST');

describe('morning check settings screen', () => {
  it('reads one store and shows it off with no time, no limit and nothing pre-checked', async () => {
    const fetch = await openOff();
    expect(String(fetch.mock.calls[0][0])).toBe(`/api/manager/morning-check?store_id=${STORE.id}`);
    expect(screen.getByText('아직 설정한 적이 없습니다.')).toBeTruthy();
    expect(box(/아침 점검 사용/).checked).toBe(false);
    expect((screen.getByLabelText('점검 시각') as HTMLSelectElement).value).toBe('');
    expect((screen.getByLabelText(/매장 월 비용 한도/) as HTMLInputElement).value).toBe('');
    expect(screen.queryByRole('checkbox', { name: /근거와 동의/ })).toBeNull();
    expect((screen.getByRole('button', { name: '변경 저장' }) as HTMLButtonElement).disabled).toBe(true);
  });

  it('offers only the half hours the server allows', async () => {
    await openOff();
    const options = Array.from((screen.getByLabelText('점검 시각') as HTMLSelectElement).options).map((option) => option.value);
    expect(options[0]).toBe('');
    expect(options.slice(1)).toEqual(['05:00', '05:30', '06:00', '06:30', '07:00', '07:30', '08:00', '08:30',
      '09:00', '09:30', '10:00', '10:30', '11:00', '11:30']);
  });

  it('cannot turn on until a time, a limit and the confirmation are given', async () => {
    const fetch = await openOff();
    fireEvent.click(box(/아침 점검 사용/));
    const turnOn = screen.getByRole('button', { name: '아침 점검 켜기' }) as HTMLButtonElement;
    expect(turnOn.disabled).toBe(true);
    expect(screen.getByText('점검 시각을 골라 주세요.')).toBeTruthy();
    expect(screen.getByText('매장 월 비용 한도를 입력해 주세요.')).toBeTruthy();
    fireEvent.change(screen.getByLabelText('점검 시각'), { target: { value: '09:30' } });
    fireEvent.change(screen.getByLabelText(/매장 월 비용 한도/), { target: { value: '30,000' } });
    expect(turnOn.disabled).toBe(true);
    expect(screen.getByText('근거와 동의를 확인해야 켤 수 있습니다.')).toBeTruthy();
    fireEvent.click(box(/자동 아침 점검을 쓰는 것에 대한 근거와 동의를 확인했습니다/));
    expect(turnOn.disabled).toBe(false);
    expect(posts(fetch)).toHaveLength(0);
  });

  it('refuses a limit above the ceiling on the screen and says the ceiling', async () => {
    await openOff();
    fireEvent.click(box(/아침 점검 사용/));
    fireEvent.change(screen.getByLabelText(/매장 월 비용 한도/), { target: { value: '300001' } });
    expect(screen.getByText(/300,000원 이하의 정수로 입력/)).toBeTruthy();
    expect((screen.getByRole('button', { name: '아침 점검 켜기' }) as HTMLButtonElement).disabled).toBe(true);
  });

  it('turns on with every fact, the observed version and one key, then shows the result', async () => {
    const fetch = await openOff();
    fireEvent.click(box(/아침 점검 사용/));
    fireEvent.change(screen.getByLabelText('점검 시각'), { target: { value: '09:30' } });
    fireEvent.change(screen.getByLabelText(/매장 월 비용 한도/), { target: { value: '30000' } });
    fireEvent.click(box(/근거와 동의를 확인했습니다/));
    fireEvent.click(screen.getByRole('button', { name: '아침 점검 켜기' }));
    await screen.findByText(/아침 점검을 켰습니다/);
    const [[url, init]] = posts(fetch);
    expect(String(url)).toBe('/api/manager/morning-check');
    const body = JSON.parse(String((init as RequestInit).body));
    expect(body).toMatchObject({ store_id: STORE.id, enabled: true, check_time: '09:30', monthly_budget_krw: 30000,
      basis_confirmed: true, expected_version: 0, expected_epoch: 0 });
    expect(body.idempotency_key).toMatch(/^morning-check-/);
    expect(screen.getByText('켜짐')).toBeTruthy();
    expect(screen.queryByRole('checkbox', { name: /근거와 동의를 확인했습니다/ })).toBeNull();
  });

  it('tells the owner the check starts tomorrow when the server says today has passed', async () => {
    await openOff({ starts_on: '2026-10-11' });
    fireEvent.click(box(/아침 점검 사용/));
    fireEvent.change(screen.getByLabelText('점검 시각'), { target: { value: '09:30' } });
    fireEvent.change(screen.getByLabelText(/매장 월 비용 한도/), { target: { value: '30000' } });
    fireEvent.click(box(/근거와 동의를 확인했습니다/));
    fireEvent.click(screen.getByRole('button', { name: '아침 점검 켜기' }));
    await screen.findByText(/10월 11일부터 시작합니다/);
  });

  it('shows a fixed reason when the server refuses and sends a fresh key for the corrected request', async () => {
    let call = 0;
    const fetch = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method !== 'POST') return reply(OFF);
      call += 1;
      return call === 1 ? reply({ detail: 'morning_check_budget_required' }, 422) : reply(ON);
    });
    vi.stubGlobal('fetch', fetch);
    render(<MorningCheckSettings stores={[STORE]} />);
    await screen.findByText('꺼짐');
    fireEvent.click(box(/아침 점검 사용/));
    fireEvent.change(screen.getByLabelText('점검 시각'), { target: { value: '09:30' } });
    fireEvent.change(screen.getByLabelText(/매장 월 비용 한도/), { target: { value: '30000' } });
    fireEvent.click(box(/근거와 동의를 확인했습니다/));
    fireEvent.click(screen.getByRole('button', { name: '아침 점검 켜기' }));
    await screen.findByText('매장 월 비용 한도를 입력해야 켤 수 있습니다.');
    fireEvent.click(screen.getByRole('button', { name: '아침 점검 켜기' }));
    await screen.findByText(/아침 점검을 켰습니다/);
    const keys = posts(fetch).map(([, init]) => JSON.parse(String((init as RequestInit).body)).idempotency_key);
    expect(new Set(keys).size).toBe(2);
  });

  it('retries a connection failure with the same key', async () => {
    let call = 0;
    const fetch = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method !== 'POST') return reply(OFF);
      call += 1;
      if (call === 1) throw new TypeError('network down');
      return reply(ON);
    });
    vi.stubGlobal('fetch', fetch);
    render(<MorningCheckSettings stores={[STORE]} />);
    await screen.findByText('꺼짐');
    fireEvent.click(box(/아침 점검 사용/));
    fireEvent.change(screen.getByLabelText('점검 시각'), { target: { value: '09:30' } });
    fireEvent.change(screen.getByLabelText(/매장 월 비용 한도/), { target: { value: '30000' } });
    fireEvent.click(box(/근거와 동의를 확인했습니다/));
    fireEvent.click(screen.getByRole('button', { name: '아침 점검 켜기' }));
    await screen.findByText(/저장하지 못했습니다/);
    fireEvent.click(screen.getByRole('button', { name: '아침 점검 켜기' }));
    await screen.findByText(/아침 점검을 켰습니다/);
    const keys = posts(fetch).map(([, init]) => JSON.parse(String((init as RequestInit).body)).idempotency_key);
    expect(keys[0]).toBe(keys[1]);
  });

  it('shows the current state, the last change and the recorded confirmation', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => reply(ON)));
    render(<MorningCheckSettings stores={[STORE]} />);
    await screen.findByText('켜짐');
    expect(screen.getByText(/점검 시각 · 09:30/)).toBeTruthy();
    expect(screen.getByText(/30,000원/)).toBeTruthy();
    expect(screen.getByText(/이번 달 사용 1,200원/)).toBeTruthy();
    expect(screen.getByText(/10월 9일 · 점검을 열었습니다/)).toBeTruthy();
    expect(screen.getByText(/마지막 변경 ·.*본사 관리자가 변경/)).toBeTruthy();
    expect(screen.getByText(/근거·동의 확인 ·.*본사 관리자가 확인/)).toBeTruthy();
    expect(box(/아침 점검 사용/).checked).toBe(true);
  });

  it('explains a pending new time and that today still follows the old one', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => reply({ ...ON, next_check_time: '11:00', next_check_from: '2026-10-11' })));
    render(<MorningCheckSettings stores={[STORE]} />);
    await screen.findByText(/바꾼 점검 시각 11:00은 10월 11일부터 적용됩니다/);
    expect((screen.getByLabelText('점검 시각') as HTMLSelectElement).value).toBe('11:00');
  });

  it('turns off without asking for a confirmation', async () => {
    const fetch = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) =>
      init?.method === 'POST' ? reply({ ...OFF, configured: true, version: 3, epoch: 2, check_time: '09:30', monthly_budget_krw: 30000 })
        : reply(ON));
    vi.stubGlobal('fetch', fetch);
    render(<MorningCheckSettings stores={[STORE]} />);
    await screen.findByText('켜짐');
    fireEvent.click(box(/아침 점검 사용/));
    expect(screen.queryByRole('checkbox', { name: /근거와 동의를 확인했습니다/ })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '아침 점검 끄기' }));
    await screen.findByText(/아침 점검을 껐습니다/);
    const body = JSON.parse(String((posts(fetch)[0][1] as RequestInit).body));
    expect(body).toMatchObject({ enabled: false, check_time: null, monthly_budget_krw: null, basis_confirmed: false,
      expected_version: 2, expected_epoch: 1 });
    expect(screen.getByText('꺼짐')).toBeTruthy();
  });

  it('saves a new limit of a running check without a new confirmation', async () => {
    const fetch = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) =>
      init?.method === 'POST' ? reply({ ...ON, version: 3, monthly_budget_krw: 50000 }) : reply(ON));
    vi.stubGlobal('fetch', fetch);
    render(<MorningCheckSettings stores={[STORE]} />);
    await screen.findByText('켜짐');
    fireEvent.change(screen.getByLabelText(/매장 월 비용 한도/), { target: { value: '50000' } });
    expect(screen.queryByRole('checkbox', { name: /근거와 동의를 확인했습니다/ })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '변경 저장' }));
    await screen.findByText('저장했습니다.');
    expect(JSON.parse(String((posts(fetch)[0][1] as RequestInit).body))).toMatchObject({
      enabled: true, check_time: '09:30', monthly_budget_krw: 50000, basis_confirmed: false });
  });

  it('keeps the message and reloads the latest state after a conflict', async () => {
    let reads = 0;
    const fetch = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === 'POST') return reply({ detail: 'morning_check_conflict' }, 409);
      reads += 1;
      return reply(reads === 1 ? ON : { ...ON, version: 3, monthly_budget_krw: 70000 });
    });
    vi.stubGlobal('fetch', fetch);
    render(<MorningCheckSettings stores={[STORE]} />);
    await screen.findByText('켜짐');
    fireEvent.change(screen.getByLabelText(/매장 월 비용 한도/), { target: { value: '50000' } });
    fireEvent.click(screen.getByRole('button', { name: '변경 저장' }));
    await waitFor(() => expect(reads).toBe(2));
    await screen.findByText(/70,000원/);
    expect(screen.getByText('그 사이 설정이 바뀌었습니다. 최신 상태를 다시 불러옵니다.')).toBeTruthy();
    expect(posts(fetch)).toHaveLength(1);
  });

  it('says the feature is not provided and only allows turning a running check off', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => reply({ ...ON, feature_available: false })));
    render(<MorningCheckSettings stores={[STORE]} />);
    await screen.findByText(/지금 이 환경에서는 아침 점검 기능을 제공하지 않습니다/);
    expect(screen.getByText(/끄는 것만 할 수 있습니다/)).toBeTruthy();
    cleanup();
    vi.stubGlobal('fetch', vi.fn(async () => reply({ ...OFF, feature_available: false })));
    render(<MorningCheckSettings stores={[STORE]} />);
    await screen.findByText(/켤 수 없고, 값만 미리 저장할 수 있습니다/);
    expect(box(/아침 점검 사용/).disabled).toBe(true);
  });

  it('shows a read-only view without any input for a role that cannot change it', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => reply({ ...ON, can_change: false })));
    render(<MorningCheckSettings stores={[STORE]} />);
    await screen.findByText('켜짐');
    expect(screen.getByText(/점주나 본사 관리자만 바꿀 수 있습니다/)).toBeTruthy();
    expect(screen.queryByRole('checkbox')).toBeNull();
    expect(screen.queryByRole('button', { name: /저장|켜기|끄기/ })).toBeNull();
    expect(screen.queryByLabelText('점검 시각')).toBeNull();
  });

  it('tells a role without access that it cannot see the setting', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => reply({ detail: 'forbidden' }, 403)));
    render(<MorningCheckSettings stores={[STORE]} />);
    await screen.findByText(/이 계정으로는 아침 점검 설정을 볼 수 없습니다/);
    expect(screen.queryByRole('checkbox')).toBeNull();
  });

  it('says the feature is closed when the gateway reports a closed flag, not that the check is off', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => reply({ code: 'manager_upstream_feature_disabled' }, 503)));
    render(<MorningCheckSettings stores={[STORE]} />);
    await screen.findByText(/아침 점검 기능을 아직 열지 않았습니다/);
    expect(screen.queryByText('꺼짐')).toBeNull();
  });

  it('does not call a failed read an off check and offers a retry', async () => {
    let call = 0;
    vi.stubGlobal('fetch', vi.fn(async () => ++call === 1 ? reply({ detail: 'x' }, 500) : reply(OFF)));
    render(<MorningCheckSettings stores={[STORE]} />);
    await screen.findByText(/확인하지 못한 상태입니다/);
    expect(screen.queryByText('꺼짐')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '다시 불러오기' }));
    await screen.findByText('꺼짐');
  });

  it('drops a response whose shape is wrong instead of drawing it', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => reply({ ...OFF, actor_id: 'leak' })));
    render(<MorningCheckSettings stores={[STORE]} />);
    await screen.findByText(/확인하지 못한 상태입니다/);
  });

  it('lets the owner pick a store and loads that store only', async () => {
    const fetch = vi.fn(async (input: RequestInfo | URL) =>
      reply({ ...OFF, store_id: String(input).includes(OTHER.id) ? OTHER.id : STORE.id }));
    vi.stubGlobal('fetch', fetch);
    render(<MorningCheckSettings stores={[STORE, OTHER]} />);
    await screen.findByText('꺼짐');
    fireEvent.change(screen.getByLabelText('매장'), { target: { value: OTHER.id } });
    await waitFor(() => expect(fetch.mock.calls.map(([url]) => String(url))).toContain(
      `/api/manager/morning-check?store_id=${OTHER.id}`));
    expect(screen.getByRole('heading', { name: '합정점' })).toBeTruthy();
  });

  it('makes no read when there is no store', () => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    render(<MorningCheckSettings stores={[]} />);
    expect(fetch).not.toHaveBeenCalled();
    expect(screen.getByText(/설정할 매장이 없습니다/)).toBeTruthy();
  });
});
