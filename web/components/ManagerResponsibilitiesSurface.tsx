'use client';

import Link from 'next/link';
import { useCallback, useEffect, useRef, useState } from 'react';
import { displayDateTime } from '@/lib/display-date';
import { LIFECYCLE_LABEL, label } from '@/lib/case-labels';
import { featureLabel } from '@/lib/entitlements';
import {
  parseResponsibilities, parseResponsibility, phaseLabel, recurrenceLabel, visibleConditions,
  type ManagerResponsibility, type PendingResponsibilityStop,
} from '@/lib/manager-responsibilities';

type Store = { id: string; name: string };

async function call(path: string, init?: RequestInit) {
  try {
    const response = await fetch(path, { cache: 'no-store', ...init });
    return { ok: response.ok, status: response.status, payload: await response.json().catch(() => null) };
  } catch { return { ok: false, status: 0, payload: null }; }
}
function failed(status: number): string {
  if (status === 401) return '다시 로그인한 뒤 반복 책임을 확인해 주세요.';
  if (status === 403) return '현재 매장과 계정의 반복 책임 확인 권한이 없습니다.';
  if (status === 503) return '반복 책임을 불러올 준비가 되지 않았습니다. 잠시 뒤 다시 확인해 주세요.';
  return '반복 책임을 불러오지 못했습니다. 다시 확인해 주세요.';
}

export function ManagerResponsibilitiesSurface({ store }: { store: Store | null }) {
  return store ? <StoreResponsibilities key={store.id} store={store} /> : <p className="reg-hint">반복 책임을 볼 매장을 선택해 주세요.</p>;
}

function StoreResponsibilities({ store }: { store: Store }) {
  const [items, setItems] = useState<ManagerResponsibility[]>([]);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const requestId = useRef(0);
  const base = '/api/manager/responsibilities';
  const apply = useCallback((result: Awaited<ReturnType<typeof call>>, current: number) => {
    if (current !== requestId.current) return;
    const next = result.ok ? parseResponsibilities(result.payload, store.id) : null;
    setItems(next ?? []); setError(next ? null : failed(result.status)); setBusy(false);
  }, [store.id]);
  const listPath = `${base}?store_id=${encodeURIComponent(store.id)}`;
  const load = useCallback(async () => {
    const current = ++requestId.current;
    setBusy(true); setError(null);
    apply(await call(listPath), current);
  }, [apply, listPath]);
  useEffect(() => {
    const current = ++requestId.current;
    void call(listPath).then((result) => apply(result, current));
    return () => { requestId.current += 1; };
  }, [apply, listPath]);
  const replace = (next: ManagerResponsibility) => setItems((prior) =>
    prior.map((item) => item.responsibility_id === next.responsibility_id ? next : item));
  return <section className="manager-panel" aria-label="반복 책임" aria-busy={busy}>
    <h2>{store.name} 반복 책임</h2>
    <p className="reg-hint">정해진 간격마다 반복해서 확인하는 일입니다. 중지한 일은 다시 시작할 수 없고, 새로 맡겨야 합니다.</p>
    <button type="button" className="button secondary" disabled={busy} onClick={() => void load()}>반복 책임 다시 확인하기</button>
    {busy && <p role="status">반복 책임을 확인하고 있습니다.</p>}
    {error && <p role="alert">{error}</p>}
    {!busy && !error && items.length === 0 && <p className="reg-hint">현재 맡겨 둔 반복 책임이 없습니다.</p>}
    <ul className="manager-work-list">{items.map((item) =>
      <li key={item.responsibility_id}><ResponsibilityCard item={item} base={base} onChange={replace} onStale={() => void load()} /></li>)}
    </ul>
  </section>;
}

