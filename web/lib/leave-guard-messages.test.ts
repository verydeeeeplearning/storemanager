import { expect, it, vi } from 'vitest';
import { confirmLeave, registerLeaveGuard } from './leave-guard';
it('shows every distinct risk in one confirmation and retains a declined switch', () => {
  const confirm = vi.fn(() => false); vi.stubGlobal('confirm', confirm);
  const releases = [registerLeaveGuard(() => '작성한 매출 파일이 초기화됩니다.'),
    registerLeaveGuard(() => '답변의 접수 확인 정보가 아직 저장되지 않았습니다.'),
    registerLeaveGuard(() => '작성한 매출 파일이 초기화됩니다.')];
  try {
    expect(confirmLeave()).toBe(false);
    expect(confirm).toHaveBeenCalledExactlyOnceWith('작성한 매출 파일이 초기화됩니다.\n\n답변의 접수 확인 정보가 아직 저장되지 않았습니다.');
  } finally { releases.forEach((release) => release()); vi.unstubAllGlobals(); }
  expect(confirmLeave()).toBe(true);
});
