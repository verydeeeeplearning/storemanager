/**
 * catch-all BFF 라우트의 **경로 허용목록** (PLAN_49 M6.4 · §7.5).
 *
 * 🔒 catch-all 이 받은 조각을 그대로 업스트림 경로에 이어 붙이면, 그 라우트는 "우리
 *    세션을 붙여 백엔드 아무 데나 부르는 프록시"가 된다 — `onboarding-routes.ts` 가 이미
 *    적어 둔 위험이다. 그런데 이 4종은 그 허용목록 없이 라우트 안에 인라인으로 흩어져
 *    있었고 **단위 검증이 0건**이었다. 순수 함수로 떼어 라우트 없이 단독 검증한다.
 *
 * 🔴 실제 주입이 하나 있었다(2026-08-17 실측, 이 파일이 닫는다). `document:approved:` ref
 *    의 문자 클래스가 `.` 와 `/` 를 둘 다 받아서, `%2f` 로 인코딩해 보내면 상위 조립부의
 *    `new URL()`(`manager-bff.ts:748`)이 `..` 를 접어 **다른 기능 표면**을 겨눴다:
 *      `document:approved:%2f..%2f..%2f..%2f..%2fmanager%2fpolicies`
 *        → `/v1/grants/manager/policies/select`
 *    세그먼트 단위 검사로는 못 막는다 — Next 가 디코드한 뒤라 `..` 가 **한 조각 안**에
 *    들어온다. 그래서 방어는 조립된 경로가 **정규화로 접히지 않는가**로 세웠다.
 */

import { grantOpportunityId, managerCaseId, managerPathToken } from '@/lib/manager-bff';
import type { FeatureMutationKind } from '@/lib/manager-bff';

export type MutationTarget = { path: string; kind: FeatureMutationKind };

/**
 * 조립된 경로가 이미 정규화돼 있는가 — `new URL()` 이 접을 여지가 없어야 한다.
 *
 * `..`·`.`·빈 세그먼트가 하나라도 있으면 최종 URL 이 우리가 의도한 곳과 달라진다.
 * 값 하나하나를 검사하는 대신 **결과 경로**를 보는 이유는, 위험한 조각이 어느 입력에서
 * 왔는지와 무관하게 같은 불변식으로 막히기 때문이다.
 */
export function isNormalizedPath(path: string): boolean {
  if (!path.startsWith('/')) return false;
  return path
    .slice(1)
    .split('/')
    .every((segment) => segment.length > 0 && segment !== '.' && segment !== '..');
}

/** 해소된 경로를 내보내기 직전의 마지막 관문. 접히는 경로는 존재하지 않은 것으로 친다. */
function safePath(path: string): string | null {
  return isNormalizedPath(path) ? path : null;
}

function safeTarget(path: string, kind: FeatureMutationKind): MutationTarget | null {
  return isNormalizedPath(path) ? { path, kind } : null;
}

// ── 준비실(dossier) ──────────────────────────────────────────────────────────

const DOSSIER_ACTIONS = {
  answers: 'dossier-answers',
  cancel: 'dossier-version',
  review: 'dossier-review',
  'manual-submission': 'dossier-manual-submission',
  supplements: 'dossier-supplement',
} as const satisfies Record<string, FeatureMutationKind>;

/** 승인된 문서만. 백엔드(`grants.py:183`)와 같은 문자 클래스·상한을 쓴다. */
const DOCUMENT_REF = /^document:approved:[A-Za-z0-9._:/-]+$/;
const DOCUMENT_REF_MAX = 500;

export function dossierGetTarget(parts: readonly string[]): string | null {
  if (parts.length !== 1) return null;
  const caseId = managerCaseId(parts[0]);
  return caseId ? safePath(`/v1/grants/dossiers/${caseId}`) : null;
}

