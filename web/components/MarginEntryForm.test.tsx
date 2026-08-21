/**
 * 직접 입력 폼의 **렌더와 제출** (PLAN_54 C2 Phase 4 · x4 하네스).
 *
 * 🔴 마진 화면의 빈 상태가 오래 *"POS 연동 또는 직접 입력"* 이라 말했는데 그 길이
 *    막혀 있었다. 이제 열렸으니, **두 번 눌러도 매출이 두 배가 되지 않는지**를
 *    화면 쪽에서도 붙잡는다 — 백엔드가 멱등을 지켜도 화면이 매번 새 키를 만들면
 *    그 보장이 무력해진다.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { MarginEntryForm } from './MarginEntryForm';

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: () => {} }) }));

afterEach(() => {
  vi.unstubAllGlobals();
});

function fill(values: Record<string, string>) {
  for (const [label, value] of Object.entries(values)) {
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  }
}

const COMPLETE = {
  '메뉴 코드': 'm1',
  '메뉴 이름': '아메리카노',
  '판매가 (원)': '4500',
  '한 개당 재료비 (원)': '1200',
  '오늘 판매 수량': '10',
};

describe('MarginEntryForm — 막힌 이유를 말한다', () => {
  it('빈 폼은 버튼을 잠그고 **무엇이 모자란지** 글자로 낸다', () => {
    render(<MarginEntryForm storeId="s1" businessDate="2026-08-22" />);

    expect(screen.getByRole('button', { name: /저장하고 마진 다시 계산/ })).toHaveProperty(
      'disabled',
      true,
    );
    // 🔒 버튼만 비활성으로 두면 사용자는 무엇이 모자란지 모른 채 화면을 떠난다.
    expect(screen.getByText(/메뉴 코드를 적어 주세요/)).toBeTruthy();
    expect(screen.getByText(/판매 수량을 1 이상/)).toBeTruthy();
  });

  it('🔒 원가가 판매가보다 높아도 막지 않는다 — 그게 "적자" 다', () => {
    render(<MarginEntryForm storeId="s1" businessDate="2026-08-22" />);
    fill({ ...COMPLETE, '한 개당 재료비 (원)': '9000' });

    expect(screen.getByRole('button', { name: /저장하고 마진 다시 계산/ })).toHaveProperty(
      'disabled',
      false,
    );
  });
});

describe('MarginEntryForm — 제출', () => {
  it('원가를 **먼저** 보낸다 — 판매량만 들어가면 그 메뉴가 목록에서 사라진다', async () => {
    const calls: string[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) => {
        calls.push(url);
        return { ok: true, status: 201 } as Response;
      }),
    );

    render(<MarginEntryForm storeId="s1" businessDate="2026-08-22" />);
    fill(COMPLETE);
    fireEvent.click(screen.getByRole('button', { name: /저장하고 마진 다시 계산/ }));

    await waitFor(() => expect(calls).toHaveLength(2));
    expect(calls).toEqual(['/api/finance/menu-costs', '/api/finance/sales-entries']);
  });

  it('🔴 멱등키가 입력에서 유도된다 — 무작위면 두 번 눌러 매출이 두 배가 된다', async () => {
    const bodies: string[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (_url: string, init: RequestInit) => {
        bodies.push(String(init.body));
        return { ok: true, status: 201 } as Response;
      }),
    );

    render(<MarginEntryForm storeId="s1" businessDate="2026-08-22" />);
    fill(COMPLETE);
    fireEvent.click(screen.getByRole('button', { name: /저장하고 마진 다시 계산/ }));

    await waitFor(() => expect(bodies).toHaveLength(2));
    const sale = JSON.parse(bodies[1]);
    expect(sale.idempotency_key).toBe('manual-sale:s1:2026-08-22:m1');
    // 🔒 금액은 보내지 않는다 — 마진은 설정 판매가 × 수량이다.
    expect(sale).not.toHaveProperty('amount');
  });

  it('🔒 409 를 "잠시 후 다시" 로 접지 않는다 — 그 잠시 후는 오지 않는다', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) =>
        url.includes('sales-entries')
          ? ({ ok: false, status: 409 } as Response)
          : ({ ok: true, status: 201 } as Response),
      ),
    );

    render(<MarginEntryForm storeId="s1" businessDate="2026-08-22" />);
    fill(COMPLETE);
    fireEvent.click(screen.getByRole('button', { name: /저장하고 마진 다시 계산/ }));

    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain('이미');
    expect(alert.textContent).not.toContain('잠시 후');
  });

  it('저장하면 무엇이 기록됐는지 말하고 칸을 비운다', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, status: 201 }) as Response));

    render(<MarginEntryForm storeId="s1" businessDate="2026-08-22" />);
    fill(COMPLETE);
    fireEvent.click(screen.getByRole('button', { name: /저장하고 마진 다시 계산/ }));

    const status = await screen.findByRole('status');
    expect(status.textContent).toContain('아메리카노');
    expect(status.textContent).toContain('10개');
    expect(screen.getByLabelText('메뉴 코드')).toHaveProperty('value', '');
  });
});
