import { act, cleanup, render } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
const { refresh } = vi.hoisted(() => ({ refresh: vi.fn() }));
vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh }) }));
import { ManagerSessionRefresh } from './ManagerSessionRefresh';
afterEach(() => { cleanup(); vi.clearAllMocks(); vi.useRealTimers(); });
it('rechecks the server identity on revisit and deduplicates simultaneous recovery events', () => {
  vi.useFakeTimers();
  render(<ManagerSessionRefresh />);
  act(() => { window.dispatchEvent(new Event('focus')); window.dispatchEvent(new Event('online')); });
  expect(refresh).toHaveBeenCalledTimes(1);
  act(() => { vi.advanceTimersByTime(1001); window.dispatchEvent(new Event('manager-access-denied')); });
  expect(refresh).toHaveBeenCalledTimes(2);
});
