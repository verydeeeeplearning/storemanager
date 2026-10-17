'use client';

import { useId, useRef, useState } from 'react';
import { displayDateTime } from '@/lib/display-date';
import type { InventoryDemand } from '@/lib/inventory-demand';
import { useWriteAction } from '@/lib/use-write-action';
import { WRITE_SUBJECTS } from '@/lib/write-action';

export function InventoryPendingReallocationForm({ demand, allocation, demands, onApplied }: {
  demand: InventoryDemand; allocation: InventoryDemand['allocations'][number];
  demands: InventoryDemand[]; onApplied: () => Promise<void>;
}) {
  const prefix = useId();
  const [target, setTarget] = useState('');
  const [source, setSource] = useState('');
  const [share, setShare] = useState('');
  const pending = useRef<{ content: string; body: Record<string, unknown> } | null>(null);
  const write = useWriteAction({ envelope: 'item', subject: WRITE_SUBJECTS.inventory });
  const candidates = demands.filter(item => item.demand_id !== demand.demand_id && item.sku === demand.sku
    && item.unit === demand.unit && Date.parse(item.needed_from) > Date.parse(demand.needed_until));
  const order = allocation.order;
  const assignedShare = !!order?.source_allocation_id && order.source_allocation_id !== allocation.allocation_id;
  const quantity = order?.reallocatable_pending_quantity ?? allocation.pending_quantity;
  if (!order || !quantity || quantity === '0'
    || (assignedShare && order.reallocatable_pending_quantity == null)
    || (order.reallocatable_pending_quantity == null
      && allocation.released !== (order.reconciled_released_quantity ?? '0'))) return null;
  const transfer = share || quantity;
  const complete = candidates.some(item => item.demand_id === target) && source.trim()
    && /^\d+(?:\.\d{1,21})?$/.test(transfer) && Number(transfer) > 0 && Number(transfer) <= Number(quantity);
  async function submit() {
    if (!complete) return;
    const draft = { targetDemandId: target, expectedPendingQuantity: quantity,
      ...(share ? { transferQuantity: share } : {}), unit: demand.unit, sourceRef: source.trim() };
    const content = JSON.stringify(draft);
    if (pending.current?.content !== content) pending.current = { content,
      body: { ...draft, idempotencyKey: `pending-reallocation:${crypto.randomUUID()}` } };
    const { outcome } = await write.send({
      url: `/api/inventory/allocations/${allocation.allocation_id}/reallocations`, body: pending.current.body,
    });
    if (outcome.kind !== 'applied') return;
    pending.current = null; setSource(''); setTarget(''); setShare('');
    write.finish('미입고 잔량을 다른 기간의 수요에 옮겼습니다. 이미 받은 양과 실재고는 그대로입니다.');
    await onApplied();
  }
  return <details>
    <summary>미입고 잔량을 다른 기간에 배분하기</summary>
    <div className="support-form">
      <p className="reg-hint">늦게 올 잔량 전체 {quantity} {demand.unit} 중 필요한 양을 같은 품목·단위의 뒤 기간 수요로 옮깁니다. 나머지는 다시 조회해 다른 수요에 배분할 수 있습니다. 현재 확인된 납기가 새 수요의 마감 안에 들어와야 합니다. 새 수요의 마감은 지금부터 14일 안이어야 하며, 이후 받은 물량은 그 수요용으로 예약합니다. 발주·취소·새 입고 기록은 만들지 않습니다.</p>
      {assignedShare && <p>이미 배분한 주문의 납기가 이 수요의 마감보다 다시 늦어져 남은 미입고만 옮깁니다. 이미 받은 양과 이전 배분 이력은 유지합니다.</p>}
      {quantity !== allocation.pending_quantity && <p>현재 수요에 잡힌 미입고는 {allocation.pending_quantity} {demand.unit}입니다. 현재 수요에 잡히지 않은 주문 잔량도 함께 옮깁니다.</p>}
      {order.reconciled_released_quantity && order.reconciled_released_quantity !== '0' && <p>실제 주문이 발주안보다 줄어든 수량 {order.reconciled_released_quantity} {demand.unit}는 제외하고 남은 물량만 옮깁니다.</p>}
      {allocation.released !== (order.reconciled_released_quantity ?? '0') && <p>취소·다른 기간 배분·기간 경과로 이미 해제된 물량은 되살리지 않습니다. 현재 주문에 남아 있는 잔량만 옮깁니다.</p>}
      <label htmlFor={`${prefix}-target`}>배분받을 수요</label>
      <select id={`${prefix}-target`} value={target} onChange={event => setTarget(event.target.value)}>
        <option value="">뒤 기간의 수요 선택</option>
        {candidates.map(item => <option key={item.demand_id} value={item.demand_id}>
          {displayDateTime(item.needed_from)} ~ {displayDateTime(item.needed_until)} · 필요 {item.quantity} {item.unit}
        </option>)}
      </select>
      {candidates.length === 0 && <p>배분받을 뒤 기간의 수요를 먼저 기록해 주세요. 현재 불러온 수요 안에서 선택합니다.</p>}
      <label htmlFor={`${prefix}-quantity`}>이번 배분량</label>
      <input id={`${prefix}-quantity`} inputMode="decimal" maxLength={32} value={share}
        placeholder={quantity} onChange={event => setShare(event.target.value)} />
      <p className="reg-hint">비워 두면 조회한 잔량 전체를 옮깁니다.</p>
      <label htmlFor={`${prefix}-source`}>배분 근거</label>
      <input id={`${prefix}-source`} maxLength={500} value={source} onChange={event => setSource(event.target.value)} />
      <button type="button" className="button" disabled={!complete || write.sending} onClick={() => void submit()}>미입고 잔량 옮기기</button>
      {write.notice && <p role={write.phase.kind === 'blocked' ? 'alert' : 'status'}>{write.notice}</p>}
    </div>
  </details>;
}
