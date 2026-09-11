import { classifyFailure, failureCopy } from '@/lib/error-surface';
import type { EvidenceRule } from '@/lib/operation-standards';
import type { StoreOption } from '@/lib/staff-store';

// DTO source: HQ-02 contracts/declaration_inbox.py. Authority stays on the server.
export type DistributionHeader = {
  distributionId: string; templateId: string; templateVersion: number; contentSha256: string;
  operationKind: string; applicationScope: 'all_tenant_stores' | 'store'; declarationStoreId: string | null;
  effectiveFrom: string; distributedAt: string; distributedBy: string; effectivity: 'scheduled' | 'effective';
  acknowledgementScope: 'distribution_receipt';
};
export type DistributionSummary = DistributionHeader & {
  recipientStoreCount: number; confirmedStoreCount: number; unconfirmedStoreCount: number; legacyUnattributedCount: number;
};
export type DistributionAck = {
  receiptId: string; distributionId: string; storeId: string; actorId: string;
  actorRole: 'owner' | 'hq_admin' | 'store_manager' | 'staff'; membershipId: string;
  membershipStoreId: string | null; confirmedAt: string; contentSha256: string; scope: 'distribution_receipt';
};
export type DistributionTarget = {
  storeId: string; receiptState: 'unconfirmed' | 'confirmed' | 'legacy_unattributed';
  firstConfirmation: DistributionAck | null; myConfirmation: DistributionAck | null;
  confirmationCount: number; legacyReachedAt: string | null; canAcknowledge: boolean;
};
export type DeclarationItem = {
  itemId: string; label: string; requiredRole: string; dueOffsetMinutes: number;
  severityOnMiss: 'info' | 'warning' | 'critical'; evidenceRule: EvidenceRule;
  privacyClass: 'public' | 'internal' | 'personal' | 'restricted'; dependsOn: string[];
  standardText: string | null; provisional: boolean; defaultSource: string | null;
};
export type DeclarationSnapshot = {
  declarationRef: string; contentSha256: string; operationKind: string; timezone: string; calendarRule: string;
  items: DeclarationItem[]; recurrence: 'daily' | 'weekly' | 'monthly' | 'quarterly' | 'yearly' | 'cron' | null;
  recurrenceExpr: string | null; triggerKind: 'schedule' | 'deadline' | 'manual' | 'event'; anchor: 'forward' | 'backward';
  leadDays: number[]; gates: { gateId: string; condition: string; onViolation: 'warn' | 'block' }[];
};
export type DistributionPage = { items: DistributionSummary[]; nextCursor: string | null; observedAt: string };
export type DistributionInboxPage = {
  storeId: string; items: { distribution: DistributionHeader; receipt: DistributionTarget }[];
  nextCursor: string | null; observedAt: string;
};
export type DistributionDetail = {
  distribution: DistributionHeader; targets: DistributionTarget[]; observedAt: string; declaration: DeclarationSnapshot;
};
export type AcknowledgeCommand = { storeId: string; expectedContentSha256: string };

// Matches Python UUID/PostgreSQL UUID, including existing non-RFC-variant IDs.
// This remains a complete 8-4-4-4-12 hex shape; hyphens alone are never accepted.
export function isDistributionId(value: unknown): value is string {
  return typeof value === 'string' && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value);
}
const isUuid = isDistributionId;

