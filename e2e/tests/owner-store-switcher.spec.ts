import { expect, test } from '../fixtures/seed-state';

/**
 * 매장 스위처 `E0` (`docs/specs/SPEC_화면_배선.md` §7.5 · 스토리보드 `E0`).
 *
 * 🔴 **무엇이 있었나**: 점주 화면 5곳이 전부 `status.stores[0]` 로 첫 매장을 하드코딩해
 *    다점포 점주가 **2호점을 영원히 볼 수 없었다.** 화면은 정상으로 보이고 오류도 없다 —
 *    그냥 늘 같은 매장이다. 유닛·타입체크로는 드러나지 않는다.
 */

/**
 * 🔴 **트리거를 이름으로 못박는 이유** (PLAN_59 Phase 2 실측).
 *
 *    목록 항목이 `role="option"` 이던 때는 `getByRole('button', { name: /연남점/ })` 가
 *    **트리거만** 집었다. 역할을 내려 항목도 버튼이 되자 그 표현이 두 곳을 뜻하게 됐고,
 *    전환 요청이 **날아가는 동안**(트리거=성수점, 열린 항목=연남점) 일치가 정확히 하나라
 *    `toBeVisible()` 이 **즉시 통과**했다. 테스트는 POST 가 끝나기 전에 다음 화면으로
 *    넘어갔고, 쿠키가 아직 없는 채로 연 첫 화면이 1호점으로 보였다 — **제품이 아니라
 *    선택자가 만든 실패**다(실측: 뒤이어 연 화면 4곳은 전부 2호점이었다).
 *
 * 🔒 그래서 "지금 매장" 은 트리거로, "고를 수 있는 매장" 은 목록으로 각각 이름 붙인다.
 *
 * ⚠️ 역할을 왜 내렸나: 스위처가 `role="listbox"` + `role="option"` 을 선언해 놓고 화살표·
 *    Home·End 를 **하나도 구현하지 않았다**(리뷰 D-03). 역할을 두고 조작을 채우는 길도
 *    있었지만, 실제 동작(펼침 버튼 + 버튼 목록)에 역할을 맞추는 쪽을 골랐다. 그래서 이
 *    spec 이 지키는 것은 **역할 이름이 아니라 사실**이다 — 목록에 그 매장이 있고, 누르면
 *    전환되고, 잠긴 이유가 함께 보인다.
 */
function storeTrigger(page: import('@playwright/test').Page, name: string) {
  return page.locator('.pos-storepick-current').filter({ hasText: new RegExp(name) });
}

function storeOption(page: import('@playwright/test').Page, name: string) {
  return page.locator('.pos-storepick-list').getByRole('button', { name: new RegExp(name) });
}

/**
 * 🔴 **스위처는 이제 레일이 아니라 헤더에 있다** (PLAN_59 Phase 2 · 리뷰 C-02 P0).
 *    아래 `[D10]` 검사가 종전에 레일로 범위를 잡고 있었는데, 스위처가 옮겨 간 뒤에도
 *    **실패하지 않았다** — 없는 곳에서 없는 문구를 찾으니 공허하게 통과한 것이다
 *    (`refactor-blinds-the-sensor`). 범위를 스위처 자신으로 옮긴다.
 */
const SWITCHER = '.pos-storepick';

test('스위처가 지금 매장과 상태 배지를 함께 보여준다 [E0]', async ({ page, seedTo }) => {
  await seedTo('onboarding:multi-store');
  await page.goto('/today');

  const picker = storeTrigger(page, '성수점');
  await expect(picker).toBeVisible();
  await expect(picker.getByText('사용 중')).toBeVisible();
});

test('🔒 다른 매장으로 전환하면 화면이 그 매장으로 바뀐다 [E0]', async ({ page, seedTo }) => {
  await seedTo('onboarding:multi-store');
  await page.goto('/today');

  await storeTrigger(page, '성수점').click();
  await storeOption(page, '연남점').click();

  // 🔒 셸이 다시 그려져야 한다 — 클라이언트 상태만 바꾸면 헤더만 바뀌고 본문은 이전
  //    매장 데이터로 남는다. 스위처 라벨이 바뀌었다는 것이 서버 재렌더의 증거다.
  await expect(storeTrigger(page, '연남점')).toBeVisible();
  await expect(storeTrigger(page, '성수점')).toHaveCount(0);
});

