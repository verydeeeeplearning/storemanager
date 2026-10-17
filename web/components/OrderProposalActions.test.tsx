/**
 * 발주안 쓰기 화면 (PLAN_54 C8 Phase 6 · x4 하네스).
 *
 * 🔴 지키는 사실 셋: **판이 없으면 문을 열지 않는다**(눌러 봐야 전부 422),
 *    **단위는 판의 것이 간다**(손으로 적게 두면 100% 422), **주문 기록 전에는 도착을
 *    열지 않는다**(순서가 뒤집히면 무엇을 받았는지 설명할 근거가 없다).
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { OrderProposalActions } from './OrderProposalActions';
import { featureMutation } from '@/lib/manager-bff';
import { exportBody, type OrderProposalContext } from '@/lib/order-actions';

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: () => {} }) }));

// 🔒 `exportBody` 를 실물 그대로 감싼 스파이로 바꾼다. 동작은 같고, 컴포넌트가 이 함수를
//    **불렀는지**만 더 볼 수 있다 (PLAN_70 D-28: 인라인 복제가 정본 함수를 건너뛰던 자리).
vi.mock('@/lib/order-actions', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/order-actions')>();
  return { ...actual, exportBody: vi.fn(actual.exportBody) };
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const PROPOSAL = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';

const ORDER: OrderProposalContext = {
  proposalVersion: 2,
  lines: [{ sku: '원두-1kg', unit: 'kg', quantity: 40, unitCostKrw: 1000 }],
  exported: false,
  attested: false,
  arrived: false,
};

type Call = { url: string; body: Record<string, unknown> };

function stubFetch(status = 201) {
  const calls: Call[] = [];
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    calls.push({ url, body: JSON.parse(String(init.body)) as Record<string, unknown> });
    return {
      ok: status < 400,
      status,
      json: async () => (status < 400 ? { status: 'created', item: {} } : {}),
    } as Response;
  });
  return calls;
}

describe('문이 열리는 조건', () => {
  it('🔴 판이 없으면 조치를 열지 않고, 왜 못 하는지 말한다', () => {
    render(
      <OrderProposalActions
        proposalId={PROPOSAL}
        order={{ ...ORDER, proposalVersion: null, lines: [] }}
      />,
    );
    expect(screen.queryByRole('button', { name: '주문했다고 적기' })).toBeNull();
    expect(screen.getByText(/근거가 남는 발주안 판이 없어서/)).toBeTruthy();
  });

  it('🔒 주문했다고 적기 전에는 도착이 없고, 그 순서를 말한다', () => {
    render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    expect(screen.queryByRole('button', { name: '받았다고 적기' })).toBeNull();
    expect(screen.getByText(/주문했다고 적으신 뒤에/)).toBeTruthy();
  });

  it('🔒 공급사에 아무것도 안 간다는 사실을 조치 옆에 둔다', () => {
    render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    expect(screen.getByText(/공급사에는 아무것도 보내지 않습니다/)).toBeTruthy();
  });
});

describe('네 문이 실제로 나간다', () => {
  it('새 발주안 판을 받으면 이전 판에서 적던 실제 주문 수량을 초기화한다', () => {
    const { rerender } = render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    fireEvent.click(screen.getByRole('button', { name: '주문했다고 적기' }));
    fireEvent.change(screen.getByLabelText('원두-1kg 실제 주문 수량'), { target: { value: '5' } });
    rerender(<OrderProposalActions proposalId={PROPOSAL} order={{ ...ORDER, proposalVersion: 3,
      lines: [{ ...ORDER.lines[0], quantity: 10 }] }} />);
    expect((screen.getByLabelText('원두-1kg 실제 주문 수량') as HTMLInputElement).value).toBe('10');
  });
  it('발주안과 다른 실제 주문 수량을 같은 판에 기록한다', async () => {
    const calls = stubFetch();
    render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    fireEvent.click(screen.getByRole('button', { name: '주문했다고 적기' }));
    fireEvent.change(screen.getByLabelText('어디에 어떻게 주문하셨나요'), { target: { value: '전화로 5kg 주문' } });
    fireEvent.change(screen.getByLabelText('언제 주문하셨나요'), { target: { value: '2026-08-23T14:00' } });
    fireEvent.change(screen.getByLabelText('원두-1kg 실제 주문 수량'), { target: { value: '5' } });
    fireEvent.click(screen.getByRole('button', { name: '기록하기' }));
    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].body.editedLines).toEqual([{ sku: '원두-1kg', unit: 'kg', quantity: 5, unitCostKrw: 1000 }]);
    expect(calls[0].body.proposalVersion).toBe(2);
  });
  it('🔴 발주서 만들기', async () => {
    const calls = stubFetch();
    render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    fireEvent.click(screen.getByRole('button', { name: /표 파일/ }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].url).toBe(`/api/order-proposals/${PROPOSAL}/export`);
    expect(calls[0].body.format).toBe('csv');
    expect(calls[0].body.proposalVersion).toBe(2);
  });

  it('🔴 새 판 — 단위와 원가는 판의 것이 그대로 간다', async () => {
    const calls = stubFetch();
    render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    fireEvent.click(screen.getByRole('button', { name: '수량 고치기' }));
    // 🔒 라벨이 `원두-1kg (kg)` → `원두-1kg 수량` 으로 바뀌었다 (PLAN_55 C5).
    //    단위는 이제 표의 **자기 열**이라 라벨에 이어 붙일 이유가 없다. 계약(단위·원가가
    //    판의 것 그대로 나간다)은 그대로다 — 아래 단언이 그것을 진짜로 검사하는 자리다.
    fireEvent.change(screen.getByLabelText('원두-1kg 수량'), { target: { value: '50' } });
    fireEvent.click(screen.getByRole('button', { name: '새 판 만들기' }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].url).toBe(`/api/order-proposals/${PROPOSAL}/versions`);
    expect(calls[0].body.expectedVersion).toBe(2);
    expect((calls[0].body.itemLines as Record<string, unknown>[])[0]).toEqual({
      sku: '원두-1kg',
      unit: 'kg',
      quantity: 50,
      unitCostKrw: 1000,
    });
  });

  it('🔴 주문 기록 — 참조가 없으면 보낼 수 없다', async () => {
    const calls = stubFetch();
    render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    fireEvent.click(screen.getByRole('button', { name: '주문했다고 적기' }));
    expect(screen.getByRole('button', { name: '기록하기' }).hasAttribute('disabled')).toBe(true);

    fireEvent.change(screen.getByLabelText('어디에 어떻게 주문하셨나요'), {
      target: { value: '카톡 주문' },
    });
    fireEvent.change(screen.getByLabelText('언제 주문하셨나요'), {
      target: { value: '2026-08-23T14:00' },
    });
    fireEvent.click(screen.getByRole('button', { name: '기록하기' }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].url).toBe(`/api/order-proposals/${PROPOSAL}/manual-order-attestations`);
    expect(calls[0].body.reference).toBe('카톡 주문');
  });

  it('🔴 도착 기록 — 주문 기록이 있을 때만 열리고, 단위는 판의 것이 간다', async () => {
    const calls = stubFetch();
    render(
      <OrderProposalActions proposalId={PROPOSAL} order={{ ...ORDER, attested: true }} />,
    );
    fireEvent.click(screen.getByRole('button', { name: '받았다고 적기' }));
    fireEvent.change(screen.getByLabelText('언제 받으셨나요'), {
      target: { value: '2026-08-25T09:00' },
    });
    fireEvent.change(screen.getByLabelText('무엇을 보고 확인하셨나요'), {
      target: { value: '거래명세서' },
    });
    expect(screen.getByRole('button', { name: '기록하기' }).hasAttribute('disabled')).toBe(true);
    fireEvent.change(screen.getByLabelText('원두-1kg — 받은 수량 (kg)'), {
      target: { value: '40' },
    });
    fireEvent.click(screen.getByRole('button', { name: '기록하기' }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].url).toBe(`/api/order-proposals/${PROPOSAL}/arrival-events`);
    expect((calls[0].body.receivedLines as Record<string, unknown>[])[0]).toEqual({
      sku: '원두-1kg',
      unit: 'kg',
      quantity: 40,
    });
  });
});

describe('발주서 본문은 exportBody 가 만든다 (PLAN_70 D-28)', () => {
  const UUID_KEY =
    /^order-export-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

  // 🔒 `restoreMocks` 는 `vi.fn(구현)` 의 호출 기록을 지우지 않는다(vitest 4). 앞 시험들의 클릭이
  //    남긴 호출이 횟수 단언을 오염시키므로 이 묶음은 시작 전에 직접 비운다.
  beforeEach(() => {
    vi.mocked(exportBody).mockClear();
  });

  it('🔒 서버로 가는 필드·값·키 모양은 그대로다 (특성화: 연결 전에도 초록이어야 한다)', async () => {
    const calls = stubFetch();
    render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    fireEvent.click(screen.getByRole('button', { name: /표 파일/ }));

    await waitFor(() => expect(calls).toHaveLength(1));
    const body = calls[0].body;
    expect(Object.keys(body).sort()).toEqual(['format', 'idempotencyKey', 'proposalVersion']);
    expect(body.proposalVersion).toBe(2);
    expect(body.format).toBe('csv');
    expect(body.idempotencyKey).toMatch(UUID_KEY);
    // 🔴 BFF 본문 검증기가 실제로 나간 본문을 받아들인다 — 컴포넌트 시험이 키까지 재는 자리.
    expect(featureMutation('order-export', body)).not.toBeNull();
  });

  it.each([
    ['표 파일', 'csv'],
    ['텍스트', 'text'],
  ])('🔒 %s 버튼은 format=%s 로 나가고 검증기를 통과한다', async (label, format) => {
    const calls = stubFetch();
    render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    fireEvent.click(screen.getByRole('button', { name: new RegExp(label) }));

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].body.format).toBe(format);
    expect(featureMutation('order-export', calls[0].body)).not.toBeNull();
  });

  it('🔒 멱등 키는 누를 때마다 새로 만든다 (렌더 때 한 번 만들어 재사용하지 않는다)', async () => {
    const calls = stubFetch();
    render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    const button = screen.getByRole('button', { name: /표 파일/ });
    fireEvent.click(button);
    await waitFor(() => expect(calls).toHaveLength(1));
    await waitFor(() => expect(button.hasAttribute('disabled')).toBe(false));
    fireEvent.click(button);
    await waitFor(() => expect(calls).toHaveLength(2));

    expect(calls[0].body.idempotencyKey).not.toBe(calls[1].body.idempotencyKey);
  });

  it('🔴 컴포넌트가 exportBody 를 불러서 만든 본문이 그대로 나간다', async () => {
    const calls = stubFetch();
    render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    fireEvent.click(screen.getByRole('button', { name: /표 파일/ }));

    await waitFor(() => expect(calls).toHaveLength(1));
    // 정본 함수를 불렀다 — 인라인 객체가 같은 모양을 흉내 내는 것으로는 이 단언을 못 넘는다.
    expect(exportBody).toHaveBeenCalledTimes(1);
    expect(exportBody).toHaveBeenCalledWith(ORDER, 'csv', expect.stringMatching(UUID_KEY));
    // 그리고 나간 것은 그 함수가 돌려준 객체와 같다.
    expect(vi.mocked(exportBody).mock.results[0]?.value).toEqual(calls[0].body);
  });
});

describe('실패를 발주 말로 말한다', () => {
  it('🔴 "사고" 가 나오면 무슨 사고인지 찾으러 간다', async () => {
    stubFetch(409);
    render(<OrderProposalActions proposalId={PROPOSAL} order={ORDER} />);
    fireEvent.click(screen.getByRole('button', { name: /표 파일/ }));

    await waitFor(() => expect(screen.getByRole('status')).toBeTruthy());
    const said = screen.getByRole('status').textContent ?? '';
    expect(said).not.toContain('사고');
    expect(said).toContain('발주안');
  });
});
