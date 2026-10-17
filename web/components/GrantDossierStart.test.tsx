/**
 * 준비실에 들어가는 문 (PLAN_54 C9 Phase 6 · x1 하네스).
 *
 * 🔴 **이 파일이 없어서 봉투를 잘못 읽는 것을 아무도 못 봤다.** 다른 쓰기 화면 8종은
 *    전부 `.test.tsx` 가 있는데 준비실 두 화면만 없었고, 그 둘이 하필 이 레포에서
 *    **유일하게 `{data}` 봉투**를 받는 쓰기다(나머지는 `{item}`).
 *
 * 🔒 그래서 stub 은 **실제 백엔드가 주는 모양**을 준다. `{item: {}}` 로 적으면 테스트는
 *    초록이 되고 제품은 계속 깨져 있다 — 대역이 실물보다 관대해지는 그 모양이다.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { GrantDossierStart } from './GrantDossierStart';
import { E2E_CONSENT_TERMS } from '@/lib/consent-contract';
import type { DossierStartContext } from '@/lib/dossier-actions';

const push = vi.fn();
const refresh = vi.fn();

vi.mock('next/navigation', () => ({ useRouter: () => ({ push, refresh }) }));

afterEach(() => {
  vi.unstubAllGlobals();
  push.mockClear();
  refresh.mockClear();
});

const STORE = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const CASE = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';

const CONTEXT: DossierStartContext = {
  opportunityId: 'bizinfo:PBLN_000000000012345',
  sourceVersion: 'a'.repeat(64),
  deadline: '2099-12-31T23:59:59+09:00',
  preparationAllowed: true,
};

type Call = { url: string; body: Record<string, unknown> };

/** 🔒 동의는 `{item}`, 준비실 생성은 `{data}` — **두 봉투가 한 흐름 안에 있다.** */
function stubFetch(createStatus = 201, createBody?: unknown) {
  const calls: Call[] = [];
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    if (url.includes('view=terms')) return new Response(JSON.stringify({ items: E2E_CONSENT_TERMS }));
    if (url.includes('view=mine')) return new Response('{"items":[]}');
    calls.push({ url, body: JSON.parse(String(init.body)) as Record<string, unknown> });
    if (url === '/api/consents') {
      return {
        ok: true,
        status: 201,
        json: async () => ({ item: { id: 'dddddddd-dddd-4ddd-8ddd-dddddddddddd' } }),
      } as Response;
    }
    return {
      ok: createStatus < 400,
      status: createStatus,
      json: async () =>
        createBody ?? {
          data: { case_id: CASE, version: 1, state: 'intake_requested' },
          available_actions: ['cancel'],
        },
    } as Response;
  });
  return calls;
}

function open() {
  render(<GrantDossierStart storeId={STORE} context={CONTEXT} />);
  fireEvent.click(screen.getByRole('button', { name: '서류 준비 시작' }));
}

describe('문이 열리는 조건', () => {
  it('🔒 준비할 수 없는 공고에는 버튼을 만들지 않는다', () => {
    render(
      <GrantDossierStart storeId={STORE} context={{ ...CONTEXT, preparationAllowed: false }} />,
    );
    expect(screen.queryByRole('button', { name: '서류 준비 시작' })).toBeNull();
  });

  it('🔒 누르기 전에 동의 범위와 접수 경계를 말한다', () => {
    open();
    expect(screen.getByText(/목적으로 매장 정보를 쓰는 데 동의/)).toBeTruthy();
    expect(screen.getByText(/접수는 점주가 직접/)).toBeTruthy();
  });
});

