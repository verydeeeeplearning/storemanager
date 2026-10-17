/**
 * F08 문의에 **답하는** 걸음의 순수 판정 (PLAN_54 C7 Phase 4 · PLAN_42).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * 답변 경로가 **전부** 있었다 — 백엔드 라우트 5개(`drafts`·`fact-responses`·
 * `manual-publish-attestations`·`customer-response`·`resolve`), BFF 허용목록,
 * `featureMutation` 본문 검증 5종. 그런데 **부르는 화면이 0장**이라 점주는 문의를
 * 볼 수만 있고 답할 수 없었다.
 *
 * ## 🔒 화면의 능력 ≠ 백엔드의 권한
 *
 * 이 레포는 모든 동의에 철회 버튼을 달았는데 백엔드가 주체 본인만 허용해서 **100%
 * 실패하는 버튼**을 만든 적이 있다. 여기서 같은 실수를 피하려면 도메인 게이트를
 * 화면이 **미리** 알아야 한다:
 *
 * - 초안의 `channel` 은 **이 문의에 연결된 채널**이어야 한다
 *   (`customer_cases.py:657` — 아니면 422). 그래서 자유 입력이 아니라 **고르기**다.
 * - `answered`·`corrected`·`replaced_manually`·`refunded_manually` 는 **게시 진술이나
 *   전달 영수증이 있어야** 한다(`customer_case.py:766`).
 * - `no_response` 는 **`waiting_customer` 상태에서만** 가능하다.
 * - 게시 진술의 `externalReference` 는 **유일**해야 한다(같은 값이면 422).
 *
 * ## ⚠️ 사람이 쓴 초안의 출처를 뭐라고 적는가
 *
 * `brandVoiceVersion` 과 `modelOrRuleVersion` 은 *"이 문장을 무엇이 만들었나"* 에
 * 답하는 필드다. 사람이 손으로 쓴 초안에 모델 버전을 적으면 **거짓**이고, 그럴듯한
 * 값을 지어내면 나중에 근거 대조가 자기검토가 된다(이 레포가 DeepSeek 별칭에서 이미
 * 겪었다). 그래서 있는 그대로 적는다 — `human:manager`.
 */

/** 🔒 사람이 썼다는 사실을 그대로 적는다. 모델 버전을 지어내지 않는다. */
export const HUMAN_AUTHORSHIP = 'human:manager';

/** 아직 답이 오지 않은 사실 확인 요청. */
export type PendingFactRequest = {
  readonly requestRef: string;
  readonly requestedFrom: string;
  readonly requestedAt: string;
};

/**
 * 상세 응답에서 **아직 답이 없는** 요청만 고른다.
 *
 * 🔒 이미 답한 요청에 또 답하면 도메인이 막는다 — 그 422 는 화면에서
 *    *"입력을 확인해 주세요"* 로만 보인다.
 */
export function pendingFactRequests(payload: unknown): readonly PendingFactRequest[] {
  const data = record(payload);
  const items = Array.isArray(data?.factRequests) ? data.factRequests : [];
  return items.flatMap((item) => {
    const row = record(item);
    if (!row || row.status !== 'requested') return [];
    const requestRef = typeof row.requestRef === 'string' ? row.requestRef : '';
    const requestedFrom = typeof row.requestedFrom === 'string' ? row.requestedFrom : '';
    const requestedAt = typeof row.requestedAt === 'string' ? row.requestedAt : '';
    return requestRef ? [{ requestRef, requestedFrom, requestedAt }] : [];
  });
}

/** 상세 응답에서 **조치 판단에 필요한 것만** 뽑아낸 것. */
export type CustomerReplyContext = {
  readonly caseId: string;
  readonly version: number;
  readonly state: string;
  /** 초안을 보낼 수 있는 채널. 🔒 비면 초안을 만들 수 없다(백엔드가 422 로 막는다). */
  readonly channels: readonly string[];
  /**
   * 저장된 초안. 게시 진술이 **이 중 하나의 판번호와 채널**을 가리켜야 한다.
   *
   * ⚠️ 채널을 따로 짐작하지 않는다 — 진술은 *"이 초안을 이 채널로 전했다"* 는 말이라,
   *    다른 채널을 실으면 기록이 사실과 어긋난다.
   */
  readonly drafts: readonly { readonly version: number; readonly channel: string }[];
  /** 이미 쓴 외부 참조. 🔒 같은 값을 다시 보내면 422 다. */
  readonly attestedReferences: readonly string[];
  readonly hasManualAttestation: boolean;
  readonly hasProviderDelivery: boolean;
  /**
   * 마지막 응답 뒤에 고객 채널로 들어온 상호작용이 있는가.
   *
   * 🔒 백엔드 `has_customer_reply_since_last_response` 와 같은 규칙이다. 답변류 종결 사유 4종은
   *    이것이 참일 때만 열린다. 내부 사실 확인 답변(`internal_fact_response…`)은 고객 회신이 아니다.
   */
  readonly customerRepliedSinceResponse: boolean;
  /** 아직 답이 오지 않은 사실 확인 요청 (PLAN_54 C7 Phase 5). */
  readonly pendingFacts: readonly PendingFactRequest[];
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function rows(value: unknown): Record<string, unknown>[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((item) => {
    const row = record(item);
    return row ? [row] : [];
  });
}

function texts(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === 'string' && item !== '')
    : [];
}

