'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import { displayDateTime } from '@/lib/display-date';
import {
  manualPlan, parseDraft, parsePublication, parseReview, requestStandard,
  type AuthoringFailure, type ManualItem, type ManualPlan, type StandardDraft,
  type StandardPublication, type StandardReview, type StoreApplication,
  type CreateDraftCommand, type EditDraftCommand, type RevisionStart, type ReviewCommand,
  type ReplacementCommand,
} from '@/lib/operation-standards';
import { OperationStandardsRevision } from './OperationStandardsRevision';
import { OperationStandardsImpact } from './OperationStandardsImpact';
import styles from './OperationStandardsAuthor.module.css';

type Store = { id: string; name: string };
type Props = { canAuthor: boolean; stores: readonly Store[]; storesAvailable: boolean; initialDraftId?: string | null };
const API = '/api/operation-standards/drafts';
const EMPTY: ManualPlan = { operationKind: 'open', timezone: 'Asia/Seoul', calendarRule: null, items: [] };
const FIELD_LABELS: Record<string, string> = { timezone: '시간대', calendar_rule: '운영일', items: '점검 항목',
  label: '이름', required_role: '담당 역할', due_offset_minutes: '제출기한', severity_on_miss: '미제출 중요도',
  evidence_rule: '완료 증빙', privacy_class: '정보 분류' };
function evidenceChoice(rule: ManualItem['evidenceRule']) {
  if (!rule) return '';
  if (rule.allowedKinds.length === 1 && rule.minimumCount === 1) {
    if (rule.allowedKinds[0] === 'acknowledgment' && rule.acknowledgmentRequired) return 'acknowledgment';
    if (rule.allowedKinds[0] === 'check' && !rule.acknowledgmentRequired) return 'check';
  }
  return 'preserve';
}

function missingLabel(value: string, body: ManualPlan): string {
  if (!value.startsWith('items.')) return FIELD_LABELS[value] ?? '검토가 필요한 입력';
  const boundary = value.lastIndexOf('.');
  const itemId = value.slice(6, boundary);
  const index = body.items.findIndex((item) => item.itemId === itemId);
  return `항목 ${index + 1} ${FIELD_LABELS[value.slice(boundary + 1)] ?? '입력'}`;
}
function storeName(id: string, stores: readonly Store[]): string {
  return stores.find((store) => store.id === id)?.name ?? `이름 확인 필요 (${id.slice(0, 8)})`;
}
function timeLabel(value: string): string {
  return displayDateTime(value, { year: 'always' }) ?? '시각 확인 필요';
}
function Applications({ rows, stores, targets }: { rows: readonly StoreApplication[]; stores: readonly Store[]; targets: readonly string[] }) {
  return <ul className={styles.applications} aria-label="발효 시각의 매장별 적용 기준">
    {rows.map((row) => <li key={row.storeId}>
      <strong>{storeName(row.storeId, stores)}</strong>
      <p>{row.layer === 'store' ? '매장 자체 기준 적용' : row.layer === 'brand' ? '본사 공통 기준 적용' : '적용할 기준 없음'}
        {row.overridden ? ' · 본사 기준보다 매장 기준 우선' : ''}</p>
      <p className="reg-hint">{targets.includes(row.storeId) ? '수신 대상으로 기록' : '수신 대상 밖'}</p>
    </li>)}
  </ul>;
}

async function loadSavedDraft(id: string, signal?: AbortSignal) {
  const saved = await requestStandard(`${API}/${encodeURIComponent(id)}`, parseDraft, { signal });
  if (!saved.ok) return saved;
  const published = await requestStandard(`${API}/${encodeURIComponent(id)}/publication`, (value) => {
    if (value === null) return { publication: null };
    const receipt = parsePublication(value);
    return receipt && receipt.draftId === saved.data.draftId && receipt.templateId === saved.data.templateId
      && receipt.templateVersion === saved.data.baseVersion + 1 ? { publication: receipt } : null;
  }, { signal });
  if (!published.ok) return published;
  return { ok: true as const, data: { draft: saved.data, publication: published.data.publication } };
}

