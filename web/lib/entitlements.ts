/**
 * 기능 게이트 표시 규칙 (PLAN_49 M2 · `42` §3 · `_설계브리프` §6-2 · PLAN_47 1.5).
 *
 * 🔒 **잠긴 기능을 숨기지 않는다.** 숨기면 점주는 "없는 기능"으로 이해하고, 그러면
 *    해제 조건을 볼 기회 자체가 사라진다. 회의 49:03 합의가 이것이고, 도메인 enum
 *    (`EntitlementState`)이 자물쇠 **종류**를 나눠 둔 이유도 같다.
 *
 * 🔒 **여기서 판정하지 않는다.** 서버가 준 상태를 문구로 옮길 뿐이다 — 프론트가
 *    "결제했으니 열렸겠지"를 계산하면 `23` §2.1 의 클라이언트 계산 금지를 어긴다.
 */

import type { IconName } from '@/lib/icons';

export type Entitlement = { feature: string; state: string };

/** 자물쇠 종류 → 사용자가 읽을 **해제 조건**. 모르는 상태는 잠긴 쪽으로 떨어뜨린다. */
export function unlockHint(state: string): string | null {
  switch (state) {
    case 'UNLOCKED':
      return null;
    case 'LOCKED_PAYMENT':
      return '결제를 등록하면 열립니다';
    case 'LOCKED_PENDING':
      return '매장 등록을 확정하면 열립니다';
    case 'LOCKED_POLICY':
      return '권한이 필요합니다 — 계정 관리자에게 요청하세요';
    default:
      // 🔒 모르는 상태를 UNLOCKED 로 떨어뜨리면 새 상태가 생길 때마다 게이트가 열린다.
      return '아직 열리지 않았습니다';
  }
}

export function isUnlocked(state: string): boolean {
  return state === 'UNLOCKED';
}

/**
 * 기능 코드 → 사람이 읽는 이름 (`42` §1.1 탭3). 모르면 코드를 그대로 보여준다.
 *
 * 🔴 2026-08-17 — F01~F04 가 빠져 있어 `/store` 에 **"F01"** 이 그대로 떴다(실측).
 *    점주에게 내부 코드를 보여주는 것은 오류가 아니라 **누락**이라 아무 테스트도 잡지
 *    않았다. `featureLabel` 의 fallback(코드 그대로)이 실패를 조용히 삼킨 것이다.
 *    이름은 `entitlements` 가 돌려주는 **전 기능**을 덮어야 한다.
 */
const FEATURE_LABEL: Record<string, string> = {
  F01: '오늘 브리핑',
  F02: '체크리스트',
  F03: '근무표',
  // 🔴 `근태·급여` 였다 (리뷰 A-09). 카드는 급여를 약속하는데 도착 화면은
  //    `근태 정정` 이고, 그 화면이 스스로 *"급여·노무 마감은 노무 전문가 검수
  //    서명 전에는 열리지 않습니다"* 라고 적는다 — 카드가 못 지킬 말을 했다.
  F04: '근태',
  F05: '마진 분석',
  F06: '지원사업',
  F07: '재고·발주',
  F08: '고객 문의',
  // 🔴 `사고 접수` 였다 (리뷰 A-09). 눌러서 도착한 화면은 `사고 현황` 이고 조작
  //    요소가 **0개**다 — 접수하는 길이 이 화면에도, 웹 어디에도 없다.
  //    접수는 직원 앱(`/work/incident`)이 한다. 카드는 할 수 있는 것만 말한다.
  F09: '사고 현황',
  F10: '캠페인',
};

export function featureLabel(feature: string): string {
  return FEATURE_LABEL[feature] ?? feature;
}

// Describe the destination's existing read/preview scope without promising external execution.
const FEATURE_SUMMARY: Record<string, string> = {
  F01: '확인할 일과 매니저의 처리 상태를 확인합니다.',
  F02: '점검 항목의 수행 상태와 예외를 확인합니다.',
  F03: '직원 근무 일정과 빈자리를 확인합니다.',
  F04: '출퇴근 기록과 정정 요청을 확인합니다.',
  F05: '상품의 직접 원가와 마진을 확인합니다.',
  F06: '지원사업 공고와 적합 여부를 확인합니다.',
  F07: '재고 상태와 발주 후보를 확인합니다.',
  F08: '고객 문의와 답변 초안을 확인합니다.',
  F09: '접수된 사고와 처리 상태를 확인합니다.',
  F10: '캠페인 기회와 미리보기를 확인합니다.',
};

export function featureSummary(feature: string): string | null {
  return FEATURE_SUMMARY[feature] ?? null;
}

/**
 * 기능 코드 → 허브 카드 아이콘 (2026-08-26).
 *
 * 🔒 **모르는 코드는 `lock` 이 아니라 `pin` 으로 떨어진다.** 자물쇠는 이 화면에서
 *    *잠김* 을 뜻하는 기호라, 이름을 모르는 기능에 그것을 붙이면 열려 있는 기능이
 *    잠긴 것처럼 보인다 — 색·배지와 정면으로 어긋나는 신호가 된다.
 * ⚠️ `FEATURE_LABEL` 과 **같은 키 집합**이어야 한다. 하나가 빠지면 그 카드만 조용히
 *    다른 그림이 되고, 그 침묵은 위 `F01` 누락과 똑같은 모양이다 —
 *    `entitlements.test.ts` 가 두 표의 키를 대조한다.
 */
const FEATURE_ICON: Record<string, IconName> = {
  F01: 'today',
  F02: 'check',
  F03: 'schedule',
  F04: 'people',
  F05: 'signal',
  F06: 'grant',
  F07: 'sync',
  F08: 'handraise',
  F09: 'alert',
  F10: 'campaign',
};

export function featureIcon(feature: string): IconName {
  return FEATURE_ICON[feature] ?? 'pin';
}

/** 두 표가 같은 기능을 덮는지 테스트가 대조할 수 있게 내보낸다. */
export const FEATURE_CODES: readonly string[] = Object.keys(FEATURE_LABEL);

export function parseEntitlements(value: unknown): Entitlement[] | null {
  if (typeof value !== 'object' || value === null) return null;
  const items = (value as Record<string, unknown>).items;
  if (!Array.isArray(items)) return null;
  const out: Entitlement[] = [];
  for (const item of items) {
    if (typeof item !== 'object' || item === null) return null;
    const { feature, state } = item as Record<string, unknown>;
    if (typeof feature !== 'string' || !feature || typeof state !== 'string' || !state) return null;
    out.push({ feature, state });
  }
  return out;
}
