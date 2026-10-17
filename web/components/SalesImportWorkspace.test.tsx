import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { SalesImportWorkspace } from './SalesImportWorkspace';

const STORE = 'aaaaaaaa-1111-4111-8111-111111111111';
const BATCH_ID = 'bbbbbbbb-2222-4222-8222-222222222222';
const DIGEST = 'a'.repeat(64);

const BATCH = {
  batch_id: BATCH_ID,
  store_id: STORE,
  source_label: '합성-파일',
  format_key: 'storeos-sales-csv-v1',
  format_status: 'verified',
  file_sha256: 'c'.repeat(64),
  byte_size: 100,
  row_total: 2,
  row_applied: 2,
  row_skipped_existing: 0,
  row_invalid: 0,
  accepted_invalid_rows: false,
  created_at: '2026-10-10T03:00:00Z',
  deduplicated: false,
};

function previewBody(overrides: Record<string, unknown> = {}) {
  return {
    format: { key: 'storeos-sales-csv-v1', label: 'Store OS 매출 CSV', status: 'verified', basis: 'sale' },
    mapping: { business_date: 'business_date', menu_id: 'menu_id', units_sold: 'units_sold' },
    headers: ['business_date', 'menu_id', 'units_sold', 'source_row_id'],
    suggested_mapping: {},
    encoding: 'utf-8',
    file_sha256: 'c'.repeat(64),
    byte_size: 100,
    identity_basis: 'source_row_id',
    file_errors: [],
    counts: { total: 2, valid: 2, invalid: 0, new: 2, already_imported: 0 },
    other_source_pair_count: 0,
    previous_batch: null,
    can_confirm: true,
    can_confirm_valid_rows_only: true,
    approval_digest: DIGEST,
    rows: [
      { row_no: 2, business_date: '2026-09-01', menu_id: 'americano', units_sold: 3, amount_krw: null, state: 'new', error_codes: [] },
      { row_no: 3, business_date: '2026-09-01', menu_id: 'latte', units_sold: 2, amount_krw: null, state: 'new', error_codes: [] },
    ],
    ...overrides,
  };
}

const RECON = {
  days: [
    {
      business_date: '2026-09-01',
      status: 'difference',
      kinds_present: ['pos', 'file_import'],
      menus: [
        {
          menu_id: 'americano',
          status: 'difference',
          by_kind: [
            { kind: 'pos', row_count: 1, units: 5, amount_krw: null },
            { kind: 'file_import', row_count: 1, units: 7, amount_krw: null },
          ],
          counted_kind: 'pos',
          counted_units: 5,
          missing_kinds: [],
          units_spread: 2,
          amount_status: 'not_comparable',
        },
        {
          menu_id: 'tea',
          status: 'missing_in_source',
          by_kind: [{ kind: 'pos', row_count: 1, units: 1, amount_krw: null }],
          counted_kind: 'pos',
          counted_units: 1,
          missing_kinds: ['file_import'],
          units_spread: 0,
          amount_status: 'not_comparable',
        },
      ],
      counts: { match: 0, difference: 1, missing_in_source: 1, single_source: 0 },
      blocked_row_count: 0,
      counted_units_total: 6,
      amount_status: 'not_comparable',
    },
  ],
  semantics: {},
};

type Handler = (body: Record<string, unknown> | null, url: string) => { status?: number; json: unknown };

function mockApi(handlers: Record<string, Handler>) {
  const calls: { url: string; method: string; body: Record<string, unknown> | null }[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? 'GET';
    const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : null;
    calls.push({ url, method, body });
    const key = Object.keys(handlers).find((name) => `${method} ${url}`.startsWith(name));
    if (!key) throw new Error(`unmocked ${method} ${url}`);
    const result = handlers[key](body, url);
    return new Response(JSON.stringify(result.json), {
      status: result.status ?? 200,
      headers: { 'content-type': 'application/json' },
    });
  });
  vi.stubGlobal('fetch', fetchMock);
  return calls;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const stores = [{ id: STORE, name: '본점' }];

