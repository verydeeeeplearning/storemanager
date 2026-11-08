import { expect, test, type Page } from '@playwright/test';
import { WORKFLOW_BLOCKS, initialWorkflow, type StoreWorkflow, type WorkflowDefinition } from '../../web/lib/store-workflow';

const STORE = '22222222-2222-4222-8222-222222222222';
const ID = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const CONVERSATION = { conversation_id: 'dddddddd-dddd-4ddd-8ddd-dddddddddddd', version: 1, last_sequence: 0,
  status: 'active', store_ids: [STORE], created_at: new Date().toISOString(), updated_at: new Date().toISOString(), expires_at: '2099-01-01T00:00:00Z' };

async function fixture(page: Page) {
  const auth = await page.request.post('/api/test/session', { data: { email: '00000000-0000-4000-8000-0000000000a1', secret: process.env.E2E_TEST_SECRET ?? 'local-only' } });
  expect(auth.ok(), `local auth failed (${auth.status()}); do not run against production`).toBeTruthy();
  const origin = new URL('/', page.url() === 'about:blank' ? process.env.E2E_WORKFLOW_BASE_URL ?? 'http://127.0.0.1:33381' : page.url()).origin;
  // The branch cookie supplies the store only when no upstream API is attached (shouldServeFixture).
  await page.context().addCookies([{ name: 'storeos_e2e_branch', value: 'onboarding:multi-store', url: origin },
    { name: 'storeos_store', value: STORE, url: origin }]);
  let saved: StoreWorkflow | null = null; let draft: unknown = null; let draftVersion = 0;
  let history: unknown[] = []; let conflict = false;
  const writes: { path: string; method: string; body: Record<string, unknown> }[] = [];
  function create(definition: WorkflowDefinition, layout: StoreWorkflow['layout']) {
    saved = { workflow_id: ID, store_id: STORE, title: definition.title, draft_revision: 1, active_revision: null, layout_revision: 1,
      control_version: 0, cancellation_epoch: 0, schedule: { next_due_at: null, timezone: null, last_error: null, last_checked_at: null },
      state: 'draft', definition, layout, validation: { valid: false, issues: [] }, semantic_digest: 'fixture-only', updated_at: new Date().toISOString() };
    return saved;
  }
  await page.route('**/api/manager/**', async (route) => {
    const request = route.request(); const path = new URL(request.url()).pathname; const method = request.method();
    const body = method === 'GET' ? {} : request.postDataJSON();
    if (method !== 'GET') writes.push({ path, method, body });
    if (path.endsWith('/workflow-capabilities')) return route.fulfill({ json: { schema_version: 1, execution_configured: false, scheduling_configured: false,
      node_types: Object.entries(WORKFLOW_BLOCKS).map(([type, block]) => ({ type, ...block })), unsupported: ['purchase', 'payment', 'external_message'] } });
    if (path.endsWith('/workflows')) return route.fulfill({ json: method === 'GET' ? { workflows: saved ? [saved] : [] } : create(body.definition, body.layout) });
    if (path.endsWith(`/workflows/${ID}`)) return route.fulfill({ json: saved });
    if (path.endsWith(`/workflows/${ID}/draft`)) {
      if (conflict) return route.fulfill({ status: 409, json: { code: 'workflow_conflict' } });
      saved = { ...saved!, definition: body.definition, title: body.definition.title, draft_revision: saved!.draft_revision + 1 };
      return route.fulfill({ json: saved });
    }
    if (path.endsWith(`/workflows/${ID}/layout`)) {
      saved = { ...saved!, layout: body.layout, layout_revision: saved!.layout_revision + 1 }; return route.fulfill({ json: saved });
    }
    if (path.endsWith(`/workflows/${ID}/validate`)) return route.fulfill({ json: { valid: true, issues: [] } });
    if (path.endsWith('/draft')) {
      if (method === 'PUT') draft = { ...body, conversation_id: CONVERSATION.conversation_id, version: ++draftVersion, expires_at: '2099-01-01T00:00:00Z' };
      return route.fulfill({ json: { draft } });
    }
    if (path.endsWith('/messages')) {
      if (method === 'POST') {
        expect(saved).not.toBeNull();
        expect(body).toMatchObject({ selected_workflow_id: ID, expected_workflow_revision: saved!.draft_revision });
        if (saved!.definition.nodes.length === 1) {
          const content = initialWorkflow(true);
          saved = { ...saved!, title: '대화로 만든 마감 확인', draft_revision: saved!.draft_revision + 1,
            definition: { ...content.definition, title: '대화로 만든 마감 확인' }, layout: content.layout, layout_revision: saved!.layout_revision + 1 };
        } else saved = { ...saved!, title: '금요일만 늦춰 마감 확인', draft_revision: saved!.draft_revision + 1,
          definition: { ...saved!.definition, title: '금요일만 늦춰 마감 확인' } };
        history = [{ message_id: STORE, sequence: 1, role: 'user', client_message_id: body.client_message_id, text: body.message, selected_workflow_id: body.selected_workflow_id,
          expected_workflow_revision: body.expected_workflow_revision, created_at: new Date().toISOString(), processing: { status: 'completed', result_message_id: ID, error_code: null } },
        { message_id: ID, sequence: 2, role: 'assistant', text: '초안에 저장했습니다.', created_at: new Date().toISOString() }];
        return route.fulfill({ status: 202, json: { message_id: STORE } });
      }
      return route.fulfill({ json: { items: history, next_cursor: null } });
    }
    if (path.endsWith('/conversations')) return route.fulfill({ json: { items: [CONVERSATION], next_cursor: null } });
    if (path.endsWith(CONVERSATION.conversation_id)) return route.fulfill({ json: CONVERSATION });
    if (path.endsWith('/interaction-default')) return route.fulfill({ json: { interaction: null } });
    return route.fulfill({ json: { items: [], accepted_outcomes: [], next_cursor: null, as_of: new Date().toISOString() } });
  });
  return { writes, read: () => saved!, setConflict: () => { conflict = true; saved = { ...saved!, title: '서버의 새 이름',
    definition: { ...saved!.definition, title: '서버의 새 이름' }, draft_revision: saved!.draft_revision + 1 }; } };
}

