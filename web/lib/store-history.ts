/**
 * 매장 등록 이력 — 파싱과 어휘 (PLAN_54 C4 Phase 7).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * 등록 상태 기계는 정확히 도는데 **지나온 자리를 남기지 않았다.** `stores` 에 시각
 * 컬럼이 하나도 없고(`map_search_attempted_at` 제외), `audit_log` 는 0행에 writer 가
 * 에이전트 런타임 둘뿐이었다.
 *
 * 그래서 점주가 *"내 매장이 왜 아직 안 열렸나"* 라고 물으면 **현재 상태 한 글자** 말고
 * 보여 줄 것이 없었다. 등록이 어디서 멈췄는지, 언제 멈췄는지 아무도 모른다.
 *
 * 🔒 **어휘를 새로 만들지 않는다.** 이미 있는 표를 쓴다 — `StoreOnboardingState` 는
 *    업장 관리 화면이 배지에 쓰는 `STORE_STATE_LABEL`, `MapState` 는 `mapStage`.
 *
 * ⚠️ **`onboardingStage` 가 아니다.** 같은 `STORE_ACTIVE` 를 그것은 *"등록 완료"*, 배지는
 *    *"운영 중"* 이라고 읽는다. 이력에 그것을 쓰면 **한 화면 안에서 같은 매장의 같은
 *    상태가 두 말**이 된다(live E2E 가 실측으로 잡았다). 어느 쪽이 더 나은 문구인가는
 *    별개 문제고, 여기서 정할 일은 *이 화면이 한 목소리를 내는가* 다.
 */

import { STORE_STATE_LABEL } from '@/lib/onboarding-status';
import { mapStage } from '@/lib/store-detail';

export type StoreHistoryEntry = {
  /** `'registration'` | `'map'` — 매장에는 상태 기계가 둘이다. */
  readonly eventType: string;
  /**
   * 어디서 왔는가. 최초 등록은 `null` 이다.
   *
   * 🔒 화면은 이것을 그리지 않지만 **기록은 반드시 갖는다.** 도착지만 남기면 건너뛴
   *    전이를 나중에 확인할 수 없고, 이력의 용도가 정확히 그것이다.
   */
  readonly fromState: string | null;
  readonly toState: string;
  readonly occurredAt: string;
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

/** 파싱 실패(`null`)와 이력 없음(`{}`)을 구별한다. */
export function parseStoreHistory(
  payload: unknown,
): Record<string, StoreHistoryEntry[]> | null {
  const envelope = record(payload);
  const items = record(envelope?.items);
  if (!envelope || !items) return null;

  const parsed: Record<string, StoreHistoryEntry[]> = {};
  for (const [storeId, raw] of Object.entries(items)) {
    if (!Array.isArray(raw)) continue;
    const entries: StoreHistoryEntry[] = [];
    for (const candidate of raw) {
      const entry = record(candidate);
      if (
        !entry ||
        typeof entry.eventType !== 'string' ||
        typeof entry.toState !== 'string' ||
        typeof entry.occurredAt !== 'string'
      ) {
        continue;
      }
      entries.push({
        eventType: entry.eventType,
        fromState: typeof entry.fromState === 'string' ? entry.fromState : null,
        toState: entry.toState,
        occurredAt: entry.occurredAt,
      });
    }
    parsed[storeId] = entries;
  }
  return parsed;
}

/**
 * 이 걸음을 뭐라고 부를까.
 *
 * 🔒 매장에는 상태 기계가 **둘**이라 어느 쪽인지 보고 골라야 한다. 한 표만 보면
 *    `MATCH_CONFIRMED` 같은 값이 "상태 확인 중" 이라는 fallback 으로 떨어진다.
 */
export function historyStepLabel(entry: StoreHistoryEntry): string {
  return entry.eventType === 'map'
    ? mapStage(entry.toState).label
    : (STORE_STATE_LABEL[entry.toState] ?? entry.toState);
}

/** 언제. **서울 기준**이다 — 서버는 UTC 로 돌고 점주는 서울에 산다. */
export function historyStepMoment(entry: StoreHistoryEntry): string {
  const parsed = Date.parse(entry.occurredAt);
  if (Number.isNaN(parsed)) return '';
  return new Intl.DateTimeFormat('ko-KR', {
    timeZone: 'Asia/Seoul',
    month: 'long',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(parsed));
}

/**
 * 등록이 **지금 어디서 멈춰 있는가** — 마지막 걸음.
 *
 * 🔒 빈 이력을 "등록 완료" 로도 "미등록" 으로도 접지 않는다. 이력이 없다는 것은 이 기능이
 *    생기기 **전에** 등록된 매장이라는 뜻이고, 그건 등록 상태와는 다른 사실이다.
 */
export function lastStep(entries: readonly StoreHistoryEntry[]): StoreHistoryEntry | null {
  return entries.length === 0 ? null : entries[entries.length - 1];
}
