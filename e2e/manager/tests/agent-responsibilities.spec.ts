import { expect, test } from '@playwright/test';
import type { components } from '../../../web/lib/api/generated';
import { adopted, settleFirstRound, stopActiveResponsibilities } from '../fixtures/native-rounds';
import { acceptNativeWork, caseDetail, requireNativeProfile } from '../fixtures/native-work';
import { DEV_STORE_ID, RUN_TAG, runManagerTicks } from '../harness';

type Responsibility = components['schemas']['ManagerResponsibilityDTO'];

// PLAN_70 7.6 + Phase 7 품질 게이트: 반복 책임 접수 -> 조회 -> 첫 회차 -> 중지.
// 서버 환경은 `MANAGER_NATIVE_ROUNDS_ENABLED` 가 켜져 있어야 한다. `configure_plan70_demo()` 가
// API 프로세스와 tick 하위 프로세스에 모두 기본으로 켠다(scripts/dev/manager_plan70_demo.py).
// ⚠️ 작성과 정적 검증만 했고 브라우저로는 실행하지 않았다(p7g). 통합 담당이 W 에서 실행한다.
test.beforeAll(() => { requireNativeProfile(); });

// 이 스위트가 열어 둔 반복 책임이 다음 시험이나 다음 실행에 남지 않게 제품 중지 API 로 닫는다.
test.afterEach(async ({ page }) => { await stopActiveResponsibilities(page); });

