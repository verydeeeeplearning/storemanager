import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ManagerCompletionPanel } from './ManagerCompletionPanel';

const CASE = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const STORE = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const review = {
  case_id: CASE, store_id: STORE, accepted_snapshot_id: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
  contract_hash: 'a'.repeat(64), case_version: 3,
  completion_conditions: ['상품별 마진과 확인한 근거를 설명합니다'],
  human_confirmation_required: true, latest_confirmation: null,
};
const confirmation = { attestation_id: 'dddddddd-dddd-4ddd-8ddd-dddddddddddd',
  confirmed: true, recorded_at: '2026-10-09T00:00:00Z' };
function json(value: unknown, status = 200) { return new Response(JSON.stringify(value), { status }); }
afterEach(() => vi.unstubAllGlobals());

async function open() {
  render(<ManagerCompletionPanel caseId={CASE} storeId={STORE} />);
  fireEvent.click(screen.getByRole('button', { name: '완료 조건 확인하기' }));
  await screen.findByText(review.completion_conditions[0]);
}

describe('explicit human completion panel', () => {
  it('fetches private conditions on request and never assumes positive confirmation', async () => {
    const fetch = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => json(review));
    vi.stubGlobal('fetch', fetch);
    render(<ManagerCompletionPanel caseId={CASE} storeId={STORE} />);
    expect(fetch).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: '완료 조건 확인하기' }));
    await screen.findByText(review.completion_conditions[0]);
    expect(screen.getByRole('button', { name: '내 확인 기록하기' }).hasAttribute('disabled')).toBe(true);
    expect(String(fetch.mock.calls[0][0])).toContain(`store_id=${STORE}`);
    expect(fetch.mock.calls[0][1]?.cache).toBe('no-store');
  });

  it('keeps the exact reviewed body and idempotency key when the response is lost', async () => {
    let writes = 0;
    const fetch = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method !== 'POST') return json(review);
      if (++writes === 1) throw new TypeError('response lost');
      return json(confirmation);
    }); vi.stubGlobal('fetch', fetch);
    await open();
    fireEvent.click(screen.getByLabelText('완료 조건을 모두 직접 확인했습니다'));
    fireEvent.click(screen.getByRole('button', { name: '내 확인 기록하기' }));
    fireEvent.click(await screen.findByRole('button', { name: '같은 확인 다시 보내기' }));
    await screen.findByText('완료 조건을 직접 확인했다고 기록했습니다.');
    const posts = fetch.mock.calls.filter(([, init]) => init?.method === 'POST');
    expect(posts).toHaveLength(2);
    expect(posts[1][1]?.body).toBe(posts[0][1]?.body);
    expect(JSON.parse(String(posts[0][1]?.body))).toMatchObject({ expected_case_version: 3,
      accepted_snapshot_id: review.accepted_snapshot_id, contract_hash: review.contract_hash, confirmed: true });
    expect(screen.queryByText('업무가 완료되었습니다.')).toBeNull();
  });

  it('records an explicit negative answer as false without fabricating evidence', async () => {
    const fetch = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => init?.method === 'POST'
      ? json({ ...confirmation, confirmed: false }) : json(review)); vi.stubGlobal('fetch', fetch);
    await open();
    fireEvent.click(screen.getByLabelText('아직 완료 조건을 확인하지 못했습니다'));
    fireEvent.click(screen.getByRole('button', { name: '내 확인 기록하기' }));
    await screen.findByText('아직 확인하지 못했다고 기록했습니다.');
    const body = JSON.parse(String(fetch.mock.calls.find(([, init]) => init?.method === 'POST')?.[1]?.body));
    expect(body.confirmed).toBe(false);
    expect(Object.keys(body).sort()).toEqual(['accepted_snapshot_id', 'confirmed', 'contract_hash',
      'expected_case_version', 'idempotency_key', 'store_id']);
  });

  it('requires a new review after version conflict and clears private text after current denial', async () => {
    let reads = 0;
    vi.stubGlobal('fetch', vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === 'POST') return json({}, 409);
      return ++reads === 1 ? json(review) : json({}, 403);
    }));
    await open();
    fireEvent.click(screen.getByLabelText('완료 조건을 모두 직접 확인했습니다'));
    fireEvent.click(screen.getByRole('button', { name: '내 확인 기록하기' }));
    const refresh = await screen.findByRole('button', { name: '완료 조건 다시 확인하기' });
    expect(screen.queryByRole('button', { name: '같은 확인 다시 보내기' })).toBeNull();
    fireEvent.click(refresh);
    await screen.findByText('현재 계정과 매장의 확인 권한을 확인해 주세요.');
    expect(screen.queryByText(review.completion_conditions[0])).toBeNull();
  });
});
