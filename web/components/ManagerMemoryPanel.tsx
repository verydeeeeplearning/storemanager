'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';

import {
  MAX_MEMORY_BYTES, MEMORY_CATEGORY_LABELS, parseMemory, parseMemoryPage, type MemoryItem,
} from '@/lib/manager-memory';
import { useUnsavedGuard } from '@/lib/use-unsaved-guard';

type Store = { id: string; name: string };
type Result = { ok: boolean; status: number; payload: unknown };

async function call(path: string, init?: RequestInit): Promise<Result> {
  try {
    const response = await fetch(path, { cache: 'no-store', ...init });
    return { ok: response.ok, status: response.status, payload: await response.json().catch(() => null) };
  } catch {
    return { ok: false, status: 0, payload: null };
  }
}

function errorMessage(status: number): string {
  if (status === 401) return '다시 로그인한 뒤 기억을 확인해 주세요.';
  if (status === 403) return '이 매장의 기억을 볼 권한이 없습니다.';
  if (status === 409) return '기억이 바뀌었습니다. 최신 목록을 확인한 뒤 다시 고쳐 주세요.';
  if (status === 422 || status === 400) return '기억 내용을 확인한 뒤 다시 시도해 주세요.';
  return '기억을 불러오지 못했습니다. 잠시 뒤 다시 확인해 주세요.';
}

export function ManagerMemoryPanel({ store }: { store: Store | null }) {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<MemoryItem[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);

  async function load() {
    if (!store || busy) return;
    controller.current?.abort();
    const active = new AbortController();
    controller.current = active;
    setBusy(true);
    setError(null);
    const result = await call(`/api/manager/memories?${new URLSearchParams({ store_id: store.id })}`, { signal: active.signal });
    if (active.signal.aborted) return;
    const next = result.ok ? parseMemoryPage(result.payload, store.id) : null;
    setItems(next);
    setError(next ? null : errorMessage(result.status));
    setBusy(false);
  }

  return (
    <section className="mgr-panel" aria-labelledby="mgr-memory-title">
      <h2 id="mgr-memory-title">매장 기억</h2>
      <p className="reg-hint">매니저가 기억한 매장 정보와 사장님 선호를 확인하고 고칠 수 있습니다.</p>
      {store ? (
        <button className="button secondary" type="button" aria-expanded={open}
          aria-controls="mgr-memory-list" onClick={() => { setOpen(!open); if (!open) void load(); }}>
          {open ? '매장 기억 닫기' : '매장 기억 보기'}
        </button>
      ) : <p className="mgr-notice">매장을 고르면 그 매장의 기억을 볼 수 있습니다.</p>}
      {open && store ? (
        <div id="mgr-memory-list" className="mgr-panel">
          <p>{store.name}의 기억입니다. 행동 규칙은 승인 후 적용됩니다.</p>
          <button className="button secondary" type="button" disabled={busy} aria-busy={busy} onClick={() => void load()}>
            {busy ? '기억 불러오는 중' : '기억 새로고침'}
          </button>
          {error ? <p className="mgr-notice" role="alert">{error}</p> : null}
          {!busy && items?.length === 0 ? <p className="reg-hint">아직 저장된 기억이 없습니다.</p> : null}
          {items ? <ul className="mgr-timeline">
            {items.map((item) => <MemoryRow key={`${item.memory_id}:${item.version}`} item={item}
              onSaved={(changed) => setItems((current) => current?.flatMap((row) => row.memory_id !== changed.memory_id ? [row] : changed.status === 'forgotten' ? [] : [changed]) ?? null)}
              onAccessLost={(status) => { setItems(null); setError(errorMessage(status)); }} />)}
          </ul> : null}
        </div>
      ) : null}
    </section>
  );
}

type Mutation = { method: 'PATCH' | 'DELETE'; body: Record<string, unknown> };

