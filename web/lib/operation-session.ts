import { isDistributionId,type DeclarationSnapshot } from '@/lib/operation-distributions';
import { validInstructionSnapshot } from '@/lib/operation-scheduling';
import { parseSessionTransitions, type SessionTransition } from './operation-session-transitions';

/**
 * 점검 세션 어휘·파싱 (PLAN_54 C5 Phase 3).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * F02 백엔드는 완비돼 있고 BFF 도 7경로를 연결해 두었는데, **그것을 쓰는 화면이 0장**이었다.
 * `/ops/checklist-status` 가 있긴 하지만 그것은 다른 서비스(`/v1/operations/daily-status`)를
 * 읽는 **읽기 전용** 보드다 — 화면에 *"예외 판정과 면제는 점주가 승인해야 반영됩니다"* 라고
 * 적어 두고도 면제할 자리가 없었다.
 *
 * 즉 세션을 만들 수도(Phase 1), 찾을 수도(Phase 2) 있게 됐지만 **손댈 자리**가 없었다.
 *
 * 🔒 **상태 어휘를 여기서 처음 만든다.** 웹에 `OperationItemStatus`·`OperationSessionState`
 *    를 번역하는 표가 하나도 없었다 — 그래서 화면에 영문 코드가 그대로 나갈 자리였다.
 *    두 표 모두 `test/harness/test_contract_enum_label_parity.py` 가 계약과 대조한다.
 */

/** `OperationItemStatus` — 항목 하나의 판정. */
export const ITEM_STATUS_LABEL: Record<string, string> = {
  done: '완료',
  // 🔒 "미완료" 가 아니다. 하지 않은 것과 **증빙이 오지 않은 것**은 다르고, 점검은 후자를
  //    센다 — 했는데 사진을 안 올린 경우가 실제로 가장 흔하다.
  missing: '증빙 없음',
  uncertain: '판정 불가',
  rejected: '반려됨',
  waived: '면제됨',
};

/** `OperationSessionState` — 세션 전체의 단계. */
export const SESSION_LIFECYCLE_LABEL: Record<string, string> = {
  scheduled: '예정',
  open: '진행 중',
  collecting: '증빙 수집 중',
  assessing: '판정 중',
  exception: '확인 필요',
  closed: '마감됨',
  cancelled: '취소됨',
};

/**
 * 이 항목이 **무엇을 요구하는가** (PLAN_54 C5 Phase 4).
 *
 * 🔒 화면이 이것을 읽어야 *제출할 수 있는 것만* 내놓는다. 읽지 않고 버튼을 다 그리면,
 *    사진이 필요한 항목에 확인만 보내고 "제출했다" 고 믿게 된다.
 */
export type EvidenceRule = {
  readonly allowedKinds: readonly string[];
  readonly minimumCount: number;
  readonly acknowledgmentRequired: boolean;
};

export type OperationItem = {
  readonly dependenciesSatisfied?: boolean | null;
  readonly itemId: string;
  readonly label: string;
  readonly status: string;
  readonly assigneeId: string | null;
  readonly rule: EvidenceRule;
  /** 이미 낸 증빙 수 — `minimumCount` 와 견줘 "몇 개 더" 를 말한다. */
  readonly evidenceCount: number;
  /** 낸 증빙의 종류와 참조. 사진은 서버가 보관한 `manual-check:<id>` 참조만 쓴다. */
  readonly evidence: readonly ItemEvidence[];
};

export type ItemEvidence = {
  readonly ref: string;
  readonly kind: string;
  /** 현재 담당자에게 낸 증빙인가. 인수인계 전 증빙은 판정 대상이 아니다. */
  readonly activeAssignment: boolean;
};

export type OperationSession = {
  readonly transitions?: readonly SessionTransition[];
  readonly declaration?: DeclarationSnapshot | null;
  readonly dueAt?: string | null;
  readonly sessionId: string;
  readonly storeId: string;
  readonly lifecycle: string;
  readonly businessDate: string;
  readonly version: number;
  readonly items: readonly OperationItem[];
  readonly attentionRequired: boolean;
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value.trim() !== '' ? value : null;
}

