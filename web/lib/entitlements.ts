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

export type EntitlementState =
  | 'UNLOCKED'
  | 'LOCKED_PAYMENT'
  | 'LOCKED_PENDING'
  | 'LOCKED_POLICY';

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
  F04: '근태·급여',
  F05: '마진 분석',
  F06: '지원사업',
  F07: '재고·발주',
  F08: '고객 문의',
  F09: '사고 접수',
  F10: '캠페인',
};

export function featureLabel(feature: string): string {
  return FEATURE_LABEL[feature] ?? feature;
}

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
