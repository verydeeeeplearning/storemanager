import { expect, it } from 'vitest';
import { parseWithdrawnSources } from './document-revisions';

const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const row = { templateId: id, templateVersion: 1, itemId: 'check', itemLabel: '점검',
  operationKind: 'open', storeId: null, docId: 'synthetic', trackId: id, pageIndex: 0,
  manifestDigest: 'a'.repeat(64), excerptHash: 'b'.repeat(64), reason: 'source_deleted',
  withdrawnAt: '2026-10-13T00:00:00+00:00', stillGrounded: false };

it('keeps empty, withdrawn, and still-grounded source states distinct', () => {
  expect(parseWithdrawnSources([])).toEqual([]);
  expect(parseWithdrawnSources([row, { ...row, stillGrounded: true }])).toHaveLength(2);
  expect(parseWithdrawnSources({ detail: 'unavailable' })).toBeNull();
});
it('rejects malformed status, dates, scope, digests and an oversized response', () => {
  for (const change of [{ stillGrounded: 'false' }, { withdrawnAt: 'bad' }, { storeId: 'other' },
    { manifestDigest: 'bad' }, { reason: 'deleted_by_model' }, { pageIndex: -1 }]) {
    expect(parseWithdrawnSources([{ ...row, ...change }])).toBeNull();
  }
  expect(parseWithdrawnSources(Array.from({ length: 101 }, () => row))).toBeNull();
});
