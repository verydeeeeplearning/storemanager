/**
 * `F4` 직원 사고 접수 — 순수 판정 (`PLAN_50` Phase 3 · `SPEC_화면_배선` §7.4).
 *
 * ## 🔴 접수는 **두 호출**이고 순서가 계약이다
 *
 *   1. `POST /api/redacted-summaries` → `redacted:<id>` 참조를 받는다
 *   2. `POST /api/incidents` 에 그 참조를 실어 보낸다
 *
 * 🔒 **1이 실패하면 2를 하지 않는다.** 백엔드는 `redactedSummaryRef` 의 **형식만** 본다 —
 *    FK 도 존재 검사도 없다(`incidents.py:99-101`). 그래서 1을 건너뛰고 `redacted:` +
 *    아무 문자열을 보내도 통과하고, 그러면 *"사고가 무엇인지 아무도 모른다"* 는 상태가
 *    우리 손으로 다시 만들어진다. Phase 1 의 성과를 무력화하는 유일한 방법이 이것이다.
 *
 * ## 🔒 PII 거부는 실패가 아니라 **할 말**이다
 *
 * 서버가 422 를 주면 그것은 *"이 문장에 전화번호가 있으니 빼 주세요"* 라는 뜻이다.
 * 그때 **입력을 지우면 안 된다** — 급한 사고를 적던 사람이 처음부터 다시 쓰게 되고,
 * 그 순간 이 화면은 사고 대응을 방해하는 물건이 된다.
 */

/** 🔒 정본은 `src/domain/entities/incident.py::IncidentType` 다 — 지어내지 않는다. */
export const INCIDENT_TYPES = [
  { value: 'safety_or_medical', label: '안전 · 부상', hint: '다치거나 다칠 뻔한 일' },
  { value: 'facility_issue_reported', label: '설비 고장', hint: '냉장고·전기·수도·기기' },
  { value: 'payment_system_outage', label: '결제 장애', hint: '카드·POS 가 안 될 때' },
  { value: 'privacy_or_security', label: '보안 · 개인정보', hint: '도난·분실·유출' },
  { value: 'critical_staff_absence', label: '인력 공백', hint: '갑작스러운 결원' },
  { value: 'agent_connector_failure', label: '연동 장애', hint: '외부 서비스 연결 문제' },
] as const;

export type IncidentTypeValue = (typeof INCIDENT_TYPES)[number]['value'];

const TYPE_VALUES = new Set<string>(INCIDENT_TYPES.map((item) => item.value));

export function isIncidentType(value: string): value is IncidentTypeValue {
  return TYPE_VALUES.has(value);
}

export const SUMMARY_MAX = 2000;
/** 🔒 저장소 CHECK 는 `octet_length` 기준 2000바이트다 — 한글은 3바이트라 훨씬 짧다. */
export const SUMMARY_MAX_BYTES = 2000;

export type IncidentDraft = {
  readonly incidentType: string;
  readonly summary: string;
  readonly currentDanger: boolean | null;
  readonly majorOperationalImpact: boolean;
};

export function summaryBytes(text: string): number {
  return new TextEncoder().encode(text).length;
}

/**
 * 제출 가능한가 — 아니면 **무엇 때문인지**.
 *
 * 🔒 **`currentDanger` 는 `null` 을 허용하지 않는다.** 백엔드 기본값은 `None`(모름)인데,
 *    화면에서 안 물어보고 넘기면 "지금 위험하지 않다" 와 "모른다" 가 같아진다. 사고
 *    분류에서 그 둘은 전혀 다르다 — 물어봐야 한다.
 */
export function incidentDraftIssues(draft: IncidentDraft): readonly string[] {
  const issues: string[] = [];
  if (!isIncidentType(draft.incidentType)) issues.push('사고 종류를 골라 주세요.');
  if (!draft.summary.trim()) issues.push('무슨 일이 있었는지 적어 주세요.');
  else if (summaryBytes(draft.summary.trim()) > SUMMARY_MAX_BYTES) {
    issues.push('설명이 너무 깁니다. 핵심만 남겨 주세요.');
  }
  if (draft.currentDanger === null) issues.push('지금도 위험한 상황인지 알려 주세요.');
  return issues;
}

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

