'use client';

import { useId, useRef, useState } from 'react';
import { displayDateTime } from '@/lib/display-date';
import { stockAmount } from '@/lib/inventory-entry';
import type { InventoryDemand } from '@/lib/inventory-demand';
import { useWriteAction } from '@/lib/use-write-action';
import { WRITE_SUBJECTS } from '@/lib/write-action';

type Receipt = { id: string; sku: string; unit: string; assignable_quantity: string;
  source_ref: string; arrived_at: string; source_precision_limited: boolean;
  receipt_quantity_limit?: string; physical_available_quantity?: string | null;
  physical_capacity_status?: 'known' | 'unverified' };

function units(raw: string | number): bigint {
  const [whole, fraction = ''] = String(raw).split('.');
  return BigInt(whole) * 1_000_000_000n + BigInt(fraction.padEnd(9, '0'));
}

export function InventoryReceivedStockForm({ storeId, demand, onApplied }: {
  storeId: string; demand: InventoryDemand; onApplied: () => Promise<void>;
}) {
  const prefix = useId();
  const [sku, setSku] = useState(demand.sku);
  const [receipts, setReceipts] = useState<Receipt[] | null>(null);
  const [receiptId, setReceiptId] = useState('');
  const [quantity, setQuantity] = useState('');
  const [loading, setLoading] = useState(false);
  const [notice, setNotice] = useState('');
  const pending = useRef<{ content: string; body: Record<string, unknown> } | null>(null);
  const write = useWriteAction({ envelope: 'item', subject: WRITE_SUBJECTS.inventory });
  const selected = receipts?.find(item => item.id === receiptId);
  const amount = stockAmount(quantity);
  const maximum = selected ? stockAmount(selected.assignable_quantity) : null;
  const complete = !demand.fulfilled && !demand.expired && selected && amount !== null && maximum !== null
    && units(amount) > 0n && units(amount) <= units(maximum);

  async function load(selectedSku = sku) {
    setLoading(true);
    try {
      const response = await fetch(`/api/inventory/received-surplus?${new URLSearchParams({ storeId, sku: selectedSku })}`, { cache: 'no-store' });
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (!Array.isArray(data.items)) throw new Error();
      setReceipts(data.items);
      setNotice(data.truncated ? '최근 입고 100건입니다. 이전 기록은 포함되지 않습니다.' : '');
    } catch { setNotice('배정할 입고를 불러오지 못했습니다. 다시 불러와 주세요.'); }
    finally { setLoading(false); }
  }
  async function submit() {
    if (!complete || !selected) return;
    const draft = { sourceReceiptId: selected.id, quantity: String(amount), unit: selected.unit };
    const content = JSON.stringify({ demandId: demand.demand_id, ...draft });
    if (pending.current?.content !== content) pending.current = { content, body: { ...draft, idempotencyKey: `received-stock:${crypto.randomUUID()}` } };
    const { outcome, payload } = await write.send({ url: `/api/inventory/demands/${demand.demand_id}/received-stock`, body: pending.current.body });
    if (outcome.kind !== 'applied') return;
    pending.current = null; setReceiptId(''); setQuantity('');
    const saved = payload && typeof payload === 'object' && 'item' in payload ? payload.item : null;
    const held = saved && typeof saved === 'object' && 'reservation_ref' in saved
      && typeof saved.reservation_ref === 'string' && saved.reservation_ref.startsWith('state:inventory_reservations:');
    write.finish(held ? '기존 입고를 배정했습니다. 이 수요에 쓰도록 예약했습니다. 실재고를 중복으로 늘리지 않았습니다.'
      : '기존 입고를 이 수요에 배정했습니다. 실제 재고는 같은 입고를 한 번만 반영합니다.');
    await load(); await onApplied();
  }
  return <details onToggle={event => {
    if (event.currentTarget.open && receipts === null && !loading) void load();
  }}>
    <summary>이미 기록된 여유 입고 배정</summary>
    <p className="reg-hint">기존 입고의 귀속을 정리합니다. 선택한 수량이 이 수요의 받은 양에 반영됩니다. 해제된 옛 할당은 유지하며 새 할당으로 연결합니다.</p>
    <p className="reg-hint">현재 가용 재고 안에서 배정하고, 이 수요의 마감까지 해당 물량을 예약합니다. 예약 기간은 최대 14일입니다.</p>
    {demand.expired && <p role="status">마감이 지난 수요에는 새로 배정할 수 없습니다. 기존 입고 기록은 보존합니다.</p>}
    <div className="support-form">
      <label htmlFor={`${prefix}-sku`}>배정할 입고 품목</label>
      <select id={`${prefix}-sku`} value={sku} onChange={event => {
        const next = event.target.value; setSku(next); setReceiptId(''); setQuantity(''); setReceipts(null); void load(next);
      }}>
        <option value={demand.sku}>{demand.sku}</option>
        {demand.substitutions?.map(item => <option key={item.sku} value={item.sku}>{item.sku} (대체품)</option>)}
      </select>
      <button type="button" className="button secondary" disabled={loading} onClick={() => void load()}>여유 입고 새로 불러오기</button>
      {notice && <p role="status">{notice}</p>}
      {receipts?.length === 0 && <p>이 품목에 배정 가능한 여유 입고가 없습니다.</p>}
      <label htmlFor={`${prefix}-receipt`}>기록된 입고 근거</label>
      <select id={`${prefix}-receipt`} value={receiptId} onChange={event => { setReceiptId(event.target.value); setQuantity(''); }}>
        <option value="">입고 선택</option>
        {receipts?.map(item => <option key={item.id} value={item.id} disabled={item.assignable_quantity === '0'}>
          {displayDateTime(item.arrived_at)} · {item.source_ref} · 현재 최대 {item.assignable_quantity} {item.unit}
          {item.physical_capacity_status === 'unverified' ? ' · 현재 재고 미확인' : ''}
        </option>)}
      </select>
      <label htmlFor={`${prefix}-quantity`}>배정할 입고 수량{selected ? ` (${selected.unit})` : ''}</label>
      <input id={`${prefix}-quantity`} inputMode="decimal" value={quantity} onChange={event => setQuantity(event.target.value)} />
      {selected?.receipt_quantity_limit !== undefined && <p>전표상 배정 한도 {selected.receipt_quantity_limit} {selected.unit} · 현재 재고로 배정 가능한 양 {selected.assignable_quantity} {selected.unit}</p>}
      {selected?.source_precision_limited && <p>표시한 최대 수량은 이 입고 단위의 소수 9자리로 배정할 수 있는 범위입니다.</p>}
      <button type="button" className="button" disabled={!complete || write.sending} onClick={() => void submit()}>기존 입고 배정하기</button>
      {write.notice && <p role={write.phase.kind === 'blocked' ? 'alert' : 'status'}>{write.notice}</p>}
    </div>
  </details>;
}
