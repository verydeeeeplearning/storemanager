/**
 * first-run-guide — 처음 들어온 점주의 단계형 안내 (PLAN_74 Phase 4).
 *
 * 화면 센서다. 매장 등록·위치 확정·등록 확정의 **실제 처리**는 백엔드가 소유한다
 * (`test/integration/test_onboarding_api_pg.py`). 이 spec 은 대역 상태(`onboarding:*` 갈래)에서
 * 질문 순서, 요청 본문, 오류·건너뛰기, 좁은 화면을 확인한다.
 *
 * 🔒 **쓰기 성공은 브라우저 요청 가로채기로만 만든다.** BFF 는 대역 모드에서 쓰기를 503 으로
 *    막는다(`web/app/api/onboarding/stores/[[...operation]]/route.ts`). 성공 갈래는 요청 본문을
 *    기록하려고 가로챈 것이며, 실제 백엔드 등록을 검증한 것이 아니다.
 */
import type { Page } from '@playwright/test';

import { expect, test } from '../fixtures/seed-state';

async function noHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(() => {
    const root = document.scrollingElement ?? document.documentElement;
    return root.scrollWidth - root.clientWidth;
  });
  expect(overflow, '가로 스크롤이 생겼다').toBeLessThanOrEqual(0);
}

async function guideTargetsAtLeast48(page: Page) {
  // 말풍선 진입 효과(translateY 4px, 160ms) 도중에 재면 소수점 이동 때문에 48px 이 47.99997px 로
  // 읽힌다. 크기는 멈춘 배치에서 잰다.
  await page.waitForFunction(() => document.getAnimations().every((animation) => animation.playState !== 'running'));
  const small = await page.evaluate(() =>
    [...document.querySelectorAll<HTMLElement>('.frg a[href], .frg button, .frg input, .frg select')]
      .filter((element) => element.checkVisibility())
      .map((element) => {
        const rect = element.getBoundingClientRect();
        return { text: (element.textContent || element.getAttribute('aria-label') || element.id).trim(), h: rect.height };
      })
      .filter((target) => target.h < 48),
  );
  expect(small, '48px 보다 낮은 조작 요소').toEqual([]);
}

/**
 * 대역 — PLAN_75 계약. 후보가 있으면 서버는 아직 매장을 만들지 않았다(`store: null`).
 * `confirmedDistinct` 재요청에서만 만든다. 본문을 기록하려고 가로챈 것이며 실제 등록이 아니다.
 */
async function askBeforeCreate(page: Page) {
  const bodies: Array<Record<string, unknown>> = [];
  await page.route('**/api/onboarding/stores', async (route) => {
    const body = route.request().postDataJSON() as Record<string, unknown>;
    bodies.push(body);
    await route.fulfill({
      json: body.confirmedDistinct
        ? { store: { id: 'e2e-new' }, similar: [] }
        : { store: null, similar: [{ id: 'e2e-old', name: '성수점', address: '서울 성동구 성수동 1', reason: 'same_address' }] },
    });
  });
  return bodies;
}

