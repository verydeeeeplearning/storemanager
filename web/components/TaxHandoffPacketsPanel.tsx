'use client';

import { useId, useRef, useState } from 'react';
import { displayDateTime } from '@/lib/display-date';
import { describeGap, parseTaxWorkspace, parseTaxOriginal, parseTaxUploadStatus, TAX_UPLOAD_LABELS,
  TAX_ORIGINAL_MAX_BYTES, taxOriginalContentType, taxHandoffQuery, taxPacketFailureMessage,
  type SavedTaxPacket, type TaxWorkspace, type TaxUpload, type TaxOriginal } from '@/lib/tax-handoff';
import styles from './TaxHandoffWorkspace.module.css';

const API = '/api/finance/tax-handoff';
const KIND_NAMES: Record<string, string> = { sales: '매출', purchase: '매입', cost: '비용' };
const kindName = (kind: string) => KIND_NAMES[kind] ?? kind;
type Issue = { target: string; message: string } | null;
class RequestFailed extends Error {
  constructor(readonly status: number) { super(taxPacketFailureMessage(status)); }
}
async function request(path: string, body?: unknown): Promise<Record<string, unknown>> {
  const response = await fetch(path, { cache: 'no-store', ...(body === undefined ? {} : {
    method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body),
  }) });
  const value: unknown = await response.json().catch(() => null);
  if (!response.ok) throw new RequestFailed(response.status);
  if (value === null || typeof value !== 'object' || Array.isArray(value)) throw new Error('응답을 확인할 수 없습니다. 저장한 기록을 다시 불러와 주세요.');
  return value as Record<string, unknown>;
}
function verifyReference(value: Record<string, unknown>, field: string, expected: string) {
  if (value[field] !== expected) throw new Error('요청한 자료와 응답이 다릅니다. 저장한 기록을 다시 확인해 주세요.');
}
function ActionIssue({ issue, target }: { issue: Issue; target: string }) {
  return issue?.target === target ? <p role="alert">{issue.message}</p> : null;
}
function inputKinds(value: string): string[] {
  const reverse = new Map(Object.entries(KIND_NAMES).map(([key, label]) => [label, key]));
  const kinds = value.split(/[,;\n]/).map((part) => part.trim()).filter(Boolean).map((part) => reverse.get(part) ?? part);
  if (kinds.length > 128 || kinds.some((part) => part.length > 64) || new Set(kinds).size !== kinds.length) {
    throw new Error('증빙 종류는 중복 없이 입력해 주세요. 항목마다 64자 이하로 입력할 수 있습니다.');
  }
  return kinds;
}

