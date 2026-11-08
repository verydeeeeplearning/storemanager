import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ManagerQuestionsPanel } from './ManagerQuestionsPanel';

const STORE = { id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', name: '성수점' };
const STORE2 = { id: 'dddddddd-dddd-4ddd-8ddd-dddddddddddd', name: '홍대점' };
const ID = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const CASE = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
const question = { note_id: ID, case_id: CASE, store_id: STORE.id, kind: 'question',
  result_ref: `manager-agent-case-question:${ID}`, body: '어느 지시를 먼저 적용할까요?',
  created_at: '2026-10-09T00:00:00Z', conflicting_instructions: false };
const conflict = { ...question, conflicting_instructions: true };
function json(items: unknown[] = [question], status = 200) { return new Response(JSON.stringify({ items }), { status }); }
afterEach(() => vi.unstubAllGlobals());

describe('manager owner questions panel', () => {
  it('keeps a current target available without duplicating its timeline question', async () => {
    const onItems = vi.fn();
    vi.stubGlobal('fetch', vi.fn(async () => json()));
    render(<ManagerQuestionsPanel store={STORE} hideWhenEmpty onItems={onItems} excludeNoteIds={[ID]} />);
    await waitFor(() => expect(onItems).toHaveBeenCalledWith(expect.arrayContaining([expect.objectContaining({ note_id: ID })])));
    expect(screen.queryByRole('region', { name: '현재 점주 질문' })).toBeNull();
  });
  it('requests the exact Case and rejects another Case in the response', async () => {
    const fetch = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => json()); vi.stubGlobal('fetch', fetch);
    const view = render(<ManagerQuestionsPanel store={STORE} caseId={CASE} />);
    await screen.findByText(question.body);
    expect(String(fetch.mock.calls[0][0])).toContain(`case_id=${CASE}`);
    view.unmount();
    render(<ManagerQuestionsPanel store={STORE} caseId={STORE2.id} />);
    await screen.findByRole('alert');
    expect(screen.queryByText(question.body)).toBeNull();
  });
  it('reads the selected store privately and displays the exact question with a real Case link', async () => {
    const fetch = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => json()); vi.stubGlobal('fetch', fetch);
    render(<ManagerQuestionsPanel store={STORE} />);
    await screen.findByText(question.body);
    expect(screen.getByRole('link', { name: '질문이 있는 업무 보기' }).getAttribute('href')).toBe(`/cases/${CASE}?from=work`);
    expect(String(fetch.mock.calls[0][0])).toContain(`store_id=${STORE.id}`);
    expect(fetch.mock.calls[0][1]?.cache).toBe('no-store');
    expect(screen.getByText('이 업무는 점주님의 답변을 기다리고 있습니다.')).toBeTruthy();
    expect(screen.getByText('새 대화는 별도 요청으로 접수됩니다.')).toBeTruthy();
  });
  it('marks only a conflicting-instruction question as a conflict, with the question text unchanged', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json([conflict])));
    const view = render(<ManagerQuestionsPanel store={STORE} />);
    await screen.findByText(question.body);
    expect(screen.getByText('지시가 서로 달라 확인이 필요합니다.')).toBeTruthy();
    view.unmount();
    vi.stubGlobal('fetch', vi.fn(async () => json([question])));
    render(<ManagerQuestionsPanel store={STORE} />);
    await screen.findByText(question.body);
    expect(screen.queryByText('지시가 서로 달라 확인이 필요합니다.')).toBeNull();
  });
  it('clears the old store immediately and ignores its late response after switching stores', async () => {
    let resolve!: (value: Response) => void;
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => String(input).includes(STORE2.id)
      ? json([]) : new Promise<Response>((done) => { resolve = done; })));
    const view = render(<ManagerQuestionsPanel store={STORE} />);
    view.rerender(<ManagerQuestionsPanel store={STORE2} />);
    await screen.findByText('현재 답변을 기다리는 점주 질문이 없습니다.');
    await act(async () => resolve(json()));
    expect(screen.queryByText(question.body)).toBeNull();
    expect(screen.getByText('홍대점 점주 질문')).toBeTruthy();
  });
  it.each([401, 403, 404, 503])('clears retained text when current read fails with %s', async (status) => {
    let calls = 0;
    vi.stubGlobal('fetch', vi.fn(async () => ++calls === 1 ? json() : json([], status)));
    render(<ManagerQuestionsPanel store={STORE} />);
    await screen.findByText(question.body);
    fireEvent.click(screen.getByRole('button', { name: '점주 질문 다시 확인하기' }));
    await screen.findByRole('alert');
    expect(screen.queryByText(question.body)).toBeNull();
  });
  it('has no read without a selected store and no mutation when showing questions', () => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    render(<ManagerQuestionsPanel store={null} />);
    expect(fetch).not.toHaveBeenCalled();
    expect(screen.queryByRole('button')).toBeNull();
  });
  it('retries a lost response with the original body and key, then refreshes the same Case question', async () => {
    const writes: string[] = []; let answered = false;
    vi.stubGlobal('fetch', vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method !== 'POST') return json(answered ? [] : [question]);
      writes.push(String(init.body));
      if (writes.length === 1) throw new TypeError('network disconnected after write');
      answered = true;
      return new Response(JSON.stringify({ note_id: ID, case_id: CASE, store_id: STORE.id,
        response_ref: `manager-owner-reply:${CASE}`, case_version: 4, next_check_at: '2026-10-13T11:00:00Z' }));
    }));
    render(<ManagerQuestionsPanel store={STORE} />);
    const input = await screen.findByRole('textbox', { name: '이 질문에 대한 답변' });
    fireEvent.change(input, { target: { value: '기존 기준을 적용해 주세요.' } });
    fireEvent.click(screen.getByRole('button', { name: '답변 보내고 다시 확인하기' }));
    await screen.findByRole('alert');
    expect((input as HTMLTextAreaElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: '같은 답변으로 다시 확인' }));
    await screen.findByText('답변을 기록했습니다. 이 업무를 다시 확인하도록 요청했습니다.');
    expect(writes).toHaveLength(2); expect(writes[0]).toBe(writes[1]);
    expect(screen.queryByText(question.body)).toBeNull();
  });
  it('keeps an unverifiable success pending and never reports completion', async () => {
    vi.stubGlobal('fetch', vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => init?.method === 'POST'
      ? new Response(JSON.stringify({ note_id: ID, case_id: CASE, store_id: STORE2.id,
        response_ref: `manager-owner-reply:${CASE}`, case_version: 4, next_check_at: '2026-10-13T11:00:00Z' })) : json()));
    render(<ManagerQuestionsPanel store={STORE} />);
    fireEvent.change(await screen.findByRole('textbox'), { target: { value: '기존 기준' } });
    fireEvent.click(screen.getByRole('button', { name: '답변 보내고 다시 확인하기' }));
    await screen.findByRole('alert');
    expect(screen.queryByText('답변을 기록했습니다. 이 업무를 다시 확인하도록 요청했습니다.')).toBeNull();
    expect(screen.getByRole('button', { name: '같은 답변으로 다시 확인' })).toBeTruthy();
  });
  it.each([401, 403])('clears private question and draft when reply authorization fails with %s', async (status) => {
    vi.stubGlobal('fetch', vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => init?.method === 'POST'
      ? new Response('{}', { status }) : json()));
    render(<ManagerQuestionsPanel store={STORE} />);
    fireEvent.change(await screen.findByRole('textbox'), { target: { value: '개인 답변' } });
    fireEvent.click(screen.getByRole('button', { name: '답변 보내고 다시 확인하기' }));
    await screen.findByRole('alert');
    expect(screen.queryByText(question.body)).toBeNull(); expect(screen.queryByRole('textbox')).toBeNull();
  });
});
