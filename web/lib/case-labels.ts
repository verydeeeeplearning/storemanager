/**
 * 운영 케이스 어휘 → 사람 말.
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

/** 실행 상태의 화면 문구. */
export const EXECUTION_LABEL: Record<string, string> = {
  not_executed: '아직 실행 안 함',
  internal_applied: '가게 기록에 반영됨',
  waiting_for_facts: '점주 답변 기다림',
  waiting_for_feedback: '산출물 의견 기다림',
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
/*
  🔴 **`내부 상태` 는 은어를 은어로 옮긴 것이었다** (실측 2026-08-25 — 케이스 상세
     캡처에 `상태 근거: 내부 상태` 가 떠 있었다). 형제 값들은 전부 *무엇을 근거로*
     를 말한다 — `승인 기록`·`발송 기록`·`수신 확인`·`사람 확인`·`완료 판정`.
     혼자만 *"우리 내부의 무엇"* 이라고 말해서, 읽는 사람이 얻는 정보가 0 이었다.
     `INTERNAL_STATE` 는 승인도 발송도 사람도 아닌 **시스템 자신의 기록**이 근거라는
     뜻이므로 형제들과 같은 형태로 적는다.

  🔒 이 표는 `lib/no-jargon.test.ts` 의 **소스 센서가 닿지 못하던 자리**였다 —
     그 센서는 `.tsx` 의 JSX 텍스트만 보는데 이 문자열은 `.ts` 의 라벨 표에 산다.
     같은 커밋에서 센서를 라벨 표까지 넓혔다.
*/
export const BASIS_LABEL: Record<string, string> = {
  INTERNAL_STATE: '시스템 기록',
  APPROVAL: '승인 기록',
  OUTBOX: '발송 기록',
  PROVIDER_RECEIPT: '수신 확인',
  MANUAL_ATTESTATION: '사람 확인',
  COMPLETION_PREDICATE: '완료 판정',
};

/**
 * `confidence_basis` — **왜 그 신뢰도인가.**
 *
 * 🔴 실 백엔드가 `deterministic_rule`·`durable product proposal` 같은 값을 그대로
 *    내려보낸다(실측 2026-08-25). 그동안 화면이 이 필드를 **한 번도 안 그려서** 문제가
 *    드러나지 않았을 뿐이다 — 그리기 시작하는 순간 영문이 뜬다.
 *
 * 🔒 출처는 지어내지 않았다. `grep "confidence_basis=" src/` 로 실제 방출값을
 *    전수 열거했다(12종 + 시드의 `deterministic_rule`).
 * 🔒 사전에 없으면 **원문을 남긴다** — 조용히 지우면 근거가 없는 항목과 구별되지 않는다.
 */
export const CONFIDENCE_BASIS_LABEL: Record<string, string> = {
  deterministic_rule: '정해진 규칙으로 판정',
  deterministic_mon02_inputs_and_ruleset: '입력값과 규칙으로 계산',
  deterministic_inventory_policy_projection: '재고 정책으로 계산',
  deterministic_campaign_opportunity_rules: '캠페인 규칙으로 판정',
  confirmed_absence_and_committed_shift: '확정된 근무와 결원 확인',
  frozen_template_and_durable_item_results: '고정된 양식과 항목 결과',
  immutable_a2_preview_and_append_only_events: '변경 불가 미리보기와 기록',
  manual_or_exact_source_intake: '사람이 넣었거나 원본 그대로',
  reported_not_verified: '신고 내용 · 확인 전',
  version_frozen_official_source_and_ref_only_dossier: '고정된 공식 자료',
  'durable approval request': '승인 요청 기록',
  'durable correlated runtime evidence': '실행 기록을 대조',
  'durable product proposal': '제품 제안 기록',
};

/**
 * `severity` — **얼마나 중요한가.** 계약 enum 5종.
 *
 * 🔴 알림함이 이 값을 한 번도 안 그렸다. 그래서 열 건이 올라오면 **무엇부터 볼지**
 *    화면이 말해 주지 않았고, 대표는 위에서부터 순서대로 읽는 수밖에 없었다.
 */
export const SEVERITY_LABEL: Record<string, string> = {
  normal: '보통',
  info: '참고',
  attention: '주의',
  urgent: '급함',
  critical: '심각',
};

/** 중요도 → 배지 톤. 🔒 새 색을 만들지 않는다 — `--st-*` 6쌍이 전부다. */
export const SEVERITY_TONE: Record<string, string> = {
  normal: 'sys',
  info: 'sys',
  attention: 'wait',
  urgent: 'error',
  critical: 'error',
};

/**
 * `DataSourceMode` — 이 판단이 **어떤 자료 위에** 서 있는가.
 *
 * 🔒 `FIXTURE` 를 *"예시"* 라고 분명히 말한다. 시연 중에 이 값이 뜨면 그것은
 *    **실제 매장 기록이 아니라는 뜻**이고, 그 구분이 흐려지면 시연이 거짓말이 된다.
 */
export const DATA_SOURCE_LABEL: Record<string, string> = {
  LIVE: '연동된 실제 기록',
  USER_INPUT: '직접 입력한 값',
  CSV: '파일로 올린 값',
  MANUAL_ATTESTATION: '사람이 적어 준 값',
  FIXTURE: '예시 값 · 실제 아님',
  MIXED: '여러 출처가 섞임',
};

/** `RetryState` — 실패한 뒤 **다시 시도하고 있는가.** */
export const RETRY_LABEL: Record<string, string> = {
  NONE: '없음',
  SCHEDULED: '다시 시도 예정',
  EXHAUSTED: '재시도를 다 씀',
  MANUAL_REQUIRED: '사람이 다시 해야 함',
};

/**
 * `NextCheckState` (PLAN68 K05): 화면의 다음 확인 시각이 재개 약속 원장에 등록된 약속인지 나타낸다.
 *
 * 🔒 `scheduled` 만 시각을 예정으로 표시한다. 반면 나머지 상태는 시각보다 **그 시각을 믿을 수 없는
 *    이유**를 먼저 표시한다. 원장에 없는 시각을 예정처럼 표시하면, 사용자는 아무도 다시 확인하지
 *    않는 업무를 기다리게 된다.
 */
export const NEXT_CHECK_LABEL: Record<string, string> = {
  none: '',
  scheduled: '다시 확인 예정',
  overdue: '예정 시각이 지났어요. 다시 확인을 기다리고 있어요.',
  disconnected: '자동으로 다시 확인하는 기능이 아직 연결되지 않았어요.',
  delayed: '처리 지연 · 자동 확인 작업의 응답을 기다리고 있어요.',
  unregistered: '다시 확인할 일정이 등록되지 않았어요.',
  mismatch: '등록된 일정과 표시 시각이 달라요. 업무를 다시 열어 확인해 주세요.',
  orphaned: '일정은 등록됐지만 업무에 표시된 시각이 없어요.',
};

/** `CancelOutcome` — 취소 요청이 **어떻게 됐는가.** */
/**
 * 에이전트 알림의 전달 단계 (P71-F014, `DeliveryStage`). 🔒 도달·열람은 증거가 있을 때만
 * 백엔드가 보낸다. `unknown` 을 도달로 바꿔 말하지 않는다.
 */
export const DELIVERY_STAGE_LABEL: Record<string, string> = {
  prepared: '준비됨 · 아직 게시 전',
  app_published: '앱에 게시됨',
  provider_accepted: '발송 업체가 받음',
  reached: '도달 확인됨',
  read: '열람 확인됨',
  unknown: '전달 결과를 확인하지 못함',
};

export const CANCEL_LABEL: Record<string, string> = {
  NONE: '없음',
  REQUESTED: '취소 요청됨',
  CONFIRMED: '취소됨',
  NOT_CANCELLABLE_ALREADY_EXECUTED: '이미 나가서 취소할 수 없음',
  UNKNOWN: '결과를 확인하지 못함',
};

/**
 * `EffectCapability` — 이 항목이 **어디까지 할 수 있는가.**
 *
 * ⚠️ **여기로 옮겨 왔다** (PLAN_56 Phase 6). 원래 `lib/feature-views.ts` 안의
 *    비공개 상수였는데, 알림함도 같은 enum 을 그려야 해서 사본을 만들 뻔했다 —
 *    같은 계약값에 표가 둘이면 한쪽만 갱신돼도 **둘 다 맞아 보인다**.
 */
export const EFFECT_LABEL: Record<string, string> = {
  READ_ONLY: '조회만',
  PROPOSAL_ONLY: '제안만 · 실행하지 않음',
  INTERNAL_WRITE: '내부 기록까지',
  EXTERNAL_EFFECT: '외부 발송까지',
  BLOCKED: '차단됨',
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
