import { expect, test } from '../fixtures/seed-state';

/**
 * `C7a` 업장 Item 상세 (`docs/specs/SPEC_화면_배선.md` §7.9 · 스토리보드 `C7a`).
 *
 * 🔴 **보드가 말하지 못하던 것**: 등록 보드는 `onboardingState` 를 `=== 'STORE_ACTIVE'`
 *    로만 봐서 **`STORE_FAILED_RETRYABLE`·`REVIEW_REQUIRED` 인 매장이 자기 지도 상태로**
 *    표시됐다. 확정에 실패한 매장이 "위치 확정"으로 보이고, 점주는 왜 막혔는지 모른다.
 *    오류가 아니라 누락이라 어떤 테스트도 잡지 못했다.
 */

const STORE = '11111111-1111-4111-8111-111111111111';

test('보드 카드에서 상세로 갈 수 있다 [C7a]', async ({ page, seedTo }) => {
  // 설계 지적: "지금 보드 카드는 클릭해도 갈 곳이 없다".
  await seedTo('onboarding:trial');
  await page.goto('/onboarding');

  await page.getByRole('link', { name: '성수점' }).click();
  await expect(page).toHaveURL(new RegExp(`/onboarding/stores/${STORE}`));
});

test('🔒 확정 실패가 화면에 나타난다 — 지도 상태로 위장되지 않는다 [C7a]', async ({
  page,
  seedTo,
}) => {
  await seedTo('onboarding:failed-retryable');
  await page.goto(`/onboarding/stores/${STORE}`);

  const detail = page.locator('.store-detail');
  await expect(detail).toContainText('확정 실패');
  // 🔒 두 축이 함께 보여야 한다 — 위치는 확정됐는데 등록은 실패한 상태다.
  await expect(detail).toContainText('위치 확정');
});

test('🔒 실패했을 때 처음부터 다시 등록하라고 하지 않는다 [C7a]', async ({ page, seedTo }) => {
  // 다시 등록하면 같은 매장이 둘이 되고, 과금이 매장 단위라 그게 곧 이중 청구다.
  await seedTo('onboarding:failed-retryable');
  await page.goto(`/onboarding/stores/${STORE}`);

  await expect(page.locator('.store-detail')).toContainText('다시 확정');
  await expect(page.getByRole('button', { name: '등록 다시 확정' })).toBeEnabled();
});

test('잠금 사유를 해제 조건으로 말한다 [C7a]', async ({ page, seedTo }) => {
  // 결제 전 · 위치 미확정 상태.
  await seedTo('onboarding:trial');
  await page.goto(`/onboarding/stores/${STORE}`);

  const blockers = page.locator('.store-detail-blockers');
  await expect(blockers).toContainText('지도에서 위치를 확정');
  await expect(blockers).toContainText('결제 수단을 등록');
  await expect(page.getByRole('button', { name: '등록 확정' })).toBeDisabled();
});

test('🔒 후보가 왜 떴는지 말한다 [C7a]', async ({ page, seedTo }) => {
  // 확정은 사용자 액션이다(ADR-05). 판단 근거 없이 고르라고 하면 안 되는데, 이 값은
  // 파서·DTO 가 줄곧 실어 나르면서도 **어느 화면도 보여 주지 않고** 있었다.
  await seedTo('onboarding:trial');
  await page.goto(`/onboarding/stores/${STORE}`);

  await expect(page.locator('.reg-candidates')).toContainText('근거: 주소로 자동 검색');
});

test('🔒 없는 이력을 지어내지 않는다 [C7a]', async ({ page, seedTo }) => {
  // 백엔드 `StoreDTO` 에 시각 필드가 하나도 없다. 빈 목록으로 두면 "아무 일도 없었다"로
  // 읽히므로, 없다는 사실을 말한다.
  await seedTo('onboarding:trial');
  await page.goto(`/onboarding/stores/${STORE}`);

  await expect(page.locator('.store-detail')).toContainText('단계별 시각 기록은 아직 제공하지 않습니다');
});

test('🔒 [D10] 이 지운 개념을 되살리지 않는다 [C7a]', async ({ page, seedTo }) => {
  // 스토리보드는 명의자·사업자등록번호·`claim_type`·동의 재발송을 그렸다.
  await seedTo('onboarding:trial');
  await page.goto(`/onboarding/stores/${STORE}`);

  const detail = page.locator('.store-detail');
  await expect(detail).not.toContainText(/명의/);
  await expect(detail).not.toContainText(/사업자등록번호/);
  await expect(detail).not.toContainText(/재발송/);
});

test('없는 매장은 빈 화면이 아니라 404 다 [C7a]', async ({ page, seedTo }) => {
  await seedTo('onboarding:trial');
  await page.goto('/onboarding/stores/99999999-9999-4999-8999-999999999999');

  await expect(page.locator('.deep-state')).toContainText('찾는 자료가 없습니다');
});
