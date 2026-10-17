import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { TaxHandoffWorkspace } from './TaxHandoffWorkspace';

const STORE = 'aaaaaaaa-1111-4111-8111-111111111111';
const OTHER = 'bbbbbbbb-2222-4222-8222-222222222222';

function previewBody(overrides: Record<string, unknown> = {}) {
  return {
    store_id: STORE,
    period_start: '2026-09-01',
    period_end: '2026-09-30',
    format_key: 'tax-handoff-csv-v1',
    file_name: 'tax-handoff-2026-09-01_2026-09-30.csv',
    content_sha256: 'a'.repeat(64),
    byte_size: 2048,
    columns: ['일자'],
    max_period_days: 62,
    row_count: 5,
    totals: {
      day_count: 30,
      days_with_sales: 20,
      sales_krw: 1_000_000,
      observed_amount_krw: 990_000,
      direct_ingredient_cost_krw: 300_000,
      variable_cost_krw: 50_000,
      purchase_krw: 200_000,
      purchase_line_count: 3,
    },
    gaps: [
      { code: 'no_sales_day:2026-09-03', detail: 'x' },
      { code: 'fixed_cost_not_set', detail: 'y' },
    ],
    rows: [
      {
        business_date: '2026-09-01',
        section: '매출',
        item: '라떼 (latte)',
        quantity: 2,
        amount_krw: 10000,
        compare_amount_krw: null,
        basis: '판매가 설정 x 판매 수량',
        evidence: '',
        memo: '',
      },
    ],
    rows_truncated: false,
    professional_review_done: false,
    external_effect_count: 0,
    ...overrides,
  };
}

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe('TaxHandoffWorkspace', () => {
  it('기본 기간은 지난달이고 미리보기에서 합계와 점검 목록을 보여준다', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(previewBody()));
    vi.stubGlobal('fetch', fetchMock);
    render(<TaxHandoffWorkspace stores={[{ id: STORE, name: '본점' }]} today="2026-10-10" />);

    expect((screen.getByLabelText('시작일') as HTMLInputElement).value).toBe('2026-09-01');
    expect((screen.getByLabelText('종료일') as HTMLInputElement).value).toBe('2026-09-30');
    fireEvent.click(screen.getByRole('button', { name: '미리보기' }));

    await screen.findByText(/매출\(판매가 기준\)/);
    const url = String(fetchMock.mock.calls[0][0]);
    expect(url).toBe(
      `/api/finance/tax-handoff?store_id=${STORE}&period_start=2026-09-01&period_end=2026-09-30`,
    );
    expect(screen.getByText('1,000,000원')).toBeTruthy();
    const gaps = screen.getByRole('list', { name: '점검할 항목' });
    expect(within(gaps).getByText('매출 기록이 없는 날: 2026-09-03')).toBeTruthy();
    expect(within(gaps).getByText('월 고정비가 설정되지 않음')).toBeTruthy();
  });

  it('참고 자료이며 전문가 검토 전이고 어디에도 보내지 않는다는 문구를 항상 보여준다', () => {
    vi.stubGlobal('fetch', vi.fn());
    render(<TaxHandoffWorkspace stores={[{ id: STORE, name: '본점' }]} today="2026-10-10" />);
    expect(screen.getByText(/세무 신고서나 확정 금액이 아닙니다/)).toBeTruthy();
    expect(screen.getByText(/전문가 검토 전/)).toBeTruthy();
    expect(screen.getByText(/Store OS는 이 파일을 어디에도 보내지 않습니다/)).toBeTruthy();
  });

  it('기록된 결제 금액이 있으면 판매가 기준 매출과 합산하지 않고 따로 보여준다', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation(async () => jsonResponse(previewBody())));
    render(<TaxHandoffWorkspace stores={[{ id: STORE, name: '본점' }]} today="2026-10-10" />);
    fireEvent.click(screen.getByRole('button', { name: '미리보기' }));
    await screen.findByText('990,000원');
    expect(screen.getByText(/합산하지 마십시오/)).toBeTruthy();
  });

  it('잘못된 기간이면 요청하지 않고 이유를 알려준다', () => {
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    render(<TaxHandoffWorkspace stores={[{ id: STORE, name: '본점' }]} today="2026-10-10" />);
    fireEvent.change(screen.getByLabelText('종료일'), { target: { value: '2026-10-11' } });
    expect(screen.getByText(/아직 지나지 않은 날짜/)).toBeTruthy();
    expect((screen.getByRole('button', { name: '미리보기' }) as HTMLButtonElement).disabled).toBe(true);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('다운로드 링크는 같은 기간의 파일 경로를 가리키고 미리보기 전에는 쓸 수 없다', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation(async () => jsonResponse(previewBody())));
    render(<TaxHandoffWorkspace stores={[{ id: STORE, name: '본점' }]} today="2026-10-10" />);
    expect(screen.queryByRole('link', { name: /CSV 내려받기/ })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '미리보기' }));
    const link = await screen.findByRole('link', { name: /CSV 내려받기/ });
    expect(link.getAttribute('href')).toBe(
      `/api/finance/tax-handoff/file?store_id=${STORE}&period_start=2026-09-01&period_end=2026-09-30`,
    );
    expect(link.getAttribute('download')).toBe('tax-handoff-2026-09-01_2026-09-30.csv');
  });

  it('매장이나 기간을 바꾸면 이전 미리보기를 지워 다른 기간의 파일을 받지 않게 한다', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation(async () => jsonResponse(previewBody())));
    render(
      <TaxHandoffWorkspace
        stores={[
          { id: STORE, name: '본점' },
          { id: OTHER, name: '2호점' },
        ]}
        today="2026-10-10"
      />,
    );
    fireEvent.click(screen.getByRole('button', { name: '미리보기' }));
    await screen.findByRole('link', { name: /CSV 내려받기/ });
    fireEvent.change(screen.getByLabelText('시작일'), { target: { value: '2026-09-02' } });
    expect(screen.queryByRole('link', { name: /CSV 내려받기/ })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '미리보기' }));
    await screen.findByRole('link', { name: /CSV 내려받기/ });
    fireEvent.change(screen.getByLabelText('대상 매장'), { target: { value: OTHER } });
    expect(screen.queryByRole('link', { name: /CSV 내려받기/ })).toBeNull();
  });

  it('권한이 없으면 메시지를 보여주고 읽을 수 없는 응답은 오류로 처리한다', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse({ detail: 'forbidden' }, 403))
      .mockResolvedValueOnce(jsonResponse({ nope: true }));
    vi.stubGlobal('fetch', fetchMock);
    render(<TaxHandoffWorkspace stores={[{ id: STORE, name: '본점' }]} today="2026-10-10" />);
    fireEvent.click(screen.getByRole('button', { name: '미리보기' }));
    expect((await screen.findByRole('alert')).textContent).toContain('권한이 없습니다');
    fireEvent.click(screen.getByRole('button', { name: '미리보기' }));
    await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('응답을 확인할 수 없습니다'));
  });
});
