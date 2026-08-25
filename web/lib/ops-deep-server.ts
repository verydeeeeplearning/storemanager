import 'server-only';

import { getVerifiedIdentity } from '@/lib/auth';
import { upstreamGateFlagOf } from '@/lib/feature-flags';
import {
  parseAttendanceExceptions,
  type AttendanceExceptionsView,
} from '@/lib/labor-correction-types';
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

/**
 * 담당자 **이름표** — id → 이름 (PLAN_56 Phase 8).
 *
 * 🔴 체크리스트 현황의 `담당` 열이 **UUID 원문**을 23줄 찍고 있었다(실측 2026-08-25 —
 *    시연 캡처를 눈으로 보고 찾았다). 근무표에서 이미 같은 결함을 고쳤는데
 *    (`staff_name` 조인) 이 화면은 그 교훈 밖에 있었다.
 *
 * 🔒 **백엔드를 안 바꾸고 푼다.** `/v1/control/assignable-members` 가 이미 이름을 준다 —
 *    새 응답 필드를 만들면 계약이 늘고 전체 스위트를 다시 돌려야 하는데, 그럴 이유가 없다.
 * ⚠️ **실패하면 빈 표를 돌려준다.** 이름을 못 얻는 것과 담당이 없는 것은 다른 사실이라,
 *    화면은 이름이 없으면 **id 대신 "확인 필요"** 를 쓴다 — 지어낸 이름을 쓰지 않는다.
 */
export async function loadAssigneeNames(storeId: string): Promise<Map<string, string>> {
  const load = await loadFeature('/v1/control/assignable-members', { storeId }, (value) => {
    if (!value || typeof value !== 'object') return null;
    /*
      ⚠️ **봉투가 `data` 가 아니라 `items` 다.** 다른 심화 읽기들이 `{data: …}` 라서 같을
         것이라 짐작했다가 이름표가 전부 비었고, 화면은 `확인 필요` 만 찍었다 — 오류가
         아니라 **정상적인 빈 결과**로 보였다(실측 2026-08-25).
      🥇 엔드포인트 모양은 소비자 코드가 아니라 **응답에게 물어야 한다**
         (`[[grep-shaped-conclusions]]`). 실제 응답:
         `{"status":"ok","items":[{"assignee_id":…,"name":…,"role":…,"is_self":…}]}`
    */
    const envelope = value as { items?: unknown; data?: unknown };
    const rows = Array.isArray(envelope.items)
      ? envelope.items
      : Array.isArray(envelope.data)
        ? envelope.data
        : [];
    const names = new Map<string, string>();
    for (const row of rows) {
      if (!row || typeof row !== 'object') continue;
      const id = (row as { assignee_id?: unknown }).assignee_id;
      const name = (row as { name?: unknown }).name;
      if (typeof id === 'string' && id && typeof name === 'string' && name.trim()) {
        names.set(id, name.trim());
      }
    }
    return names;
  });
  return load.kind === 'ok' ? load.data : new Map();
}

/**
 * 근태 예외 — 허브 지표용 서버 읽기 (PLAN_56 Phase 7).
 *
 * 🔒 **파서를 새로 만들지 않았다.** `parseAttendanceExceptions` 가 이미 정정 화면의
 *    정본이다(정직성 가드 — 원본 불변·과실 미추정 — 도 그 파서가 소유한다). 한 벌 더
 *    만들면 두 파서가 서로 다른 사실을 말하기 시작한다.
 *
 * ⚠️ 근태 화면 자체는 **클라이언트에서** 같은 경로를 부른다. 허브는 서버 렌더라 그
 *    경로를 쓸 수 없어 여기 로더가 필요했다 — 같은 상류, 같은 파서, 다른 시점이다.
 *
 * 🔴 **`month` 가 아니라 날짜 범위다.** 정정 화면이 `month` prop 을 들고 다녀서 상류도
 *    그럴 것이라 짐작했는데, `/openapi.json` 은 `store_id`·`date_from`·`date_to` 를
 *    요구한다 — 화면에는 *"요청 형식이 올바르지 않습니다"* 만 떴다(실측 2026-08-25).
 *    엔드포인트 서명은 소비자 코드가 아니라 **스펙에게 물어야 한다**
 *    (`[[grep-shaped-conclusions]]`).
 */
export function loadAttendanceExceptions(
  storeId: string,
  range: { from: string; to: string },
): Promise<OpsLoad<AttendanceExceptionsView>> {
  return loadFeature(
    '/v1/attendance/exceptions',
    { store_id: storeId, date_from: range.from, date_to: range.to },
    parseAttendanceExceptions,
  );
}
