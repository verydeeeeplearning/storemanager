/**
 * `goal:<slug>` 참조 → 사람 말 (PLAN_54 C1 Phase 2).
 *
 * 🔴 **케이스 상세의 첫 필드가 영문 ref 였다** (2026-08-21 실측):
 *
 *        목표    goal:daily-store-operations
 *
 *    브리핑에서 *"칠곡점 마진이 표준 대비 4.2%p 낮습니다"* 를 눌러 들어온 사람이
 *    **가장 먼저 읽는 줄**이 이것이었다. 화면은 렌더에 성공하고 값도 옳으니
 *    어떤 검사도 걸리지 않는다 — 읽을 수 없다는 것만이 문제다.
 *
 * 🔒 **어휘는 백엔드에서 세어 옮겼다** — 지어내지 않았다. 출처는 production 코드가
 *    실제로 만드는 `goal_ref` 문자열 전부이고, 동기화는
 *    `test/harness/test_goal_ref_parity.py` 가 **파이썬 원본을 읽어** 강제한다.
 *
 * 🔒 **모르는 값은 감추지 않는다.** 조용히 빈칸으로 두면 목표가 없는 케이스처럼 보인다.
 *    `case-labels.ts`·`feature-vocab.ts` 와 같은 규칙 — 원문을 괄호에 남긴다.
 */

const GOAL_LABEL: Record<string, string> = {
  'goal:daily-store-operations': '매장 하루 운영을 정상으로 유지합니다',
  'goal:incident-human-control': '사고를 사람이 통제합니다',
  'goal:customer-recovery': '고객 불만을 회복합니다',
  'goal:bounded-campaign-opportunity': '안전한 범위에서 캠페인 기회를 판단합니다',
  'goal:prepare-inventory-order': '발주안을 준비합니다',
  'goal:restore-schedule-coverage': '근무 공백을 메웁니다',
  'goal:review-attendance-correction': '근태 정정을 검토합니다',
  'goal:f05-margin-input-correction': '마진 계산에 빠진 입력을 채웁니다',
  // 🔒 **웹이 만드는 유일한 목표다** (PLAN_54 C9 Phase 6). `grants.py` 는 준비실의
  //    `goal_ref` 를 패턴만 검증하고 호출자가 준 값을 그대로 저장하므로, 이 값의
  //    생산자는 `lib/dossier-actions.ts` 다. 그 예외는 센서에 등재돼 있다.
  'goal:grant-application-preparation': '지원사업 서류를 준비합니다',
  // `operation_session_case_projection.py` 가 `OperationKind` 를 붙여 만든다.
  'goal:operation-session:open': '오픈 점검을 끝냅니다',
  'goal:operation-session:close': '마감 점검을 끝냅니다',
};

// 🔒 원천 ID를 붙여 만드는 목표의 접두어. 정확한 키 표에는 넣을 수 없으므로 따로 둔다.
//    `manager_agent_case_wakeups.py` 의 native 마감 Case 가 `goal:grant-deadline:<원천 UUID>` 를 세운다.
const GOAL_PREFIX_LABEL: Record<string, string> = {
  'goal:grant-deadline:': '지원사업 신청 마감을 놓치지 않습니다',
  // 기본 아침 점검(PLAN_70 7.8)은 매장 설정마다 목표를 하나 세운다.
  'goal:morning-check:': '매일 아침 가게 상태를 점검합니다',
};

export function goalLabel(ref: string | null | undefined): string {
  if (!ref) return '목표가 지정되지 않았습니다';
  const known = GOAL_LABEL[ref];
  if (known) return known;
  for (const [prefix, label] of Object.entries(GOAL_PREFIX_LABEL)) {
    if (ref.startsWith(prefix) && ref.length > prefix.length) return label;
  }
  // 🔒 원문을 남긴다 — 계약에 새 목표가 생긴 것과 값이 비어 있는 것을 구별할 수 있어야 한다.
  return `확인이 필요합니다 (${ref})`;
}

/** 🔒 센서가 대조하는 표면 — 여기서 재구성하지 않고 **위 상수를 그대로** 내보낸다. */
export const GOAL_LABEL_FOR_TEST = GOAL_LABEL;
export const GOAL_PREFIX_LABEL_FOR_TEST = GOAL_PREFIX_LABEL;
