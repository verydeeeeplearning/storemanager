import Link from 'next/link';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { StoreWorkflowStudio } from './StoreWorkflowStudio';
import { ManagerConversationSurface } from './ManagerConversationSurface';
import type { ManagerWorkflowContext } from './ManagerConversationPanel';
import { initialWorkflow, WORKFLOW_BLOCKS, type StoreWorkflow } from '@/lib/store-workflow';

const registration = vi.hoisted(() => ({ value: null as ManagerWorkflowContext | null, freeze: false }));
vi.mock('./ManagerConversationPanel', () => ({
  ManagerPanelLink: ({ children }: { children: React.ReactNode }) => <Link href="/manager">{children}</Link>,
  useManagerWorkflowContext: (value: ManagerWorkflowContext) => { if (!registration.freeze) registration.value = value; },
}));
const STORE = { id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', name: '성수점' };
const OTHER = { id: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc', name: '강남점' };
const ID = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const CASE = 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee';
const CONVERSATION = { conversation_id: 'dddddddd-dddd-4ddd-8ddd-dddddddddddd', version: 1, last_sequence: 0,
  status: 'active', store_ids: [STORE.id], created_at: '2026-10-21T00:00:00Z', updated_at: '2026-10-21T00:00:00Z', expires_at: '2099-01-01T00:00:00Z' };
const TEXT = '매일 마감하고 오늘 매출이랑 재료비를 보고 얼마 남았는지 알려 줘.';
const readContext = () => registration.value!;
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status, headers: { 'content-type': 'application/json' } });
function deferred() { let release!: () => void; const promise = new Promise<void>((resolve) => { release = resolve; }); return { promise, release }; }
function record(definition: StoreWorkflow['definition'], layout: StoreWorkflow['layout'], revision = 1): StoreWorkflow {
  return { workflow_id: ID, store_id: STORE.id, title: definition.title, draft_revision: revision, active_revision: null, layout_revision: 1,
    control_version: 0, cancellation_epoch: 0, schedule: { next_due_at: null, timezone: null, last_error: null, last_checked_at: null },
    state: 'draft', definition, layout, validation: { valid: false, issues: [] }, semantic_digest: 'fixture', updated_at: '2026-10-25T00:00:00Z' };
}
function setup(options: { failure?: 'reject' | 'unknown'; held?: boolean; existing?: boolean; normal?: boolean; task?: boolean } = {}) {
  const writes: { path: string; method: string; body: Record<string, unknown> }[] = [];
  const reads: string[] = []; const hold = deferred(); const receipts = new Map<string, StoreWorkflow>();
  const content = initialWorkflow(false);
  let saved: StoreWorkflow | null = options.existing ? record(content.definition, content.layout, 7) : null;
  let draft: unknown = null; let history: unknown[] = []; let creates = 0;
  vi.stubGlobal('fetch', vi.fn(async (input: string, init: RequestInit = {}) => {
    const url = new URL(input, 'http://local'); const path = url.pathname; const method = init.method ?? 'GET';
    const body = init.body ? JSON.parse(String(init.body)) : {};
    if (method === 'GET') reads.push(path); else writes.push({ path, method, body });
    if (path.endsWith('/workflow-capabilities')) return json({ schema_version: 1, execution_configured: false, scheduling_configured: false,
      node_types: Object.entries(WORKFLOW_BLOCKS).map(([type, item]) => ({ type, ...item })), unsupported: [] });
    if (path.endsWith('/workflows')) {
      if (method === 'GET') return json({ workflows: saved && saved.store_id === url.searchParams.get('store_id') ? [saved] : [] });
      creates++;
      if (options.held) await hold.promise;
      if (options.failure === 'reject' && creates === 1) return json({}, 503);
      if (!receipts.has(body.command_id)) receipts.set(body.command_id, record(body.definition, body.layout));
      saved = receipts.get(body.command_id)!;
      if (options.failure === 'unknown' && creates === 1) throw new TypeError('response lost after persistent creation');
      return json(saved, 201);
    }
    if (path.endsWith(`/workflows/${ID}`)) return json(saved);
    if (path.endsWith(`/cases/${CASE}`)) return json({ case: { case_id: CASE, store_id: STORE.id, title: '근무표 빈 시간 확인', kind: 'task' },
      conversation_context: { conversation_id: CONVERSATION.conversation_id, store_id: STORE.id, message_id: STORE.id } });
    if (path.endsWith('/draft')) {
      if (method === 'PUT') draft = { ...body, conversation_id: CONVERSATION.conversation_id, version: body.expected_version + 1, expires_at: '2099-01-01T00:00:00Z' };
      return json({ draft });
    }
    if (path.endsWith('/messages')) {
      if (method === 'POST') {
        history = [{ message_id: STORE.id, client_message_id: body.client_message_id, role: 'user', sequence: 1, text: body.message,
          selected_workflow_id: body.selected_workflow_id, expected_workflow_revision: body.expected_workflow_revision,
          created_at: '2026-10-25T00:00:00Z', processing: { status: 'completed', result_message_id: ID, error_code: null } },
        { message_id: ID, role: 'assistant', sequence: 2, text: '요청을 확인했습니다.', created_at: '2026-10-25T00:00:01Z' }];
        return json({ message_id: STORE.id }, 202);
      }
      return json({ items: history, next_cursor: null });
    }
    if (path.includes('/interaction-default')) return json({ interaction: null });
    if (path.includes('/activity')) return json({ items: [], next_cursor: null, as_of: '2026-10-25T00:00:00Z' });
    if (path.endsWith(CONVERSATION.conversation_id)) return json(CONVERSATION);
    return json({ items: [], next_cursor: null });
  }));
  function tree(store = STORE, key = 'identity-a') {
    const conversation = { ...CONVERSATION, store_ids: [store.id] };
    return <div key={key}>{!options.normal && <StoreWorkflowStudio storeId={store.id} storeName={store.name} initialWorkflowId={options.existing ? ID : undefined} />}
      <ManagerConversationSurface store={store} workflowContext={options.normal || options.task ? undefined : readContext} requestedTaskId={options.task ? CASE : undefined}
        initial={{ ok: true, page: { items: [conversation], next_cursor: null } }} /></div>;
  }
  const view = render(tree());
  return { writes, reads, hold, receipts, view, tree, created: () => saved, creates: () => creates };
}
async function ready() { const input = screen.getByLabelText('매니저에게 보낼 메시지'); await waitFor(() => expect(input).toHaveProperty('disabled', false)); return input; }
async function send() { fireEvent.change(await ready(), { target: { value: TEXT } }); fireEvent.click(screen.getByRole('button', { name: '보내기' })); }
const messages = (writes: ReturnType<typeof setup>['writes']) => writes.filter((write) => write.path.endsWith('/messages') && write.method === 'POST');
const workflowCreates = (writes: ReturnType<typeof setup>['writes']) => writes.filter((write) => write.path.endsWith('/workflows') && write.method === 'POST');
afterEach(() => { vi.unstubAllGlobals(); registration.value = null; registration.freeze = false; });

