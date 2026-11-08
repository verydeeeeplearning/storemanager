/**
 * 세무 담당자 전달 파일 화면의 순수 규칙 (P71-F027).
 *
 * 백엔드 `/v1/finance/tax-handoff` 응답을 화면이 쓰는 값으로 다시 읽고, 점검 코드를 문장으로
 * 바꾼다. 서버가 보낸 값은 믿지 않고 모양을 확인한다. 읽을 수 없으면 `null`이다.
 * 이 파일은 네트워크와 시계를 쓰지 않는다. 오늘 날짜는 호출자가 넘긴다.
 */

import type { components } from './api/generated';
import { boundedText, isUuid } from './bff-input';

export const TAX_HANDOFF_MAX_DAYS = 62;

export type TaxHandoffTotals = {
  day_count: number;
  days_with_sales: number;
  sales_krw: number;
  observed_amount_krw: number | null;
  direct_ingredient_cost_krw: number;
  variable_cost_krw: number;
  purchase_krw: number;
  purchase_line_count: number;
};

export type TaxHandoffGap = { code: string; detail: string };

export type TaxHandoffRow = {
  business_date: string;
  section: string;
  item: string;
  quantity: number | null;
  amount_krw: number | null;
  compare_amount_krw: number | null;
  basis: string;
  evidence: string;
  memo: string;
};

export type TaxHandoffPreview = {
  store_id: string;
  period_start: string;
  period_end: string;
  file_name: string;
  content_sha256: string;
  byte_size: number;
  row_count: number;
  totals: TaxHandoffTotals;
  gaps: TaxHandoffGap[];
  rows: TaxHandoffRow[];
  rows_truncated: boolean;
  professional_review_done: false;
};

const DATE = /^\d{4}-\d{2}-\d{2}$/;

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}
const str = (value: unknown): value is string => typeof value === 'string';
const int = (value: unknown): value is number => typeof value === 'number' && Number.isInteger(value);
const intOrNull = (value: unknown): value is number | null => value === null || int(value);

function parseTotals(value: unknown): TaxHandoffTotals | null {
  const t = record(value);
  if (
    !t ||
    !int(t.day_count) ||
    !int(t.days_with_sales) ||
    !int(t.sales_krw) ||
    !intOrNull(t.observed_amount_krw) ||
    !int(t.direct_ingredient_cost_krw) ||
    !int(t.variable_cost_krw) ||
    !int(t.purchase_krw) ||
    !int(t.purchase_line_count)
  ) {
    return null;
  }
  return {
    day_count: t.day_count,
    days_with_sales: t.days_with_sales,
    sales_krw: t.sales_krw,
    observed_amount_krw: t.observed_amount_krw,
    direct_ingredient_cost_krw: t.direct_ingredient_cost_krw,
    variable_cost_krw: t.variable_cost_krw,
    purchase_krw: t.purchase_krw,
    purchase_line_count: t.purchase_line_count,
  };
}

function parseRow(value: unknown): TaxHandoffRow | null {
  const r = record(value);
  if (
    !r ||
    !str(r.business_date) ||
    !str(r.section) ||
    !str(r.item) ||
    !intOrNull(r.quantity) ||
    !intOrNull(r.amount_krw) ||
    !intOrNull(r.compare_amount_krw) ||
    !str(r.basis) ||
    !str(r.evidence) ||
    !str(r.memo)
  ) {
    return null;
  }
  return {
    business_date: r.business_date,
    section: r.section,
    item: r.item,
    quantity: r.quantity,
    amount_krw: r.amount_krw,
    compare_amount_krw: r.compare_amount_krw,
    basis: r.basis,
    evidence: r.evidence,
    memo: r.memo,
  };
}

export function parseTaxHandoff(value: unknown): TaxHandoffPreview | null {
  const b = record(value);
  const totals = b ? parseTotals(b.totals) : null;
  if (
    !b ||
    !totals ||
    !str(b.store_id) ||
    !str(b.period_start) ||
    !DATE.test(b.period_start) ||
    !str(b.period_end) ||
    !DATE.test(b.period_end) ||
    !str(b.file_name) ||
    !str(b.content_sha256) ||
    !int(b.byte_size) ||
    !int(b.row_count) ||
    !Array.isArray(b.gaps) ||
    !Array.isArray(b.rows) ||
    typeof b.rows_truncated !== 'boolean' ||
    b.professional_review_done !== false
  ) {
    return null;
  }
  const gaps: TaxHandoffGap[] = [];
  for (const item of b.gaps) {
    const g = record(item);
    if (!g || !str(g.code) || !str(g.detail)) return null;
    gaps.push({ code: g.code, detail: g.detail });
  }
  const rows: TaxHandoffRow[] = [];
  for (const item of b.rows) {
    const row = parseRow(item);
    if (!row) return null;
    rows.push(row);
  }
  return {
    store_id: b.store_id,
    period_start: b.period_start,
    period_end: b.period_end,
    file_name: b.file_name,
    content_sha256: b.content_sha256,
    byte_size: b.byte_size,
    row_count: b.row_count,
    totals,
    gaps,
    rows,
    rows_truncated: b.rows_truncated,
    professional_review_done: false,
  };
}

