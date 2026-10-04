import { afterEach, describe, expect, it, vi } from 'vitest';

import { confirmLeave, registerLeaveGuard } from './leave-guard';

/** PLAN68 U03: 앱 안에서 매장을 바꾸기 전에, 보내지 않은 내용이 있으면 한 번 묻는다. */

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('leave guard', () => {
  it('does not ask when nothing is registered or nothing is unsent', () => {
    const confirm = vi.fn(() => false);
    vi.stubGlobal('confirm', confirm);
    expect(confirmLeave()).toBe(true);
    const release = registerLeaveGuard(() => null);
    expect(confirmLeave()).toBe(true);
    release();
    expect(confirm).not.toHaveBeenCalled();
  });

  it('asks with the guard message and follows the answer', () => {
    const confirm = vi.fn(() => false);
    vi.stubGlobal('confirm', confirm);
    const release = registerLeaveGuard(() => '보내지 않은 내용이 있어요.');
    expect(confirmLeave()).toBe(false);
    expect(confirm).toHaveBeenCalledWith('보내지 않은 내용이 있어요.');
    confirm.mockReturnValue(true);
    expect(confirmLeave()).toBe(true);
    release();
    confirm.mockClear();
    expect(confirmLeave()).toBe(true);
    expect(confirm).not.toHaveBeenCalled();
  });
});
