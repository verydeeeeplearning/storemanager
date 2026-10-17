import { expect, it } from 'vitest';
import { featureMutation } from './manager-bff';
import { parseInventoryView } from './feature-views';

const storeId = '22222222-2222-4222-8222-222222222222';
const count = { storeId, observedAt: '2026-10-16T00:00:00Z', sourceMode: 'USER_INPUT',
  sourceWatermark: '실사 1', idempotencyKey: 'count:001', snapshotBasis: 'physical_count',
  expectedLedgerRevision: 3, lines: [{ sku: '원두', quantity: '0.999999999', unit: 'kg',
    dailyUsageUnits: 0.5, unitCostKrw: 1000, confidence: 1 }] };

it('재고의 소수 정밀도와 실사 기준만 받는다', () => {
  expect(featureMutation('inventory-snapshot', count)).toEqual(count);
  for (const quantity of ['0.9999999999', '-1', '1000000000000.1', 'NaN', '1e4']) {
    expect(featureMutation('inventory-snapshot', { ...count,
      lines: [{ ...count.lines[0], quantity }] })).toBeNull();
  }
  expect(featureMutation('inventory-snapshot', { ...count, tenantId: 'other' })).toBeNull();
  expect(featureMutation('inventory-snapshot', { ...count, expectedLedgerRevision: -1 })).toBeNull();
});

it('수기 이동은 공급자 receipt나 재고 버전을 지정할 수 없다', () => {
  const body = { storeId, sku: '원두', quantity: '-0.001', unit: 'kg', kind: 'waste',
    occurredAt: '2026-10-16T00:00:00Z', sourceRef: '폐기표 1', idempotencyKey: 'movement:1' };
  expect(featureMutation('inventory-movement', body)).toEqual(body);
  expect(featureMutation('inventory-movement', { ...body, evidenceBasis: 'provider' })).toBeNull();
  expect(featureMutation('inventory-movement', { ...body, recordedRevision: 1 })).toBeNull();
  expect(featureMutation('inventory-movement', { ...body, quantity: 0 })).toBeNull();
});

it('현재 이동 기준을 실사 폼에 넘기며 불명확한 재고를 잔량으로 표시하지 않는다', () => {
  expect(parseInventoryView({ snapshot: null, ledger_revision: 3, items: [] })?.inventory)
    .toMatchObject({ ledgerRevision: 3 });
  const result = parseInventoryView({ ledger_revision: 4, snapshot: {}, items: [
    { sku: '원두', unit: 'kg', quantity: 9, available_quantity: null,
      status: 'blocked', warnings: ['inclusion_unknown'] },
    { sku: '우유', unit: 'L', quantity: '0.999999999', available_quantity: '0.999999999', status: 'proposal_ready' },
  ] });
  expect(result?.items[0].meta).toBeUndefined();
  expect(result?.items[0].lines?.[0].value).toContain('실사');
  expect(result?.items[1].meta).toBe('남은 재고 0.999999999 L');
});
