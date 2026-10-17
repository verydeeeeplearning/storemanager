'use client';

import Link from 'next/link';
import { useCallback, useEffect, useRef, useState } from 'react';
import { displayDateTime } from '@/lib/display-date';
import { parseManagerQuestions, parseQuestionReply, type ManagerQuestion } from '@/lib/manager-questions';
import { useUnsavedGuard } from '@/lib/use-unsaved-guard';

type Store = { id: string; name: string };
async function readQuestions(storeId: string) {
  try {
    const response = await fetch(`/api/manager/questions?store_id=${encodeURIComponent(storeId)}`, { cache: 'no-store' });
    return { ok: response.ok, status: response.status, payload: await response.json().catch(() => null) };
  } catch { return { ok: false, status: 0, payload: null }; }
}
function failed(status: number): string {
  if (status === 401) return '다시 로그인한 뒤 점주 질문을 확인해 주세요.';
  if (status === 403) return '현재 매장과 계정의 질문 확인 권한이 없습니다.';
  if (status === 404) return '현재 확인할 점주 질문을 찾을 수 없습니다.';
  if (status === 503) return '점주 질문을 불러올 준비가 되지 않았습니다. 잠시 뒤 다시 확인해 주세요.';
  return '점주 질문을 불러오지 못했습니다. 다시 확인해 주세요.';
}

export function ManagerQuestionsPanel({ store }: { store: Store | null }) {
  return store ? <CurrentQuestions key={store.id} store={store} /> : null;
}
function CurrentQuestions({ store }: { store: Store }) {
  const [items, setItems] = useState<ManagerQuestion[]>([]);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const requestId = useRef(0);
  const apply = useCallback((result: Awaited<ReturnType<typeof readQuestions>>, current: number) => {
    if (requestId.current !== current) return;
    const next = result.ok ? parseManagerQuestions(result.payload, store.id) : null;
    setItems(next ?? []); setError(next ? null : failed(result.status)); setBusy(false);
  }, [store.id]);
  useEffect(() => {
    const current = ++requestId.current;
    void readQuestions(store.id).then((result) => apply(result, current));
    return () => { requestId.current += 1; };
  }, [store.id, apply]);
  async function refresh() {
    setBusy(true); setError(null);
    const current = ++requestId.current;
    apply(await readQuestions(store.id), current);
  }
  function denied(status: number) { setItems([]); setNotice(null); setError(failed(status)); }
  async function answered() {
    setNotice('답변을 기록했습니다. 이 업무를 다시 확인하도록 요청했습니다.');
    await refresh();
  }
  return <section className="manager-panel" aria-label="현재 점주 질문" aria-busy={busy}>
    <h3>{store.name} 점주 질문</h3>
    <button type="button" className="button secondary" disabled={busy} onClick={() => void refresh()}>
      점주 질문 다시 확인하기
    </button>
    {busy && <p role="status">점주 질문을 확인하고 있습니다.</p>}
    {error && <p role="alert">{error}</p>}
    {notice && !error && <p role="status">{notice}</p>}
    {!busy && !error && items.length === 0 && <p className="reg-hint">현재 판단을 기다리는 점주 질문이 없습니다.</p>}
    {items.length > 0 && <>
      <p>아래 질문에 답하면 같은 업무를 다시 확인합니다.</p>
      <p className="reg-hint">새 대화는 별도 요청으로 접수됩니다.</p>
      <ul className="manager-work-list">{items.map((item) => <li key={item.note_id}>
        <p>이 업무는 점주님의 판단을 기다리고 있습니다.</p>
        {item.conflicting_instructions && <p role="note"><strong>지시가 서로 달라 확인이 필요합니다.</strong></p>}
        <p style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{item.body}</p>
        <p className="reg-hint">질문 시각 · {displayDateTime(item.created_at)}</p>
        <QuestionAnswer question={item} onAnswered={answered} onDenied={denied} />
        <Link href={item.href}>질문이 있는 업무 보기</Link>
      </li>)}</ul>
    </>}
  </section>;
}

function QuestionAnswer({ question, onAnswered, onDenied }: {
  question: ManagerQuestion; onAnswered: () => Promise<void>; onDenied: (status: number) => void;
}) {
  const [draft, setDraft] = useState('');
  const [pending, setPending] = useState<{ body: string; idempotency_key: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [blocked, setBlocked] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);
  useUnsavedGuard(Boolean(draft.trim() || pending));
  const valid = Boolean(draft.trim()) && new TextEncoder().encode(draft.trim()).length <= 2000;
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (busy || blocked || (!pending && !valid)) return;
    const mutation = pending ?? { body: draft.trim(), idempotency_key: crypto.randomUUID() };
    setPending(mutation); setBusy(true); setError(null);
    const controller = new AbortController(); request.current = controller;
    try {
      const response = await fetch(`/api/manager/questions/${question.note_id}/reply`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, cache: 'no-store', signal: controller.signal,
        body: JSON.stringify({ store_id: question.store_id, ...mutation }),
      });
      const raw: unknown = await response.json().catch(() => null);
      if (controller.signal.aborted) return;
      if (response.status === 401 || response.status === 403) {
        setDraft(''); setPending(null); onDenied(response.status); return;
      }
      if (response.ok && parseQuestionReply(raw, question)) {
        setDraft(''); setPending(null); await onAnswered(); return;
      }
      if (response.status === 409) {
        setBlocked(true); setError('질문 상태가 바뀌었습니다. 점주 질문을 다시 확인해 주세요.');
      } else if (response.status === 400 || response.status === 422) {
        setPending(null); setError('답변이 접수되지 않았습니다. 길이를 확인하고 연락처·비밀번호를 빼고 다시 보내 주세요.');
      } else {
        setError('답변 접수 여부를 확인하지 못했습니다. 같은 답변으로 다시 확인해 주세요.');
      }
    } catch {
      if (!controller.signal.aborted) setError('답변 접수 여부를 확인하지 못했습니다. 같은 답변으로 다시 확인해 주세요.');
    } finally { if (!controller.signal.aborted) setBusy(false); }
  }
  return <form className="mgr-question-answer" onSubmit={(event) => void submit(event)} aria-label="질문에 답하기" aria-busy={busy}>
    <label htmlFor={`reply-${question.note_id}`}>이 질문에 대한 답변</label>
    <textarea id={`reply-${question.note_id}`} value={draft} maxLength={2000} rows={3}
      disabled={busy || Boolean(pending)} onChange={(event) => setDraft(event.target.value)} />
    <p className="reg-hint">연락처·비밀번호를 빼고 판단 기준만 적어 주세요.</p>
    <p className="reg-hint">답변은 질문이 나온 업무에 기록됩니다. 화면을 벗어나면 작성 중인 내용은 사라집니다.</p>
    {draft && !valid && <p role="alert">답변은 한글 약 660자 이내로 작성해 주세요.</p>}
    {error && <p role="alert">{error}</p>}
    <button type="submit" className="button" disabled={busy || blocked || (!pending && !valid)}>
      {busy ? '답변 확인 중…' : pending ? '같은 답변으로 다시 확인' : '답변 보내고 다시 확인하기'}
    </button>
  </form>;
}
