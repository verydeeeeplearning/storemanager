'use client';

import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';
import { QuestionAnswer } from './ManagerQuestionsPanel';
import { displayDateTime } from '@/lib/display-date';
import { parseTaskFeedback, type TaskFeedback } from '@/lib/manager-task-feedback';

async function read(storeId: string, caseId?: string, signal?: AbortSignal) {
  try {
    const query = new URLSearchParams({ store_id: storeId, ...(caseId ? { case_id: caseId } : {}) });
    const response = await fetch(`/api/manager/feedback?${query}`, { cache: 'no-store', signal });
    return { status: response.status, items: response.ok ? parseTaskFeedback(await response.json(), storeId, caseId) : null };
  } catch { return { status: 0, items: null }; }
}

export function ManagerTaskFeedbackPanel({ store, caseId, onSelect, onItems, excludeNoteIds, selectionDisabled }: {
  store: { id: string; name: string } | null; caseId?: string; onSelect?: (item: TaskFeedback) => void;
  onItems?: (items: TaskFeedback[]) => void; excludeNoteIds?: readonly string[]; selectionDisabled?: boolean;
}) {
  return store ? <CurrentFeedback key={`${store.id}:${caseId ?? ''}`} store={store} caseId={caseId} onSelect={onSelect} onItems={onItems} excludeNoteIds={excludeNoteIds} selectionDisabled={selectionDisabled} /> : null;
}
function CurrentFeedback({ store, caseId, onSelect, onItems, excludeNoteIds, selectionDisabled }: {
  store: { id: string; name: string }; caseId?: string; onSelect?: (item: TaskFeedback) => void;
  onItems?: (items: TaskFeedback[]) => void; excludeNoteIds?: readonly string[]; selectionDisabled?: boolean;
}) {
  const [items, setItems] = useState<TaskFeedback[]>([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(true);
  const apply = useCallback((result: Awaited<ReturnType<typeof read>>) => {
      setItems(result.items ?? []);
      setError(result.items ? '' : result.status === 401 || result.status === 403
        ? '현재 계정으로 이 매장의 의견 요청을 확인할 수 없습니다.' : '의견 요청을 불러오지 못했습니다. 다시 확인해 주세요.');
      setBusy(false);
  }, []);
  useEffect(() => { onItems?.(items); }, [items, onItems]);
  useEffect(() => {
    if (!items.length) return;
    const expiry = Math.min(...items.map((item) => Date.parse(item.expires_at)));
    const timer = setTimeout(() => setItems((current) => current.filter((item) => Date.parse(item.expires_at) > Date.now())),
      Math.min(2147483647, Math.max(0, expiry - Date.now())));
    return () => clearTimeout(timer);
  }, [items]);
  const load = useCallback(async () => { setBusy(true); setError(''); apply(await read(store.id, caseId)); }, [apply, store.id, caseId]);
  useEffect(() => { const controller = new AbortController();
    void read(store.id, caseId, controller.signal).then((result) => { if (!controller.signal.aborted) apply(result); });
    return () => controller.abort(); }, [apply, store.id, caseId]);
  const visible = items.filter((item) => !excludeNoteIds?.includes(item.note_id));
  if (!busy && !error && visible.length === 0) return null;
  return <section className="manager-panel" aria-label="산출물 의견 요청" aria-busy={busy}>
    <div className="mgr-questions-heading"><h3>의견을 기다리는 산출물</h3>
      <button type="button" className="button secondary" disabled={busy} onClick={() => void load()}>다시 확인</button></div>
    {busy && <p role="status">의견 요청을 확인하고 있습니다.</p>}
    {error && <p role="alert">{error}</p>}
    <ul className="manager-work-list">{visible.map((item) => <li key={item.note_id}>
      <details open><summary>확인한 산출물</summary>
        <p className="reg-hint">{displayDateTime(item.artifact_created_at)}에 기록한 결과</p>
        <div className="mgr-reply-preview" tabIndex={0} role="region" aria-label="의견을 받을 산출물">{item.artifact_body}</div>
      </details>
      <p style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{item.body}</p>
      <p className="reg-hint">{displayDateTime(item.created_at)} · 대화하며 진행 중인 업무</p>
      <p>의견을 남기면 같은 업무를 이어갑니다. 알아서 진행으로 바꾸면 이 의견 대기를 해소할 수 있습니다.</p>
      {onSelect ? <button type="button" className="button" disabled={selectionDisabled} onClick={() => onSelect(item)}>이 산출물에 의견 남기기</button>
        : <QuestionAnswer question={item} feedback={{ artifact_ref: item.artifact_ref,
          expected_interaction_version: item.interaction_version }} onAnswered={load}
          onDenied={() => { setItems([]); setError('현재 의견 요청 권한을 다시 확인해 주세요.'); }} />}
      <Link href={`/cases/${encodeURIComponent(item.case_id)}?from=manager`}>산출물이 있는 업무 보기</Link>
    </li>)}</ul>
  </section>;
}
