/**
 * F10 **발송안**(campaign plan)을 만드는 걸음의 순수 판정 (PLAN_54 C7 Phase 7 · PLAN_14).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * 기회 조회는 *"지금 캠페인을 보내도 좋습니다"* 까지 말해 놓고 **거기서 끝났다.**
 * 발송안을 만드는 문(`POST /v1/growth/campaign-opportunities/{id}/plans`)은 있었고
 * BFF 도 있었는데 **부르는 화면이 0장**이었다. 그 앞의 두 문(고객 세그먼트 · 캠페인
 * 초안)은 **BFF 조차 없었다.**
 *
 * ## 🔒 왜 화면이 미리 검사하는가
 *
 * 백엔드 `CampaignPlanBody` 는 여섯 가지를 한꺼번에 본다(유효기간·발송 시간·예산 상한·
 * 정확한 혜택 문구·다른 숫자 없음). 전부 어긋나도 나가는 답은 **422 하나**이고,
 * BFF 는 그것을 *"입력한 내용을 확인한 뒤 다시 시도해 주세요"* 로 접는다. 문자
 * 4,000자를 다 쓴 뒤에 그 한 줄을 받으면 무엇이 틀렸는지 알 방법이 없다.
 *
 * ⚠️ **서버가 여전히 정본이다.** 여기 것은 *예의상 미리 보기*이고, 규칙이 갈리지
 *    않도록 시간 상수는 `test/harness/test_campaign_send_window_web_parity.py` 가
 *    파이썬 정본과 대조한다.
 */

/** 지역 시 기준 발송 허용 시간대. 🔒 파이썬 `campaign_send_window` 와 대조된다. */
import type { WriteEnvelope } from '@/lib/write-action';

export const CAMPAIGN_SEND_START_HOUR = 8;
export const CAMPAIGN_SEND_END_HOUR = 21;

export const BENEFIT_TYPES: readonly {
  readonly value: string;
  readonly label: string;
  readonly unit: string;
}[] = [
  { value: 'percent_discount', label: '퍼센트 할인', unit: '%' },
  { value: 'amount_discount', label: '금액 할인', unit: '원' },
];

/**
 * 문자에 **반드시 그대로** 들어가야 하는 혜택 표기.
 *
 * 🔒 백엔드가 `message_fact_token != expected` 면 거절한다 — 화면이 따로 만들면
 *    두 표기가 갈리고, 그 순간 문자 검사는 통과하는데 오퍼 검사가 막는다.
 */
export function factToken(benefitType: string, benefitValue: number): string {
  return benefitType === 'percent_discount' ? `${benefitValue}%` : `${benefitValue}원`;
}

/** 메뉴 참조 — 백엔드가 `접두사:값` 모양의 불투명 참조만 받는다. */
export function menuRef(menuId: string): string {
  return menuId.includes(':') ? menuId : `menu:${menuId}`;
}

const PERCENT_CLAIM = /(?<!\d)\d{1,3}%(?!\d)/g;
const AMOUNT_CLAIM = /(?<!\d)\d[\d,]*원(?!\d)/g;

/**
 * 문자 본문의 문제들 — **백엔드 규칙을 그대로** 비춘다
 * (`CampaignPlanBody.preview_is_exact_and_non_dispatching`).
 *
 * 🔴 규칙의 뜻: *"얼어붙은 혜택 숫자 말고 다른 숫자를 쓰지 마라."* 광고 문자에
 *    근거 없는 숫자가 하나라도 섞이면 그것이 곧 허위표시가 된다.
 */
export function messageIssues(
  body: string,
  benefitType: string,
  benefitValue: number,
): readonly string[] {
  const token = factToken(benefitType, benefitValue);
  const issues: string[] = [];
  if (!body.trim()) return ['문자 내용을 적어 주세요.'];

  const percents = new Set(body.match(PERCENT_CLAIM) ?? []);
  const amounts = new Set(body.match(AMOUNT_CLAIM) ?? []);
  const claimed = benefitType === 'percent_discount' ? percents : amounts;
  const other = benefitType === 'percent_discount' ? amounts : percents;

  if (!claimed.has(token)) {
    issues.push(`혜택을 "${token}" 라고 그대로 적어 주세요.`);
  }
  const strays = [...claimed].filter((item) => item !== token);
  if (strays.length > 0) {
    issues.push(`혜택과 다른 숫자가 있습니다: ${strays.join(' · ')}`);
  }
  if (other.size > 0) {
    issues.push(`이 캠페인에 없는 표기가 있습니다: ${[...other].join(' · ')}`);
  }
  return issues;
}