function MemoryRow({ item, onSaved, onAccessLost }: {
  item: MemoryItem; onSaved: (item: MemoryItem) => void; onAccessLost: (status: number) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(item.text);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [uncertain, setUncertain] = useState(false);
  const pending = useRef<Mutation | null>(null);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  useUnsavedGuard(editing && text !== item.text);

  async function mutate(command: Mutation) {
    if (busy) return;
    pending.current = command;
    const active = new AbortController();
    controller.current = active;
    setBusy(true);
    setError(null);
    const result = await call(`/api/manager/memories/${item.memory_id}`, {
      method: command.method, headers: { 'content-type': 'application/json' },
      body: JSON.stringify(command.body), signal: active.signal,
    });
    if (active.signal.aborted) return;
    const changed = result.ok ? parseMemory(result.payload, item.store_id) : null;
    setBusy(false);
    if (changed && changed.memory_id === item.memory_id) {
      pending.current = null;
      setUncertain(false);
      setEditing(false);
      onSaved(changed);
      return;
    }
    if (result.status === 401 || result.status === 403) {
      pending.current = null;
      onAccessLost(result.status);
      return;
    }
    const unknown = result.status === 0 || result.status >= 500 || result.ok;
    setUncertain(unknown);
    if (!unknown) pending.current = null;
    setError(unknown ? '변경 결과를 아직 확인하지 못했습니다.' : errorMessage(result.status));
  }

  function begin(method: 'PATCH' | 'DELETE', unchangedText?: string) {
    if (pending.current) return;
    const body = { store_id: item.store_id, expected_version: item.version,
      idempotency_key: `manager-memory-ui-${crypto.randomUUID()}`,
      ...(method === 'PATCH' ? { category: item.category, text: unchangedText ?? text } : {}) };
    void mutate({ method, body });
  }

  const rule = item.category === 'behavior_rule';
  return (
    <li className="mgr-message" data-memory-id={item.memory_id}>
      <p className="mgr-time">{MEMORY_CATEGORY_LABELS[item.category]}</p>
      <p className="mgr-text">{item.text}</p>
      <p className="mgr-status">{item.review_status === 'pending' ? '승인 대기 · 아직 적용되지 않았습니다'
        : item.review_status === 'rejected' ? '반려됨 · 아직 적용되지 않았습니다'
        : item.review_status === 'stale' ? '다시 승인해야 합니다 · 아직 적용되지 않았습니다'
        : rule ? '승인 완료 · 적용 중' : '기억 중'}</p>
      {item.review_status === 'pending' ? <Link href="/notifications/approvals">검토함에서 승인하기</Link> : null}
      {item.review_status === 'rejected' || item.review_status === 'stale' ? (
        <button className="button secondary" type="button" disabled={busy || uncertain}
          onClick={() => begin('PATCH', item.text)}>다시 승인 요청</button>
      ) : null}
      {error ? <p className="mgr-notice" role="alert">{error}</p> : null}
      {uncertain ? <button className="button secondary" type="button" disabled={busy}
        onClick={() => { if (pending.current) void mutate(pending.current); }}>변경 결과 다시 확인</button> : null}
      {editing ? (
        <form className="mgr-composer" onSubmit={(event) => { event.preventDefault(); begin('PATCH'); }}>
          <label htmlFor={`memory-text-${item.memory_id}`}>기억 내용 수정</label>
          <textarea id={`memory-text-${item.memory_id}`} value={text} rows={3}
            maxLength={MAX_MEMORY_BYTES} disabled={busy || uncertain}
            onChange={(event) => setText(event.target.value)} />
          {rule ? <p className="reg-hint">고친 행동 규칙은 새 승인 뒤에 적용됩니다.</p> : null}
          <button className="button" type="submit" disabled={busy || uncertain || !text.trim() || new TextEncoder().encode(text).length > MAX_MEMORY_BYTES}>
            {busy ? '변경 확인 중' : '변경 저장'}
          </button>
          <button className="button secondary" type="button" disabled={busy || uncertain}
            onClick={() => { setEditing(false); setText(item.text); }}>수정 취소</button>
        </form>
      ) : <button className="button secondary" type="button" disabled={busy || uncertain}
        onClick={() => setEditing(true)}>고치기</button>}
      <button className="button secondary" type="button" disabled={busy || uncertain}
        onClick={() => begin('DELETE')}>잊기</button>
    </li>
  );
}
