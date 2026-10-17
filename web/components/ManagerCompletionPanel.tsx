'use client';

import { useState } from 'react';
import { displayDateTime } from '@/lib/display-date';
import { type CompletionReview, type PendingCompletionConfirmation,
  parseCompletionConfirmation, parseCompletionReview } from '@/lib/manager-completion';

export function ManagerCompletionPanel({ caseId, storeId }: { caseId: string; storeId: string }) {
  const [review, setReview] = useState<CompletionReview | null>(null);
  const [choice, setChoice] = useState<boolean | null>(null);
  const [pending, setPending] = useState<PendingCompletionConfirmation | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [recorded, setRecorded] = useState<boolean | null>(null);
  const [recheck, setRecheck] = useState(false);
  const path = `/api/manager/cases/${encodeURIComponent(caseId)}/completion-attestation`;

  async function load() {
    setBusy(true); setError(null);
    try {
      const response = await fetch(`${path}?store_id=${encodeURIComponent(storeId)}`, { cache: 'no-store' });
      const next = response.ok ? parseCompletionReview(await response.json(), caseId, storeId) : null;
      if (!next) {
        setReview(null);
        setError(response.status === 401 || response.status === 403
          ? '현재 계정과 매장의 확인 권한을 확인해 주세요.' : '접수된 완료 조건을 불러오지 못했습니다.');
        return;
      }
      setReview(next); setChoice(null); setPending(null); setRecorded(null); setRecheck(false);
    } catch {
      setError('접수된 완료 조건을 불러오지 못했습니다.');
    } finally { setBusy(false); }
  }

  async function save() {
    if (!review || (choice === null && !pending)) return;
    const submission = pending ?? {
      store_id: review.store_id, accepted_snapshot_id: review.accepted_snapshot_id,
      contract_hash: review.contract_hash, expected_case_version: review.case_version,
      confirmed: choice === true, idempotency_key: `human-confirm-${crypto.randomUUID()}`,
    };
    setPending(submission); setBusy(true); setError(null); setRecorded(null);
    try {
      const response = await fetch(path, { method: 'POST', headers: { 'content-type': 'application/json' },
        body: JSON.stringify(submission) });
      if (response.status === 409) {
        setReview(null); setPending(null); setChoice(null); setRecheck(true);
        setError('업무 상태가 바뀌었습니다. 완료 조건을 다시 확인해 주세요.');
        return;
      }
      if (response.status === 401 || response.status === 403 || response.status === 404 || response.status === 410) {
        setReview(null); setPending(null); setChoice(null);
        setError('현재 계정과 매장의 확인 권한을 확인해 주세요.');
        return;
      }
      const proof = response.ok ? parseCompletionConfirmation(await response.json()) : null;
      if (!proof || proof.confirmed !== submission.confirmed) {
        setError('저장 응답을 확인하지 못했습니다. 같은 확인을 다시 보내 주세요.');
        return;
      }
      setReview({ ...review, latest_confirmation: proof });
      setRecorded(proof.confirmed); setPending(null); setChoice(null);
    } catch { setError('저장 응답을 확인하지 못했습니다. 같은 확인을 다시 보내 주세요.'); }
    finally { setBusy(false); }
  }

  return <section className="case-card" aria-label="점주의 완료 조건 확인" aria-busy={busy}
    style={{ minWidth: 0, overflowWrap: 'anywhere' }}>
    <h2>완료 조건 직접 확인</h2>
    {!review ? <button type="button" className="button secondary" disabled={busy} onClick={() => void load()}>
      {recheck ? '완료 조건 다시 확인하기' : '완료 조건 확인하기'}
    </button> : <>
      <p>맡길 때 확인한 완료 조건입니다.</p>
      {review.completion_conditions.length ? <ul className="case-refs">
        {review.completion_conditions.map((item, index) => <li key={index}>{item}</li>)}
      </ul> : <p>접수된 추가 완료 조건이 없습니다.</p>}
      {review.human_confirmation_required && <p className="case-notice">이 업무는 점주님의 직접 확인이 필요합니다.</p>}
      {review.latest_confirmation && <p className="case-notice">
        최근 확인: {review.latest_confirmation.confirmed ? '직접 확인함' : '아직 확인하지 못함'}
        {' · '}{displayDateTime(review.latest_confirmation.recorded_at)}
      </p>}
      <fieldset disabled={busy || pending !== null} style={{ minWidth: 0, display: 'grid', gap: '8px' }}>
        <legend>현재 확인한 내용을 선택해 주세요.</legend>
        <label><input type="radio" name={`completion-${caseId}`} checked={choice === true}
          onChange={() => setChoice(true)} /> 완료 조건을 모두 직접 확인했습니다</label>
        <label><input type="radio" name={`completion-${caseId}`} checked={choice === false}
          onChange={() => setChoice(false)} /> 아직 완료 조건을 확인하지 못했습니다</label>
      </fieldset>
      <p className="case-notice">확인 기록은 업무의 완료 근거로 사용됩니다.</p>
      <button type="button" className="button primary" disabled={busy || (choice === null && pending === null)}
        onClick={() => void save()}>{pending ? '같은 확인 다시 보내기' : '내 확인 기록하기'}</button>
    </>}
    {busy && <p role="status">확인 내용을 처리하고 있습니다.</p>}
    {error && <p className="case-notice" role="alert">{error}</p>}
    {recorded !== null && <p role="status">{recorded
      ? '완료 조건을 직접 확인했다고 기록했습니다.' : '아직 확인하지 못했다고 기록했습니다.'}</p>}
  </section>;
}
