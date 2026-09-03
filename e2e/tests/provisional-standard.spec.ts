/**
 * provisional-standard — **임시 기준이 화면에서 임시라고 말한다** (PLAN_61 P6.6 · R-11).
 *
 * ## 🔴 이 spec 이 막는 것
 *
 * 이 제품은 기준이 0인 매장에서 켜지려고 업종 기본값을 **자동으로 심는다**(P6.9).
 * 그 값은 우리가 지어낸 숫자다. 화면이 그것을 다른 기준과 똑같이 그리면, 점주는 자기가
 * 정한 적 없는 숫자를 자기 매장의 규범으로 갖게 된다 — 그리고 그 사실은 **어디에도
 * 오류로 나타나지 않는다.**
 *
 * ## 🥇 두 번째 단언이 없으면 표시가 장식이 된다
 *
 * 모든 줄에 *"임시"* 가 붙으면 아무도 읽지 않는다. 그래서 확인된 기준에는 **없다**는
 * 것까지 함께 잰다. 표시의 뜻은 성숙도 경계다 — 확인 전은 M1(추정)이라 제품이 그
 * 기준으로 막지 않고, 확인은 그것을 M2 로 올린다.
 *
 * ⚠️ fixture 는 `web/lib/standards-e2e.ts` 가 소유하고 **서빙 전에 실제 파서를 지난다.**
 *    갈래 쿠키를 심어야 나온다(`E2E_MOCK=1` 하나로는 부족하다).
 */
import { measureReadability } from '../fixtures/readable';
import { expect, test } from '../fixtures/seed-state';

const PROVISIONAL = '마감 후 출입문을 잠갔는지 확인하기';
const CONFIRMED = '냉장고 온도 적기';

/*
 * 🔴 **갈래 이름을 아무거나 고르면 화면이 매장 없이 뜬다** (실측 2026-08-31).
 *    처음에 `standards:provisional` 로 심었더니 네 테스트가 전부 *"등록된 매장이
 *    없습니다"* 에서 멈췄다 — `e2eOnboardingStatus` 는 `onboarding:` · `error:` 로
 *    시작하는 갈래에만 매장 목록을 준다. 이 화면은 `E0` 스위처가 고른 매장을 받아야
 *    조회하므로 매장이 없으면 카드가 아예 안 그려진다.
 * ⚠️ 증상이 원인을 안 닮는다 — 실패는 `[data-standard-card]` 0건으로 나오고, 그것은
 *    *"카드 로직이 틀렸다"* 처럼 읽힌다.
 */
test.beforeEach(async ({ seedTo }) => {
  await seedTo('onboarding:active');
});

test('업종 기본값에서 온 기준은 임시라고 표시된다', async ({ page }) => {
  await page.goto('/standards');

  const row = page.locator('[data-standard-item="close_lock"]');
  await expect(row).toBeVisible();
  await expect(row).toContainText(PROVISIONAL);
  await expect(row).toContainText('임시');
  // 🔒 어디서 왔는지도 말한다 — "임시" 만으로는 무엇을 고쳐야 하는지 알 수 없다.
  await expect(row).toContainText('업종 기본값');
});

test('사람이 확인한 기준에는 그 표시가 없다', async ({ page }) => {
  await page.goto('/standards');

  const row = page.locator('[data-standard-item="fridge_temp"]');
  await expect(row).toContainText(CONFIRMED);
  // 🥇 이 단언이 표시를 장식에서 신호로 만든다.
  await expect(row).not.toContainText('임시');
  // 🔒 그리고 되돌릴 자리가 함께 있다 — 철회가 없으면 ✓ 는 되돌릴 수 없는 결정이다.
  await expect(row.getByRole('button', { name: '되돌리기' })).toBeVisible();
});

test('카드는 한 번에 한 문장만 묻고, 관측을 먼저 보여 준다', async ({ page }) => {
  await page.goto('/standards');

  const card = page.locator('[data-standard-card]');
  await expect(card).toHaveCount(1);
  // 🔴 빈 폼("기준을 입력하세요")과의 차이가 이 문장이다.
  await expect(card).toContainText('지난 30일 동안 24번을 봤습니다');
  await expect(card).toContainText('12분 일찍');
  // 🔒 `exact` 가 필요하다 — `우리 매장과 안 맞아요` 가 `맞아요` 를 **포함**해서
  //    느슨한 이름은 두 버튼을 함께 잡는다(strict mode 위반, 실측).
  for (const name of ['맞아요', '우리 매장과 안 맞아요', '나중에']) {
    await expect(card.getByRole('button', { name, exact: true })).toBeVisible();
  }
});

test('🔒 "나중에" 는 서버에 아무것도 남기지 않고 카드만 접는다', async ({ page }) => {
  await page.goto('/standards');
  const failed: string[] = [];
  page.on('request', (request) => {
    if (request.method() === 'POST' && request.url().includes('/api/standards/')) {
      failed.push(request.url());
    }
  });

  await page.getByRole('button', { name: '나중에' }).click();

  await expect(page.locator('[data-standard-card]')).toHaveCount(0);
  await expect(page.getByText('지금 확인할 기준이 없습니다')).toBeVisible();
  // 🔴 한 번 넘긴 것이 "우리 매장과 안 맞는다" 로 기록되면, 점주는 자기가 하지 않은
  //    판단을 자기가 한 것으로 갖게 된다.
  expect(failed, '"나중에" 가 서버로 결정을 보냈다').toEqual([]);
});

test('🔒 자료가 찬 상태에서도 글자가 배경 위에서 읽힌다', async ({ page }) => {
  /*
   * 🔴 `readable-surfaces` 는 이 화면을 **시드 없이** 연다 — 그러면 매장이 없어
   *    "등록된 매장이 없습니다" 껍데기만 재고, 배지(`state-badge--wait`)와 카드는
   *    한 번도 측정되지 않는다. 목록에 이름이 있다는 것과 그 내용을 쟀다는 것은
   *    다른 사실이다([[existence-check-is-not-correctness]]).
   */
  await page.goto('/standards');
  await expect(page.locator('[data-standard-card]')).toHaveCount(1);

  const { checked, unreadable } = await measureReadability(page);

  expect(checked, '검사할 글자를 못 찾았다 — 렌더가 비었다면 "위반 없음" 은 공허하다').toBeGreaterThan(5);
  expect(
    unreadable,
    unreadable
      .map((row) => `${row.selector} "${row.text}" ${row.color} on ${row.background} = ${row.ratio}:1`)
      .join(' | '),
  ).toEqual([]);
});

test('운영 화면에서 이 화면으로 들어가는 문이 있다', async ({ page }) => {
  // 🔴 문이 없으면 주소를 직접 쳐야만 열리고, 그 부재는 오류를 내지 않는다(A8).
  await page.goto('/ops');

  const door = page.getByRole('link', { name: '기준 확인하기' });
  await expect(door).toBeVisible();
  await expect(door).toHaveAttribute('href', '/standards');
});
