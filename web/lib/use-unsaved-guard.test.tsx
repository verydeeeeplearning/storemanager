import { render } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { useUnsavedGuard } from './use-unsaved-guard';
import { confirmLeave } from './leave-guard';
function Form({ dirty }: { dirty: boolean }) { useUnsavedGuard(dirty); return <p>입력</p>; }
afterEach(() => vi.unstubAllGlobals());
it('protects the same edited input during store switching and unload and releases both guards', () => {
  const confirm = vi.fn(() => false); vi.stubGlobal('confirm', confirm);
  const view = render(<Form dirty={false} />);
  expect(confirmLeave()).toBe(true);
  view.rerender(<Form dirty />);
  expect(confirmLeave()).toBe(false);
  const event = new Event('beforeunload', { cancelable: true }); window.dispatchEvent(event);
  expect(event.defaultPrevented).toBe(true);
  view.rerender(<Form dirty={false} />);
  expect(confirmLeave()).toBe(true);
  const saved = new Event('beforeunload', { cancelable: true }); window.dispatchEvent(saved);
  expect(saved.defaultPrevented).toBe(false);
});
