import 'server-only';

import type { VerifiedIdentity } from '@/lib/auth';
import { managerTimeoutMs, proxyManagerGet } from '@/lib/manager-bff';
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