/** 고객이 아닌 내부 사실 확인 채널 접두사 (`customer_case.py` 의 FACT_* 상수와 같다). */
const INTERNAL_CHANNEL_PREFIXES = ['internal_fact_request:', 'internal_fact_response'] as const;

function epoch(value: unknown): number | null {
  if (typeof value !== 'string') return null;
  const parsed = Date.parse(value);
  return Number.isNaN(parsed) ? null : parsed;
}

function customerRepliedSinceResponse(
  interactions: Record<string, unknown>[],
  attestations: Record<string, unknown>[],
  receipts: Record<string, unknown>[],
): boolean {
  const moments = [
    ...attestations.map((item) => epoch(item.publishedAt)),
    ...receipts.filter((item) => item.state === 'delivered').map((item) => epoch(item.occurredAt)),
  ].filter((value): value is number => value !== null);
  if (moments.length === 0) return false;
  const lastResponse = Math.max(...moments);
  return interactions.some((item) => {
    const at = epoch(item.occurredAt);
    return (
      item.direction === 'inbound' &&
      typeof item.channel === 'string' &&
      !INTERNAL_CHANNEL_PREFIXES.some((prefix) => (item.channel as string).startsWith(prefix)) &&
      at !== null &&
      at > lastResponse
    );
  });
}

export function parseCustomerReplyContext(payload: unknown): CustomerReplyContext | null {
  const data = record(payload);
  if (!data) return null;
  const caseId = typeof data.caseId === 'string' ? data.caseId : '';
  const state = typeof data.state === 'string' ? data.state : '';
  const version = typeof data.version === 'number' ? data.version : null;
  // 🔒 셋 중 하나라도 없으면 **조치를 열지 않는다.** 버전 없이 보내면 눌러 봐야 422 다.
  if (!caseId || !state || version === null) return null;

  const interactions = rows(data.interactions);
  const attestations = rows(data.manualPublishAttestations);
  return {
    caseId,
    version,
    state,
    // 🔒 백엔드가 보는 곳과 **같은 두 곳**에서 모은다 — `channel_refs` 와 상호작용의 채널.
    channels: [
      ...new Set([
        ...texts(data.channelRefs),
        ...interactions.flatMap((item) => (typeof item.channel === 'string' ? [item.channel] : [])),
      ]),
    ],
    drafts: rows(data.drafts).flatMap((item) =>
      typeof item.version === 'number' && typeof item.channel === 'string'
        ? [{ version: item.version, channel: item.channel }]
        : [],
    ),
    attestedReferences: attestations.flatMap((item) =>
      typeof item.externalReference === 'string' ? [item.externalReference] : [],
    ),
    hasManualAttestation: attestations.length > 0,
    hasProviderDelivery: rows(data.providerReceipts).some((item) => item.state === 'delivered'),
    customerRepliedSinceResponse: customerRepliedSinceResponse(
      interactions,
      attestations,
      rows(data.providerReceipts),
    ),
    pendingFacts: pendingFactRequests(payload),
  };
}

/** 종결 사유 (`CustomerResolutionCode`, 6종). */
export const CUSTOMER_RESOLUTION_CODES: readonly {
  readonly value: string;
  readonly label: string;
  readonly hint: string;
}[] = [
  { value: 'answered', label: '답변함', hint: '문의에 답을 드렸습니다' },
  { value: 'corrected', label: '바로잡음', hint: '잘못된 부분을 고치고 알렸습니다' },
  { value: 'replaced_manually', label: '교환·재제공', hint: '다시 만들어 드렸습니다' },
  { value: 'refunded_manually', label: '환불함', hint: '직접 환불 처리했습니다' },
  { value: 'no_response', label: '고객 회신 없음', hint: '기다렸지만 답이 오지 않았습니다' },
  { value: 'invalid', label: '문의가 아님', hint: '스팸이거나 잘못 들어온 건입니다' },
];

/** 게시 진술의 종류 (`ManualResponseKind`, 2종). */
export const MANUAL_RESPONSE_KINDS: readonly {
  readonly value: string;
  readonly label: string;
}[] = [
  { value: 'publish', label: '공개된 곳에 올렸습니다 (리뷰 답글 등)' },
  { value: 'response', label: '고객에게 직접 전했습니다 (전화·메시지 등)' },
];

