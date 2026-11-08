import { expect, test } from '@playwright/test';

import { liveStoreAddress, liveStoreName, probeDatabase, probeStore } from '../harness';

/**
 * 결제가 **활성인 뒤에야 도달하는** 거절 분기 (PLAN_53 Phase 7).
 *
 * ## 왜 별도 파일인가 — 순서가 곧 도달 가능성이다
 *
 * `commit_store` 의 검사 순서는 **결제 → 지도**다:
 *
 *     if billing.state is not ACTIVE:      raise IllegalTransition("payment_required")
 *     if row["map_state"] != CONFIRMED:    raise IllegalTransition("map_not_confirmed")
 *
 * 그래서 미결제 상태에서는 지도를 확정하지 않아도 **언제나 `payment_required`** 가 나온다.
 * `map_not_confirmed` 는 *결제를 마친 사장이 두 번째 매장을 등록할 때* 비로소 도달하는
 * 분기이고, 그 상황은 `02-*` 가 결제를 켠 **뒤**에만 만들 수 있다.
 *
 * 🔒 **그 분기를 "미결제 때 보겠다" 로 두면 영원히 검증되지 않는다** — 앞의 검사가
 *    항상 먼저 걸리므로 뒤의 코드는 *실패하는 게 아니라 실행되지 않는다.* 실제로 이 파일이
 *    없을 때 그 단언을 01 에 뒀다가 틀렸다.
 *
 * ## ⚠️ 결제 활성 상태를 요구한다 — `02-*` 다음이어야 한다
 *
 * 파일명의 `03` 이 그 순서를 만든다. 첫 단언이 그 전제를 직접 확인하므로, 순서가
 * 뒤집히면 조용히 다른 것을 재는 대신 **전제 위반으로 즉시 실패**한다.
 */

const SLOT = 'second';
const STORE = liveStoreName(SLOT);
const ADDRESS = liveStoreAddress(SLOT);

test.describe.configure({ mode: 'serial' });

test('결제를 마친 뒤 새 매장은 지도 미확정으로 거절된다 — map_not_confirmed', async ({
  page,
}) => {
  // 🔒 **전제를 먼저 단언한다.** 결제가 활성이 아니면 아래 단언은 `payment_required` 로
  //    떨어지고, 그건 "이 분기를 검증했다" 가 아니라 "닿지도 못했다" 이다.
  expect(
    probeDatabase().billing,
    '이 파일은 결제 활성을 전제한다 — 02-* 보다 먼저 돌고 있지 않은지 확인하라',
  ).toBe('PAYMENT_ACTIVE');

  await page.goto('/onboarding');
  await page.getByLabel('상호').fill(STORE);
  await page.getByLabel('주소').fill(ADDRESS);
  await page.getByRole('button', { name: '매장 추가' }).click();
  await expect(page.getByRole('link', { name: STORE })).toBeVisible({ timeout: 15_000 });

  const card = page.locator('.reg-row').filter({ hasText: STORE });
  const store = probeStore(STORE);
  expect(store?.map_state).not.toBe('MATCH_CONFIRMED');

  // 결제는 이미 됐으므로 화면이 대는 사유는 지도뿐이다.
  await expect(card.getByRole('button', { name: '등록 확정' })).toBeDisabled();
  await expect(card).toContainText('지도에서 위치를 먼저 확정해 주세요');
  await expect(card).not.toContainText('결제를 등록한 뒤 확정할 수 있습니다');

  /**
   * 🔒 **이제 백엔드의 지도 검사가 처음으로 발화한다.** 여기가 열려 있으면 결제만 마친
   *    계정은 **사용자가 고른 적 없는 좌표로** 매장을 확정할 수 있다 — 점주는 자기 매장이
   *    거기 있다고 믿게 된다(`onboarding_mock` 이 경고하는 바로 그 피해).
   */
  const response = await page.request.post(`/api/onboarding/stores/${store?.id}/commit`);
  expect(response.status(), '지도 미확정인데 확정이 통과했다').toBe(409);
  expect((await response.json()).detail).toBe('map_not_confirmed');
});

test('두 번째 매장을 확정하면 과금 대상 수가 함께 늘어난다', async ({ page }) => {
  const before = probeDatabase().billable_stores ?? 0;

  await page.goto('/onboarding');
  const card = page.locator('.reg-row').filter({ hasText: STORE });
  await card.getByRole('button', { name: '여기가 맞아요' }).first().click();
  await expect.poll(() => probeStore(STORE)?.map_state, { timeout: 15_000 }).toBe(
    'MATCH_CONFIRMED',
  );

  await page.reload();
  await card.getByRole('button', { name: '등록 확정' }).click();
  await expect(card.getByText('등록 완료')).toBeVisible({ timeout: 15_000 });

  /**
   * 🔒 **추가 매장 등록은 구독 변경을 동반한다** (`42` §4 · `commit_store` 의
   *    `_sync_billable_stores`). 갱신하지 않으면 두 번째 매장부터 **무료로 쓰이고**,
   *    그 사실은 청구서에서만 — 그것도 *안 늘어난 채로* — 드러난다. 즉 이 결함은
   *    화면·로그·테스트 어디에도 흔적을 남기지 않는 종류다.
   */
  const after = probeDatabase();
  expect(after.stores.find((store) => store.name === STORE)?.onboarding_state).toBe(
    'STORE_ACTIVE',
  );
  expect(after.billable_stores, '매장이 늘었는데 과금 대상 수가 그대로다').toBeGreaterThan(
    before,
  );
});
