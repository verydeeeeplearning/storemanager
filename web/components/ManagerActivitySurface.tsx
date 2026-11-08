'use client';

import Link from 'next/link';
import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { displayDateTime } from '@/lib/display-date';
import { parseActivityPage, type ActivityRow } from '@/lib/manager-activity';

async function readActivity(storeId: string, after: string | null) {
  const query = new URLSearchParams({ store_id: storeId, limit: '50' });
  if (after) query.set('cursor', after);
  try {
    const response = await fetch(`/api/manager/activity?${query}`, { cache: 'no-store' });
    return { ok: response.ok, status: response.status, payload: await response.json().catch(() => null) };
  } catch {
    return { ok: false, status: 0, payload: null };
  }
}

export function ManagerActivitySurface({ store, preview = false }: { store: { id: string; name: string } | null; preview?: boolean }) {
  const titleId = useId();
  const [rows, setRows] = useState<ActivityRow[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const asOf = useRef<string | null>(null);
  const [busy, setBusy] = useState(store !== null);
  const [error, setError] = useState<string | null>(null);
  const requestId = useRef(0);
  const storeId = store?.id ?? null;
  const apply = useCallback((result: Awaited<ReturnType<typeof readActivity>>, current: number, after: string | null) => {
    if (current !== requestId.current || !storeId) return;
    const parsed = result.ok ? parseActivityPage(result.payload, storeId) : null;
    if (!parsed || (after && parsed.asOf !== asOf.current)) {
      if (result.status === 401 || result.status === 403) { setRows([]); setNextCursor(null); }
      setError('활동 기록을 불러오지 못했어요. 다시 확인해 주세요.');
    } else {
      setRows((prior) => after ? [...new Map([...prior, ...parsed.rows].map((row) => [row.key, row])).values()] : parsed.rows);
      setNextCursor(parsed.nextCursor);
      asOf.current = parsed.asOf;
    }
    setBusy(false);
  }, [storeId]);
  async function load(after: string | null = null) {
    if (!storeId) return;
    const current = ++requestId.current;
    setBusy(true); setError(null);
    apply(await readActivity(storeId, after), current, after);
  }
  useEffect(() => {
    if (!storeId) return undefined;
    const current = ++requestId.current;
    void readActivity(storeId, null).then((result) => apply(result, current, null));
    return () => { requestId.current += 1; };
  }, [storeId, apply]);
  if (!store) return <p className="reg-hint">활동 기록을 볼 매장을 선택해 주세요.</p>;
  return (
    <section className="manager-panel" aria-labelledby={titleId}>
      <h2 id={titleId}>{store.name} 활동</h2>
      <p className="reg-hint">최근 기록부터 보여요. 예정된 확인 시각은 따로 표시해요.</p>
      <button className="button secondary" type="button" disabled={busy} onClick={() => {
        setBusy(true); setError(null); void load();
      }}>
        활동 다시 확인하기
      </button>
      {error ? <p role="alert">{error}</p> : null}
      {busy ? <p role="status" aria-busy="true">활동 기록을 불러오고 있어요.</p> : null}
      {!busy && !error && rows.length === 0 ? <p className="reg-hint">아직 표시할 활동 기록이 없어요.</p> : null}
      <ol className="manager-work-list">
        {(preview ? rows.slice(0, 3) : rows).map((row) => (
          <li key={row.key} data-kind={row.kind}>
            <p>{row.label}</p>
            <p className="reg-hint">기록 시각 · {displayDateTime(row.occurredAt) ?? '시각 확인 불가'}</p>
            {row.scheduledFor ? <p>예정 확인 · {displayDateTime(row.scheduledFor) ?? '시각 확인 불가'}</p> : null}
            {row.href ? <Link href={row.href}>{row.kind === 'approval_pending' ? '승인 내용 확인' : '업무 보기'}</Link> : null}
          </li>
        ))}
      </ol>
      {preview && <Link href="/manager/activity">전체 활동 기록 보기</Link>}
      {!preview && nextCursor ? <button className="button secondary" type="button" disabled={busy} onClick={() => {
        setBusy(true); setError(null); void load(nextCursor);
      }}>
        이전 활동 더 보기
      </button> : null}
    </section>
  );
}
