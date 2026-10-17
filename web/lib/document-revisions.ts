import { boundedText, isUuid } from './bff-input';

type ObjectValue = Record<string, unknown>;
const record = (value: unknown): ObjectValue | null => value !== null && typeof value === 'object' && !Array.isArray(value) ? value as ObjectValue : null;
const only = (value: ObjectValue, fields: readonly string[]) => Object.keys(value).every((key) => fields.includes(key));
const digest = (value: unknown): value is string => typeof value === 'string' && /^[0-9a-f]{64}$/.test(value);
const page = (value: unknown): value is number => typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 && value < 10000;

export function sourceCommand(value: unknown) {
  const v = record(value);
  if (!v || !only(v, ['templateId', 'templateVersion', 'itemId', 'trackId', 'pageIndex', 'manifestDigest'])
    || !isUuid(v.templateId) || !page(v.templateVersion) || v.templateVersion < 1
    || !boundedText(v.itemId, 100) || !isUuid(v.trackId) || !page(v.pageIndex) || !digest(v.manifestDigest)) return null;
  return { templateId: v.templateId, templateVersion: v.templateVersion, itemId: v.itemId as string,
    trackId: v.trackId, pageIndex: v.pageIndex, manifestDigest: v.manifestDigest };
}
export function revisionCommand(value: unknown) {
  const v = record(value);
  if (!v || !only(v, ['revisionId', 'oldTrackId', 'newTrackId', 'oldDigest', 'newDigest', 'pageMapping'])
    || !isUuid(v.revisionId) || !isUuid(v.oldTrackId) || !isUuid(v.newTrackId)
    || !digest(v.oldDigest) || !digest(v.newDigest) || !Array.isArray(v.pageMapping)
    || !v.pageMapping.length || v.pageMapping.length > 10000
    || v.pageMapping.some((pair) => !Array.isArray(pair) || pair.length !== 2 || !pair.every(page))
    || new Set(v.pageMapping.map((pair) => pair[0])).size !== v.pageMapping.length) return null;
  return { revisionId: v.revisionId, oldTrackId: v.oldTrackId, newTrackId: v.newTrackId,
    oldDigest: v.oldDigest, newDigest: v.newDigest, pageMapping: v.pageMapping as [number, number][] };
}
export function decisionCommand(value: unknown) {
  const v = record(value);
  if (!v || !only(v, ['decisionId', 'decision', 'reason', 'publicationDraftId'])
    || !isUuid(v.decisionId) || !['keep', 'replace'].includes(String(v.decision))
    || !boundedText(v.reason, 2000)
    || (v.decision === 'replace' ? !isUuid(v.publicationDraftId) : v.publicationDraftId != null)) return null;
  return { decisionId: v.decisionId, decision: v.decision as 'keep' | 'replace', reason: v.reason as string,
    publicationDraftId: v.publicationDraftId as string | null ?? null };
}
export function documentUploadCommand(value: unknown) {
  const v = record(value);
  if (!v || !only(v, ['storeId', 'filename', 'contentType', 'contentBase64', 'uploaderContext'])
    || (v.storeId !== null && !isUuid(v.storeId)) || !boundedText(v.filename, 300)
    || !['text/plain', 'text/markdown', 'application/pdf'].includes(String(v.contentType))
    || typeof v.contentBase64 !== 'string' || !v.contentBase64.length || v.contentBase64.length > 14 * 1024 * 1024
    || !/^[A-Za-z0-9+/]*={0,2}$/.test(v.contentBase64) || !boundedText(v.uploaderContext, 2000)) return null;
  return { storeId: v.storeId, filename: v.filename, contentType: v.contentType,
    contentBase64: v.contentBase64, uploaderContext: v.uploaderContext };
}

export type DocumentSummary = { trackId: string; docId: string; storeId: string | null; contentType: string;
  manifestDigest: string; pageCount: number; title: string; uploadedAt: string };
export function parseDocuments(value: unknown): DocumentSummary[] | null {
  if (!Array.isArray(value) || value.some((v) => !record(v) || !isUuid(v.trackId) || typeof v.docId !== 'string'
    || (v.storeId !== null && !isUuid(v.storeId)) || !digest(v.manifestDigest)
    || !Number.isSafeInteger(v.pageCount) || v.pageCount < 1 || typeof v.title !== 'string'
    || typeof v.contentType !== 'string' || !Number.isFinite(Date.parse(v.uploadedAt)))) return null;
  return value as DocumentSummary[];
}
export type DocumentDetail = { trackId: string; docId: string; manifestDigest: string;
  manifest: { canonicalization: string; pages: { index: number; text: string; digest: string }[] } };