/** 점검 코드의 앞부분(날짜·품목 앞)을 문장으로 바꾼다. 모르는 코드는 서버 설명을 그대로 쓴다. */
const GAP_LABELS: Record<string, string> = {
  no_sales_day: '매출 기록이 없는 날',
  partial_day: '일부만 계산된 날',
  invalid_sales_rows: '계산에서 제외된 판매 기록이 있는 날',
  menu_not_priced: '원가나 판매가가 없는 메뉴',
  amount_missing_rows: '금액이 없는 판매 기록이 있는 날',
  sales_amount_differs: '기록된 결제 금액과 판매가 기준 매출이 다른 날',
  purchase_cost_missing: '단가가 없는 입고 품목',
  arrival_discrepancy: '입고 불일치로 기록된 건',
  no_purchase_records: '입고 기록이 없는 기간',
  fixed_cost_not_set: '월 고정비가 설정되지 않음',
};

export function describeGap(gap: TaxHandoffGap): string {
  const [prefix, ...rest] = gap.code.split(':');
  const label = GAP_LABELS[prefix];
  if (!label) return gap.detail;
  const target = rest.join(':');
  return target ? `${label}: ${target}` : label;
}

export function formatKrw(value: number | null): string {
  return value === null ? '' : `${value.toLocaleString('ko-KR')}원`;
}

function shiftDays(day: string, days: number): string {
  const [y, m, d] = day.split('-').map(Number);
  return new Date(Date.UTC(y, m - 1, d + days)).toISOString().slice(0, 10);
}

/** 오늘(서울 날짜) 기준 지난달 1일부터 말일까지. 세무 자료는 보통 월 단위로 넘긴다. */
export function previousMonthPeriod(today: string): { start: string; end: string } {
  const [y, m] = today.split('-').map(Number);
  const firstOfThisMonth = new Date(Date.UTC(y, m - 1, 1)).toISOString().slice(0, 10);
  const end = shiftDays(firstOfThisMonth, -1);
  return { start: `${end.slice(0, 8)}01`, end };
}

/** 입력한 기간을 확인한다. 문제가 없으면 빈 배열이다. */
export function periodProblems(start: string, end: string, today: string): string[] {
  if (!DATE.test(start) || !DATE.test(end)) return ['시작일과 종료일을 모두 입력해 주세요.'];
  const problems: string[] = [];
  if (start > end) problems.push('시작일이 종료일보다 늦습니다.');
  else if (shiftDays(start, TAX_HANDOFF_MAX_DAYS - 1) < end) {
    problems.push(`기간은 ${TAX_HANDOFF_MAX_DAYS}일 이하로 지정해 주세요.`);
  }
  if (end > today) problems.push('아직 지나지 않은 날짜는 포함할 수 없습니다.');
  return problems;
}

export function taxHandoffQuery(storeId: string, start: string, end: string): string {
  const query = new URLSearchParams({ store_id: storeId, period_start: start, period_end: end });
  return query.toString();
}

export function taxHandoffFailureMessage(status: number): string {
  if (status === 403) {
    return '이 매장의 세무 전달 파일을 볼 권한이 없습니다. 점주, 본사 관리자, 매장 관리자, 감사 역할만 볼 수 있습니다.';
  }
  if (status === 422) return '기간을 확인해 주세요. 62일 이하이고 오늘 이전이어야 합니다.';
  if (status === 503) return '세무 전달 파일 기능이 아직 연결되지 않았습니다. 잠시 후 다시 시도해 주세요.';
  return '요청을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.';
}