describe('studio first-send preparation', () => {
  it('persists a blank before the first natural request and sends the receipt ID/revision without stale context or intake mode', async () => {
    const state = setup(); await ready(); registration.freeze = true;
    await send(); await waitFor(() => expect(messages(state.writes)).toHaveLength(1));
    const relevant = state.writes.filter((write) => write.method === 'POST');
    expect(relevant.map((write) => write.path.endsWith('/workflows') ? 'create' : 'message')).toEqual(['create', 'message']);
    expect(workflowCreates(state.writes)[0].body.definition).toMatchObject({ trigger: { kind: 'manual' }, nodes: [{ type: 'start' }] });
    expect(messages(state.writes)[0].body).toMatchObject({ message: TEXT, selected_store_id: STORE.id, selected_workflow_id: ID, expected_workflow_revision: 1 });
    expect(messages(state.writes)[0].body).not.toHaveProperty('interaction_choice_required');
    expect(messages(state.writes)[0].body).not.toHaveProperty('interaction_mode');
    expect(messages(state.writes)[0].body).not.toHaveProperty('target_case_id');
    expect(state.reads.some((path) => path.includes('/intents'))).toBe(false);
    expect(state.writes.filter((write) => write.path.endsWith('/draft')).some((write) => write.body.selected_workflow_id === ID)).toBe(true);
  });
  it.each(['reject', 'unknown'] as const)('retains the text and does not send after creation is %s, then retries the original create command', async (failure) => {
    const state = setup({ failure }); await send();
    await screen.findByText(/업무 초안을 준비하지 못했습니다/);
    expect(screen.getByLabelText('매니저에게 보낼 메시지')).toHaveProperty('value', TEXT);
    expect(messages(state.writes)).toHaveLength(0);
    fireEvent.click(screen.getByRole('button', { name: '보내기' }));
    await waitFor(() => expect(messages(state.writes)).toHaveLength(1));
    expect(workflowCreates(state.writes)).toHaveLength(2);
    expect(workflowCreates(state.writes)[1].body).toEqual(workflowCreates(state.writes)[0].body);
    expect(state.receipts.size).toBe(1);
  });
  it('allows one preparation and one message for duplicate submits during a held creation', async () => {
    const state = setup({ held: true }); const input = await ready(); fireEvent.change(input, { target: { value: TEXT } });
    const form = input.closest('form')!;
    act(() => { fireEvent.submit(form); fireEvent.submit(form); });
    await waitFor(() => expect(workflowCreates(state.writes)).toHaveLength(1)); expect(messages(state.writes)).toHaveLength(0);
    await act(async () => { state.hold.release(); }); await waitFor(() => expect(messages(state.writes)).toHaveLength(1));
    expect(workflowCreates(state.writes)).toHaveLength(1);
  });
  it.each(['store', 'identity', 'unmount'])('does not post stale chat when %s changes during preparation', async (change) => {
    const state = setup({ held: true }); await send(); await waitFor(() => expect(workflowCreates(state.writes)).toHaveLength(1));
    if (change === 'unmount') state.view.unmount();
    else state.view.rerender(state.tree(change === 'store' ? OTHER : STORE, change === 'store' ? 'store-b' : 'identity-b'));
    await act(async () => { state.hold.release(); });
    await waitFor(() => expect(state.receipts.size).toBe(1)); expect(messages(state.writes)).toHaveLength(0);
    if (change !== 'unmount') expect(screen.getByLabelText('매니저에게 보낼 메시지')).toHaveProperty('value', '');
  });
  it('does not create another blank when a saved workflow is selected', async () => {
    const state = setup({ existing: true }); await screen.findByDisplayValue('새 업무 방식'); await send();
    await waitFor(() => expect(messages(state.writes)).toHaveLength(1));
    expect(workflowCreates(state.writes)).toHaveLength(0);
    expect(messages(state.writes)[0].body).toMatchObject({ selected_workflow_id: ID, expected_workflow_revision: 7 });
  });
  it('keeps ordinary manager requests on the existing non-studio path', async () => {
    const state = setup({ normal: true }); await send(); await waitFor(() => expect(messages(state.writes)).toHaveLength(1));
    expect(workflowCreates(state.writes)).toHaveLength(0);
    expect(messages(state.writes)[0].body).toMatchObject({ message: TEXT, interaction_choice_required: true });
    expect(messages(state.writes)[0].body).not.toHaveProperty('selected_workflow_id');
  });
  it('keeps an explicit Task envelope and durable draft free of workflow preparation and metadata', async () => {
    const state = setup({ task: true });
    fireEvent.click(await screen.findByRole('button', { name: '이 업무에 대해 쓰기' }));
    const prepare = vi.fn(registration.value!.prepare); registration.value!.prepare = prepare; registration.freeze = true;
    await send(); await waitFor(() => expect(messages(state.writes)).toHaveLength(1));
    expect(prepare).not.toHaveBeenCalled(); expect(workflowCreates(state.writes)).toHaveLength(0);
    const message = messages(state.writes)[0].body;
    expect(message).toMatchObject({ message: TEXT, selected_store_id: STORE.id, target_case_id: CASE });
    for (const field of ['selected_workflow_id', 'expected_workflow_revision', 'interaction_mode', 'interaction_choice_required']) expect(message).not.toHaveProperty(field);
    const durable = state.writes.find((write) => write.path.endsWith('/draft') && Array.isArray(write.body.pending) && write.body.pending.length === 1)!.body;
    expect(durable).toMatchObject({ target_case_id: CASE });
    expect(durable).not.toHaveProperty('selected_workflow_id'); expect(durable).not.toHaveProperty('expected_workflow_revision');
    expect(durable.pending).toEqual([expect.objectContaining({ target_case_id: CASE })]);
    expect((durable.pending as Record<string, unknown>[])[0]).not.toHaveProperty('selected_workflow_id');
    expect((durable.pending as Record<string, unknown>[])[0]).not.toHaveProperty('expected_workflow_revision');
  });
});