async function pickFile(text = 'business_date,menu_id,units_sold,source_row_id\n2026-09-01,americano,3,r1\n') {
  const file = new File([text], 'synthetic-sales.csv', { type: 'text/csv' });
  fireEvent.change(screen.getByLabelText(/매출 파일/), { target: { files: [file] } });
  fireEvent.change(screen.getByLabelText(/원천 이름/), { target: { value: '합성-파일' } });
  await waitFor(() => expect((screen.getByRole('button', { name: '미리보기' }) as HTMLButtonElement).disabled).toBe(false));
}

const historyApi = { 'GET /api/finance/sales-imports?': () => ({ json: { items: [] } }) };

describe('SalesImportWorkspace', () => {
  it('가져오기 권한이 없으면 올리기 대신 이유를 보여 주고 파일을 받지 않는다', async () => {
    const calls = mockApi(historyApi);
    render(<SalesImportWorkspace canImport={false} stores={stores} />);
    expect(screen.getByText(/점주, 본사 관리자, 매장 관리자만/)).toBeTruthy();
    expect(screen.queryByLabelText(/매출 파일/)).toBeNull();
    await waitFor(() => expect(calls.some((c) => c.url.startsWith('/api/finance/sales-imports?'))).toBe(true));
  });

  it('파일과 원천 이름이 없으면 미리보기 버튼이 막히고 이유를 말한다', async () => {
    mockApi(historyApi);
    render(<SalesImportWorkspace canImport stores={stores} />);
    const button = screen.getByRole('button', { name: '미리보기' }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(screen.getByText(/원천 이름을 입력해 주세요/)).toBeTruthy();
    expect(screen.getByText(/CSV 파일을 선택해 주세요/)).toBeTruthy();
  });

  it('미리보기 후 확정하면 승인값과 함께 보내고 결과와 이력을 갱신한다', async () => {
    let imported = false;
    const calls = mockApi({
      'POST /api/finance/sales-imports/preview': () => ({ json: previewBody() }),
      'POST /api/finance/sales-imports': () => {
        imported = true;
        return { status: 201, json: BATCH };
      },
      'GET /api/finance/sales-imports?': () => ({ json: { items: imported ? [BATCH] : [] } }),
    });
    render(<SalesImportWorkspace canImport stores={stores} />);
    await pickFile();
    fireEvent.click(screen.getByRole('button', { name: '미리보기' }));

    expect(await screen.findByText('Store OS 매출 CSV')).toBeTruthy();
    expect(screen.getByText(/총 2행/)).toBeTruthy();
    const preview = calls.find((c) => c.url === '/api/finance/sales-imports/preview');
    expect(preview?.body).toMatchObject({ store_id: STORE, source_label: '합성-파일', file_name: 'synthetic-sales.csv' });
    expect(typeof preview?.body?.content_base64).toBe('string');
    expect(preview?.body).not.toHaveProperty('column_mapping');

    fireEvent.click(screen.getByRole('button', { name: '가져오기 확정' }));
    expect(await screen.findByText(/2행을 가져왔습니다/)).toBeTruthy();
    const confirm = calls.find((c) => c.method === 'POST' && c.url === '/api/finance/sales-imports');
    expect(confirm?.body).toMatchObject({ approval_digest: DIGEST, accept_invalid_rows: false });
    await waitFor(() => expect(screen.getAllByText(/합성-파일/).length).toBeGreaterThan(0));
    expect(screen.queryByRole('button', { name: '가져오기 확정' })).toBeNull();
  });

  it('같은 파일을 다시 확정하면 새 행이 없다고 말한다', async () => {
    mockApi({
      'POST /api/finance/sales-imports/preview': () => ({
        json: previewBody({
          counts: { total: 2, valid: 2, invalid: 0, new: 0, already_imported: 2 },
          previous_batch: BATCH,
        }),
      }),
      'POST /api/finance/sales-imports': () => ({ json: { ...BATCH, deduplicated: true } }),
      ...historyApi,
    });
    render(<SalesImportWorkspace canImport stores={stores} />);
    await pickFile();
    fireEvent.click(screen.getByRole('button', { name: '미리보기' }));
    expect(await screen.findByText(/이미 가져온 파일입니다/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: '가져오기 확정' }));
    expect(await screen.findByText(/새로 추가된 행은 없습니다/)).toBeTruthy();
  });

  it('오류 행은 줄 번호와 이유로 보이고, 제외하고 가져오기를 고르기 전에는 확정할 수 없다', async () => {
    const calls = mockApi({
      'POST /api/finance/sales-imports/preview': () => ({
        json: previewBody({
          counts: { total: 2, valid: 1, invalid: 1, new: 1, already_imported: 0 },
          can_confirm: false,
          rows: [
            { row_no: 2, business_date: '2026-09-01', menu_id: 'americano', units_sold: 3, amount_krw: null, state: 'new', error_codes: [] },
            { row_no: 3, business_date: null, menu_id: 'latte', units_sold: null, amount_krw: null, state: 'invalid', error_codes: ['date_format', 'units_invalid'] },
          ],
        }),
      }),
      'POST /api/finance/sales-imports': () => ({ status: 201, json: { ...BATCH, row_applied: 1, row_invalid: 1, accepted_invalid_rows: true } }),
      ...historyApi,
    });
    render(<SalesImportWorkspace canImport stores={stores} />);
    await pickFile();
    fireEvent.click(screen.getByRole('button', { name: '미리보기' }));

    const errors = await screen.findByRole('list', { name: '오류 행' });
    expect(within(errors).getByText(/3행/)).toBeTruthy();
    expect(within(errors).getByText(/2026-09-01 형식/)).toBeTruthy();
    const confirm = screen.getByRole('button', { name: '가져오기 확정' }) as HTMLButtonElement;
    expect(confirm.disabled).toBe(true);

    fireEvent.click(screen.getByLabelText('오류 행은 제외하고 가져오기'));
    expect(confirm.disabled).toBe(false);
    fireEvent.click(confirm);
    expect(await screen.findByText(/오류 1행은 제외/)).toBeTruthy();
    expect(calls.find((c) => c.method === 'POST' && c.url === '/api/finance/sales-imports')?.body).toMatchObject({
      accept_invalid_rows: true,
    });
  });

  it('열 이름을 모르는 파일은 열 지정 칸을 보여 주고 지정한 값으로 다시 미리본다', async () => {
    const calls = mockApi({
      'POST /api/finance/sales-imports/preview': (body) =>
        body?.column_mapping
          ? { json: previewBody({ format: { key: 'custom-mapping-v1', label: '열 직접 지정', status: 'custom', basis: 'sale' } }) }
          : {
              json: previewBody({
                format: { key: 'custom-mapping-v1', label: '열 직접 지정', status: 'custom', basis: 'sale' },
                headers: ['날짜', '상품', '수량'],
                mapping: {},
                file_errors: ['missing_required_column:business_date', 'mapping_required'],
                counts: { total: 0, valid: 0, invalid: 0, new: 0, already_imported: 0 },
                can_confirm: false,
                can_confirm_valid_rows_only: false,
                rows: [],
              }),
            },
      ...historyApi,
    });
    render(<SalesImportWorkspace canImport stores={stores} />);
    await pickFile('날짜,상품,수량\n2026-09-01,americano,3\n');
    fireEvent.click(screen.getByRole('button', { name: '미리보기' }));

    expect(await screen.findByText(/필수 열이 없습니다: 영업일/)).toBeTruthy();
    const apply = screen.getByRole('button', { name: '열 지정 적용' }) as HTMLButtonElement;
    expect(apply.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText('영업일'), { target: { value: '날짜' } });
    fireEvent.change(screen.getByLabelText('메뉴'), { target: { value: '상품' } });
    fireEvent.change(screen.getByLabelText('판매 수량'), { target: { value: '수량' } });
    expect(apply.disabled).toBe(false);
    fireEvent.click(apply);
    await waitFor(() => {
      const mapped = calls.filter((c) => c.url === '/api/finance/sales-imports/preview').at(-1);
      expect(mapped?.body?.column_mapping).toEqual({ business_date: '날짜', menu_id: '상품', units_sold: '수량' });
    });
  });

  it('초안 형식은 실제 파일로 검증되지 않았다고 표시한다', async () => {
    mockApi({
      'POST /api/finance/sales-imports/preview': () => ({
        json: previewBody({ format: { key: 'tossplace-local-contract-draft-v1', label: '토스플레이스 매출 (로컬 계약 초안)', status: 'draft', basis: 'sale' } }),
      }),
      ...historyApi,
    });
    render(<SalesImportWorkspace canImport stores={stores} />);
    await pickFile();
    fireEvent.click(screen.getByRole('button', { name: '미리보기' }));
    expect(await screen.findByText(/실제 내보내기 파일로 검증되지 않음/)).toBeTruthy();
  });

  it('다른 원천이 이미 있는 날짜·메뉴가 있으면 집계에 한 원천만 쓰인다고 알린다', async () => {
    mockApi({
      'POST /api/finance/sales-imports/preview': () => ({ json: previewBody({ other_source_pair_count: 3 }) }),
      ...historyApi,
    });
    render(<SalesImportWorkspace canImport stores={stores} />);
    await pickFile();
    fireEvent.click(screen.getByRole('button', { name: '미리보기' }));
    expect(await screen.findByText(/3건은 이미 POS 또는 직접 입력 매출이 있습니다/)).toBeTruthy();
  });

  it('서버가 거절하면 원인에 맞는 안내를 보여 준다', async () => {
    mockApi({
      'POST /api/finance/sales-imports/preview': () => ({ status: 403, json: { detail: 'forbidden' } }),
      ...historyApi,
    });
    render(<SalesImportWorkspace canImport stores={stores} />);
    await pickFile();
    fireEvent.click(screen.getByRole('button', { name: '미리보기' }));
    expect((await screen.findByRole('alert')).textContent).toContain('권한');
  });

  it('원천 대사는 일치·차이·원천 누락과 집계에 쓴 원천을 보여 준다', async () => {
    const calls = mockApi({
      'GET /api/finance/sales-reconciliation': () => ({ json: RECON }),
      ...historyApi,
    });
    render(<SalesImportWorkspace canImport stores={stores} />);
    fireEvent.click(screen.getByRole('button', { name: '대사 보기' }));

    const day = await screen.findByRole('region', { name: '2026-09-01 대사' });
    expect(within(day).getAllByText('차이').length).toBeGreaterThan(0);
    expect(within(day).getByText('원천 누락')).toBeTruthy();
    expect(within(day).getAllByText(/집계에 쓴 원천: POS/).length).toBe(2);
    expect(within(day).getByText(/파일에 없음/)).toBeTruthy();
    expect(within(day).getByText(/POS 5/)).toBeTruthy();
    expect(within(day).getByText(/파일 7/)).toBeTruthy();
    const request = calls.find((c) => c.url.startsWith('/api/finance/sales-reconciliation'));
    expect(request?.url).toMatch(/store_id=aaaaaaaa/);
    expect(request?.url).toMatch(/date_from=\d{4}-\d{2}-\d{2}&date_to=\d{4}-\d{2}-\d{2}/);
  });

  it('이력에서 한 건을 열면 행별 결과를 보여 준다', async () => {
    mockApi({
      'GET /api/finance/sales-imports?': () => ({ json: { items: [BATCH] } }),
      [`GET /api/finance/sales-imports/${BATCH_ID}`]: () => ({
        json: {
          batch: BATCH,
          rows: [
            { row_no: 2, business_date: '2026-09-01', menu_id: 'americano', units_sold: 3, amount_krw: null, status: 'applied', error_codes: [] },
            { row_no: 3, business_date: '2026-09-01', menu_id: 'latte', units_sold: 2, amount_krw: null, status: 'skipped_existing', error_codes: [] },
          ],
        },
      }),
    });
    render(<SalesImportWorkspace canImport stores={stores} />);
    fireEvent.click(await screen.findByRole('button', { name: /행별 결과 보기/ }));
    expect(await screen.findByText('반영함')).toBeTruthy();
    expect(screen.getByText('이미 있어 건너뜀')).toBeTruthy();
  });
});