function parseItemEvidence(value: unknown): ItemEvidence[] {
  const rows: ItemEvidence[] = [];
  for (const raw of Array.isArray(value) ? value : []) {
    const row = record(raw);
    const ref = row ? text(row.evidenceRef) : null;
    const kind = row ? text(row.kind) : null;
    // 🔒 못 읽은 행은 버린다. 참조를 지어내면 없는 사진을 판정 대상으로 보여 준다.
    if (row && ref && kind) rows.push({ ref, kind, activeAssignment: row.activeAssignment === true });
  }
  return rows;
}

export function parseSession(payload: unknown): OperationSession | null {
  const data = record(record(payload)?.data);
  if (!data) return null;
  const sessionId = text(data.sessionId);
  const storeId = text(data.storeId);
  const lifecycle = text(data.lifecycle);
  if (!sessionId || !storeId || !lifecycle) return null;
  const transitions = parseSessionTransitions(data.transitions);
  if (!transitions || transitions.some((row) => row.storeId !== storeId
    || (row.oldSessionId !== sessionId && row.newSessionId !== sessionId))) return null;

  const declaration = data.declaration === undefined || data.declaration === null
    ? null : validInstructionSnapshot(data.declaration);
  if (data.declaration != null && (!declaration
    || declaration.declarationRef !== `template:${data.templateId}@${data.templateVersion}`
    || declaration.contentSha256 !== data.templateSha256
    || declaration.operationKind !== data.operationKind
    || typeof data.dueAt !== 'string' || !/(?:Z|[+-]\d\d:\d\d)$/.test(data.dueAt)
    || !Number.isFinite(Date.parse(data.dueAt)))) return null;
  const items: OperationItem[] = [];
  for (const raw of Array.isArray(data.items) ? data.items : []) {
    const item = record(raw);
    const itemId = item ? text(item.itemId) : null;
    if (!item || !itemId) { if (declaration) return null; continue; }
    if (declaration && (!declaration.items.some((entry) => entry.itemId === itemId) || items.some((entry) => entry.itemId === itemId))) return null;
    if (item.dependenciesSatisfied != null && typeof item.dependenciesSatisfied !== 'boolean') return null;
    const rule = record(item.evidenceRule);
    items.push({
      itemId,
      label: text(item.label) ?? itemId,
      status: text(item.status) ?? 'unknown',
      assigneeId: text(item.assigneeId),
      ...(typeof item.dependenciesSatisfied === 'boolean' ? { dependenciesSatisfied: item.dependenciesSatisfied } : {}),
      rule: {
        // 🔒 못 읽으면 **빈 목록**이다. 기본값으로 `['acknowledgment']` 를 넣으면 확인만으로
        //    끝나는 항목이 아닌데도 확인 버튼이 뜬다 — 관대한 기본값이 문을 연다.
        allowedKinds: Array.isArray(rule?.allowedKinds)
          ? rule.allowedKinds.filter((kind): kind is string => typeof kind === 'string')
          : [],
        minimumCount:
          typeof rule?.minimumCount === 'number' && Number.isFinite(rule.minimumCount)
            ? rule.minimumCount
            : 0,
        acknowledgmentRequired: rule?.acknowledgmentRequired === true,
      },
      evidenceCount: Array.isArray(item.evidence) ? item.evidence.length : 0,
      evidence: parseItemEvidence(item.evidence),
    });
  }
  return {
    sessionId,
    ...(transitions.length ? { transitions } : {}),
    storeId,
    declaration,
    dueAt: text(data.dueAt),
    lifecycle,
    businessDate: text(data.businessDate) ?? '',
    // 🔒 `version` 은 **CAS 키**다. 못 읽으면 0 으로 두어 쓰기가 거부되게 한다 — 지어낸
    //    버전으로 쓰면 남의 변경을 덮는다.
    version: typeof data.version === 'number' && Number.isFinite(data.version) ? data.version : 0,
    items,
    attentionRequired: data.attentionRequired === true,
  };
}

export function itemStatusLabel(status: string): string {
  // 🔒 모르는 상태를 "완료" 로도 "미완료" 로도 접지 않는다 — 원문을 보여 준다.
  return ITEM_STATUS_LABEL[status] ?? status;
}

export function sessionLifecycleLabel(lifecycle: string): string {
  return SESSION_LIFECYCLE_LABEL[lifecycle] ?? lifecycle;
}

