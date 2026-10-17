/**
 * 준비실을 **여는 문과 바꾸는 손** (PLAN_54 C9 Phase 6 · PLAN_04).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * 준비실의 쓰기 표면은 **양쪽이 다 지어져 있었다.** 백엔드에 생성 1 + 변경 6, BFF 에
 * 경로 허용목록(`manager-catchall-routes.ts`)과 본문 검증기 6종(`manager-bff.ts` 의
 * `dossier-*` kind), 심지어 `document:approved:%2f..%2f` 주입까지 막아 둔 정규화 검사가
 * 있다. **그런데 그 문을 부르는 코드가 0건이었다.** 이 레포가 반복해 겪은
 * *"읽는 곳 16, 쓰는 곳 0"* 의 정반대 — 문은 다 있고 두드리는 사람이 없다.
 *
 * ## 🔒 동의가 먼저다 — 그리고 `channel` 이 정확해야 한다
 *
 * `create_dossier` 는 `purpose='grant_application_preparation' AND channel='product' AND
 * status='granted'` 인 **본인 명의** 동의 기록을 요구한다. 하나라도 어긋나면
 * `PermissionDenied` 이고, 그것은 화면에서 *"권한이 없습니다"* 로만 보인다 — 원인이
 * 어디에도 남지 않는다. 그래서 이 값들은 상수로 못박고
 * `test_dossier_consent_shape.py` 가 **백엔드 SQL 과 대조**한다.
 *
 * ⚠️ 기존 동의 화면은 `channel: 'web'` 을 쓴다. 그것을 그대로 재사용하면 동의는
 *    저장되는데 준비 시작은 **영원히 거부**된다 — 화면의 능력과 백엔드의 권한이 갈리는
 *    바로 그 모양이다.
 */

export type DossierIssue = { readonly field: string; readonly message: string };

/**
 * 준비실 동의의 **정확한 모양**.
 *
 * 🔒 세 값이 모두 백엔드 조회 조건과 같아야 한다. `version` 은 우리가 정하는 동의문
 *    버전이고 나머지 둘은 계약이 정한다.
 */
import type { WriteEnvelope } from '@/lib/write-action';

/**
 * 🔴 **준비실만 봉투가 다르다.** 이 계열 7경로는 전부
 * `GrantDossierFeatureEnvelopeDTO` 를 돌려주므로 결과가 `item` 이 아니라 `data` 에 있다.
 * 사고·발주 쪽 판정기(`INCIDENT_ENVELOPE`)를 그대로 재사용하면 **201 을 실패로 읽고**,
 * 생성이 멱등이라 다시 눌러도 같은 실패가 나온다(실측 2026-08-23 — 이 화면들이 실제로
 * 그 상태였다). 근거는 `test/harness/test_write_envelope_parity.py` 가 고정한다.
 */
export const DOSSIER_ENVELOPE: WriteEnvelope = 'data';

export const DOSSIER_CONSENT = {
  purpose: 'grant_application_preparation',
  channel: 'product',
  version: '2026-08-23',
  status: 'granted',
} as const;

/**
 * 이 준비의 목표.
 *
 * 🔒 **고정 문자열**이다. `grants.py` 는 호출자가 준 `goal_ref` 를 패턴만 검증하고 그대로
 *    저장하므로 공고마다 다른 값을 넣을 수도 있지만, 그러면 라벨 표가 그것을 따라갈 수
 *    없어 준비실 첫 줄이 영문 ref 로 뜬다(이 레포가 케이스 상세에서 이미 겪었다).
 */
export const DOSSIER_GOAL_REF = 'goal:grant-application-preparation';

/**
 * 🔴 **정책 값이다 — 확정 필요.** 계약이 정한 것은 상한(1년)뿐이고, 실제 보존 기간은
 *    제품 결정이다. 지금은 **마감일 + 180일**(상한 1년)로 둔다:
 *
 *    · 마감일에 맞춰 지우면 **보완 요청과 결과 통보가 오는 시점에** 근거가 사라진다
 *      (계약에 `supplements`·`result` 가 있다는 것이 그 일이 마감 뒤에 일어난다는 증거다).
 *    · 그렇다고 무조건 1년으로 두면 필요 없는 기간까지 사본을 들고 있게 된다 —
 *      사본을 늘리는 것은 보호가 아니다.
 *
 *    ⚠️ 180 이라는 숫자 자체는 계약에도 계획서에도 근거가 없다. 확정되면 이 상수만 바꾼다.
 */