test('fixture GUI: blank creation, native drag, keyboard branches, separate layout save and reload', async ({ page }, info) => {
  const state = await fixture(page); await page.setViewportSize({ width: 1600, height: 1000 });
  await page.goto('/store/workflows');
  await expect(page.getByRole('button', { name: '직접 만들기', exact: true })).toBeEnabled();
  await page.getByRole('button', { name: '직접 만들기', exact: true }).click();
  await expect(page.getByLabel('업무 이름', { exact: true })).toHaveValue('새 업무 방식');
  await expect(page.locator('dialog[open]')).toBeVisible();
  const paletteRead = page.getByRole('button', { name: '자료 확인 추가', exact: true });
  const canvas = page.getByLabel('업무 흐름', { exact: true });
  await canvas.scrollIntoViewIfNeeded();
  await paletteRead.dragTo(canvas, { targetPosition: { x: 320, y: 180 } });
  await expect(page.locator('.store-workflow-node')).toHaveCount(2);
  await page.getByRole('button', { name: '계산·비교 추가', exact: true }).click();
  await page.getByRole('button', { name: '조건 나누기 추가', exact: true }).click();
  await page.getByRole('combobox', { name: '나눌 조건', exact: true }).selectOption('amount_below');
  await page.getByLabel('기준 금액(원)', { exact: true }).fill('75000');
  await page.getByRole('button', { name: '결과 확인 추가', exact: true }).click();
  await page.getByRole('button', { name: '알려 주기 추가', exact: true }).click();
  const nodes = await page.locator('.store-workflow-node').count(); expect(nodes).toBe(6);
  // Native port-to-port drag and the equivalent select connection both author the same definition.
  await page.getByRole('button', { name: '시작하기: 다음 단계 연결', exact: true }).dragTo(page.getByRole('button', { name: '자료 확인에 연결', exact: true }));
  for (const [label, target] of [['자료 확인', '계산·비교'], ['계산·비교', '조건 나누기'], ['결과 확인', '알려 주기']]) {
    await page.locator('.store-workflow-node-main').filter({ hasText: label }).click();
    await page.getByRole('combobox', { name: '다음 단계 연결 대상', exact: true }).selectOption({ label: target });
  }
  await page.locator('.store-workflow-node-main').filter({ hasText: '조건 나누기' }).click();
  await page.getByRole('combobox', { name: '조건에 맞으면 연결 대상', exact: true }).selectOption({ label: '결과 확인' });
  await page.getByRole('combobox', { name: '그 외에는 연결 대상', exact: true }).selectOption({ label: '알려 주기' });
  await page.getByRole('button', { name: '초안 저장', exact: true }).click();
  await expect(page.getByText('초안과 배치를 서버에 저장했습니다. 운영에 적용하는 단계는 별도입니다.', { exact: true })).toBeVisible();
  expect(state.read().definition.edges).toHaveLength(6);
  const ids = state.read().definition.nodes.map((node) => node.id); const revision = state.read().draft_revision;
  await page.getByRole('button', { name: '오른쪽으로 이동', exact: true }).focus(); await page.keyboard.press('Enter');
  const layoutWrites = state.writes.filter((call) => call.path.endsWith('/layout')).length;
  await page.getByRole('button', { name: '초안 저장', exact: true }).click();
  await expect.poll(() => state.writes.filter((call) => call.path.endsWith('/layout')).length).toBe(layoutWrites + 1);
  expect(state.read().draft_revision).toBe(revision);
  await page.goto(`/store/workflows?workflow_id=${ID}`);
  await expect(page.getByLabel('업무 이름', { exact: true })).toHaveValue('새 업무 방식');
  await expect(page.getByLabel('매니저에게 보낼 메시지', { exact: true })).toBeEnabled();
  expect(state.read().definition.nodes.map((node) => node.id)).toEqual(ids);
  await page.screenshot({ path: info.outputPath('desktop-workflow-fixture.png'), fullPage: true });
});

