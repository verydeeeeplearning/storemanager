import 'server-only';

import { cache } from 'react';
import { getVerifiedIdentity, type VerifiedIdentity } from '@/lib/auth';
import { managerTimeoutMs, proxyManagerGet } from '@/lib/manager-bff';
import { e2eManagerBriefing } from '@/lib/manager-briefing-e2e';
import { CONVERSATION_DETAILS } from '@/lib/manager-conversation-bff';
import type { ManagerConversationsLoad } from '@/lib/manager-conversation-view';
import { managerProxyContext } from '@/lib/manager-route';
import {
  isManagerBriefing,
  isManagerCaseDetail,
  isManagerCaseEvents,
  type ManagerBriefing,
  type ManagerCaseBundle,
} from '@/lib/manager-types';

/**
 * **요청 한 번에 한 번만** 치는 브리핑 (PLAN_59 Phase 6 · 리뷰 A-20).
 *
 * 🔴 긴급 배너가 셸로 올라가면서 셸과 본문이 **둘 다** 브리핑을 읽게 됐다.
 *    감싸지 않으면 화면 한 장이 상류를 두 번 치고, 응답이 `no-store` 라 같은
 *    렌더 안에서 배너와 보드가 **서로 다른 사실**을 말할 수 있다.
 * 🔒 `loadOnboardingStatus` 가 이미 같은 이유로 `cache()` 다 — 성능이 아니라
 *    일관성 문제다. `cache()` 는 **요청 단위**라 테넌트 간 누수가 없다.
 * ⚠️ 인자를 받지 않는다. `getVerifiedIdentity()` 가 매번 **새 객체**를 돌려주므로
 *    identity 를 인자로 받으면 `cache()` 키가 매번 달라져 아무것도 안 걸린다.
 */
export const loadTodayBriefing = cache(
  async (): Promise<ManagerBriefing | null> => loadManagerBriefing(await getVerifiedIdentity()),
);

export async function loadManagerBriefing(
  identity: VerifiedIdentity | null,
): Promise<ManagerBriefing | null> {
  // E2E 서버측 mock 훅(SSOT §5): 인증(accessToken) 가드는 유지한 채,
  // E2E_MOCK=1 + `briefing:*` seed 갈래에서만 고정 fixture로 단락한다. prod에선 항상 undefined.
  const mocked = identity?.accessToken ? await e2eManagerBriefing() : undefined;
  if (mocked !== undefined) return mocked;
  const apiUrl = process.env.STOREOS_API_URL;
  if (!identity?.accessToken || !apiUrl) return null;
  const response = await proxyManagerGet({
    accessToken: identity.accessToken,
    apiUrl,
    path: '/v1/manager/briefings/today',
    requestSignal: new AbortController().signal,
    timeoutMs: managerTimeoutMs(process.env.STOREOS_BFF_TIMEOUT_MS),
  });
  if (!response.ok) return null;
  const value: unknown = await response.json();
  return isManagerBriefing(value) ? value : null;
}

export async function loadManagerCase(
  identity: VerifiedIdentity | null,
  caseId: string,
): Promise<ManagerCaseBundle | null> {
  const apiUrl = process.env.STOREOS_API_URL;
  if (!identity?.accessToken || !apiUrl) return null;
  const shared = {
    accessToken: identity.accessToken,
    apiUrl,
    requestSignal: new AbortController().signal,
    timeoutMs: managerTimeoutMs(process.env.STOREOS_BFF_TIMEOUT_MS),
  };
  const [detailResponse, eventsResponse] = await Promise.all([
    proxyManagerGet({ ...shared, path: `/v1/manager/cases/${caseId}` }),
    proxyManagerGet({ ...shared, path: `/v1/manager/cases/${caseId}/events` }),
  ]);
  if (!detailResponse.ok || !eventsResponse.ok) return null;
  const [detail, events]: [unknown, unknown] = await Promise.all([
    detailResponse.json(),
    eventsResponse.json(),
  ]);
  return isManagerCaseDetail(detail) && isManagerCaseEvents(events)
    ? { detail, events }
    : null;
}

/** PLAN68 U02/U03: `/manager` 첫 렌더의 대화 목록. 실패도 상태 번호와 함께 돌려준다. */
export async function loadManagerConversations(conversationId?: string): Promise<ManagerConversationsLoad> {
  if (conversationId) {
    const loaded = await loadManagerList(`/v1/manager/conversations/${conversationId}`, {}, CONVERSATION_DETAILS);
    return loaded.ok ? { ok: true, page: { items: [loaded.page], next_cursor: null } } : loaded;
  }
  return loadManagerList('/v1/manager/conversations', { limit: '100' }, CONVERSATION_DETAILS);
}

/**
 * PLAN68 U02: 셸 진입 판정용 1건 조회. 열림 여부는 서버 응답으로만 정한다.
 * 요청 단위 `cache()` 다. 같은 요청에서 여러 번 불려도 상류를 한 번만 치고 같은 판정을 쓴다.
 */
export const probeManagerConversations = cache(
  (): Promise<ManagerConversationsLoad> =>
    loadManagerList('/v1/manager/conversations', { limit: '1' }, CONVERSATION_DETAILS),
);

/** PLAN68 U02 '맡긴 일': 선택 매장의 업무 목록. 매장이 없으면 서버가 허용한 범위 전체다. */
export function loadManagerWork(storeId: string | null): Promise<ManagerConversationsLoad> {
  return loadManagerList('/v1/manager/cases', storeId ? { storeId, limit: '50' } : { limit: '50' });
}

/** 목록 조회 공용 경로. 라우트와 같은 판정(401 미로그인 · 503 미구성)을 쓴다. */
async function loadManagerList(
  path: string,
  query: Readonly<Record<string, string>>,
  upstreamDetails?: ReadonlySet<string>,
): Promise<ManagerConversationsLoad> {
  const context = await managerProxyContext();
  if (!context.ok) {
    return { ok: false, status: context.response.status, payload: await context.response.json() };
  }
  const response = await proxyManagerGet({
    ...context,
    path,
    query,
    upstreamDetails,
    requestSignal: new AbortController().signal,
  });
  const payload: unknown = await response.json().catch(() => null);
  return response.ok ? { ok: true, page: payload } : { ok: false, status: response.status, payload };
}