export type SummaryOutcome =
  | { readonly kind: 'stored'; readonly ref: string }
  /** 🔒 PII·시크릿이 섞였다 — **입력을 지우지 않는다.** */
  | { readonly kind: 'rejected'; readonly reason: string }
  | { readonly kind: 'denied' }
  | { readonly kind: 'gated' }
  | { readonly kind: 'failed' };

/**
 * 🔒 키는 `src/domain/entities/redacted_summary.py::RejectionCode` 의 값 **그대로**다.
 *
 * 도메인이 한국어 문구를 들고 있지 않은 것은 의도다 — *"웹·모바일·알림이 서로 다른 말을
 * 하기 시작한다"*(그 파일 주석). 그래서 문구는 여기가 소유하고 **코드만** 받는다.
 *
 * ⚠️ 처음에 `contains_personal_identifier`·`contains_secret` 이라는 그럴듯한 이름을
 * 지어냈고 둘 다 없는 값이었다. 있는 것은 아래 넷뿐이다.
 */
const REJECTION_COPY: Readonly<Record<string, string>> = {
  empty: '무슨 일이 있었는지 적어 주세요.',
  too_long: '설명이 너무 깁니다. 핵심만 남겨 주세요.',
  identity_data:
    '전화번호·주민등록번호·사업자번호·계좌 같은 개인정보가 보입니다. 그 부분을 빼고 다시 적어 주세요.',
  unsafe_content: '비밀번호나 인증키로 보이는 값이 있습니다. 그 부분을 빼 주세요.',
};

export function summaryRejectionCopy(reason: string): string {
  return (
    REJECTION_COPY[reason] ??
    '적어 주신 내용을 그대로 저장할 수 없습니다. 개인정보로 보이는 부분을 빼고 다시 시도해 주세요.'
  );
}

export function summaryOutcome(status: number, payload: unknown): SummaryOutcome {
  const body = record(payload);
  if (status === 201 || status === 200) {
    const ref = body?.ref;
    // 🔒 참조가 없으면 성공으로 읽지 않는다 — 다음 호출에 실을 것이 없다.
    return typeof ref === 'string' && ref ? { kind: 'stored', ref } : { kind: 'failed' };
  }
  if (status === 403) return { kind: 'denied' };
  if (status === 503 && typeof body?.featureFlag === 'string') return { kind: 'gated' };
  if (status === 422) {
    const detail = record(body?.detail);
    const reason = typeof detail?.reason === 'string' ? detail.reason : '';
    return { kind: 'rejected', reason };
  }
  return { kind: 'failed' };
}

export type IntakeOutcome =
  | {
      readonly kind: 'filed';
      readonly id: string | null;
      /**
       * 🔒 **중복 접수는 실패가 아니다.** 같은 사고를 두 사람이 신고하는 것은 정상이고,
       * 백엔드가 묶어 준다(`deduplicated`). 이것을 오류로 그리면 두 번째 신고자는 자기
       * 신고가 사라진 줄 안다.
       */
      readonly deduplicated: boolean;
    }
  | { readonly kind: 'denied' }
  | { readonly kind: 'gated' }
  | { readonly kind: 'invalid' }
  | { readonly kind: 'failed' };

export function intakeOutcome(status: number, payload: unknown): IntakeOutcome {
  const body = record(payload);
  if (status === 201 || status === 200) {
    // 🔒 응답 정본은 `IncidentMutationDTO` = `{ item, deduplicated, ... }` 다.
    const item = record(body?.item);
    const id = item && typeof item.id === 'string' ? item.id : null;
    return { kind: 'filed', id, deduplicated: body?.deduplicated === true };
  }
  if (status === 403) return { kind: 'denied' };
  if (status === 503 && typeof body?.featureFlag === 'string') return { kind: 'gated' };
  if (status === 422 || status === 400) return { kind: 'invalid' };
  return { kind: 'failed' };
}

