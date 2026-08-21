/**
 * 운영 케이스 어휘 → 사람 말 (`demo/cheongsolro9`).
 *
 * 🔴 **왜 공용 모듈인가.** 처음엔 `BriefingBoard` 안에만 뒀는데, 같은 원시 enum 이
 *    케이스 상세(`ManagerCaseDetailSurface`)에도 그대로 떴다. 한 화면만 고치면
 *    브리핑에서 "실패 · 사람 개입 필요" 를 보고 눌러 들어간 상세에서 `failed_takeover`
 *    를 만난다 — 같은 값이 화면마다 다른 말을 하는 것이 원시 enum 노출보다 나쁘다.
 *
 * 🔒 **매핑에 없으면 원문을 그대로 돌려준다.** 계약에 새 enum 이 추가됐을 때
 *    빈칸이 되면 값이 조용히 사라진다. 원문이 보이면 최소한 눈에 띈다 —
 *    `entitlements.featureLabel` 이 같은 규칙을 쓴다.
 *
 * ⚠️ 이 파일은 **표시 계층**이다. 판정·분기에 쓰지 마라. 계약값은 그대로 흐른다.
 */

/** `UserAttention` — 사용자의 주의를 얼마나 요구하는가. */
export const ATTENTION_LABEL: Record<string, string> = {
  none: '정보',
  digest: '요약',
  decision: '확인 필요',
  immediate: '즉시 확인',
};

/** `CaseLifecycle` — 계약 enum 10종. */
export const LIFECYCLE_LABEL: Record<string, string> = {
  detected: '감지됨',
  assessing: '확인 중',
  planned: '계획 수립됨',
  awaiting_approval: '승인 대기',
  executing: '진행 중',
  monitoring: '관찰 중',
  resolved: '종결',
  cancelled: '취소됨',
  failed: '실패',
  needs_takeover: '사람이 처리해야 함',
};

/** `ExecutionStatus` — 계약 enum 15종. */
export const EXECUTION_LABEL: Record<string, string> = {
  not_executed: '아직 실행 안 함',
  approval_required: '승인 필요',
  approved_queued: '승인됨 · 대기',
  ready_for_dispatch: '발송 준비',
  dispatched_unconfirmed: '발송됨 · 확인 대기',
  provider_accepted: '접수됨',
  provider_delivered: '전달됨',
  business_completed: '완료',
  manual_attested: '사람이 직접 확인',
  outcome_unknown: '결과를 아직 모름',
  failed_retryable: '실패 · 재시도 가능',
  failed_takeover: '실패 · 사람 개입 필요',
  expired_unexecuted: '기한 만료',
  cancel_requested: '취소 요청됨',
  cancel_confirmed: '취소됨',
};

/** `StatusBasis` — **무엇을 근거로 그 상태를 말하는가.** */
export const BASIS_LABEL: Record<string, string> = {
  INTERNAL_STATE: '내부 상태',
  APPROVAL: '승인 기록',
  OUTBOX: '발송 기록',
  PROVIDER_RECEIPT: '수신 확인',
  MANUAL_ATTESTATION: '사람 확인',
  COMPLETION_PREDICATE: '완료 판정',
};

/** 완료 계약 판정 결과. */
export const COMPLETION_LABEL: Record<string, string> = {
  satisfied: '충족',
  not_satisfied: '아직 안 끝남',
  unknown: '판정 불가',
};

/**
 * `ActionRiskTier` — **그 행동이 얼마나 위험한가.**
 *
 * 🔴 승인 검토함이 `R3` 를 배지에 **그대로** 찍고 있었다(2026-08-21 실측). 대표에게
 *    `R3` 는 아무 뜻이 없는데, 하필 "승인함"은 *"제안만 하고 실행하지 않는다"* 를
 *    설명하는 차별점 화면이라 설명 못 할 글자가 붙어 있으면 안 된다.
 *
 * 🔒 **은어 센서가 이걸 구조적으로 못 잡았다.** `05-no-jargon` 의 정규식은
 *    `F\d{2}|MON-\d{2}|…` 만 보므로 `R\d` 는 애초에 대상이 아니었다. 라벨을 넣는 것과
 *    **함께** 정규식을 넓힌다 — 안 그러면 다음 자리에서 같은 일이 또 조용히 지나간다.
 *
 * 출처(지어내지 않았다): `docs/specs/내가게매니저_제품SPEC_v1.0.md` §4.1 위험 표 +
 * `docs/specs/…_사용자경험_상세기획_v1.0.md` 의 "대표 행동" 열.
 */
export const RISK_TIER_LABEL: Record<string, string> = {
  R0: '내부 조회',
  R1: '민감 정보 조회',
  R2: '되돌릴 수 있는 작업',
  R3: '외부에 나가는 작업',
  R4: '금전·계약 · 별도 검토',
};

export function label(map: Record<string, string>, value: string | null | undefined): string {
  if (!value) return '—';
  return map[value] ?? value;
}

/**
 * 백엔드가 요약을 못 채웠을 때의 자리표시자를 사람 말로 바꾼다.
 *
 * 🔴 `manager.py:349` 는 `f"{lifecycle.value} · 근거에 따라 상태를 표시합니다."` 를 넣는다.
 *    앞 토큰이 **영문 enum** 이라 화면에 `executing · …` 로 뜬다. 픽스처는 제대로 된
 *    문장을 주므로 이 결함은 **실 백엔드에서만** 보인다(2026-08-21 실측).
 *    앞 토큰이 lifecycle 일 때만 갈아끼우고, 아니면 원문을 그대로 둔다.
 */
export function humanizeImpact(text: string): string {
  const [head, ...rest] = text.split(' · ');
  return head in LIFECYCLE_LABEL ? [LIFECYCLE_LABEL[head], ...rest].join(' · ') : text;
}

/**
 * 개발자 문자열을 화면에서 뺀다.
 *
 * 🔴 `manager.py:352` 가 `agent_work_summary` 에
 *    `"durable ManagerCase v4; 실행·완료는 연결된 영수증과 완료 계약만 사용"` 을 넣고,
 *    `manager.py:1071` 이 `state_reason` 에 `"durable ManagerCase snapshot version 3"` 을 넣는다.
 *    둘 다 사용자에게 의미가 없다.
 *
 * 🔒 **대체 문구를 지어내지 않는다.** 없는 근거를 말하는 셈이 되어 `DESIGN.md` 의
 *    "Honest state" 를 어긴다. 그냥 빼고, 백엔드가 실제 요약을 채우면 다시 뜬다.
 */
export function dropInternalText(text: string | null | undefined): string | null {
  if (!text) return null;
  return text.startsWith('durable ManagerCase') ? null : text;
}
