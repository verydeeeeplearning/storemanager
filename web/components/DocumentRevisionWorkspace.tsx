'use client';

import Link from 'next/link';
import { useCallback, useEffect, useRef, useState } from 'react';
import { isUuid } from '@/lib/bff-input';
import { displayDateTime } from '@/lib/display-date';
import { parseDocument, parseDocumentReviews, parseDocuments, parseRevisionRequest, parseRevisionRequests,
  parseSuccessor, parseWithdrawnSources, type DocumentDetail, type DocumentReview, type DocumentSummary, type RevisionRequest, type WithdrawnSource } from '@/lib/document-revisions';
import { parseDraft, parseStandardHead, parseStandardSource, requestStandard, type StandardSource } from '@/lib/operation-standards';
import styles from './OperationStandardsAuthor.module.css';

const API = '/api/standard-revisions';
type Store = { id: string; name: string };
const sourceReceipt = (value: unknown) => {
  const v = value as { maturityPromoted?: unknown } | null;
  return v?.maturityPromoted === false ? true : null;
};
async function read<T>(path: string, parse: (value: unknown) => T | null, body?: unknown, signal?: AbortSignal) {
  const result = await requestStandard(path, parse, { ...(body === undefined ? {} : { method: 'POST', body }), signal });
  if (!result.ok) throw new Error(result.error.status === 409
    ? '문서나 기준이 바뀌었습니다. 목록을 새로 불러와 다시 검토해 주세요.' : result.error.message);
  return result.data;
}
const label = (doc: DocumentSummary) => `${doc.title} · ${displayDateTime(doc.uploadedAt, { year: 'always' }) ?? ''}`;
async function loadWorkspace(signal?: AbortSignal) {
  const [documents, reviews, requests, withdrawals] = await Promise.all([
    read(`${API}/documents`, parseDocuments, undefined, signal),
    read(`${API}/reviews`, parseDocumentReviews, undefined, signal),
    read(`${API}/requests`, parseRevisionRequests, undefined, signal),
    read(`${API}/withdrawn-sources`, parseWithdrawnSources, undefined, signal),
  ]);
  return { documents, reviews, requests, withdrawals };
}