/** `sourceRef` 의 경로 부분. 조사에서 *"앱에서 직원이 직접 냈다"* 를 가른다. */
export const STAFF_REPORT_CHANNEL = 'staff_report:web';

/**
 * 이 접수의 `sourceRef` — **경로와 사건을 함께** 말한다.
 *
 * 🔴 **여기가 상수였다** (실측 2026-08-30, `e2e:live`). `incidents` 는
 *    `UNIQUE (tenant_id, store_id, source_ref)` 이고 저장소의 `create()` 는 그 값을
 *    **재시도 키**로 읽는다 — 같은 ref 인데 타입·요약이 다르면
 *    `source replay changed incident binding` 으로 **409** 다. 상수를 보내면 그래서
 *    **매장당 직원 접수가 평생 1건**이 되고, 두 번째부터는 접수가 안 된다.
 *
 * ⚠️ 그리고 그 실패가 조용하다. 409 는 `intakeOutcome` 의 어느 갈래에도 안 걸려
 *    `failed` 로 접히고, 화면은 이유 없이 폼에 머문다. 급한 사고를 적던 사람에게
 *    가장 나쁜 실패 모양이다.
 *
 * 🥇 **한 필드가 두 질문에 답하고 있었다** — *"어느 경로로 들어왔나"*(웹의 의도)와
 *    *"이것이 같은 사건인가"*(저장소의 용도). 둘이 갈리는 지점이 두 번째 접수다.
 *
 * 🔒 **새 난수를 만들지 않고 직전 호출이 만든 요약 참조에서 파생한다.** 그래야 같은
 *    접수를 재시도했을 때 같은 값이 나와 서버가 **정확히 멱등 처리**한다 — 그것이 그
 *    UNIQUE 가 원래 하려던 일이다. 난수였다면 재시도가 사고를 둘로 만든다.
 */
export function staffReportRef(summaryRef: string): string {
  const prefix = 'redacted:';
  const id = summaryRef.startsWith(prefix) ? summaryRef.slice(prefix.length) : summaryRef;
  // 🔒 저장소 CHECK 는 `^[a-z][a-z0-9_-]{1,31}:[A-Za-z0-9._:/-]+$` 다. 요약 참조의
  //    꼬리는 이미 그 문자 집합(`^redacted:[A-Za-z0-9._:/-]+$`)이라 그대로 이어 붙는다.
  return `${STAFF_REPORT_CHANNEL}/${id}`;
}

/**
 * 두 번째 호출의 본문.
 *
 * 🔒 `sourceRef` 는 **직원 접수임을 남기는 값**이다. 서버가 지어낼 수 없고(누가 냈는지는
 *    알지만 어느 경로인지는 모른다) 이후 조사에서 "앱에서 직원이 직접 냈다" 를 구분한다.
 *    ⚠️ 다만 경로**만** 실으면 안 된다 — 위 `staffReportRef` 의 주석 참조.
 */
export function intakeBody(
  draft: IncidentDraft,
  options: { readonly storeId: string; readonly summaryRef: string; readonly now: Date },
): Record<string, unknown> {
  const startedAt = options.now.toISOString();
  return {
    storeId: options.storeId,
    incidentType: draft.incidentType,
    sourceRef: staffReportRef(options.summaryRef),
    redactedSummaryRef: options.summaryRef,
    startedAt,
    // 🔒 다음 확인 시각은 **지금이 아니다.** 같은 값을 주면 접수 즉시 기한이 지난 사고가
    //    되어 점주 화면에서 빨갛게 뜬다. 위험하면 30분, 아니면 4시간 뒤에 다시 본다.
    nextCheckAt: new Date(
      options.now.getTime() + (draft.currentDanger ? 30 : 240) * 60_000,
    ).toISOString(),
    currentDanger: draft.currentDanger ?? false,
    majorOperationalImpact: draft.majorOperationalImpact,
  };
}
