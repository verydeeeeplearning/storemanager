import { expect, test, type Page } from '@playwright/test';
import { contrastFailures, noHorizontalOverflow } from './checks';
import { WORKFLOW_BLOCKS, initialWorkflow, type StoreWorkflow, type WorkflowChange, type WorkflowRun } from '../../web/lib/store-workflow';

/** PLAN_72 Phase 5: change cards, undo/leave-as-is and the step timeline on fixed HTTP fixtures. */
const STORE = '22222222-2222-4222-8222-222222222222';
const ID = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const BASE = process.env.E2E_WORKFLOW_BASE_URL ?? 'http://127.0.0.1:33381';

function workflow(revision: number): StoreWorkflow {
  const content = initialWorkflow(true);
  return { workflow_id: ID, store_id: STORE, title: '매일 마진 확인', draft_revision: revision, active_revision: 1, layout_revision: 1,
    control_version: 1, cancellation_epoch: 0, schedule: { next_due_at: null, timezone: null, last_error: null, last_checked_at: null },
    state: 'active', definition: { ...content.definition, title: '매일 마진 확인' }, layout: content.layout,
    validation: { valid: true, issues: [] }, semantic_digest: 'fixture-only', updated_at: new Date().toISOString() };
}
const check = (status: 'passed' | 'blocked') => ({ status, warnings: [], cases: [], semantic_digest: 'fixture-only',
  blocking: status === 'blocked' ? [{ code: 'missing_stage', case_id: null, path: 'nodes', message: '결과 확인 단계를 추가해 주세요.' }] : [] });
function change(id: string, status: WorkflowChange['status'], summary: string, result: number | null): WorkflowChange {
  return { change_id: id, workflow_id: ID, store_id: STORE, actor_id: 'owner', origin: 'manager', source_message_id: null, status,
    operations: [], summary: [summary], base_draft_revision: 2, base_active_revision: 1, base_control_version: 1, base_state: 'active',
    proposed_semantic_digest: 'a'.repeat(64), check: check(status === 'blocked' ? 'blocked' : 'passed'), result_revision: result,
    undo_revision: null, failure_code: null, created_at: new Date().toISOString(), updated_at: new Date().toISOString(), closed_at: null };
}
const at = (offset: number) => new Date(Date.parse('2026-10-25T09:00:00+09:00') + offset).toISOString();
const RUN: WorkflowRun = { run_id: 'run-1', workflow_id: ID, store_id: STORE, revision: 1, status: 'withheld', business_date: '2026-10-25',
  created_at: at(0), result: { status: 'withheld', verified: false, business_date: '2026-10-25', reason_codes: ['stale_evidence'], source_refs: ['sales:1'], margin: null },
  steps: ['start', 'read', 'calculate', 'verify', 'notify'].map((type, index) => ({ node_id: `n${index}`, node_type: type, ordinal: index + 1, output: {},
    status: index === 0 || index === 2 ? 'completed' : 'withheld', reason_codes: index === 1 ? ['stale_evidence'] : [], source_refs: index === 1 ? ['sales:1'] : [],
    branch: null, started_at: at(index * 100), finished_at: at(index * 100 + 40), duration_ms: 40 })) };

