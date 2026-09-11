import { boundedText } from '@/lib/bff-input';
import { classifyFailure, failureCopy } from '@/lib/error-surface';
import type { components } from '@/lib/api/generated';
import { isDistributionId as isUuid, parseDeclarationSnapshot, type DeclarationSnapshot } from '@/lib/operation-distributions';
import { parseSessionTransitions, type SessionTransition } from './operation-session-transitions';

// Matches the HQ-01 typed HTTP contract; no client field determines authority.
export type EvidenceRule = {
  allowedKinds: ('photo' | 'check' | 'text' | 'acknowledgment')[];
  minimumCount: number;
  acknowledgmentRequired: boolean;
};
export type ManualItem = {
  itemId: string;
  label: string | null;
  requiredRole: string | null;
  dueOffsetMinutes: number | null;
  severityOnMiss: 'info' | 'warning' | 'critical' | null;
  evidenceRule: EvidenceRule | null;
  privacyClass: 'public' | 'internal' | 'personal' | 'restricted' | null;
  standardText: string | null;
  dependsOn: string[];
};
export type ManualPlan = {
  operationKind: string;
  timezone: string | null;
  calendarRule: string | null;
  items: ManualItem[];
};
export type StandardDraft = {
  draftId: string; templateId: string; storeId: string | null;
  revision: number; baseVersion: number; body: ManualPlan; bodyDigest: string;
  missingFields: string[]; isEffectiveDeclaration: false;
};
export type StoreApplication = {
  storeId: string; layer: 'brand' | 'store' | 'none'; overridden: boolean;
  declarationRef: string | null; contentSha256: string | null;
};
export type StandardReview = {
  reviewId: string; draftId: string; draftRevision: number; reviewDigest: string;
  publicationVersion: number; contentSha256: string; effectiveFrom: string;
  applicationScope: 'all_tenant_stores' | 'store'; storeId: string | null;
  notificationStoreIds: string[]; inFlightPolicy: 'keep' | 'switch'; stores: StoreApplication[];
  items: { itemId: string; maturity: 'M0'; canBlock: false }[];
  sessionImpactDigest?: string | null; sessionImpacts?: SessionImpact[];
  replacements?: ReplacementCommand[]; switchReason?: string | null;
};
export type SessionImpact = {
  sessionId: string; storeId: string; sessionVersion: number; lifecycle: string;
  businessDate: string; dueAt: string; declarationRef: string; contentSha256: string;
  replacementEligible: boolean;
};
export type ReplacementCommand = {
  sessionId: string; dueAt: string; assignments: { itemId: string; assigneeId: string }[];
};
export type StandardPublication = {
  draftId: string; reviewId: string; distributionId: string; templateId: string;
  templateVersion: number; contentSha256: string; effectiveFrom: string;
  applicationScope: 'all_tenant_stores' | 'store'; notificationStoreIds: string[];
  inFlightPolicy: 'keep' | 'switch'; stores: StoreApplication[]; cancelledSessionIds: string[];
  replacementSessions?: SessionTransition[];
};
export type CreateDraftCommand = {
  draftId: string; storeId: string | null; expectedBaseVersion: number; body: ManualPlan;
};
export type EditDraftCommand = { expectedRevision: number; body: ManualPlan };
export type ReviewCommand = {
  expectedRevision: number; expectedBodyDigest: string; effectiveFrom: string;
  notificationStoreIds: string[]; inFlightPolicy: 'keep' | 'switch';
  expectedImpactDigest?: string; replacements?: ReplacementCommand[]; switchReason?: string;
};
export type PublishCommand = {
  reviewId: string; expectedDraftRevision: number; expectedReviewDigest: string; expectedBaseVersion: number;
};
export type StandardSource = Omit<components['schemas']['WorkPlanAuthoringSourceView'], 'declaration' | 'manualBody'> & {
  declaration: DeclarationSnapshot; manualBody: ManualPlan | null;
};
export type StandardHead = Omit<components['schemas']['WorkPlanAuthoringHeadView'], 'effective' | 'head'> & {
  effective: StandardSource | null; head: StandardSource | null;
};
export type RevisionStart = {
  storeId: string | null; expectedBaseVersion: number; body: ManualPlan; source: StandardSource | null;
};

