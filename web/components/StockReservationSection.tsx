'use client';

import { useRouter } from 'next/navigation';
import { useCallback, useEffect, useId, useRef, useState } from 'react';
import type { InventoryEntryContext } from '@/lib/feature-views';
import { stockAmount } from '@/lib/inventory-entry';
import { displayDateTime } from '@/lib/display-date';
import { useWriteAction } from '@/lib/use-write-action';
import { useHydrated } from '@/lib/use-hydrated';
import { WRITE_SUBJECTS } from '@/lib/write-action';

type Hold = { id: string; sku: string; unit: string; quantity: string;
  reserved_quantity: string; consumed_quantity: string; released_quantity: string;
  source_ref: string; expires_at: string };

export function StockReservationSection({ storeId, inventory }: {
  storeId: string; inventory?: InventoryEntryContext;
}) {
  const router = useRouter();
  const hydrated = useHydrated();
  const prefix = useId();
  const details = useRef<HTMLDetailsElement>(null);
  const [sku, setSku] = useState('');
  const [quantity, setQuantity] = useState('');
  const [hours, setHours] = useState('1');
  const [source, setSource] = useState('');
  const [holds, setHolds] = useState<Hold[] | null>(null);
  const [loadNotice, setLoadNotice] = useState('');
  const [loading, setLoading] = useState(false);
  const pending = useRef<{ content: string; body: Record<string, unknown> } | null>(null);
  const write = useWriteAction({ envelope: 'item', subject: WRITE_SUBJECTS.inventory });
  const selected = inventory?.items.find(item => item.sku === sku);
  const amount = stockAmount(quantity);
  const duration = Number(hours);
  const complete = selected && amount !== null && Number(amount) > 0 && source.trim()
    && Number.isInteger(duration) && duration >= 1 && duration <= 336;

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const response = await fetch(`/api/inventory/reservations?${new URLSearchParams({ storeId })}`, { cache: 'no-store' });
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (!Array.isArray(data.items)) throw new Error();
      setHolds(data.items);
      setLoadNotice('');
      if (data.truncated) setLoadNotice('최근 500건입니다. 이전 기록은 조회 범위를 좁혀 확인해 주세요.');
    } catch { setLoadNotice('예약 기록을 불러오지 못했습니다. 다시 불러와 주세요.'); }
    finally { setLoading(false); }
  }, [storeId]);

  useEffect(() => {
    if (details.current?.open) void load();
  }, [load]);

  async function submit() {
    if (!complete || !selected) return;
    const draft = { storeId, sku, quantity: amount, unit: selected.unit, sourceRef: source.trim() };
    const content = JSON.stringify({ ...draft, hours });
    if (pending.current?.content !== content) pending.current = { content, body: { ...draft,
      expiresAt: new Date(Date.now() + duration * 3_600_000).toISOString(),
      idempotencyKey: `stock-hold:${crypto.randomUUID()}` } };
    const { outcome } = await write.send({ url: '/api/inventory/reservations', body: pending.current.body });
    if (outcome.kind !== 'applied') return;
    pending.current = null;
    setQuantity('');
    setSource('');
    write.finish('재고를 예약했습니다. 다른 업무가 쓸 수 있는 수량에 반영했습니다.');
    await load();
    router.refresh();
  }

  return <details ref={details} className="pending-wiring" suppressHydrationWarning onToggle={event => {
    if (event.currentTarget.open && holds === null && !loading) void load();
  }}>
    <summary>재고 예약·사용·해제</summary>
    <p className="reg-hint">현재 보유한 재고를 특정 주문이나 업무에 배정합니다. 실제 사용 기록은 재고를 줄이고, 예약 해제는 배정만 풀어 줍니다. 공급자 주문이나 고객 안내를 보내는 기능은 아닙니다.</p>
    <fieldset className="support-form" disabled={!hydrated} style={{ border: 0, padding: 0, marginInline: 0 }}>
      <label htmlFor={`${prefix}-sku`}>예약할 품목</label>
      <select id={`${prefix}-sku`} value={sku} onChange={event => setSku(event.target.value)}>
        <option value="">품목 선택</option>
        {inventory?.items.map(item => <option key={item.sku} value={item.sku}>{item.sku} ({item.unit})</option>)}
      </select>
      <label htmlFor={`${prefix}-quantity`}>예약 수량{selected ? ` (${selected.unit})` : ''}</label>
      <input id={`${prefix}-quantity`} inputMode="decimal" value={quantity} onChange={event => setQuantity(event.target.value)} />
      <label htmlFor={`${prefix}-hours`}>예약 유지 시간 (1~336시간)</label>
      <input id={`${prefix}-hours`} type="number" min="1" max="336" value={hours} onChange={event => setHours(event.target.value)} />
      <label htmlFor={`${prefix}-source`}>예약할 주문·업무 근거</label>
      <input id={`${prefix}-source`} maxLength={500} value={source} onChange={event => setSource(event.target.value)} />
      <button type="button" className="button" disabled={!complete || write.sending} onClick={() => void submit()}>재고 예약하기</button>
      {write.notice && <p role={write.phase.kind === 'blocked' ? 'alert' : 'status'}>{write.notice}</p>}
    </fieldset>
    <button type="button" className="button secondary" disabled={loading} aria-busy={loading} onClick={() => void load()}>{loading ? '불러오는 중' : '예약 기록 새로 불러오기'}</button>
    {loadNotice && <p role="status">{loadNotice}</p>}
    {holds?.length === 0 && <p>기록된 재고 예약이 없습니다.</p>}
    {holds?.map(hold => <ReservationEventForm key={hold.id} hold={hold} onApplied={async () => { await load(); router.refresh(); }} />)}
  </details>;
}

