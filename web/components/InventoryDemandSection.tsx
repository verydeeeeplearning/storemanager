'use client';

import { useRouter } from 'next/navigation';
import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { displayDateTime } from '@/lib/display-date';
import { demandAmount, type InventoryDemand } from '@/lib/inventory-demand';
import { useWriteAction } from '@/lib/use-write-action';
import { useHydrated } from '@/lib/use-hydrated';
import { WRITE_SUBJECTS } from '@/lib/write-action';
import { InventoryReceivedStockForm } from '@/components/InventoryReceivedStockForm';
import { InventoryDeliveryPromiseForm } from '@/components/InventoryDeliveryPromiseForm';
import { InventoryPendingReallocationForm } from '@/components/InventoryPendingReallocationForm';

export function InventoryDemandSection({ storeId }: { storeId: string }) {
  const router = useRouter();
  const hydrated = useHydrated();
  const prefix = useId();
  const details = useRef<HTMLDetailsElement>(null);
  const [records, setRecords] = useState<{ storeId: string; items: InventoryDemand[] } | null>(null);
  const items = records?.storeId === storeId ? records.items : null;
  const [searchSku, setSearchSku] = useState('');
  const initialQuery = { storeId, sku: '', limit: 20 };
  const queryRef = useRef(initialQuery);
  const [queryState, setQueryState] = useState(initialQuery);
  const preview = queryState.storeId === storeId ? queryState : initialQuery;
  const [truncated, setTruncated] = useState(false);
  const inFlight = useRef(false);
  const controller = useRef<AbortController | null>(null);
  const [loading, setLoading] = useState(false);
  const [notice, setNotice] = useState('');
  const [sku, setSku] = useState('');
  const [unit, setUnit] = useState('');
  const [quantity, setQuantity] = useState('');
  const [surplus, setSurplus] = useState('0');
  const [start, setStart] = useState('');
  const [end, setEnd] = useState('');
  const [source, setSource] = useState('');
  const [substitutes, setSubstitutes] = useState<{ sku: string; unit: string; equivalentUnits: string }[]>([]);
  const pending = useRef<{ content: string; body: Record<string, unknown> } | null>(null);
  const write = useWriteAction({ envelope: 'item', subject: WRITE_SUBJECTS.inventory });
  const complete = sku.trim() && unit.trim() && source.trim() && demandAmount(quantity) !== null
    && demandAmount(surplus, 9, true) !== null && start && end && Date.parse(end) >= Date.parse(start)
    && substitutes.every(item => item.sku.trim() && item.unit.trim() && demandAmount(item.equivalentUnits) !== null);

  const load = useCallback(async (next?: { sku: string; limit: number }) => {
    const selected = next ?? (queryRef.current.storeId === storeId ? queryRef.current : { sku: '', limit: 20 });
    const currentQuery = { ...selected, storeId };
    queryRef.current = currentQuery; setQueryState(currentQuery);
    controller.current?.abort();
    const currentController = new AbortController(); controller.current = currentController;
    inFlight.current = true;
    setRecords(null); setNotice(''); setTruncated(false);
    setLoading(true);
    try {
      const params = new URLSearchParams({ storeId, limit: String(currentQuery.limit) });
      if (currentQuery.sku) params.set('sku', currentQuery.sku);
      const response = await fetch(`/api/inventory/demands?${params}`, { cache: 'no-store', signal: currentController.signal });
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (!Array.isArray(data.items)) throw new Error();
      if (currentController.signal.aborted) return;
      setRecords({ storeId, items: data.items }); setTruncated(Boolean(data.truncated));
    } catch {
      if (!currentController.signal.aborted) setNotice('수요 기록을 불러오지 못했습니다. 다시 불러와 주세요.');
    } finally {
      if (!currentController.signal.aborted) { inFlight.current = false; setLoading(false); }
    }
  }, [storeId]);

  useEffect(() => {
    // Native details may open before hydration, before its toggle handler exists.
    if (details.current?.open) void load();
    else setLoading(false);
    return () => { controller.current?.abort(); inFlight.current = false; };
  }, [load]);

  async function submit() {
    if (!complete) return;
    const body = { storeId, sku: sku.trim(), unit: unit.trim(), quantity, allowedSurplus: surplus,
      neededFrom: new Date(start).toISOString(), neededUntil: new Date(end).toISOString(), sourceRef: source.trim(),
      substitutions: substitutes.map(item => ({ ...item, sku: item.sku.trim(), unit: item.unit.trim() })) };
    const content = JSON.stringify(body);
    if (pending.current?.content !== content) pending.current = { content, body };
    const { outcome } = await write.send({ url: '/api/inventory/demands', body: pending.current.body });
    if (outcome.kind !== 'applied') return;
    pending.current = null;
    setSource('');
    write.finish('필요한 물량을 기록했습니다. 발주안 상세에서 공급 물량을 연결할 수 있습니다.');
    setSearchSku(sku.trim());
    await load({ sku: sku.trim(), limit: 20 }); router.refresh();
  }

  return <details ref={details} suppressHydrationWarning className="pending-wiring" onToggle={event => {
    if (event.currentTarget.open && items === null && !inFlight.current) void load();
  }}>
    <summary>필요한 물량·공급 확인</summary>
    <p className="reg-hint">같은 부족분을 여러 발주로 중복 채우지 않도록 필요 시점과 공급 물량을 묶습니다. 실제 받은 양과 공급자가 수락한 남은 양을 구별합니다.</p>
    <fieldset className="support-form" disabled={!hydrated} style={{ border: 0, padding: 0, marginInline: 0 }}>
      <label htmlFor={`${prefix}-sku`}>필요한 품목</label>
      <input id={`${prefix}-sku`} maxLength={200} value={sku} onChange={event => setSku(event.target.value)} />
      <label htmlFor={`${prefix}-unit`}>필요 수량의 단위</label>
      <input id={`${prefix}-unit`} maxLength={30} value={unit} onChange={event => setUnit(event.target.value)} />
      <label htmlFor={`${prefix}-quantity`}>필요 수량</label>
      <input id={`${prefix}-quantity`} inputMode="decimal" value={quantity} onChange={event => setQuantity(event.target.value)} />
      <label htmlFor={`${prefix}-surplus`}>허용할 초과 수량</label>
      <input id={`${prefix}-surplus`} inputMode="decimal" value={surplus} onChange={event => setSurplus(event.target.value)} />
      <label htmlFor={`${prefix}-start`}>필요 시작 시각</label>
      <input id={`${prefix}-start`} type="datetime-local" value={start} onChange={event => setStart(event.target.value)} />
      <label htmlFor={`${prefix}-end`}>필요 마감 시각</label>
      <input id={`${prefix}-end`} type="datetime-local" value={end} onChange={event => setEnd(event.target.value)} />
      <label htmlFor={`${prefix}-source`}>수요 근거</label>
      <input id={`${prefix}-source`} maxLength={200} value={source} onChange={event => setSource(event.target.value)} />
      {substitutes.map((item, index) => <fieldset key={index}>
        <legend>대체품 {index + 1}</legend>
        {(['sku', 'unit', 'equivalentUnits'] as const).map((key, position) => <label key={key}>
          {['대체 품목', '대체 단위', '대체 단위당 원품목 수량'][position]}
          <input value={item[key]} maxLength={key === 'sku' ? 200 : 30} onChange={event => setSubstitutes(current => current.map((row, i) => i === index ? { ...row, [key]: event.target.value } : row))} />
        </label>)}
        <button type="button" className="button secondary" onClick={() => setSubstitutes(current => current.filter((_, i) => i !== index))}>대체품 삭제</button>
      </fieldset>)}
      <button type="button" className="button secondary" disabled={substitutes.length >= 20} onClick={() => setSubstitutes(current => [...current, { sku: '', unit: '', equivalentUnits: '' }])}>대체품 추가</button>
      <button type="button" className="button" disabled={!complete || write.sending} onClick={() => void submit()}>필요 물량 기록하기</button>
      {write.notice && <p role={write.phase.kind === 'blocked' ? 'alert' : 'status'}>{write.notice}</p>}
    </fieldset>
    <fieldset className="support-form" disabled={!hydrated} style={{ border: 0, padding: 0, marginInline: 0 }}>
      <label htmlFor={`${prefix}-search-sku`}>기록을 찾을 품목</label>
      <input id={`${prefix}-search-sku`} maxLength={200} value={searchSku} onChange={event => setSearchSku(event.target.value)} />
      <button type="button" className="button secondary" disabled={!searchSku.trim() || loading} onClick={() => void load({ sku: searchSku.trim(), limit: 20 })}>이 품목의 수요 찾기</button>
      {preview.sku && <button type="button" className="button secondary" disabled={loading} onClick={() => { setSearchSku(''); void load({ sku: '', limit: 20 }); }}>전체 품목 보기</button>}
    </fieldset>
    <p>{preview.sku ? `${preview.sku}의 ` : ''}최근 수요 {preview.limit}건까지 불러옵니다. 이전 기록은 품목을 지정해 찾을 수 있습니다.</p>
    <button type="button" className="button secondary" disabled={loading} onClick={() => void load()}>수요 기록 새로 불러오기</button>
    {loading && <p role="status" aria-busy="true">수요 기록을 불러오는 중입니다.</p>}
    {truncated && preview.limit < 100 && <button type="button" className="button secondary" disabled={loading} onClick={() => void load({ sku: preview.sku, limit: Math.min(100, preview.limit + 20) })}>최근 수요 더 보기</button>}
    {truncated && preview.limit === 100 && <p>최근 수요 100건입니다. 이전 수요는 이 목록에 포함되지 않습니다.</p>}
    {notice && <p role="status">{notice}</p>}
    {items?.length === 0 && <p>기록된 물량 수요가 없습니다.</p>}
    {items?.map(item => <section key={item.demand_id} aria-label={`${item.sku} 물량 수요`}>
      <h3>{item.sku} · 필요 {item.quantity} {item.unit}</h3>
      <p>{displayDateTime(item.needed_from)} ~ {displayDateTime(item.needed_until)}</p>
      <p>입고 {item.received_quantity} · 수락한 미입고 {item.confirmed_pending_quantity} · 확인 전 미입고 {item.potential_pending_quantity} {item.unit}</p>
      {item.demand_timing && <div>
        <p>이 수요의 마감 전 예정: 수락 {item.demand_timing.confirmed_by_deadline_quantity} · 수량 확인 전 {item.demand_timing.potential_by_deadline_quantity} {item.unit}</p>
        <p>마감 후 예정 {item.demand_timing.after_deadline_quantity} · 예정일 미확인 {item.demand_timing.arrival_unknown_quantity} · 예정 시각 경과 {item.demand_timing.overdue_quantity} {item.unit}</p>
        <p>실제 입고 부족 {item.demand_timing.missing_received_quantity} · 마감 전 수락 물량을 제외한 부족 {item.demand_timing.uncovered_by_confirmed_deadline_quantity} {item.unit}</p>
        <p>예정 물량은 입고가 보장되지 않습니다. 늦거나 미확인인 물량도 기존 배정은 유지합니다.</p>
      </div>}
      <p>수요에 배정되지 않은 공급 {item.unallocated_supply_quantity} · 추가로 연결할 수량 {item.effective_room_quantity} {item.unit}</p>
      <p>{item.fulfilled ? '필요한 입고량을 채웠습니다. 품절·폐기 효과는 별도로 확인합니다.' : '필요한 입고량을 아직 채우지 못했습니다.'}</p>
      {item.allocations.map(allocation => <div key={allocation.allocation_id}>
        <SupplierEventForm allocation={allocation} unit={item.unit} onApplied={async () => { await load(); router.refresh(); }} />
        <InventoryPendingReallocationForm demand={item} allocation={allocation} demands={items} onApplied={async () => { await load(); router.refresh(); }} />
      </div>)}
      {item.pending_reallocations?.map(entry => <p key={entry.id}>
        {entry.source_demand_id === item.demand_id ? '뒤 기간 수요로 옮긴 미입고 잔량' : '이전 기간 수요에서 옮겨 온 미입고 잔량'} · {entry.quantity} {item.unit} · 배분 당시 예정일 {displayDateTime(entry.expected_arrival)} · {entry.source_ref}
      </p>)}
      {item.reallocations_truncated && <p>다른 기간 배분 기록은 최근 100건입니다.</p>}
      {item.reallocation_settlements?.map(entry => <p key={entry.id}>
        옮긴 잔량의 입고 반영 {entry.received_quantity} · 해제 {entry.released_quantity} {item.unit} · {displayDateTime(entry.occurred_at)} · {entry.source_ref}
        {entry.reservation_ref && ' · 이 수요에 쓰도록 재고도 예약했습니다.'}
      </p>)}
      {item.reallocation_settlements_truncated && <p>옮긴 잔량의 입고·해제 기록은 최근 100건입니다.</p>}
      <InventoryReceivedStockForm storeId={storeId} demand={item} onApplied={async () => { await load(); router.refresh(); }} />
      {item.stock_apportionments?.map(entry => <p key={entry.id}>기존 입고 배정 · {entry.source_sku} {entry.quantity} {entry.unit} · 수요에 반영 {entry.canonical_quantity} {item.unit} · {entry.source_ref}
        {entry.reservation_ref && ' · 이 수요에 쓰도록 재고도 예약했습니다.'}
      </p>)}
      {item.supplier_events?.map(event => <p key={event.id}>
        수기 확인 · {({ accepted: '수락', cancelled: '취소', declined: '공급 불가', not_placed: '미주문' } as Record<string, string>)[event.kind] ?? '확인'} · {displayDateTime(event.occurred_at)} · {event.source_ref}
        {event.accepted_quantity !== null ? ` · 수락 ${event.accepted_quantity} ${item.unit}` : ` · 미공급 ${event.cancelled_quantity} ${item.unit}`}
      </p>)}
      {item.supplier_events_truncated && <p>공급자 확인 기록은 최근 100건입니다.</p>}
      {item.delivery_promises && item.delivery_promises.length > 0 && <details>
        <summary>납기 확인 이력 {item.delivery_promises.length}건</summary>
        {item.delivery_promises.map(promise => <p key={promise.id}>
          {displayDateTime(promise.occurred_at)} 확인 · {promise.expected_arrival ? displayDateTime(promise.expected_arrival) : '입고 예정일 미확인'} · {promise.source_ref}
        </p>)}
      </details>}
      {item.delivery_promises_truncated && <p>납기 확인 이력은 최근 100건입니다.</p>}
    </section>)}
  </details>;
}

