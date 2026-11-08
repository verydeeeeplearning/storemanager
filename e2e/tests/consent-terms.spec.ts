import { expect, test } from '../fixtures/seed-state';

/**
 * `B1a` 약관·개인정보 동의 (`docs/specs/SPEC_화면_배선.md` §7.7 · 스토리보드 `B1a`).
 *
 * ⚠️ 이 화면은 설계가 말한 *"계정 생성 전"* 에 올 수 없다 — 동의 저장소가 테넌트 범위이고
 *    `POST /v1/control/consents` 가 **활성 멤버십을 요구**한다. 순서는 OAuth →
 *    워크스페이스 프로비저닝 → 여기다. 기록의 목적(시점·문구 버전 증적)은 그대로다.
 */

test('필수 동의 전에는 진행할 수 없고, 무엇이 남았는지 말한다 [B1a]', async ({
  page,
  seedTo,
}) => {
  await seedTo('consent:required');
  await page.goto('/consent-terms');

  const submit = page.getByRole('button', { name: '동의하고 시작하기' });
  await expect(submit).toBeDisabled();
  // 🔒 비활성 버튼만으로는 이유가 전해지지 않는다.
  await expect(page.getByText(/남은 필수 항목/)).toBeVisible();
});

test('필수만 동의해도 진행할 수 있다 — 선택은 막지 않는다 [B1a]', async ({ page, seedTo }) => {
  await seedTo('consent:required');
  await page.goto('/consent-terms');

  for (const label of [/서비스 이용약관/, /개인정보 수집/, /만 14세 이상/]) {
    await page.locator('.consent-row label', { hasText: label }).getByRole('checkbox').check();
  }

  await expect(page.getByRole('button', { name: '동의하고 시작하기' })).toBeEnabled();
  // 선택 항목은 꺼진 채다.
  await expect(
    page.locator('.consent-row label', { hasText: /마케팅 정보 수신/ }).getByRole('checkbox'),
  ).not.toBeChecked();
});

test('전체 동의는 선택까지 켜고, 다시 누르면 전부 끈다 [B1a]', async ({ page, seedTo }) => {
  await seedTo('consent:required');
  await page.goto('/consent-terms');

  const all = page.locator('.consent-row label', { hasText: '전체 동의' }).getByRole('checkbox');
  await all.click();
  await expect(page.getByRole('checkbox')).toHaveCount(5);
  for (const box of await page.getByRole('checkbox').all()) await expect(box).toBeChecked();

  await all.click();
  for (const box of await page.getByRole('checkbox').all()) await expect(box).not.toBeChecked();
});

test('🔒 동의를 마치면 다시 묻지 않는다 [B1a]', async ({ page, seedTo }) => {
  // 저장에 성공했는데 게이트가 또 걸리면 사용자는 같은 화면을 무한히 왕복한다.
  await seedTo('consent:required');
  await page.goto('/consent-terms');
  await page.locator('.consent-row label', { hasText: '전체 동의' }).getByRole('checkbox').check();
  await page.getByRole('button', { name: '동의하고 시작하기' }).click();

  await expect(page).not.toHaveURL(/consent-terms/);

  await page.goto('/');
  await expect(page).not.toHaveURL(/consent-terms/);
});

test('🔒 승인 문안이 없으면 동의를 받지 않고 미확정 상태를 밝힌다 [B1a]', async ({ page, seedTo }) => {
  // 문구·범위는 개발 결정사항이 아니다(`PLAN_25` W0.4). 초안을 확정처럼 보이게 두면
  // 감사 기록에는 "확정 약관에 동의했다" 고 남는데 그 약관은 존재하지 않는다.
  await seedTo('consent:required');
  await page.route('**/api/consents?view=terms', (route) => route.fulfill({ json: { items: [] } }));
  await page.goto('/consent-terms');

  const waiting = page.getByText(/약관 문안이 아직 준비되지 않았습니다/);
  await expect(waiting).toBeVisible();
  // 🔒 미확정이라는 사실은 '확인 대기' 문구와 비활성 버튼이 밝힌다. 내부 문안 버전
  //    (`draft-…`)은 점주에게 뜻이 없어 2026-10-29 첫 진입 화면 개선(I8)에서 화면에서 뺐다.
  await expect(waiting).not.toContainText(/draft-/);
  await expect(page.getByRole('button', { name: '동의하고 시작하기' })).toBeDisabled();
});

test('🔒 [D10] 이 지운 개념을 예고하지 않는다 [B1a]', async ({ page, seedTo }) => {
  // 스토리보드는 "본인인증(PASS)·사업자 정보는 매장 인증 단계에서 별도로 안내" 를 달고
  // 있었는데 그 단계 전체가 [D10] 으로 소멸했다.
  await seedTo('consent:required');
  await page.goto('/consent-terms');

  const gate = page.locator('.consent-gate');
  await expect(gate).not.toContainText(/PASS/);
  await expect(gate).not.toContainText(/본인인증/);
  await expect(gate).not.toContainText(/사업자/);
});

test('🔒 동의하지 않고 나갈 수 있다 [B1a]', async ({ page, seedTo }) => {
  // 거절할 수 없으면 그것은 동의가 아니다.
  await seedTo('consent:required');
  await page.goto('/consent-terms');

  await page.getByRole('button', { name: '동의하지 않고 나가기' }).click();
  await expect(page).toHaveURL(/\/login/);
});

test('🔒 동의를 마친 사용자는 게이트를 보지 않는다 [B1a]', async ({ page, seedTo }) => {
  // 게이트가 기본으로 켜지면 동의와 무관한 화면들이 전부 여기로 새 나간다.
  await seedTo('onboarding:active');
  await page.goto('/');

  await expect(page).not.toHaveURL(/consent-terms/);
});

test('🔒 375px 에서 잘리지 않는다 [B1a]', async ({ page, seedTo }) => {
  // 🔴 이 검사가 없어서 한 번 놓쳤다: 375px 폼이 x=89..454 로 **뷰포트 밖에** 놓였는데
  //    build·tsc·유닛·E2E 가 전부 통과했다. Playwright 는 잘린 요소도 조작하고,
  //    `scrollWidth-clientWidth` 는 clip 이라 0 이다. 그래서 **모든 자손의 right/left** 를
  //    뷰포트와 대조한다.
  await page.setViewportSize({ width: 375, height: 812 });
  await seedTo('consent:required');
  await page.goto('/consent-terms');
  await expect(page.locator('.consent-gate')).toBeVisible();

  const clipped = await page.evaluate(() => {
    const vw = document.documentElement.clientWidth;
    return [...document.querySelectorAll('.consent-page *')]
      .map((el) => {
        const box = el.getBoundingClientRect();
        return { cls: el.className.toString(), left: Math.round(box.left), right: Math.round(box.right) };
      })
      .filter((box) => box.right > vw + 1 || box.left < -1);
  });

  expect(clipped, '뷰포트 밖으로 나간 요소').toEqual([]);
});
