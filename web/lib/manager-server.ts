import 'server-only';

import type { VerifiedIdentity } from '@/lib/auth';
import { managerTimeoutMs, proxyManagerGet } from '@/lib/manager-bff';
import { e2eManagerBriefing } from '@/lib/manager-briefing-e2e';
import {
  isManagerBriefing,
  isManagerCaseDetail,
  isManagerCaseEvents,
  type ManagerBriefing,
  type ManagerCaseBundle,
} from '@/lib/manager-types';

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
