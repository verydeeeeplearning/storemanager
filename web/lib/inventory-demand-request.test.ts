import { expect, it } from 'vitest';
import { featureMutation } from './manager-bff';
import { demandAmount } from './inventory-demand';

it('다른 기간 배분은 전체 잔량 기준과 대상만 받고 실행 권한·입고 주입을 거절한다', () => {
  const body = { targetDemandId: '22222222-2222-4222-8222-222222222222',
    expectedPendingQuantity: '5', unit: 'kg', sourceRef: '다음 행사 배분', idempotencyKey: 'move:1' };
  expect(featureMutation('inventory-pending-reallocation', body)).toEqual(body);
  for (const quantity of ['3', '0.000000000000000000001', null]) {
    const partial = { ...body, transferQuantity: quantity };
    expect(featureMutation('inventory-pending-reallocation', partial)).toEqual(partial);
  }
  for (const quantity of ['0', '-1', 'NaN', '1000001', '0.0000000000000000000001', 3]) {
    expect(featureMutation('inventory-pending-reallocation', { ...body, transferQuantity: quantity })).toBeNull();
  }
  for (const field of ['tenantId', 'storeId', 'actorId', 'runId', 'receivedQuantity', 'approved']) {
    expect(featureMutation('inventory-pending-reallocation', { ...body, [field]: 'forged' })).toBeNull();
  }
  expect(featureMutation('inventory-pending-reallocation', { ...body, expectedPendingQuantity: '0' })).toBeNull();
});

const storeId = '22222222-2222-4222-8222-222222222222';
const demand = { storeId, sku: '원두', unit: 'kg', quantity: '7', sourceRef: '행사 물량',
  neededFrom: '2026-10-17T10:00:00+09:00', neededUntil: '2026-10-17T18:00:00+09:00',
  substitutions: [{ sku: '디카페인', unit: 'g', equivalentUnits: '0.0009' }] };
const event = { kind: 'cancelled', occurredAt: '2026-10-16T10:00:00+09:00', sourceRef: '통화', idempotencyKey: 'supplier:1' };

it('수요와 대체품·공급 사실의 권한 필드 및 유효 기간을 검사한다', () => {
  expect(featureMutation('inventory-demand', demand)).toEqual(demand);
  expect(featureMutation('inventory-demand', { ...demand, neededUntil: '2026-10-16T09:00:00+09:00' })).toBeNull();
  expect(featureMutation('inventory-demand', { ...demand, substitutions: [{ ...demand.substitutions[0], equivalentUnits: '1e-9' }] })).toBeNull();
  for (const field of ['actorId', 'tenantId', 'role', 'runId']) {
    expect(featureMutation('inventory-demand', { ...demand, [field]: 'forged' })).toBeNull();
    expect(featureMutation('inventory-supplier-event', { ...event, [field]: 'forged' })).toBeNull();
  }
});

it('전량 취소와 정확한 부분 수락·취소 수량을 보존한다', () => {
  expect(featureMutation('inventory-supplier-event', event)).toEqual(event);
  const partial = { ...event, quantity: '0.000000000000000000001', unit: 'kg' };
  expect(featureMutation('inventory-supplier-event', partial)).toEqual(partial);
  expect(featureMutation('inventory-supplier-event', { ...partial, kind: 'accepted' })).toEqual({ ...partial, kind: 'accepted' });
  expect(featureMutation('inventory-supplier-event', { ...event, quantity: '1' })).toBeNull();
  expect(featureMutation('inventory-supplier-event', { ...partial, quantity: '1000000.000000000000000000001' })).toBeNull();
  expect(demandAmount('1000000.000000001')).toBeNull();
});

it('납기는 명시한 예정일 또는 미확인만 받으며 권한과 수량을 받지 않는다', () => {
  const promise = { expectedArrival: null, occurredAt: event.occurredAt,
    sourceRef: '일정 미확인', idempotencyKey: 'promise:unknown' };
  expect(featureMutation('inventory-delivery-promise', promise)).toEqual(promise);
  expect(featureMutation('inventory-delivery-promise', { ...promise, expectedArrival: demand.neededFrom })).toEqual({ ...promise, expectedArrival: demand.neededFrom });
  for (const field of ['tenantId', 'storeId', 'actorId', 'quantity', 'providerReceipt', 'createdBy']) {
    expect(featureMutation('inventory-delivery-promise', { ...promise, [field]: 'forged' })).toBeNull();
  }
  const { expectedArrival: _omitted, ...missing } = promise;
  expect(featureMutation('inventory-delivery-promise', missing)).toBeNull();
});

it('발주 연결은 불변 판과 품목·도착시각만 받는다', () => {
  const body = { proposalId: storeId, proposalVersion: 1, sku: '원두', availableAt: demand.neededFrom };
  expect(featureMutation('inventory-order-allocation', body)).toEqual(body);
  expect(featureMutation('inventory-order-allocation', { ...body, quantity: '7' })).toBeNull();
  expect(featureMutation('inventory-order-allocation', { ...body, proposalVersion: 0 })).toBeNull();
});

it('기존 입고 배정에 외부 효과나 권한·실행 신원을 끼워 넣지 못한다', () => {
  const body = { sourceReceiptId: storeId, quantity: '0.000000001', unit: 'kg', idempotencyKey: 'stock-assignment:1' };
  expect(featureMutation('inventory-received-stock', body)).toEqual(body);
  for (const field of ['actorId', 'runId', 'tenantId', 'role', 'providerReceipt', 'externalEffect']) {
    expect(featureMutation('inventory-received-stock', { ...body, [field]: 'forged' })).toBeNull();
  }
});
