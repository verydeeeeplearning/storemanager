import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { registerLeaveGuard } from '@/lib/leave-guard';

import { StoreSwitcher } from './StoreSwitcher';

/** PLAN68 U03: 보내지 않은 내용이 있으면 매장을 바꾸기 전에 묻고, 거절하면 바꾸지 않는다. */

const refresh = vi.fn();
vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh }) }));

const STORES = [
  { id: 's1', name: '성수점', onboardingState: 'STORE_ACTIVE', mapState: 'confirmed', mapPlaceRef: 'p1' },
  { id: 's2', name: '수성점', onboardingState: 'STORE_ACTIVE', mapState: 'confirmed', mapPlaceRef: 'p2' },
];

let release: (() => void) | null = null;
afterEach(() => {
  release?.();
  release = null;
  vi.unstubAllGlobals();
  refresh.mockClear();
});

function switchToSecond() {
  render(<StoreSwitcher stores={STORES} selectedId="s1" />);
  fireEvent.click(screen.getByRole('button', { name: /성수점/ }));
  fireEvent.click(screen.getByRole('button', { name: /수성점/ }));
}

describe('StoreSwitcher leave guard', () => {
  it('keeps the current store when the owner declines to lose unsent text', () => {
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    vi.stubGlobal('confirm', vi.fn(() => false));
    release = registerLeaveGuard(() => '보내지 않은 메시지가 있어요.');
    switchToSecond();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('switches when nothing would be lost, without asking', () => {
    const fetchMock = vi.fn(async () => new Response('{}', { status: 200 }));
    const confirm = vi.fn(() => false);
    vi.stubGlobal('fetch', fetchMock);
    vi.stubGlobal('confirm', confirm);
    switchToSecond();
    expect(confirm).not.toHaveBeenCalled();
    expect(fetchMock).toHaveBeenCalledWith('/api/stores/select', expect.anything());
  });
});