export function dossierPostTarget(parts: readonly string[]): MutationTarget | null {
  const caseId = managerCaseId(parts[0] ?? '');
  if (!caseId) return null;

  if (parts.length === 2 && Object.hasOwn(DOSSIER_ACTIONS, parts[1])) {
    const action = parts[1] as keyof typeof DOSSIER_ACTIONS;
    return safeTarget(`/v1/grants/dossiers/${caseId}/${action}`, DOSSIER_ACTIONS[action]);
  }

  if (parts.length >= 4 && parts[1] === 'documents' && parts.at(-1) === 'select') {
    const documentRef = parts.slice(2, -1).join('/');
    if (!DOCUMENT_REF.test(documentRef) || documentRef.length > DOCUMENT_REF_MAX) return null;
    // safeTarget 이 여기서 `..` 를 잡는다 — 위 정규식만으로는 통과한다.
    return safeTarget(
      `/v1/grants/dossiers/${caseId}/documents/${documentRef}/select`,
      'dossier-version',
    );
  }

  return null;
}

// ── 발주안(order proposal) ───────────────────────────────────────────────────

const ORDER_ACTIONS = {
  versions: 'order-version',
  export: 'order-export',
  'manual-order-attestations': 'order-manual-attestation',
  'arrival-events': 'order-arrival',
} as const satisfies Record<string, FeatureMutationKind>;

export function orderProposalGetTarget(parts: readonly string[]): string | null {
  if (parts.length !== 1) return null;
  const proposalId = managerCaseId(parts[0]);
  return proposalId ? safePath(`/v1/order-proposals/${proposalId}`) : null;
}

export function orderProposalPostTarget(parts: readonly string[]): MutationTarget | null {
  if (parts.length !== 2) return null;
  const proposalId = managerCaseId(parts[0]);
  const action = parts[1];
  if (!proposalId || !Object.hasOwn(ORDER_ACTIONS, action)) return null;
  const kind = ORDER_ACTIONS[action as keyof typeof ORDER_ACTIONS];
  return safeTarget(`/v1/order-proposals/${proposalId}/${action}`, kind);
}

// ── 사고(incident) ───────────────────────────────────────────────────────────

const INCIDENT_ACTIONS = {
  facts: 'incident-fact',
  acknowledge: 'incident-acknowledge',
  'take-over': 'incident-takeover',
  'manual-attestations': 'incident-closure',
  reopen: 'incident-reopen',
} as const satisfies Record<string, FeatureMutationKind>;

export function incidentPostTarget(
  rawIncidentId: string,
  action: readonly string[],
): MutationTarget | null {
  const incidentId = managerCaseId(rawIncidentId);
  if (!incidentId) return null;

  const joined = action.join('/');
  if (Object.hasOwn(INCIDENT_ACTIONS, joined)) {
    const kind = INCIDENT_ACTIONS[joined as keyof typeof INCIDENT_ACTIONS];
    return safeTarget(`/v1/incidents/${incidentId}/${joined}`, kind);
  }

  if (action.length === 3 && action[0] === 'steps' && action[2] === 'complete') {
    const step = managerPathToken(action[1], 100);
    if (step) return safeTarget(`/v1/incidents/${incidentId}/steps/${step}/complete`, 'incident-step');
  }

  return null;
}

// ── 캠페인(campaign) ─────────────────────────────────────────────────────────

export function campaignGetTarget(rawCampaignId: string, action: string): string | null {
  const campaignId = grantOpportunityId(rawCampaignId);
  if (!campaignId || action !== 'observations') return null;
  return safePath(`/v1/growth/campaigns/${campaignId}/observations`);
}

export function campaignPostTarget(
  rawCampaignId: string,
  action: string,
): MutationTarget | null {
  const campaignId = grantOpportunityId(rawCampaignId);
  if (!campaignId || action !== 'manual-result-attestations') return null;
  return safeTarget(
    `/v1/growth/campaigns/${campaignId}/manual-result-attestations`,
    'campaign-manual-result',
  );
}
