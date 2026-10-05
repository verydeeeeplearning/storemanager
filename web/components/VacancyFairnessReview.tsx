'use client';

import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';

import { displayDateTime } from '@/lib/display-date';
import { vacancyArtifactRecorded } from '@/lib/staff-vacancy';
import { parseVacancyReview, reviewOutcomeLabel, type ReviewOutcome, type VacancyReview } from '@/lib/vacancy-review';

type Load = { kind: 'loading' } | { kind: 'denied' } | { kind: 'failed' } | { kind: 'ok'; value: VacancyReview };
type Command = { objection_id: string; outcome: ReviewOutcome; reason: string; idempotency_key: string };

async function read(vacancyId: string, storeId: string, signal?: AbortSignal): Promise<Load | null> {
  try {
    const response = await fetch(`/api/vacancies/${vacancyId}/fairness-reviews`, { cache: 'no-store', signal });
    if (signal?.aborted) return null;
    if ([401, 403, 404, 410].includes(response.status)) return { kind: 'denied' };
    if (!response.ok) return { kind: 'failed' };
    const value = parseVacancyReview(await response.json().catch(() => null), vacancyId, storeId);
    return signal?.aborted ? null : value ? { kind: 'ok', value } : { kind: 'failed' };
  } catch { return signal?.aborted ? null : { kind: 'failed' }; }
}

export function VacancyFairnessReview({ vacancyId, storeId }: { vacancyId: string; storeId: string }) {
  const [load, setLoad] = useState<Load>({ kind: 'loading' });
  const generation = useRef(0);
  const reload = useCallback(async () => {
    const current = ++generation.current;
    const value = await read(vacancyId, storeId);
    if (value && current === generation.current) setLoad(value);
  }, [vacancyId, storeId]);
  useEffect(() => {
    const controller = new AbortController();
    const current = ++generation.current;
    void read(vacancyId, storeId, controller.signal).then((value) => {
      if (value && current === generation.current) setLoad(value);
    });
    return () => { controller.abort(); generation.current += 1; };
  }, [vacancyId, storeId]);
  return (
    <section className="case-card" aria-label="직원 근무 요청 검토">
      <h2>직원 근무 요청 검토</h2>
      {load.kind === 'loading' ? <p role="status">요청을 확인하고 있습니다.</p>
        : load.kind === 'denied' ? <p role="alert">이 계정과 매장으로 요청을 볼 수 없습니다.</p>
          : load.kind === 'failed' ? <p role="alert">요청을 불러오지 못했습니다. <button className="button secondary" onClick={reload}>다시 확인</button></p>
            : <>
              <p>{displayDateTime(load.value.startAt)} ~ {displayDateTime(load.value.endAt)}</p>
              <p>직원의 개인 사유는 기본으로 공유하지 않습니다. 검토 기록은 근무표 확정이나 외부 발송을 수행하지 않습니다.</p>
              {load.value.items.length === 0 ? <p>직원의 검토 요청 기록이 없습니다.</p> : load.value.items.map((item, index) => (
                <section key={item.id} aria-label={`검토 요청 ${index + 1}`}>
                  <h3>검토 요청 {index + 1}</h3>
                  <p>접수: {displayDateTime(item.createdAt)}</p>
                  {item.outcome ? <p>{reviewOutcomeLabel[item.outcome]}</p>
                    : load.value.canReview ? <ReviewForm vacancyId={vacancyId} objectionId={item.id} outcomes={load.value.outcomes} onRecorded={reload} />
                      : <p>검토를 기록할 권한이 없습니다.</p>}
                </section>
              ))}
            </>}
    </section>
  );
}

function ReviewForm({ vacancyId, objectionId, outcomes, onRecorded }: { vacancyId: string; objectionId: string; outcomes: ReviewOutcome[]; onRecorded: () => Promise<void> }) {
  const [outcome, setOutcome] = useState<ReviewOutcome | ''>('');
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const [message, setMessage] = useState('');
  const pending = useRef<Command | null>(null);
  async function send(command: Command) {
    setBusy(true); setUncertain(false); setMessage(''); pending.current = command;
    try {
      const response = await fetch(`/api/vacancies/${vacancyId}/fairness-reviews`, {
        method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(command),
      });
      const value: unknown = await response.json().catch(() => null);
      const payload = value && typeof value === 'object' && 'payload' in value ? value.payload : null;
      if (response.ok && vacancyArtifactRecorded(value, 'fairness_review') && payload && typeof payload === 'object'
        && 'objection_id' in payload && payload.objection_id === command.objection_id
        && 'outcome' in payload && payload.outcome === command.outcome) {
        pending.current = null;
        setMessage('검토 결과를 기록했습니다. 근무표 확정과 외부 발송은 별도입니다.');
        await onRecorded();
      } else if ([400, 401, 403, 404, 409, 410, 422].includes(response.status)) {
        pending.current = null;
        setMessage('요청 또는 권한이 바뀌었습니다. 최신 상태를 확인한 뒤 다시 결정해 주세요.');
        await onRecorded();
      } else {
        setUncertain(true); setMessage('저장 결과를 확인하지 못했습니다. 같은 검토를 다시 보내 확인할 수 있습니다.');
      }
    } catch {
      setUncertain(true); setMessage('저장 결과를 확인하지 못했습니다. 같은 검토를 다시 보내 확인할 수 있습니다.');
    } finally { setBusy(false); }
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    if (busy || pending.current || !outcome || !reason.trim()) return;
    void send({ objection_id: objectionId, outcome, reason: reason.trim(),
      idempotency_key: `vacancy-review:${vacancyId}:${crypto.randomUUID()}` });
  }
  return (
    <form onSubmit={submit}>
      <fieldset disabled={busy || uncertain}>
        <legend>검토 결과를 선택해 주세요</legend>
        {outcomes.map((value) => (
          <label key={value}><input type="radio" name={`outcome-${objectionId}`} checked={outcome === value}
            onChange={() => setOutcome(value)} />{value === 'confirmed_fair' ? '기존 요청 유지' : '조정 필요'}</label>
        ))}
        <label htmlFor={`review-${objectionId}`}>검토 내용</label>
        <textarea id={`review-${objectionId}`} value={reason} onChange={(event) => setReason(event.target.value)} required maxLength={1000} />
        <button className="button primary" disabled={!outcome || !reason.trim()}>{busy ? '기록 중…' : '검토 결과 기록'}</button>
      </fieldset>
      {uncertain ? <button className="button secondary" type="button" disabled={busy} onClick={() => {
        if (pending.current && !busy) void send(pending.current);
      }}>같은 검토 다시 보내기</button> : null}
      {message ? <p role="status">{message}</p> : null}
    </form>
  );
}
