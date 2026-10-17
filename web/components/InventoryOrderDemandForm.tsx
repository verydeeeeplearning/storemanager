'use client';

import { useRouter } from 'next/navigation';
import { useId, useRef, useState } from 'react';
import { displayDateTime } from '@/lib/display-date';
import type { InventoryDemand } from '@/lib/inventory-demand';
import type { OrderProposalContext } from '@/lib/order-actions';
import { useWriteAction } from '@/lib/use-write-action';
import { WRITE_SUBJECTS } from '@/lib/write-action';

export function InventoryOrderDemandForm({ storeId, proposalId, order }: {
  storeId: string; proposalId: string; order: OrderProposalContext | null | undefined;
}) {
  const prefix = useId();
  const router = useRouter();
  const [demands, setDemands] = useState<InventoryDemand[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [notice, setNotice] = useState('');
  const [demandId, setDemandId] = useState('');
  const [sku, setSku] = useState('');
  const [arrival, setArrival] = useState('');
  const pending = useRef<{ url: string; body: Record<string, unknown> } | null>(null);
  const write = useWriteAction({ envelope: 'item', subject: WRITE_SUBJECTS.inventory });
  if (!order || order.proposalVersion === null || order.lines.length === 0) return null;
  const version = order.proposalVersion;
  async function load() {
    setLoading(true);
    try {
      const response = await fetch(`/api/inventory/demands?${new URLSearchParams({ storeId })}`, { cache: 'no-store' });
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (!Array.isArray(data.items)) throw new Error();
      setDemands(data.items);
      setNotice(data.truncated ? '최근 수요 100건입니다. 이전 기록은 이 목록에 포함되지 않습니다.' : '');
    } catch { setNotice('수요를 불러오지 못했습니다. 다시 불러와 주세요.'); }
    finally { setLoading(false); }
  }
  async function submit() {
    if (!demandId || !sku || !arrival) return;
    const url = `/api/inventory/demands/${demandId}/order-lines`;
    const body = { proposalId, proposalVersion: version, sku, availableAt: new Date(arrival).toISOString() };
    if (pending.current?.url !== url || JSON.stringify(pending.current.body) !== JSON.stringify(body)) pending.current = { url, body };
    const { outcome } = await write.send(pending.current);
    if (outcome.kind !== 'applied') return;
    pending.current = null;
    write.finish('발주 물량을 수요에 연결했습니다. 수락·입고 확인 전에도 다른 발주와 중복되지 않게 계산합니다.');
    await load(); router.refresh();
  }
  return <details className="pending-wiring" onToggle={event => {
    if (event.currentTarget.open && demands === null && !loading) void load();
  }}>
    <summary>이 발주가 채울 수요 연결</summary>
    <p className="reg-hint">선택한 품목의 발주 수량 전체를 한 수요에 연결합니다. 공급자가 수락했거나 입고됐다는 기록은 별도로 남깁니다.</p>
    <button type="button" className="button secondary" disabled={loading} onClick={() => void load()}>연결할 수요 불러오기</button>
    {notice && <p role="status">{notice}</p>}
    {demands?.length === 0 && <p>재고 화면에서 필요한 물량과 시점을 먼저 기록해 주세요.</p>}
    <div className="support-form">
      <label htmlFor={`${prefix}-demand`}>채울 수요</label>
      <select id={`${prefix}-demand`} value={demandId} onChange={event => setDemandId(event.target.value)}>
        <option value="">수요 선택</option>
        {demands?.map(item => <option key={item.demand_id} value={item.demand_id}>{item.sku} · {item.quantity} {item.unit} · 마감 {displayDateTime(item.needed_until)} · 추가 가능 {item.effective_room_quantity}</option>)}
      </select>
      <label htmlFor={`${prefix}-sku`}>연결할 발주 품목</label>
      <select id={`${prefix}-sku`} value={sku} onChange={event => setSku(event.target.value)}>
        <option value="">발주 품목 선택</option>
        {order.lines.map(line => <option key={line.sku} value={line.sku}>{line.sku} · {line.quantity} {line.unit}</option>)}
      </select>
      <label htmlFor={`${prefix}-arrival`}>공급받을 예정 시각</label>
      <input id={`${prefix}-arrival`} type="datetime-local" value={arrival} onChange={event => setArrival(event.target.value)} />
      <button type="button" className="button" disabled={!demandId || !sku || !arrival || write.sending} onClick={() => void submit()}>발주 물량 연결하기</button>
      {write.notice && <p role={write.phase.kind === 'blocked' ? 'alert' : 'status'}>{write.notice}</p>}
    </div>
  </details>;
}
