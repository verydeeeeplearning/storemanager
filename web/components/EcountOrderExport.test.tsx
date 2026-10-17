/**
 * 이카운트 입력용 발주 파일 (P71-F034). 열 이름은 추정값이고 점주가 자기 양식에 맞게 정한다.
 * 발주안 쓰기 화면 안에서 같은 쓰기 통로(`/api/order-proposals/.../export`)를 쓴다.
 */
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { OrderProposalActions } from './OrderProposalActions';
import { ECOUNT_STORAGE_KEY } from '@/lib/ecount-files';
import { featureMutation } from '@/lib/manager-bff';
import type { OrderProposalContext } from '@/lib/order-actions';

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: () => {} }) }));

const PROPOSAL = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const ORDER: OrderProposalContext = {
  proposalVersion: 2,
  lines: [{ sku: 'beans', unit: 'kg', quantity: 8, unitCostKrw: 1000 }],
  exported: false,
  attested: false,
  arrived: false,
};

type Call = { url: string; body: Record<string, unknown> };

function stubFetch() {
  const calls: Call[] = [];
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    calls.push({ url, body: JSON.parse(String(init.body)) as Record<string, unknown> });
    return { ok: true, status: 201, json: async () => ({ status: 'created', item: {} }) } as Response;
  });
  return calls;
}

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe('이카운트 입력용 발주 파일', () => {
  it('열 이름이 추정값이라는 사실과 어디에도 보내지 않는다는 사실을 말한다', () => {
    render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    expect(screen.getByText(/열 이름은 추정값/)).toBeTruthy();
    expect(screen.getByText(/이 브라우저에만 저장/)).toBeTruthy();
  });

  it('기본 설정이면 열 설정 없이 기존 본문 모양으로 나가고 검증기를 통과한다', async () => {
    const calls = stubFetch();
    render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    fireEvent.click(screen.getByRole('button', { name: /이카운트 입력용 CSV/ }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].url).toBe(`/api/order-proposals/${PROPOSAL}/export`);
    expect(calls[0].body.format).toBe('ecount_csv');
    expect(Object.keys(calls[0].body).sort()).toEqual(['format', 'idempotencyKey', 'proposalVersion']);
    expect(featureMutation('order-export', calls[0].body)).not.toBeNull();
  });

  it('열 이름을 바꾸면 선택한 열만 보내고 이 브라우저에 저장한다', async () => {
    const calls = stubFetch();
    render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    fireEvent.change(screen.getByLabelText('품목 코드 열 이름'), { target: { value: '자재코드' } });
    fireEvent.click(screen.getByLabelText('공급사 코드 포함'));
    fireEvent.click(screen.getByRole('button', { name: /이카운트 입력용 CSV/ }));

    await waitFor(() => expect(calls).toHaveLength(1));
    const columns = calls[0].body.ecountColumns as { field: string; header: string }[];
    expect(columns.find((column) => column.field === 'item_code')?.header).toBe('자재코드');
    expect(columns.map((column) => column.field)).not.toContain('supplier_code');
    expect(featureMutation('order-export', calls[0].body)).not.toBeNull();
    expect(window.localStorage.getItem(ECOUNT_STORAGE_KEY)).toContain('자재코드');
  });

  it('저장된 설정을 다음에 열 때 다시 불러온다', async () => {
    window.localStorage.setItem(
      ECOUNT_STORAGE_KEY,
      JSON.stringify(
        Object.fromEntries(
          ['order_date', 'supplier_code', 'item_code', 'quantity', 'unit', 'unit_price_krw', 'amount_krw', 'memo'].map(
            (field) => [field, { include: true, header: field === 'item_code' ? '저장된코드' : field }],
          ),
        ),
      ),
    );
    render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    await waitFor(() =>
      expect((screen.getByLabelText('품목 코드 열 이름') as HTMLInputElement).value).toBe('저장된코드'),
    );
  });

  it('잘못된 설정이면 요청하지 않고 이유를 보여준다', () => {
    const calls = stubFetch();
    render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    fireEvent.change(screen.getByLabelText('수량 열 이름'), { target: { value: '단가' } });
    const button = screen.getByRole('button', { name: /이카운트 입력용 CSV/ }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(screen.getByText(/같은 이름의 열/)).toBeTruthy();
    expect(calls).toHaveLength(0);
  });

  it('기본값으로 되돌리면 저장된 설정을 지운다', () => {
    render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    fireEvent.change(screen.getByLabelText('품목 코드 열 이름'), { target: { value: '자재코드' } });
    expect(window.localStorage.getItem(ECOUNT_STORAGE_KEY)).toContain('자재코드');
    fireEvent.click(screen.getByRole('button', { name: '기본값으로 되돌리기' }));
    expect((screen.getByLabelText('품목 코드 열 이름') as HTMLInputElement).value).toBe('품목코드');
    expect(window.localStorage.getItem(ECOUNT_STORAGE_KEY)).toBeNull();
  });

  it('브라우저 저장소를 못 쓰는 환경에서도 화면이 동작한다', async () => {
    const calls = stubFetch();
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    fireEvent.change(screen.getByLabelText('품목 코드 열 이름'), { target: { value: '자재코드' } });
    fireEvent.click(screen.getByRole('button', { name: /이카운트 입력용 CSV/ }));
    await waitFor(() => expect(calls).toHaveLength(1));
    vi.restoreAllMocks();
  });
});
