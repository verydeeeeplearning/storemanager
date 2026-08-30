import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { managerProxyContext } from '@/lib/manager-route';

import { GET } from './route';

/**
 * 공고 상세 BFF — **매장을 흘려보내는가** (2026-08-27 리메디에이션).
 *
 * 🔴 이 라우트는 `storeId` 를 **받고도 버렸다.** 브라우저는 보냈고 상류 경로만 넘어갔다.
 *    그래서 상세가 어느 매장이 묻는지 모른 채 답했고, 목록이 *"조건에 맞지 않음"* 이라
 *    판정한 공고에 상세가 *"만들 수 있습니다"* 와 활성화된 준비 시작 버튼을 줬다.
 *
 * ⚠️ **떨어뜨림은 오류가 아니었다** — 200 이 그대로 나왔고 본문도 그럴듯했다. 그래서
 *    이 결함은 화면을 아무리 봐도 상세 쪽만으로는 보이지 않고, 목록과 **맞대어 봐야**
 *    드러났다([[assembled-paths-erase-the-caller]] 와 같은 얼굴 — 넘어가지 않은 것은
 *    호출 실패로 보이지 않는다).
 */

vi.mock('@/lib/manager-route', () => ({ managerProxyContext: vi.fn() }));

const context = vi.mocked(managerProxyContext);
const originalApiUrl = process.env.STOREOS_API_URL;
const OPPORTUNITY = 'bcb91802-1645-5f1c-a274-4ec16f2a0805';
const STORE = '22222222-2222-4222-8222-222222222222';

function params(opportunityId = OPPORTUNITY) {
  return { params: Promise.resolve({ opportunityId }) };
}

describe('/api/grants/opportunities/[opportunityId]', () => {
  beforeEach(() => {
    process.env.STOREOS_API_URL = 'https://api.example.com';
    context.mockResolvedValue({
      ok: true,
      accessToken: 'verified-token',
      apiUrl: 'https://api.example.com',
      timeoutMs: 5000,
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    if (originalApiUrl === undefined) delete process.env.STOREOS_API_URL;
    else process.env.STOREOS_API_URL = originalApiUrl;
  });

  it('매장을 상류까지 넘긴다', async () => {
    const upstream = vi.fn(
      async (_input: RequestInfo | URL, _init?: RequestInit) =>
        new Response(JSON.stringify({ data: {} }), {
          status: 200,
          headers: { 'content-type': 'application/json' },
        }),
    );
    vi.stubGlobal('fetch', upstream);

    const response = await GET(
      new Request(`http://localhost/api/grants/opportunities/${OPPORTUNITY}?storeId=${STORE}`),
      params(),
    );

    expect(response.status).toBe(200);
    // 🔴 고치기 전에는 이 URL 에 매장이 **아예 없었다.**
    // 🔒 이름은 `storeId` 다 — `store_id` 로 열었다가 되돌렸다(2026-08-27). 같은 상세를
    //    SSR 쪽에서 부르는 `loadStoreScopedRead` 가 `?storeId=` 를 하드코딩해 보내므로,
    //    라우트가 `store_id` 를 요구하면 `/store/grants/<id>` 가 통째로 422 가 된다.
    expect(String(upstream.mock.calls[0][0])).toBe(
      `https://api.example.com/v1/grants/opportunities/${OPPORTUNITY}?storeId=${STORE}`,
    );
  });

  it('매장을 모르면 상류를 부르지 않는다', async () => {
    // 🔒 빈 채로 흘려보내면 상류가 422 를 주는데, 그 422 는 *"식별자가 이상하다"* 처럼
    //    읽혀 원인을 가린다. 여기서 끊고 무엇을 해야 하는지 말한다.
    const upstream = vi.fn();
    vi.stubGlobal('fetch', upstream);

    const response = await GET(
      new Request(`http://localhost/api/grants/opportunities/${OPPORTUNITY}`),
      params(),
    );

    expect(response.status).toBe(400);
    expect(upstream).not.toHaveBeenCalled();
    expect((await response.json()).code).toBe('invalid_grant_opportunity_query');
  });

  it('매장 식별자를 지어내지 않는다', async () => {
    const upstream = vi.fn();
    vi.stubGlobal('fetch', upstream);

    const response = await GET(
      new Request(`http://localhost/api/grants/opportunities/${OPPORTUNITY}?storeId=attacker`),
      params(),
    );

    expect(response.status).toBe(400);
    expect(upstream).not.toHaveBeenCalled();
  });

  it('공고 식별자가 이상하면 매장을 보기 전에 끊는다', async () => {
    const upstream = vi.fn();
    vi.stubGlobal('fetch', upstream);

    const response = await GET(
      new Request(`http://localhost/api/grants/opportunities/nope?storeId=${STORE}`),
      params('nope'),
    );

    expect(response.status).toBe(400);
    expect((await response.json()).code).toBe('invalid_grant_opportunity_id');
    expect(upstream).not.toHaveBeenCalled();
  });
});
