// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { InspectionSession } from '@/components/InspectionSession';
import { session, STORE } from '@/lib/operation-scheduling.test-data';
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
it.each([false,true])('manager controls respect canManage=%s', async (canManage) => {
  vi.stubGlobal('fetch', vi.fn(async () => Response.json({ data: { ...session.data, lifecycle: 'open' } })));
  render(<InspectionSession storeId={STORE} sessionId={session.data.sessionId} canManage={canManage} canSubmitEvidence />);
  await screen.findByRole('region', { name:'이 점검에 고정된 기준' });
  expect(screen.queryAllByRole('button', { name:'면제 · 재배정' }).length > 0).toBe(canManage);
  expect(screen.getAllByRole('button', { name:'확인했습니다' }).length).toBeGreaterThan(0);
});