async function fixture(page: Page) {
  const auth = await page.request.post('/api/test/session', { data: { email: '00000000-0000-4000-8000-0000000000a1', secret: process.env.E2E_TEST_SECRET ?? 'local-only' } });
  expect(auth.ok(), `local auth failed (${auth.status()}); do not run against production`).toBeTruthy();
  const origin = new URL('/', BASE).origin;
  await page.context().addCookies([{ name: 'storeos_e2e_branch', value: 'onboarding:multi-store', url: origin },
    { name: 'storeos_store', value: STORE, url: origin }]);
  let saved = workflow(3);
  let changes = [change('cccccccc-cccc-4ccc-8ccc-ccccccccccc1', 'applied', "'마진이 낮은가' 단계를 '계산·비교' 다음에 추가", 3),
    change('cccccccc-cccc-4ccc-8ccc-ccccccccccc2', 'blocked', "'결과 확인' 단계 삭제", null)];
  const writes: { path: string; body: Record<string, unknown> }[] = [];
  await page.route('**/api/manager/**', async (route) => {
    const request = route.request(); const path = new URL(request.url()).pathname; const method = request.method();
    const body = method === 'GET' ? {} : request.postDataJSON();
    if (method !== 'GET') writes.push({ path, body });
    if (path.endsWith('/workflow-capabilities')) return route.fulfill({ json: { schema_version: 1, execution_configured: true, scheduling_configured: true,
      trials_configured: false, checks_configured: true, change_sets_configured: true,
      node_types: Object.entries(WORKFLOW_BLOCKS).map(([type, block]) => ({ type, ...block })), unsupported: ['purchase', 'payment', 'external_message'] } });
    if (path.endsWith('/workflows')) return route.fulfill({ json: { workflows: [saved] } });
    if (path.endsWith(`/workflows/${ID}`)) return route.fulfill({ json: saved });
    if (path.endsWith(`/workflows/${ID}/runs`)) return route.fulfill({ json: { runs: [RUN] } });
    if (path.endsWith(`/workflows/${ID}/changes`)) return route.fulfill({ json: { changes } });
    const closing = path.match(/\/changes\/([^/]+)\/(undo|cancel)$/);
    if (closing) {
      const [, changeId, action] = closing;
      changes = changes.map((item) => item.change_id === changeId ? { ...item, status: action === 'undo' ? 'undone' : 'cancelled',
        undo_revision: action === 'undo' ? 4 : null, closed_at: new Date().toISOString() } : item);
      if (action === 'undo') saved = workflow(4);
      return route.fulfill({ json: changes.find((item) => item.change_id === changeId) });
    }
    if (path.endsWith('/conversations')) return route.fulfill({ json: { items: [], next_cursor: null } });
    if (path.endsWith('/interaction-default')) return route.fulfill({ json: { interaction: null } });
    return route.fulfill({ json: { items: [], accepted_outcomes: [], next_cursor: null, as_of: new Date().toISOString() } });
  });
  return { writes };
}

for (const width of [375, 1280]) {
  test(`change cards and run timeline at ${width}px: keyboard undo, leave as is, contrast`, async ({ page }, info) => {
    const state = await fixture(page); await page.setViewportSize({ width, height: 900 });
    await page.goto(`/store/workflows?workflow_id=${ID}`);
    const section = page.getByRole('region', { name: '최근 변경 내용' });
    await expect(section.getByText("'마진이 낮은가' 단계를 '계산·비교' 다음에 추가")).toBeVisible();
    await expect(section.getByText('결과 확인 단계를 추가해 주세요.')).toBeVisible();
    const timeline = page.getByRole('list', { name: '단계별 실행 기록' });
    await expect(timeline.locator(':scope > li')).toHaveCount(5);
    await expect(timeline.locator(':scope > li').nth(1)).toContainText('원천 자료의 확인 시점이 오래되었습니다.');
    // Reasons nested in a step keep the timeline's text size instead of the page list style.
    expect(await timeline.locator('ul > li').first().evaluate((el) => getComputedStyle(el).fontSize))
      .toBe(await timeline.evaluate((el) => getComputedStyle(el).fontSize));
    await noHorizontalOverflow(page);
    expect(await contrastFailures(page, '[aria-label="최근 변경 내용"], .store-workflow-timeline')).toEqual([]);
    // The shell scrolls an inner container, so capture the new sections themselves rather than the page.
    await section.screenshot({ path: info.outputPath(`change-cards-${width}.png`) });
    await timeline.screenshot({ path: info.outputPath(`run-timeline-${width}.png`) });

    const undo = section.getByRole('button', { name: '이 변경 되돌리기' });
    await undo.focus(); await page.keyboard.press('Enter');
    await expect(section.getByText('되돌린 변경')).toBeVisible();
    await expect(page.getByText('초안 4차', { exact: false })).toBeVisible();
    const leave = section.getByRole('button', { name: '그대로 두기' });
    await leave.focus(); await page.keyboard.press('Enter');
    await expect(section.getByText('그대로 둔 변경')).toBeVisible();
    expect(state.writes.map((write) => write.path.replace(/.*\/changes\//, ''))).toEqual([
      'cccccccc-cccc-4ccc-8ccc-ccccccccccc1/undo', 'cccccccc-cccc-4ccc-8ccc-ccccccccccc2/cancel']);
    expect(state.writes.every((write) => Object.keys(write.body).join() === 'command_id')).toBe(true);
    await noHorizontalOverflow(page);
  });
}