/** 보내는 시각의 문제들. 🔒 유효기간 **밖**이거나 야간이면 서버가 422 로 막는다. */
export function scheduleIssues(input: {
  scheduledAt: string;
  validFrom: string;
  validUntil: string;
  localHour: number;
}): readonly string[] {
  const issues: string[] = [];
  const at = Date.parse(input.scheduledAt);
  const from = Date.parse(input.validFrom);
  const until = Date.parse(input.validUntil);
  if (Number.isNaN(at) || Number.isNaN(from) || Number.isNaN(until)) {
    return ['날짜와 시각을 다시 확인해 주세요.'];
  }
  if (until <= from) issues.push('혜택 종료가 시작보다 빠릅니다.');
  if (at < from || at >= until) issues.push('보내는 시각이 혜택 기간 밖입니다.');
  if (input.localHour < CAMPAIGN_SEND_START_HOUR || input.localHour >= CAMPAIGN_SEND_END_HOUR) {
    issues.push(
      `밤에는 보낼 수 없습니다 — ${CAMPAIGN_SEND_START_HOUR}시부터 ` +
        `${CAMPAIGN_SEND_END_HOUR}시 사이로 정해 주세요.`,
    );
  }
  return issues;
}

/** 서울 기준 시(hour). ⚠️ 브라우저 시간대로 판단하면 해외에서 여는 순간 어긋난다. */
export function seoulHour(iso: string): number {
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return -1;
  return Number(
    new Intl.DateTimeFormat('en-GB', {
      timeZone: 'Asia/Seoul',
      hour: '2-digit',
      hour12: false,
    }).format(at),
  );
}

export type PlanDraft = {
  readonly campaignId: string;
  readonly templateVersion: string;
  readonly messageBody: string;
  readonly benefitType: string;
  readonly benefitValue: number;
  readonly menuIds: readonly string[];
  readonly inventoryCap: number;
  readonly validFrom: string;
  readonly validUntil: string;
  readonly budgetCapKrw: number;
  readonly marginFloorRate: number;
  readonly scheduledAt: string;
  readonly expectedCostKrw: number;
};

/** 보내기 전에 화면이 잡을 수 있는 문제 전부. 비어야 보낼 수 있다. */
export function planIssues(draft: PlanDraft): readonly string[] {
  // ⚠️ `campaignId` 는 **여기서 묻지 않는다.** 발송안은 캠페인 초안을 요구하지만 그
  //    초안은 같은 제출 흐름이 만든다 — 여기서 막으면 아무도 첫 발송안을 못 만든다.
  //    (처음에 그렇게 적었고, 컴포넌트 테스트가 "호출 0건" 으로 잡았다.)
  const issues: string[] = [];
  if (draft.menuIds.length === 0) issues.push('혜택을 적용할 메뉴를 하나 이상 고르세요.');
  if (!(draft.benefitValue > 0)) issues.push('혜택 값은 0보다 커야 합니다.');
  // 🔒 서버가 `expected_cost_krw > budget_cap_krw` 를 막는다. 같은 것을 미리 말한다.
  if (draft.expectedCostKrw > draft.budgetCapKrw) {
    issues.push('예상 비용이 예산 상한을 넘습니다.');
  }
  issues.push(...messageIssues(draft.messageBody, draft.benefitType, draft.benefitValue));
  issues.push(
    ...scheduleIssues({
      scheduledAt: draft.scheduledAt,
      validFrom: draft.validFrom,
      validUntil: draft.validUntil,
      localHour: seoulHour(draft.scheduledAt),
    }),
  );
  return issues;
}

/**
 * 🔴 `POST /v1/growth/campaign-opportunities/{id}/plans` 는 `CampaignPlanDTO` 를 통째로
 * 돌려준다 — 같은 흐름의 앞 두 칸(세그먼트·초안)은 `{item: …}` 인데 이것만 칸이 없다.
 * 예전에는 화면이 `|| response.status === 201` 로 판정을 건너뛰어 이 차이를 지웠다.
 */
export const CAMPAIGN_PLAN_ENVELOPE: WriteEnvelope = 'bare';

/** 🔒 사슬의 앞 두 칸(세그먼트·캠페인 초안)은 `{item: …}` 이다 — 같은 흐름, 다른 봉투. */
export const CAMPAIGN_DRAFT_ENVELOPE: WriteEnvelope = 'item';

export function planPayload(draft: PlanDraft, idempotencyKey: string): Record<string, unknown> {
  return {
    campaign_id: draft.campaignId,
    expected_version: 0,
    template_version: draft.templateVersion,
    message_body: draft.messageBody.trim(),
    offer: {
      benefit_type: draft.benefitType,
      benefit_value: draft.benefitValue,
      message_fact_token: factToken(draft.benefitType, draft.benefitValue),
      menu_scope: draft.menuIds.map(menuRef),
      inventory_cap: draft.inventoryCap,
      valid_from: draft.validFrom,
      valid_until: draft.validUntil,
      budget_cap_krw: draft.budgetCapKrw,
      margin_floor_rate: draft.marginFloorRate,
    },
    scheduled_at: draft.scheduledAt,
    expected_cost_krw: draft.expectedCostKrw,
    // 🔒 **미리보기까지만.** 이 화면은 외부로 아무것도 보내지 않는다.
    status: 'preview',
    idempotency_key: idempotencyKey,
  };
}

