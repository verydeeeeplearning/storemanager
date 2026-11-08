import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { ManagerConversationPanel, useManagerWorkflowContext, type ManagerWorkflowContext } from './ManagerConversationPanel';
vi.mock('./ManagerConversationSurface', () => ({ ManagerConversationSurface: ({ workflowContext }: { workflowContext?: () => ManagerWorkflowContext }) =>
  <div><textarea aria-label="지속 대화" /><output aria-label="업무 방식 문맥">{workflowContext?.().workflowId ?? '문맥 없음'}</output></div> }));
const STORE = { id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', name: '성수점' };
let desktop = true;
beforeEach(() => {
  desktop = true;
  Object.defineProperties(HTMLDialogElement.prototype, {
    show: { configurable: true, value: function(this: HTMLDialogElement) { this.open = true; } },
    showModal: { configurable: true, value: function(this: HTMLDialogElement) { this.open = true; } },
    close: { configurable: true, value: function(this: HTMLDialogElement) { this.open = false; } },
  });
  vi.stubGlobal('matchMedia', (query: string) => ({ matches: query.includes('min-width') ? desktop : !desktop, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ items: [], next_cursor: null }))));
});
afterEach(() => vi.unstubAllGlobals());
function Workflow({ workflowId = 'workflow', storeId = STORE.id }: { workflowId?: string; storeId?: string }) {
  useManagerWorkflowContext({ storeId, workflowId, draftRevision: 1, onChanged: vi.fn() }); return <p>업무 흐름</p>;
}
it('opens the existing desktop panel, updates context without replacing chat, and clears context on page removal', async () => {
  const view = render(<ManagerConversationPanel store={STORE} stores={[STORE]}><Workflow /></ManagerConversationPanel>);
  const input = await screen.findByLabelText('지속 대화'); await expect(screen.findByRole('dialog')).resolves.toBeTruthy();
  expect(screen.getByLabelText('업무 방식 문맥').textContent).toBe('workflow');
  view.rerender(<ManagerConversationPanel store={STORE} stores={[STORE]}><Workflow workflowId="another" /></ManagerConversationPanel>);
  await waitFor(() => expect(screen.getByLabelText('업무 방식 문맥').textContent).toBe('another'));
  expect(screen.getByLabelText('지속 대화')).toBe(input);
  view.rerender(<ManagerConversationPanel store={STORE} stores={[STORE]}><p>다른 화면</p></ManagerConversationPanel>);
  await waitFor(() => expect(screen.getByLabelText('업무 방식 문맥').textContent).toBe('문맥 없음'));
  expect(screen.getByLabelText('지속 대화')).toBe(input);
});
it('does not open a compact modal automatically or register a different store', async () => {
  desktop = false;
  const view = render(<ManagerConversationPanel store={STORE} stores={[STORE]}><Workflow /></ManagerConversationPanel>);
  expect(screen.queryByRole('dialog')).toBeNull(); expect(fetch).not.toHaveBeenCalled();
  desktop = true;
  view.rerender(<ManagerConversationPanel store={STORE} stores={[STORE]}><Workflow storeId="foreign" /></ManagerConversationPanel>);
  expect(screen.queryByRole('dialog')).toBeNull(); expect(fetch).not.toHaveBeenCalled();
});