type Action = (target: string, task: () => Promise<void>, refreshAfter?: boolean) => Promise<boolean>;
function EvidenceLinkRow({ link, title, originalAvailable, busy, issue, act }: {
  link: TaxWorkspace['links'][number]; title: string; originalAvailable: boolean;
  busy: boolean; issue: Issue; act: Action;
}) {
  const [reason, setReason] = useState('');
  const nonce = useRef<string | null>(null);
  const latest = link.latest_change;
  const version = latest?.version ?? 0;
  const active = latest?.active ?? true;
  const target = `link:${link.link_ref}`;
  async function change() {
    const reference = nonce.current ??= crypto.randomUUID();
    const command = { store_id: link.store_id, change_ref: reference, expected_version: version,
      active: !active, reason: reason.trim() };
    const ok = await act(target, async () => {
      const result = await request(`${API}/evidence-links/${link.link_ref}/changes`, command);
      verifyReference(result, 'change_ref', reference);
      verifyReference(result, 'link_ref', link.link_ref);
      verifyReference(result, 'store_id', link.store_id);
      if (result.version !== version + 1 || result.active !== command.active || result.reason !== command.reason) {
        throw new Error('변경 결과가 입력과 다릅니다. 저장한 기록을 확인해 주세요.');
      }
    });
    if (ok) nonce.current = null;
  }
  return <li className={styles.item}>
    <p>{kindName(link.kind_key)} · {title}</p>
    <p>{active ? '사용 중' : '철회됨'} · 변경 {version}회</p>
    {latest && <><p>최근 사유: {latest.reason}</p><p className={styles.hint}>변경 시각: {displayDateTime(latest.changed_at, { year: 'always' })}</p></>}
    <label className={styles.field}>변경 사유<textarea value={reason} maxLength={1000} rows={2} disabled={busy}
      onChange={(event) => { setReason(event.target.value); nonce.current = null; }} /></label>
    <button type="button" className="button secondary" disabled={busy || !reason.trim() || !active && !originalAvailable}
      onClick={() => void change()}>{active ? '증빙 연결 철회' : '증빙 연결 복원'}</button>
    {!active && !originalAvailable && <p className={styles.hint}>원본 처리 상태를 확인한 뒤 복원할 수 있습니다.</p>}
    <ActionIssue issue={issue} target={target} />
  </li>;
}
function SavedPacketCard({ packet, recipient, observedAt, busy, issue, act, prepare }: {
  packet: SavedTaxPacket; recipient: string; observedAt: string; busy: boolean; issue: Issue; act: Action;
  prepare: (packet: SavedTaxPacket) => Promise<void>;
}) {
  const ids = useId();
  const approvalNonce = useRef<string | null>(null);
  const reportNonce = useRef<string | null>(null);
  const [handedAt, setHandedAt] = useState('');
  const target = `packet:${packet.packet_ref}`;
  const approval = packet.latest_approval;
  const report = packet.latest_owner_report;
  const activeApproval = approval !== null && Date.parse(approval.expires_at) > Date.parse(observedAt);
  const allowed = packet.storage_state === 'ready' && packet.restriction === null;
  const missing = packet.missing_kinds.length > 0 || packet.source_gaps.length > 0;
  async function approve() {
    const reference = approvalNonce.current ??= crypto.randomUUID();
    const ok = await act(target, async () => {
      const result = await request(`${API}/packets/${packet.packet_ref}/approvals`, {
        store_id: packet.store_id, approval_ref: reference, expected_fingerprint: packet.fingerprint,
      });
      verifyReference(result, 'approval_ref', reference);
      verifyReference(result, 'packet_fingerprint', packet.fingerprint);
    });
    if (ok) approvalNonce.current = null;
  }
  async function recordHandover() {
    if (!approval) return;
    const reference = reportNonce.current ??= crypto.randomUUID();
    const ok = await act(target, async () => {
      const date = new Date(`${handedAt}+09:00`);
      if (!Number.isFinite(date.valueOf())) throw new Error('전달한 시각을 한국시간으로 입력해 주세요.');
      const result = await request(`${API}/packets/${packet.packet_ref}/owner-handover-reports`, {
        store_id: packet.store_id, approval_ref: approval.approval_ref, report_ref: reference,
        expected_fingerprint: packet.fingerprint, handed_over_at: date.toISOString(),
      });
      verifyReference(result, 'report_ref', reference);
      verifyReference(result, 'packet_fingerprint', packet.fingerprint);
    });
    if (ok) reportNonce.current = null;
  }
  const restrictions = {
    recipient_revoked: '수신자가 철회되었습니다. 수신자를 확인하고 새 자료를 준비해 주세요.',
    policy_changed: '필요한 증빙 기준이 바뀌었습니다. 새 자료를 준비해 주세요.',
    source_unavailable: '연결한 원본을 현재 사용할 수 없습니다. 증빙 연결을 확인해 주세요.',
    evidence_changed: '증빙 연결이 바뀌었습니다. 새 자료를 준비해 주세요.',
  };
  return <article className={styles.item} aria-labelledby={`${ids}-title`}>
    <h3 id={`${ids}-title`}>{recipient} · {displayDateTime(packet.prepared_at, { year: 'always' })} 준비본</h3>
    <p>{packet.storage_state === 'ready' ? '파일 저장 확인됨' : '파일 저장 확인 전'}</p>
    {packet.restriction && <p role="note">{restrictions[packet.restriction]}</p>}
    {packet.missing_kinds.length > 0 && <p>빠진 증빙: {packet.missing_kinds.map(kindName).join(', ')}</p>}
    {packet.source_gaps.length > 0 && <ul aria-label="준비본의 확인할 자료">{packet.source_gaps.map((code) => <li key={code}>{describeGap({ code, detail: '추가 확인이 필요한 자료가 있습니다.' })}</li>)}</ul>}
    <div className={styles.actions}>
      {allowed && <a className="button secondary" href={`${API}/packets/${packet.packet_ref}/file?store_id=${packet.store_id}`} download>이 준비본 내려받기</a>}
      {packet.storage_state === 'pending' && <button type="button" className="button secondary" disabled={busy || !!packet.restriction} onClick={() => void act(target, () => prepare(packet))}>저장 재시도</button>}
      {!report && <button type="button" className="button secondary" disabled={busy || !allowed || missing || activeApproval} onClick={() => void approve()}>{approval && !activeApproval ? '승인 기한 다시 설정' : '이 준비본 승인'}</button>}
    </div>
    {approval && <p>승인 유효기한: {displayDateTime(approval.expires_at, { year: 'always' })}</p>}
    {report ? <>
      <p>점주가 전달했다고 기록했습니다.</p>
      <p>전달한 시각: {displayDateTime(report.handed_over_at, { year: 'always' })}</p>
    </> : activeApproval && allowed && <>
      <label className={styles.field}>전달한 시각(한국시간)<input type="datetime-local" step="1" value={handedAt} disabled={busy} onChange={(event) => { setHandedAt(event.target.value); reportNonce.current = null; }} /></label>
      <button type="button" className="button primary" disabled={busy || !handedAt} onClick={() => void recordHandover()}>직접 전달한 사실 기록</button>
    </>}
    <ActionIssue issue={issue} target={target} />
    <p className={styles.hint}>수신자 확인 없음 · 전문가 검토 없음</p>
  </article>;
}