type Schema = components['schemas'];
export type TaxWorkspace = Schema['TaxWorkspaceDTO'];
export type SavedTaxPacket = Schema['TaxSavedPacketDTO'];
export type TaxUpload = Schema['TaxUploadDTO'];
export type TaxOriginal = Schema['TaxOriginalDTO'];
export const TAX_ORIGINAL_MAX_BYTES = 20 * 1024 * 1024;
export const TAX_ORIGINAL_CONTENT_TYPES: Record<string, string> = {
  txt: 'text/plain', md: 'text/markdown', pdf: 'application/pdf', png: 'image/png',
  jpg: 'image/jpeg', jpeg: 'image/jpeg', webp: 'image/webp',
  docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
};
export function taxOriginalContentType(filename: string): string | null {
  const extension = filename.split('.').at(-1)?.toLowerCase() ?? '';
  return Object.hasOwn(TAX_ORIGINAL_CONTENT_TYPES, extension) ? TAX_ORIGINAL_CONTENT_TYPES[extension] : null;
}
export type TaxUploadState = TaxUpload['ingest_status'];
export const TAX_UPLOAD_LABELS: Record<TaxUploadState, string> = {
  pending: '처리 대기', parsing: '문서 읽는 중', analyzing: '내용 확인 중',
  processing: '문서 처리 중', preprocessed: '처리 결과 확인 중',
  processed: '처리 완료', failed: '처리 실패', purge_pending: '파기 대기', purging: '파기 중',
};
const uploadState = (value: unknown): value is TaxUploadState => typeof value === 'string'
  && Object.hasOwn(TAX_UPLOAD_LABELS, value);
const instant = (value: unknown): value is string => str(value)
  && /(?:Z|[+-]\d{2}:\d{2})$/.test(value) && Number.isFinite(Date.parse(value));
const hash = (value: unknown): value is string => str(value) && /^[0-9a-f]{64}$/.test(value);

export function parseTaxOriginal(value: unknown, expected: {
  storeId: string; originalRef?: string; contentHash?: string; size?: number; manifestHash?: string;
}): TaxOriginal | null {
  const v = record(value);
  if (!v || !isUuid(v.original_ref) || v.store_id !== expected.storeId || !isUuid(v.store_id)
    || !boundedText(v.filename, 300) || !str(v.content_type)
    || !Object.values(TAX_ORIGINAL_CONTENT_TYPES).includes(v.content_type)
    || !hash(v.original_sha256) || !hash(v.manifest_sha256)
    || !int(v.byte_size) || v.byte_size < 1 || v.byte_size > TAX_ORIGINAL_MAX_BYTES
    || !instant(v.created_at)
    || (expected.originalRef !== undefined && v.original_ref !== expected.originalRef)
    || (expected.contentHash !== undefined && v.original_sha256 !== expected.contentHash)
    || (expected.size !== undefined && v.byte_size !== expected.size)
    || (expected.manifestHash !== undefined && v.manifest_sha256 !== expected.manifestHash)) return null;
  if (v.storage_state === 'pending' ? v.stored_at !== null
    : v.storage_state !== 'ready' || !instant(v.stored_at)
      || Date.parse(v.stored_at) < Date.parse(v.created_at)) return null;
  return { original_ref: v.original_ref, store_id: v.store_id, filename: v.filename as string,
    content_type: v.content_type, original_sha256: v.original_sha256, byte_size: v.byte_size,
    manifest_sha256: v.manifest_sha256, created_at: v.created_at,
    stored_at: v.stored_at as string | null, storage_state: v.storage_state === 'pending' ? 'pending' : 'ready' };
}
const textList = (value: unknown): value is string[] => Array.isArray(value)
  && value.length <= 10000 && value.every((item) => boundedText(item, 500) !== null)
  && new Set(value).size === value.length;

function recipient(value: unknown): value is Schema['TaxRecipientDTO'] {
  const v = record(value);
  return !!v && isUuid(v.store_id) && isUuid(v.recipient_ref) && !!boundedText(v.display_name, 200)
    && !!boundedText(v.created_by, 500) && instant(v.created_at)
    && (v.revoked_at === null || instant(v.revoked_at));
}
function evidencePolicy(value: unknown): value is Schema['TaxPolicyDTO'] {
  const v = record(value);
  return !!v && isUuid(v.store_id) && isUuid(v.policy_ref) && str(v.period_start) && DATE.test(v.period_start)
    && str(v.period_end) && DATE.test(v.period_end) && textList(v.required_kinds)
    && v.required_kinds.length <= 128 && v.required_kinds.every((kind) => kind.length <= 64)
    && int(v.approval_valid_for_seconds) && v.approval_valid_for_seconds >= 60 && v.approval_valid_for_seconds <= 604800
    && !!boundedText(v.created_by, 500) && instant(v.created_at);
}
function documentChoice(value: unknown): value is Schema['TaxDocumentChoiceDTO'] {
  const v = record(value);
  return !!v && isUuid(v.track_id) && (v.store_id === null || isUuid(v.store_id))
    && !!boundedText(v.document_ref, 500) && !!boundedText(v.title, 300) && instant(v.uploaded_at)
    && hash(v.original_sha256) && hash(v.manifest_sha256);
}
function uploadJob(value: unknown): value is TaxUpload {
  const v = record(value);
  return !!v && isUuid(v.track_id) && (v.store_id === null || isUuid(v.store_id))
    && !!boundedText(v.title, 300) && instant(v.uploaded_at) && uploadState(v.ingest_status);
}