/**
 * 이 항목을 **면제할 수 있는가**.
 *
 * 🔒 이미 끝난 것(`done`)과 이미 면제된 것(`waived`)에는 버튼을 주지 않는다. 백엔드가
 *    거부할 행동에 버튼을 달면 누른 사람이 100% 실패한다
 *    ([[ui-capability-vs-backend-authority]]).
 */
export function canWaive(item: OperationItem): boolean {
  return item.status !== 'done' && item.status !== 'waived';
}

/**
 * 이 세션을 **지금 손댈 수 있는가**.
 *
 * 마감·취소된 세션은 기록이다. 거기에 조작 버튼을 남기면 점주는 지난 점검을 고칠 수 있다고
 * 믿는다 — 그리고 백엔드는 거부한다.
 */
export function isSessionMutable(session: OperationSession): boolean {
  return ['scheduled', 'open', 'collecting', 'assessing', 'exception'].includes(session.lifecycle);
}

/**
 * 화면이 **지금 제출할 수 있는** 증빙 종류.
 *
 * 확인(`acknowledgment`)은 화면이 바로 보낸다. 사진(`photo`)은 직원이 먼저 점검 사진 제출 화면에서
 * 올려 서버가 보관한 사진을 이 항목에 연결하는 방식이다. 화면은 사진 파일, 해시, 촬영 시각을 만들지
 * 않고 서버 보관 참조만 보낸다. 그 밖의 종류는 아직 올릴 곳이 없다
 * ([[ui-capability-vs-backend-authority]]).
 */
export const SUBMITTABLE_KINDS: readonly string[] = ['acknowledgment', 'photo'];

export const STORED_PHOTO_PREFIX = 'manual-check:';

export function allowsKind(item: OperationItem, kind: string): boolean {
  return item.rule.allowedKinds.includes(kind);
}

/**
 * 이 항목에서 점주가 판정할 사진의 보관 ID.
 *
 * 사진 항목은 직원이 완료로 보낼 수 없고 점주 판정으로만 끝난다. 판정 대상은 현재 담당자에게 낸
 * 가장 최근 사진이며, 항목이 판정 대기(`uncertain`)일 때만 있다. 완료·반려·면제된 항목과 인수인계
 * 전 사진에는 판정 버튼을 주지 않는다.
 */
export function decidablePhotoCheckId(item: OperationItem): string | null {
  if (item.status !== 'uncertain' || !allowsKind(item, 'photo')) return null;
  const photos = item.evidence.filter(
    (entry) =>
      entry.kind === 'photo' && entry.activeAssignment && entry.ref.startsWith(STORED_PHOTO_PREFIX),
  );
  const latest = photos[photos.length - 1];
  return latest ? latest.ref.slice(STORED_PHOTO_PREFIX.length) : null;
}

export function submittableKinds(item: OperationItem): readonly string[] {
  return item.rule.allowedKinds.filter((kind) => SUBMITTABLE_KINDS.includes(kind));
}

/** 이 항목을 화면에서 **끝낼 수 있는가**. */
export function canCompleteHere(item: OperationItem): boolean {
  const submittable = submittableKinds(item);
  if (submittable.length === 0) return false;
  // 최소 개수를 확인 증빙만으로 채울 수 있어야 끝난다 — 사진 1장이 섞여 있으면 못 끝낸다.
  return item.rule.allowedKinds.every((kind) => SUBMITTABLE_KINDS.includes(kind));
}

/** 왜 여기서 끝낼 수 없는지 — 사람이 읽을 한 줄. */
export function blockedReason(item: OperationItem): string | null {
  if (canCompleteHere(item)) return null;
  const missing = item.rule.allowedKinds.filter((kind) => !SUBMITTABLE_KINDS.includes(kind));
  if (missing.length === 0) return '이 항목에 낼 수 있는 증빙 종류가 없습니다.';
  return `이 항목은 ${missing.join('·')} 증빙이 필요한데, 그 증빙을 올리는 기능이 아직 없습니다.`;
}

/**
 * 목록 한 줄 (PLAN_54 C5 Phase 2 계약 · Phase 5 화면).
 *
 * 🔒 상세와 **다른 타입**이다. 목록은 항목 배열을 싣지 않고 개수만 받는다 — 30일치를
 *    상세로 주면 화면 한 장이 수 MB 다.
 */
