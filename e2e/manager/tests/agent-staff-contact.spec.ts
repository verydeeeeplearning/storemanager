import { expect, test, type Page } from '@playwright/test';
import {
  contactMarker, contactMessage, preparedContact, seedStaffContact, setContactClock,
  settleContactPreparation,
} from '../fixtures/staff-contact';
import { acceptNativeWork, requireNativeProfile } from '../fixtures/native-work';
import { RUN_TAG, runManagerTicks } from '../harness';

// PLAN_70 7.4·7.5 + 결정 7 + Phase 7 품질 게이트: 직원 연락 준비 -> 점주가 정확한 내용을 승인 ->
// 한국 시간 22~08시면 보류, 아니면 앱 안 전달 -> 외부 발송 0.
//
// 🔒 이 스위트의 초록은 배선의 증거이지 모델 품질의 증거가 아니다. 연락을 준비하는 모델은
//    `Plan70DemoGateway` 의 고정 응답이고, 문구와 수신자는 표지로 정해진다. 서버가 현재 DB 와
//    대조해 검증하는 부분(결원·수신자 자격·연락 기간·Case 버전·승인 결속)은 실제 코드다.
// 🔒 직원·결원은 접수 전부터 있는 근무 사실로만 만든다(staff_contact.py seed). 접수·Case·run·준비본·
//    승인·발송은 DB 에 직접 쓰지 않는다. 바꾸는 것은 DB 시계 함수 하나뿐이며 afterEach 에서 복원한다.
// ⚠️ 작성과 정적 검증만 했고 브라우저로는 실행하지 않았다(p7g). 통합 담당이 W 에서 실행한다.
test.beforeAll(() => { requireNativeProfile(); });
test.afterEach(() => { setContactClock('restore'); });

async function prepare(page: Page, tag: string) {
  const seed = seedStaffContact();
  const accepted = await acceptNativeWork(page,
    `결원 대체 근무를 직원에게 앱으로 연락해 주세요. ${contactMarker(tag, seed)}`);
  expect(accepted.draft.kind).toBe('check');
  expect(accepted.draft.business_date).toBe(seed.day);
  const due = Date.parse(accepted.draft.due_at!);
  expect(Number.isFinite(due)).toBeTruthy();
  await expect.poll(() => Date.now(), { timeout: 60_000, intervals: [250] }).toBeGreaterThanOrEqual(due);
  return { seed, accepted, prepared: settleContactPreparation(accepted.caseId) };
}

/** 승인함에서 이 연락의 정확한 내용을 읽고 승인한다. 승인 요청이 생길 때까지 발송은 없다. */
async function approveInTheQueue(page: Page, tag: string, recipients: string[]) {
  await page.goto('/notifications/approvals');
  const row = page.locator('tr', { hasText: contactMessage(tag) });
  await expect(row).toHaveCount(1);
  const scope = row.getByRole('region', { name: '연락 승인 범위' });
  await expect(scope.getByText(contactMessage(tag), { exact: true })).toBeVisible();
  await expect(scope).toContainText('2명 · 검토된 직원에게만 연락합니다');
  await expect(scope).toContainText('수신자별 최초 1회 · 미응답 후속 최대 0회');
  await expect(scope).toContainText('한국 시간 22:00부터 08:00 전까지는 발송하지 않고 08:00 이후에 처리합니다');
  await expect(scope.locator('dt:has-text("채널") + dd')).toHaveText('앱');
  await scope.getByText('검토된 수신자와 발신 주체 식별자').click();
  for (const id of recipients) await expect(scope.getByText(id, { exact: true })).toBeVisible();
  const decision = page.waitForResponse((response) => response.request().method() === 'POST'
    && response.url().endsWith('/api/approvals'));
  await row.getByRole('button', { name: /이 연락 범위 승인$/ }).click();
  const decided = await decision;
  expect(decided.ok(), await decided.text()).toBeTruthy();
  await page.reload();
  await expect(page.locator('tr', { hasText: contactMessage(tag) })).toHaveCount(0);
}

function expectNothingSentYet(caseId: string) {
  const state = preparedContact(caseId);
  expect(state.steps.length).toBeGreaterThan(0);
  expect(state.steps.every((step) => step.status === 'pending' && step.attempt_count === 0
    && step.started_at === null)).toBeTruthy();
  expect(state.deliveries).toEqual([]);
  expect(state.receipts).toBe(0);
  return state;
}

