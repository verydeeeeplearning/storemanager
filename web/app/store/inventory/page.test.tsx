import type { ReactElement, ReactNode } from 'react';
import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import InventoryPage from './page';

/**
 * `/store/inventory` 가 경계 문구를 **실제로 연다** (PLAN_70 Phase 2 선행 P4).
 *
 * 🔒 문구 컴포넌트가 있어도 화면이 그리지 않으면 점주는 못 본다. 컴포넌트 시험
 *    (`InventoryBoundaryNote.test.tsx`)과 이 시험을 나눈 이유다 — *"필드는 맞는데 화면이 안
 *    쓴다"* 가 빠져나가지 않게 한다.
 *
 * 🔒 `FeatureScreenShell` 은 서버 컴포넌트이고 매장·영업일·읽기 결과를 `footer` 에 넘겨준다.
 *    여기서는 셸을 비우고 페이지가 셸에 넘긴 `footer` 를 직접 불러 그려 본다. 같은 `footer` 의
 *    다른 칸(예측·재고 입력·발주안)은 각자의 시험이 있어 대역으로 둔다.
 */

vi.mock('@/components/FeatureScreenShell', () => ({ FeatureScreenShell: () => null }));
vi.mock('@/components/DemandForecastSection', () => ({ DemandForecastSection: () => null }));
vi.mock('@/components/InventoryEntryForm', () => ({ InventoryEntryForm: () => null }));
vi.mock('@/components/OrderProposalSection', () => ({ OrderProposalSection: () => null }));

type ShellProps = {
  feature: string;
  footer: (context: { storeId: string; businessDate: string; view?: unknown }) => ReactNode;
};

const STORE = '22222222-2222-4222-8222-222222222222';

function shellProps(): ShellProps {
  return (InventoryPage() as ReactElement<ShellProps>).props;
}

describe('/store/inventory 경계 문구', () => {
  it('재고·발주(F07) 화면이다', () => {
    // 이 단언이 없으면 아래 시험이 다른 화면의 footer 를 보고 있어도 초록이다.
    expect(shellProps().feature).toBe('F07');
  });

  it.each([
    ['읽기 결과(view)가 있을 때', {}],
    ['읽기 결과(view)가 비어 있을 때', undefined],
  ])('%s 자동발주를 제공하지 않는다고 적는다', (_name, view) => {
    render(<>{shellProps().footer({ storeId: STORE, businessDate: '2026-10-07', view })}</>);

    const notes = screen.getAllByRole('note');
    expect(notes).toHaveLength(1);
    expect(notes[0].textContent).toContain('자동발주는 제공하지 않습니다');
  });
});
