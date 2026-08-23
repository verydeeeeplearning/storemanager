/**
 * F09 사고를 **점주가 닫는** 걸음의 순수 판정 (PLAN_54 C7 Phase 3 · PLAN_43).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * 쓰기 경로가 **전부** 있었다 — 백엔드 6개 라우트(`acknowledge`·`take-over`·`facts`·
 * `steps/{code}/complete`·`manual-attestations`·`reopen`), BFF catch-all 허용목록,
 * 그리고 `featureMutation` 의 본문 검증 6종까지. 그런데 **부르는 화면이 0장**이라
 * 점주는 사고를 볼 수만 있고 닫을 수 없었다. 사고는 접수만 되고 영원히 열려 있었다.
 *
 * ## 🔒 여기서 열지 않는 것 — 대응 절차 단계 기록
 *
 * `steps/{code}/complete` 는 **검토된 런북이 있어야** 열린다
 * (`incident.py:449` → `IllegalTransition("reviewed_runbook_required")` → 409).
 * 이 배포에는 런북이 없어서 `runbookBlocker` 가 그 사실을 실어 보낸다. 버튼을 만들면
 * **100% 409** 가 되므로 만들지 않고, 대신 *왜 안 열리는지*를 화면에 남긴다.
 *
 * ## ⚠️ 409 가 두 가지인데 BFF 가 하나로 만든다
 *
 * 백엔드는 `incident_conflict`(버전 충돌)와 `reviewed_runbook_required`(런북 없음)를
 * 가르지만, BFF 는 `manager_upstream_409` 하나로 접는다(`SAFE_UPSTREAM_STATUS`).
 * 🔒 그래서 **런북이 필요한 걸음을 이 화면이 아예 만들지 않는 것**이 중요하다 —
 *    만들었다면 "다른 사람이 먼저 바꿨습니다" 라는 **틀린 안내**가 나갔을 것이다.
 *    종결·확인·재개에는 런북 게이트가 없으므로(도메인 실측) 409 = 버전 충돌뿐이다.
 */

/** 지금 점주가 할 수 있는 한 걸음. 🔒 **둘 이상 열지 않는다** — 상태기계가 하나만 허락한다. */
export type IncidentStage =
  | { readonly kind: 'acknowledge' }
  | { readonly kind: 'close' }
  | { readonly kind: 'reopen' }
  | { readonly kind: 'none'; readonly reason: string };

/**
 * 상태 → 걸음. 정본은 `src/domain/entities/incident.py` 의 세 전이 함수다.
 *
 * - `acknowledge_incident`: `reported` 에서만
 * - `close_incident`: `acknowledged`·`active`·`needs_takeover`·`reopened`
 * - `reopen_incident`: `resolved` 에서만
 */
export function incidentStage(state: unknown): IncidentStage {
  switch (state) {
    case 'reported':
      return { kind: 'acknowledge' };
    case 'acknowledged':
    case 'active':
    case 'needs_takeover':
    case 'reopened':
      return { kind: 'close' };
    case 'resolved':
      return { kind: 'reopen' };
    default:
      // 🔒 모르는 상태에서 **아무 버튼도 열지 않는다.** 상태를 못 읽었는데 종결 버튼을
      //    주면, 그 버튼은 눌러 봐야 422 다.
      return { kind: 'none', reason: '이 사고의 상태를 읽지 못해 조치를 열지 않았습니다.' };
  }
}

/**
 * 종결 사유 (`IncidentResolutionCode`, 4종).
 *
 * 🔒 **설명을 붙인다.** `contained` 와 `restored` 를 이름만 보고 고르면 점주는
 *    "고쳤다" 와 "번지지 않게 막았다" 를 섞는다 — 그 둘은 다음에 무엇을 해야 하는지가
 *    정반대다.
 */
export const RESOLUTION_CODES: readonly {
  readonly value: string;
  readonly label: string;
  readonly hint: string;
}[] = [
  { value: 'restored', label: '원상 복구', hint: '문제가 해결되어 원래대로 돌아왔습니다' },
  { value: 'contained', label: '확산 차단', hint: '완전히 고치지는 못했지만 더 번지지 않게 막았습니다' },
  { value: 'false_alarm', label: '실제 사고 아님', hint: '확인해 보니 사고가 아니었습니다' },
  { value: 'human_handoff', label: '사람에게 넘김', hint: '외부 업체·전문가가 이어서 처리합니다' },
];

