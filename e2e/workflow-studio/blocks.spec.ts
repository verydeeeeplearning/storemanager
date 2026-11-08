import { expect, test, type Page } from '@playwright/test';
import { contrastFailures, noHorizontalOverflow } from './checks';
import { WORKFLOW_BLOCKS, type StoreWorkflow, type WorkflowDefinition, type WorkflowRun } from '../../web/lib/store-workflow';

/** PLAN_72 Phase 6: inventory and Decision blocks in the studio and their run result, on fixed HTTP fixtures. */
const STORE = '22222222-2222-4222-8222-222222222222';
const ID = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const BASE = process.env.E2E_WORKFLOW_BASE_URL ?? 'http://127.0.0.1:33381';
const QUESTION = '오늘 바로 발주를 검토해야 하나요?';

const node = (id: string, type: keyof typeof WORKFLOW_BLOCKS, label: string, parameters: Record<string, string | number>) =>
  ({ id, type, label, parameters });
const edge = (source: string, target: string, branch: 'next' | 'yes' | 'no' = 'next') =>
  ({ id: `e_${source}_${branch}`, source, target, branch });
const DEFINITION: WorkflowDefinition = { schema_version: 1, title: '재고 부족 확인', trigger: { kind: 'manual' },
  nodes: [node('start', 'start', '시작', {}), node('read', 'read', '재고 읽기', { source: 'store_inventory' }),
    node('short', 'calculate', '부족 품목 세기', { operation: 'inventory_shortage' }),
    node('check', 'verify', '원천 대조', { check: 'source_reconciliation' }), node('ask', 'decide', '바로 알릴까', { question: QUESTION }),
    node('urgent', 'notify', '바로 알림', { channel: 'in_app' }), node('later', 'notify', '기록만', { channel: 'in_app' })],
  edges: [edge('start', 'read'), edge('read', 'short'), edge('short', 'check'), edge('check', 'ask'),
    edge('ask', 'urgent', 'yes'), edge('ask', 'later', 'no')] };
const WORKFLOW: StoreWorkflow = { workflow_id: ID, store_id: STORE, title: DEFINITION.title, draft_revision: 2, active_revision: 2,
  layout_revision: 1, control_version: 1, cancellation_epoch: 0, state: 'active', definition: DEFINITION,
  layout: { positions: DEFINITION.nodes.map((item, index) => ({ node_id: item.id, x: 32 + index % 2 * 272, y: 32 + Math.floor(index / 2) * 160 })) },
  schedule: { next_due_at: null, timezone: null, last_error: null, last_checked_at: null },
  validation: { valid: true, issues: [] }, semantic_digest: 'fixture-only', updated_at: new Date().toISOString() };
const at = (offset: number) => new Date(Date.parse('2026-10-25T09:00:00+09:00') + offset).toISOString();
const RUN: WorkflowRun = { run_id: 'run-1', workflow_id: ID, store_id: STORE, revision: 2, status: 'completed', business_date: '2026-10-24',
  created_at: at(0), result: { result_kind: 'inventory_shortage', status: 'completed', verified: true, business_date: '2026-10-24',
    reason_codes: [], source_refs: ['state:inventory_snapshots:1'], margin: null,
    shortage: { count: 1, as_of: '2026-10-25', items: [{ sku: 'beans', unit: 'kg', available_quantity: '1', reorder_on: '2026-10-25', depletion_on: '2026-10-26' }] } },
  steps: ['start', 'read', 'calculate', 'verify', 'decide', 'notify'].map((type, index) => ({ node_id: `n${index}`, node_type: type,
    ordinal: index + 1, output: {}, status: 'completed', reason_codes: [], source_refs: index === 1 ? ['state:inventory_snapshots:1'] : [],
    branch: type === 'decide' ? 'yes' : null, started_at: at(index * 100), finished_at: at(index * 100 + 240), duration_ms: 240 })) };

