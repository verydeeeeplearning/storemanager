import { expect, it, vi } from 'vitest';
import { renderToString } from 'react-dom/server';
import { InventoryEntryForm } from './InventoryEntryForm';
import { OrderProposalStart } from './OrderProposalStart';
import { OrderProposalActions } from './OrderProposalActions';
import { InventoryDemandSection } from './InventoryDemandSection';
import { InventoryMovementForm } from './InventoryMovementForm';
import { StockReservationSection } from './StockReservationSection';

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: () => {} }) }));

it.each([
  ['수요', <InventoryDemandSection key="demand" storeId="store" />],
  ['입출고', <InventoryMovementForm key="movement" storeId="store" inventory={undefined} />],
  ['예약', <StockReservationSection key="reservation" storeId="store" />],
])('먼저 연 %s 폼은 화면 연결 전 입력을 받지 않는다', (_name, node) => {
  const container = document.createElement('div');
  container.innerHTML = renderToString(node);
  container.querySelector('details')!.open = true;
  const inputs = [...container.querySelectorAll('input,select')];
  expect(inputs.length).toBeGreaterThan(0);
  for (const input of inputs) expect(input.matches(':disabled'), input.id).toBe(true);
});

it('서버가 보낸 재고·발주 버튼은 화면 연결 전 클릭을 받지 않는다', () => {
  const nodes = [
    { node: <InventoryEntryForm storeId="store" inventory={undefined} />,
      labels: ['재고 적기', '발주 규칙 정하기'] },
    { node: <OrderProposalStart storeId="store" businessDate="2026-10-17"
      inventory={{ items: [{ sku: 'beans', unit: 'kg', policyVersion: 0 }] }} />,
      labels: ['발주안 만들기'] },
    { node: <OrderProposalActions proposalId="proposal" order={{ proposalVersion: 1,
      lines: [{ sku: 'beans', unit: 'kg', quantity: 7, unitCostKrw: 1000 }],
      exported: false, attested: true, arrived: false }} />,
      labels: ['수량 고치기', '주문했다고 적기', '받았다고 적기'] },
  ];
  for (const { node, labels } of nodes) {
    const container = document.createElement('div');
    container.innerHTML = renderToString(node);
    for (const label of labels) {
      const button = Array.from(container.querySelectorAll('button'))
        .find(item => item.textContent?.trim() === label);
      expect(button?.disabled, label).toBe(true);
    }
  }
});