function ReservationEventForm({ hold, onApplied }: { hold: Hold; onApplied: () => Promise<void> }) {
  const prefix = useId();
  const [kind, setKind] = useState<'consume' | 'release'>('consume');
  const [quantity, setQuantity] = useState('');
  const [unit, setUnit] = useState(hold.unit);
  const [source, setSource] = useState('');
  const pending = useRef<{ content: string; body: Record<string, unknown> } | null>(null);
  const write = useWriteAction({ envelope: 'item', subject: WRITE_SUBJECTS.inventory });
  const amount = kind === 'consume' ? stockAmount(quantity) : /^\d+(?:\.\d{1,12})?$/.test(quantity) ? quantity : null;
  const complete = amount !== null && Number(amount) > 0 && source.trim() && unit.trim();
  async function submit() {
    if (!complete) return;
    const draft = { kind, quantity: amount, unit: unit.trim(), sourceRef: source.trim() };
    const content = JSON.stringify(draft);
    if (pending.current?.content !== content) pending.current = { content, body: { ...draft,
      occurredAt: new Date().toISOString(), idempotencyKey: `stock-event:${crypto.randomUUID()}` } };
    const { outcome } = await write.send({ url: `/api/inventory/reservations/${hold.id}/events`, body: pending.current.body });
    if (outcome.kind !== 'applied') return;
    pending.current = null;
    setQuantity(''); setSource('');
    write.finish(kind === 'consume' ? '실제 사용량과 재고를 함께 기록했습니다.' : '예약을 해제했습니다.');
    await onApplied();
  }
  return <section className="support-form" aria-label={`${hold.sku} 재고 예약`}>
    <p>{hold.sku} · 예약 중 {hold.reserved_quantity} {hold.unit} · 사용 {hold.consumed_quantity} · 해제 {hold.released_quantity}</p>
    <p>{hold.source_ref} · 만료 {displayDateTime(hold.expires_at) ?? hold.expires_at}</p>
    <label htmlFor={`${prefix}-kind`}>예약 처리</label>
    <select id={`${prefix}-kind`} value={kind} onChange={event => {
      const next = event.target.value as typeof kind; setKind(next);
      setQuantity(next === 'release' ? hold.reserved_quantity : ''); setUnit(hold.unit);
    }}><option value="consume">실제 사용 기록</option><option value="release">예약 해제</option></select>
    <label htmlFor={`${prefix}-quantity`}>처리 수량</label>
    <input id={`${prefix}-quantity`} inputMode="decimal" value={quantity} onChange={event => setQuantity(event.target.value)} />
    <label htmlFor={`${prefix}-unit`}>처리 단위</label>
    <input id={`${prefix}-unit`} maxLength={30} value={unit} onChange={event => setUnit(event.target.value)} />
    <label htmlFor={`${prefix}-source`}>사용·해제 근거</label>
    <input id={`${prefix}-source`} maxLength={500} value={source} onChange={event => setSource(event.target.value)} />
    <button type="button" className="button" disabled={!complete || write.sending} onClick={() => void submit()}>예약 처리 기록하기</button>
    {write.notice && <p role={write.phase.kind === 'blocked' ? 'alert' : 'status'}>{write.notice}</p>}
  </section>;
}
