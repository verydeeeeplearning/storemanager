import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { ManagerTaskFeedbackPanel } from './ManagerTaskFeedbackPanel';

const ID = '11111111-1111-4111-8111-111111111111';
const request = { note_id: ID, case_id: ID, store_id: ID,
  artifact_ref: `manager-agent-case-result:${ID}`, interaction_version: 2,
  body: '원가가 오른 메뉴도 비교할까요?', created_at: '2026-10-21T00:00:00Z', expires_at: '2099-01-01T00:00:00Z',
  artifact_body: '커피의 마진을 확인했습니다.', artifact_created_at: '2026-10-20T23:59:00Z' };
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); });
it('removes expired feedback bodies and reply targets while the page stays open', async () => {
  vi.useFakeTimers();
  const onItems = vi.fn();
  const expiring = { ...request, expires_at: new Date(Date.now() + 1000).toISOString() };
  vi.stubGlobal('fetch', vi.fn(async () => Response.json({ items: [expiring] })));
  render(<ManagerTaskFeedbackPanel store={{ id: ID, name: '성수점' }} onItems={onItems} />);
  await act(async () => { await Promise.resolve(); });
  expect(screen.getByText(request.body)).toBeTruthy();
  await act(async () => { vi.advanceTimersByTime(1001); });
  expect(screen.queryByText(request.body)).toBeNull();
  expect(onItems).toHaveBeenLastCalledWith([]);
});
it('keeps a current target available without duplicating a request already in the timeline', async () => {
  const onItems = vi.fn();
  vi.stubGlobal('fetch', vi.fn(async () => Response.json({ items: [request] })));
  render(<ManagerTaskFeedbackPanel store={{ id: ID, name: '성수점' }} onItems={onItems} excludeNoteIds={[ID]} />);
  await waitFor(() => expect(onItems).toHaveBeenCalledWith([request]));
  expect(screen.queryByRole('region', { name: '산출물 의견 요청' })).toBeNull();
});
it('uses the feedback endpoint and preserves the full request after response loss', async () => {
  const sent: { url: string; body: string }[] = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method !== 'POST') return Response.json({ items: [request] });
    sent.push({ url, body: String(init.body) });
    throw new Error('response lost');
  }));
  render(<ManagerTaskFeedbackPanel store={{ id: ID, name: '성수점' }} />);
  fireEvent.change(await screen.findByLabelText('이 산출물에 대한 의견'), { target: { value: '추가 비교해 주세요.' } });
  fireEvent.click(screen.getByRole('button', { name: '의견 보내고 이어가기' }));
  await screen.findByText('답변 접수 여부를 확인하지 못했습니다. 같은 답변으로 다시 확인해 주세요.');
  fireEvent.click(screen.getByRole('button', { name: '같은 답변으로 다시 확인' }));
  await waitFor(() => expect(sent).toHaveLength(2));
  expect(sent[0]).toEqual(sent[1]);
  expect(sent[0].url).toBe(`/api/manager/feedback/${ID}/reply`);
  expect(JSON.parse(sent[0].body)).toMatchObject({ artifact_ref: request.artifact_ref, expected_interaction_version: 2 });
});
