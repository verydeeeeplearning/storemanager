'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import { OperationInstructionPreview } from '@/components/OperationInstructionPreview';
import { parseSession } from '@/lib/operation-session';
import { isDistributionId } from '@/lib/operation-distributions';
import { explicitSessionCommand, parseEffectiveDeclaration, sessionCreationMessage,
  type EffectiveDeclaration, type ExplicitSessionCommand } from '@/lib/operation-scheduling';
import { memberLabel, parseAssignableMembers, type AssignableMember } from '@/lib/staff-tasks';
import styles from './InspectionSessionCreate.module.css';

type Load = { kind:'loading' } | { kind:'failed'; status:number } | { kind:'ok'; current:EffectiveDeclaration; members:AssignableMember[] };

export function InspectionSessionCreate({ storeId, storeName, businessDate, canAuthor = false }: { storeId:string; storeName:string; businessDate:string; canAuthor?:boolean }) {
  const [operationKind, setOperationKind] = useState<'open'|'close'>('open');
  const [day, setDay] = useState(businessDate);
  const [dueLocal, setDueLocal] = useState('');
  const [assignments, setAssignments] = useState<Record<string,string>>({});
  const [load, setLoad] = useState<Load>({ kind:'loading' });
  const [revision, setRevision] = useState(0);
  const [reviewed, setReviewed] = useState(false);
  const [busy, setBusy] = useState(false);
  const sending = useRef(false);
  const [uncertain, setUncertain] = useState<ExplicitSessionCommand|null>(null);
  const [message, setMessage] = useState<string|null>(null);
  const [conflict, setConflict] = useState(false);
  const [created, setCreated] = useState<string|null>(null);

  useEffect(() => {
    const controller = new AbortController();
    async function refresh() {
      setLoad({ kind:'loading' });
      try {
        const query = `storeId=${encodeURIComponent(storeId)}`;
        const [currentResponse, membersResponse] = await Promise.all([
          fetch(`/api/operations/declarations/effective?${query}&operationKind=${operationKind}`, { cache:'no-store', signal:controller.signal }),
          fetch(`/api/operations/assignable-members?${query}`, { cache:'no-store', signal:controller.signal }),
        ]);
        if (controller.signal.aborted) return;
        if (!currentResponse.ok || !membersResponse.ok) {
          setLoad({ kind:'failed', status:!currentResponse.ok ? currentResponse.status : membersResponse.status }); return;
        }
        const current = parseEffectiveDeclaration(await currentResponse.json().catch(() => null), storeId, operationKind);
        const members = parseAssignableMembers(await membersResponse.json().catch(() => null));
        if (controller.signal.aborted) return;
        setLoad(current && members ? { kind:'ok', current, members } : { kind:'failed', status:502 });
      } catch { if (!controller.signal.aborted) setLoad({ kind:'failed', status:502 }); }
    }
    void refresh();
    return () => controller.abort();
  }, [storeId, operationKind, revision]);

  function invalidate() { setReviewed(false); setMessage(null); }
  function reload() {
    if (busy || uncertain) return;
    invalidate(); setConflict(false); setAssignments({}); setRevision((value) => value + 1);
  }
  function command(): ExplicitSessionCommand|null {
    if (load.kind !== 'ok' || load.current.schedulingAvailability !== 'available' || !load.current.declaration || !dueLocal) return null;
    const declaration = load.current.declaration;
    const due = new Date(dueLocal);
    if (!Number.isFinite(due.getTime())) return null;
    const selected = declaration.items.map((item) => ({ itemId:item.itemId, assigneeId:assignments[item.itemId] ?? '' }));
    if (!declaration.items.every((item) => load.members.some((person) => person.assigneeId === assignments[item.itemId] && person.role === item.requiredRole))) return null;
    return explicitSessionCommand({ storeId, operationKind, businessDate:day, dueAt:due.toISOString(),
      templateVersion:Number(declaration.declarationRef.split('@')[1]), declarationRef:declaration.declarationRef,
      expectedContentSha256:declaration.contentSha256, assignments:selected });
  }
  async function submit(body: ExplicitSessionCommand) {
    if (sending.current) return;
    sending.current = true; setBusy(true); setMessage(null);
    try {
      const response = await fetch('/api/operations/sessions', { method:'POST', headers:{ 'content-type':'application/json' }, body:JSON.stringify(body) });
      const payload:unknown = await response.json().catch(() => null);
      if (response.ok) {
        const result = parseSession(payload);
        if (!result || !isDistributionId(result.sessionId) || !Number.isSafeInteger(result.version) || result.version < 1
          || result.storeId !== body.storeId || result.declaration?.declarationRef !== body.declarationRef
          || result.declaration.contentSha256 !== body.expectedContentSha256
          || result.businessDate !== body.businessDate || !result.dueAt
          || Date.parse(result.dueAt) !== Date.parse(body.dueAt)
          || result.items.length !== body.assignments.length
          || !body.assignments.every((assignment) => result.items.some((item) => item.itemId === assignment.itemId && item.assigneeId === assignment.assigneeId))) {
          setUncertain(body); setMessage(sessionCreationMessage(502)); return;
        }
        setCreated(result.sessionId); setUncertain(null); return;
      }
      setMessage(sessionCreationMessage(response.status)); setReviewed(false);
      if (response.status === 409) setConflict(true);
      setUncertain(response.status >= 500 ? body : null);
    } catch { setUncertain(body); setMessage(sessionCreationMessage(0)); }
    finally { sending.current = false; setBusy(false); }
  }

  const locked = busy || uncertain !== null || created !== null;
  const current = load.kind === 'ok' ? load.current : null;
  const declaration = current?.declaration ?? null;
  const ready = command();
  return <section className={`staff-card ${styles.layout}`} aria-labelledby="create-inspection-heading">
    <h2 className="section-title" id="create-inspection-heading">기준으로 점검 만들기</h2>
    <p>점검할 매장: {storeName}</p>
    <label className={styles.field}>점검 종류<select value={operationKind} disabled={locked} onChange={(event) => { invalidate(); setConflict(false); setAssignments({}); setOperationKind(event.target.value as 'open'|'close'); }}>
      <option value="open">개점 점검</option><option value="close">마감 점검</option>
    </select></label>
    {load.kind === 'loading' ? <p role="status" aria-busy="true" className="surface-state--busy">현재 기준과 담당자를 불러오는 중입니다.</p> : load.kind === 'failed' ? <p role="alert">{load.status === 403 || load.status === 401 || load.status === 503 ? sessionCreationMessage(load.status) : '현재 기준과 담당자를 확인하지 못했습니다. 기준이 없는 것으로 처리하지 않습니다.'}</p> : null}
    {current?.schedulingAvailability === 'no_effective_declaration' ? <p>현재 적용할 점검 기준이 없습니다.</p> : null}
    {declaration && current ? <>
      <p>{current.layer === 'brand' ? '브랜드 공통 기준' : current.overridden ? '브랜드 기준을 덮는 매장 예외 기준' : '매장 기준'} · 버전 {declaration.declarationRef.split('@')[1]}</p>
      <p>현재 발효 기준입니다. 새 점검을 만들 때 기준과 내용이 다시 일치하는지 확인합니다.</p>
      <OperationInstructionPreview declaration={declaration} title="새 점검에 적용할 기준" />
      {current.schedulingAvailability === 'gate_evaluation_unavailable' ? <p role="alert">조건 평가가 연결되지 않아 이 기준으로 점검을 만들 수 없습니다. 조건 충족이나 위반으로 판정한 결과가 아닙니다.</p> : <>
        <div className={styles.controls}>
          <label className={styles.field}>영업일<input type="date" value={day} disabled={locked} onChange={(event) => { invalidate(); setDay(event.target.value); }} /></label>
          <label className={styles.field}>마감 시각 (현재 기기의 시간대)<input type="datetime-local" value={dueLocal} disabled={locked} onChange={(event) => { invalidate(); setDueLocal(event.target.value); }} /></label>
        </div>
        {declaration.items.map((item) => <label className={styles.field} key={item.itemId}>{item.label} 담당자
          <select value={assignments[item.itemId] ?? ''} disabled={locked} onChange={(event) => { invalidate(); setAssignments((old) => ({ ...old, [item.itemId]:event.target.value })); }}>
            <option value="">담당자를 선택하세요</option>
            {load.kind === 'ok' ? load.members.filter((person) => person.role === item.requiredRole).map((person) => <option key={person.assigneeId} value={person.assigneeId}>{memberLabel(person)}</option>) : null}
          </select>
        </label>)}
        {load.kind === 'ok' && declaration.items.some((item) => !load.members.some((person) => person.role === item.requiredRole)) ? <p>필요한 역할의 담당자가 없습니다. 매장 구성원과 역할을 확인해 주세요.</p> : null}
        <label className={styles.review}><input type="checkbox" checked={reviewed} disabled={locked || conflict || !ready} onChange={(event) => setReviewed(event.target.checked)} />매장·기준 버전·항목·담당자와 마감 시각을 확인했습니다.</label>
        {uncertain ? <button className="button" disabled={busy} onClick={() => void submit(uncertain)}>같은 요청으로 결과 다시 확인</button>
          : <button className="button" disabled={locked || conflict || !reviewed || !ready} onClick={() => { if (ready) void submit(ready); }}>이 기준으로 점검 생성</button>}
      </>}
    </> : null}
    {message ? <p role="alert">{message}</p> : null}
    {created ? <p role="status">점검을 만들었습니다. <Link href={`/ops/sessions/${created}`}>생성한 점검 열기</Link></p> : null}
    {!created ? <button className="button secondary" disabled={locked} onClick={reload}>현재 기준 다시 확인</button> : null}
    {canAuthor ? <Link href="/ops/standards">본사 점검 기준 관리</Link> : null}
  </section>;
}
