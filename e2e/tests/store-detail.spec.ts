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

  // 결제 단계 링크 이름('결제 등록, 성수점')에도 매장 이름이 들어가므로 정확히 같은 이름만 찾는다.
  await page.getByRole('link', { name: '성수점', exact: true }).click();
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

  // 조건 이름과 상태어는 첫 안내·등록 진행과 같다. 남은 조건마다 채우러 가는 링크가 있다.
  const blockers = page.locator('.store-detail-blockers');
  await expect(blockers).toContainText('위치 확정');
  await expect(blockers).toContainText('결제 등록');
  await expect(blockers.getByRole('link', { name: '위치 고르기' })).toBeVisible();
  await expect(blockers.getByRole('link', { name: '결제 등록하기' })).toBeVisible();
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

test('🔒 위치를 확정한 매장에는 다시 고르는 조작을 그리지 않고, 다음 할 일로 잇는다 [C7a]', async ({
  page,
  seedTo,
}) => {
  // 지도 상태표에 확정 뒤로 가는 전이가 없어 서버가 409 로 거절한다(webapp-upgrade R41).
  await seedTo('onboarding:failed-retryable');
  await page.goto(`/onboarding/stores/${STORE}`);

  const map = page.locator('.store-detail-map');
  await expect(map).toContainText('여기로 확정했습니다');
  await expect(page.getByRole('button', { name: /여기가 맞아요|위치 다시 고르기/ })).toHaveCount(0);
  await expect(page.getByLabel('지도에서 직접 찾기')).toHaveCount(0);
  // 결제가 활성인 갈래다 — 다음 할 일은 등록 확정이다.
  await expect(map.getByRole('link', { name: '등록 확정으로 이동' })).toHaveAttribute(
    'href',
    '#store-detail-blockers-title',
  );
  // 지금 할 일(등록 확정)이 지도 위치보다 앞에 있다(F7).
  const order = await page.evaluate(() => {
    const blockers = document.querySelector('.store-detail-blockers');
    const mapSection = document.querySelector('.store-detail-map');
    return blockers && mapSection ? blockers.compareDocumentPosition(mapSection) & Node.DOCUMENT_POSITION_FOLLOWING : 0;
  });
  expect(order).toBeTruthy();
});

test('위치를 아직 고르지 않았으면 후보가 먼저고 후보 버튼은 모두 같은 무게다 [C7a]', async ({ page, seedTo }) => {
  await seedTo('onboarding:trial');
  await page.goto(`/onboarding/stores/${STORE}`);

  // 🔒 첫 후보만 주요 버튼이면 근거 없이 추천처럼 읽힌다 — 확정은 되돌릴 수 없다(webapp-upgrade F12).
  const buttons = page.locator('.store-detail-map').getByRole('button', { name: /여기가 맞아요/ });
  await expect(buttons.first()).toBeVisible();
  for (const button of await buttons.all()) await expect(button).not.toHaveClass(/reg-cta/);
  // 후보와 견줄 수 있게 입력한 주소를 후보 위에 다시 보인다.
  await expect(page.locator('.store-detail-map').getByText(/^입력한 주소:/)).toBeVisible();
  const order = await page.evaluate(() => {
    const blockers = document.querySelector('.store-detail-blockers');
    const mapSection = document.querySelector('.store-detail-map');
    return blockers && mapSection ? mapSection.compareDocumentPosition(blockers) & Node.DOCUMENT_POSITION_FOLLOWING : 0;
  });
  expect(order).toBeTruthy();
});
