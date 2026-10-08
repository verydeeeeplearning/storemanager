/**
 * promotions — **판정 정확도를 재고 자율도를 조절하는 표면이 있다** (PLAN_61 P8.3/8.4 · Exit `S7`).
 *
 * ## 🔴 이 spec 이 막는 것
 *
 * 대시보드가 **승급 대기 N** 을 두 곳에서 보여 주는데(그 숫자는 백엔드가 실제로 센다 —
 * `api/dashboard.py` 의 `promotion_proposals` 질의) 목록도 결정 표면도 **0건**이었다.
 * 점주는 *"N 건이 당신을 기다립니다"* 를 읽고 아무 데도 갈 수 없었다.
 *
 * ⚠️ 계획서 8.3 은 그 숫자를 *"fixture 안의 상수라 아무것도 뜻하지 않는다"* 라고 적었는데
 *    **그 진단은 절반만 맞았다**(실측): 상수는 `E2E_MOCK` 분기에만 있고 운영 경로에서는
 *    진짜 숫자다. 진짜 결함은 *"가짜 숫자"* 가 아니라 **갈 곳이 없는 진짜 숫자**였다.
 *
 * ## 🥇 두 번째 단언이 이 화면을 쓸모 있게 만든다
 *
 * 승급을 *"승인"* 으로만 그리면 점주는 무엇을 승인하는지 모른다. 그래서 **레벨 숫자가
 * 새어 나오지 않는지**와 **지금은 선택이 기록만 된다고 말하는지**를 함께 잰다.
 *
 * ⚠️ 2026-10-08 (PLAN_70 D-42): 이 자리는 예전에 *"되돌릴 수 있다고 말하는지"* 를 쟀다.
 *    승인이 쓰는 `autonomy_state` 를 읽는 코드가 없어서 승인은 판단에 닿지 않는다 — 켜지는
 *    것이 없는데 *"켠 뒤에도 되돌릴 수 있다"* 고 말하면 위임이 시작된 줄 알게 된다.
 */
import { expect, test } from '../fixtures/seed-state';

const PENDING = 'aaaaaaaa-1111-4111-8111-111111111111';
const DECIDED = 'aaaaaaaa-2222-4222-8222-222222222222';

/*
 * 🔒 갈래를 심어야 fixture 가 나온다 — `E2E_MOCK=1` 하나로는 부족하다
 *    ([[one-switch-two-concerns]]). 이 화면은 매장을 안 읽지만(자율도는 테넌트 단위다)
 *    갈래 자체는 필요하다.
 */
test.beforeEach(async ({ seedTo }) => {
  await seedTo('onboarding:active');
});

test('기다리는 승급이 무엇을 바꾸는지 한 문장으로 말한다', async ({ page }) => {
  await page.goto('/promotions');

  const row = page.locator(`[data-promotion="${PENDING}"]`);
  await expect(row).toBeVisible();
  await expect(row).toContainText('점검');
  // 🔒 `L2 → L3` 가 아니라 **무엇을 고르는가**를 말한다. 일이 벌어졌다고("맡깁니다") 말하지 않는다.
  await expect(row).toContainText('맡기는 쪽을 고릅니다');
  await expect(row).toContainText('확신이 낮을 때');
  await expect(row).not.toContainText('맡깁니다');
});

test('🥇 레벨 숫자가 화면에 새어 나오지 않는다', async ({ page }) => {
  await page.goto('/promotions');

  const row = page.locator(`[data-promotion="${PENDING}"]`);
  await expect(row).toBeVisible();
  // `L0`~`L4` 는 우리 어휘다. 점주에게는 아무 뜻도 없고, 보이면 이 화면은
  // *"개발자용 화면"* 으로 읽혀 아무도 안 누른다.
  await expect(row).not.toContainText(/L[0-4]/);
});

test('🔴 지금은 선택이 기록만 된다고 먼저 말한다', async ({ page }) => {
  await page.goto('/promotions');

  // 승인이 쓰는 `autonomy_state` 를 읽는 코드가 없어서 맡기기로 해도 판단하는 범위는 바뀌지 않는다.
  // 정하기 전에(기다리는 행)와 정한 뒤에(지금까지 정한 것) 모두 그 사실이 보여야 한다.
  const row = page.locator(`[data-promotion="${PENDING}"]`);
  await expect(row).toContainText('기록만 됩니다');
  await expect(row).toContainText('바뀌지 않습니다');
  await expect(row).not.toContainText('되돌릴 수 있습니다');
  await expect(page.locator('section:has([data-promotion-decided])')).toContainText('기록만 됩니다');
});

test('이미 정한 것은 기다리는 목록에 다시 나오지 않는다', async ({ page }) => {
  await page.goto('/promotions');

  // 🔴 섞으면 점주가 이미 정한 것을 다시 정하려 하고, 백엔드가 그것을 거부하므로
  //    *"버튼이 안 먹는다"* 로 보인다 — 원인과 안 닮는 증상이다.
  await expect(page.locator(`[data-promotion="${DECIDED}"]`)).toHaveCount(0);
  await expect(page.locator(`[data-promotion-decided="${DECIDED}"]`)).toContainText('지원사업');
});

test('두 버튼이 서로 다른 것을 말한다', async ({ page }) => {
  await page.goto('/promotions');

  const row = page.locator(`[data-promotion="${PENDING}"]`);
  // ⚠️ `exact` — *"계속 확인할게요"* 안에 *"확인"* 이 들어 있어 느슨한 이름은 둘을 잡는다
  //    (P6.13 에서 `맞아요` 가 `우리 매장과 안 맞아요` 의 부분 문자열이라 겪은 것과 같다).
  await expect(row.getByRole('button', { name: '맡길게요', exact: true })).toBeVisible();
  await expect(row.getByRole('button', { name: '계속 확인할게요', exact: true })).toBeVisible();
});

test('운영 메뉴에서 이 화면으로 갈 수 있다', async ({ page }) => {
  // 🔴 링크가 없으면 주소를 직접 쳐야만 열린다. 이 레포는 그 상태를 이미 겪었다
  //    (A8: 백엔드·BFF·화면이 다 있는데 도달 불가였던 화면 6장).
  await page.goto('/ops');

  await expect(page.getByRole('link', { name: '에이전트에게 맡기기' })).toBeVisible();
});
