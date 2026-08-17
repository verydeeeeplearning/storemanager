import { expect, test } from '../fixtures/seed-state';

/**
 * `G2` 오류·예외 바운더리 (`docs/specs/SPEC_화면_배선.md` §7.6 · 스토리보드 `G2`).
 *
 * 🔴 **무엇이 있었나**: `DeepSurfaceState` 는 기능 5+ 여섯 화면이 공유하는데 **어떤
 *    테스트에서도 렌더된 적이 없었다.** 그 사이 401·403·404·409·422·5xx 가 전부 하나로
 *    접혀 *"잠시 후 다시 시도해 주세요"* 로 그려지고 있었다 — 403 은 다시 시도해도
 *    영원히 안 되고, 401 에 필요한 것은 재로그인이다.
 *
 * 설계 원문(`G2` states): *"어떤 오류 화면도 사용자를 막다른 곳에 두지 않는다 — 항상
 * 홈·문의 경로를 제공"*.
 */

const RETRY_COPY = /다시 시도|잠시 후/;

test('🔒 403 은 재시도를 권하지 않는다 — 그 재시도는 영원히 성공하지 않는다 [G2]', async ({
  page,
  seedTo,
}) => {
  await seedTo('error:denied');
  await page.goto('/store/margin');

  const state = page.locator('.deep-state');
  await expect(state).toBeVisible();
  await expect(state).toContainText('이 기능을 사용할 수 없습니다');
  // 🔒 이 단언이 결함의 정본이다. 고치기 전에는 여기에 "잠시 후 다시 시도해 주세요" 가 있었다.
  await expect(state).not.toContainText(RETRY_COPY);
});

test('🔒 403 은 잠긴 이유를 말하는 화면으로 안내한다 [G2]', async ({ page, seedTo }) => {
  await seedTo('error:denied');
  await page.goto('/store/margin');

  await expect(page.locator('.deep-state').getByRole('link', { name: '잠긴 이유 확인하기' })).toHaveAttribute(
    'href',
    '/store',
  );
});

test('🔒 401 은 재시도가 아니라 재로그인이다 [G2]', async ({ page, seedTo }) => {
  await seedTo('error:signed-out');
  await page.goto('/store/margin');

  const state = page.locator('.deep-state');
  await expect(state).toContainText('로그인이 필요합니다');
  await expect(state).not.toContainText(RETRY_COPY);
  await expect(state.getByRole('link', { name: '로그인 화면으로' })).toHaveAttribute(
    'href',
    '/login',
  );
});

test('게이트는 장애와 다르게 그려진다 — 준비 중이지 고장이 아니다 [G2]', async ({
  page,
  seedTo,
}) => {
  await seedTo('error:gated');
  await page.goto('/store/margin');

  const state = page.locator('.deep-state.deep-state--gated');
  await expect(state).toBeVisible();
  await expect(state).not.toContainText(RETRY_COPY);
});

test('🔒 게이트 신호 없는 503 은 게이트로 위장하지 않는다 [G2]', async ({ page, seedTo }) => {
  // 진짜 장애를 "준비 중"으로 그리면 점주는 오지 않을 개통을 기다린다.
  await seedTo('error:transient');
  await page.goto('/store/margin');

  await expect(page.locator('.deep-state.deep-state--transient')).toBeVisible();
  await expect(page.locator('.deep-state.deep-state--gated')).toHaveCount(0);
  // 일시 장애에서만 재시도를 권한다.
  await expect(page.locator('.deep-state')).toContainText('잠시 후 다시 시도');
});

test('🔒 어떤 실패도 막다른 곳에 두지 않는다 [G2]', async ({ page, seedTo }) => {
  for (const branch of ['error:denied', 'error:signed-out', 'error:gated', 'error:transient']) {
    await seedTo(branch);
    await page.goto('/store/margin');
    const links = page.locator('.deep-state .deep-state-action');
    expect(await links.count(), `${branch} 에 갈 곳이 없다`).toBeGreaterThan(0);
  }
});

test('없는 주소는 404 화면으로 착지하고 홈 경로를 준다 [G2]', async ({ page }) => {
  await page.goto('/이런-경로는-없다');

  const state = page.locator('.deep-state');
  await expect(state).toContainText('찾는 자료가 없습니다');
  // 🔒 없는 주소는 다시 눌러도 없다.
  await expect(state).not.toContainText(RETRY_COPY);
  // 🔒 `/today` 가 아니라 `/` 다 — 역할 분기는 루트가 한다(`B0`). 직원이 점주 셸에
  //    떨어지면 자기 권한으로 열 수 없는 화면을 보게 된다.
  await expect(state.getByRole('link', { name: '홈으로 가기' })).toHaveAttribute('href', '/');
});

test('🔒 [D10]·웹 전환으로 소멸한 개념을 오류 문구로 되살리지 않는다 [G2]', async ({
  page,
  seedTo,
}) => {
  // 스토리보드(08-14)는 "명의자가 권한을 철회한 경우"·"최근에 본 내용은 계속 볼 수
  // 있어요"(오프라인 캐시)를 그렸는데 D10 과 웹 전환이 둘 다 지웠다. 잘못된 문구는
  // **렌더에 성공**하므로 렌더 검사가 잡지 못한다 — 문구 자체를 센서로 둔다.
  await seedTo('error:denied');
  await page.goto('/store/margin');

  const state = page.locator('.deep-state');
  await expect(state).not.toContainText(/명의자/);
  await expect(state).not.toContainText(/오프라인/);
  await expect(state).not.toContainText(/마지막 동기화/);
});