export function parseTaxUploadReceipt(value: unknown, expected: {
  storeId: string; contentHash: string; size: number;
}): { trackId: string; storeId: string; ingestStatus: TaxUploadState } | null {
  const v = record(value);
  return v && isUuid(v.trackId) && v.storeId === expected.storeId && isUuid(v.storeId)
    && !!boundedText(v.docId, 500) && v.contentHash === expected.contentHash && hash(v.contentHash)
    && int(v.size) && v.size > 0 && v.size === expected.size && uploadState(v.ingestStatus)
    ? { trackId: v.trackId, storeId: v.storeId, ingestStatus: v.ingestStatus } : null;
}

export function parseTaxUploadStatus(value: unknown, expected: {
  trackId: string; storeId: string | null;
}): TaxUploadState | null {
  const v = record(value);
  return v && v.trackId === expected.trackId && isUuid(v.trackId)
    && v.storeId === expected.storeId && uploadState(v.ingestStatus) ? v.ingestStatus : null;
}
function evidenceLink(value: unknown): value is Schema['TaxEvidenceLinkDTO'] {
  const v = record(value);
  return !!v && isUuid(v.store_id) && isUuid(v.link_ref) && isUuid(v.track_id)
    && !!boundedText(v.kind_key, 64) && str(v.period_start) && DATE.test(v.period_start)
    && str(v.period_end) && DATE.test(v.period_end) && !!boundedText(v.created_by, 500) && instant(v.created_at)
    && (v.latest_change == null || evidenceChange(v.latest_change)
      && v.latest_change.store_id === v.store_id && v.latest_change.link_ref === v.link_ref
      && Date.parse(v.latest_change.changed_at) >= Date.parse(v.created_at));
}
function evidenceChange(value: unknown): value is Schema['TaxEvidenceLinkChangeDTO'] {
  const v = record(value);
  return !!v && isUuid(v.change_ref) && isUuid(v.store_id) && isUuid(v.link_ref)
    && int(v.version) && v.version > 0 && v.version <= 2147483647 && typeof v.active === 'boolean'
    && !!boundedText(v.reason, 1000) && !!boundedText(v.changed_by, 500) && instant(v.changed_at);
}
function packetApproval(value: unknown): value is Schema['TaxPacketApprovalDTO'] {
  const v = record(value);
  return !!v && isUuid(v.approval_ref) && hash(v.packet_fingerprint) && !!boundedText(v.approver_ref, 500)
    && instant(v.approved_at) && instant(v.expires_at) && Date.parse(v.expires_at) > Date.parse(v.approved_at);
}
function ownerReport(value: unknown): value is Schema['TaxPacketOwnerHandoverDTO'] {
  const v = record(value);
  return !!v && isUuid(v.report_ref) && isUuid(v.packet_ref) && isUuid(v.approval_ref)
    && hash(v.packet_fingerprint) && !!boundedText(v.owner_ref, 500) && instant(v.handed_over_at) && instant(v.reported_at)
    && Date.parse(v.reported_at) >= Date.parse(v.handed_over_at) && v.provider_receipt === false
    && v.recipient_acknowledged === false && v.professional_review_done === false && v.external_effect_count === 0;
}
function savedPacket(value: unknown): value is SavedTaxPacket {
  const v = record(value);
  if (!v || !isUuid(v.store_id) || !isUuid(v.packet_ref) || !isUuid(v.recipient_ref) || !isUuid(v.policy_ref)
    || !str(v.period_start) || !DATE.test(v.period_start) || !str(v.period_end) || !DATE.test(v.period_end)
    || !hash(v.fingerprint) || !hash(v.content_sha256) || !int(v.byte_size) || v.byte_size < 1 || v.byte_size > 16 * 1024 * 1024
    || !instant(v.prepared_at) || !textList(v.required_kinds) || !textList(v.missing_kinds) || !textList(v.source_gaps)
    || v.missing_kinds.some((kind) => !(v.required_kinds as string[]).includes(kind))
    || !(v.evidence_revision == null || hash(v.evidence_revision))
    || ![null, 'recipient_revoked', 'policy_changed', 'source_unavailable', 'evidence_changed'].includes(v.restriction as string | null)) return false;
  if (v.storage_state === 'pending' ? v.stored_at !== null : v.storage_state !== 'ready' || !instant(v.stored_at)) return false;
  if (v.latest_approval !== null && (!packetApproval(v.latest_approval) || v.latest_approval.packet_fingerprint !== v.fingerprint)) return false;
  if (v.latest_owner_report !== null && (!ownerReport(v.latest_owner_report)
    || v.latest_owner_report.packet_ref !== v.packet_ref || v.latest_owner_report.packet_fingerprint !== v.fingerprint)) return false;
  return true;
}
function arrayOf<T>(value: unknown, valid: (value: unknown) => value is T): value is T[] {
  return Array.isArray(value) && value.length <= 10000 && value.every(valid);
}