function DocumentReviewCard({ review, refresh }: { review: DocumentReview; refresh: () => Promise<void> }) {
  const [reason, setReason] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [draftLink, setDraftLink] = useState<string | null>(null);
  const ids = useRef({ decision: crypto.randomUUID(), draft: crypto.randomUUID() });
  async function act(action: () => Promise<void>) {
    setBusy(true); setError('');
    try { await action(); } catch (error) { setError(error instanceof Error ? error.message : '처리 결과를 확인해 주세요.'); }
    finally { setBusy(false); }
  }
  async function startDraft() {
    const source = await read(`/api/operation-standards/sources/${review.templateId}/${review.templateVersion}`, parseStandardSource);
    if (!source.manualBody || source.unsupportedFields.length) throw new Error('이 기준은 현재 작성 화면에서 개정할 수 없습니다. 기준 내용을 확인해 주세요.');
    const draft = await read('/api/operation-standards/drafts', parseDraft, {
      draftId: ids.current.draft, storeId: review.storeId, expectedBaseVersion: review.templateVersion,
      body: source.manualBody,
    });
    setDraftLink(`/ops/standards?draft=${encodeURIComponent(draft.draftId)}`);
  }
  async function decide(decision: 'keep' | 'replace') {
    let publicationDraftId: string | null = null;
    if (decision === 'replace') {
      const { publication } = await read(`${API}/reviews/${review.reviewId}/successor`, parseSuccessor);
      if (!publication) throw new Error('이 기준을 개정한 다음 버전의 발행 기록이 없습니다. 새 기준을 검토·발행한 뒤 확인해 주세요.');
      await read(`${API}/sources`, sourceReceipt, { templateId: publication.templateId,
        templateVersion: publication.templateVersion, itemId: review.itemId, trackId: review.newTrackId,
        pageIndex: review.newPageIndex, manifestDigest: review.newDigest });
      publicationDraftId = publication.draftId;
    }
    await read(`${API}/reviews/${review.reviewId}/decisions`, (value) => {
      const parsed = parseDocumentReviews([value]); return parsed?.[0] ?? null;
    }, { decisionId: ids.current.decision, decision, reason, publicationDraftId });
    await refresh();
  }
  return <article className="staff-card">
    <h3>{review.itemLabel ?? review.itemId} · 기준 {review.templateVersion}판</h3>
    <p>{review.state === 'pending' ? '재검토 대기' : review.state === 'accepted' ? '개정 기준 반영 완료' : '기존 기준 유지'}</p>
    <div className={styles.fields}>
      <details open><summary>이전 문서 · {review.oldPageIndex + 1}쪽</summary><p style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{review.oldText}</p></details>
      <details open><summary>개정 문서 · {review.newPageIndex + 1}쪽</summary><p style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{review.newText}</p></details>
    </div>
    {review.sourceDeleted && <p role="note"><strong>출처 삭제됨</strong> 원본 문서가 삭제되어 이전 내용과 비교할 수 없습니다. 이 기준의 근거를 다른 문서로 다시 연결해 주세요.</p>}
    {review.decision ? <p>판단 이유: {review.decision.reason} · {displayDateTime(review.decision.decidedAt, { year: 'always' })}</p> : review.sourceDeleted ? null : <>
      <label className={styles.field}>판단 이유<textarea value={reason} maxLength={2000} disabled={busy} onChange={(event) => { setReason(event.target.value); ids.current.decision = crypto.randomUUID(); }} /></label>
      <div className={styles.actions}>
        <button className="button secondary" disabled={busy || !reason.trim()} onClick={() => void act(() => decide('keep'))}>기존 기준 유지 기록</button>
        <button className="button secondary" disabled={busy} onClick={() => void act(startDraft)}>이 변경으로 기준 개정</button>
        <button className="button primary" disabled={busy || !reason.trim()} onClick={() => void act(() => decide('replace'))}>발행한 개정 기준으로 반영 완료</button>
      </div>
      {draftLink && <p><Link href={draftLink}>개정 초안 열기</Link> — 내용을 수정하고 적용 범위와 진행 중 점검을 검토한 뒤 발행해 주세요.</p>}
      <p>개정 완료는 이 항목과 새 문서 출처가 연결된 다음 기준의 발행 기록을 확인한 뒤 남깁니다.</p>
    </>}
    {error && <p role="alert">{error}</p>}
  </article>;
}