function record(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown> : null;
}
function keys(row: Record<string, unknown>, allowed: readonly string[]): boolean {
  return Object.keys(row).every((key) => allowed.includes(key));
}
const integer = (value: unknown, min = 1): value is number => Number.isSafeInteger(value) && Number(value) >= min;
const hash = (value: unknown): value is string => typeof value === 'string' && /^[0-9a-f]{64}$/.test(value);
const strings = (value: unknown): value is string[] => Array.isArray(value) && value.every((item) => typeof item === 'string');
const instant = (value: unknown): value is string => typeof value === 'string'
  && /T.*(?:Z|[+-]\d{2}:\d{2})$/.test(value) && Number.isFinite(Date.parse(value));
const ids = (value: unknown): value is string[] => Array.isArray(value)
  && value.length >= 1 && value.length <= 1000 && value.every(isUuid)
  && new Set(value).size === value.length;
const scope = (value: unknown): value is StandardReview['applicationScope'] => value === 'all_tenant_stores' || value === 'store';

function nullableText(value: unknown, maximum: number): boolean {
  return value === null || (typeof value === 'string' && boundedText(value, maximum) !== null);
}
function evidenceRule(value: unknown): EvidenceRule | null {
  const row = record(value);
  if (!row || !keys(row, ['allowedKinds', 'minimumCount', 'acknowledgmentRequired'])
    || !Array.isArray(row.allowedKinds) || row.allowedKinds.length < 1 || row.allowedKinds.length > 4
    || !row.allowedKinds.every((kind) => ['photo', 'check', 'text', 'acknowledgment'].includes(kind))
    || !integer(row.minimumCount, 0) || row.minimumCount > 20
    || (row.acknowledgmentRequired !== undefined && typeof row.acknowledgmentRequired !== 'boolean')) return null;
  return { allowedKinds: row.allowedKinds, minimumCount: row.minimumCount,
    acknowledgmentRequired: row.acknowledgmentRequired === true };
}
function item(value: unknown): ManualItem | null {
  const row = record(value);
  if (!row || !keys(row, ['itemId', 'label', 'requiredRole', 'dueOffsetMinutes', 'severityOnMiss', 'evidenceRule', 'privacyClass', 'standardText', 'dependsOn'])
    || boundedText(row.itemId, 100) === null) return null;
  const label = row.label ?? null;
  const requiredRole = row.requiredRole ?? null;
  const offset = row.dueOffsetMinutes ?? null;
  const severity = row.severityOnMiss ?? null;
  const privacy = row.privacyClass ?? null;
  const text = row.standardText ?? null;
  const depends = row.dependsOn ?? [];
  const rule = row.evidenceRule == null ? null : evidenceRule(row.evidenceRule);
  if (!nullableText(label, 300) || !nullableText(requiredRole, 100) || !nullableText(text, 4000)
    || (offset !== null && (!integer(offset, -207360) || offset > 207360))
    || (severity !== null && !['info', 'warning', 'critical'].includes(String(severity)))
    || (privacy !== null && !['public', 'internal', 'personal', 'restricted'].includes(String(privacy)))
    || (row.evidenceRule != null && rule === null) || !strings(depends) || depends.length > 100) return null;
  return { itemId: row.itemId as string, label: label as string | null, requiredRole: requiredRole as string | null,
    dueOffsetMinutes: offset as number | null, severityOnMiss: severity as ManualItem['severityOnMiss'],
    privacyClass: privacy as ManualItem['privacyClass'], standardText: text as string | null,
    evidenceRule: rule, dependsOn: depends };
}
export function manualPlan(value: unknown): ManualPlan | null {
  const row = record(value);
  const rawItems = row?.items === undefined ? [] : row.items;
  if (!row || !keys(row, ['operationKind', 'timezone', 'calendarRule', 'items'])
    || !boundedText(row.operationKind, 100) || !nullableText(row.timezone ?? null, 100)
    || !nullableText(row.calendarRule ?? null, 1000) || !Array.isArray(rawItems) || rawItems.length > 100) return null;
  const items = rawItems.map(item);
  if (items.some((entry) => entry === null)) return null;
  const valid = items as ManualItem[];
  if (new Set(valid.map((entry) => entry.itemId)).size !== valid.length) return null;
  return { operationKind: row.operationKind as string, timezone: row.timezone as string | null ?? null,
    calendarRule: row.calendarRule as string | null ?? null, items: valid };
}
export function parseDraft(value: unknown): StandardDraft | null {
  const row = record(value);
  if (!row || !isUuid(row.draftId) || !isUuid(row.templateId)
    || (row.storeId !== null && !isUuid(row.storeId)) || !integer(row.revision)
    || !integer(row.baseVersion, 0) || !hash(row.bodyDigest) || !strings(row.missingFields)
    || row.isEffectiveDeclaration !== false) return null;
  const body = manualPlan(row.body);
  return body ? { draftId: row.draftId, templateId: row.templateId, storeId: row.storeId,
    revision: row.revision, baseVersion: row.baseVersion, body, bodyDigest: row.bodyDigest,
    missingFields: row.missingFields, isEffectiveDeclaration: false } : null;
}
export function parseStandardSource(value: unknown): StandardSource | null {
  const row = record(value);
  if (!row || !isUuid(row.templateId) || !integer(row.templateVersion)
    || (row.storeId !== null && !isUuid(row.storeId)) || !instant(row.effectiveFrom)
    || !strings(row.unsupportedFields)) return null;
  const declaration = parseDeclarationSnapshot(row.declaration);
  if (!declaration || declaration.declarationRef !== `template:${row.templateId}@${row.templateVersion}`) return null;
  const body = row.manualBody === null ? null : manualPlan(row.manualBody);
  if (row.manualBody !== null && (!body || row.unsupportedFields.length > 0
    || body.operationKind !== declaration.operationKind)) return null;
  return { templateId: row.templateId, templateVersion: row.templateVersion, storeId: row.storeId,
    effectiveFrom: row.effectiveFrom, declaration, manualBody: body, unsupportedFields: row.unsupportedFields };
}
export function parseStandardHead(value: unknown): StandardHead | null {
  const row = record(value);
  if (!row || (row.storeId !== null && !isUuid(row.storeId)) || !boundedText(row.operationKind, 100)
    || !instant(row.observedAt) || !['brand', 'store', 'none'].includes(String(row.layer))
    || typeof row.overridden !== 'boolean') return null;
  const head = row.head === null ? null : parseStandardSource(row.head);
  const effective = row.effective === null ? null : parseStandardSource(row.effective);
  if ((row.head !== null && !head) || (row.effective !== null && !effective)
    || (head && (head.storeId !== row.storeId || head.declaration.operationKind !== row.operationKind))
    || (effective && (effective.declaration.operationKind !== row.operationKind
      || (effective.storeId !== null && effective.storeId !== row.storeId)
      || Date.parse(effective.effectiveFrom) > Date.parse(row.observedAt)))
    || row.layer !== (effective ? effective.storeId === null ? 'brand' : 'store' : 'none')
    || (row.overridden && row.layer !== 'store')) return null;
  return { storeId: row.storeId, operationKind: row.operationKind as string, observedAt: row.observedAt,
    layer: row.layer as StandardHead['layer'], overridden: row.overridden, head, effective };
}
function applications(value: unknown): StoreApplication[] | null {
  if (!Array.isArray(value)) return null;
  const parsed: StoreApplication[] = [];
  for (const raw of value) {
    const row = record(raw);
    if (!row || !isUuid(row.storeId) || !['brand', 'store', 'none'].includes(String(row.layer))
      || typeof row.overridden !== 'boolean') return null;
    if (row.layer === 'none') {
      if (row.declarationRef !== null || row.contentSha256 !== null) return null;
    } else if (typeof row.declarationRef !== 'string' || !/^template:[0-9a-f-]{36}@[1-9]\d*$/i.test(row.declarationRef)
      || !hash(row.contentSha256)) return null;
    parsed.push({ storeId: row.storeId, layer: row.layer as StoreApplication['layer'], overridden: row.overridden,
      declarationRef: row.declarationRef as string | null, contentSha256: row.contentSha256 as string | null });
  }
  return new Set(parsed.map((entry) => entry.storeId)).size === parsed.length ? parsed : null;
}
export function parseReview(value: unknown): StandardReview | null {
  const row = record(value);
  if (!row || !isUuid(row.reviewId) || !isUuid(row.draftId) || !integer(row.draftRevision)
    || !hash(row.reviewDigest) || !integer(row.publicationVersion) || !hash(row.contentSha256)
    || !instant(row.effectiveFrom) || !scope(row.applicationScope)
    || (row.applicationScope === 'all_tenant_stores' ? row.storeId !== null : !isUuid(row.storeId))
    || !ids(row.notificationStoreIds) || !['keep', 'switch'].includes(String(row.inFlightPolicy)) || !Array.isArray(row.items)) return null;
  const stores = applications(row.stores);
  const items = row.items.map((raw) => record(raw));
  if (!stores || items.some((entry) => !entry || !boundedText(entry.itemId, 100) || entry.maturity !== 'M0' || entry.canBlock !== false)) return null;
  const impacts = parseSessionImpacts(row.sessionImpacts);
  const replacements = parseReplacements(row.replacements);
  if (!impacts || !replacements || impacts.some((item) => !stores.some((store) => store.storeId === item.storeId))
    || (row.sessionImpactDigest != null && !hash(row.sessionImpactDigest))) return null;
  if (row.inFlightPolicy === 'switch' && (!hash(row.sessionImpactDigest) || !boundedText(row.switchReason, 1000)
    || replacements.length === 0 || !sameIds(replacements.map((item) => item.sessionId), impacts.filter((item) => item.replacementEligible).map((item) => item.sessionId)))) return null;
  if (row.inFlightPolicy === 'keep' && (replacements.length > 0 || row.switchReason != null)) return null;
  return { reviewId: row.reviewId, draftId: row.draftId, draftRevision: row.draftRevision,
    reviewDigest: row.reviewDigest, publicationVersion: row.publicationVersion, contentSha256: row.contentSha256,
    effectiveFrom: row.effectiveFrom, applicationScope: row.applicationScope, storeId: row.storeId as string | null,
    notificationStoreIds: row.notificationStoreIds, inFlightPolicy: row.inFlightPolicy as 'keep' | 'switch', stores,
    ...(row.sessionImpacts === undefined ? {} : { sessionImpacts: impacts, sessionImpactDigest: row.sessionImpactDigest as string | null }),
    ...(row.replacements === undefined ? {} : { replacements }),
    ...(row.switchReason === undefined ? {} : { switchReason: row.switchReason as string | null }),
    items: items.map((entry) => ({ itemId: entry!.itemId as string, maturity: 'M0', canBlock: false })) };
}
export function parsePublication(value: unknown): StandardPublication | null {
  const row = record(value);
  if (!row || !isUuid(row.draftId) || !isUuid(row.reviewId) || !isUuid(row.distributionId) || !isUuid(row.templateId)
    || !integer(row.templateVersion) || !hash(row.contentSha256) || !instant(row.effectiveFrom)
    || !scope(row.applicationScope) || !ids(row.notificationStoreIds) || !['keep', 'switch'].includes(String(row.inFlightPolicy))
    || !Array.isArray(row.cancelledSessionIds) || !row.cancelledSessionIds.every(isUuid)) return null;
  const stores = applications(row.stores);
  const replacements = parseSessionTransitions(row.replacementSessions);
  if (!replacements || !sameIds(row.cancelledSessionIds, replacements.map((item) => item.oldSessionId))
    || (row.inFlightPolicy === 'keep' && replacements.length !== 0)
    || (row.inFlightPolicy === 'switch' && replacements.length === 0)
    || replacements.some((item) => item.newDeclarationRef !== `template:${row.templateId}@${row.templateVersion}`
      || !stores?.some((store) => store.storeId === item.storeId))) return null;
  return stores ? { draftId: row.draftId, reviewId: row.reviewId, distributionId: row.distributionId,
    templateId: row.templateId, templateVersion: row.templateVersion, contentSha256: row.contentSha256,
    effectiveFrom: row.effectiveFrom, applicationScope: row.applicationScope,
    notificationStoreIds: row.notificationStoreIds, inFlightPolicy: row.inFlightPolicy as 'keep' | 'switch', stores,
    cancelledSessionIds: row.cancelledSessionIds,
    ...(row.replacementSessions === undefined ? {} : { replacementSessions: replacements }) } : null;
}
export function draftCreateCommand(value: unknown): CreateDraftCommand | null {
  const row = record(value);
  if (!row || !keys(row, ['draftId', 'storeId', 'expectedBaseVersion', 'body']) || !isUuid(row.draftId)
    || (row.storeId !== null && !isUuid(row.storeId)) || !integer(row.expectedBaseVersion, 0)) return null;
  const body = manualPlan(row.body);
  return body ? { draftId: row.draftId, storeId: row.storeId, expectedBaseVersion: row.expectedBaseVersion, body } : null;
}
export function draftEditCommand(value: unknown): EditDraftCommand | null {
  const row = record(value);
  if (!row || !keys(row, ['expectedRevision', 'body']) || !integer(row.expectedRevision)) return null;
  const body = manualPlan(row.body);
  return body ? { expectedRevision: row.expectedRevision, body } : null;
}
export function reviewCommand(value: unknown): ReviewCommand | null {
  const row = record(value);
  if (!row || !keys(row, ['expectedRevision', 'expectedBodyDigest', 'effectiveFrom', 'notificationStoreIds', 'inFlightPolicy', 'expectedImpactDigest', 'replacements', 'switchReason'])
    || !integer(row.expectedRevision) || !hash(row.expectedBodyDigest) || !instant(row.effectiveFrom)
    || !ids(row.notificationStoreIds) || (row.inFlightPolicy !== undefined && !['keep', 'switch'].includes(String(row.inFlightPolicy)))) return null;
  const replacements = parseReplacements(row.replacements);
  if (!replacements) return null;
  if (row.inFlightPolicy === 'switch') {
    if (!hash(row.expectedImpactDigest) || !boundedText(row.switchReason, 1000) || !replacements.length) return null;
    return { expectedRevision: row.expectedRevision, expectedBodyDigest: row.expectedBodyDigest,
      effectiveFrom: row.effectiveFrom, notificationStoreIds: row.notificationStoreIds, inFlightPolicy: 'switch',
      expectedImpactDigest: row.expectedImpactDigest, replacements, switchReason: row.switchReason as string };
  }
  if (replacements.length || row.switchReason != null || row.expectedImpactDigest != null) return null;
  return { expectedRevision: row.expectedRevision, expectedBodyDigest: row.expectedBodyDigest,
    effectiveFrom: row.effectiveFrom, notificationStoreIds: row.notificationStoreIds, inFlightPolicy: 'keep' };
}