/**
 * 지금 고를 수 있는 종결 사유.
 *
 * 🔴 **도메인이 막는 것을 화면이 먼저 안다.** 답변류 4종은 게시 진술이나 전달
 *    영수증이 있어야 하고, `no_response` 는 회신 대기 상태에서만 된다. 전부 보여 주면
 *    그중 넷은 눌러 봐야 422 이고, 그 422 는 화면에서 *"입력을 확인해 주세요"* 로만
 *    보인다 — 무엇을 확인해야 하는지 아무도 모른다.
 */
export function allowedResolutionCodes(context: CustomerReplyContext): readonly string[] {
  const responded = context.hasManualAttestation || context.hasProviderDelivery;
  return CUSTOMER_RESOLUTION_CODES.filter((code) => {
    if (code.value === 'no_response') return context.state === 'waiting_customer';
    if (code.value === 'invalid') return true;
    // 🔒 응답을 기록했다고 끝이 아니다. 고객 회신이 기록돼야 답변류로 닫을 수 있다.
    return responded && context.customerRepliedSinceResponse;
  }).map((code) => code.value);
}

/** 왜 종결 사유가 잠겨 있는지. 🔒 잠긴 이유를 말하지 않으면 고장으로 읽힌다. */
export function resolutionLockReason(context: CustomerReplyContext): string | null {
  if (!context.hasManualAttestation && !context.hasProviderDelivery) {
    return '답변했다고 기록하기 전에는 답변류 사유를 고를 수 없습니다 — 근거 없는 종결을 막기 위해서입니다.';
  }
  if (!context.customerRepliedSinceResponse) {
    return '고객 회신이 기록되기 전에는 답변류 사유를 고를 수 없습니다. 회신이 오지 않으면 고객 회신 없음으로 마무리합니다.';
  }
  return null;
}

/** 답변을 어디까지 왔나. 🔒 `resolved` 면 여기서 더 할 일이 없다. */
export function customerReplyStage(
  context: CustomerReplyContext,
): 'draft' | 'attest' | 'resolve' | 'done' {
  if (context.state === 'resolved') return 'done';
  if (context.drafts.length === 0) return 'draft';
  if (!context.hasManualAttestation && !context.hasProviderDelivery) return 'attest';
  return 'resolve';
}

/**
 * 본문의 sha256 — **백엔드가 저장하는 것과 같은 문자열**로 계산한다.
 *
 * ⚠️ 백엔드는 `normalize_summary_body` 로 `strip()` 한 뒤 해시한다
 *    (`redacted_summary.py:87`). 여기서 다듬지 않고 해시하면 앞뒤 공백 하나에
 *    두 값이 갈리는데, **아무도 대조하지 않으므로 조용히 어긋난다** — 저장된 요약과
 *    초안 미리보기 해시가 다른 글을 가리키게 된다.
 */
export async function bodyDigest(body: string): Promise<string> {
  const bytes = new TextEncoder().encode(body.trim());
  const digest = await crypto.subtle.digest('SHA-256', bytes);
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, '0')).join('');
}

export function draftBody(input: {
  version: number;
  channel: string;
  bodyRef: string;
  bodySha256: string;
  now: Date;
}): Record<string, unknown> {
  return {
    expectedVersion: input.version,
    channel: input.channel,
    brandVoiceVersion: HUMAN_AUTHORSHIP,
    bodyRef: input.bodyRef,
    bodySha256: input.bodySha256,
    factualClaimRefs: [],
    policyWarnings: [],
    modelOrRuleVersion: HUMAN_AUTHORSHIP,
    createdAt: input.now.toISOString(),
  };
}

/**
 * 게시 진술 — **초안 하나를 가리킨다.**
 *
 * 🔒 판번호와 채널을 그 초안에서 함께 읽는다. 따로 받으면 *"3판을 카카오로 전했다"*
 *    같은, 어느 쪽도 검증되지 않는 기록이 만들어진다.
 */
export function attestationBody(input: {
  version: number;
  draft: { version: number; channel: string };
  externalReference: string;
  action: string;
  now: Date;
}): Record<string, unknown> {
  return {
    expectedVersion: input.version,
    channel: input.draft.channel,
    publishedAt: input.now.toISOString(),
    externalReference: input.externalReference,
    draftVersion: input.draft.version,
    action: input.action,
  };
}

/** 진술이 가리킬 초안 — **가장 최근 판**. 없으면 진술 자체를 열지 않는다. */
export function latestDraft(
  context: CustomerReplyContext,
): { version: number; channel: string } | null {
  return context.drafts.reduce<{ version: number; channel: string } | null>(
    (best, item) => (best === null || item.version > best.version ? item : best),
    null,
  );
}

export function resolveBody(input: {
  version: number;
  code: string;
  humanAttestationRef: string;
  now: Date;
}): Record<string, unknown> {
  return {
    expectedVersion: input.version,
    code: input.code,
    humanAttestationRef: input.humanAttestationRef,
    occurredAt: input.now.toISOString(),
    factRefs: [],
  };
}