test.describe('매장이 없는 체험 사용자', () => {
  test.beforeEach(async ({ seedTo }) => {
    await seedTo('onboarding:fresh');
  });

  test('인사 → 이름 → 주소를 키보드만으로 진행하고, 기존 계약의 본문으로 등록한다', async ({ page }) => {
    const bodies: unknown[] = [];
    // 대역 성공 — 본문 기록용. 실제 등록이 아니다(머리말 참고).
    await page.route('**/api/onboarding/stores', async (route) => {
      bodies.push(route.request().postDataJSON());
      await route.fulfill({ json: { store: { id: 'e2e-new' }, similar: [] } });
    });
    await page.goto('/onboarding/intro');

    const guide = page.locator('.frg');
    await expect(guide.getByText('5단계 중 1단계')).toBeVisible();
    await expect(page.getByRole('region', { name: '먼저 알려드릴 것' })).toBeVisible();

    await guide.getByRole('button', { name: '시작하기' }).focus();
    await page.keyboard.press('Enter');
    const name = guide.getByLabel('가게 이름');
    await expect(name).toBeFocused();
    await page.keyboard.type('성수점');
    await page.keyboard.press('Enter');

    const address = guide.getByLabel('주소');
    await expect(address).toBeFocused();
    await expect(guide.getByText('5단계 중 3단계')).toBeVisible();
    await expect(guide.getByTestId('frg-answer-name')).toContainText('성수점');
    await page.keyboard.type('서울 성동구 성수동 1');
    await page.keyboard.press('Enter');

    await expect(guide.getByText(/성수점 매장을 추가했습니다/)).toBeVisible();
    expect(bodies).toEqual([{ name: '성수점', address: '서울 성동구 성수동 1' }]);
  });

  test('등록이 실패하면 이유를 알리고 입력을 남긴다', async ({ page }) => {
    // 가로채지 않는다 — 대역 모드의 BFF 가 실제로 503 을 돌려준다.
    await page.goto('/onboarding/intro');
    const guide = page.locator('.frg');
    await guide.getByRole('button', { name: '시작하기' }).click();
    await guide.getByLabel('가게 이름').fill('성수점');
    await guide.getByRole('button', { name: '다음' }).click();
    await guide.getByLabel('주소').fill('서울 성동구 성수동 1');
    await guide.getByRole('button', { name: '매장 추가하기' }).click();

    await expect(guide.getByRole('alert')).toContainText('매장을 추가하지 못했습니다');
    await expect(guide.getByLabel('주소')).toHaveValue('서울 성동구 성수동 1');
  });

  test('나중에 할게요는 오늘 화면으로 간다', async ({ page }) => {
    await page.goto('/onboarding/intro');
    await page.locator('.frg').getByRole('link', { name: '나중에 할게요' }).click();
    await expect(page).toHaveURL(/\/today$/);
  });

  for (const width of [390, 768, 1440]) {
    test(`${width}px 에서 첫 질문이 잘리지 않는다`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await page.goto('/onboarding/intro');
      const guide = page.locator('.frg');
      await guide.getByRole('button', { name: '시작하기' }).click();
      await expect(guide.getByLabel('가게 이름')).toBeVisible();
      await noHorizontalScroll(page);
      await guideTargetsAtLeast48(page);
      await page.screenshot({ path: `test-results/first-run-guide/name-${width}.png`, fullPage: true, animations: 'disabled' });
    });
  }

  test('움직임 줄이기에서는 말풍선 전환 효과를 쓰지 않는다', async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.goto('/onboarding/intro');
    const animation = await page
      .locator('.frg-turn > *')
      .first()
      .evaluate((element) => getComputedStyle(element).animationName);
    expect(animation).toBe('none');
  });
});

test.describe('후보가 도착한 매장이 있는 체험 사용자', () => {
  test.beforeEach(async ({ seedTo }) => {
    await seedTo('onboarding:trial');
  });

  test('서버 상태로 위치 확인부터 이어 가고, 건너뛰면 남은 조건을 말한다', async ({ page }) => {
    await page.goto('/onboarding/intro');
    const guide = page.locator('.frg');

    await expect(guide.getByText('5단계 중 4단계')).toBeVisible();
    await expect(guide.getByTestId('frg-answer-store')).toContainText('서울 성동구 성수동 1');
    // 🔒 후보가 있어도 자동으로 고르지 않는다.
    await expect(guide.getByRole('button', { name: '여기가 맞아요' })).toHaveCount(2);

    await guide.getByRole('button', { name: '나중에 확인할게요' }).click();
    await expect(guide.getByRole('heading', { name: '등록 확정까지 남은 일' })).toBeFocused();
    await expect(guide.getByTestId('frg-need-location')).toContainText('필요');
    await expect(guide.getByTestId('frg-need-payment')).toContainText('필요');
    await expect(guide.getByRole('button', { name: '등록 확정' })).toHaveCount(0);
    // 대역 모드에는 기능 상태 상류가 없다 — 열린 것처럼 그리지 않아야 한다.
    await expect(guide.getByText(/기능 상태를 지금 확인하지 못했습니다/)).toBeVisible();
    await expect(guide.getByRole('link', { name: '결제 등록하기' })).toHaveAttribute('href', '/settings/billing');
    await expect(guide.getByRole('link', { name: '직원 초대하기' })).toHaveAttribute('href', '/settings/members');
  });

  for (const width of [390, 1440]) {
    test(`${width}px 에서 후보와 다음 할 일이 잘리지 않는다`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await page.goto('/onboarding/intro');
      const guide = page.locator('.frg');
      await expect(guide.getByRole('button', { name: '여기가 맞아요' }).first()).toBeVisible();
      await noHorizontalScroll(page);
      await guideTargetsAtLeast48(page);
      await page.screenshot({ path: `test-results/first-run-guide/location-${width}.png`, fullPage: true, animations: 'disabled' });

      await guide.getByRole('button', { name: '나중에 확인할게요' }).click();
      await expect(guide.getByTestId('frg-features')).toBeVisible();
      await noHorizontalScroll(page);
      await guideTargetsAtLeast48(page);
      await page.screenshot({ path: `test-results/first-run-guide/unlock-${width}.png`, fullPage: true, animations: 'disabled' });
    });
  }
});

