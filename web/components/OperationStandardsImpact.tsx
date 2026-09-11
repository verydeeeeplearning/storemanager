'use client';

import Link from 'next/link';
import { useEffect, useMemo, useState } from 'react';
import { displayDateTime } from '@/lib/display-date';
import { sessionLifecycleLabel } from '@/lib/operation-session';
import { memberLabel, parseAssignableMembers, type AssignableMember } from '@/lib/staff-tasks';
import type { ManualItem, ReplacementCommand, StandardReview } from '@/lib/operation-standards';
import styles from './OperationStandardsAuthor.module.css';

export function OperationStandardsImpact({ review, items, stores, disabled, onSwitch }: {
  review: StandardReview; items: readonly ManualItem[]; stores: readonly { id: string; name: string }[];
  disabled: boolean; onSwitch: (replacements: ReplacementCommand[], reason: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [reason, setReason] = useState('');
  const [members, setMembers] = useState<Record<string, AssignableMember[]> | null>(null);
  const [failure, setFailure] = useState(false);
  const [selected, setSelected] = useState<Record<string, Record<string, string>>>({});
  const [due, setDue] = useState<Record<string, string>>({});
  const eligible = useMemo(() => (review.sessionImpacts ?? []).filter((item) => item.replacementEligible), [review.sessionImpacts]);
  const scopes = useMemo(() => [...new Set(eligible.map((item) => item.storeId))], [eligible]);
  useEffect(() => {
    if (!editing && review.inFlightPolicy !== 'switch') return;
    const controller = new AbortController();
    void Promise.all(scopes.map(async (storeId) => {
      const response = await fetch(`/api/operations/assignable-members?storeId=${encodeURIComponent(storeId)}`, { cache: 'no-store', signal: controller.signal });
      const parsed = parseAssignableMembers(await response.json());
      if (!response.ok || !parsed) throw new Error('members unavailable');
      return [storeId, parsed] as const;
    })).then((values) => { if (!controller.signal.aborted) { setMembers(Object.fromEntries(values)); setFailure(false); } })
      .catch(() => { if (!controller.signal.aborted) setFailure(true); });
    return () => controller.abort();
  }, [editing, scopes, review.inFlightPolicy]);
  if (review.sessionImpacts === undefined) return null;
  const name = (id: string) => stores.find((store) => store.id === id)?.name ?? '매장 이름 확인 필요';
  const ready = members && reason.trim() && eligible.length > 0 && eligible.every((session) =>
    items.every((item) => members[session.storeId]?.some((person) => person.assigneeId === selected[session.sessionId]?.[item.itemId] && person.role === item.requiredRole))
    && (!due[session.sessionId] || Number.isFinite(Date.parse(due[session.sessionId]))));
  return <section aria-label="진행 중 점검 영향 검토">
    <h3>진행 중 점검 영향 검토</h3>
    <p>수신 대상 밖의 매장도 포함합니다. 이미 마감·취소된 점검은 전환하지 않습니다.</p>
    {review.sessionImpacts.length === 0 ? <p>현재 유지하거나 전환할 진행 중 점검이 없습니다.</p> : <ul className={styles.applications}>
      {review.sessionImpacts.map((session) => <li key={session.sessionId}>
        <strong>{name(session.storeId)} · {session.businessDate}</strong>
        <p>{sessionLifecycleLabel(session.lifecycle)} · 기준 버전 {session.declarationRef.split('@')[1]} · 기록 {session.sessionVersion}차</p>
        <p>{review.inFlightPolicy === 'switch' && session.replacementEligible ? '이전 기록을 취소하고 새 점검을 만듭니다.' : '시작할 때의 기준과 증빙을 유지합니다.'}</p>
        {!session.replacementEligible && <p>현재 이 매장에는 새 기준이 적용되지 않아 전환 대상에서 제외됩니다.</p>}
        <Link href={`/ops/sessions/${session.sessionId}?storeId=${encodeURIComponent(session.storeId)}`}>검토한 이전 점검 보기</Link>
      </li>)}
    </ul>}
    {review.inFlightPolicy === 'switch' ? <div>
      <p>확정할 전환 사유: {review.switchReason}</p>
      <p>새 점검은 예정 상태로 생성됩니다. 관리자가 시작한 뒤 직원이 수행하며, 이전 증빙은 복사하지 않습니다.</p>
      {review.replacements?.map((replacement) => {
        const store = review.sessionImpacts?.find((session) => session.sessionId === replacement.sessionId)?.storeId;
        return <div key={replacement.sessionId}>
          <p>{store ? name(store) : '매장 확인 필요'} · 새 담당자 {new Set(replacement.assignments.map((item) => item.assigneeId)).size}명 지정 · 마감 {displayDateTime(replacement.dueAt, { year: 'always' })}</p>
          {replacement.assignments.map((assignment) => {
            const person = store ? members?.[store]?.find((item) => item.assigneeId === assignment.assigneeId) : null;
            return <p key={assignment.itemId}>{items.find((item) => item.itemId === assignment.itemId)?.label}: {person ? memberLabel(person) : '담당자 이름 확인 중'}</p>;
          })}
        </div>;
      })}
    </div> : eligible.length > 0 && review.sessionImpactDigest && <>
      <button type="button" className="button secondary" disabled={disabled} onClick={() => setEditing(!editing)}>{editing ? '전환 입력 닫기' : '새 기준으로 전환할 점검 검토'}</button>
      {editing && <fieldset className={styles.item} disabled={disabled}>
        <legend>모든 전환 대상의 새 담당자 확인</legend>
        <p>이 입력만으로 전환되지 않습니다. 다시 검토한 결과를 발행해야 적용됩니다.</p>
        {failure ? <p role="alert">담당자 목록을 불러오지 못했습니다. 전환 입력을 닫았다가 다시 열어 주세요.</p> : !members ? <p role="status" aria-busy="true">매장별 담당자를 불러오고 있습니다.</p> : null}
        {eligible.map((session) => <fieldset className={styles.item} key={session.sessionId}>
          <legend>{name(session.storeId)} · {session.businessDate}</legend>
          {items.map((item) => <label className={styles.field} key={item.itemId}>
            {name(session.storeId)} {item.label} 새 담당자
            <select value={selected[session.sessionId]?.[item.itemId] ?? ''} onChange={(event) => setSelected((previous) => ({ ...previous, [session.sessionId]: { ...previous[session.sessionId], [item.itemId]: event.target.value } }))}>
              <option value="">담당자를 선택해 주세요</option>
              {(members?.[session.storeId] ?? []).filter((person) => person.role === item.requiredRole).map((person) => <option key={`${person.assigneeId}:${person.role}`} value={person.assigneeId}>{memberLabel(person)}</option>)}
            </select>
          </label>)}
          <p>기존 마감: {displayDateTime(session.dueAt, { year: 'always' })}</p>
          <label className={styles.field}>{name(session.storeId)} 새 마감 시각 (선택, 기기 시간대)
            <input type="datetime-local" value={due[session.sessionId] ?? ''} onChange={(event) => setDue((previous) => ({ ...previous, [session.sessionId]: event.target.value }))} />
          </label>
        </fieldset>)}
        <label className={styles.field}>전환 사유<textarea maxLength={1000} value={reason} onChange={(event) => setReason(event.target.value)} /></label>
        <button type="button" className="button" disabled={!ready || failure} onClick={() => onSwitch(eligible.map((session) => ({
          sessionId: session.sessionId, dueAt: due[session.sessionId] ? new Date(due[session.sessionId]).toISOString() : session.dueAt,
          assignments: items.map((item) => ({ itemId: item.itemId, assigneeId: selected[session.sessionId][item.itemId] })),
        })), reason)}>선택한 담당자로 전환 다시 검토</button>
      </fieldset>}
    </>}
  </section>;
}