export type SessionSummary = {
  readonly sessionId: string;
  readonly businessDate: string;
  readonly operationKind: string;
  readonly lifecycle: string;
  readonly attentionRequired: boolean;
  readonly itemCounts: Readonly<Record<string, number>>;
};

export function parseSessionList(payload: unknown,expectedStoreId?:string): SessionSummary[] | null {
  const data = record(record(payload)?.data);
  if (!data || !Array.isArray(data.sessions)) return null;

  const sessions: SessionSummary[] = [];
  for (const raw of data.sessions) {
    const item = record(raw);
    const sessionId = item ? text(item.sessionId) : null;
    if(expectedStoreId&&(!item||item.storeId!==expectedStoreId||!isDistributionId(sessionId)||sessions.some(entry=>entry.sessionId===sessionId)))return null;
    if (!item || !sessionId) continue;
    const counts = record(item.itemCounts) ?? {};
    sessions.push({
      sessionId,
      businessDate: text(item.businessDate) ?? '',
      operationKind: text(item.operationKind) ?? '',
      lifecycle: text(item.lifecycle) ?? 'unknown',
      attentionRequired: item.attentionRequired === true,
      itemCounts: Object.fromEntries(
        Object.entries(counts).filter(([, v]) => typeof v === 'number'),
      ) as Record<string, number>,
    });
  }
  return sessions;
}

/** `open`/`close` — 여는 점검인가 닫는 점검인가. */
export const OPERATION_KIND_LABEL: Record<string, string> = {
  open: '개점 점검',
  close: '마감 점검',
};

export function operationKindLabel(kind: string): string {
  return OPERATION_KIND_LABEL[kind] ?? kind;
}

/**
 * 목록 한 줄이 말해야 할 것 — **몇 개 중 몇 개가 남았는가**.
 *
 * 🔒 "0건 남음" 과 "아직 아무것도 안 함" 을 같게 적지 않는다. 전자는 끝난 것이고 후자는
 *    시작 전이다.
 */
export function remainingLabel(summary: SessionSummary): string {
  const total = summary.itemCounts.total ?? 0;
  if (total === 0) return '항목 없음';
  const done = (summary.itemCounts.done ?? 0) + (summary.itemCounts.waived ?? 0);
  return done >= total ? `${total}개 모두 처리됨` : `${total}개 중 ${total - done}개 남음`;
}

/** Preserve declaration author order while keeping the server's visible result subset. */
export function orderedSessionItems(session: OperationSession): readonly OperationItem[] {
  if (!session.declaration) return session.items;
  const byId = new Map(session.items.map((item) => [item.itemId, item]));
  return session.declaration.items.flatMap((item) => {
    const result = byId.get(item.itemId);
    return result ? [result] : [];
  });
}

export function sessionDependencyMessage(session: OperationSession, item: OperationItem): string | null {
  if (item.dependenciesSatisfied === true) return null;
  if (item.dependenciesSatisfied === false) return '선행 항목 완료 후 확인할 수 있습니다.';
  const dependsOn = session.declaration?.items.find((entry) => entry.itemId === item.itemId)?.dependsOn ?? [];
  if (dependsOn.some((id) => !session.items.some((entry) => entry.itemId === id))) return '선행 항목 상태 확인이 필요합니다.';
  return dependsOn.every((id) => session.items.some((entry) => entry.itemId === id && ['done', 'waived'].includes(entry.status)))
    ? null : '선행 항목 완료 후 확인할 수 있습니다.';
}


export function acceptsSessionEvidence(session: OperationSession): boolean {
  return ['open', 'collecting', 'assessing', 'exception'].includes(session.lifecycle);
}

export function canCloseSession(session: OperationSession): boolean {
  if (!['collecting', 'assessing', 'exception'].includes(session.lifecycle) || session.items.length === 0) return false;
  if (session.declaration && (session.items.length !== session.declaration.items.length
    || !session.declaration.items.every((item) => session.items.some((result) => result.itemId === item.itemId)))) return false;
  return session.items.every((item) => item.status === 'done' || item.status === 'waived');
}
