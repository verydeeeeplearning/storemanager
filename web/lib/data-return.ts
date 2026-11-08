import { boundedText, isUuid } from './bff-input';

export const RETURN_KIND_LABELS = {
  grant_application_sources: '지원사업 원문 수집 이력(원문 파일 제외)',
  store_profile: '매장 정보', staff: '직원 소속 기록', attendance: '근태 기록', sales: '매출 기록',
  sales_file_import_batches: '매출 파일 가져오기 이력(원본 파일 제외)',
  settlement_ledger_entries: '정산서·입금 내역(점주 입력)',
  tax_handoff_recipients: '세무 자료 수신자',
  tax_handoff_originals: '세무 원본과 보관 상태',
  tax_handoff_original_storage_attempts: '세무 원본 보관 시도 이력',
  notification_reminder_attempts: '알림 발송 시도 이력',
  tax_handoff_document_sources: '세무 증빙 원본의 연결 정본',
  tax_handoff_recipient_revocations: '세무 자료 수신자 철회 이력',
  tax_handoff_evidence_policies: '기간별 필요 증빙 기준',
  tax_handoff_evidence_links: '세무 자료의 원본 증빙 연결',
  tax_handoff_evidence_link_changes: '세무 증빙 연결의 철회·복원 이력',
  tax_handoff_packets: '세무 전달 준비본과 원본 묶음',
  tax_handoff_packet_approvals: '세무 전달 준비본 승인',
  tax_handoff_owner_reports: '점주의 세무 자료 전달 기록',
  schedule_participant_objections: '근무표 이견(직원 입력)',
  schedule_objection_responses: '근무표 이견에 대한 점주 답변',
  store_staffing_demand_versions: '시간대별 필요 인원 이력(점주 입력)',
  attendance_manual_entries: '점주가 직접 입력한 근태 기록과 사유',
  inventory: '재고 기록', orders: '발주 기록', forecasts: '예측 기록', campaigns: '캠페인 기록',
  reviews: '리뷰·게시 답변', operations: '점검 기록', operation_evidence: '점검 증빙 기록(파일 제외)',
  pos_connection: 'POS 연결 정보(인증 정보 제외)', runtime_runs: '자동 작업 기록',
  telemetry: '운영 지표', redacted_summaries: '요약 기록',
  knowledge_original: '업로드 문서 원본',
  manager_conversations: '매니저 대화 기록(본인 비공개 대화, 한 매장 전용)',
  manager_intents: '매니저 제안·목표·책임',
  manager_cases: '매니저 업무 사례·메모·질문(본인 비공개 기록 포함)',
  manager_memory: '매니저 기억과 승인 대기 제안',
  agent_workspace: '매니저 작업 문서(매장 프로필·관측·처리 이력)',
} as const;
export type ReturnKind = keyof typeof RETURN_KIND_LABELS;
type Value = Record<string, unknown>;
const record = (v: unknown): Value | null => v !== null && typeof v === 'object' && !Array.isArray(v) ? v as Value : null;
const only = (v: Value, keys: string[]) => Object.keys(v).every((key) => keys.includes(key));
const digest = (v: unknown): v is string => typeof v === 'string' && /^[0-9a-f]{64}$/.test(v);
const instant = (v: unknown): v is string => typeof v === 'string' && /(?:Z|[+-]\d\d:\d\d)$/.test(v) && Number.isFinite(Date.parse(v));
export function offboardingCommand(value: unknown) {
  const v = record(value);
  if (!v || !only(v, ['storeId', 'effectiveAt', 'returnCutoffAt', 'returnKinds', 'authorityRef'])
    || !isUuid(v.storeId) || !instant(v.effectiveAt) || !instant(v.returnCutoffAt)
    || Date.parse(v.returnCutoffAt) > Date.parse(v.effectiveAt) || !boundedText(v.authorityRef, 500)
    || !Array.isArray(v.returnKinds) || !v.returnKinds.length
    || v.returnKinds.some((kind) => typeof kind !== 'string' || !Object.hasOwn(RETURN_KIND_LABELS, kind))
    || new Set(v.returnKinds).size !== v.returnKinds.length) return null;
  return { storeId: v.storeId, effectiveAt: v.effectiveAt, returnCutoffAt: v.returnCutoffAt,
    returnKinds: v.returnKinds as ReturnKind[], authorityRef: v.authorityRef as string };
}
export function preparationCommand(value: unknown) {
  const v = record(value);
  return v && only(v, ['idempotencyKey']) && boundedText(v.idempotencyKey, 200)
    ? { idempotencyKey: v.idempotencyKey as string } : null;
}
export function returnReceiptCommand(value: unknown) {
  const v = record(value);
  return v && only(v, ['artifactRef']) && typeof v.artifactRef === 'string'
    && /^urn:storeos:return:[0-9a-f-]{36}:[0-9a-f]{64}$/.test(v.artifactRef)
    ? { artifactRef: v.artifactRef } : null;
}
export function emptyReturnCommand(value: unknown) { const v = record(value); return v && !Object.keys(v).length ? {} : null; }
export type ReturnRequest = { requestId: string; storeId: string; status: string; effectiveAt: string;
  returnCutoffAt: string; returnScope: string[]; manifestDigest: string; returnArtifactRef: string | null;
  latestArtifact?: ReturnArtifact | null;
  replacedByRequestId?: string | null;
  items: { resourceKind: string; rowCount: number; included: boolean; reason: string }[] };