function sameIds(left: string[], right: string[]): boolean {
  return new Set(left).size === left.length && new Set(right).size === right.length
    && JSON.stringify([...left].sort()) === JSON.stringify([...right].sort());
}
function parseSessionImpacts(value: unknown): SessionImpact[] | null {
  if (value === undefined) return [];
  if (!Array.isArray(value) || value.length > 1000) return null;
  const result: SessionImpact[] = [];
  for (const raw of value) {
    const row = record(raw);
    if (!row || !isUuid(row.sessionId) || !isUuid(row.storeId) || !integer(row.sessionVersion)
      || !['scheduled', 'open', 'collecting', 'assessing', 'exception'].includes(String(row.lifecycle))
      || typeof row.businessDate !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(row.businessDate)
      || !instant(row.dueAt) || !hash(row.contentSha256) || typeof row.replacementEligible !== 'boolean'
      || typeof row.declarationRef !== 'string' || !/^template:[0-9a-f-]{36}@[1-9]\d*$/.test(row.declarationRef)) return null;
    result.push({ sessionId: row.sessionId, storeId: row.storeId, sessionVersion: row.sessionVersion,
      lifecycle: row.lifecycle as string, businessDate: row.businessDate, dueAt: row.dueAt,
      declarationRef: row.declarationRef, contentSha256: row.contentSha256, replacementEligible: row.replacementEligible });
  }
  return new Set(result.map((row) => row.sessionId)).size === result.length ? result : null;
}
function parseReplacements(value: unknown): ReplacementCommand[] | null {
  if (value === undefined) return [];
  if (!Array.isArray(value) || value.length > 1000) return null;
  const result: ReplacementCommand[] = [];
  for (const raw of value) {
    const row = record(raw);
    if (!row || !keys(row, ['sessionId', 'dueAt', 'assignments']) || !isUuid(row.sessionId) || !instant(row.dueAt)
      || !Array.isArray(row.assignments) || row.assignments.length < 1 || row.assignments.length > 100) return null;
    const assignments: ReplacementCommand['assignments'] = [];
    for (const rawAssignment of row.assignments) {
      const assignment = record(rawAssignment);
      if (!assignment || !keys(assignment, ['itemId', 'assigneeId']) || !boundedText(assignment.itemId, 100)
        || !boundedText(assignment.assigneeId, 200)) return null;
      assignments.push({ itemId: assignment.itemId as string, assigneeId: assignment.assigneeId as string });
    }
    if (new Set(assignments.map((item) => item.itemId)).size !== assignments.length) return null;
    result.push({ sessionId: row.sessionId, dueAt: row.dueAt, assignments });
  }
  return new Set(result.map((item) => item.sessionId)).size === result.length ? result : null;
}
export function publicationCommand(value: unknown): PublishCommand | null {
  const row = record(value);
  if (!row || !keys(row, ['reviewId', 'expectedDraftRevision', 'expectedReviewDigest', 'expectedBaseVersion'])
    || !isUuid(row.reviewId) || !integer(row.expectedDraftRevision) || !hash(row.expectedReviewDigest)
    || !integer(row.expectedBaseVersion, 0)) return null;
  return { reviewId: row.reviewId, expectedDraftRevision: row.expectedDraftRevision,
    expectedReviewDigest: row.expectedReviewDigest, expectedBaseVersion: row.expectedBaseVersion };
}
export type AuthoringFailure = { status: number; message: string; retryable: boolean };
export function authoringFailure(status: number, payload?: unknown): AuthoringFailure {
  if (status === 409) return { status, retryable: false,
    message: '초안이나 적용 기준이 변경되었습니다. 저장된 최신 초안을 불러와 다시 검토해 주세요.' };
  if (status === 503 && ['headquarters_authoring_not_configured', 'identity_not_configured'].includes(String(record(payload)?.detail))) {
    return { status, retryable: false, message: '본사 기준 작성 연결이 아직 준비되지 않았습니다. 운영 담당자에게 연결 상태를 확인해 주세요.' };
  }
  const copy = failureCopy(classifyFailure(status));
  return { status, message: `${copy.title} ${copy.what}`, retryable: copy.retryable };
}
export async function requestStandard<T>(
  path: string, parse: (value: unknown) => T | null,
  init?: { method?: string; body?: unknown; signal?: AbortSignal },
): Promise<{ ok: true; data: T } | { ok: false; error: AuthoringFailure }> {
  try {
    const response = await fetch(path, { method: init?.method ?? 'GET', cache: 'no-store', signal: init?.signal,
      ...(init?.body === undefined ? {} : { headers: { 'content-type': 'application/json' }, body: JSON.stringify(init.body) }) });
    const payload: unknown = await response.json().catch(() => null);
    if (!response.ok) return { ok: false, error: authoringFailure(response.status, payload) };
    const data = parse(payload);
    return data === null ? { ok: false, error: { status: 502, retryable: true, message: '저장 결과를 확인할 수 없습니다. 같은 요청의 처리 결과를 다시 확인해 주세요.' } } : { ok: true, data };
  } catch {
    return { ok: false, error: authoringFailure(0) };
  }
}