function ResponsibilityCard({ item, base, onChange, onStale }: {
  item: ManagerResponsibility; base: string; onChange: (next: ManagerResponsibility) => void; onStale: () => void;
}) {
  const [detail, setDetail] = useState<ManagerResponsibility | null>(null);
  const [asking, setAsking] = useState(false);
  const [pending, setPending] = useState<PendingResponsibilityStop | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const shown = detail ?? item;
  const path = `${base}/${encodeURIComponent(item.responsibility_id)}`;

  async function open() {
    setBusy(true); setMessage(null);
    const result = await call(`${path}?store_id=${encodeURIComponent(item.store_id)}`);
    const next = result.ok ? parseResponsibility(result.payload, item.store_id) : null;
    if (next) setDetail(next); else setMessage(failed(result.status));
    setBusy(false);
  }
  async function stop() {
    const submission = pending ?? {
      store_id: shown.store_id, expected_version: shown.version, expected_stop_epoch: shown.stop_epoch,
      idempotency_key: `responsibility-stop-${crypto.randomUUID()}`,
    };
    setPending(submission); setBusy(true); setMessage(null);
    const result = await call(`${path}/stop`, { method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify(submission) });
    setBusy(false);
    if (result.status === 409) {
      setPending(null); setAsking(false); setDetail(null);
      setMessage('그 사이 상태가 바뀌었습니다. 최신 상태를 다시 불러옵니다.'); onStale();
      return;
    }
    if (result.status === 401 || result.status === 403 || result.status === 404) {
      setPending(null); setAsking(false); setMessage(failed(result.status)); return;
    }
    const next = result.ok ? parseResponsibility(result.payload, item.store_id) : null;
    if (!next || next.responsibility_id !== item.responsibility_id || next.state !== 'stopped') {
      setMessage('중지 응답을 확인하지 못했습니다. 같은 요청을 다시 보내 주세요.'); return;
    }
    setPending(null); setAsking(false); setDetail(next); onChange(next);
    setMessage('반복 책임을 중지했습니다. 예정된 확인은 더 이상 열리지 않습니다.');
  }

  const stopped = shown.state === 'stopped';
  return <article aria-label={`${featureLabel(shown.feature_id)} 반복 책임`} data-phase={shown.phase}
    style={{ minWidth: 0, overflowWrap: 'anywhere' }}>
    <h3>{featureLabel(shown.feature_id)} 반복 확인 · {phaseLabel(shown.phase)}</h3>
    <p>{recurrenceLabel(shown.recurrence_seconds)} 확인합니다.</p>
    <p className="reg-hint">기간 · {displayDateTime(shown.starts_at) ?? '시각 확인 불가'} ~ {displayDateTime(shown.ends_at) ?? '시각 확인 불가'}</p>
    {shown.next_round_at && <p>다음 확인 · {displayDateTime(shown.next_round_at) ?? '시각 확인 불가'}</p>}
    {shown.last_round_at && <p className="reg-hint">최근 확인 · {displayDateTime(shown.last_round_at) ?? '시각 확인 불가'}</p>}
    {stopped && shown.stopped_at && <p className="case-notice">{displayDateTime(shown.stopped_at)}에 중지했습니다. 다시 시작하려면 새로 맡겨 주세요.</p>}
    {!detail && <button type="button" className="button secondary" disabled={busy} onClick={() => void open()}>자세히 보기</button>}
    {detail && <>
      {detail.review ? <section aria-label="맡길 때 확인한 내용">
        <p>맡길 때 확인한 내용입니다. 맡긴 분에게만 보입니다.</p>
        <p style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{detail.review.work_summary}</p>
        {visibleConditions(detail.review.completion_conditions).length > 0 && <ul className="case-refs">
          {visibleConditions(detail.review.completion_conditions).map((text, index) => <li key={index}>{text}</li>)}
        </ul>}
      </section> : <p className="reg-hint">{detail.can_view_review
        ? '맡길 때 확인한 내용을 지금은 불러오지 못했습니다.'
        : '맡긴 분이 아니라서 맡길 때 확인한 내용은 보이지 않습니다.'}</p>}
      {detail.rounds.length > 0 ? <ol className="manager-work-list" aria-label="최근 확인 기록">
        {detail.rounds.map((round) => <li key={round.round_id}>
          <p>{round.business_date} 회차 · {label(LIFECYCLE_LABEL, round.child_lifecycle)}</p>
          <p className="reg-hint">확인 시각 · {displayDateTime(round.slot_at) ?? '시각 확인 불가'}</p>
          <Link href={`/cases/${encodeURIComponent(round.child_case_id)}?from=work`}>업무 보기</Link>
        </li>)}
      </ol> : <p className="reg-hint">아직 열린 회차가 없습니다.</p>}
    </>}
    {!stopped && !asking && <button type="button" className="button secondary" disabled={busy}
      onClick={() => setAsking(true)}>반복 중지하기</button>}
    {!stopped && asking && <div role="group" aria-label="반복 중지 확인">
      <p className="case-notice">중지하면 예정된 확인과 진행 중인 확인이 멈추고, 다시 시작할 수 없습니다.</p>
      <button type="button" className="button primary" disabled={busy} onClick={() => void stop()}>
        {pending ? '같은 중지 다시 보내기' : '반복 중지 확정'}
      </button>
      <button type="button" className="button secondary" disabled={busy || pending !== null}
        onClick={() => setAsking(false)}>취소</button>
    </div>}
    {busy && <p role="status">처리하고 있습니다.</p>}
    {message && <p role="status">{message}</p>}
  </article>;
}
