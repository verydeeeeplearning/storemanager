'use client';

import { useEffect, useRef, useState } from 'react';

import { dayLabel, shiftLabel } from '@/lib/staff-schedule';
import {
  parseParticipantPublications, parseScheduleAcknowledgement,
  type ParticipantPublication,
} from '@/lib/schedule-acknowledgement';
import { ScheduleObjectionForm } from '@/components/ScheduleObjectionForm';
import { parseObjections, type ScheduleObjectionView } from '@/lib/schedule-objections';

type Load = { kind: 'loading' } | { kind: 'failed' } | { kind: 'denied' } | { kind: 'ready'; context: string; items: readonly ParticipantPublication[] };
type Command = { expected_draft_version: number; expected_content_sha256: string; idempotency_key: string };

export function ScheduleParticipantAcknowledgement({ storeId, dateFrom, dateTo }: {
  storeId: string; dateFrom: string; dateTo: string;
}) {
  const context = `${storeId}:${dateFrom}:${dateTo}`;
  const current = useRef(context);
  current.current = context;
  const [load, setLoad] = useState<Load>({ kind: 'loading' });
  const [reload, setReload] = useState(0);
  const [saving, setSaving] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const commands = useRef(new Map<string, Command>());
  const pending = useRef<AbortController | null>(null);
  const [objections, setObjections] = useState<readonly ScheduleObjectionView[]>([]);

  // 내 이견과 점주 답변. 못 읽어도 확인 화면은 그대로 쓸 수 있어 조용히 비워 둔다.
  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const response = await fetch(`/api/schedules/objections/me?storeId=${encodeURIComponent(storeId)}`, {
          cache: 'no-store', signal: controller.signal,
        });
        const parsed = response.ok ? parseObjections(await response.json().catch(() => null)) : null;
        if (!controller.signal.aborted) setObjections(parsed ?? []);
      } catch { if (!controller.signal.aborted) setObjections([]); }
    })();
    return () => controller.abort();
  }, [storeId, reload]);

  useEffect(() => {
    const controller = new AbortController();
    setLoad({ kind: 'loading' }); setFailure(null); setSaving(null); setConflict(false);
    const query = new URLSearchParams({ storeId, dateFrom, dateTo });
    void (async () => {
      try {
        const response = await fetch(`/api/schedules/confirmations/me?${query}`, { cache: 'no-store', signal: controller.signal });
        if (controller.signal.aborted || current.current !== context) return;
        if (response.status === 401 || response.status === 403) { setLoad({ kind: 'denied' }); return; }
        if (!response.ok) { setLoad({ kind: 'failed' }); return; }
        const items = parseParticipantPublications(await response.json().catch(() => null), storeId);
        if (controller.signal.aborted || current.current !== context) return;
        setLoad(items ? { kind: 'ready', context, items } : { kind: 'failed' });
      } catch { if (!controller.signal.aborted && current.current === context) setLoad({ kind: 'failed' }); }
    })();
    return () => { controller.abort(); pending.current?.abort(); };
  }, [storeId, dateFrom, dateTo, context, reload]);

  async function acknowledge(target: ParticipantPublication) {
    if (pending.current?.signal.aborted === false || conflict || saving || target.acknowledgement || current.current !== context) return;
    const key = `${context}:${target.confirmationId}:${target.draftVersion}:${target.contentSha256}`;
    let command = commands.current.get(key);
    if (!command) {
      command = { expected_draft_version: target.draftVersion,
        expected_content_sha256: target.contentSha256, idempotency_key: crypto.randomUUID() };
      commands.current.set(key, command);
    }
    const controller = new AbortController(); pending.current = controller;
    setSaving(target.confirmationId); setFailure(null);
    try {
      const response = await fetch(`/api/schedules/confirmations/${target.confirmationId}/acknowledgements/me`, {
        method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(command), signal: controller.signal,
      });
      if (controller.signal.aborted || current.current !== context) return;
      if (response.status === 401 || response.status === 403) { setLoad({ kind: 'denied' }); return; }
      if (response.status === 409) { setConflict(true); setFailure('근무표나 확인 권한이 바뀌었습니다. 현재 내용을 다시 불러와 주세요.'); return; }
      if (!response.ok) { setFailure('내용 확인을 저장하지 못했습니다. 같은 확인을 다시 시도할 수 있습니다.'); return; }
      const receipt = parseScheduleAcknowledgement(await response.json().catch(() => null), target);
      if (controller.signal.aborted || current.current !== context) return;
      if (!receipt) { setFailure('확인 결과를 검증하지 못했습니다. 같은 확인을 다시 시도할 수 있습니다.'); return; }
      setLoad((previous) => previous.kind === 'ready' ? { ...previous, items: previous.items.map((item) =>
        item.confirmationId === target.confirmationId && item.contentSha256 === target.contentSha256
          ? { ...item, acknowledgement: receipt } : item) } : previous);
    } catch {
      if (!controller.signal.aborted && current.current === context) setFailure('확인 결과를 받지 못했습니다. 같은 확인을 다시 시도할 수 있습니다.');
    } finally {
      if (pending.current === controller) pending.current = null;
      if (!controller.signal.aborted && current.current === context) setSaving(null);
    }
  }

  const view = load.kind === 'ready' && load.context !== context ? { kind: 'loading' } as const : load;
  if (view.kind === 'ready' && view.items.length === 0) return null;
  return <section className="staff-card" aria-label="확정 근무표 내용 확인">
    <h2 className="staff-card-title">확정 근무표 내용 확인</h2>
    {view.kind === 'loading' ? <p role="status" aria-busy="true">확인할 근무표를 불러오는 중입니다.</p>
      : view.kind === 'denied' ? <p className="shell-warn">현재 계정으로 근무표 내용을 확인할 수 없습니다.</p>
      : view.kind === 'failed' ? <p className="shell-warn">근무표 확인 상태를 불러오지 못했습니다.</p>
      : view.items.map((target) => <article key={target.confirmationId} className="support-thread">
        <b>{dayLabel(target.weekStart)} 주 · 확정 버전 {target.draftVersion}</b>
        {target.ownShifts.length === 0 ? <p>이 버전에는 배정된 근무가 없습니다.</p>
          : <ul className="gate-list">{target.ownShifts.map((shift) => <li key={shift.assignmentId}>
            {dayLabel(shift.startAt)} · {shiftLabel({ shiftId: shift.assignmentId, ...shift })}
            {shift.breakMinutes > 0 ? ` · 휴게 ${shift.breakMinutes}분` : ''}{shift.role ? ` · ${shift.role}` : ''}
          </li>)}</ul>}
        {target.acknowledgement ? <p role="status">이 버전의 근무 내용을 확인했습니다.</p>
          : <button className="button primary" disabled={saving !== null || conflict} onClick={() => void acknowledge(target)}>
            {saving === target.confirmationId ? '내용 확인 저장 중…' : '이 근무표 내용 확인'}
          </button>}
        <ScheduleObjectionForm
          publication={target}
          existing={objections.filter((item) => item.cycleId === target.cycleId)}
          onSaved={(saved) => setObjections((previous) => [saved, ...previous.filter((item) => item.objectionId !== saved.objectionId)])}
        />
      </article>)}
    {failure ? <p role="alert" className="shell-warn">{failure}</p> : null}
    {view.kind === 'failed' || failure ? <button className="button secondary" onClick={() => setReload((count) => count + 1)}>현재 확인 상태 다시 불러오기</button> : null}
  </section>;
}
