import 'server-only';

import { getVerifiedIdentity } from '@/lib/auth';
import { upstreamGateFlagOf } from '@/lib/feature-flags';
import {
  dayRange,
  decideOpsLoad,
  parseChecklistBoard,
  parseScheduleBoard,
  seoulToday,
  type ChecklistBoardView,
  type OpsLoad,
  type ScheduleBoardView,
} from '@/lib/ops-deep';

export { dayRange, seoulToday };

/**
 * 심화 승인 표면의 서버 로더 (PLAN_49 M4).
 *
 * 🔒 **게이트를 장애로 접지 않는다.** 백엔드는 플래그가 꺼진 경로에
 *    `503 {"detail":"feature_disabled",...}` 를 준다. 이것을 `unavailable` 로 떨어뜨리면
 *    준비 중인 기능이 "지금 고장남"으로 보이고, 화면은 되지 않을 재시도를 권한다.
 */

const TIMEOUT_MS = 10_000;

async function loadFeature<T>(
  path: string,
  query: Record<string, string>,
  parse: (value: unknown) => T | null,
): Promise<OpsLoad<T>> {
  const identity = await getVerifiedIdentity();
  const apiUrl = process.env.STOREOS_API_URL;
  // 🔒 세션 부재와 배선 부재는 사용자가 할 일이 다르다 — 하나로 접지 않는다(`G2`).
  if (!identity?.accessToken) return { kind: 'unavailable', reason: 'signed_out' };
  if (!apiUrl) return { kind: 'unavailable', reason: 'transient' };

  const url = `${apiUrl.replace(/\/$/, '')}${path}?${new URLSearchParams(query)}`;
  let response: Response;
  try {
    response = await fetch(url, {
      headers: { authorization: `Bearer ${identity.accessToken}` },
      cache: 'no-store',
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch {
    return { kind: 'unavailable', reason: 'transient' };
  }

  const payload: unknown = await response.json().catch(() => null);
  return decideOpsLoad(response.status, response.ok, payload, parse, upstreamGateFlagOf);
}

export function loadScheduleBoard(
  storeId: string,
  range: { from: string; to: string },
): Promise<OpsLoad<ScheduleBoardView>> {
  return loadFeature(
    '/v1/schedules',
    { store_id: storeId, date_from: range.from, date_to: range.to },
    parseScheduleBoard,
  );
}

export function loadChecklistBoard(
  storeId: string,
  businessDate: string,
): Promise<OpsLoad<ChecklistBoardView>> {
  return loadFeature(
    '/v1/operations/daily-status',
    { store_id: storeId, date: businessDate },
    parseChecklistBoard,
  );
}
