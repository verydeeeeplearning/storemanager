import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { GrantDossierFactAnswers } from './GrantDossierFactAnswers';
import type { DossierActionContext } from '@/lib/dossier-actions';

const refresh = vi.fn();
vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh }) }));
afterEach(() => { vi.unstubAllGlobals(); refresh.mockClear(); });
const context: DossierActionContext = { caseId: 'case-a', version: 1, actions: ['answer_safe_facts'],
  missingFactFields: ['annual_revenue_krw', 'employee_count'], unselectedDocuments: [] };

it('질문을 한 번에 답하고 응답 유실 뒤 같은 본문·키를 재사용한다', async () => {
  const calls: { url: string; body: string }[] = [];
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    calls.push({ url, body: String(init.body) });
    if (calls.length === 1) throw new Error('synthetic lost response');
    return { status: 200, json: async () => ({ data: { case_id: 'case-a', version: 2 } }) };
  });
  render(<GrantDossierFactAnswers context={context} />);
  fireEvent.change(screen.getByLabelText('연 매출 (원)'), { target: { value: '9007199254740993' } });
  fireEvent.change(screen.getByLabelText('직원 수 (명)'), { target: { value: '4' } });
  fireEvent.click(screen.getByRole('button', { name: '필요한 정보 저장하기' }));
  await waitFor(() => expect(screen.getByRole('button', { name: '저장 결과 다시 확인하기' })).toBeTruthy());
  expect(screen.getByRole('status').textContent).toContain('저장 결과를 확인하지 못했습니다.');
  expect(screen.getByRole('status').textContent).not.toContain('기록하지 못했습니다.');
  expect((screen.getByLabelText('직원 수 (명)') as HTMLInputElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole('button', { name: '저장 결과 다시 확인하기' }));
  await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
  expect(calls[0]).toEqual(calls[1]);
  expect(JSON.parse(calls[0].body).answers).toEqual([
    { field: 'annual_revenue_krw', value: '9007199254740993' }, { field: 'employee_count', value: '4' },
  ]);
});