export function isResolutionCode(value: unknown): boolean {
  return RESOLUTION_CODES.some((item) => item.value === value);
}

/** 다음 확인 시각의 기본값 — 지금부터 `hours` 뒤. */
export function nextCheckAt(now: Date, hours: number): string {
  return new Date(now.getTime() + hours * 3_600_000).toISOString();
}

export function acknowledgeBody(input: { version: number; now: Date }): Record<string, unknown> {
  return {
    expectedVersion: input.version,
    occurredAt: input.now.toISOString(),
    // ⚠️ 백엔드가 `nextCheckAt` 을 **필수**로 받는다. 확인만 하고 다음 약속을 안 잡는
    //    사고가 없도록 계약이 그렇게 돼 있다 — 화면이 기본값을 준다.
    nextCheckAt: nextCheckAt(input.now, 4),
  };
}

export function closureBody(input: {
  version: number;
  resolutionCode: string;
  now: Date;
  evidenceRef: string;
  residualRiskRef: string;
}): Record<string, unknown> {
  return {
    expectedVersion: input.version,
    resolutionCode: input.resolutionCode,
    occurredAt: input.now.toISOString(),
    evidenceRefs: [input.evidenceRef],
    residualRiskRef: input.residualRiskRef,
  };
}

export function reopenBody(input: {
  version: number;
  now: Date;
  evidenceRef: string;
}): Record<string, unknown> {
  return {
    expectedVersion: input.version,
    occurredAt: input.now.toISOString(),
    nextCheckAt: nextCheckAt(input.now, 4),
    evidenceRef: input.evidenceRef,
  };
}

/**
 * 사고 변경의 결과.
 *
 * 🔒 `conflict` 를 일반 실패로 접지 않는다 — 같은 요청을 다시 보내면 **같은 409** 다.
 *    "잠시 후 다시" 를 권하면 점주는 될 때까지 누른다.
 */
export type IncidentActionOutcome =
  | { readonly kind: 'applied' }
  | { readonly kind: 'conflict' }
  | { readonly kind: 'denied' }
  | { readonly kind: 'gated' }
  | { readonly kind: 'invalid' }
  | { readonly kind: 'failed' };

export function incidentActionOutcome(status: number, payload: unknown): IncidentActionOutcome {
  const body =
    typeof payload === 'object' && payload !== null && !Array.isArray(payload)
      ? (payload as Record<string, unknown>)
      : null;
  if (status === 200 || status === 201) {
    // 🔒 응답에 바뀐 사고가 없으면 성공으로 읽지 않는다 — 화면을 새로 그릴 근거가 없다.
    const item = body?.item;
    return typeof item === 'object' && item !== null ? { kind: 'applied' } : { kind: 'failed' };
  }
  if (status === 403) return { kind: 'denied' };
  if (status === 503 && typeof body?.featureFlag === 'string') return { kind: 'gated' };
  if (status === 409) return { kind: 'conflict' };
  if (status === 400 || status === 422) return { kind: 'invalid' };
  return { kind: 'failed' };
}

/** 결과 → 점주에게 할 말. 🔒 영구 차단에 "잠시 후" 를 붙이지 않는다. */
export function incidentActionCopy(outcome: IncidentActionOutcome): string {
  switch (outcome.kind) {
    case 'applied':
      return '';
    case 'conflict':
      return '그 사이에 사고 상태가 바뀌었습니다. 화면을 새로 고쳐 지금 상태를 확인한 뒤 다시 시도해 주세요.';
    case 'denied':
      return '이 매장의 사고를 변경할 권한이 없습니다.';
    case 'gated':
      return '사고 처리 기능이 아직 열리지 않았습니다. 기다린다고 열리지는 않습니다.';
    case 'invalid':
      return '입력한 내용을 다시 확인해 주세요.';
    case 'failed':
      return '처리하지 못했습니다. 잠시 후 다시 시도해 주세요.';
  }
}
