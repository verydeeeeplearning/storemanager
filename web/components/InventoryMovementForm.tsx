'use client';

import { useRouter } from 'next/navigation';
import { useId, useRef, useState } from 'react';
import type { InventoryEntryContext } from '@/lib/feature-views';
import { stockAmount } from '@/lib/inventory-entry';
import { useWriteAction } from '@/lib/use-write-action';
import { useHydrated } from '@/lib/use-hydrated';
import { WRITE_SUBJECTS } from '@/lib/write-action';

export function InventoryMovementForm({ storeId, inventory }: {
  storeId: string; inventory: InventoryEntryContext | undefined;
}) {
  const router = useRouter();
  const hydrated = useHydrated();
  const prefix = useId();
  const [sku, setSku] = useState('');
  const [quantity, setQuantity] = useState('');
  const [kind, setKind] = useState<'receipt' | 'sale' | 'waste'>('receipt');
  const [source, setSource] = useState('');
  const pending = useRef<{ content: string; body: Record<string, unknown> } | null>(null);
  const write = useWriteAction({ envelope: 'item', subject: WRITE_SUBJECTS.inventory });
  const item = inventory?.items.find(item => item.sku === sku);
  const amount = stockAmount(quantity);
  const complete = item !== undefined && amount !== null && Number(amount) > 0 && source.trim().length > 0;

  async function submit() {
    if (!complete || !item) return;
    const draft = { storeId, sku, unit: item.unit, quantity: kind === 'receipt' ? amount : `-${amount}`,
      kind, sourceRef: source.trim() };
    const content = JSON.stringify(draft);
    if (pending.current?.content !== content) {
      pending.current = { content, body: { ...draft, occurredAt: new Date().toISOString(),
        idempotencyKey: `inventory-movement:${crypto.randomUUID()}` } };
    }
    const { outcome } = await write.send({ url: '/api/inventory/movements', body: pending.current.body });
    if (outcome.kind !== 'applied') return;
    pending.current = null;
    setQuantity('');
    setSource('');
    write.finish('입출고를 기록했습니다. 현재 재고를 다시 계산합니다.');
    router.refresh();
  }

  return <details className="pending-wiring" suppressHydrationWarning>
    <summary>입고·판매·폐기 기록</summary>
    <p className="reg-hint">지금 발생한 수량을 기록합니다. 같은 입고를 주문 입고 화면과 중복해서 적지 마세요. 과거 기록이 빠졌다면 재고를 다시 세어 기록해 주세요.</p>
    <fieldset className="support-form" disabled={!hydrated} style={{ border: 0, padding: 0, marginInline: 0 }}>
      <label htmlFor={`${prefix}-sku`}>기록할 품목</label>
      <select id={`${prefix}-sku`} value={sku} onChange={event => setSku(event.target.value)}>
        <option value="">품목 선택</option>
        {inventory?.items.map(item => <option key={item.sku} value={item.sku}>{item.sku} ({item.unit})</option>)}
      </select>
      <label htmlFor={`${prefix}-kind`}>기록 종류</label>
      <select id={`${prefix}-kind`} value={kind} onChange={event => setKind(event.target.value as typeof kind)}>
        <option value="receipt">입고</option><option value="sale">판매·사용</option><option value="waste">폐기</option>
      </select>
      <label htmlFor={`${prefix}-quantity`}>입출고 수량{item ? ` (${item.unit})` : ''}</label>
      <input id={`${prefix}-quantity`} inputMode="decimal" value={quantity} onChange={event => setQuantity(event.target.value)} />
      <label htmlFor={`${prefix}-source`}>입출고 근거</label>
      <input id={`${prefix}-source`} maxLength={500} value={source} onChange={event => setSource(event.target.value)} placeholder="예) 오늘 납품서 1번" />
      <button type="button" className="button" disabled={!complete || write.sending} onClick={() => void submit()}>
        {write.sending ? '기록 중' : '입출고 기록하기'}
      </button>
      {write.notice && <p role={write.phase.kind === 'blocked' ? 'alert' : 'status'}>{write.notice}</p>}
    </fieldset>
  </details>;
}
