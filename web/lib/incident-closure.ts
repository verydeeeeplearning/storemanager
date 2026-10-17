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
import type { WriteEnvelope } from '@/lib/write-action';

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
 * 🔒 사고 쓰기 열 경로는 전부 `{item: …}` 봉투다(`IncidentMutationDTO`).
 *
 * 🔴 **판정 함수는 여기 없다.** 예전에는 `incidentActionOutcome`/`incidentActionCopy` 가
 *    이 파일에 있었고, 새 화면들이 *가장 가까운 것*이라는 이유로 그것을 빌려 갔다.
 *    그래서 고객 응대 화면이 "이 매장의 **사고를** 변경할 권한이 없습니다" 라고 말했고,
 *    준비실 화면이 `{data}` 봉투를 `{item}` 으로 읽어 성공을 실패로 보고했다.
 *    잘못된 문은 **표시하지 않고 없앴다** — 지금은 `useWriteAction` 하나뿐이고,
 *    그것이 봉투와 주어를 **둘 다** 요구한다.
 */
export const INCIDENT_ENVELOPE: WriteEnvelope = 'item';


// ── 점주 화면의 사실 추가·인수 (P71-F017 후보 2) ────────────────────────────

/**
 * 사고를 변경할 수 있는 역할. 정본은 `src/infrastructure/api/incidents.py` 의
 * `_MANAGE_ROLES` 이고 `test/harness/test_incident_manage_role_parity.py` 가 두 집합이
 * 같은지 고정한다.
 *
 * 읽을 수 있는 역할(`_READ_ROLES`)과 다르다. 감사 역할은 사고를 읽을 수 있지만 쓰면 403 이다.
 * 그 역할에 버튼을 그리면 누르는 모든 조치가 실패한다.
 */
export const INCIDENT_MANAGE_ROLES: readonly string[] = ['owner', 'hq_admin', 'store_manager'];

/** 신원을 읽지 못한 경우(`null`)와 모르는 역할은 쓸 수 없는 것으로 본다. */
export function canManageIncident(role: string | null | undefined): boolean {
  return typeof role === 'string' && INCIDENT_MANAGE_ROLES.includes(role);
}

/**
 * 확인·종결·재개 말고 점주가 열 수 있는 조치. 정본은 `src/domain/entities/incident.py` 다.
 *
 * - `add_incident_fact`: 종결(`resolved`) 전에는 어느 상태에서나 더할 수 있다.
 * - `take_over_incident`: 종결 전에는 허용하지만, 접수 직후(`reported`)에는 담당이 아직 없고
 *   그 일은 '확인하고 맡기'가 하므로 열지 않는다.
 *
 * 모르는 상태에는 아무것도 열지 않는다. 상태를 읽지 못했는데 버튼을 주면 눌러 봐야 422 다.
 */
export function incidentSideActions(state: unknown): {
  readonly fact: boolean;
  readonly takeOver: boolean;
} {
  switch (state) {
    case 'reported':
      return { fact: true, takeOver: false };
    case 'acknowledged':
    case 'active':
    case 'needs_takeover':
    case 'reopened':
      return { fact: true, takeOver: true };
    default:
      return { fact: false, takeOver: false };
  }
}

/** 점주가 더하는 사실의 종류. 코드 어휘는 열려 있고(`^[A-Za-z0-9_.-]+$`) 화면은 하나만 쓴다. */
export const MANAGER_FACT_CODE = 'manager_observation';

/**
 * 사실 상태(`IncidentFactStatus` 4종)의 선택지. 순서가 화면의 순서다.
 * `test_contract_enum_label_parity.py` 가 계약 값과의 일치를 고정한다.
 */
export const INCIDENT_FACT_STATUS_LABEL: Record<string, string> = {
  known: '직접 확인함',
  reported: '전해 들음',
  unknown: '아직 알 수 없음',
  disputed: '사람마다 말이 다름',
};

/**
 * 상태에 따른 확신도. 이 값은 화면이 정한 기본값이고 모델이 계산한 값이 아니다.
 * 백엔드는 0~1 범위만 검사한다.
 */
const FACT_CONFIDENCE: Readonly<Record<string, number>> = {
  known: 1,
  reported: 0.5,
  unknown: 0,
  disputed: 0.5,
};

/**
 * 사실의 `sourceRef`. 저장된 요약 참조에서 파생하므로 같은 입력을 다시 보내면 같은 값이
 * 나온다. 난수를 쓰면 같은 사실을 다른 출처로 기록하게 된다.
 * 형식은 백엔드 패턴 `^[a-z][a-z0-9_-]{1,31}:[A-Za-z0-9._:/-]{1,480}$` 을 따른다.
 */
export function factSourceRef(valueRef: string): string {
  const prefix = 'redacted:';
  const id = valueRef.startsWith(prefix) ? valueRef.slice(prefix.length) : valueRef;
  return `manager_report:web/${id}`;
}

export function factBody(input: {
  version: number;
  now: Date;
  valueRef: string;
  status: string;
}): Record<string, unknown> {
  return {
    expectedVersion: input.version,
    factCode: MANAGER_FACT_CODE,
    valueRef: input.valueRef,
    sourceRef: factSourceRef(input.valueRef),
    observedAt: input.now.toISOString(),
    status: input.status,
    confidence: FACT_CONFIDENCE[input.status] ?? 0,
  };
}

/**
 * 인수 본문. 인계 대상 사람을 고르는 필드는 계약에 없다. 호출자 본인이 담당이 된다.
 * 다음 확인 시각은 확인·재개와 같이 4시간 뒤다.
 */
export function takeoverBody(input: {
  version: number;
  now: Date;
  reasonRef: string;
}): Record<string, unknown> {
  return {
    expectedVersion: input.version,
    occurredAt: input.now.toISOString(),
    nextCheckAt: nextCheckAt(input.now, 4),
    reasonRef: input.reasonRef,
  };
}
