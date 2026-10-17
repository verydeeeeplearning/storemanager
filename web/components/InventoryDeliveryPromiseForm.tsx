'use client';

import { useId, useRef, useState } from 'react';
import { useWriteAction } from '@/lib/use-write-action';
import { WRITE_SUBJECTS } from '@/lib/write-action';

export function InventoryDeliveryPromiseForm({ allocationId, onApplied }: {
  allocationId: string; onApplied: () => Promise<void>;
}) {
  const prefix = useId();
  const [expected, setExpected] = useState('');
  const [unknown, setUnknown] = useState(false);
  const [occurred, setOccurred] = useState('');
  const [source, setSource] = useState('');
  const pending = useRef<{ content: string; body: Record<string, unknown> } | null>(null);
  const write = useWriteAction({ envelope: 'item', subject: WRITE_SUBJECTS.inventory });
  const complete = source.trim() && occurred && (unknown || expected);
  async function submit() {
    if (!complete) return;
    const draft = { expectedArrival: unknown ? null : new Date(expected).toISOString(),
      occurredAt: new Date(occurred).toISOString(), sourceRef: source.trim() };
    const content = JSON.stringify(draft);
    if (pending.current?.content !== content) pending.current = { content,
      body: { ...draft, idempotencyKey: `delivery-promise:${crypto.randomUUID()}` } };
    const { outcome } = await write.send({
      url: `/api/inventory/allocations/${allocationId}/delivery-promises`, body: pending.current.body,
    });
    if (outcome.kind !== 'applied') return;
    pending.current = null; setSource(''); setExpected(''); setOccurred(''); setUnknown(false);
    write.finish('납기 확인을 기록했습니다. 주문 잔량과 수량 수락은 그대로입니다.');
    await onApplied();
  }
  return <details>
    <summary>납기 확인 기록하기</summary>
    <div className="support-form">
      <p className="reg-hint">전화·메시지로 확인한 일정을 기록합니다. 수량 수락·취소는 별도로 확인합니다.</p>
      <label htmlFor={`${prefix}-unknown`}>
        <input id={`${prefix}-unknown`} type="checkbox" checked={unknown} onChange={event => setUnknown(event.target.checked)} />
        현재 입고 예정일을 모릅니다
      </label>
      <label htmlFor={`${prefix}-expected`}>새로 확인한 입고 예정일</label>
      <input id={`${prefix}-expected`} type="datetime-local" step="1" disabled={unknown} value={expected} onChange={event => setExpected(event.target.value)} />
      <label htmlFor={`${prefix}-occurred`}>납기를 확인한 시각</label>
      <input id={`${prefix}-occurred`} type="datetime-local" step="1" value={occurred} onChange={event => setOccurred(event.target.value)} />
      <label htmlFor={`${prefix}-source`}>납기 확인 근거</label>
      <input id={`${prefix}-source`} maxLength={500} value={source} onChange={event => setSource(event.target.value)} />
      <button type="button" className="button" disabled={!complete || write.sending} onClick={() => void submit()}>납기 확인 저장</button>
      {write.notice && <p role={write.phase.kind === 'blocked' ? 'alert' : 'status'}>{write.notice}</p>}
    </div>
  </details>;
}
