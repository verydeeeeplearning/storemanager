import { fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { StoreWorkflowChanges } from './StoreWorkflowChanges';
import type { WorkflowChange } from '@/lib/store-workflow';

afterEach(() => vi.unstubAllGlobals());

const base: WorkflowChange = {
  change_id: 'change-applied', workflow_id: 'workflow', store_id: 'store', actor_id: 'owner', origin: 'manager', source_message_id: 'message',
  status: 'applied', operations: [], summary: ["'마진이 낮은가' 단계를 '금액 계산' 다음에 추가"],
  base_draft_revision: 2, base_active_revision: 1, base_control_version: 1, base_state: 'active', proposed_semantic_digest: 'a'.repeat(64),
  check: { status: 'passed', blocking: [], warnings: [], cases: [] }, result_revision: 3, undo_revision: null, failure_code: null,
  created_at: '2026-10-25T09:00:00+09:00', updated_at: '2026-10-25T09:00:00+09:00', closed_at: null,
};
const blocked: WorkflowChange = {
  ...base, change_id: 'change-blocked', status: 'blocked', summary: ["'결과 확인' 단계 삭제"], result_revision: null,
  check: { status: 'blocked', warnings: [], cases: [], blocking: [{ code: 'missing_stage', case_id: null, path: 'nodes', message: '결과 확인 단계를 추가해 주세요.' }] },
};

function serve(changes: WorkflowChange[]) {
  const posts: { path: string; body: Record<string, unknown> }[] = [];
  vi.stubGlobal('fetch', vi.fn(async (path: string, init: RequestInit) => {
    if (init.method === 'GET') return Response.json({ changes });
    const body = JSON.parse(String(init.body)); posts.push({ path, body });
    const id = path.includes('change-applied') ? 'change-applied' : 'change-blocked';
    const status = path.includes('/undo?') ? 'undone' : 'cancelled';
    return Response.json({ ...(id === 'change-applied' ? base : blocked), status, undo_revision: status === 'undone' ? 4 : null });
  }));
  return posts;
}

it('shows what the manager changed, the check result and an undo for the current revision', async () => {
  const posts = serve([base]); const changed = vi.fn();
  render(<StoreWorkflowChanges storeId="store" workflowId="workflow" draftRevision={3} disabled={false} onChanged={changed} />);
  const card = await screen.findByRole('article', { name: /매니저가 바꾼 내용/ });
  expect(within(card).getByText("'마진이 낮은가' 단계를 '금액 계산' 다음에 추가")).toBeTruthy();
  expect(within(card).getByText('표준 점검 통과')).toBeTruthy();
  fireEvent.click(within(card).getByRole('button', { name: '이 변경 되돌리기' }));
  await vi.waitFor(() => expect(changed).toHaveBeenCalled());
  expect(posts[0].path).toContain('/workflow/changes/change-applied/undo?store_id=store');
  expect(typeof posts[0].body.command_id).toBe('string');
});

it('explains a blocked change and offers to leave the workflow as it is', async () => {
  const posts = serve([blocked]); const changed = vi.fn();
  render(<StoreWorkflowChanges storeId="store" workflowId="workflow" draftRevision={2} disabled={false} onChanged={changed} />);
  const card = await screen.findByRole('article', { name: /저장하지 않은 변경/ });
  expect(within(card).getByText('결과 확인 단계를 추가해 주세요.')).toBeTruthy();
  expect(within(card).queryByRole('button', { name: '이 변경 되돌리기' })).toBeNull();
  fireEvent.click(within(card).getByRole('button', { name: '그대로 두기' }));
  await vi.waitFor(() => expect(changed).toHaveBeenCalled());
  expect(posts[0].path).toContain('/changes/change-blocked/cancel?');
});

it('never offers undo after a later edit replaced the changed revision', async () => {
  serve([base]);
  render(<StoreWorkflowChanges storeId="store" workflowId="workflow" draftRevision={5} disabled={false} onChanged={vi.fn()} />);
  const card = await screen.findByRole('article', { name: /매니저가 바꾼 내용/ });
  expect(within(card).queryByRole('button', { name: '이 변경 되돌리기' })).toBeNull();
  expect(within(card).getByText('이 변경 뒤에 업무 방식이 다시 바뀌어 여기서 되돌릴 수 없습니다.')).toBeTruthy();
});

it('keeps the actions disabled while the screen has unsaved edits', async () => {
  serve([base, blocked]);
  render(<StoreWorkflowChanges storeId="store" workflowId="workflow" draftRevision={3} disabled onChanged={vi.fn()} />);
  expect((await screen.findByRole('button', { name: '이 변경 되돌리기' })).hasAttribute('disabled')).toBe(true);
  expect(screen.getByRole('button', { name: '그대로 두기' }).hasAttribute('disabled')).toBe(true);
});