function expectInAppOnly(caseId: string, recipients: string[]) {
  const state = preparedContact(caseId);
  expect(state.deliveries_by_channel).toEqual({ app: recipients.length });
  expect(state.deliveries.map((delivery) => delivery.target_ref))
    .toEqual(recipients.map((id) => `staff:${id}`).sort());
  expect(state.receipts).toBe(recipients.length);
  expect(state.steps.map((step) => step.status)).toEqual(recipients.map(() => 'completed'));
  expect(state.non_saga_outbox).toBe(0); // 앱 밖 연락(카카오 등)으로 이어지는 작업이 없다
  return state;
}

test('연락을 준비하면 승인 전에는 아무것도 보내지 않고, 점주가 승인한 정확한 내용만 야간에는 보류했다가 아침에 앱 안으로 한 번만 전달한다', async ({ page }) => {
  test.setTimeout(300_000);
  const tag = `n${RUN_TAG}`;
  const { seed, accepted, prepared } = await prepare(page, tag);

  // 준비: 에이전트가 만든 승인 요청 1건. 문구·수신자·기간이 그대로이고 승인 전에는 근거도 단계도 발송도 없다.
  expect(prepared.preparation.message).toBe(contactMessage(tag));
  expect([...prepared.preparation.recipient_ids].sort()).toEqual([...seed.recipient_ids].sort());
  expect(prepared.preparation.vacancy_id).toBe(seed.vacancy_id);
  // 고정 모델은 요청 시각 기준 36시간을 제안하고, 서버가 기간 시작을 준비 시각으로 정한다.
  const windowMs = Date.parse(prepared.preparation.window_end) - Date.parse(prepared.preparation.window_start);
  expect(windowMs).toBeGreaterThan(35 * 3600_000);
  expect(windowMs).toBeLessThanOrEqual(36 * 3600_000);
  expect(Date.parse(prepared.preparation.window_end)).toBeLessThanOrEqual(Date.parse(seed.shift_start_at));
  expect(prepared.grants).toBe(0);
  expect(prepared.steps).toEqual([]);
  expect(prepared.deliveries).toEqual([]);
  expect(prepared.non_saga_outbox).toBe(0);
  runManagerTicks(2);
  expect(preparedContact(accepted.caseId).deliveries).toEqual([]); // 승인 전 tick 도 보내지 않는다

  // 승인: 승인함에서 정확한 내용을 읽고 승인한다. 승인 기록은 단계 2개를 만들 뿐 발송이 아니다.
  await approveInTheQueue(page, tag, seed.recipient_ids);
  const approved = preparedContact(accepted.caseId);
  expect(approved.approval?.status).toBe('approved');
  expect(approved.grants).toBe(1);
  expect(approved.steps).toHaveLength(seed.recipient_ids.length);

  // 야간: 한국 시간 22~08시에는 tick 이 몇 번 돌아도 보내지 않고, 단계는 그대로 대기한다.
  setContactClock('night', accepted.caseId);
  runManagerTicks(2);
  runManagerTicks(2);
  expectNothingSentYet(accepted.caseId);

  // 아침: 08시 이후 같은 단계가 앱 안으로만, 수신자마다 한 번씩 전달된다. 다시 돌려도 늘지 않는다.
  setContactClock('release', accepted.caseId);
  runManagerTicks(2);
  const delivered = expectInAppOnly(accepted.caseId, seed.recipient_ids);
  runManagerTicks(2);
  expect(preparedContact(accepted.caseId).deliveries).toEqual(delivered.deliveries);
  expect(preparedContact(accepted.caseId).receipts).toBe(seed.recipient_ids.length);
});

test('낮에 승인한 연락은 보류 없이 앱 안으로만 수신자마다 한 번씩 전달한다', async ({ page }) => {
  test.setTimeout(300_000);
  const tag = `d${RUN_TAG}`;
  const { seed, accepted } = await prepare(page, tag);
  await approveInTheQueue(page, tag, seed.recipient_ids);
  expect(preparedContact(accepted.caseId).approval?.status).toBe('approved');

  setContactClock('day', accepted.caseId);
  runManagerTicks(2);
  const delivered = expectInAppOnly(accepted.caseId, seed.recipient_ids);
  expect(delivered.deferrals).toEqual([]); // 보류한 적이 없다
  runManagerTicks(2);
  expect(preparedContact(accepted.caseId).deliveries).toEqual(delivered.deliveries);
});
