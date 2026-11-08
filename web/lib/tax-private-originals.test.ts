import { describe, expect, it } from 'vitest';
import * as rules from './tax-handoff';
import { TAX_DOCUMENT, TAX_STORE, taxOriginal, taxWorkspace } from '@/test/tax-packet-fixture';

const other = '99999999-9999-4999-8999-999999999999';
const scope = { storeId: TAX_STORE, start: '2026-09-01', end: '2026-09-30' };
function parse(value: unknown, expected: Record<string, unknown> = {}) {
  const fn = (rules as unknown as { parseTaxOriginal?: (v: unknown, e: unknown) => unknown }).parseTaxOriginal;
  expect(fn).toBeTypeOf('function');
  return fn!(value, { storeId: TAX_STORE, originalRef: TAX_DOCUMENT,
    contentHash: 'c'.repeat(64), size: 5, manifestHash: 'd'.repeat(64), ...expected });
}
describe('세무 전용 원본의 보관 확인', () => {
  it('확장자 허용 목록을 명시적으로 읽고 객체 기본 속성은 파일 형식으로 사용하지 않는다', () => {
    expect(rules.taxOriginalContentType('photo.JPG')).toBe('image/jpeg');
    expect(rules.taxOriginalContentType('receipt.docx')).toContain('wordprocessingml');
    for (const name of ['receipt.exe', 'constructor', 'toString', 'receipt.__proto__']) {
      expect(rules.taxOriginalContentType(name)).toBeNull();
    }
  });
  it('대기와 보관 확인을 읽고 바이트·범위·불변 정보에 응답을 결속한다', () => {
    expect(parse(taxOriginal())).toEqual(taxOriginal());
    const ready = taxOriginal({ storage_state: 'ready', stored_at: '2026-10-17T00:00:01Z' });
    expect(parse(ready)).toEqual(ready);
  });
  it.each([
    { original_ref: other }, { store_id: other }, { original_sha256: 'e'.repeat(64) },
    { byte_size: 6 }, { byte_size: true }, { manifest_sha256: 'e'.repeat(64) },
    { filename: '' }, { content_type: 'application/x-executable' },
    { created_at: '2026-10-17T00:00:00' }, { storage_state: 'processed' },
    { stored_at: '2026-10-17T00:00:01Z' }, { storage_state: 'ready', stored_at: null },
    { storage_state: 'ready', stored_at: '2026-10-16T00:00:00Z' },
  ])('다른 원본이나 거짓 보관 확인을 거절한다: %j', (values) => {
    expect(parse({ ...taxOriginal(), ...values })).toBeNull();
  });
  it('화면용 반환값에 원본 본문이나 내부 저장 키를 포함하지 않는다', () => {
    expect(parse({ ...taxOriginal(), pending_content: 'private', blob_key: 'internal' })).toEqual(taxOriginal());
    const workspace = taxWorkspace({ documents: [], originals: [Object.assign(taxOriginal(), { pending_content: 'private' })] });
    expect(rules.parseTaxWorkspace(workspace, scope)?.originals).toEqual([taxOriginal()]);
  });
  it('재방문 대기 원본은 조회하되 증빙 선택을 허용하지 않는다', () => {
    const value = taxWorkspace({ documents: [], originals: [taxOriginal()] });
    expect(rules.parseTaxWorkspace(value, scope)).toEqual(value);
    expect(rules.parseTaxWorkspace(taxWorkspace({ originals: [taxOriginal()] }), scope)).toBeNull();
  });
  it('매장 밖 원본·중복 원본·다른 해시의 증빙 선택을 거절한다', () => {
    const ready = taxOriginal({ storage_state: 'ready', stored_at: '2026-10-17T00:00:01Z' });
    expect(rules.parseTaxWorkspace(taxWorkspace({ originals: [ready] }), scope)).not.toBeNull();
    for (const originals of [[{ ...ready, store_id: other }], [ready, ready],
      [{ ...ready, original_sha256: 'e'.repeat(64) }], [{ ...ready, manifest_sha256: 'e'.repeat(64) }]]) {
      expect(rules.parseTaxWorkspace(taxWorkspace({ originals }), scope)).toBeNull();
    }
  });
  it('이전 작업 공간의 생략된 목록은 빈 목록으로 읽고 null은 거절한다', () => {
    const value = taxWorkspace(); delete value.originals;
    expect(rules.parseTaxWorkspace(value, scope)?.originals).toEqual([]);
    expect(rules.parseTaxWorkspace({ ...value, originals: null }, scope)).toBeNull();
  });
});
