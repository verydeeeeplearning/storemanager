import { expect, test } from '../fixtures/seed-state';

test('직원 동의 → 오늘 할 일 → 출근 기록', async ({ page, seedTo }) => {
  await seedTo('staff-ready');
  await page.goto('/consent');
  await expect(page.getByRole('heading', { name: '빠른 동의' })).toBeVisible();
  await page.getByRole('button', { name: /위치 동의함/ }).click();
  await expect(page.getByRole('status')).toContainText('위치 동의가 철회되었습니다.');
  await page.getByRole('button', { name: /위치 동의 안 함/ }).click();
  await expect(page.getByRole('status')).toContainText('위치 동의가 저장되었습니다.');

  await page.goto('/staff');
  const clockIn = page.getByRole('button', { name: '출근 찍기 요청' });
  await expect(clockIn).toBeDisabled();
  await page.getByRole('checkbox', { name: '민감 기능 동의 완료' }).check();
  await clockIn.click();
  await expect(page.getByRole('status')).toContainText('출근 찍기');
  await page.getByRole('button', { name: '미시작 요청' }).first().click();
  await expect(page.getByRole('button', { name: '요청됨' })).toBeVisible();
});

test('모바일에서도 이 화면을 떠날 길이 남는다', async ({ page, seedTo }) => {
  /**
   * 🔴 **예전에는 구 셸(`AppNav`)의 `전체 메뉴` modal 을 열었다.** PLAN_60 P6.2 가
   *    `[surface]` 22장을 제품 셸(`AppShell`)로 옮기면서 이동 경로가 **항상 보이는
   *    레일**로 바뀌었다 — 모달이 아니다. `AppShell` 이 그 이유를 적어 두었다:
   *    *"PoS 에는 하드웨어 뒤로가기가 없어서, 홈으로 가는 길이 화면에서 사라지면
   *    사용자가 갇힌다."*
   *
   * 🔒 재는 것은 **모달의 유무가 아니라 갇히지 않는가**다. 좁은 폭에서 레일이 화면 밖으로
   *    나가면 라벨이 보여도 누를 수 없으므로 위치까지 확인한다(`shell-narrow` 와 같은 규칙).
   */
  await seedTo('staff-ready');
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/staff');

  const rail = page.locator('.pos-rail');
  await expect(rail).toBeVisible();
  const box = await rail.boundingBox();
  expect(box, '레일이 렌더되지 않았다').not.toBeNull();
  expect(box!.x, '레일이 화면 왼쪽 밖으로 나갔다').toBeGreaterThanOrEqual(0);

  // 라벨은 좁은 폭에서 CSS 로 숨지만 접근성 이름은 DOM 에 남는다 — 그래서 이름으로 잡는다.
  // ⚠️ `exact` 가 필요하다. 같은 화면에 되돌아가기 링크(`← 오늘`)도 있어서 부분일치면
  //    둘이 잡히고, 그 실패는 **"안 보인다"** 로 보고돼 원인을 안 닮는다(실측).
  const home = page.getByRole('link', { name: '오늘', exact: true });
  await expect(home).toBeVisible();
  await expect(home).toHaveAttribute('href', '/today');

  /**
   * ⚠️ **누르지 않는다.** 좁은 폭에서 레일은 화면 아래 고정 탭바가 되고(`inset: auto 0 0 0`),
   *    Next dev 의 표시기(`<nextjs-portal>`)가 정확히 그 왼쪽 첫 탭 위에 앉는다. 클릭은
   *    30초를 기다리다 *"가려져 있다"* 로 죽는데 **그것은 dev 전용 산출물**이라 제품에는
   *    없다 — 그 실패를 고치려고 제품을 바꾸면 없는 결함을 좇는 것이 된다.
   *    이동 자체는 `keyboard-shell` 이 넓은 폭에서 실제로 눌러 확인한다.
   */
});