export function OperationStandardsAuthor(props: Props) {
  return <OperationStandardsSession key={`${props.canAuthor}:${props.initialDraftId ?? 'new'}`} {...props} />;
}

function OperationStandardsSession({ canAuthor, stores, storesAvailable, initialDraftId = null }: Props) {
  const [body, setBody] = useState<ManualPlan>(EMPTY);
  const [draft, setDraft] = useState<StandardDraft | null>(null);
  const [review, setReview] = useState<StandardReview | null>(null);
  const [publication, setPublication] = useState<StandardPublication | null>(null);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(initialDraftId ? 'loading' : '');
  const [error, setError] = useState<AuthoringFailure | null>(null);
  const [unresolvedSave, setUnresolvedSave] = useState(false);
  const [unresolvedReview, setUnresolvedReview] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  const [unresolvedPublish, setUnresolvedPublish] = useState(false);
  const [effectiveTime, setEffectiveTime] = useState('');
  const [targets, setTargets] = useState<string[]>([]);
  const [confirmed, setConfirmed] = useState(false);
  const [revisionStart, setRevisionStart] = useState<RevisionStart | null>(null);
  const [pendingRevision, setPendingRevision] = useState<RevisionStart | null>(null);
  const createId = useRef<string | null>(null);
  const pendingSave = useRef<{ path: string; method: 'POST' | 'PUT'; body: CreateDraftCommand | EditDraftCommand } | null>(null);
  const pendingReview = useRef<ReviewCommand | null>(null);

  useEffect(() => {
    if (!initialDraftId || !canAuthor) return;
    const controller = new AbortController();
    void loadSavedDraft(initialDraftId, controller.signal).then((result) => {
      if (controller.signal.aborted) return;
      if (result.ok) {
        setDraft(result.data.draft); setBody(result.data.draft.body); setPublication(result.data.publication);
      } else { setError(result.error); setLoadFailed(true); }
      setBusy('');
    });
    return () => controller.abort();
  }, [initialDraftId, canAuthor]);

  function change(next: ManualPlan) {
    setBody(next); setDirty(true); setReview(null); setConfirmed(false);
  }
  function startRevision(next: RevisionStart) {
    if (busy || unresolvedSave || unresolvedReview || unresolvedPublish || loadFailed) return;
    if (dirty || draft || body.items.length > 0 || effectiveTime || targets.length > 0) { setPendingRevision(next); return; }
    applyRevision(next);
  }
  function applyRevision(next: RevisionStart) {
    if (busy || unresolvedSave || unresolvedReview || unresolvedPublish || loadFailed) return;
    setRevisionStart(next); setBody(structuredClone(next.body)); setDraft(null); setReview(null);
    setPublication(null); setDirty(true); setConfirmed(false); setEffectiveTime('');
    setTargets(next.storeId ? [next.storeId] : []); setError(null); setPendingRevision(null);
    createId.current = null; pendingSave.current = null;
    pendingReview.current = null;
    const url = new URL(window.location.href); url.searchParams.delete('draft');
    window.history.replaceState(window.history.state, '', url);
  }
  function changeItem(index: number, patch: Partial<ManualItem>) {
    change({ ...body, items: body.items.map((item, i) => i === index ? { ...item, ...patch } : item) });
  }
  async function reloadSaved() {
    const id = draft?.draftId ?? createId.current ?? initialDraftId;
    if (!id || busy) return;
    setBusy('loading');
    const result = await loadSavedDraft(id);
    if (result.ok) {
      setDraft(result.data.draft); setBody(result.data.draft.body); setPublication(result.data.publication);
      setDirty(false); setReview(null); setUnresolvedPublish(false);
      setLoadFailed(false);
      setConfirmed(false); setUnresolvedSave(false); setError(null);
      pendingSave.current = null;
      pendingReview.current = null; setUnresolvedReview(false);
    } else if (result.error.status === 404 && unresolvedSave && !draft) {
      setError({ status: 404, retryable: true, message: '저장된 초안을 아직 확인하지 못했습니다. 같은 저장 요청을 다시 보내 결과를 확인해 주세요.' });
    } else setError(result.error);
    setBusy('');
  }
  async function save(retry = false) {
    if (busy || (!retry && unresolvedSave) || publication || pendingRevision) return;
    setBusy('saving'); setError(null);
    createId.current ??= crypto.randomUUID();
    pendingSave.current ??= { path: draft ? `${API}/${draft.draftId}` : API, method: draft ? 'PUT' : 'POST',
      body: structuredClone(draft ? { expectedRevision: draft.revision, body }
        : { draftId: createId.current, storeId: revisionStart?.storeId ?? null,
          expectedBaseVersion: revisionStart?.expectedBaseVersion ?? 0, body }) };
    const command = pendingSave.current;
    const result = await requestStandard(command.path, (value) => {
      const saved = parseDraft(value);
      if (!saved || JSON.stringify(saved.body) !== JSON.stringify(manualPlan(command.body.body))) return null;
      if ('draftId' in command.body) {
        return saved.draftId === command.body.draftId && saved.storeId === command.body.storeId
          && saved.baseVersion === command.body.expectedBaseVersion ? saved : null;
      }
      return draft && saved.draftId === draft.draftId && saved.templateId === draft.templateId
        && saved.storeId === draft.storeId && saved.baseVersion === draft.baseVersion
        && saved.revision === command.body.expectedRevision + 1 ? saved : null;
    }, command);
    if (result.ok) {
      setDraft(result.data); setBody(result.data.body); setDirty(false); setReview(null); setConfirmed(false);
      setUnresolvedSave(false); pendingSave.current = null;
      const url = new URL(window.location.href);
      url.searchParams.set('draft', result.data.draftId);
      window.history.replaceState(window.history.state, '', url);
    } else {
      setError(result.error);
      if (result.error.retryable) setUnresolvedSave(true);
      else { setUnresolvedSave(false); pendingSave.current = null; }
      if (result.error.status === 409) { setReview(null); setConfirmed(false); }
    }
    setBusy('');
  }
  async function makeReview(retry = false, switchInput?: { replacements: ReplacementCommand[]; reason: string }) {
    if (!draft || dirty || busy || pendingRevision || (!retry && unresolvedReview) || !effectiveTime || targets.length === 0 || draft.missingFields.length > 0) return;
    setBusy('reviewing'); setError(null); setReview(null); setConfirmed(false);
    pendingReview.current ??= { expectedRevision: draft.revision, expectedBodyDigest: draft.bodyDigest,
      effectiveFrom: `${effectiveTime}:00+09:00`, notificationStoreIds: [...targets], inFlightPolicy: switchInput ? 'switch' : 'keep',
      ...(switchInput && review?.sessionImpactDigest ? { expectedImpactDigest: review.sessionImpactDigest,
        replacements: structuredClone(switchInput.replacements), switchReason: switchInput.reason } : {}) };
    const result = await requestStandard(`${API}/${draft.draftId}/reviews`, parseReview, {
      method: 'POST', body: pendingReview.current,
    });
    if (result.ok && result.data.draftId === draft.draftId && result.data.draftRevision === draft.revision) {
      setReview(result.data); setUnresolvedReview(false); pendingReview.current = null;
    } else {
      setError(result.ok ? { status: 502, retryable: true, message: '검토 결과가 저장된 초안과 다릅니다. 다시 확인해 주세요.' } : result.error);
      setUnresolvedReview(result.ok || result.error.retryable);
      if (!result.ok && !result.error.retryable) pendingReview.current = null;
    }
    setBusy('');
  }
  async function publish() {
    if (!draft || !review || busy || pendingRevision || dirty || !confirmed || publication) return;
    setBusy('publishing'); setError(null);
    const result = await requestStandard(`${API}/${draft.draftId}/publish`, parsePublication, {
      method: 'POST', body: { reviewId: review.reviewId, expectedDraftRevision: draft.revision,
        expectedReviewDigest: review.reviewDigest, expectedBaseVersion: draft.baseVersion },
    });
    if (result.ok && result.data.draftId === draft.draftId && result.data.templateId === draft.templateId
      && result.data.reviewId === review.reviewId && result.data.contentSha256 === review.contentSha256
      && result.data.templateVersion === review.publicationVersion && result.data.effectiveFrom === review.effectiveFrom
      && result.data.applicationScope === review.applicationScope
      && result.data.inFlightPolicy === review.inFlightPolicy
      && (review.inFlightPolicy === 'keep' || JSON.stringify([...result.data.cancelledSessionIds].sort())
        === JSON.stringify((review.replacements ?? []).map((item) => item.sessionId).sort()))
      && JSON.stringify([...result.data.notificationStoreIds].sort()) === JSON.stringify([...review.notificationStoreIds].sort())
      && JSON.stringify([...result.data.stores].sort((a, b) => a.storeId.localeCompare(b.storeId)))
        === JSON.stringify([...review.stores].sort((a, b) => a.storeId.localeCompare(b.storeId)))) {
      setPublication(result.data);
      setUnresolvedPublish(false);
    } else {
      setError(result.ok ? { status: 502, retryable: true, message: '발행 결과가 검토 내용과 일치하는지 확인하지 못했습니다. 같은 발행 요청의 결과를 다시 확인해 주세요.' } : result.error);
      setUnresolvedPublish(result.ok || result.error.retryable);
      if (!result.ok && result.error.status === 409) { setReview(null); setConfirmed(false); }
    }
    setBusy('');
  }

  if (!canAuthor) return <section className="staff-card"><p>본사 기준 작성은 점주와 본사 관리자에게 열려 있습니다.</p><Link href="/ops">운영으로 돌아가기</Link></section>;
  const locked = Boolean(busy || loadFailed || unresolvedSave || unresolvedReview || unresolvedPublish || publication || pendingRevision);
  const revisionLocked = Boolean(busy || loadFailed || unresolvedSave || unresolvedReview || unresolvedPublish || pendingRevision);
  const targetStoreId = draft?.storeId ?? revisionStart?.storeId ?? null;
  const canReview = draft !== null && !dirty && draft.missingFields.length === 0 && effectiveTime !== '' && targets.length > 0 && storesAvailable;

  return <div className={styles.layout}>
    <OperationStandardsRevision stores={stores} storesAvailable={storesAvailable} disabled={revisionLocked} onStart={startRevision} />
    {pendingRevision && <section className="staff-card" aria-labelledby="hq-revision-confirm">
      <h2 id="hq-revision-confirm" className="section-title">새 초안 시작 확인</h2>
      <p>현재 초안의 저장하지 않은 변경은 새 초안으로 옮겨지지 않습니다. 저장된 초안과 발행 기록은 보존됩니다.</p>
      <p>대상: {pendingRevision.storeId ? `${storeName(pendingRevision.storeId, stores)} 자체 기준` : '본사 공통 기준'} · 새 버전 {pendingRevision.expectedBaseVersion + 1}</p>
      <div className={styles.actions}>
        <button type="button" className="button secondary" onClick={() => setPendingRevision(null)}>현재 초안 계속 작성</button>
        <button type="button" className="button" onClick={() => applyRevision(pendingRevision)}>확인하고 새 초안 시작</button>
      </div>
    </section>}
    <ol className={styles.steps} aria-label="기준 작성 단계">
      <li aria-current={!review && !publication ? 'step' : undefined}>초안 작성</li>
      <li aria-current={review && !publication ? 'step' : undefined}>적용 검토</li>
      <li aria-current={publication ? 'step' : undefined}>발행 기록</li>
    </ol>
    <p className={styles.notice}>{targetStoreId
      ? `이 초안은 ${storeName(targetStoreId, stores)}의 자체 기준입니다.`
      : '본사 공통 기준은 매장 자체 기준이 없는 모든 매장에 적용됩니다. 수신 대상 목록은 적용 범위를 제한하지 않습니다.'}</p>
    {error && <section role="alert" className="staff-card">
      <p>{error.message}</p>
      {loadFailed && error.retryable && <button type="button" className="button secondary" disabled={Boolean(busy)} onClick={() => void reloadSaved()}>
        초안과 발행 기록 다시 불러오기
      </button>}
      {loadFailed && error.status === 404 && <Link href="/ops/standards">새 초안 작성</Link>}
      {error.status === 401 && <Link href="/login">다시 로그인</Link>}
      {((error.status === 409 && draft) || unresolvedSave) && <button type="button" className="button secondary" disabled={Boolean(busy)} onClick={() => void reloadSaved()}>
        {unresolvedSave ? '저장 결과 확인' : '저장된 최신 초안으로 바꾸기'}
      </button>}
      {unresolvedSave && <button type="button" className="button secondary" disabled={Boolean(busy)} onClick={() => void save(true)}>같은 저장 요청 다시 보내기</button>}
      {unresolvedReview && <button type="button" className="button secondary" disabled={Boolean(busy)} onClick={() => void makeReview(true)}>같은 검토 요청 다시 보내기</button>}
      {error.status === 409 && !draft && <p>선택한 대상의 기준을 다시 불러와 새 초안을 작성해 주세요.</p>}
      {error.status === 503 && !error.retryable && <Link href="/support">운영 담당자에게 문의</Link>}
    </section>}
    <p role="status" aria-live="polite" aria-busy={Boolean(busy)} className="reg-hint">{busy ? '요청을 처리하고 있습니다.' : publication ? '검토한 기준의 발행 기록을 확인했습니다.' : draft ? `초안 ${draft.revision}차 저장됨${dirty ? ' · 저장하지 않은 변경 있음' : ''}` : '초안은 저장해도 매장에 적용되지 않습니다.'}</p>
    {draft && <p><Link href={`/ops/standards?draft=${draft.draftId}`}>이 초안 이어서 작성</Link></p>}

    <section className="staff-card" aria-labelledby="hq-draft-title">
      <h2 id="hq-draft-title" className="section-title">1. 점검 기준 초안</h2>
      <p className="reg-hint">{revisionStart || (draft && draft.baseVersion > 0)
        ? `대상 기준의 새 버전 ${(draft?.baseVersion ?? revisionStart?.expectedBaseVersion ?? 0) + 1}을 작성합니다. 저장 후 발효 시각과 적용 범위를 검토해 주세요.`
        : '처음 만드는 본사 개점·마감 기준입니다. 빈 항목도 초안으로 보관할 수 있습니다.'}</p>
      {revisionStart?.source && <p className={styles.notice}>복사한 원본: {revisionStart.source.storeId ? `${storeName(revisionStart.source.storeId, stores)} 자체 기준` : '본사 공통 기준'} 버전 {revisionStart.source.templateVersion} · 원본은 그대로 보존됩니다.</p>}
      <fieldset disabled={locked} className={styles.item}>
        <legend>운영 일정</legend>
        <div className={styles.fields}>
          <label className={styles.field}>점검 종류<select value={body.operationKind} disabled={draft !== null || revisionStart !== null} onChange={(event) => change({ ...body, operationKind: event.target.value })}><option value="open">개점 점검</option><option value="close">마감 점검</option>{!['open', 'close'].includes(body.operationKind) && <option value={body.operationKind}>{body.operationKind}</option>}</select></label>
          <label className={styles.field}>시간대<select value={body.timezone ?? ''} onChange={(event) => change({ ...body, timezone: event.target.value || null })}><option value="">선택해 주세요</option><option value="Asia/Seoul">한국 표준시</option>{body.timezone && body.timezone !== 'Asia/Seoul' && <option value={body.timezone}>기존 시간대: {body.timezone}</option>}</select></label>
          <label className={styles.field}>운영일<select value={body.calendarRule ?? ''} onChange={(event) => change({ ...body, calendarRule: event.target.value || null })}><option value="">선택해 주세요</option><option value="daily">매일</option><option value="business-day">영업일</option>{body.calendarRule && !['daily', 'business-day'].includes(body.calendarRule) && <option value={body.calendarRule}>기존 운영일: {body.calendarRule}</option>}</select></label>
        </div>
      </fieldset>
      {body.items.map((item, index) => <fieldset className={styles.item} disabled={locked} key={item.itemId}>
        <legend>항목 {index + 1}</legend>
        <div className={styles.fields}>
          <label className={styles.field}>항목 {index + 1} 이름<input maxLength={300} value={item.label ?? ''} onChange={(event) => changeItem(index, { label: event.target.value || null })} /></label>
          <label className={styles.field}>항목 {index + 1} 담당 역할<select value={item.requiredRole ?? ''} onChange={(event) => changeItem(index, { requiredRole: event.target.value || null })}><option value="">선택해 주세요</option><option value="staff">직원</option><option value="store_manager">매니저</option><option value="owner">점주</option>{item.requiredRole && !['staff', 'store_manager', 'owner'].includes(item.requiredRole) && <option value={item.requiredRole}>기존 역할: {item.requiredRole}</option>}</select></label>
          <label className={styles.field}>항목 {index + 1} 제출기한(기준 시각 대비 분)<input type="number" min={-207360} max={207360} step={1} value={item.dueOffsetMinutes ?? ''} onChange={(event) => changeItem(index, { dueOffsetMinutes: event.target.value === '' ? null : Number(event.target.value) })} /></label>
          <label className={styles.field}>항목 {index + 1} 미제출 중요도<select value={item.severityOnMiss ?? ''} onChange={(event) => changeItem(index, { severityOnMiss: event.target.value as ManualItem['severityOnMiss'] || null })}><option value="">선택해 주세요</option><option value="info">참고</option><option value="warning">확인 필요</option><option value="critical">긴급 확인</option></select></label>
          <label className={styles.field}>항목 {index + 1} 완료 증빙<select value={evidenceChoice(item.evidenceRule)} onChange={(event) => { if (event.target.value !== 'preserve') changeItem(index, { evidenceRule: event.target.value ? { allowedKinds: [event.target.value as 'acknowledgment' | 'check'], minimumCount: 1, acknowledgmentRequired: event.target.value === 'acknowledgment' } : null }); }}><option value="">선택해 주세요</option><option value="acknowledgment">직원 완료 확인 1건</option><option value="check">점검 제출 1건</option>{evidenceChoice(item.evidenceRule) === 'preserve' && <option value="preserve">기존 증빙 조건 유지</option>}</select></label>
          <label className={styles.field}>항목 {index + 1} 정보 분류<select value={item.privacyClass ?? ''} onChange={(event) => changeItem(index, { privacyClass: event.target.value as ManualItem['privacyClass'] || null })}><option value="">선택해 주세요</option><option value="public">공개 정보</option><option value="internal">내부 운영 정보</option><option value="personal">개인정보</option><option value="restricted">접근 제한 정보</option></select></label>
        </div>
        <label className={styles.field}>항목 {index + 1} 기준 설명(선택)<textarea rows={3} maxLength={4000} value={item.standardText ?? ''} onChange={(event) => changeItem(index, { standardText: event.target.value || null })} /></label>
        {evidenceChoice(item.evidenceRule) === 'preserve' && <p>기존 증빙: {item.evidenceRule?.allowedKinds.map((kind) => ({ photo: '사진', check: '점검 기록', text: '문서 기록', acknowledgment: '완료 확인' })[kind]).join(', ')} · 최소 {item.evidenceRule?.minimumCount}건{item.evidenceRule?.acknowledgmentRequired ? ' · 완료 확인 필수' : ''}</p>}
        {item.dependsOn.length > 0 && <p>먼저 완료할 항목: {item.dependsOn.map((id) => body.items.find((entry) => entry.itemId === id)?.label ?? id).join(', ')}</p>}
        <button type="button" className="button secondary" disabled={body.items.some((entry) => entry.dependsOn.includes(item.itemId))} onClick={() => change({ ...body, items: body.items.filter((_, i) => i !== index) })}>항목 {index + 1} 삭제</button>
        {body.items.some((entry) => entry.dependsOn.includes(item.itemId)) && <p className="reg-hint">다른 항목이 먼저 완료하도록 참조하는 항목은 삭제할 수 없습니다.</p>}
      </fieldset>)}
      <div className={styles.actions}>
        <button className="button secondary" type="button" disabled={locked || body.items.length >= 100} onClick={() => change({ ...body, items: [...body.items, { itemId: `item-${crypto.randomUUID()}`, label: null, requiredRole: null, dueOffsetMinutes: null, severityOnMiss: null, evidenceRule: null, privacyClass: null, standardText: null, dependsOn: [] }] })}>점검 항목 추가</button>
        <button className="button" type="button" disabled={locked || (draft !== null && !dirty)} onClick={() => void save()}>{busy === 'saving' ? '초안 저장 중…' : '초안 저장'}</button>
      </div>
      {draft && !dirty && draft.missingFields.length > 0 && <div><p>검토 전에 채울 항목:</p><ul>{draft.missingFields.map((field) => <li key={field}>{missingLabel(field, draft.body)}</li>)}</ul></div>}
    </section>

    <section className="staff-card" aria-labelledby="hq-review-title">
      <h2 id="hq-review-title" className="section-title">2. 발효 시각과 수신 대상 검토</h2>
      <label className={styles.field}>발효 시각(한국 표준시)<input type="datetime-local" value={effectiveTime} disabled={locked} onChange={(event) => { setEffectiveTime(event.target.value); setReview(null); setConfirmed(false); }} /></label>
      <fieldset className={styles.item} disabled={locked || !storesAvailable}>
        <legend>수신 대상으로 기록할 매장</legend>
        <p className="reg-hint">대상 등록만으로 실제 도달이나 직원 확인이 완료되지는 않습니다.</p>
        {!storesAvailable ? <p>매장 목록을 확인하지 못했습니다. 연결 상태를 확인한 뒤 화면을 다시 열어 주세요.</p> : stores.length === 0 ? <p>등록된 매장이 없습니다. 매장 등록 후 검토할 수 있습니다.</p> : stores.filter((store) => targetStoreId === null || store.id === targetStoreId).map((store) => <label className={styles.check} key={store.id}><input type="checkbox" checked={targets.includes(store.id)} onChange={(event) => { setTargets(event.target.checked ? [...targets, store.id] : targets.filter((id) => id !== store.id)); setReview(null); setConfirmed(false); }} />{store.name}</label>)}
      </fieldset>
      <p>{review?.inFlightPolicy === 'switch' ? '검토한 진행 중 점검을 취소하고 새 기준의 점검을 만들도록 선택했습니다.' : '진행 중인 점검은 시작할 때의 기준을 유지합니다.'}</p>
      <button type="button" className="button secondary" disabled={locked || !canReview} onClick={() => void makeReview()}>{busy === 'reviewing' ? '적용 범위 확인 중…' : '저장한 초안의 적용 범위 검토'}</button>
      {!canReview && !publication && <p className="reg-hint">초안의 필수 입력을 저장하고 발효 시각과 수신 대상을 선택하면 검토할 수 있습니다.</p>}
    </section>

    {review && !publication && <section className="staff-card" aria-labelledby="hq-publish-title">
      <h2 id="hq-publish-title" className="section-title">3. 검토한 기준 발행</h2>
      <p>발행 버전 {review.publicationVersion} · {timeLabel(review.effectiveFrom)} 발효</p>
      <p>{review.applicationScope === 'all_tenant_stores' ? '적용 범위: 모든 매장. 매장 자체 기준이 있으면 그 기준이 우선합니다.' : `적용 범위: ${storeName(review.storeId!, stores)}`}</p>
      <Applications rows={review.stores} stores={stores} targets={review.notificationStoreIds} />
      <OperationStandardsImpact key={review.reviewId} review={review} items={draft?.body.items ?? []}
        stores={stores} disabled={Boolean(busy || pendingRevision || unresolvedPublish)}
        onSwitch={(replacements, reason) => void makeReview(false, { replacements, reason })} />
      <ol className={styles.reviewItems}>{review.items.map((item) => {
        const definition = draft?.body.items.find((entry) => entry.itemId === item.itemId);
        return <li key={item.itemId}>
          <strong>{definition?.label ?? '이름 확인 필요'}</strong>
          <p>기준 근거 확인 전 · 자동 차단 권한 없음</p>
          {definition?.standardText && <p>{definition.standardText}</p>}
          {definition && <p className="reg-hint">제출기한: 기준 시각 대비 {definition.dueOffsetMinutes}분 · 증빙 최소 {definition.evidenceRule?.minimumCount}건</p>}
          {definition && definition.dependsOn.length > 0 && <p>먼저 완료할 항목: {definition.dependsOn.map((id) => draft?.body.items.find((entry) => entry.itemId === id)?.label ?? '항목 확인 필요').join(', ')}</p>}
        </li>;
      })}</ol>
      <label className={styles.check}><input type="checkbox" checked={confirmed} disabled={Boolean(busy || pendingRevision || unresolvedPublish)} onChange={(event) => setConfirmed(event.target.checked)} />발효 시각, 매장별 적용 기준과 수신 대상을 확인했습니다.</label>
      <button type="button" className="button" disabled={Boolean(busy || pendingRevision) || !confirmed || dirty} onClick={() => void publish()}>{busy === 'publishing' ? '발행 결과 확인 중…' : error?.retryable ? '같은 발행 요청의 결과 다시 확인' : '검토한 기준 발행'}</button>
    </section>}
    {publication && <section className="staff-card" aria-labelledby="hq-published-title">
      <h2 id="hq-published-title" className="section-title">발행 기록 확인</h2>
      <p>버전 {publication.templateVersion} · {timeLabel(publication.effectiveFrom)} 발효</p>
      <p>수신 대상 {publication.notificationStoreIds.length}개 매장 기록 · {publication.inFlightPolicy === 'keep' ? '진행 중 점검 유지' : `점검 ${publication.cancelledSessionIds.length}건 전환`}</p>
      {publication.replacementSessions?.map((item) => <div key={item.oldSessionId}>
        <p>{storeName(item.storeId, stores)} · {item.reason}</p>
        <p><Link href={`/ops/sessions/${item.oldSessionId}?storeId=${encodeURIComponent(item.storeId)}`}>이전 점검 기록 보기</Link></p>
        <p><Link href={`/ops/sessions/${item.newSessionId}?storeId=${encodeURIComponent(item.storeId)}`}>전환된 새 점검 보기</Link></p>
      </div>)}
      <Applications rows={publication.stores} stores={stores} targets={publication.notificationStoreIds} />
      <p className="reg-hint">실제 도달과 직원의 수행 결과는 이 발행 기록에 포함되지 않습니다.</p>
      <Link href={`/ops/distributions?distribution=${publication.distributionId}`}>배포 내용과 매장별 수신 확인 보기</Link>
      <Link href="/ops">운영으로 돌아가기</Link>
    </section>}
  </div>;
}