test('🔒 전환이 새로고침 뒤에도 남는다 [E0]', async ({ page, seedTo }) => {
  // 설계: "로컬: 마지막 선택 매장 persist". 화면 상태로만 들면 점주 화면 전부가
  // `storeId` 로 조회하므로 새로고침마다 1호점으로 되돌아간다.
  await seedTo('onboarding:multi-store');
  await page.goto('/today');
  await storeTrigger(page, '성수점').click();
  await storeOption(page, '연남점').click();
  await expect(storeTrigger(page, '연남점')).toBeVisible();

  await page.goto('/ops');
  await expect(storeTrigger(page, '연남점')).toBeVisible();
});

test('🔒 잠긴 매장을 숨기지 않고 왜 잠겼는지 말한다 [E0]', async ({ page, seedTo }) => {
  // 설계 원문: "미등록·진행 중 업장도 목록에 남긴다 — 숨기면 사용자가 진행 상황을 잃는다".
  await seedTo('onboarding:multi-store');
  await page.goto('/today');
  await storeTrigger(page, '성수점').click();

  const locked = storeOption(page, '연남점');
  await expect(locked).toBeVisible();
  await expect(locked.getByText('등록 진행 중')).toBeVisible();
  await expect(locked.getByText(/지도/)).toBeVisible();
});

test('🔒 소멸한 개념을 되살리지 않는다 [E0 · D10]', async ({ page, seedTo }) => {
  // 스토리보드(08-14)는 `CONSENT_PENDING 명의자 동의 대기`·`등록 충돌` 카드를 그렸는데
  // D10(08-16)이 둘 다 지웠다. 그대로 옮기면 폐기한 흐름이 문구로 되살아난다.
  await seedTo('onboarding:multi-store');
  await page.goto('/today');
  await storeTrigger(page, '성수점').click();

  const switcher = page.locator(SWITCHER);
  // 🔒 양성 대조 — 스위처를 못 찾으면 아래 두 단언은 둘 다 공허하게 0건이다.
  await expect(switcher, '스위처를 못 찾았다 — 아래 [D10] 단언이 공허해진다').toHaveCount(1);
  await expect(switcher.getByText(/명의자/)).toHaveCount(0);
  await expect(switcher.getByText(/등록 충돌/)).toHaveCount(0);
});

test('매장이 하나뿐이면 그 이름만 보여준다 [E0]', async ({ page, seedTo }) => {
  await seedTo('onboarding:active');
  await page.goto('/today');

  await expect(storeTrigger(page, '성수점')).toBeVisible();
});

for (const width of [320, 1440]) {
  test(`🔒 ${width}px 에서 상호 앞부분은 조각으로 남지 않고, 지점 이름은 늘 보인다 [E0 · break-ui]`, async ({ page, seedTo }) => {
    // 앞부분이 남은 폭 2px 을 받아 '빵굽는언니 성수점'이 'ı 성수점'으로 보였다.
    await page.setViewportSize({ width, height: 844 });
    await seedTo('onboarding:worst-many');
    await page.goto('/onboarding');
    const names = await page.locator('.pos-storepick-current .pos-storepick-name--split').evaluateAll((elements) =>
      elements
        .filter((element) => element.checkVisibility())
        .map((element) => {
          const box = element.getBoundingClientRect();
          const head = element.querySelector('.pos-storepick-name-head')!.getBoundingClientRect();
          const tail = element.querySelector('.pos-storepick-name-tail')!.getBoundingClientRect();
          const headShown = head.top < box.bottom - 1 ? head.width : 0;
          return { headShown, tailShown: tail.top < box.bottom - 1 ? tail.width : 0, label: element.closest('button')!.textContent };
        }),
    );
    expect(names.length, '매장 선택 버튼을 못 찾았다').toBeGreaterThan(0);
    for (const name of names) {
      expect(name.headShown === 0 || name.headShown >= 20, `앞부분 조각 ${name.headShown}px`).toBe(true);
      expect(name.tailShown).toBeGreaterThan(0);
      // 숨긴 앞부분도 접근성 이름에는 남는다.
      expect(name.label).toContain('빵굽는언니');
    }
  });
}
