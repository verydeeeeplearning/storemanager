'use client';

import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';

import { koreaTimestamp } from '@/lib/attendance-history';

import { displayDateTime } from '@/lib/display-date';
import { reviewOutcomeLabel } from '@/lib/vacancy-review';
import { parsePartialAvailability, parseStaffVacancy, vacancyArtifactRecorded, type StaffVacancyRequest, type VacancyResponse } from '@/lib/staff-vacancy';

type Load = { kind: 'loading' } | { kind: 'denied' | 'failed' } | { kind: 'ok'; data: StaffVacancyRequest };
type Command = { vacancyId: string; operation: 'responses' | 'withdrawals' | 'objections'; artifactKind: string; body: Record<string, unknown> };
const labels: Record<VacancyResponse, string> = { available: '가능', partially_available: '일부 시간 가능', unavailable: '불가', question: '시간 확인 필요' };
const responseLabels: Record<StaffVacancyRequest['responseState'], string> = {
  not_responded: '아직 응답하지 않았습니다', available: '가능으로 응답했습니다',
  partially_available: '일부 시간 가능으로 응답했습니다',
  unavailable: '불가로 응답했습니다', question: '시간 확인을 요청했습니다', withdrawn: '지원 응답을 철회했습니다',
};
const objectionLabels: Record<StaffVacancyRequest['objectionState'], string> = {
  none: '검토 요청 기록이 없습니다', pending: '검토 요청이 기록되어 있습니다', reviewed: '검토 결과가 기록되어 있습니다',
};

async function loadVacancy(vacancyId: string, signal?: AbortSignal): Promise<Load | null> {
  try {
    const response = await fetch(`/api/vacancies/${vacancyId}/me`, { cache: 'no-store', signal });
    if (signal?.aborted) return null;
    if ([401, 403, 404, 410].includes(response.status)) return { kind: 'denied' };
    if (!response.ok) return { kind: 'failed' };
    const data = parseStaffVacancy(await response.json().catch(() => null), vacancyId);
    return signal?.aborted ? null : data ? { kind: 'ok', data } : { kind: 'failed' };
  } catch {
    return signal?.aborted ? null : { kind: 'failed' };
  }
}