test.describe('같은 주소의 매장이 이미 있는 체험 사용자 (PLAN_75)', () => {
  test.beforeEach(async ({ seedTo }) => {
    await seedTo('onboarding:fresh');
  });

  async function askAtAddress(page: Page) {
    await page.goto('/onboarding/intro');
    const guide = page.locator('.frg');
    await guide.getByRole('button', { name: '시작하기' }).click();
    await guide.getByLabel('가게 이름').fill('성수점');
    await guide.getByRole('button', { name: '다음' }).click();
    await guide.getByLabel('주소').fill('서울 성동구 성수동 1');
    await guide.getByRole('button', { name: '매장 추가하기' }).click();
    const dialog = page.getByRole('alertdialog', { name: '이미 등록한 매장인가요?' });
    await expect(dialog).toBeVisible();
    // 🔒 아직 만들지 않았다 — 추가했다고 말하지 않는다.
    await expect(page.getByText(/매장을 추가했습니다/)).toHaveCount(0);
    return dialog;
  }

  test('🔒 별도 매장이면 그때 한 번만 다시 보내 매장을 추가한다', async ({ page }) => {
    const bodies = await askBeforeCreate(page);
    const dialog = await askAtAddress(page);

    await dialog.getByRole('button', { name: '아니요, 별도 매장입니다' }).click();

    await expect(page.getByText(/성수점 매장을 추가했습니다/)).toBeVisible();
    await expect(dialog).toBeHidden();
    expect(bodies).toEqual([
      { name: '성수점', address: '서울 성동구 성수동 1' },
      { name: '성수점', address: '서울 성동구 성수동 1', confirmedDistinct: true },
    ]);
  });

  test('🔒 같은 매장이면 다시 보내지 않고, 새 매장을 만들지 않았다고 말한다', async ({ page }) => {
    const bodies = await askBeforeCreate(page);
    const dialog = await askAtAddress(page);

    await dialog.getByRole('button', { name: '네, 같은 매장입니다' }).click();

    await expect(page.getByText(/새 매장은 만들지 않았습니다/)).toBeVisible();
    await expect(page.getByRole('link', { name: '등록 진행으로 가기' })).toHaveAttribute('href', '/onboarding');
    expect(bodies).toHaveLength(1);
  });
});

test.describe('첫 안내의 집중 표시 (webapp-upgrade F1)', () => {
  test.beforeEach(async ({ seedTo }) => {
    await seedTo('onboarding:fresh');
  });

  test('🔒 휴대폰 너비에서는 첫 안내만 아래 메뉴를 숨기고, 나가는 길은 남긴다', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/onboarding/intro');
    // 아래 고정 메뉴가 첫 화면 끝 글자를 덮던 자리다(R42).
    await expect(page.locator('.pos-rail')).toBeHidden();
    await expect(page.locator('.frg').getByRole('link', { name: '나중에 할게요' })).toBeVisible();
    await noHorizontalScroll(page);

    // 🔒 다른 화면의 메뉴는 그대로다 — 집중 표시는 첫 안내에만 건다.
    await page.goto('/onboarding');
    await expect(page.locator('.pos-rail')).toBeVisible();
  });

  test('넓은 화면에서는 첫 안내에서도 왼쪽 메뉴가 보인다', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/onboarding/intro');
    await expect(page.locator('.pos-rail')).toBeVisible();
  });
});

test.describe('첫 안내의 법적 고지 (webapp-upgrade F2)', () => {
  test.beforeEach(async ({ seedTo }) => {
    await seedTo('onboarding:fresh');
  });

  test('고지 카드 제목이 본문보다 크고, 기존 세 문단을 접지 않는다 [C3-a]', async ({ page }) => {
    await page.goto('/onboarding/intro');
    const card = page.getByRole('region', { name: '먼저 알려드릴 것' });
    await expect(card.locator('p')).toHaveCount(3);
    const sizes = await card.evaluate((element) => ({
      title: parseFloat(getComputedStyle(element.querySelector('h2')!).fontSize),
      body: parseFloat(getComputedStyle(element.querySelector('p')!).fontSize),
    }));
    expect(sizes.title).toBeGreaterThan(sizes.body);
  });

  test('매장 추가 버튼 바로 앞에 법적 고지 문장이 보인다 [C3-a]', async ({ page }) => {
    await page.goto('/onboarding/intro');
    const guide = page.locator('.frg');
    await guide.getByRole('button', { name: '시작하기' }).click();
    await guide.getByLabel('가게 이름').fill('성수점');
    await guide.getByLabel('가게 이름').press('Enter');
    const notice = guide.locator('#frg-legal-notice');
    await expect(notice).toContainText('법적 명의나 관리 권한');
    // 🔒 고지는 경고가 아니다 — 실패 알림의 오류 색 바탕을 입지 않는다.
    expect(await notice.evaluate((element) => getComputedStyle(element).backgroundColor)).toBe('rgba(0, 0, 0, 0)');
    await expect(guide.getByRole('button', { name: '매장 추가하기' })).toHaveAttribute(
      'aria-describedby',
      'frg-legal-notice',
    );
  });
});