export function segmentPayload(input: {
  storeId: string;
  name: string;
  minVisits: number;
  frequencyCap: number;
}): Record<string, unknown> {
  return {
    storeId: input.storeId,
    name: input.name.trim(),
    purpose: 'marketing',
    minVisits: input.minVisits,
    frequencyCap: input.frequencyCap,
  };
}

export function campaignDraftPayload(input: {
  storeId: string;
  segmentId: string;
  name: string;
  templateId: string;
  message: string;
  frequencyCap: number;
  idempotencyKey: string;
}): Record<string, unknown> {
  return {
    storeId: input.storeId,
    segmentId: input.segmentId,
    name: input.name.trim(),
    templateId: input.templateId.trim(),
    message: input.message.trim(),
    frequencyCap: input.frequencyCap,
    // 🔒 **심사 통과 여부를 화면이 주장하지 않는다.** 카카오 친구톡 템플릿 심사는
    //    사람이 하는 외부 절차이고(PLAN_54 §6-4), 여기서 `true` 를 실으면 심사받지
    //    않은 문구가 승인된 것처럼 기록된다.
    templateApproved: false,
    idempotencyKey: input.idempotencyKey,
  };
}

// --- 단위가 섞인 재고의 점주 확인 (P71-F040b) -------------------------------------------
//
// 🔴 재고 단위가 섞인 매장(kg 과 ea 등)은 쿠폰 상한과 재고 수량을 정확히 비교할 수 없다.
//    백엔드는 점주가 그 사실을 확인한 기록이 있어야 발송안을 열고, 없으면 422 와 이유 코드를
//    준다. BFF 는 아래 허용 목록의 코드만 화면까지 전한다 — 코드가 빠지면 점주는
//    *"입력을 확인해 주세요"* 한 줄만 보고 고칠 수 없는 입력을 계속 고친다.

/** 점주가 확인하는 문장의 코드. 🔒 백엔드 `MIXED_UNIT_ACK_STATEMENT` 와 같다. */
export const MIXED_UNIT_STATEMENT = 'mixed_unit_inventory_reference_only';

/** 🔒 백엔드 `_translate` 가 내는 이유 코드. 이 두 개만 BFF 를 통과한다. */
export const PLAN_REASON_ACKNOWLEDGEMENT_REQUIRED = 'inventory_unit_acknowledgement_required';
export const PLAN_REASON_COMPOSITION_CHANGED = 'inventory_unit_composition_changed';
export const CAMPAIGN_PLAN_ERROR_DETAILS: ReadonlySet<string> = new Set([
  PLAN_REASON_ACKNOWLEDGEMENT_REQUIRED,
  PLAN_REASON_COMPOSITION_CHANGED,
]);

/** 🔴 확인 기록 응답도 `CampaignPlanDTO` 처럼 칸이 없는 DTO 다. */
export const CAMPAIGN_ACK_ENVELOPE: WriteEnvelope = 'bare';

/** 단위가 섞였다고 알려진 기회의 확인 대상. 수량은 안내용이고 지문이 확인의 키다. */
export type MixedUnits = {
  readonly fingerprint: string;
  readonly totalsByUnit: Readonly<Record<string, number>>;
};

export const REFERENCE_ONLY_TEXT = '단위가 섞여 재고 비교는 참고용입니다.';

export function unitAcknowledgementPayload(fingerprint: string): Record<string, unknown> {
  return { unit_fingerprint: fingerprint, statement: MIXED_UNIT_STATEMENT };
}

export type PlanFailureReason = 'acknowledgement_required' | 'composition_changed';

/** 발송안·확인 응답 본문에서 백엔드 이유 코드를 읽는다. 모르는 코드는 이유로 읽지 않는다. */
export function planFailureReason(payload: unknown): PlanFailureReason | null {
  if (typeof payload !== 'object' || payload === null) return null;
  const detail = (payload as Record<string, unknown>).detail;
  if (detail === PLAN_REASON_ACKNOWLEDGEMENT_REQUIRED) return 'acknowledgement_required';
  if (detail === PLAN_REASON_COMPOSITION_CHANGED) return 'composition_changed';
  return null;
}

/** 단위별 수량을 단위 이름 순서로 한 줄에 적는다. */
export function mixedUnitSummary(totalsByUnit: Readonly<Record<string, number>>): string {
  return Object.entries(totalsByUnit)
    .sort(([left], [right]) => left.localeCompare(right))
    .map(([unit, quantity]) => `${unit} ${quantity.toLocaleString('ko-KR')}`)
    .join(' · ');
}

/** 만들어진 발송안이 참고용 재고 비교로 열렸는지. 🔒 참이라고 명시한 응답만 참으로 읽는다. */
export function referenceOnlyOf(payload: unknown): boolean {
  return (
    typeof payload === 'object' &&
    payload !== null &&
    (payload as Record<string, unknown>).inventory_reference_only === true
  );
}