export const DOSSIER_RETENTION_DAYS_AFTER_DEADLINE = 180;
const MAX_RETENTION_DAYS = 365;
const DAY_MS = 24 * 60 * 60 * 1000;

export function consentRef(consentId: string): string {
  return `consent:${consentId}`;
}

/**
 * 보존 기한.
 *
 * 🔒 백엔드는 `now < retention_until <= now + 365일` 을 요구한다. 마감이 멀면 상한에
 *    걸리므로 **잘라서** 보낸다 — 안 자르면 시작 버튼이 `InvalidValue` 로 죽고, 그 실패는
 *    "왜인지 안 되는 버튼" 으로만 보인다.
 */
export function retentionUntil(deadlineIso: string | null, now: Date): string | null {
  const cap = new Date(now.getTime() + MAX_RETENTION_DAYS * DAY_MS);
  const deadline = deadlineIso ? new Date(deadlineIso) : null;
  if (!deadline || Number.isNaN(deadline.getTime())) return null;
  const wanted = new Date(deadline.getTime() + DOSSIER_RETENTION_DAYS_AFTER_DEADLINE * DAY_MS);
  const chosen = wanted.getTime() > cap.getTime() ? cap : wanted;
  // 🔒 `now` 보다 뒤여야 한다. 마감이 오늘이어도 +180일이므로 정상 경로에서는 늘 참이지만,
  //    마감이 이미 지난 케이스가 흘러들면 여기서 막는다(그때 준비는 어차피 거부된다).
  return chosen.getTime() > now.getTime() ? chosen.toISOString() : null;
}

/** 공고 상세가 준비 시작에 필요한 것. 🔒 표시용 사실과 **따로** 싣는다. */
export type DossierStartContext = {
  readonly opportunityId: string;
  /** 64자 해시. 화면에 그리지 않지만 생성 본문이 요구한다(낙관적 잠금과 같은 역할). */
  readonly sourceVersion: string;
  readonly deadline: string | null;
  readonly preparationAllowed: boolean;
};

export function startIssues(context: DossierStartContext, now: Date): DossierIssue[] {
  const issues: DossierIssue[] = [];
  if (!context.preparationAllowed) {
    issues.push({ field: 'preparation', message: '지금은 서류 초안을 만들 수 없습니다.' });
  }
  if (!/^[0-9a-f]{64}$/.test(context.sourceVersion)) {
    issues.push({ field: 'sourceVersion', message: '공고 판 번호를 읽지 못했습니다.' });
  }
  if (retentionUntil(context.deadline, now) === null) {
    issues.push({ field: 'deadline', message: '마감일을 읽지 못해 보존 기한을 정할 수 없습니다.' });
  }
  return issues;
}

export function createBody(
  context: DossierStartContext,
  input: { storeId: string; consentId: string; idempotencyKey: string },
  now: Date,
): Record<string, unknown> {
  return {
    store_id: input.storeId,
    expected_source_version: context.sourceVersion,
    goal_ref: DOSSIER_GOAL_REF,
    consent_ref: consentRef(input.consentId),
    retention_until: retentionUntil(context.deadline, now),
    // 서버가 현재 매장 정보에서 누락 질문을 정합니다. 답변 폼은 실제 값을 보내고,
    // 서버가 준비실·동의·항목·값에 묶인 근거 참조를 만듭니다.
    missing_fact_fields: [],
    document_candidates: [],
    idempotency_key: input.idempotencyKey,
  };
}

export function createPath(opportunityId: string): string {
  return `/api/grants/${encodeURIComponent(opportunityId)}/dossiers`;
}

// ── 준비실 안에서 하는 변경 ──────────────────────────────────────────────────

