import { expect, it } from 'vitest';
import { featureMutation } from './manager-bff';

const body = { kind: 'release', quantity: '0.999999999999', unit: 'kg',
  occurredAt: '2026-10-16T00:00:00Z', sourceRef: 'manual:cancel', idempotencyKey: 'release-key' };
it('변환 뒤 남은 예약 해제의 소수 12자리를 보존한다', () => {
  expect(featureMutation('stock-reservation-event', body)).toEqual(body);
  expect(featureMutation('stock-reservation-event', { ...body, kind: 'consume' })).toBeNull();
});
it('임의 권한·매장·외부 성공 주장은 이벤트 본문으로 전달하지 않는다', () => {
  for (const field of ['actorId', 'storeId', 'runId', 'externalEffect', 'evidenceBasis']) {
    expect(featureMutation('stock-reservation-event', { ...body, [field]: 'forged' })).toBeNull();
  }
  expect(featureMutation('stock-reservation-event', { ...body, quantity: '1e-12' })).toBeNull();
});