function SupplierEventForm({ allocation, unit, onApplied }: {
  allocation: InventoryDemand['allocations'][number]; unit: string; onApplied: () => Promise<void>;
}) {
  const sourceAllocationId = allocation.order?.source_allocation_id ?? allocation.allocation_id;
  const prefix = useId();
  const [kind, setKind] = useState('accepted');
  const [quantity, setQuantity] = useState('');
  const [source, setSource] = useState('');
  const [occurred, setOccurred] = useState('');
  const pending = useRef<{ content: string; body: Record<string, unknown> } | null>(null);
  const write = useWriteAction({ envelope: 'item', subject: WRITE_SUBJECTS.inventory });
  const complete = source.trim() && occurred && (!quantity || demandAmount(quantity, 21) !== null);
  async function submit() {
    if (!complete) return;
    const draft = { kind, sourceRef: source.trim(), occurredAt: new Date(occurred).toISOString(),
      ...(quantity ? { quantity, unit } : {}) };
    const content = JSON.stringify(draft);
    if (pending.current?.content !== content) pending.current = { content, body: { ...draft, idempotencyKey: `supplier-fact:${crypto.randomUUID()}` } };
    const { outcome } = await write.send({ url: `/api/inventory/allocations/${sourceAllocationId}/supplier-events`, body: pending.current.body });
    if (outcome.kind !== 'applied') return;
    pending.current = null; setSource(''); setQuantity('');
    write.finish('공급자에게 확인한 내용을 기록했습니다.');
    await onApplied();
  }
  return <details>
    <summary>공급 물량 {allocation.quantity} {unit} · 받은 양 {allocation.received} · 해제 {allocation.released}</summary>
    <div className="support-form">
      {allocation.order && <p>{allocation.order.sku} · {allocation.order.quantity_basis === 'manual_order' ? '기록된 실제 주문' : '발주안'} {allocation.order.quantity} {allocation.order.unit}
        {allocation.order.quantity !== allocation.order.proposal_quantity ? ` (발주안 ${allocation.order.proposal_quantity} ${allocation.order.unit})` : ''}
        {' · '}공급처 {allocation.order.supplier_id} · <a href={`/store/orders/${allocation.order.proposal_id}`}>발주안 {allocation.order.proposal_version}차 보기</a></p>}
      {allocation.available_at && <p>연결 당시 예상 시각: {displayDateTime(allocation.available_at) ?? '시각 확인 필요'}</p>}
      {allocation.order && <p>주문 기록의 입고 예정일: {displayDateTime(allocation.order.expected_arrival) ?? '기록 없음'}. 수량 수락은 납기 보장이 아닙니다.</p>}
      {allocation.order?.current_delivery_promise && <p>가장 최근 납기 확인: {displayDateTime(allocation.order.current_delivery_promise.expected_arrival) ?? '입고 예정일 미확인'} · {displayDateTime(allocation.order.current_delivery_promise.occurred_at)}에 확인했습니다.</p>}
      {allocation.confirmed_pending_quantity !== undefined && <p>이 공급의 수락한 미입고: {allocation.confirmed_pending_quantity} · 확인 전 미입고: {allocation.potential_pending_quantity ?? '0'} {unit}</p>}
      <p className="reg-hint">통화·메시지 등으로 직접 확인한 사실을 기록합니다. 수락 수량은 이미 받은 양을 포함한 전체 수량입니다. 일부만 수락했다면 나머지는 취소를 확인하기 전까지 확인 전 물량으로 남습니다.</p>
      {sourceAllocationId !== allocation.allocation_id && <p className="reg-hint">공급자·납기 확인은 원래 주문 전체를 기준으로 기록합니다. 이 수요에 배분한 양과 원래 주문의 전체 수량을 구별해 주세요.</p>}
      <label htmlFor={`${prefix}-kind`}>공급자 확인 내용</label>
      <select id={`${prefix}-kind`} value={kind} onChange={event => { setKind(event.target.value); setQuantity(''); }}>
        <option value="accepted">공급 수락 확인</option><option value="cancelled">주문 취소 확인</option>
        <option value="declined">공급 불가 확인</option><option value="not_placed">주문하지 않은 사실 확인</option>
      </select>
      <label htmlFor={`${prefix}-quantity`}>{kind === 'accepted' ? `수락한 전체 수량 (${unit}, 이미 받은 양 포함·비우면 주문 전량)` : `취소·미공급 수량 (${unit}, 비우면 남은 전량)`}</label>
      <input id={`${prefix}-quantity`} inputMode="decimal" value={quantity} onChange={event => setQuantity(event.target.value)} />
      <label htmlFor={`${prefix}-occurred`}>확인한 시각</label>
      <input id={`${prefix}-occurred`} type="datetime-local" step="1" value={occurred} onChange={event => setOccurred(event.target.value)} />
      <label htmlFor={`${prefix}-source`}>공급자 확인 근거</label>
      <input id={`${prefix}-source`} maxLength={500} value={source} onChange={event => setSource(event.target.value)} />
      <button type="button" className="button" disabled={!complete || write.sending} onClick={() => void submit()}>공급자 확인 기록하기</button>
      {write.notice && <p role={write.phase.kind === 'blocked' ? 'alert' : 'status'}>{write.notice}</p>}
      <InventoryDeliveryPromiseForm allocationId={sourceAllocationId} onApplied={onApplied} />
    </div>
  </details>;
}