/** 현재 선택한 범위를 포함해 검사한다. 같은 파일의 기록만 한 카드에서 함께 표시한다. */
export function parseTaxWorkspace(value: unknown, scope: { storeId: string; start: string; end: string }): TaxWorkspace | null {
  const v = record(value);
  const uploads = !v || v.uploads === undefined ? [] : v.uploads;
  const originals = !v || v.originals === undefined ? [] : v.originals;
  if (!v || v.store_id !== scope.storeId || v.period_start !== scope.start || v.period_end !== scope.end
    || !isUuid(v.store_id) || !instant(v.observed_at) || !arrayOf(v.recipients, recipient)
    || !(v.policy === null || evidencePolicy(v.policy)) || !arrayOf(v.documents, documentChoice)
    || !arrayOf(v.links, evidenceLink) || !arrayOf(v.packets, savedPacket) || !arrayOf(uploads, uploadJob)
    || !arrayOf(originals, (item): item is TaxOriginal => parseTaxOriginal(item, scope) !== null)
    || !(v.evidence_revision == null || hash(v.evidence_revision))) return null;
  if (v.recipients.some((item) => item.store_id !== scope.storeId)
    || v.documents.some((item) => item.store_id !== null && item.store_id !== scope.storeId)
    || uploads.some((item) => item.store_id !== null && item.store_id !== scope.storeId)
    || new Set(uploads.map((item) => item.track_id)).size !== uploads.length
    || new Set(originals.map((item) => item.original_ref)).size !== originals.length
    || originals.some((item) => (v.documents as TaxWorkspace['documents']).some((doc) =>
      doc.track_id === item.original_ref && (item.storage_state !== 'ready'
        || doc.original_sha256 !== item.original_sha256 || doc.manifest_sha256 !== item.manifest_sha256)))
    || uploads.some((item) => item.ingest_status !== 'processed'
      && (v.documents as TaxWorkspace['documents']).some((doc) => doc.track_id === item.track_id))
    || [...v.links, ...v.packets, ...(v.policy ? [v.policy] : [])].some((item) => item.store_id !== scope.storeId
      || item.period_start !== scope.start || item.period_end !== scope.end)
    || v.packets.some((item) => !(v.recipients as TaxWorkspace['recipients']).some((r) => r.recipient_ref === item.recipient_ref)
      || item.restriction === null && (item.evidence_revision != null && item.evidence_revision !== v.evidence_revision
        || item.evidence_revision == null && (v.links as TaxWorkspace['links']).some((link) => link.latest_change != null)))) return null;
  return { store_id: v.store_id, period_start: scope.start, period_end: scope.end, observed_at: v.observed_at,
    recipients: v.recipients, policy: v.policy, documents: v.documents, links: v.links, packets: v.packets, uploads,
    originals: originals.map((item) => parseTaxOriginal(item, scope)!),
    ...(v.evidence_revision !== undefined ? { evidence_revision: v.evidence_revision } : {}) };
}

export function taxPacketFailureMessage(status: number): string {
  if (status === 401) return '로그인 상태를 다시 확인해 주세요.';
  if (status === 403) return '이 매장의 세무 자료를 처리할 권한과 이용 상태를 확인해 주세요.';
  if (status === 409) return '현재 자료나 승인 조건이 맞지 않습니다. 저장한 기록을 다시 불러와 확인해 주세요.';
  if (status === 422) return '입력한 내용과 자료의 양을 확인해 주세요.';
  if (status === 429) return '자료 생성 속도 한도를 넘었습니다. 잠시 후 같은 자료로 다시 시도해 주세요.';
  if (status === 503) return '지금 파일 준비를 확인할 수 없습니다. 저장한 기록에서 준비 상태를 확인해 주세요.';
  return '처리 결과를 확인하지 못했습니다. 저장한 기록을 불러온 뒤 같은 자료로 다시 시도해 주세요.';
}