/** 준비실 화면이 조치에 쓰는 재료. 🔒 사람 말과 **따로** 싣는다. */
export type DossierActionContext = {
  readonly caseId: string;
  readonly version: number | null;
  /** 봉투가 계산해 준 목록. 🔒 화면이 상태를 보고 짐작하지 않는다. */
  readonly actions: readonly string[];
  /** 아직 안 고른 승인 문서들. */
  readonly unselectedDocuments: readonly string[];
  readonly missingFactFields?: readonly DossierFactField[];
  readonly storeId?: string;
  readonly nextRoundContext?: DossierStartContext | null;
  readonly parentPreparationCaseId?: string | null;
  readonly nextPreparationCaseIds?: readonly string[];
};

/**
 * 화면이 **실제로 부를 수 있는** 조치.
 *
 * 실제 답변 값은 서버가 검증하고 값·출처·목적에 결속된 참조를 만듭니다.
 * 화면은 값과 멱등 키를 보내며, 동의·보존·Case 버전 검사는 서버가 유지합니다.
 */
export const SUPPORTED_ACTIONS = [
  'answer_safe_facts',
  'prepare_next_round',
  'select_approved_document',
  'review_for_manual_submission',
  'record_manual_submission',
  'record_supplement_request',
  'cancel',
] as const;

export const DOSSIER_FACT_FIELDS = ['biz_type', 'region', 'annual_revenue_krw', 'employee_count'] as const;
export type DossierFactField = (typeof DOSSIER_FACT_FIELDS)[number];
export const DOSSIER_FACT_INPUT_LABEL: Record<DossierFactField, string> = {
  biz_type: '업종', region: '지역', annual_revenue_krw: '연 매출 (원)', employee_count: '직원 수 (명)',
};

export function factAnswerIssues(context: DossierActionContext, values: Partial<Record<DossierFactField, string>>): DossierIssue[] {
  return (context.missingFactFields ?? []).flatMap((field) => {
    const value = (values[field] ?? '').trim();
    if (!value) return [{ field, message: `${DOSSIER_FACT_INPUT_LABEL[field]}를 입력해 주세요.` }];
    if (field === 'annual_revenue_krw' || field === 'employee_count') {
      const maximum = field === 'employee_count' ? 2147483647n : 9223372036854775807n;
      if (!/^[0-9]{1,19}$/.test(value) || BigInt(value) > maximum) {
        return [{ field, message: `${DOSSIER_FACT_INPUT_LABEL[field]}는 단위와 쉼표 없이 0 이상의 정수로 입력해 주세요.` }];
      }
    } else if (new TextEncoder().encode(value).length > 512) {
      return [{ field, message: `${DOSSIER_FACT_INPUT_LABEL[field]}가 너무 깁니다.` }];
    }
    return [];
  });
}

export function factAnswersBody(context: DossierActionContext, values: Partial<Record<DossierFactField, string>>, key: string): Record<string, unknown> {
  return { expected_version: context.version, idempotency_key: key,
    answers: (context.missingFactFields ?? []).map((field) => ({ field, value: (values[field] ?? '').trim() })) };
}

export function openActions(context: DossierActionContext): string[] {
  if (context.version === null) return [];
  return context.actions.filter((action) =>
    (SUPPORTED_ACTIONS as readonly string[]).includes(action),
  );
}

export function actionPath(context: DossierActionContext, action: string): string | null {
  const base = `/api/grants/dossiers/${encodeURIComponent(context.caseId)}`;
  switch (action) {
    case 'answer_safe_facts':
      return `${base}/answers`;
    case 'cancel':
      return `${base}/cancel`;
    case 'review_for_manual_submission':
      return `${base}/review`;
    case 'record_manual_submission':
      return `${base}/manual-submission`;
    case 'record_supplement_request':
      return `${base}/supplements`;
    default:
      return null;
  }
}

/**
 * 문서 선택 경로.
 *
 * 🔒 `document:approved:...` 는 **인코딩하지 않는다** — BFF 가 조각을 다시 이어 붙여
 *    허용목록과 대조하고, 그 대조는 디코드된 모양을 본다(`manager-catchall-routes.ts`).
 *    ⚠️ 그 파일이 막은 실제 주입이 `%2f..%2f` 였다 — 여기서 인코딩해 보내면 통과할
 *    문서가 통과하지 못하고, 통과시키려고 규칙을 풀면 그 방어가 사라진다.
 */
export function documentSelectPath(context: DossierActionContext, documentRef: string): string {
  return `/api/grants/dossiers/${encodeURIComponent(context.caseId)}/documents/${documentRef}/select`;
}

