import type { components } from './api/generated';

/**
 * 브리핑의 "정상은 한 줄로 접는다" 구획 (`42` §1.1 · 데모 `W-TODAY`).
 *
 * 🔒 **이 별칭은 생성 계약을 직접 가리킨다.** 여기에 수기 타입을 다시 적으면 백엔드가
 *    필드를 바꿔도 조용해진다 — 그것이 F1 이 살아남은 방식이었다(PLAN_53 §0.1).
 */
export type NormalSummary = components['schemas']['NormalSummaryDTO'];

/**
 * 테스트·fixture 용 `NormalSummary` 빌더.
 *
 * ## 왜 빌더 하나로 모으나
 *
 * 이 모양을 손으로 적는 자리가 **네 곳**이었다(E2E fixture + 유닛 테스트 3종). 백엔드가
 * 필드를 하나 늘릴 때마다 네 곳을 고쳐야 하면, 그중 하나는 반드시 빠지고 그 자리는
 * `as` 캐스트로 무마된다 — 캐스트가 들어가는 순간 그 파일은 계약 검증에서 **빠진다.**
 *
 * ⚠️ **여기 기본값은 "이 값이 옳다" 는 뜻이 아니라 "이 테스트가 이 값을 보지 않는다" 는
 *    뜻이다.** 숫자를 검증하는 테스트는 반드시 `overrides` 로 명시한다.
 */
export function normalSummary(overrides: Partial<NormalSummary> = {}): NormalSummary {
  return {
    store_count: 0,
    metric_count: 0,
    stores: [],
    normal_manager_cases_by_feature: {},
    suppressed_nonurgent_decision_count: 0,
    suppressed_redundant_reminder_count: 0,
    auto_closed_count: 0,
    ...overrides,
  };
}
