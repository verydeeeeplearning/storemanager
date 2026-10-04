/**
 * PLAN_40 기능 플래그 어휘와 **게이트 오류 판별** (PLAN_49 M4).
 *
 * 백엔드 미들웨어(`src/infrastructure/api/main.py`)는 플래그가 꺼진 경로에
 * `503 {"detail":"feature_disabled","featureFlag":"F03_SCHEDULE_CYCLES"}` 를 준다.
 *
 * 🔒 **이것을 "일시 장애"로 접으면 안 된다.** 플래그가 꺼진 기능은 다시 조회해도
 *    영원히 열리지 않는다. "잠시 후 다시 시도해 주세요"는 그 경우 **거짓말**이고,
 *    점주는 되지 않는 새로고침을 반복하게 된다. 준비 중인 것은 준비 중이라고 말한다.
 *
 * 🔒 **플래그 이름을 그대로 보여주지 않는다.** `F04_ATTENDANCE_CORRECTIONS` 는
 *    점주에게 아무 의미가 없다. 모르는 플래그는 일반 문구로 떨어뜨린다 — 코드를
 *    노출하면 화면이 내부 구현을 읽어 주는 꼴이 된다.
 */

/**
 * 백엔드 `PLAN40_FEATURE_FLAGS` ∪ `PLAN40_CONNECTOR_FLAGS` 의 웹측 사본.
 *
 * 🔒 **allowlist 다.** upstream 이 준 문자열을 검증 없이 통과시키면 게이트 응답이
 *    임의 텍스트를 화면까지 실어 나르는 통로가 된다. 여기 없는 이름은 버린다.
 *    정본과의 동기화는 `feature-flags.test.ts` 가 파이썬 원본을 읽어 강제한다.
 */
export const PLAN40_FLAGS = [
  'MANAGER_CASES_READ',
  'MANAGER_BRIEFING_READ',
  'MANAGER_CASE_CONTROLS',
  'DELEGATION_POLICY_EDIT',
  'AUTOMATION_GRAPH_RUNS',
  'KNOWLEDGE_CORPUS_UPLOAD',
  'ASSISTANT_CONVERSATION',
  'AGENT_MANAGER_CONVERSATION',
  'F02_OPERATION_SESSIONS',
  'F03_SCHEDULE_CYCLES',
  'F03_VACANCY_COORDINATION',
  'F04_ATTENDANCE_CORRECTIONS',
  'F04_PAYROLL_CLOSE_READ',
  'F05_MARGIN_GUARD',
  'F06_DOSSIER_ROOM',
  'F07_ORDER_PROPOSALS',
  'F08_CUSTOMER_CASES',
  'F09_INCIDENTS',
  'F10_CAMPAIGN_OPPORTUNITIES',
  'CONNECTOR_POS_READ',
  'CONNECTOR_GOOGLE_REVIEW_READ',
  'CONNECTOR_GOOGLE_REPLY_WRITE',
  'CONNECTOR_KAKAO_EMPLOYEE_NOTIFY',
  'CONNECTOR_KAKAO_CAMPAIGN_WRITE',
  'CONNECTOR_SUPPLIER_ORDER_WRITE',
  'CONNECTOR_INCIDENT_CONTACT_WRITE',
] as const;

export type Plan40Flag = (typeof PLAN40_FLAGS)[number];

const FLAG_SET: ReadonlySet<string> = new Set(PLAN40_FLAGS);

export function isPlan40Flag(value: unknown): value is Plan40Flag {
  return typeof value === 'string' && FLAG_SET.has(value);
}

/** 게이트로 잠긴 기능의 사람 이름. 모르는 플래그는 `null` — 코드를 노출하지 않는다. */
const GATED_FEATURE_LABEL: Partial<Record<Plan40Flag, string>> = {
  F02_OPERATION_SESSIONS: '체크리스트',
  F03_SCHEDULE_CYCLES: '근무표',
  F03_VACANCY_COORDINATION: '공석 조율',
  F04_ATTENDANCE_CORRECTIONS: '근태 정정',
  F04_PAYROLL_CLOSE_READ: '급여·노무 마감',
  F05_MARGIN_GUARD: '마진 분석',
  ASSISTANT_CONVERSATION: '무엇이든 물어보기',
  AGENT_MANAGER_CONVERSATION: '매니저 대화',
  F06_DOSSIER_ROOM: '지원사업',
  F07_ORDER_PROPOSALS: '재고·발주',
  F08_CUSTOMER_CASES: '고객 문의',
  F09_INCIDENTS: '사고 현황',
  F10_CAMPAIGN_OPPORTUNITIES: '캠페인',
};

/**
 * 게이트 문구. 플래그를 알든 모르든 **"준비 중"** 이라는 사실은 같다 —
 * 이름을 아는 경우에만 무엇이 준비 중인지 덧붙인다.
 */
export function gatedFeatureNotice(flag: string | null): string {
  const label = isPlan40Flag(flag) ? GATED_FEATURE_LABEL[flag] : undefined;
  return label
    ? `${label} 기능은 아직 열리지 않았습니다 — 준비 중입니다.`
    : '이 기능은 아직 열리지 않았습니다 — 준비 중입니다.';
}

/**
 * BFF 오류 응답이 **기능 게이트**인지 판별한다.
 *
 * 🔒 status 만 보고 판단하지 않는다. 503 은 게이트 말고도 나온다(upstream 과부하).
 *    `code === 'manager_upstream_feature_disabled'` 라는 **명시 신호**만 게이트로 읽는다 —
 *    503 전체를 게이트로 접으면 진짜 장애가 "준비 중"으로 위장된다.
 */
export function gateFlagOf(payload: unknown): Plan40Flag | null | undefined {
  return gateOf(payload, 'code', 'manager_upstream_feature_disabled');
}

/**
 * **백엔드 원본** 게이트 응답(`{"detail":"feature_disabled","featureFlag":...}`).
 *
 * BFF 를 거치지 않고 API 를 직접 부르는 서버 컴포넌트 로더가 쓴다 — 같은 사실이지만
 * 봉투가 다르다. 두 모양을 각각 이름 붙여 두어야 어느 쪽을 다루는지 헷갈리지 않는다.
 */
export function upstreamGateFlagOf(payload: unknown): Plan40Flag | null | undefined {
  return gateOf(payload, 'detail', 'feature_disabled');
}

function gateOf(
  payload: unknown,
  field: 'code' | 'detail',
  marker: string,
): Plan40Flag | null | undefined {
  if (typeof payload !== 'object' || payload === null) return undefined;
  const source = payload as Record<string, unknown>;
  if (source[field] !== marker) return undefined;
  return isPlan40Flag(source.featureFlag) ? source.featureFlag : null;
}
