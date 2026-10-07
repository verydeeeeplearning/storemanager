/**
 * F08 문의를 **받아들이는** 걸음의 순수 판정 (PLAN_54 C7 Phase 5 · PLAN_42).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * F08 목록이 늘 비어 있었다. 그 빈 화면은 *"문의가 없다"* 로 읽히지만 실제로는
 * **"받을 문이 없다"** 였다 — 이 제품에는 리뷰·메신저 커넥터가 없고, 손으로 등록하는
 * 화면도 없었다. 백엔드 `POST /v1/customer-cases` 는 처음부터 있었고 BFF 만 비어
 * 있었다. 이 레포가 여러 번 겪은 *"소비자 0건"* 이 아니라 **생산자 0건**이다.
 *
 * ## 사실 확인은 고객에게 나가지 않는다
 *
 * `fact-requests` 는 **내부 질문 묶음**이다 — 도메인이 outbound 내부 채널
 * (`internal_fact_request:<대상>`)만 받고 `external_message_id` 가 있으면 거부한다
 * (`customer_case.py:543`). 화면 문구도 그 사실을 그대로 말해야 한다: 직원에게 묻는
 * 것이지 고객에게 되묻는 것이 아니다.
 */

/** 문의 종류 (`CustomerCaseType`, 2종). */
import type { WriteEnvelope } from '@/lib/write-action';

export const CUSTOMER_CASE_TYPES: readonly {
  readonly value: string;
  readonly label: string;
  readonly hint: string;
}[] = [
  { value: 'inquiry', label: '문의', hint: '전화·방문·메시지로 받은 질문이나 요청' },
  { value: 'review_issue', label: '리뷰 문제', hint: '공개된 곳에 올라온 불만이나 잘못된 내용' },
];

/** 민감도 (`CustomerCaseSensitivity`, 3종). 🔒 점주가 직접 고른다 — 추정하지 않는다. */
export const CUSTOMER_SENSITIVITIES: readonly {
  readonly value: string;
  readonly label: string;
  readonly hint: string;
}[] = [
  { value: 'normal', label: '일반', hint: '보통 문의입니다' },
  { value: 'sensitive', label: '민감', hint: '공개 답변 전에 한 번 더 확인이 필요합니다' },
  { value: 'high', label: '매우 민감', hint: '건강·사고·법적 다툼 등 사람이 직접 처리해야 합니다' },
];

/** 사실 확인을 누구에게 묻는가 (`FACT_REQUEST_TARGETS`). 🔒 `system` 은 사람이 아니라 뺀다. */
export const FACT_REQUEST_TARGETS: readonly {
  readonly value: string;
  readonly label: string;
}[] = [
  { value: 'staff', label: '직원에게' },
  { value: 'manager', label: '매장 관리자에게' },
];

/**
 * 사실 확인의 **목적 고정**.
 *
 * 🔒 목적 없이 개인정보를 다시 묻지 않는다는 것이 이 필드의 존재 이유다. 지금 이
 *    화면이 여는 목적은 하나뿐이라 **하나만** 싣는다 — 고를 수 있게 만들면 고르는
 *    사람이 목적을 정하게 되고, 그 순간 목적 제한이 형식이 된다.
 */
export const FACT_REQUEST_PURPOSE = 'purpose:customer-response-grounding';

/** 답변 기한 후보 — 시간 단위. 🔒 기본값을 몰래 정하지 않고 **고르게** 한다. */
export const SLA_CHOICES: readonly { readonly hours: number; readonly label: string }[] = [
  { hours: 4, label: '4시간 안에' },
  { hours: 24, label: '내일까지' },
  { hours: 72, label: '3일 안에' },
];

export function intakeBody(input: {
  storeId: string;
  caseType: string;
  channelRef: string;
  sourceRef: string;
  redactedBodyRef: string;
  sensitivity: string;
  slaHours: number;
  now: Date;
}): Record<string, unknown> {
  return {
    storeId: input.storeId,
    caseType: input.caseType,
    // 🔒 출처 키다 — 사건에 `source_refs` 로 저장된다. 백엔드가 같은 건으로 묶는 기준은
    //    이 값이 아니라 `external_message_id` 정확 일치이고, 손 등록은 그것을 보내지 않는다.
    sourceRef: input.sourceRef,
    channelRef: input.channelRef,
    redactedBodyRef: input.redactedBodyRef,
    occurredAt: input.now.toISOString(),
    slaDueAt: new Date(input.now.getTime() + input.slaHours * 3_600_000).toISOString(),
    sensitivity: input.sensitivity,
  };
}

export function factRequestBody(input: {
  version: number;
  requestedFrom: string;
  questionBundleRef: string;
  now: Date;
}): Record<string, unknown> {
  return {
    expectedVersion: input.version,
    requestedFrom: input.requestedFrom,
    questionBundleRef: input.questionBundleRef,
    purposeRef: FACT_REQUEST_PURPOSE,
    occurredAt: input.now.toISOString(),
  };
}

/**
 * 🔴 **답변만 봉투가 다르다.** `POST /v1/customer-cases/{id}/fact-responses` 는
 * `FactResponseMutationDTO` 를 통째로 돌려준다 — 같은 파일의 다른 쓰기들이 전부
 * `{item: …}` 인데 이것만 칸이 없다. 한 `send()` 로 둘 다 보내던 화면은 답변이
 * 성공할 때마다 "기록하지 못했습니다" 를 띄웠다(실측 2026-08-23).
 */
export const FACT_RESPONSE_ENVELOPE: WriteEnvelope = 'bare';

/** 나머지 고객 응대 쓰기는 `CustomerCaseMutationDTO` — `{item: …}` 이다. */
export const CUSTOMER_CASE_ENVELOPE: WriteEnvelope = 'item';

export function factResponseBody(input: {
  version: number;
  factRequestRef: string;
  redactedValueRef: string;
  redactedEvidenceRef: string;
  idempotencyKey: string;
  now: Date;
}): Record<string, unknown> {
  return {
    expectedVersion: input.version,
    factRequestRef: input.factRequestRef,
    redactedValueRef: input.redactedValueRef,
    // ⚠️ 계약이 **최소 한 건**을 요구한다(`min_length=1`). 빈 배열을 보내면 422 다.
    redactedEvidenceRefs: [input.redactedEvidenceRef],
    idempotencyKey: input.idempotencyKey,
    occurredAt: input.now.toISOString(),
  };
}

/** 대상 코드 → 우리말. 모르는 값은 원문으로 남긴다. */
export function factTargetLabel(value: string): string {
  return FACT_REQUEST_TARGETS.find((item) => item.value === value)?.label ?? value;
}