export function StaffAvailabilityReply({ vacancyId }: { vacancyId: string }) {
  const [load, setLoad] = useState<Load>({ kind: 'loading' });
  const [busy, setBusy] = useState(false);
  const [partial, setPartial] = useState<{ vacancyId: string; start: string; end: string } | null>(null);
  const [message, setMessage] = useState('');
  const [uncertainCommand, setUncertainCommand] = useState<Pick<Command, 'vacancyId' | 'operation'> | null>(null);
  const uncertain = uncertainCommand?.vacancyId === vacancyId;
  const pending = useRef<Command | null>(null);
  const readGeneration = useRef(0);
  const request = load.kind === 'ok' && load.data.vacancyId === vacancyId ? load.data : null;

  const reload = useCallback(async () => {
    const generation = ++readGeneration.current;
    const result = await loadVacancy(vacancyId);
    if (result && generation === readGeneration.current) setLoad(result);
  }, [vacancyId]);

  useEffect(() => {
    const controller = new AbortController();
    const generation = ++readGeneration.current;
    void loadVacancy(vacancyId, controller.signal).then((result) => {
      if (result && generation === readGeneration.current) setLoad(result);
    });
    return () => { controller.abort(); readGeneration.current += 1; };
  }, [vacancyId]);

  async function send(command: Command) {
    if (busy || command.vacancyId !== vacancyId) return;
    const isObjection = command.operation === 'objections';
    const unknownMessage = isObjection
      ? '저장 결과를 확인하지 못했습니다. 같은 검토 요청을 다시 보내 확인할 수 있습니다.'
      : '저장 결과를 확인하지 못했습니다. 같은 응답을 다시 보내 확인할 수 있습니다.';
    setBusy(true); setUncertainCommand(null); setMessage(''); pending.current = command;
    try {
      const response = await fetch(`/api/vacancies/${vacancyId}/${command.operation}/me`, {
        method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(command.body),
      });
      const data: unknown = await response.json().catch(() => null);
      if (response.ok && vacancyArtifactRecorded(data, command.artifactKind)) {
        pending.current = null;
        setMessage(isObjection
          ? '검토 요청이 기록되었습니다. 근무표 변경이나 검토 처리 완료를 뜻하지 않습니다.'
          : '응답이 기록되었습니다. 근무표 확정이나 외부 연락 완료를 뜻하지 않습니다.');
        await reload();
      } else if ([400, 401, 403, 404, 409, 410, 422].includes(response.status)) {
        pending.current = null;
        setMessage(response.status === 409
          ? '요청 상태가 바뀌었습니다. 최신 상태를 확인한 뒤 다시 결정해 주세요.'
          : isObjection ? '검토 요청을 기록하지 못했습니다. 현재 계정과 요청 상태를 확인해 주세요.'
            : '응답을 기록하지 못했습니다. 현재 계정과 요청 상태를 확인해 주세요.');
        await reload();
      } else {
        setUncertainCommand({ vacancyId: command.vacancyId, operation: command.operation });
        setMessage(unknownMessage);
      }
    } catch {
      setUncertainCommand({ vacancyId: command.vacancyId, operation: command.operation });
      setMessage(unknownMessage);
    } finally { setBusy(false); }
  }

  function reply(response: VacancyResponse) {
    if (!request?.actions.includes('submit_response') || !request.options.includes(response) || pending.current) return;
    if (response === 'partially_available') { setPartial({ vacancyId, start: '', end: '' }); return; }
    setPartial(null);
    void send({ vacancyId, operation: 'responses', artifactKind: 'candidate_response', body: {
      response, idempotency_key: `vacancy-self:${vacancyId}:${crypto.randomUUID()}`,
    } });
  }

  const partialInput = partial?.vacancyId === vacancyId ? partial : null;
  function instant(input: string): string | null {
    if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(input)) return null;
    const value = koreaTimestamp(input.slice(0, 10), input.slice(11));
    return value && Number.isFinite(Date.parse(value)) ? new Date(value).toISOString() : null;
  }
  const partialStart = partialInput ? instant(partialInput.start) : null;
  const partialEnd = partialInput ? instant(partialInput.end) : null;
  const partialWindow = partialStart && partialEnd && request
    && parsePartialAvailability([{ start_at: partialStart, end_at: partialEnd }], request.startAt, request.endAt);
  function submitPartial(event: FormEvent) {
    event.preventDefault();
    if (busy || pending.current || !partialWindow || !request?.actions.includes('submit_response')
      || !request.options.includes('partially_available')) return;
    void send({ vacancyId, operation: 'responses', artifactKind: 'candidate_response', body: {
      response: 'partially_available', available_windows: [{ start_at: partialStart, end_at: partialEnd }],
      idempotency_key: `vacancy-self:${vacancyId}:${crypto.randomUUID()}`,
    } });
  }

  function requestReview() {
    if (!request?.actions.includes('submit_objection') || pending.current) return;
    void send({ vacancyId, operation: 'objections', artifactKind: 'employee_objection', body: {
      reason: '근무 요청 검토를 요청합니다.', idempotency_key: `vacancy-self:${vacancyId}:${crypto.randomUUID()}`,
    } });
  }

  return (
    <section className="staff-card" aria-label="내 대체근무 응답">
      <h2 className="staff-card-title">내 대체근무 응답</h2>
      {message ? <p role="status">{message}</p> : null}
      {load.kind === 'denied' ? <p role="alert">이 계정으로 요청을 볼 수 없습니다. 직원 계정과 매장, 요청 상태를 확인해 주세요.</p>
        : load.kind === 'failed' ? <p role="alert">요청을 확인하지 못했습니다. 근무 요청이 없는 뜻은 아닙니다. <button className="button secondary" onClick={() => void reload()}>다시 확인</button></p>
          : !request ? <p role="status" aria-busy="true">내 요청을 확인하고 있습니다.</p>
            : <>
              <p>{displayDateTime(request.startAt)} – {displayDateTime(request.endAt)}</p>
              {request.contactMessages.map((contact) => <article key={contact.id} className="staff-contact-message">
                <h3>{contact.phase === 'initial' ? contact.senderLabel : '점주 추가 확인 요청'}</h3>
                <p className="staff-contact-body">{contact.message}</p>
                <p className="reg-hint">게시: {displayDateTime(contact.publishedAt)}</p>
              </article>)}
              <p>{responseLabels[request.responseState]}</p>
              {request.availableWindows.map((window, index) => <p key={index}>가능 시간: {displayDateTime(window.startAt)} – {displayDateTime(window.endAt)}</p>)}
              <p>{objectionLabels[request.objectionState]}</p>
              {request.reviewOutcome ? <p>{reviewOutcomeLabel[request.reviewOutcome]}</p> : null}
              <p className="reg-hint">응답과 검토 요청을 기록합니다. 개인 사유를 입력할 필요는 없습니다. 가능 응답도 근무표 확정과는 별개입니다.</p>
              {partialInput && request.actions.includes('submit_response') && request.options.includes('partially_available') ? <form onSubmit={submitPartial}>
                <p className="reg-hint">한국 시간 기준입니다. 요청 시간 안에서 가능한 일부 시간을 입력해 주세요.</p>
                <label>가능 시작<input type="datetime-local" value={partialInput.start} disabled={busy || uncertain}
                  onChange={(event) => setPartial({ ...partialInput, start: event.target.value })} /></label>
                <label>가능 종료<input type="datetime-local" value={partialInput.end} disabled={busy || uncertain}
                  onChange={(event) => setPartial({ ...partialInput, end: event.target.value })} /></label>
                <button className="button primary" type="submit" disabled={busy || uncertain || !partialWindow}>일부 가능 시간 기록</button>
              </form> : null}
              <div className="tbl-act">
                {request.actions.includes('submit_response') ? request.options.map((option) => (
                  <button key={option} className="button secondary" disabled={busy || uncertain} onClick={() => reply(option)}>{labels[option]}</button>
                )) : null}
                {request.actions.includes('withdraw_response') ? <button className="button secondary" disabled={busy || uncertain} onClick={() => {
                  if (pending.current) return;
                  void send({ vacancyId, operation: 'withdrawals', artifactKind: 'withdrawal', body: {
                    reason: '지원 응답을 철회합니다.', idempotency_key: `vacancy-self:${vacancyId}:${crypto.randomUUID()}`,
                  } });
                }}>지원 응답 철회</button> : null}
                {request.actions.includes('submit_objection') ? <button className="button secondary" disabled={busy || uncertain} onClick={requestReview}>근무 요청 검토 요청</button> : null}
                {uncertain ? <button className="button primary" disabled={busy} onClick={() => {
                  if (pending.current) void send(pending.current);
                }}>{uncertainCommand?.operation === 'objections' ? '같은 검토 요청 다시 보내기' : '같은 응답 다시 보내기'}</button> : null}
              </div>
            </>}
    </section>
  );
}
