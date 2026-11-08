import { describe, expect, it } from 'vitest';
import * as rules from './tax-handoff';
import { TAX_DOCUMENT, TAX_STORE, taxUpload, taxWorkspace } from '@/test/tax-packet-fixture';

const scope = { storeId: TAX_STORE, start: '2026-09-01', end: '2026-09-30' };
const other = '99999999-9999-4999-8999-999999999999';
const digest = 'c'.repeat(64);
const receipt = { trackId: TAX_DOCUMENT, storeId: TAX_STORE, docId: 'doc-v2-synthetic',
  contentHash: digest, size: 5, ingestStatus: 'pending' };
function parseReceipt(value: unknown) {
  const fn = (rules as unknown as { parseTaxUploadReceipt?: (v: unknown, scope: unknown) => unknown }).parseTaxUploadReceipt;
  expect(fn).toBeTypeOf('function');
  return fn!(value, { storeId: TAX_STORE, contentHash: digest, size: 5 });
}
function parseStatus(value: unknown) {
  const fn = (rules as unknown as { parseTaxUploadStatus?: (v: unknown, scope: unknown) => unknown }).parseTaxUploadStatus;
  expect(fn).toBeTypeOf('function');
  return fn!(value, { trackId: TAX_DOCUMENT, storeId: TAX_STORE });
}

describe('세무 업로드의 원본과 상태 결속', () => {
  it('대기·실패·공통 문서를 읽되 처리된 증빙을 만들지 않는다', () => {
    const state = taxWorkspace({ documents: [], links: [], packets: [], uploads: [
      taxUpload(), taxUpload({ track_id: other, store_id: null, ingest_status: 'failed' }),
    ] });
    expect(rules.parseTaxWorkspace(state, scope)).toEqual(state);
  });
  it.each([
    { store_id: other }, { track_id: 'invalid' }, { ingest_status: 'unknown' },
    { ingest_status: { toString: (): string => 'processed' } }, { title: '' },
    { uploaded_at: '2026-10-17T01:00:00' },
  ])('업로드의 잘못된 범위나 상태를 거절한다: %j', (values) => {
    const upload = Object.assign(taxUpload(), values);
    expect(rules.parseTaxWorkspace(taxWorkspace({ documents: [], uploads: [upload] }), scope)).toBeNull();
  });
  it('중복 잡과 대기 잡을 처리된 원본으로 함께 표시하는 응답을 거절한다', () => {
    expect(rules.parseTaxWorkspace(taxWorkspace({ uploads: [taxUpload(), taxUpload()] }), scope)).toBeNull();
    expect(rules.parseTaxWorkspace(taxWorkspace({ uploads: [taxUpload()] }), scope)).toBeNull();
    expect(rules.parseTaxWorkspace(taxWorkspace({ uploads: [taxUpload({ ingest_status: 'processed' })] }), scope)).not.toBeNull();
  });
  it('업로드 목록이 없는 이전 응답은 빈 목록으로 읽는다', () => {
    const body = taxWorkspace(); delete body.uploads;
    expect(rules.parseTaxWorkspace(body, scope)?.uploads).toEqual([]);
    expect(rules.parseTaxWorkspace({ ...body, uploads: null }, scope)).toBeNull();
  });
  it('접수증의 매장·원본 해시·크기를 검증한다', () => {
    expect(parseReceipt(receipt)).toMatchObject({ trackId: TAX_DOCUMENT, storeId: TAX_STORE, ingestStatus: 'pending' });
  });
  it.each([
    { storeId: other }, { contentHash: 'd'.repeat(64) }, { size: 6 },
    { size: '5' }, { trackId: 'invalid' }, { docId: '' }, { ingestStatus: 'unknown' },
  ])('다른 원본 접수증이나 알 수 없는 상태는 거절한다: %j', (values) => {
    expect(parseReceipt({ ...receipt, ...values })).toBeNull();
  });
  it('상태 응답은 요청한 잡과 매장에 결속한다', () => {
    const value = { trackId: TAX_DOCUMENT, storeId: TAX_STORE, ingestStatus: 'processed' };
    expect(parseStatus(value)).toBe('processed');
    expect(parseStatus({ ...value, trackId: other })).toBeNull();
    expect(parseStatus({ ...value, storeId: other })).toBeNull();
    expect(parseStatus({ ...value, ingestStatus: 'toString' })).toBeNull();
  });
});