test('fixture chat and conflict: selected revision, settled reply refresh, unchanged layout and local edit retained', async ({ page }, info) => {
  const state = await fixture(page); await page.setViewportSize({ width: 1440, height: 1000 }); await page.goto('/store/workflows');
  await page.getByRole('button', { name: '매출·원가 템플릿', exact: true }).click();
  await expect(page.getByLabel('업무 이름', { exact: true })).toHaveValue('매출·직접원가 확인');
  const before = structuredClone(state.read());
  await page.getByLabel('매니저에게 보낼 메시지', { exact: true }).fill('금요일만 한 시간 늦춰 줘.');
  await page.getByRole('button', { name: '보내기', exact: true }).click();
  await expect(page.getByLabel('업무 이름', { exact: true })).toHaveValue('금요일만 늦춰 마감 확인');
  expect(state.writes.find((call) => call.path.endsWith('/messages'))?.body).toMatchObject({ selected_store_id: STORE,
    selected_workflow_id: ID, expected_workflow_revision: before.draft_revision, message: '금요일만 한 시간 늦춰 줘.' });
  expect(state.read().layout).toEqual(before.layout);
  await page.getByLabel('업무 이름', { exact: true }).fill('아직 저장하지 않은 이름'); state.setConflict();
  await page.getByRole('button', { name: '초안 저장', exact: true }).click();
  await expect(page.getByRole('region', { name: '저장 충돌 비교', exact: true })).toBeVisible();
  await expect(page.getByLabel('업무 이름', { exact: true })).toHaveValue('아직 저장하지 않은 이름');
  await page.screenshot({ path: info.outputPath('conflict-fixture.png'), fullPage: true });
});

test('fixture mobile: chat creation auto selects the new definition; 320/375 cards, touch alternatives and focus', async ({ page }, info) => {
  const state = await fixture(page); await page.setViewportSize({ width: 375, height: 812 }); await page.goto('/store/workflows');
  await expect(page.locator('dialog[open]')).toHaveCount(0);
  await page.getByRole('link', { name: '매니저와 대화', exact: true }).click();
  await page.getByLabel('매니저에게 보낼 메시지', { exact: true }).fill('매출과 원가를 확인하는 업무 방식을 초안으로 만들어 줘.');
  await page.getByRole('button', { name: '보내기', exact: true }).click();
  await expect(page.getByText('초안에 저장했습니다.', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: '대화 패널 닫기', exact: true }).click();
  await expect(page.getByLabel('업무 이름', { exact: true })).toHaveValue('대화로 만든 마감 확인');
  expect(state.writes.filter((call) => call.path.endsWith('/messages'))).toHaveLength(1);
  expect(state.writes.filter((call) => call.path.endsWith('/workflows') || call.path.endsWith('/messages'))
    .map((call) => call.path.split('/').at(-1))).toEqual(['workflows', 'messages']);
  for (const width of [320, 375]) {
    await page.setViewportSize({ width, height: 812 });
    await page.locator('#pos-content').evaluate((element) => { element.scrollTop = 0; });
    await expect.poll(() => page.evaluate(() => {
      const host = document.querySelector<HTMLElement>('.manager-companion');
      if (!host || host.hidden || getComputedStyle(host).opacity === '0') return false;
      const avatar = host.getBoundingClientRect();
      return Array.from(document.querySelectorAll('[data-companion-obstacle]')).some((element) => {
        const rect = element.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0 && rect.bottom > 0 && rect.top < innerHeight
          && avatar.left < rect.right && avatar.right > rect.left && avatar.top < rect.bottom && avatar.bottom > rect.top;
      });
    })).toBe(false);
    await page.screenshot({ path: info.outputPath(`mobile-${width}-overview-fixture.png`), fullPage: true });
    await page.locator('.store-workflow-node-main').filter({ hasText: '자료 확인' }).click();
    await page.getByLabel('단계 이름', { exact: true }).focus(); await expect(page.getByLabel('단계 이름', { exact: true })).toBeFocused();
    await page.getByRole('combobox', { name: '다음 단계 연결 대상', exact: true }).selectOption({ label: '계산·비교' });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    const nodeWidth = await page.locator('.store-workflow-node').first().evaluate((node) => node.getBoundingClientRect().width);
    expect(nodeWidth).toBeLessThanOrEqual(width);
    await page.screenshot({ path: info.outputPath(`mobile-${width}-fixture.png`), fullPage: true });
  }
});