export function TaxHandoffPacketsPanel({ storeId, start, end, blocked }: {
  storeId: string; start: string; end: string; blocked: boolean;
}) {
  const ids = useId();
  const [state, setState] = useState<TaxWorkspace | null>(null);
  const [busy, setBusy] = useState(false);
  const [issue, setIssue] = useState<Issue>(null);
  const [name, setName] = useState('');
  const [recipient, setRecipient] = useState('');
  const [kindsText, setKindsText] = useState('매출, 매입, 비용');
  const [document, setDocument] = useState('');
  const [kind, setKind] = useState('sales');
  const [file, setFile] = useState<File | null>(null);
  const [uploadNote, setUploadNote] = useState('');
  const [visibleUploads, setVisibleUploads] = useState(30);
  const [visibleOriginals, setVisibleOriginals] = useState(30);
  const fileInput = useRef<HTMLInputElement>(null);
  const nonces = useRef<Record<string, string>>({});
  const prepareRequest = useRef<{ basis: string; reference: string } | null>(null);
  const nonce = (key: string) => nonces.current[key] ??= crypto.randomUUID();
  const period = { store_id: storeId, period_start: start, period_end: end };
  async function refresh(resetInputs = false) {
    const value = await request(`${API}/workspace?${taxHandoffQuery(storeId, start, end)}`);
    const result = parseTaxWorkspace(value, { storeId, start, end });
    if (!result) throw new Error('저장한 자료를 확인할 수 없습니다. 다시 불러와 주세요.');
    setState(result);
    setRecipient((old) => result.recipients.some((item) => item.recipient_ref === old && !item.revoked_at) ? old : '');
    if (!result.documents.some((item) => item.track_id === document)) {
      setDocument(''); delete nonces.current.link;
    }
    if (resetInputs) {
      setKindsText(result.policy?.required_kinds.map(kindName).join(', ') ?? '매출, 매입, 비용');
      setKind(result.policy?.required_kinds[0] ?? 'sales');
    }
  }
  const act: Action = async (target, task, refreshAfter = true) => {
    setBusy(true); setIssue(null);
    try {
      await task();
      if (refreshAfter) await refresh();
      return true;
    } catch (error) {
      const message = target.startsWith('upload:') && error instanceof RequestFailed && error.status === 404
        ? '문서를 현재 조회할 수 없습니다. 업로드 처리 기록을 다시 확인해 주세요.'
        : target.startsWith('link:') && error instanceof RequestFailed && error.status >= 500
        ? '증빙 변경 결과를 확인하지 못했습니다. 저장한 기록을 확인한 뒤 같은 입력으로 다시 시도해 주세요.'
        : error instanceof Error ? error.message : '요청 결과를 확인하지 못했습니다.';
      setIssue({ target, message });
      if (target === 'load' || error instanceof RequestFailed && [401, 403].includes(error.status)) {
        setState(null); setIssue({ target: 'load', message });
      } else if (refreshAfter) {
        try { await refresh(); } catch {
          setState(null); setIssue({ target: 'load', message: `${message} 저장한 자료를 다시 불러와 확인해 주세요.` });
        }
      }
      return false;
    } finally { setBusy(false); }
  };
  async function prepare(saved?: SavedTaxPacket) {
    const basis = JSON.stringify([storeId, start, end, recipient, state?.policy?.policy_ref, state?.evidence_revision ?? null]);
    if (!saved && prepareRequest.current?.basis !== basis) prepareRequest.current = { basis, reference: crypto.randomUUID() };
    const reference = saved?.packet_ref ?? prepareRequest.current!.reference;
    const result = await request(`${API}/packets`, { ...period, packet_ref: reference, recipient_ref: saved?.recipient_ref ?? recipient });
    verifyReference(result, 'packet_ref', reference);
  }
  async function addRecipient() {
    const reference = nonce('recipient');
    const result = await request(`${API}/recipients`, { store_id: storeId, recipient_ref: reference, display_name: name });
    verifyReference(result, 'recipient_ref', reference);
    setRecipient(reference); setName(''); delete nonces.current.recipient;
  }
  async function savePolicy() {
    const reference = nonce('policy');
    const result = await request(`${API}/evidence-policies`, { ...period, policy_ref: reference, required_kinds: inputKinds(kindsText), approval_valid_for_seconds: 86400 });
    verifyReference(result, 'policy_ref', reference);
    delete nonces.current.policy;
  }
  async function linkDocument() {
    const reference = nonce('link');
    const result = await request(`${API}/evidence-links`, { ...period, link_ref: reference, track_id: document, kind_key: kind });
    verifyReference(result, 'link_ref', reference);
    delete nonces.current.link;
  }
  async function uploadFile() {
    setUploadNote('');
    if (!file || !file.size || file.size > TAX_ORIGINAL_MAX_BYTES
      || file.name.length > 300 || !taxOriginalContentType(file.name)) {
      throw new Error('20MB 이하의 텍스트·Markdown·PDF·Word·사진 파일을 선택해 주세요.');
    }
    let bytes: ArrayBuffer;
    let digest: string;
    try {
      bytes = await file.arrayBuffer();
      digest = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)),
        (byte) => byte.toString(16).padStart(2, '0')).join('');
    } catch { throw new Error('파일을 읽지 못했습니다. 파일을 다시 선택해 주세요.'); }
    const data = new Uint8Array(bytes); let binary = '';
    for (let offset = 0; offset < data.length; offset += 8192) {
      binary += String.fromCharCode(...data.subarray(offset, offset + 8192));
    }
    const contentType = taxOriginalContentType(file.name);
    const result = await request(`${API}/upload`, { storeId, filename: file.name, contentType,
      contentBase64: btoa(binary), uploaderContext: file.name }).catch((error) => {
      if (error instanceof RequestFailed) throw error;
      throw new Error('접수 결과를 확인하지 못했습니다. 처리 기록을 불러오거나 같은 파일로 다시 시도해 주세요.');
    });
    const receipt = parseTaxOriginal(result, { storeId, contentHash: digest, size: file.size });
    if (!receipt) {
      throw new Error('접수한 파일의 매장·내용을 확인할 수 없습니다. 처리 기록을 다시 확인해 주세요.');
    }
    setUploadNote(receipt.storage_state === 'ready' ? '원본 보관을 확인했습니다.'
      : '원본을 접수했습니다. 보관 확인은 아직 끝나지 않았습니다.');
  }
  async function submitUpload() {
    if (await act('upload', uploadFile)) {
      setFile(null);
      if (fileInput.current) fileInput.current.value = '';
    }
  }
  async function checkUpload(job: TaxUpload) {
    const result = await request(`${API}/jobs/${job.track_id}`);
    if (!parseTaxUploadStatus(result, { trackId: job.track_id, storeId: job.store_id })) {
      throw new Error('요청한 문서의 처리 상태를 확인할 수 없습니다.');
    }
  }
  async function checkOriginal(original: TaxOriginal, retry = false) {
    const path = `${API}/originals/${original.original_ref}`;
    const result = await request(retry ? `${path}/retry` : `${path}?store_id=${storeId}`,
      retry ? { store_id: storeId } : undefined);
    if (!parseTaxOriginal(result, { storeId, originalRef: original.original_ref,
      contentHash: original.original_sha256, size: original.byte_size, manifestHash: original.manifest_sha256 })) {
      throw new Error('요청한 원본의 보관 상태를 확인할 수 없습니다.');
    }
    if (retry && result.storage_state === 'pending') {
      setUploadNote('아직 원본의 보관을 확인하지 못했습니다. 잠시 후 다시 시도해 주세요.');
    }
  }
  const uploads = state?.uploads ?? [];
  const visibleJobs = uploads.slice(0, visibleUploads);
  const originals = state?.originals ?? [];
  const visibleStored = originals.slice(0, visibleOriginals);
  return <section className="staff-card" aria-labelledby={`${ids}-title`}>
    <h2 id={`${ids}-title`}>증빙 묶음과 전달 기록</h2>
    <p>기간 자료와 원본을 함께 보관합니다. 승인한 준비본을 직접 전달한 사실은 수신 확인·전문가 검토와 구분해 기록합니다.</p>
    <button type="button" className="button secondary" disabled={busy || blocked} onClick={() => void act('load', () => refresh(true), false)}>저장한 자료 불러오기</button>
    <ActionIssue issue={issue} target="load" />
    {busy && <p role="status">자료를 확인하고 있습니다.</p>}
    {state && <div className={styles.layout}>
      <p className={styles.hint}>마지막 확인: {displayDateTime(state.observed_at, { year: 'always' })}</p>
      <details open={state.recipients.length === 0}>
        <summary>수신자 추가</summary>
        <label className={styles.field}>수신자 이름<input value={name} maxLength={200} disabled={busy} onChange={(event) => { setName(event.target.value); delete nonces.current.recipient; }} /></label>
        <button type="button" className="button secondary" disabled={busy || !name.trim()} onClick={() => void act('recipient', addRecipient)}>수신자 저장</button>
        <ActionIssue issue={issue} target="recipient" />
      </details>
      <details open={state.policy === null}>
        <summary>이번 기간의 증빙 기준</summary>
        <label className={styles.field}>필요한 증빙 종류<input value={kindsText} maxLength={8500} disabled={busy} onChange={(event) => { setKindsText(event.target.value); delete nonces.current.policy; }} /></label>
        <p className={styles.hint}>세무 담당자와 정한 항목을 쉼표로 나눠 입력해 주세요. 승인은 24시간 동안 유효합니다.</p>
        <button type="button" className="button secondary" disabled={busy} onClick={() => void act('policy', savePolicy)}>이번 기간의 증빙 기준 저장</button>
        <ActionIssue issue={issue} target="policy" />
      </details>
      <div>
        <h3>증빙 파일 업로드</h3>
        <label className={styles.field}>증빙 파일<input ref={fileInput} type="file" accept=".txt,.md,.pdf,.docx,.png,.jpg,.jpeg,.webp"
          disabled={busy} aria-describedby={`${ids}-upload-hint`} onChange={(event) => {
            setFile(event.target.files?.[0] ?? null); setUploadNote('');
          }} /></label>
        <p id={`${ids}-upload-hint`} className={styles.hint}>20MB 이하의 텍스트·Markdown·PDF·Word·사진 파일을 올릴 수 있습니다. 원본은 세무 자료로 보관하며 AI 내용 분석에 사용하지 않습니다. 보관 확인 후 이번 기간의 증빙으로 연결해 주세요.</p>
        <button type="button" className="button secondary" disabled={busy || !file}
          onClick={() => void submitUpload()}>증빙 파일 업로드</button>
        {uploadNote && <p role="status">{uploadNote}</p>}
        <ActionIssue issue={issue} target="upload" />
        <h4>세무 원본 보관 기록</h4>
        {originals.length === 0 && <p>보관한 세무 원본이 없습니다.</p>}
        {issue?.target.startsWith('original:') && !visibleStored.some((item) => `original:${item.original_ref}` === issue.target)
          && <p role="alert">{issue.message}</p>}
        <ul className={styles.list} aria-label="세무 원본 보관 기록">{visibleStored.map((original) => <li className={styles.item} key={original.original_ref}>
          <p>{original.filename}</p>
          <p>{original.storage_state === 'ready' ? '원본 보관 확인됨' : '원본 보관 확인 전'}</p>
          <p className={styles.hint}>접수: {displayDateTime(original.created_at, { year: 'always' })}</p>
          {original.storage_state === 'pending' && <p>접수한 원본으로 보관을 재시도할 수 있습니다. 파일을 다시 선택하지 않아도 됩니다.</p>}
          <button type="button" className="button secondary" disabled={busy}
            aria-label={`${original.filename} 보관 상태 확인`}
            onClick={() => void act(`original:${original.original_ref}`, () => checkOriginal(original))}>보관 상태 확인</button>
          {original.storage_state === 'pending' && <button type="button" className="button secondary" disabled={busy}
            aria-label={`${original.filename} 원본 보관 재시도`}
            onClick={() => void act(`original:${original.original_ref}`, () => checkOriginal(original, true))}>원본 보관 재시도</button>}
          <ActionIssue issue={issue} target={`original:${original.original_ref}`} />
        </li>)}</ul>
        {originals.length > visibleOriginals && <button type="button" className="button secondary" disabled={busy}
          onClick={() => setVisibleOriginals((value) => value + 30)}>원본 보관 기록 더 보기</button>}
        {issue?.target.startsWith('upload:') && !visibleJobs.some((job) => `upload:${job.track_id}` === issue.target)
          && <p role="alert">{issue.message}</p>}
        <h4>업로드 처리 기록</h4>
        <p className={styles.hint}>기존 지식 문서의 처리 상태입니다. 이 매장과 본사 공통 문서를 표시하며 파기 중인 문서는 제외됩니다.</p>
        {uploads.length === 0 && <p>표시할 업로드 처리 기록이 없습니다.</p>}
        <ul className={styles.list} aria-label="업로드 처리 기록">{visibleJobs.map((job) => <li className={styles.item} key={job.track_id}>
          <p>{job.title}{job.store_id === null ? ' · 본사 공통' : ''}</p>
          <p>{TAX_UPLOAD_LABELS[job.ingest_status]}</p>
          <p className={styles.hint}>접수: {displayDateTime(job.uploaded_at, { year: 'always' })}</p>
          {job.ingest_status === 'failed' && <p>처리에 실패해 아직 증빙으로 연결할 수 없습니다.</p>}
          {job.ingest_status === 'processed' && !state.documents.some((doc) => doc.track_id === job.track_id)
            && <p>처리는 끝났지만 증빙으로 사용할 원본을 확인하지 못했습니다.</p>}
          <button type="button" className="button secondary" disabled={busy}
            aria-label={`${job.title} 처리 상태 확인`} onClick={() => void act(`upload:${job.track_id}`, () => checkUpload(job))}>처리 상태 확인</button>
          <ActionIssue issue={issue} target={`upload:${job.track_id}`} />
        </li>)}</ul>
        {uploads.length > visibleUploads && <button type="button" className="button secondary" disabled={busy}
          onClick={() => setVisibleUploads((value) => value + 30)}>처리 기록 더 보기</button>}
      </div>
      <div>
        <h3>이 기간의 원본 증빙</h3>
        {state.documents.length === 0 && <p>증빙으로 연결할 수 있는 원본이 없습니다.</p>}
        <div className={styles.fields}>
          <label className={styles.field}>원본 문서<select value={document} disabled={busy} onChange={(event) => { setDocument(event.target.value); delete nonces.current.link; }}><option value="">문서를 선택해 주세요</option>{state.documents.map((item) => <option key={item.track_id} value={item.track_id}>{item.title}</option>)}</select></label>
          <label className={styles.field}>증빙 종류<select value={kind} disabled={busy || !state.policy} onChange={(event) => { setKind(event.target.value); delete nonces.current.link; }}>{state.policy?.required_kinds.map((item) => <option key={item} value={item}>{kindName(item)}</option>)}</select></label>
        </div>
        <button type="button" className="button secondary" disabled={busy || !document || !state.policy || !kind} onClick={() => void act('link', linkDocument)}>이 문서 연결</button>
        <ActionIssue issue={issue} target="link" />
        <ul className={styles.list} aria-label="연결한 증빙">{state.links.map((item) => <EvidenceLinkRow
          key={`${item.link_ref}:${item.latest_change?.version ?? 0}`} link={item}
          title={state.documents.find((doc) => doc.track_id === item.track_id)?.title ?? '원본 확인 필요'}
          originalAvailable={state.documents.some((doc) => doc.track_id === item.track_id)} busy={busy} issue={issue} act={act} />)}</ul>
      </div>
      <div>
        <label className={styles.field}>전달받을 사람<select value={recipient} disabled={busy} onChange={(event) => { setRecipient(event.target.value); prepareRequest.current = null; }}><option value="">수신자를 선택해 주세요</option>{state.recipients.filter((item) => !item.revoked_at).map((item) => <option key={item.recipient_ref} value={item.recipient_ref}>{item.display_name}</option>)}</select></label>
        <button type="button" className="button primary" disabled={busy || !recipient || !state.policy} onClick={() => void act('prepare', async () => { await prepare(); prepareRequest.current = null; })}>새 증빙 묶음 준비</button>
        <ActionIssue issue={issue} target="prepare" />
        <p className={styles.hint}>누락 자료가 있어도 준비본은 보관할 수 있으며, 누락이 남아 있으면 승인할 수 없습니다.</p>
      </div>
      <div className={styles.list} aria-label="저장한 증빙 묶음">
        {state.packets.length === 0 && <p>이 기간에 저장한 준비본이 없습니다.</p>}
        {state.packets.map((packet) => <SavedPacketCard key={packet.packet_ref} packet={packet}
          recipient={state.recipients.find((item) => item.recipient_ref === packet.recipient_ref)?.display_name ?? '수신자 확인 필요'}
          observedAt={state.observed_at} busy={busy} issue={issue} act={act} prepare={prepare} />)}
      </div>
    </div>}
  </section>;
}