export function DocumentRevisionWorkspace({ canAuthor, stores }: { canAuthor: boolean; stores: readonly Store[] }) {
  const [snapshot, setSnapshot] = useState<{ documents: DocumentSummary[]; reviews: DocumentReview[]; requests: RevisionRequest[]; withdrawals: WithdrawnSource[] } | null>(null);
  const documents = snapshot?.documents ?? [];
  const reviews = snapshot?.reviews ?? [];
  const requests = snapshot?.requests ?? [];
  const withdrawals = snapshot?.withdrawals ?? [];
  const loaded = snapshot !== null;
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [storeId, setStoreId] = useState('');
  const [kind, setKind] = useState('open');
  const [source, setSource] = useState<StandardSource | null>(null);
  const [itemId, setItemId] = useState('');
  const [sourceDoc, setSourceDoc] = useState('');
  const [sourcePage, setSourcePage] = useState(0);
  const [oldDoc, setOldDoc] = useState<DocumentDetail | null>(null);
  const [newDoc, setNewDoc] = useState<DocumentDetail | null>(null);
  const [mapping, setMapping] = useState<Record<number, number>>({});
  const [confirmed, setConfirmed] = useState(false);
  const [uploadTrack, setUploadTrack] = useState<string | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const relationId = useRef<string | null>(null);
  const refresh = useCallback(async (signal?: AbortSignal) => {
    const result = await loadWorkspace(signal);
    if (signal?.aborted) return;
    setSnapshot(result);
  }, []);
  useEffect(() => {
    if (!canAuthor) return;
    const controller = new AbortController();
    void loadWorkspace(controller.signal).then((result) => {
      if (!controller.signal.aborted) setSnapshot(result);
    }).catch((error) => { if (!controller.signal.aborted) setError(error.message); });
    return () => controller.abort();
  }, [canAuthor]);
  async function act(action: () => Promise<void>) {
    setBusy(true); setError(''); setNotice('');
    try { await action(); } catch (error) { setError(error instanceof Error ? error.message : '처리 결과를 확인해 주세요.'); }
    finally { setBusy(false); }
  }
  async function upload() {
    if (!file || file.size > 10 * 1024 * 1024) throw new Error('10MB 이하의 텍스트·Markdown·PDF 문서를 선택해 주세요.');
    const bytes = new Uint8Array(await file.arrayBuffer()); let binary = '';
    for (let i = 0; i < bytes.length; i += 8192) binary += String.fromCharCode(...bytes.subarray(i, i + 8192));
    const contentType = file.name.toLowerCase().endsWith('.pdf') ? 'application/pdf' : file.name.toLowerCase().endsWith('.md') ? 'text/markdown' : 'text/plain';
    const result = await read(`${API}/upload`, (value) => {
      const v = value as { trackId?: unknown } | null; return v && isUuid(v.trackId) ? v.trackId : null;
    }, { filename: file.name, contentType, contentBase64: btoa(binary), uploaderContext: file.name, storeId: storeId || null });
    setUploadTrack(result); setNotice('문서를 접수했습니다. 처리가 끝나면 출처 목록에서 선택할 수 있습니다.');
  }
  async function refreshStatus() {
    if (uploadTrack) {
      const result = await read(`${API}/jobs/${uploadTrack}`, (value) => {
        const v = value as { ingestStatus?: unknown; status?: unknown } | null;
        return v && typeof (v.ingestStatus ?? v.status) === 'string' ? String(v.ingestStatus ?? v.status) : null;
      });
      setNotice(result === 'processed' ? '문서 처리가 끝났습니다. 출처 목록에 없다면 비교 가능한 텍스트 페이지를 확인하지 못한 문서입니다.' : result === 'failed' ? '문서 처리에 실패했습니다. 파일 형식과 처리 상태를 확인해 주세요.' : '문서를 처리 중입니다. 잠시 후 상태를 다시 확인해 주세요.');
    }
    await refresh();
  }
  async function loadHead() {
    const query = new URLSearchParams({ operationKind: kind }); if (storeId) query.set('storeId', storeId);
    const result = await read(`/api/operation-standards/head?${query}`, parseStandardHead);
    const plan = result.head ?? result.effective;
    if (!plan?.manualBody) throw new Error('먼저 본사 작성 화면에서 기준을 발행해 주세요.');
    setSource(plan); setItemId(plan.manualBody.items[0]?.itemId ?? '');
  }
  async function linkSource() {
    const doc = documents.find((item) => item.trackId === sourceDoc);
    if (!source || !doc) return;
    await read(`${API}/sources`, sourceReceipt, { templateId: source.templateId, templateVersion: source.templateVersion,
      itemId, trackId: doc.trackId, pageIndex: sourcePage, manifestDigest: doc.manifestDigest });
    setNotice('기준 항목의 문서 출처를 연결했습니다. 기준의 확정 상태는 그대로 유지됩니다.');
  }
  async function selectDocument(side: 'old' | 'new', track: string) {
    const document = track ? await read(`${API}/documents/${track}`, parseDocument) : null;
    if (side === 'old') setOldDoc(document); else setNewDoc(document);
    setMapping({}); setConfirmed(false); relationId.current = null;
  }
  async function submitRevision() {
    if (!oldDoc || !newDoc || !confirmed) return;
    relationId.current ??= crypto.randomUUID();
    await read(`${API}/requests`, parseRevisionRequest, { revisionId: relationId.current,
      oldTrackId: oldDoc.trackId, newTrackId: newDoc.trackId, oldDigest: oldDoc.manifestDigest,
      newDigest: newDoc.manifestDigest, pageMapping: oldDoc.manifest.pages.map((page) => [page.index, mapping[page.index]]) });
    setNotice('개정 관계를 접수했습니다. 변경 확인이 끝나면 영향받은 항목만 재검토 목록에 나타납니다.');
    await refresh();
  }
  if (!canAuthor) return <p>본사 관리자만 문서 출처와 재검토를 관리할 수 있습니다.</p>;
  return <div className={styles.layout}>
    <p>문서 출처를 연결하고 개정된 페이지가 운영 기준에 미치는 영향을 검토합니다. 현재 텍스트·Markdown과 텍스트로만 구성된 PDF 페이지를 비교할 수 있습니다.</p>
    {error && <p role="alert">{error}</p>}{notice && <p role="status">{notice}</p>}
    <div className={styles.actions}><button className="button secondary" disabled={busy} onClick={() => void act(refreshStatus)}>처리 상태 새로고침</button><Link href="/ops/standards">본사 기준 작성·발행</Link></div>
    <section className="staff-card"><h2>1. 문서 준비와 출처 연결</h2>
      <div className={styles.fields}>
        <label className={styles.field}>대상 범위<select disabled={busy} value={storeId} onChange={(e) => { setStoreId(e.target.value); setSource(null); }}><option value="">본사 공통</option>{stores.map((store) => <option key={store.id} value={store.id}>{store.name}</option>)}</select></label>
        <label className={styles.field}>업로드 문서<input type="file" accept=".txt,.md,.pdf" disabled={busy} onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>
      </div>
      <button className="button secondary" disabled={busy || !file} onClick={() => void act(upload)}>문서 업로드</button>
      <div className={styles.fields}>
        <label className={styles.field}>점검 종류<select disabled={busy} value={kind} onChange={(e) => { setKind(e.target.value); setSource(null); }}><option value="open">개점 점검</option><option value="close">마감 점검</option></select></label>
        <button className="button secondary" disabled={busy} onClick={() => void act(loadHead)}>발행된 기준 불러오기</button>
      </div>
      {source?.manualBody && <>
        <p>선택한 기준 {source.templateVersion}판에 출처를 연결합니다.</p>
        <div className={styles.fields}>
          <label className={styles.field}>출처를 연결할 항목<select disabled={busy} value={itemId} onChange={(e) => setItemId(e.target.value)}>{source.manualBody.items.map((item) => <option key={item.itemId} value={item.itemId}>{item.label}</option>)}</select></label>
          <label className={styles.field}>출처 문서<select disabled={busy} value={sourceDoc} onChange={(e) => { setSourceDoc(e.target.value); setSourcePage(0); }}><option value="">문서 선택</option>{documents.map((doc) => <option key={doc.trackId} value={doc.trackId}>{label(doc)}</option>)}</select></label>
          <label className={styles.field}>출처 페이지<select disabled={busy} value={sourcePage} onChange={(e) => setSourcePage(Number(e.target.value))}>{Array.from({ length: documents.find((doc) => doc.trackId === sourceDoc)?.pageCount ?? 0 }, (_, index) => <option key={index} value={index}>{index + 1}쪽</option>)}</select></label>
        </div><button className="button primary" disabled={busy || !sourceDoc || !itemId} onClick={() => void act(linkSource)}>문서 출처 연결</button>
      </>}
      {loaded && documents.length === 0 && <p>비교 가능한 문서가 아직 없습니다. 업로드한 문서의 처리가 끝났는지 확인해 주세요.</p>}
    </section>
    <section className="staff-card"><h2>2. 문서 개정 관계 확인</h2>
      <p>문서 이름이나 같은 페이지 번호만으로 개정을 추측하지 않습니다. 이전 페이지에 대응하는 개정본 페이지를 직접 선택해 주세요.</p>
      <div className={styles.fields}>
        <label className={styles.field}>이전 문서<select disabled={busy} value={oldDoc?.trackId ?? ''} onChange={(e) => void act(() => selectDocument('old', e.target.value))}><option value="">문서 선택</option>{documents.map((doc) => <option key={doc.trackId} value={doc.trackId}>{label(doc)}</option>)}</select></label>
        <label className={styles.field}>개정 문서<select disabled={busy} value={newDoc?.trackId ?? ''} onChange={(e) => void act(() => selectDocument('new', e.target.value))}><option value="">문서 선택</option>{documents.map((doc) => <option key={doc.trackId} value={doc.trackId}>{label(doc)}</option>)}</select></label>
      </div>
      {oldDoc && newDoc && <>
        {oldDoc.manifest.pages.map((page) => <label className={styles.field} key={page.index}>이전 {page.index + 1}쪽: {page.text.slice(0, 100) || '(본문 없음)'}
          <select disabled={busy} value={mapping[page.index] ?? ''} onChange={(e) => { setMapping({ ...mapping, [page.index]: Number(e.target.value) }); setConfirmed(false); relationId.current = null; }}>
            <option value="" disabled>대응하는 개정본 페이지 선택</option>{newDoc.manifest.pages.map((next) => <option key={next.index} value={next.index}>{next.index + 1}쪽: {next.text.slice(0, 100) || '(본문 없음)'}</option>)}
          </select></label>)}
        <label className={styles.check}><input type="checkbox" checked={confirmed} disabled={busy || oldDoc.manifest.pages.some((page) => mapping[page.index] === undefined)} onChange={(e) => setConfirmed(e.target.checked)} />문서 범위와 이전·개정 페이지의 대응을 확인했습니다.</label>
        <button className="button primary" disabled={busy || !confirmed} onClick={() => void act(submitRevision)}>문서 개정 검토 요청</button>
      </>}
      {requests.map((request) => <p key={request.revisionId}>{request.state === 'pending' ? '개정 영향 확인 대기' : request.state === 'failed' ? '개정 영향 확인 실패 — 문서 상태와 권한을 확인해 주세요.' : `영향 확인 완료 · 새 재검토 ${request.openedReviewIds.length}건`}</p>)}
    </section>
    <section aria-label="문서 개정 재검토"><h2>3. 영향받은 기준 재검토</h2>
      {loaded && reviews.length === 0 && <p>대기 중인 재검토가 없습니다.</p>}
      {reviews.map((review) => <DocumentReviewCard key={`${review.reviewId}:${review.state}`} review={review} refresh={() => refresh()} />)}
    </section>
    <section aria-label="삭제된 문서의 출처 기록"><h2>삭제된 문서의 출처 기록</h2>
      <p>최근 100건입니다. 문서를 삭제해도 기준 항목은 남습니다. 매장·테넌트 자료 파기에서는 승인한 범위의 기록을 함께 지울 수 있습니다.</p>
      {!loaded && !error && <p className="surface-state--busy" role="status" aria-busy="true">출처 기록을 불러오는 중입니다.</p>}
      {loaded && withdrawals.length === 0 && <p>삭제된 문서를 인용한 기준 항목이 없습니다.</p>}
      {withdrawals.map((source) => <article className="staff-card" key={`${source.templateId}:${source.templateVersion}:${source.itemId}:${source.trackId}:${source.pageIndex}`}>
        <h3>{source.itemLabel} · 기준 {source.templateVersion}판</h3>
        <p>{source.storeId ? (stores.find((store) => store.id === source.storeId)?.name ?? '매장 기준') : '본사 공통 기준'} · 원본 {source.pageIndex + 1}쪽</p>
        <p>{source.stillGrounded ? '다른 문서의 근거가 남아 있습니다.' : '근거를 다시 연결해 주세요.'}</p>
        <p>출처 삭제: {displayDateTime(source.withdrawnAt, { year: 'always' })}</p>
        <details><summary>문서 식별 정보</summary><p style={{ overflowWrap: 'anywhere' }}>{source.docId}</p></details>
      </article>)}
    </section>
  </div>;
}