function parseRequest(value: unknown): ReturnRequest | null {
  const v = record(value);
  if (!v || !isUuid(v.requestId) || !isUuid(v.storeId) || !instant(v.effectiveAt) || !instant(v.returnCutoffAt)
    || !digest(v.manifestDigest) || !['requested', 'approved', 'effective', 'exported', 'purging', 'completed', 'cancelled', 'failed'].includes(String(v.status))
    || !Array.isArray(v.returnScope) || !v.returnScope.every((kind) => typeof kind === 'string')
    || (v.returnArtifactRef !== null && typeof v.returnArtifactRef !== 'string')
    || !Array.isArray(v.items) || v.items.some((item) => !record(item) || typeof item.resourceKind !== 'string'
      || !Number.isSafeInteger(item.rowCount) || item.rowCount < 0 || typeof item.included !== 'boolean' || typeof item.reason !== 'string')) return null;
  if (v.latestArtifact !== undefined && v.latestArtifact !== null && !parseReturnArtifact({ item: v.latestArtifact })) return null;
  if (v.replacedByRequestId !== undefined && v.replacedByRequestId !== null && !isUuid(v.replacedByRequestId)) return null;
  return v as ReturnRequest;
}
export function parseReturnRequest(value: unknown): ReturnRequest | null { return parseRequest(record(value)?.item); }
export function parseReturnRequests(value: unknown): ReturnRequest[] | null {
  const items = record(value)?.items;
  if (!Array.isArray(items)) return null;
  const parsed = items.map(parseRequest);
  return parsed.every((v): v is ReturnRequest => v !== null) ? parsed : null;
}
export type ReturnArtifact = { artifactId: string; artifactRef: string; version: number; contentSha256: string;
  byteCount: number; rowCounts: Record<string, number>; preparedAt: string };
export function parseReturnArtifact(value: unknown): ReturnArtifact | null {
  const v = record(record(value)?.item);
  if (!v || !isUuid(v.artifactId) || !digest(v.contentSha256)
    || v.artifactRef !== `urn:storeos:return:${v.artifactId}:${v.contentSha256}`
    || !Number.isSafeInteger(v.version) || Number(v.version) < 1 || !instant(v.preparedAt)
    || !Number.isSafeInteger(v.byteCount) || Number(v.byteCount) < 1 || Number(v.byteCount) > 16 * 1024 * 1024
    || !record(v.rowCounts) || Object.values(v.rowCounts as Value).some((n) => typeof n !== 'number' || !Number.isSafeInteger(n) || n < 0)) return null;
  return v as ReturnArtifact;
}
