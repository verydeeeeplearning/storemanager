/**
 * onboarding-grace — 가입 → Lite → D-day → 결제 잠금 (e2e/specs/onboarding-grace.md)
 *
 * PLAN_49 **M1 Exit** 표면 센서. 배너의 유무·톤·문구까지만 담당한다 —
 * 잠금의 **실제 강제**는 백엔드가 소유한다(`test/integration/test_onboarding_api_pg.py`).
 *
 * `/v1/onboarding/status` 는 서버측 fetch라 브라우저 route 인터셉트가 불가 —
 * E2E_MOCK=1 서버 훅(web/lib/onboarding-status-e2e.ts)이 seed 갈래(onboarding:*)별
 * 고정 fixture를 반환한다. fixture는 실제 파서를 통과해야만 렌더된다.
 */
import type { Page } from '@playwright/test';

import { expect, test } from '../fixtures/seed-state';

const BANNER = 'status';

test('체험 중에는 Benefit 톤 배너가 뜨고 [D10] 인증 문구가 없다', async ({ page, seedTo }) => {
  await seedTo('onboarding:trial');
  await page.goto('/today');

  const banner = page.getByRole(BANNER, { name: '체험·결제 상태' });

  await test.step('얻는 것 중심 문구다 — 차단 경고가 아니다 [C3-c]', async () => {
    await expect(banner).toBeVisible();
    await expect(banner).toContainText('매장을 등록하고 결제를 시작하면');
    await expect(banner).toContainText('체험 D-');
  });

  await test.step('🔒 [D10] 으로 사라진 인증 개념이 문구에 없다', async () => {
    for (const gone of ['본인인증', '명의 인증', '사업체 인증', '진위확인']) {
      await expect(banner).not.toContainText(gone);
    }
  });

  await test.step('CTA 는 등록 진행으로 간다', async () => {
    await banner.getByRole('link', { name: '매장 등록 시작' }).click();
    await expect(page).toHaveURL(/\/onboarding$/);
  });
});

test('D-day 도달 시 잠금 배너가 뜨고 보존을 명시한다', async ({ page, seedTo }) => {
  await seedTo('onboarding:payment-required');
  await page.goto('/today');

  const banner = page.getByRole(BANNER, { name: '체험·결제 상태' });

  await test.step('잠금이 보이고 결제 CTA 가 있다 [D1]', async () => {
    await expect(banner).toBeVisible();
    await expect(banner).toContainText('잠겼어요');
    await expect(banner.getByRole('link', { name: '결제 등록하기' })).toBeVisible();
  });

  await test.step('🔒 [P3] 잠금이지 삭제가 아니다 — 보존을 명시한다', async () => {
    await expect(banner).toContainText('보관');
    for (const scary of ['삭제', '사라집니다', '파기']) {
      await expect(banner).not.toContainText(scary);
    }
  });
});

test('결제가 활성이면 배너가 사라진다', async ({ page, seedTo }) => {
  await seedTo('onboarding:active');
  await page.goto('/today');

  // 공허한 통과 방지 — 페이지 자체는 렌더됐다(배너만 없다).
  await expect(page.getByRole('heading', { name: '오늘', level: 1 })).toBeVisible();
  await expect(page.getByRole(BANNER, { name: '체험·결제 상태' })).toHaveCount(0);
});

test('등록 보드는 후보를 제시하되 확정하지 않는다 [ADR-05]', async ({ page, seedTo }) => {
  await seedTo('onboarding:trial');
  await page.goto('/onboarding');

  const row = page.getByRole('listitem').filter({ hasText: '성수점' }).first();

  await test.step('상태와 후보가 보인다', async () => {
    await expect(row.getByText('위치 확인 필요')).toBeVisible();
    await expect(row.getByRole('button', { name: '여기가 맞아요' })).toHaveCount(2);
  });

  await test.step('🔒 어떤 후보도 미리 선택돼 있지 않다 — 확정은 사용자 액션이다', async () => {
    const chosen = row.getByRole('button', { name: '여기가 맞아요', pressed: true });
    await expect(chosen).toHaveCount(0);
  });

  await test.step('🔒 확정 전에는 등록 확정이 잠기고 해제 조건이 함께 보인다', async () => {
    await expect(row.getByRole('button', { name: '등록 확정' })).toBeDisabled();
    await expect(row.getByText('지도에서 위치를 먼저 확정해 주세요')).toBeVisible();
  });
});

test('유사 매장은 차단이 아니라 1회 질문이다 [D3]', async ({ page, seedTo }) => {
  await seedTo('onboarding:trial');
  await page.goto('/onboarding');

  const form = page.getByRole('region', { name: '매장 추가' });

  await test.step('서류를 요구하지 않는다 [D10]', async () => {
    await expect(form.getByText('서류는 필요하지 않습니다')).toBeVisible();
  });

  await test.step('입력 전에는 등록 버튼이 잠긴다', async () => {
    await expect(form.getByRole('button', { name: '매장 추가' })).toBeDisabled();
  });
});