function row(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : null;
}
const text = (value: unknown): value is string => typeof value === 'string' && value.trim().length > 0;
const hash = (value: unknown): value is string => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);
const integer = (value: unknown): value is number => Number.isSafeInteger(value) && Number(value) >= 0;
const instant = (value: unknown): value is string => typeof value === 'string' && /(?:Z|[+-]\d{2}:\d{2})$/.test(value) && Number.isFinite(Date.parse(value));
const nullableText = (value: unknown) => value === null || text(value);
const nullableId = (value: unknown) => value === null || isUuid(value);
const omittedAsNull = (value: unknown) => value === undefined ? null : value;
const member = (value: unknown, values: readonly string[]) => typeof value === 'string' && values.includes(value);
const unique = (values: readonly string[]) => new Set(values).size === values.length;
export const canReadDistributions = (role: string) => ['owner', 'hq_admin', 'store_manager', 'staff', 'auditor'].includes(role);
export const canReadDistributionOverview = (role: string) => ['owner', 'hq_admin', 'auditor'].includes(role);
export const canConfirmDistribution = (role: string) => ['owner', 'hq_admin', 'store_manager', 'staff'].includes(role);
export function distributionLocation(query: Record<string, string | string[] | undefined>): { distributionId: string | null; storeId: string | undefined } | null {
  if (Object.keys(query).some((key) => !['distribution', 'storeId'].includes(key))) return null;
  if ((query.distribution !== undefined && !isUuid(query.distribution)) || (query.storeId !== undefined && !isUuid(query.storeId))) return null;
  return { distributionId: typeof query.distribution === 'string' ? query.distribution.toLowerCase() : null,
    storeId: typeof query.storeId === 'string' ? query.storeId.toLowerCase() : undefined };
}
export function parseDistributionStores(value: unknown): { items: StoreOption[]; preferred: string | null } | null {
  const data = row(value);
  if (!data || !Array.isArray(data.items)) return null;
  const items: StoreOption[] = [];
  for (const value of data.items) {
    const store = row(value);
    if (!store || !isDistributionId(store.id)) return null;
    items.push({ id: store.id.toLowerCase(), name: text(store.name) ? store.name : '이름 없는 매장' });
  }
  if (!unique(items.map((store) => store.id))) return null;
  const preferred = typeof data.default_store_id === 'string' ? data.default_store_id.toLowerCase() : null;
  return { items, preferred: items.some((store) => store.id === preferred) ? preferred : items[0]?.id ?? null };
}