export function parseDocument(value: unknown): DocumentDetail | null {
  const v = record(value); const manifest = record(v?.manifest);
  if (!v || !isUuid(v.trackId) || typeof v.docId !== 'string' || !digest(v.manifestDigest)
    || !manifest || manifest.canonicalization !== 'text-pages-nfc-lf-v1' || !Array.isArray(manifest.pages)
    || !manifest.pages.length || manifest.pages.length > 10000
    || manifest.pages.some((p, index) => !record(p) || p.index !== index || typeof p.text !== 'string' || !digest(p.digest))) return null;
  return v as DocumentDetail;
}
export type DocumentReview = { reviewId: string; itemLabel?: string; state: 'pending' | 'accepted' | 'rejected';
  templateId: string; templateVersion: number; itemId: string; operationKind: string; storeId: string | null;
  oldTrackId: string; newTrackId: string; oldPageIndex: number; newPageIndex: number;
  oldDigest: string; newDigest: string; oldText: string; newText: string;
  /** 이전·개정 문서 중 하나가 삭제되면 본문이 비고 true가 된다. 이 검토는 판단할 수 없다. */
  sourceDeleted?: boolean;
  decision: null | { decisionId: string; action: 'keep' | 'replace'; reason: string;
    decidedBy: string; decidedAt: string; publicationDraftId: string | null } };
export function parseDocumentReview(value: unknown): DocumentReview | null {
  const v = record(value);
  if (!v || !isUuid(v.reviewId) || !isUuid(v.templateId) || !isUuid(v.oldTrackId) || !isUuid(v.newTrackId)
    || (v.itemLabel !== undefined && typeof v.itemLabel !== 'string')
    || !Number.isSafeInteger(v.templateVersion) || Number(v.templateVersion) < 1
    || !boundedText(v.itemId, 100) || !boundedText(v.operationKind, 100)
    || (v.storeId !== null && !isUuid(v.storeId)) || !page(v.oldPageIndex) || !page(v.newPageIndex)
    || !digest(v.oldDigest) || !digest(v.newDigest) || typeof v.oldText !== 'string' || typeof v.newText !== 'string'
    || (v.sourceDeleted !== undefined && typeof v.sourceDeleted !== 'boolean')
    || !['pending', 'accepted', 'rejected'].includes(String(v.state))) return null;
  const d = record(v.decision);
  if (v.state === 'pending' ? v.decision !== null : !d || !isUuid(d.decisionId)
    || d.action !== (v.state === 'accepted' ? 'replace' : 'keep') || !boundedText(d.reason, 2000)
    || typeof d.decidedBy !== 'string' || typeof d.decidedAt !== 'string' || !Number.isFinite(Date.parse(d.decidedAt))
    || (d.action === 'replace' ? !isUuid(d.publicationDraftId) : d.publicationDraftId !== null)) return null;
  return v as DocumentReview;
}
export function parseDocumentReviews(value: unknown): DocumentReview[] | null {
  if (!Array.isArray(value)) return null;
  const result = value.map(parseDocumentReview);
  return result.every((item): item is DocumentReview => item !== null) ? result : null;
}
export type RevisionRequest = { revisionId: string; state: 'pending' | 'processed' | 'failed'; openedReviewIds: string[]; error: string | null };
export function parseRevisionRequest(value: unknown): RevisionRequest | null {
  const v = record(value);
  return v && isUuid(v.revisionId) && ['pending', 'processed', 'failed'].includes(String(v.state))
    && Array.isArray(v.openedReviewIds) && v.openedReviewIds.every(isUuid)
    && (v.error === null || typeof v.error === 'string') ? v as RevisionRequest : null;
}
export function parseRevisionRequests(value: unknown): RevisionRequest[] | null {
  if (!Array.isArray(value)) return null;
  const result = value.map(parseRevisionRequest);
  return result.every((item): item is RevisionRequest => item !== null) ? result : null;
}
export type WithdrawnSource = { templateId: string; templateVersion: number; itemId: string;
  itemLabel: string; operationKind: string; storeId: string | null; docId: string; trackId: string;
  pageIndex: number; manifestDigest: string; excerptHash: string; reason: 'source_deleted';
  withdrawnAt: string; stillGrounded: boolean };
export function parseWithdrawnSources(value: unknown): WithdrawnSource[] | null {
  if (!Array.isArray(value) || value.length > 100) return null;
  if (value.some((raw) => {
    const v = record(raw);
    return !v || !isUuid(v.templateId) || !page(v.templateVersion) || v.templateVersion < 1
      || !boundedText(v.itemId, 100) || !boundedText(v.itemLabel, 2000)
      || !boundedText(v.operationKind, 100) || (v.storeId !== null && !isUuid(v.storeId))
      || !boundedText(v.docId, 1000) || !isUuid(v.trackId) || !page(v.pageIndex)
      || !digest(v.manifestDigest) || !digest(v.excerptHash) || v.reason !== 'source_deleted'
      || typeof v.withdrawnAt !== 'string' || !Number.isFinite(Date.parse(v.withdrawnAt))
      || typeof v.stillGrounded !== 'boolean';
  })) return null;
  return value as WithdrawnSource[];
}
export type Successor = { draftId: string; templateId: string; templateVersion: number };
export function parseSuccessor(value: unknown): { publication: Successor | null } | null {
  if (value === null) return { publication: null };
  const v = record(value);
  return v && isUuid(v.draftId) && isUuid(v.templateId) && Number.isSafeInteger(v.templateVersion)
    && Number(v.templateVersion) > 1 ? { publication: v as Successor } : null;
}
