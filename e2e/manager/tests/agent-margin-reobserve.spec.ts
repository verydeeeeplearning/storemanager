import { expect, test, type Page } from '@playwright/test';

import { answerRow, openConversation, sendMessage, waitForReview } from '../flow';
import { acceptNativeWork, requireNativeProfile } from '../fixtures/native-work';
import { DEV_STORE_ID, MANAGER_APP_DSN, MANAGER_DEMO_BUSINESS_DATE, marginReobserveFixture, RUN_TAG,
  runManagerTicks } from '../harness';

type Snapshot = {
  case: { case_id: string; lifecycle: string; source_ref: string };
  sales: { id: string; units_sold: number }[];
  costs: { id: string; unit_cost_krw: number }[];
  receipts: { status: string; source_row_id: string; business_date: string }[];
  rechecks: { source_coverage: string; source_read_state: string; source_digest: string;
    run_id: string; unmet: string[] }[];
  reassessments: { outcome: string; candidate: { action_kind: string } | null }[];
  read_observations?: { run_id: string; result_ref: string; business_date: string; status: string }[];
  current_source?: { coverage: string; expected_read_ref: string; missing_inputs: string[] };
  tool_receipts?: { action: string; run_id: string }[];
  human_confirmation_required?: boolean;
  human_confirmation_count?: number;
};

test.beforeAll(() => { requireNativeProfile(); });

function readCount(value: Snapshot): number {
  return value.read_observations?.length ?? value.rechecks?.length ?? 0;
}

function assertNativeRead(value: Snapshot, coverage: string): void {
  expect(value.current_source?.coverage).toBe(coverage);
  expect(value.read_observations?.at(-1)?.result_ref).toBe(value.current_source?.expected_read_ref);
  expect(value.current_source?.expected_read_ref).toMatch(/^state:manager-work-context:[a-f0-9]{64}$/);
  expect(value.tool_receipts?.some((item) => item.action === 'record_result')).toBeTruthy();
}

function snapshot(caseId: string, day: string, menu: string): Snapshot {
  const value = JSON.parse(marginReobserveFixture('probe', [caseId, day, menu])) as Snapshot;
  if (new URL(MANAGER_APP_DSN).pathname === '/storeos_dev_plan70_e2e') {
    expect(value.current_source).toBeTruthy();
    expect(value.read_observations).toBeDefined();
  }
  return value;
}