export function versionBody(context: DossierActionContext): Record<string, unknown> {
  return { expected_version: context.version };
}

export function reviewBody(context: DossierActionContext, now: Date): Record<string, unknown> {
  return {
    expected_version: context.version,
    // 🔒 검토 참조는 **이 준비실의 이 판**을 가리킨다. 시각을 넣지 않는 이유는 같은 판을
    //    두 번 검토했다는 기록이 의미가 없기 때문이다(판이 오르면 ref 도 바뀐다).
    review_ref: `review:dossier:${context.caseId}:v${context.version}`,
    reviewed_at: now.toISOString(),
  };
}

export function submissionIssues(input: { portal: string; reference: string }): DossierIssue[] {
  const issues: DossierIssue[] = [];
  if (input.portal.trim().length === 0) {
    issues.push({ field: 'portal', message: '어디에 접수하셨는지 적어 주세요.' });
  }
  if (input.portal.length > 200) {
    issues.push({ field: 'portal', message: '접수처는 200자를 넘을 수 없습니다.' });
  }
  if (input.reference.trim().length === 0) {
    issues.push({ field: 'reference', message: '접수번호나 확인할 수 있는 표시를 적어 주세요.' });
  }
  if (input.reference.length > 500) {
    issues.push({ field: 'reference', message: '접수번호는 500자를 넘을 수 없습니다.' });
  }
  return issues;
}

export function submissionBody(
  context: DossierActionContext,
  input: { portal: string; reference: string },
  now: Date,
): Record<string, unknown> {
  return {
    expected_version: context.version,
    submitted_at: now.toISOString(),
    portal: input.portal.trim(),
    receipt_or_reference: input.reference.trim(),
    // 🔒 첨부는 `document:approved:` 만 받는다. 지금 화면에는 그 참조를 만드는 자리가
    //    없으므로 **비워서 보낸다** — 아무 문자열이나 넣으면 422 다.
    attachment_refs: [],
  };
}

export function supplementIssues(input: { requestRef: string }): DossierIssue[] {
  const trimmed = input.requestRef.trim();
  if (trimmed.length === 0) {
    return [{ field: 'requestRef', message: '보완 요청 번호를 적어 주세요.' }];
  }
  if (!/^[A-Za-z0-9._:/-]+$/.test(trimmed) || trimmed.length > 400) {
    return [
      {
        field: 'requestRef',
        message: '영문·숫자와 . _ : / - 만 쓸 수 있고 400자를 넘을 수 없습니다.',
      },
    ];
  }
  return [];
}

export function supplementBody(
  context: DossierActionContext,
  input: { requestRef: string; fields: readonly string[] },
  now: Date,
): Record<string, unknown> {
  return {
    expected_version: context.version,
    request_ref: `manual-supplement:${input.requestRef.trim()}`,
    missing_fact_fields: [...input.fields],
    recorded_at: now.toISOString(),
  };
}

/** 버튼 문구 — 🔒 어휘 표(`dossierActionLabel`)와 달리 **무엇이 일어나는지**를 적는다. */
export const DOSSIER_ACTION_COPY: Record<string, { title: string; effect: string }> = {
  prepare_next_round: {
    title: '새 준비실 만들기',
    effect: '기존 초안·검토·접수 기록을 보존하고 현재 공고와 매장 정보로 새로 준비합니다.',
  },
  select_approved_document: {
    title: '이 서류를 쓰겠습니다',
    effect: '고른 서류만 초안에 들어갑니다. 외부로 나가는 것은 없습니다.',
  },
  review_for_manual_submission: {
    title: '초안 검토를 마쳤습니다',
    effect: '검토했다는 기록만 남습니다. 대신 접수하지 않습니다.',
  },
  record_manual_submission: {
    title: '접수했다고 기록하기',
    effect: '점주가 적어 주신 기록입니다. 포털이 받았는지는 확인하지 않습니다.',
  },
  record_supplement_request: {
    title: '보완 요청 기록하기',
    effect: '받으신 보완 요청을 남깁니다. 우리가 대신 회신하지 않습니다.',
  },
  cancel: {
    title: '준비 중단하기',
    effect: '준비를 멈춥니다. 이미 남은 기록은 보존 기한까지 남습니다.',
  },
};
