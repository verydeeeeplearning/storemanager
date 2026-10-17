import { describe, expect, it } from 'vitest';

import {
  SALES_IMPORT_MAX_BASE64_CHARS,
  bytesToBase64,
  confirmCommand,
  describeFileError,
  describeRowError,
  importCommand,
  kindLabel,
  parseBatch,
  parseBatchDetail,
  parseHistory,
  parsePreview,
  parseReconciliation,
  salesImportFailureMessage,
  shiftDate,
  unitsByKind,
  type SalesMenuReconciliation,
} from './sales-import';
import { seoulDate } from './business-date';

const STORE = 'aaaaaaaa-1111-4111-8111-111111111111';
const DIGEST = 'a'.repeat(64);
const BATCH = {
  batch_id: 'bbbbbbbb-2222-4222-8222-222222222222',
  store_id: STORE,
  source_label: '합성-파일',
  format_key: 'storeos-sales-csv-v1',
  format_status: 'verified',
  file_sha256: 'c'.repeat(64),
  byte_size: 120,
  row_total: 3,
  row_applied: 2,
  row_skipped_existing: 1,
  row_invalid: 0,
  accepted_invalid_rows: false,
  created_at: '2026-10-10T03:00:00Z',
  deduplicated: false,
};
const PREVIEW = {
  format: { key: 'storeos-sales-csv-v1', label: 'Store OS 매출 CSV', status: 'verified', basis: 'sale' },
  mapping: { business_date: 'business_date' },
  headers: ['business_date'],
  suggested_mapping: {},
  encoding: 'utf-8',
  file_sha256: 'c'.repeat(64),
  byte_size: 10,
  identity_basis: 'source_row_id',
  file_errors: [],
  counts: { total: 1, valid: 1, invalid: 0, new: 1, already_imported: 0 },
  other_source_pair_count: 0,
  previous_batch: null,
  can_confirm: true,
  can_confirm_valid_rows_only: true,
  approval_digest: DIGEST,
  rows: [
    {
      row_no: 2,
      business_date: '2026-09-01',
      menu_id: 'americano',
      units_sold: 3,
      amount_krw: null,
      state: 'new',
      error_codes: [],
    },
  ],
};

describe('응답 해석', () => {
  it('정상 미리보기와 이력을 받아들인다', () => {
    expect(parsePreview(PREVIEW)).not.toBeNull();
    expect(parseHistory({ items: [BATCH] })).toHaveLength(1);
    expect(parseBatch(BATCH)).not.toBeNull();
    expect(parseBatchDetail({ batch: BATCH, rows: [] })).not.toBeNull();
  });

  it('모양이 어긋나면 null이다 — 일부만 맞는 응답을 믿지 않는다', () => {
    expect(parsePreview({ ...PREVIEW, counts: { total: 1 } })).toBeNull();
    expect(parsePreview({ ...PREVIEW, rows: [{ row_no: 'x' }] })).toBeNull();
    expect(parsePreview({ ...PREVIEW, previous_batch: { batch_id: 'no' } })).toBeNull();
    expect(parseHistory({ items: [{ ...BATCH, batch_id: 'no' }] })).toBeNull();
    expect(parseBatchDetail({ batch: BATCH, rows: [{ row_no: 2 }] })).toBeNull();
    expect(parseReconciliation({ days: 'x', semantics: {} })).toBeNull();
    expect(parseReconciliation({ days: [], semantics: {} })).not.toBeNull();
  });
});

