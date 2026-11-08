import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { StoreName, StoreSwitcher } from './StoreSwitcher';

/**
 * 긴 상호에서도 지점을 가를 수 있는가 (webapp-upgrade R11 · 피드백 F5).
 *
 * 🔒 재는 것: 마지막 낱말(지점)이 줄이는 칸 밖에 있는가, 읽히는 이름이 원래 이름과 같은가,
 *    버튼과 목록 항목이 전체 이름을 `title` 로 갖는가. 실제 줄임 모양은 레이아웃이 없는
 *    jsdom 이 아니라 break-ui 재측정과 W07 이 본다.
 */

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: vi.fn() }) }));

const LONG = '빵굽는언니 성수역2번출구점';
const STORES = [
  { id: 's1', name: LONG, onboardingState: 'STORE_ACTIVE', mapState: 'confirmed', mapPlaceRef: 'p1' },
  { id: 's2', name: '빵굽는언니 합정점', onboardingState: 'STORE_ACTIVE', mapState: 'confirmed', mapPlaceRef: 'p2' },
];

describe('StoreName', () => {
  it('🔒 마지막 낱말(지점)을 줄이는 앞부분과 따로 둔다', () => {
    const { container } = render(<StoreName name={LONG} />);
    expect(container.querySelector('.pos-storepick-name-head')?.textContent).toBe('빵굽는언니');
    expect(container.querySelector('.pos-storepick-name-tail')?.textContent).toBe('성수역2번출구점');
    // 읽기 프로그램과 복사에는 원래 이름이 그대로 간다.
    expect(container.textContent).toBe(LONG);
  });

  it('공백이 없는 이름은 나누지 않는다', () => {
    const { container } = render(<StoreName name="성수점" />);
    expect(container.querySelector('.pos-storepick-name-tail')).toBeNull();
    expect(container.textContent).toBe('성수점');
  });
});

describe('StoreSwitcher 전체 이름', () => {
  it('🔒 현재 매장 버튼과 목록 항목이 전체 상호를 title 로 갖는다', () => {
    render(<StoreSwitcher stores={STORES} selectedId="s1" />);
    const current = screen.getByRole('button', { name: /성수역2번출구점/ });
    expect(current.getAttribute('title')).toBe(LONG);

    fireEvent.click(current);
    const other = screen.getByRole('button', { name: /합정점/ });
    expect(other.getAttribute('title')).toBe('빵굽는언니 합정점');
  });
});