describe('성공하면 준비실로 데려간다', () => {
  it('새 회차는 부모 준비실 판과 현재 공고를 보내고 새 준비실로 이동한다', async () => {
    const calls = stubFetch();
    render(<GrantDossierStart storeId={STORE} context={CONTEXT}
      prepareFrom={{ caseId: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', version: 4 }} />);
    fireEvent.click(screen.getByRole('button', { name: '새 준비실 만들기' }));
    await waitFor(() => expect((screen.getByRole('button', { name: '동의하고 시작' }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole('button', { name: '동의하고 시작' }));
    await waitFor(() => expect(push).toHaveBeenCalledWith(`/store/grants/dossiers/${CASE}`));
    expect(calls[1].url).toBe('/api/grants/dossiers/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa/preparations');
    expect(calls[1].body.expected_version).toBe(4);
    expect(calls[1].body.expected_source_version).toBe(CONTEXT.sourceVersion);
    expect(calls[1].body).not.toHaveProperty('document_candidates');
  });

  it('🔴 `{data}` 봉투를 성공으로 읽는다 — `{item}` 을 찾으면 영원히 실패로 보인다', async () => {
    const calls = stubFetch();
    open();
    await waitFor(() => expect((screen.getByRole('button', { name: '동의하고 시작' }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole('button', { name: '동의하고 시작' }));

    await waitFor(() => expect(push).toHaveBeenCalledWith(`/store/grants/dossiers/${CASE}`));
    expect(calls).toHaveLength(2);
    expect(calls[0].url).toBe('/api/consents');
    expect(calls[0].body.channel).toBe('product');
    expect(calls[1].url).toBe(`/api/grants/${encodeURIComponent(CONTEXT.opportunityId)}/dossiers`);
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('🔒 봉투에 `case_id` 가 없으면 데려가지 않고 다시 읽는다 — 없는 방을 지어내지 않는다', async () => {
    stubFetch(201, { data: { version: 1 }, available_actions: [] });
    open();
    await waitFor(() => expect((screen.getByRole('button', { name: '동의하고 시작' }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole('button', { name: '동의하고 시작' }));

    await waitFor(() => expect(refresh).toHaveBeenCalled());
    expect(push).not.toHaveBeenCalled();
  });
});

describe('실패는 실패라고 말한다', () => {
  it('생성 응답이 유실되면 동의를 다시 쓰지 않고 같은 생성 요청으로 확인한다', async () => {
    const writes: Call[] = [];
    let lost = false;
    vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
      if (url.includes('view=terms')) return new Response(JSON.stringify({ items: E2E_CONSENT_TERMS }));
      if (url.includes('view=mine')) return new Response('{"items":[]}');
      writes.push({ url, body: JSON.parse(String(init.body)) });
      if (url === '/api/consents') return new Response(JSON.stringify({
        item: { id: 'dddddddd-dddd-4ddd-8ddd-dddddddddddd' },
      }), { status: 201 });
      if (!lost) { lost = true; throw new TypeError('synthetic response loss'); }
      return new Response(JSON.stringify({ data: { case_id: CASE } }), { status: 201 });
    });
    open();
    await waitFor(() => expect((screen.getByRole('button', { name: '동의하고 시작' }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole('button', { name: '동의하고 시작' }));
    await waitFor(() => expect(screen.getByRole('status').textContent).toMatch(/생성 여부를 확인하지 못했습니다/));
    fireEvent.click(screen.getByRole('button', { name: '같은 요청으로 다시 확인' }));
    await waitFor(() => expect(push).toHaveBeenCalledWith(`/store/grants/dossiers/${CASE}`));
    expect(writes.filter((item) => item.url === '/api/consents')).toHaveLength(1);
    expect(writes).toHaveLength(3);
    expect(writes[2]).toEqual(writes[1]);
  });

  it('🔒 동의 실패와 생성 실패를 구별한다', async () => {
    vi.stubGlobal('fetch', async () => ({ ok: false, status: 500, json: async () => ({}) }));
    open();

    await waitFor(() => expect(screen.getByRole('status').textContent).toMatch(/동의 기록/));
    expect(push).not.toHaveBeenCalled();
  });

  it('🔒 기능이 안 열렸으면 "잠시 후" 를 붙이지 않는다', async () => {
    stubFetch(503, { featureFlag: 'F06_GRANT_DOSSIER' });
    open();
    await waitFor(() => expect((screen.getByRole('button', { name: '동의하고 시작' }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole('button', { name: '동의하고 시작' }));

    await waitFor(() => expect(screen.getByRole('status')).toBeTruthy());
    expect(screen.getByRole('status').textContent).not.toMatch(/잠시 후/);
  });
});