describe('BFF 요청 본문 검증', () => {
  const base = { store_id: STORE, source_label: '합성-파일', content_base64: 'aGVsbG8=' };

  it('허용 필드만 남기고 문자열을 다듬는다', () => {
    expect(importCommand({ ...base, source_label: '  합성-파일  ', file_name: 'a.csv' })).toEqual({
      ...base,
      file_name: 'a.csv',
    });
    expect(
      importCommand({ ...base, column_mapping: { business_date: '날짜', menu_id: '상품' } }),
    ).toEqual({ ...base, column_mapping: { business_date: '날짜', menu_id: '상품' } });
  });

  it('모르는 필드, 잘못된 매장, 잘못된 base64, 과대 크기를 거절한다', () => {
    expect(importCommand({ ...base, extra: 1 })).toBeNull();
    expect(importCommand({ ...base, store_id: 'x' })).toBeNull();
    expect(importCommand({ ...base, content_base64: 'not base64!' })).toBeNull();
    expect(importCommand({ ...base, content_base64: '' })).toBeNull();
    expect(
      importCommand({ ...base, content_base64: 'A'.repeat(SALES_IMPORT_MAX_BASE64_CHARS + 1) }),
    ).toBeNull();
    expect(importCommand({ ...base, source_label: 'a\nb' })).toBeNull();
    expect(importCommand({ ...base, source_label: 'x'.repeat(65) })).toBeNull();
    expect(importCommand({ ...base, column_mapping: { price: '금액' } })).toBeNull();
    expect(importCommand({ ...base, format_key: 'Bad Key' })).toBeNull();
    expect(importCommand(null)).toBeNull();
    expect(importCommand([])).toBeNull();
  });

  it('확정은 미리보기 검증값을 요구하고 오류 행 제외는 기본이 거짓이다', () => {
    expect(confirmCommand({ ...base, approval_digest: DIGEST })).toEqual({
      ...base,
      approval_digest: DIGEST,
      accept_invalid_rows: false,
    });
    expect(confirmCommand({ ...base, approval_digest: DIGEST, accept_invalid_rows: true })).toMatchObject({
      accept_invalid_rows: true,
    });
    expect(confirmCommand(base)).toBeNull();
    expect(confirmCommand({ ...base, approval_digest: 'ABC' })).toBeNull();
    expect(confirmCommand({ ...base, approval_digest: DIGEST, accept_invalid_rows: 'yes' })).toBeNull();
  });
});

describe('문구', () => {
  it('필수 열 누락은 열 이름을 한국어로 말한다', () => {
    expect(describeFileError('missing_required_column:units_sold')).toContain('판매 수량');
    expect(describeFileError('mapping_required')).toContain('직접 지정');
  });

  it('모르는 코드도 영문 코드를 화면에 흘리지 않는다', () => {
    expect(describeFileError('brand_new_code')).not.toContain('brand_new_code');
    expect(describeRowError('brand_new_code')).not.toContain('brand_new_code');
    expect(describeRowError('units_invalid')).toContain('1 이상');
  });

  it('상태 코드별 안내가 원인을 구분한다', () => {
    expect(salesImportFailureMessage(403, null)).toContain('권한');
    expect(salesImportFailureMessage(409, { detail: 'preview_changed' })).toContain('다시 실행');
    expect(salesImportFailureMessage(409, { detail: 'store_not_accepting_data' })).toContain('이용 종료');
    expect(salesImportFailureMessage(422, { detail: 'invalid_rows_present' })).toContain('오류 행');
    expect(
      salesImportFailureMessage(422, { detail: { code: 'import_rejected', codes: ['file_too_large'] } }),
    ).toContain('1MiB');
    expect(salesImportFailureMessage(500, null)).toContain('잠시 후');
  });
});

describe('도우미', () => {
  it('큰 배열과 한글 바이트도 base64로 왕복한다', () => {
    const big = new Uint8Array(200_000).map((_, index) => index % 251);
    const text = bytesToBase64(big);
    const back = Uint8Array.from(atob(text), (char) => char.charCodeAt(0));
    expect(back.length).toBe(big.length);
    expect(back[199_999]).toBe(big[199_999]);
    const korean = new TextEncoder().encode('아메리카노');
    expect(new TextDecoder().decode(Uint8Array.from(atob(bytesToBase64(korean)), (c) => c.charCodeAt(0)))).toBe('아메리카노');
  });

  it('한국 날짜는 서울 기준이다', () => {
    expect(seoulDate(new Date('2026-10-09T16:00:00Z'))).toBe('2026-10-10');
    expect(seoulDate(new Date('2026-10-09T14:59:00Z'))).toBe('2026-10-09');
    expect(shiftDate('2026-10-10', -6)).toBe('2026-10-04');
    expect(shiftDate('2026-03-01', -1)).toBe('2026-02-28');
  });

  it('원천별 수량은 없는 원천을 0이 아니라 null로 둔다', () => {
    const menu: SalesMenuReconciliation = {
      menu_id: 'a',
      status: 'missing_in_source',
      by_kind: [{ kind: 'pos', row_count: 2, units: 0, amount_krw: null }],
      counted_kind: 'pos',
      counted_units: 0,
      missing_kinds: ['file_import'],
      units_spread: 0,
      amount_status: 'not_comparable',
    };
    expect(unitsByKind(menu)).toEqual({ pos: 0, file_import: null, manual_entry: null, correction: null });
    expect(kindLabel('file_import')).toBe('파일');
    expect(kindLabel(null)).toBe('없음');
  });
});