test('맡긴 일에서 반복 책임 화면으로 가고 공유 정보만 읽으며 다시 시작 조작이 없다', async ({ page }) => {
  await page.goto('/manager/work');
  const listResponse = page.waitForResponse((response) => response.url().includes('/api/manager/responsibilities?'));
  await page.getByRole('link', { name: '반복 책임', exact: true }).click();
  await expect(page).toHaveURL(/\/manager\/responsibilities$/);
  const response = await listResponse;
  expect(response.ok(), await response.text()).toBeTruthy();
  const payload = await response.json() as { items: Array<Record<string, unknown>> };
  expect(new URL(response.url()).searchParams.get('store_id')).toBe(DEV_STORE_ID);
  expect(JSON.stringify(payload)).not.toMatch(/"(?:accepted_by|acceptor|snapshot_id|actor_id|runtime_identity)"/);
  for (const item of payload.items) expect(item.review).toBeNull();
  await expect(page.getByRole('region', { name: '반복 책임', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: /다시 시작|재개/ })).toHaveCount(0);
  await page.setViewportSize({ width: 320, height: 700 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
});

test('반복 책임을 접수하면 조회되고 첫 회차가 열린 뒤, 중지하면 예정된 확인이 닫히고 다시 시작할 수 없다', async ({ page }) => {
  test.setTimeout(240_000);
  // 카드가 서로 구분되지 않으므로 앞선 실행이 남긴 활성 책임을 먼저 닫아 활성 카드를 정확히 1개로 만든다.
  await stopActiveResponsibilities(page);

  // 1. 접수: 점주의 대화 -> 검토 초안 -> '이 업무 맡기기'. 접수 트랜잭션의 훅이 부모와 첫 약속을 만든다.
  const accepted = await acceptNativeWork(page,
    `매시간 지원사업 준비 상태를 확인해 주세요. [responsibility ${RUN_TAG}]`);
  expect(accepted.draft.kind).toBe('responsibility');
  const before = adopted(accepted.caseId);
  expect(before.parent).toMatchObject({ state: 'active', version: 1, stop_epoch: 0, recurrence_seconds: 3600 });
  expect(before.active_promises).toBe(1);
  expect(before.rounds).toHaveLength(0);

  // 2. 조회: 공유 정보만 보이고, 접수자·snapshot 같은 내부 식별자는 응답에 없다.
  const listResponse = page.waitForResponse((response) => response.request().method() === 'GET'
    && response.url().includes('/api/manager/responsibilities?'));
  await page.goto('/manager/responsibilities');
  const listed = await (await listResponse).json() as { items: Responsibility[] };
  expect(JSON.stringify(listed)).not.toMatch(/"(?:accepted_by|acceptor|snapshot_id|actor_id|runtime_identity)"/);
  const mine = listed.items.find((item) => item.responsibility_id === before.parent.responsibility_id);
  expect(mine).toMatchObject({ state: 'active', phase: 'running', recurrence_seconds: 3600, review: null });
  expect(mine!.next_round_at).not.toBeNull();
  const running = page.locator('article[data-phase="running"]');
  await expect(running).toHaveCount(1);
  await expect(running.getByRole('heading', { name: /반복 확인 · 진행 중/ })).toBeVisible();
  await expect(running.getByText('1시간마다 확인합니다.')).toBeVisible();
  await expect(running.getByText(/^다음 확인 ·/)).toBeVisible();

  // 3. 첫 회차: 실제 tick 이 약속으로 회차 1개를 열고 고정 모델이 그 회차 run 을 끝낸다.
  const settled = settleFirstRound(accepted.caseId);
  const [round] = settled.rounds;
  expect(settled.rounds).toHaveLength(1);
  expect(round.child_case_id).not.toBe(accepted.caseId); // 접수한 업무는 회차가 아니다
  expect(round.ordinal).toBe(0); // 기간이 시작한 직후라 가장 최근 slot 은 첫 slot 이다
  expect(settled.round_runs).toEqual([{ case_id: round.child_case_id, kind: 'responsibility_round', status: 'completed' }]);
  expect(settled.round_receipts.map((receipt) => [receipt.action, receipt.terminal])).toEqual([['record_result', false]]);
  expect(settled.parent.version).toBe(2); // 회차를 열면 부모 버전이 1 오른다
  expect(settled.active_promises).toBe(1); // 다음 회차 약속이 이어진다
  expect(settled.origin_case).toEqual({ lifecycle: 'detected', version: 1 });
  const child = await caseDetail(page, round.child_case_id);
  expect(child.operational_result?.body).toContain('[native round]');

  // 4. 상세: 맡길 때 확인한 내용과 최근 확인 기록이 보이고 다시 시작 조작은 없다.
  await page.reload();
  const detailResponse = page.waitForResponse((response) => response.request().method() === 'GET'
    && /\/api\/manager\/responsibilities\/[0-9a-f-]{36}\?/.test(response.url()));
  await running.getByRole('button', { name: '자세히 보기' }).click();
  expect((await detailResponse).ok()).toBeTruthy();
  await expect(running.getByRole('region', { name: '맡길 때 확인한 내용' }))
    .toContainText(`[responsibility ${RUN_TAG}]`);
  const records = running.getByRole('list', { name: '최근 확인 기록' });
  await expect(records.getByText(`${round.business_date} 회차`)).toBeVisible();
  await expect(records.getByRole('link', { name: '업무 보기' }))
    .toHaveAttribute('href', `/cases/${round.child_case_id}?from=work`);
  await expect(page.getByRole('button', { name: /다시 시작|재개/ })).toHaveCount(0);

  // 5. 중지: 확인 단계를 거쳐 확정하면 예정된 확인이 닫히고, 그 카드는 다시 시작할 수 없다.
  const stoppedBefore = await page.locator('article[data-phase="stopped"]').count();
  await running.getByRole('button', { name: '반복 중지하기' }).click();
  const group = running.getByRole('group', { name: '반복 중지 확인' });
  await expect(group).toBeVisible();
  const stopResponse = page.waitForResponse((response) => response.request().method() === 'POST'
    && /\/api\/manager\/responsibilities\/[0-9a-f-]{36}\/stop$/.test(response.url()));
  await group.getByRole('button', { name: '반복 중지 확정' }).click();
  const stopped = await stopResponse;
  expect(stopped.ok(), await stopped.text()).toBeTruthy();
  await expect(page.getByText('반복 책임을 중지했습니다.', { exact: false })).toBeVisible();
  await expect(page.locator('article[data-phase="running"]')).toHaveCount(0);
  await expect(page.locator('article[data-phase="stopped"]')).toHaveCount(stoppedBefore + 1);
  await expect(page.getByRole('button', { name: '반복 중지하기' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: /다시 시작|재개/ })).toHaveCount(0);

  // 6. 저장된 상태: 부모는 중지됐고 활성 반복 약속이 없으며, 이후 tick 도 새 회차나 run 을 열지 않는다.
  const after = adopted(accepted.caseId);
  expect(after.parent).toMatchObject({ state: 'stopped', stop_epoch: 1 });
  expect(after.parent.version).toBe(settled.parent.version + 1);
  expect(after.parent.stopped_at).not.toBeNull();
  expect(after.active_promises).toBe(0);
  runManagerTicks(2);
  const later = adopted(accepted.caseId);
  expect(later.rounds).toEqual(after.rounds);
  expect(later.round_runs).toEqual(after.round_runs);
  expect(later.active_promises).toBe(0);
  await page.reload();
  await expect(page.locator('article[data-phase="running"]')).toHaveCount(0);

  await page.setViewportSize({ width: 320, height: 700 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
});
