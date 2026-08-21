/**
 * 브리핑이 말하는 **매장 수의 단일 출처** (PLAN_54 C1 Phase 1).
 *
 * 🔴 **같은 화면군의 두 장이 정면으로 충돌하고 있었다** (2026-08-21 실측):
 *
 *      `/today`         "매장 12곳 중 3곳만 확인하면 됩니다."
 *      `/notifications` "정상 운영 매장 12곳 … 한 줄로 접었습니다."
 *
 *    앞은 9곳이 정상이라 말하고 뒤는 12곳이 정상이라 말한다. 원인은 서로 다른 필드를
 *    각자 세고 있었기 때문이다 — 뒤엣것이 읽은 `normal_summary.store_count` 는 *정상*
 *    매장 수가 아니라 **접근 가능한 전체 매장 수**다(12건 전부 계수).
 *
 * 🔒 **두 화면이 같은 함수를 부르게 하는 것이 이 파일의 전부다.** 문구를 양쪽에서
 *    똑같이 고치는 것으로는 안 된다 — 다음에 한쪽만 바뀌면 다시 갈라지고, 그 어긋남은
 *    **두 화면을 나란히 놓고 봐야** 보인다. 뮤테이션 1회로 둘이 **함께** 빨개져야 한다
 *    (`briefing-scope.test.ts`).
 *
 * 🔒 **숫자를 지어내지 않는다.** `attentionStoreCount` 는 지금 화면에 실제로 올라온
 *    항목의 서로 다른 매장 수다 — 근거가 화면 안에 있다.
 */

import type { ManagerBriefing } from '@/lib/manager-types';

export type BriefingScope = {
  /** 관리 매장 수 — `store_scope` 의 길이. */
  readonly storeCount: number;
  /** 지금 확인해야 하는 매장 수 — 올라온 항목의 **서로 다른** 매장. */
  readonly attentionStoreCount: number;
  /** 확인할 것이 없는 매장 수. 🔒 두 화면이 이것을 따로 세지 않는다. */
  readonly normalStoreCount: number;
  /** 관측 지표 수. */
  readonly metricCount: number;
  /**
   * 덜 급해서 **접어 둔** 결정 카드 수.
   *
   * 🔴 백엔드는 이 값을 계산해 실어 보내는데(`manager.py:1754`) 렌더하는 코드가 web 전체에
   *    **0건**이었다. "볼 것을 줄여 준다"가 이 제품의 주장인데 **얼마나 줄였는지를
   *    한 번도 말하지 않았다** — 주장은 화면 밖에 있으면 존재하지 않는 것과 같다.
   */
  readonly suppressedCount: number;
  /** 손대지 않아도 끝난 건수. */
  readonly autoClosedCount: number;
};

function count(value: unknown): number {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : 0;
}

export function briefingScope(briefing: ManagerBriefing | null): BriefingScope | null {
  if (!briefing) return null;

  const storeCount = briefing.store_scope.length;
  const attentionStoreCount = new Set(
    [...briefing.decision_items, ...briefing.in_progress_items]
      .map((item) => item.store?.id)
      .filter((id): id is string => Boolean(id)),
  ).size;

  return {
    storeCount,
    attentionStoreCount,
    // 🔒 음수가 되지 않게 막는다 — 항목이 범위 밖 매장을 가리키면(권한 변경 직후 등)
    //    "정상 -1곳" 이라는 문장이 나간다.
    normalStoreCount: Math.max(0, storeCount - attentionStoreCount),
    metricCount: count(briefing.normal_summary?.metric_count),
    suppressedCount: count(briefing.normal_summary?.suppressed_nonurgent_decision_count),
    autoClosedCount: count(briefing.normal_summary?.auto_closed_count),
  };
}

/**
 * "몇 곳 중 몇 곳" 한 문장.
 *
 * 세 갈래로 나눈 이유: `매장 1곳 중 1곳만 확인하면 됩니다` 처럼 **분자와 분모가 같을 때**
 * 문장이 우스워진다. 0 / 전부 / 일부를 각각 말한다.
 */
export function scopeSentence(scope: BriefingScope): string {
  if (scope.attentionStoreCount === 0) return `매장 ${scope.storeCount}곳 모두 정상입니다.`;
  if (scope.attentionStoreCount >= scope.storeCount) {
    return `매장 ${scope.storeCount}곳 전부 확인이 필요합니다.`;
  }
  return `매장 ${scope.storeCount}곳 중 ${scope.attentionStoreCount}곳만 확인하면 됩니다.`;
}

/**
 * **얼마나 줄였는가** 한 문장. 줄인 것이 없으면 `null` — 0건을 말하면 소음이다.
 *
 * 🔒 "접었다"와 "끝났다"를 한 문장에 뭉개지 않는다. 접힌 것은 **아직 남아 있고** 펼치면
 *    볼 수 있지만, 자동 종결된 것은 **더 볼 것이 없다.** 처방이 다르다.
 */
export function foldedSentence(scope: BriefingScope): string | null {
  const parts: string[] = [];
  if (scope.suppressedCount > 0) parts.push(`덜 급한 결정 ${scope.suppressedCount}건`);
  if (scope.normalStoreCount > 0) parts.push(`정상 매장 ${scope.normalStoreCount}곳`);
  if (scope.metricCount > 0) parts.push(`관측 지표 ${scope.metricCount}개`);
  if (parts.length === 0) return null;
  // 🔒 "접어 뒀다" 는 **아직 남아 있다**는 뜻이다. 종결과 한 문장에 섞지 않는다.
  return `${parts.join(' · ')}를 접어 뒀습니다`;
}

/** 손대지 않아도 끝난 건수. 🔒 위 문장과 섞지 않는다 — 접힘이 아니라 종결이다. */
export function autoClosedSentence(scope: BriefingScope): string | null {
  return scope.autoClosedCount > 0
    ? `손대지 않아도 끝난 일 ${scope.autoClosedCount}건`
    : null;
}
