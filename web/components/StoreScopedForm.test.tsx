import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { StoreScopedForm } from './StoreScopedForm';
import { confirmLeave } from '@/lib/leave-guard';

afterEach(() => vi.unstubAllGlobals());
it('protects edited input before a store switch and clears the guard with the scoped form', () => {
  const confirm = vi.fn(() => false);
  vi.stubGlobal('confirm', confirm);
  const view = render(<StoreScopedForm key="store-one"><input aria-label="원천 이름" /></StoreScopedForm>);
  expect(confirmLeave()).toBe(true);
  expect(confirm).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText('원천 이름'), { target: { value: '작성 중인 파일' } });
  expect(confirmLeave()).toBe(false);
  expect(confirm).toHaveBeenCalledWith(expect.stringContaining('입력과 미리보기'));
  view.rerender(<StoreScopedForm key="store-two"><input aria-label="원천 이름" /></StoreScopedForm>);
  expect((screen.getByLabelText('원천 이름') as HTMLInputElement).value).toBe('');
  expect(confirmLeave()).toBe(true);
});