test('첫 화면이 임시 워크스페이스의 법적 한계를 고지한다 [C3-a]', async ({ page }) => {
  await page.goto('/onboarding/intro');

  const notice = page.getByRole('region', { name: '먼저 알려드릴 것' });
  await expect(notice).toBeVisible();
  await expect(notice).toContainText('임시');
  await expect(notice).toContainText('법적 명의나 관리 권한');
  await expect(notice).toContainText('부여하지는 않습니다');
});

test('매니저와 기존 기능이 같은 공통 메뉴에 있고 현재 항목이 표시된다', async ({ page, seedTo }) => {
  await seedTo('onboarding:trial');
  await page.goto('/today');

  const rail = page.getByRole('navigation', { name: '주요 메뉴' });
  const links = rail.locator('> .pos-nav a');

  await test.step('매니저·맡긴 일과 기존 기능 여섯 개', async () => {
    await expect(links).toHaveCount(8);
    for (const label of ['매니저', '맡긴 일', '오늘', '알림함', '운영', '우리 가게', '등록 진행', '설정']) {
      await expect(rail.getByRole('link', { name: label, exact: true })).toBeVisible();
    }
  });

  await test.step('현재 화면이 aria-current 로 표시된다', async () => {
    await expect(rail.getByRole('link', { name: '오늘', exact: true })).toHaveAttribute(
      'aria-current',
      'page',
    );
  });
});

test('PoS 4:3(1024×768)에서도 접근성 이름이 남고 가로 스크롤이 없다', async ({ page, seedTo }) => {
  await seedTo('onboarding:trial');

  for (const size of [
    { width: 1024, height: 768 },
    { width: 1280, height: 1024 },
    { width: 1366, height: 768 },
    { width: 1920, height: 1080 },
  ]) {
    await page.setViewportSize(size);
    await page.goto('/today');

    const rail = page.getByRole('navigation', { name: '주요 메뉴' });
    // 🔒 아이콘 전용 레일에서도 이름은 남아야 한다 — display:none 이면 스크린리더에
    //    이름 없는 링크 6개가 남는다.
    await expect(
      rail.getByRole('link', { name: '오늘', exact: true }),
      `${size.width}×${size.height}: 내비 접근성 이름 소실`,
    ).toBeVisible();

    // 🔒 가로 스크롤 발생 = 결함(`_설계브리프` §3.1).
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow, `${size.width}×${size.height}: 가로 스크롤 ${overflow}px`).toBeLessThanOrEqual(0);
  }
});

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

test.describe('등록 진행의 유사 매장 질문 (PLAN_75)', () => {
  test.beforeEach(async ({ seedTo }) => {
    await seedTo('onboarding:trial');
  });

  async function askOnBoard(page: Page) {
    await page.goto('/onboarding');
    const form = page.getByRole('region', { name: '매장 추가' });
    await form.getByLabel('상호', { exact: true }).fill('성수점');
    await form.getByLabel('주소', { exact: true }).fill('서울 성동구 성수동 1');
    await form.getByRole('button', { name: '매장 추가' }).click();
    const dialog = page.getByRole('alertdialog', { name: '이미 등록한 매장인가요?' });
    await expect(dialog).toBeVisible();
    return { form, dialog };
  }

  test('🔒 같은 매장이면 아무것도 보내지 않고, 같은 매장을 또 보내지 않도록 입력을 비운다', async ({ page }) => {
    const bodies = await askBeforeCreate(page);
    const { form, dialog } = await askOnBoard(page);

    await dialog.getByRole('button', { name: '네, 같은 매장입니다' }).click();

    await expect(dialog).toBeHidden();
    await expect(form.getByLabel('상호', { exact: true })).toHaveValue('');
    await expect(form.getByLabel('주소', { exact: true })).toHaveValue('');
    expect(bodies).toHaveLength(1);
  });

  test('🔒 별도 매장이면 confirmedDistinct 로 한 번만 다시 보낸다', async ({ page }) => {
    const bodies = await askBeforeCreate(page);
    const { form, dialog } = await askOnBoard(page);

    await dialog.getByRole('button', { name: '아니요, 별도 매장입니다' }).click();

    await expect(dialog).toBeHidden();
    await expect(form.getByLabel('상호', { exact: true })).toHaveValue('');
    expect(bodies).toEqual([
      { name: '성수점', address: '서울 성동구 성수동 1' },
      { name: '성수점', address: '서울 성동구 성수동 1', confirmedDistinct: true },
    ]);
  });
});