async function fixture(page: Page, capabilities: Record<string, unknown> = {}) {
  const auth = await page.request.post('/api/test/session', { data: { email: '00000000-0000-4000-8000-0000000000a1', secret: process.env.E2E_TEST_SECRET ?? 'local-only' } });
  expect(auth.ok(), `local auth failed (${auth.status()}); do not run against production`).toBeTruthy();
  const origin = new URL('/', BASE).origin;
  await page.context().addCookies([{ name: 'storeos_e2e_branch', value: 'onboarding:multi-store', url: origin },
    { name: 'storeos_store', value: STORE, url: origin }]);
  const writes: string[] = [];
  await page.route('**/api/manager/**', async (route) => {
    const request = route.request(); const path = new URL(request.url()).pathname;
    if (request.method() !== 'GET') writes.push(path);
    if (path.endsWith('/workflow-capabilities')) return route.fulfill({ json: { schema_version: 1, execution_configured: true, scheduling_configured: true,
      trials_configured: false, checks_configured: true, change_sets_configured: false,
      node_types: Object.entries(WORKFLOW_BLOCKS).map(([type, block]) => ({ type, ...block })), unsupported: ['purchase', 'payment', 'external_message'],
      ...capabilities } });
    if (path.endsWith('/workflows')) return route.fulfill({ json: { workflows: [WORKFLOW] } });
    if (path.endsWith(`/workflows/${ID}`)) return route.fulfill({ json: WORKFLOW });
    if (path.endsWith(`/workflows/${ID}/runs`)) return route.fulfill({ json: { runs: [RUN] } });
    if (path.endsWith('/conversations')) return route.fulfill({ json: { items: [], next_cursor: null } });
    if (path.endsWith('/interaction-default')) return route.fulfill({ json: { interaction: null } });
    return route.fulfill({ json: { items: [], accepted_outcomes: [], next_cursor: null, as_of: new Date().toISOString() } });
  });
  return { writes };
}

for (const width of [375, 1280]) {
  test(`inventory and Decision blocks at ${width}px: settings, branch labels, shortage result, contrast`, async ({ page }, info) => {
    const state = await fixture(page); await page.setViewportSize({ width, height: 900 });
    await page.goto(`/store/workflows?workflow_id=${ID}`);
    await expect(page.getByRole('button', { name: 'Decision 분기 추가' })).toBeVisible();
    await page.locator('.store-workflow-node-main', { hasText: '바로 알릴까' }).click();
    const settings = page.getByRole('region', { name: '선택한 블록 설정' });
    await expect(settings.getByLabel('Decision 질문')).toHaveValue(QUESTION);
    await expect(settings.getByText(/답을 받지 못하거나 확실하지 않으면/)).toBeVisible();
    await expect(settings.getByLabel('Decision이 예라고 하면 연결 대상')).toHaveValue('urgent');
    await expect(settings.getByLabel('Decision이 아니요라고 하면 연결 대상')).toHaveValue('later');
    await noHorizontalOverflow(page);
    expect(await contrastFailures(page, '[aria-label="선택한 블록 설정"]')).toEqual([]);
    await settings.screenshot({ path: info.outputPath(`decision-settings-${width}.png`) });

    await page.locator('.store-workflow-node-main', { hasText: '재고 읽기' }).click();
    await expect(settings.getByLabel('확인할 자료')).toHaveValue('store_inventory');

    const result = page.locator('.store-workflow-run', { hasText: '재주문 시점이 된 재고 품목 1개' });
    await expect(result).toBeVisible();
    await expect(result.getByText(/beans · 가용 1kg · 재주문일/)).toBeVisible();
    await expect(result.getByText('직접원가 마진')).toHaveCount(0);
    await expect(result.getByRole('list', { name: '단계별 실행 기록' })).toContainText('Decision 예 경로');
    await noHorizontalOverflow(page);
    expect(await contrastFailures(page, '.store-workflow-run')).toEqual([]);
    await result.screenshot({ path: info.outputPath(`inventory-result-${width}.png`) });
    expect(state.writes).toEqual([]);
  });
}

// PLAN_72 Phase 8: an applied Decision workflow on a server without Decision says its results will be withheld.
for (const width of [375, 1280]) {
  test(`Decision unavailable notice at ${width}px: applied workflow, readable, no writes`, async ({ page }, info) => {
    const state = await fixture(page, { decision_available: false }); await page.setViewportSize({ width, height: 900 });
    await page.goto(`/store/workflows?workflow_id=${ID}`);
    const review = page.getByRole('region', { name: '설정 확인과 운영 적용' });
    const note = review.getByRole('note', { name: 'Decision 사용 안내' });
    await expect(note).toContainText('지금 이 서버에서는 Decision 판단을 업무 흐름에 쓸 수 없습니다.');
    await expect(note).toContainText('적용한 업무를 실행하면 Decision 분기에서 결과가 보류됩니다.');
    await noHorizontalOverflow(page);
    expect(await contrastFailures(page, '[aria-label="Decision 사용 안내"]')).toEqual([]);
    await note.scrollIntoViewIfNeeded();
    await review.screenshot({ path: info.outputPath(`decision-unavailable-${width}.png`) });
    expect(state.writes).toEqual([]);
  });
}