export function acknowledgeCommand(value: unknown): AcknowledgeCommand | null {
  const data = row(value);
  return data && Object.keys(data).length === 2 && isUuid(data.storeId) && hash(data.expectedContentSha256)
    ? { storeId: data.storeId.toLowerCase(), expectedContentSha256: data.expectedContentSha256 } : null;
}
export function parseDistributionHeader(value: unknown): DistributionHeader | null {
  const data = row(value);
  const declarationStoreId = omittedAsNull(data?.declarationStoreId);
  if (!data || !isUuid(data.distributionId) || !isUuid(data.templateId) || !integer(data.templateVersion) || data.templateVersion < 1
    || !hash(data.contentSha256) || !text(data.operationKind) || !nullableId(declarationStoreId)
    || !member(data.applicationScope, ['all_tenant_stores', 'store']) || !instant(data.effectiveFrom) || !instant(data.distributedAt)
    || !text(data.distributedBy) || !member(data.effectivity, ['scheduled', 'effective']) || data.acknowledgementScope !== 'distribution_receipt'
    || ((data.applicationScope === 'store') !== (declarationStoreId !== null))) return null;
  return { ...data, distributionId: data.distributionId.toLowerCase(), templateId: data.templateId.toLowerCase(),
    declarationStoreId: typeof declarationStoreId === 'string' ? declarationStoreId.toLowerCase() : null } as DistributionHeader;
}
export function parseDistributionAck(value: unknown): DistributionAck | null {
  const data = row(value);
  const membershipStoreId = omittedAsNull(data?.membershipStoreId);
  if (!data || !isUuid(data.receiptId) || !isUuid(data.distributionId) || !isUuid(data.storeId) || !text(data.actorId)
    || !member(data.actorRole, ['owner', 'hq_admin', 'store_manager', 'staff']) || !isUuid(data.membershipId)
    || !nullableId(membershipStoreId) || !instant(data.confirmedAt) || !hash(data.contentSha256) || data.scope !== 'distribution_receipt') return null;
  return { ...data, receiptId: data.receiptId.toLowerCase(), distributionId: data.distributionId.toLowerCase(), storeId: data.storeId.toLowerCase(),
    membershipId: data.membershipId.toLowerCase(), membershipStoreId: typeof membershipStoreId === 'string' ? membershipStoreId.toLowerCase() : null } as DistributionAck;
}
function target(value: unknown, header: DistributionHeader): DistributionTarget | null {
  const data = row(value);
  if (!data || !isUuid(data.storeId) || !member(data.receiptState, ['unconfirmed', 'confirmed', 'legacy_unattributed'])
    || !integer(data.confirmationCount) || typeof data.canAcknowledge !== 'boolean'
    || (data.legacyReachedAt !== null && !instant(data.legacyReachedAt))) return null;
  const storeId = data.storeId.toLowerCase();
  const confirmations: { firstConfirmation: DistributionAck | null; myConfirmation: DistributionAck | null } = { firstConfirmation: null, myConfirmation: null };
  for (const key of ['firstConfirmation', 'myConfirmation'] as const) {
    if (data[key] === null) continue;
    const receipt = parseDistributionAck(data[key]);
    if (!receipt || receipt.storeId !== storeId || receipt.distributionId !== header.distributionId || receipt.contentSha256 !== header.contentSha256) return null;
    confirmations[key] = receipt;
  }
  if (data.receiptState === 'confirmed' && (data.confirmationCount === 0 || data.firstConfirmation === null)) return null;
  if (data.receiptState !== 'confirmed' && (data.confirmationCount !== 0 || data.firstConfirmation !== null || data.myConfirmation !== null)) return null;
  if (data.receiptState === 'legacy_unattributed' && data.legacyReachedAt === null) return null;
  if (data.receiptState === 'unconfirmed' && data.legacyReachedAt !== null) return null;
  return { ...data, storeId, ...confirmations } as DistributionTarget;
}
function pageEnvelope(data: Record<string, unknown> | null): data is Record<string, unknown> & { items: unknown[]; observedAt: string } {
  return !!data && Array.isArray(data.items) && nullableText(omittedAsNull(data.nextCursor)) && instant(data.observedAt);
}
export function parseDistributionPage(value: unknown): DistributionPage | null {
  const data = row(value);
  if (!pageEnvelope(data)) return null;
  const items: DistributionSummary[] = [];
  for (const raw of data.items) {
    const header = parseDistributionHeader(raw); const entry = row(raw);
    if (!header || !entry || !['recipientStoreCount', 'confirmedStoreCount', 'unconfirmedStoreCount', 'legacyUnattributedCount'].every((key) => integer(entry[key]))) return null;
    if (Number(entry.confirmedStoreCount) + Number(entry.unconfirmedStoreCount) !== entry.recipientStoreCount
      || Number(entry.legacyUnattributedCount) > Number(entry.unconfirmedStoreCount)) return null;
    items.push({ ...header, recipientStoreCount: entry.recipientStoreCount as number, confirmedStoreCount: entry.confirmedStoreCount as number,
      unconfirmedStoreCount: entry.unconfirmedStoreCount as number, legacyUnattributedCount: entry.legacyUnattributedCount as number });
  }
  return unique(items.map((item) => item.distributionId)) ? { items, nextCursor: omittedAsNull(data.nextCursor) as string | null, observedAt: data.observedAt } : null;
}
export function parseDistributionInbox(value: unknown): DistributionInboxPage | null {
  const data = row(value);
  if (!pageEnvelope(data) || !isUuid(data.storeId)) return null;
  const storeId = data.storeId.toLowerCase();
  const items: DistributionInboxPage['items'] = [];
  for (const raw of data.items) {
    const entry = row(raw); const distribution = parseDistributionHeader(entry?.distribution);
    const receipt = distribution ? target(entry?.receipt, distribution) : null;
    if (!distribution || !receipt || receipt.storeId !== storeId) return null;
    items.push({ distribution, receipt });
  }
  return unique(items.map((item) => item.distribution.distributionId)) ? { storeId, items, nextCursor: omittedAsNull(data.nextCursor) as string | null, observedAt: data.observedAt } : null;
}
export function parseDeclarationSnapshot(value: unknown): DeclarationSnapshot | null {
  const data = row(value);
  const recurrence = omittedAsNull(data?.recurrence);
  const recurrenceExpr = omittedAsNull(data?.recurrenceExpr);
  if (!data || !text(data.declarationRef) || !hash(data.contentSha256) || !text(data.operationKind) || !text(data.timezone)
    || !text(data.calendarRule) || !Array.isArray(data.items) || !nullableText(recurrenceExpr)
    || (recurrence !== null && !member(recurrence, ['daily', 'weekly', 'monthly', 'quarterly', 'yearly', 'cron']))
    || !member(data.triggerKind, ['schedule', 'deadline', 'manual', 'event']) || !member(data.anchor, ['forward', 'backward'])
    || !Array.isArray(data.leadDays) || !data.leadDays.every(integer) || !Array.isArray(data.gates)) return null;
  const items: DeclarationItem[] = [];
  for (const raw of data.items) {
    const item = row(raw); const evidence = row(item?.evidenceRule);
    const standardText = omittedAsNull(item?.standardText);
    const defaultSource = omittedAsNull(item?.defaultSource);
    if (!item || !text(item.itemId) || !text(item.label) || !text(item.requiredRole) || !Number.isSafeInteger(item.dueOffsetMinutes)
      || !member(item.severityOnMiss, ['info', 'warning', 'critical']) || !member(item.privacyClass, ['public', 'internal', 'personal', 'restricted'])
      || !Array.isArray(item.dependsOn) || !item.dependsOn.every(text) || !nullableText(standardText)
      || typeof item.provisional !== 'boolean' || !nullableText(defaultSource) || !evidence || !Array.isArray(evidence.allowedKinds)
      || !evidence.allowedKinds.every((kind) => member(kind, ['photo', 'check', 'text', 'acknowledgment']))
      || !integer(evidence.minimumCount) || typeof evidence.acknowledgmentRequired !== 'boolean') return null;
    items.push({ ...item, standardText, defaultSource } as DeclarationItem);
  }
  for (const raw of data.gates) {
    const gate = row(raw);
    if (!gate || !text(gate.gateId) || !text(gate.condition) || !member(gate.onViolation, ['warn', 'block'])) return null;
  }
  return { ...data, items, recurrence: recurrence as DeclarationSnapshot['recurrence'], recurrenceExpr: recurrenceExpr as string | null } as DeclarationSnapshot;
}
export function parseDistributionDetail(value: unknown): DistributionDetail | null {
  const data = row(value); const header = parseDistributionHeader(data?.distribution); const body = parseDeclarationSnapshot(data?.declaration);
  if (!data || !header || !body || !Array.isArray(data.targets) || !instant(data.observedAt)
    || body.contentSha256 !== header.contentSha256 || body.operationKind !== header.operationKind) return null;
  const targets = data.targets.map((entry) => target(entry, header));
  if (targets.some((entry) => entry === null) || !unique(targets.map((entry) => entry!.storeId))) return null;
  return { distribution: header, declaration: body, targets: targets as DistributionTarget[], observedAt: data.observedAt };
}
export type DistributionFailure = { status: number; message: string; retryable: boolean };
export function distributionFailure(status: number, payload?: unknown): DistributionFailure {
  if (status === 409) return { status, retryable: false, message: '수신 확인 대상이 변경되었습니다. 최신 배포 내용을 다시 열어 확인해 주세요.' };
  if (status === 503 && ['declaration_inbox_not_configured', 'identity_not_configured'].includes(String(row(payload)?.detail))) {
    return { status, retryable: false, message: '기준 수신함 연결이 아직 준비되지 않았습니다. 운영 담당자에게 연결 상태를 확인해 주세요.' };
  }
  const copy = failureCopy(classifyFailure(status));
  return { status, retryable: copy.retryable, message: `${copy.title} ${copy.what}` };
}
export type DistributionResult<T> = { ok: true; data: T } | { ok: false; failure: DistributionFailure };
export async function distributionRequest<T>(path: string, parse: (value: unknown) => T | null, init: RequestInit = {}): Promise<DistributionResult<T>> {
  try {
    const response = await fetch(`/api/operation-distributions${path}`, { cache: 'no-store', ...init });
    const payload: unknown = await response.json().catch(() => null);
    if (!response.ok) return { ok: false, failure: distributionFailure(response.status, payload) };
    const data = parse(payload);
    return data === null ? { ok: false, failure: { status: 502, retryable: true, message: '배포 응답을 확인하지 못했습니다. 수신 상태를 다시 조회해 주세요.' } } : { ok: true, data };
  } catch { return { ok: false, failure: distributionFailure(502) }; }
}
export function receiptLabel(receipt: DistributionTarget): string {
  if (receipt.myConfirmation) return '내 수신 확인 기록 있음';
  if (receipt.receiptState === 'confirmed') return '다른 구성원의 수신 확인 기록 있음';
  if (receipt.receiptState === 'legacy_unattributed') return '과거 도달 시각만 있음 · 확인자 미상';
  return '수신 확인 기록 없음';
}
export function deliveryLabel(summary: DistributionSummary): string {
  if (summary.recipientStoreCount === 0) return '통지 대상 없음';
  if (summary.confirmedStoreCount === 0) return '모든 대상 매장 수신 미확인';
  if (summary.unconfirmedStoreCount > 0) return '일부 매장만 수신 확인';
  return '대상 매장별 수신 확인 기록 있음';
}
