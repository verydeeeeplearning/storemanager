import { test, expect, type Page } from '@playwright/test';
import { WORKFLOW_BLOCKS, type StoreWorkflow } from '../../web/lib/store-workflow';
const STORE = '22222222-2222-4222-8222-222222222222';
const BASE_URL = process.env.E2E_WORKFLOW_BASE_URL ?? 'http://127.0.0.1:33381';
const ID = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const TEXT = '매일 마감하고 오늘 매출이랑 재료비를 보고 얼마 남았는지 알려 줘.';
const conversation = { conversation_id: 'dddddddd-dddd-4ddd-8ddd-dddddddddddd', version: 1, last_sequence: 0, status: 'active',
  store_ids: [STORE], created_at: '2026-10-25T00:00:00Z', updated_at: '2026-10-25T00:00:00Z', expires_at: '2099-01-01T00:00:00Z' };
async function fixture(page: Page, mode: 'held' | 'unknown') {
  const auth = await page.request.post('/api/test/session', { data: { email: '00000000-0000-4000-8000-0000000000a1', secret: process.env.E2E_TEST_SECRET ?? 'local-only' } }); expect(auth.status()).toBe(200);
  await page.context().addCookies([{ name: 'storeos_e2e_branch', value: 'onboarding:multi-store', url: BASE_URL },
    { name: 'storeos_store', value: STORE, url: BASE_URL }]);
  const writes: { path: string; body: Record<string, unknown> }[] = []; const receipts = new Map<string, StoreWorkflow>();
  let saved: StoreWorkflow | null = null; let draft: unknown = null; let history: unknown[] = []; let createCount = 0;
  let release!: () => void; const held = new Promise<void>((resolve) => { release = resolve; });
  await page.route('**/*', async (route) => {
    const request = route.request(); const url = new URL(request.url());
    if (url.origin !== BASE_URL) return route.abort('blockedbyclient');
    if (!url.pathname.startsWith('/api/manager/')) return request.method() === 'GET' ? route.continue() : route.abort('blockedbyclient');
    const path = url.pathname; const method = request.method(); const body = method === 'GET' ? {} : request.postDataJSON();
    if (method !== 'GET') writes.push({ path, body });
    if (path.endsWith('/workflow-capabilities')) return route.fulfill({ json: { schema_version: 1, execution_configured: false, scheduling_configured: false,
      node_types: Object.entries(WORKFLOW_BLOCKS).map(([type, block]) => ({ type, ...block })), unsupported: [] } });
    if (path.endsWith('/workflows')) {
      if (method === 'GET') return route.fulfill({ json: { workflows: saved ? [saved] : [] } });
      createCount++; if (mode === 'held') await held;
      if (!receipts.has(body.command_id)) receipts.set(body.command_id, { workflow_id: ID, store_id: STORE, title: body.definition.title,
        definition: body.definition, layout: body.layout, draft_revision: 1, active_revision: null, layout_revision: 1, state: 'draft',
        control_version: 0, cancellation_epoch: 0, schedule: { next_due_at: null, timezone: null, last_error: null, last_checked_at: null },
        validation: { valid: false, issues: [] }, semantic_digest: 'fixture', updated_at: '2026-10-25T00:00:00Z' });
      saved = receipts.get(body.command_id)!;
      if (mode === 'unknown' && createCount === 1) return route.abort('failed');
      return route.fulfill({ status: 201, json: saved });
    }
    if (path.endsWith(`/workflows/${ID}`)) return route.fulfill({ json: saved });
    if (path.endsWith('/draft')) {
      if (method === 'PUT') draft = { ...body, conversation_id: conversation.conversation_id, version: body.expected_version + 1, expires_at: '2099-01-01T00:00:00Z' };
      return route.fulfill({ json: { draft } });
    }
    if (path.endsWith('/messages')) {
      if (method === 'POST') {
        history = [{ message_id: STORE, client_message_id: body.client_message_id, selected_workflow_id: body.selected_workflow_id,
          expected_workflow_revision: body.expected_workflow_revision, role: 'user', sequence: 1, text: body.message, created_at: '2026-10-25T00:00:00Z',
          processing: { status: 'completed', result_message_id: ID, error_code: null } },
        { message_id: ID, role: 'assistant', sequence: 2, text: '요청을 확인했습니다.', created_at: '2026-10-25T00:00:01Z' }];
        return route.fulfill({ status: 202, json: { message_id: STORE } });
      }
      return route.fulfill({ json: { items: history, next_cursor: null } });
    }
    if (path.endsWith('/conversations')) return route.fulfill({ json: { items: [conversation], next_cursor: null } });
    if (path.endsWith(conversation.conversation_id)) return route.fulfill({ json: conversation });
    if (path.endsWith('/interaction-default')) return route.fulfill({ json: { interaction: null } });
    return route.fulfill({ json: { items: [], next_cursor: null, accepted_outcomes: [], as_of: '2026-10-25T00:00:00Z' } });
  });
  return { writes, release, receipts };
}
test('desktop auto-open cannot bypass persistent preparation, including duplicate first-send clicks', async ({ page }, info) => {
  const state = await fixture(page, 'held'); await page.goto('/store/workflows');
  await expect(page.locator('dialog[open]')).toBeVisible(); await expect(page.locator('.store-workflow-node')).toHaveCount(0);
  await page.getByLabel('매니저에게 보낼 메시지').fill(TEXT); await page.getByRole('button', { name: '보내기', exact: true }).dblclick();
  await expect.poll(() => state.writes.filter((write) => write.path.endsWith('/workflows')).length).toBe(1);
  expect(state.writes.filter((write) => write.path.endsWith('/messages'))).toHaveLength(0);
  await expect(page.getByRole('button', { name: '업무 초안 준비 중' })).toBeDisabled(); state.release();
  await expect.poll(() => state.writes.filter((write) => write.path.endsWith('/messages')).length).toBe(1);
  const business = state.writes.filter((write) => write.path.endsWith('/workflows') || write.path.endsWith('/messages'));
  expect(business.map((write) => write.path.split('/').at(-1))).toEqual(['workflows', 'messages']);
  expect(business[1].body).toMatchObject({ message: TEXT, selected_store_id: STORE, selected_workflow_id: ID, expected_workflow_revision: 1 });
  expect(business[1].body).not.toHaveProperty('interaction_choice_required'); expect(business[1].body).not.toHaveProperty('interaction_mode');
  await expect(page.locator('.store-workflow-node')).toHaveCount(1);
  await info.attach('fixture-request-order.json', { body: JSON.stringify(business, null, 2), contentType: 'application/json' });
  await page.screenshot({ path: info.outputPath('prepared-first-natural-request.png'), fullPage: true });
});
test('unknown creation preserves natural text and retries the same command before sending once', async ({ page }, info) => {
  const state = await fixture(page, 'unknown'); await page.goto('/store/workflows');
  await page.getByLabel('매니저에게 보낼 메시지').fill(TEXT); await page.getByRole('button', { name: '보내기', exact: true }).click();
  await expect(page.getByText(/업무 초안을 준비하지 못했습니다/)).toBeVisible();
  await expect(page.getByLabel('매니저에게 보낼 메시지')).toHaveValue(TEXT);
  expect(state.writes.filter((write) => write.path.endsWith('/messages'))).toHaveLength(0);
  await page.getByRole('button', { name: '보내기', exact: true }).click();
  await expect.poll(() => state.writes.filter((write) => write.path.endsWith('/messages')).length).toBe(1);
  const creates = state.writes.filter((write) => write.path.endsWith('/workflows'));
  expect(creates).toHaveLength(2); expect(creates[1].body).toEqual(creates[0].body); expect(state.receipts.size).toBe(1);
  await info.attach('fixture-idempotent-retry.json', { body: JSON.stringify(state.writes, null, 2), contentType: 'application/json' });
  await page.screenshot({ path: info.outputPath('unknown-create-recovered.png'), fullPage: true });
});