async function acceptedWork(page: Page, text: string): Promise<string> {
  if (new URL(MANAGER_APP_DSN).pathname === '/storeos_dev_plan70_e2e') {
    return (await acceptNativeWork(page, text)).caseId;
  }
  // Retained legacy review path; the Phase 6 profile guard above forbids running the protected DB.
  await openConversation(page);
  await sendMessage(page, text);
  const answer = await waitForReview(page, text);
  await answer.getByRole('button', { name: '맡길 내용 확인하기' }).click();
  const card = answer.locator('li.mgr-intent').first();
  await card.getByRole('button', { name: '이 업무 맡기기' }).click();
  await expect(card).toContainText('업무가 접수됐어요.');
  const href = await card.getByRole('link', { name: '업무 보기' }).getAttribute('href');
  expect(href).toMatch(/^\/cases\//);
  return href!.split('/')[2];
}

async function fillMargin(page: Page, menu: string, units: string): Promise<void> {
  await page.goto('/store/margin');
  await page.getByLabel('메뉴 코드', { exact: true }).fill(menu);
  await page.getByLabel('메뉴 이름', { exact: true }).fill(`Q03 ${menu}`);
  await page.getByLabel('판매가 (원)', { exact: true }).fill('6000');
  await page.getByLabel('한 개당 재료비 (원)', { exact: true }).fill('2000');
  await page.getByLabel('오늘 판매 수량', { exact: true }).fill(units);
  await page.getByRole('button', { name: '저장하고 마진 다시 계산', exact: true }).click();
}

async function prepareSources(page: Page, day: string): Promise<void> {
  const missing = JSON.parse(marginReobserveFixture('prepare', [day])) as string[];
  for (const menu of missing) {
    const cost = await page.request.post('/api/finance/menu-costs', {
      data: { store_id: DEV_STORE_ID, menu_id: menu, name: `Q03 ${menu}`,
        effective_from: day, sell_price_krw: 6000, unit_cost_krw: 2000 },
    });
    expect(cost.ok(), await cost.text()).toBeTruthy();
  }
}

async function recordSale(page: Page, day: string, menu: string, units: number): Promise<void> {
  const response = await page.request.post('/api/finance/sales-entries', {
    data: { store_id: DEV_STORE_ID, business_date: day, menu_id: menu, units_sold: units,
      idempotency_key: `manual-sale:${DEV_STORE_ID}:${day}:${menu}` },
  });
  expect(response.ok(), await response.text()).toBeTruthy();
}

test('점주가 실제 마진 화면에서 빠진 원가를 저장하면 같은 업무에서 변경된 원천을 다시 확인한다',
  async ({ page, context }, testInfo) => {
    const day = MANAGER_DEMO_BUSINESS_DATE;
    test.setTimeout(180_000);
    const today = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Seoul' }).format(new Date());
    expect(day).toBe(today);
    await prepareSources(page, day!);
    const menu = `q03-${RUN_TAG}`;
    const text = `오늘 상품별 마진을 확인해 주세요. [reobserve ${RUN_TAG}]`;
    const caseId = await acceptedWork(page, text);
    const yesterday = new Date(`${day}T00:00:00Z`);
    yesterday.setUTCDate(yesterday.getUTCDate() - 1);
    const otherDay = yesterday.toISOString().slice(0, 10);
    await recordSale(page, otherDay, menu, 30);
    runManagerTicks(8);
    expect(readCount(snapshot(caseId, day!, menu))).toBe(0);
    await recordSale(page, day!, menu, 30);
    for (let attempt = 0; attempt < 4; attempt += 1) {
      runManagerTicks(8);
      if (readCount(snapshot(caseId, day!, menu))) break;
    }
    const before = snapshot(caseId, day!, menu);
    if (before.current_source) assertNativeRead(before, 'partial');
    else expect(before.rechecks.at(-1)?.source_coverage).toBe('partial');
    expect(before.costs).toHaveLength(0);
    expect(before.sales).toHaveLength(1);
    await page.close();

    const input = await context.newPage();
    await fillMargin(input, menu, '30');
    await expect(input.getByRole('status')).toContainText(`Q03 ${menu} 판매 30개를 기록했습니다.`);
    await input.close();
    let after = snapshot(caseId, day!, menu);
    for (let attempt = 0; attempt < 4; attempt += 1) {
      runManagerTicks(8);
      after = snapshot(caseId, day!, menu);
      if (after.current_source ? readCount(after) > readCount(before)
        && after.read_observations?.at(-1)?.result_ref === after.current_source.expected_read_ref
        : after.rechecks.at(-1)?.source_coverage === 'complete') break;
    }
    expect(after.case.case_id).toBe(caseId);
    expect(after.case.source_ref).toBe(before.case.source_ref);
    expect(after.costs).toHaveLength(1);
    expect(after.costs[0].unit_cost_krw).toBe(2000);
    expect(after.sales).toHaveLength(1);
    expect(after.sales[0].units_sold).toBe(30);
    expect(after.receipts).toHaveLength(2);
    expect(after.receipts.every((r) => r.status === 'done' && r.business_date === day)).toBe(true);
    if (after.current_source) {
      assertNativeRead(after, 'complete');
      expect(readCount(after)).toBeGreaterThan(readCount(before));
      expect(after.read_observations?.at(-1)?.result_ref).not.toBe(before.read_observations?.at(-1)?.result_ref);
      expect(after.read_observations?.at(-1)?.run_id).not.toBe(before.read_observations?.at(-1)?.run_id);
      expect(after.read_observations?.every((item) => item.business_date === day)).toBeTruthy();
      expect(after.human_confirmation_required).toBe(true);
      expect(after.human_confirmation_count).toBe(0);
    } else {
      expect(after.rechecks.at(-1)?.source_read_state).toBe('read_changed');
      expect(after.rechecks.at(-1)?.source_coverage).toBe('complete');
      expect(after.rechecks.at(-1)?.source_digest).toMatch(/^[a-f0-9]{64}$/);
      expect(after.rechecks.at(-1)?.source_digest).not.toBe(before.rechecks.at(-1)?.source_digest);
      expect(after.rechecks.at(-1)?.run_id).not.toBe(before.rechecks.at(-1)?.run_id);
    }
    expect(after.case.lifecycle).not.toBe('resolved');
    await testInfo.attach('q03-source-before-after', {
      body: JSON.stringify({ day, storeId: DEV_STORE_ID, before, after }, null, 2),
      contentType: 'application/json',
    });
    const restored = await context.newPage();
    await restored.goto(`/cases/${caseId}`);
    // 화면 라벨은 서버의 실제 상태를 따른다. native 경로는 같은 업무를 진행 중(executing)으로
    // 유지하고, 옛 재확인 경로만 관찰 중(monitoring)으로 바꾼다.
    const lifecycleLabel = ({ executing: '진행 중', monitoring: '관찰 중' } as Record<string, string>)[after.case.lifecycle];
    expect(lifecycleLabel, `unexpected lifecycle ${after.case.lifecycle}`).toBeTruthy();
    await expect(restored.getByText(lifecycleLabel!, { exact: true }).first()).toBeVisible();
    await expect(restored.getByRole('heading', { name: '변경 이력', exact: true })).toBeVisible();
    await restored.goto('/manager');
    await expect(answerRow(restored, text)).toBeVisible();
  });

test('원가는 저장됐지만 판매량이 충돌하면 전체 성공을 표시하지 않고 기존 판매를 보존한다',
  async ({ page }, testInfo) => {
    test.setTimeout(180_000);
    const day = MANAGER_DEMO_BUSINESS_DATE;
    expect(day).toBe(new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Seoul' }).format(new Date()));
    await prepareSources(page, day);
    const menu = `q03-partial-${RUN_TAG}`;
    const caseId = await acceptedWork(page, `오늘 마진을 확인해 주세요. [partial ${RUN_TAG}]`);
    await recordSale(page, day, menu, 4);
    runManagerTicks(8);
    const before = snapshot(caseId, day, menu);
    if (before.current_source) assertNativeRead(before, 'partial');
    else expect(before.rechecks.at(-1)?.source_coverage).toBe('partial');
    await fillMargin(page, menu, '5');
    await expect(page.getByRole('alert').filter({ hasText: '같은 메뉴에 다른 수량' }))
      .toContainText('같은 메뉴에 다른 수량이 이미 기록돼 있습니다.');
    await expect(page.getByText(`Q03 ${menu} 판매 5개를 기록했습니다.`)).toHaveCount(0);
    let after = snapshot(caseId, day, menu);
    for (let attempt = 0; attempt < 4; attempt += 1) {
      runManagerTicks(8);
      after = snapshot(caseId, day, menu);
      if (readCount(after) > readCount(before)) break;
    }
    expect(readCount(after)).toBeGreaterThan(readCount(before));
    if (after.current_source) {
      assertNativeRead(after, 'complete');
      expect(after.read_observations?.at(-1)?.run_id).not.toBe(before.read_observations?.at(-1)?.run_id);
      expect(after.read_observations?.at(-1)?.result_ref).not.toBe(before.read_observations?.at(-1)?.result_ref);
      expect(after.human_confirmation_required).toBe(true);
      expect(after.human_confirmation_count).toBe(0);
    } else {
      expect(after.rechecks.at(-1)?.run_id).not.toBe(before.rechecks.at(-1)?.run_id);
      expect(after.rechecks.at(-1)?.source_read_state).toBe('read_changed');
      expect(after.rechecks.at(-1)?.source_digest).toMatch(/^[a-f0-9]{64}$/);
      expect(after.rechecks.at(-1)?.source_digest).not.toBe(before.rechecks.at(-1)?.source_digest);
    }
    expect(after.costs).toHaveLength(1);
    expect(after.sales).toHaveLength(1);
    expect(after.sales[0].units_sold).toBe(4);
    expect(after.receipts).toHaveLength(2);
    expect(after.receipts.every((r) => r.status === 'done')).toBe(true);
    expect(after.case.lifecycle).not.toBe('resolved');
    if (!after.current_source) expect(after.rechecks.at(-1)?.unmet.length).toBeGreaterThan(0);
    await testInfo.attach('q03-partial-source-commit', {
      body: JSON.stringify({ day, storeId: DEV_STORE_ID, before, after }, null, 2),
      contentType: 'application/json',
    });
  });
