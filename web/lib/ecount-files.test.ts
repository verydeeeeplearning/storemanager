import { describe, expect, it } from 'vitest';

import { featureMutation } from './manager-bff';
import { exportBody, type OrderProposalContext } from './order-actions';
import {
  ECOUNT_ORDER_FIELDS,
  ecountColumnsFromDraft,
  defaultEcountDraft,
  ecountDraftIsDefault,
  readEcountDraft,
} from './ecount-files';
import { exportFormatLabel } from './feature-vocab';

const ORDER: OrderProposalContext = {
  proposalVersion: 2,
  lines: [{ sku: 'beans', unit: 'kg', quantity: 8, unitCostKrw: 1000 }],
  exported: false,
  attested: false,
  arrived: false,
};

describe('이카운트 발주 파일 설정', () => {
  it('기본 열 이름은 8개이고 추정값임을 표시한다', () => {
    expect(ECOUNT_ORDER_FIELDS).toHaveLength(8);
    expect(ECOUNT_ORDER_FIELDS.map((item) => item.field)).toEqual([
      'order_date',
      'supplier_code',
      'item_code',
      'quantity',
      'unit',
      'unit_price_krw',
      'amount_krw',
      'memo',
    ]);
    expect(ecountDraftIsDefault(defaultEcountDraft())).toBe(true);
  });

  it('기본값이면 열 설정을 보내지 않는다', () => {
    expect(ecountColumnsFromDraft(defaultEcountDraft())).toEqual({ columns: undefined, problems: [] });
  });

  it('이름을 바꾸거나 열을 빼면 선택한 열만 기본 순서로 보낸다', () => {
    const draft = defaultEcountDraft();
    draft.item_code = { include: true, header: '자재코드' };
    draft.supplier_code = { include: false, header: '거래처코드' };
    const { columns, problems } = ecountColumnsFromDraft(draft);
    expect(problems).toEqual([]);
    expect(columns?.[0]).toEqual({ field: 'order_date', header: '일자' });
    expect(columns?.map((column) => column.field)).not.toContain('supplier_code');
    expect(columns?.find((column) => column.field === 'item_code')?.header).toBe('자재코드');
    expect(ecountDraftIsDefault(draft)).toBe(false);
  });

  it('빈 이름, 같은 이름, 너무 긴 이름, 열이 하나도 없는 설정은 문제로 알린다', () => {
    const empty = defaultEcountDraft();
    empty.quantity.header = '  ';
    expect(ecountColumnsFromDraft(empty).problems.join(' ')).toContain('열 이름');

    const dup = defaultEcountDraft();
    dup.quantity.header = '단가';
    expect(ecountColumnsFromDraft(dup).problems.join(' ')).toContain('같은 이름');

    const long = defaultEcountDraft();
    long.memo.header = 'x'.repeat(41);
    expect(ecountColumnsFromDraft(long).problems.length).toBeGreaterThan(0);

    const none = defaultEcountDraft();
    for (const item of ECOUNT_ORDER_FIELDS) none[item.field].include = false;
    expect(ecountColumnsFromDraft(none).problems.join(' ')).toContain('하나 이상');
  });

  it('저장된 설정은 모양이 맞을 때만 읽고 아니면 기본값으로 돌아간다', () => {
    expect(readEcountDraft(null)).toEqual(defaultEcountDraft());
    expect(readEcountDraft('not json')).toEqual(defaultEcountDraft());
    expect(readEcountDraft(JSON.stringify({ item_code: { include: 'yes', header: 1 } }))).toEqual(
      defaultEcountDraft(),
    );
    const saved = defaultEcountDraft();
    saved.item_code.header = '자재코드';
    expect(readEcountDraft(JSON.stringify(saved)).item_code.header).toBe('자재코드');
  });
});

describe('이카운트 내보내기 본문', () => {
  it('열 설정이 없으면 기존 본문 모양 그대로다', () => {
    const body = exportBody(ORDER, 'ecount_csv', 'order-export-1');
    expect(Object.keys(body).sort()).toEqual(['format', 'idempotencyKey', 'proposalVersion']);
    expect(featureMutation('order-export', body)).not.toBeNull();
  });

  it('열 설정이 있으면 BFF 검증기를 통과하고 그대로 간다', () => {
    const columns = [
      { field: 'item_code', header: '자재코드' },
      { field: 'quantity', header: '수량' },
    ];
    const body = exportBody(ORDER, 'ecount_csv', 'order-export-1', columns);
    expect(body.ecountColumns).toEqual(columns);
    expect(featureMutation('order-export', body)).not.toBeNull();
  });

  it('BFF 검증기는 모르는 필드, 빈 이름, 너무 많은 열을 거절한다', () => {
    const base = { proposalVersion: 2, format: 'ecount_csv', idempotencyKey: 'k' };
    const bad = [
      [{ field: 'nope', header: 'x' }],
      [{ field: 'item_code', header: '' }],
      [{ field: 'item_code', header: 'x'.repeat(41) }],
      [{ field: 'item_code', header: 'x', extra: 1 }],
      Array.from({ length: 9 }, () => ({ field: 'item_code', header: 'x' })),
      [],
    ];
    for (const ecountColumns of bad) {
      expect(featureMutation('order-export', { ...base, ecountColumns }), JSON.stringify(ecountColumns)).toBeNull();
    }
  });

  it('이카운트 형식 이름을 화면 라벨로 바꾼다', () => {
    expect(exportFormatLabel('ecount_csv')).toContain('이카운트');
    expect(exportFormatLabel('ecount_csv')).not.toContain('ecount_csv');
  });
});
