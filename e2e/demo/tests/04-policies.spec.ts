import { expect, test } from '@playwright/test';

import { ROUTES } from '../harness';

/**
 * **S4 — 자동 처리 권한. 차별점 2번** (`11_시연_시나리오` §1 S4).
 *
 * ⚠️ **기본 선택으로는 override 가 안 보인다.** 테넌트 기본값만 뜬다. 시연에서 기능을
 *    `체크리스트` 로 바꿔야 체인이 나타나므로, 그 조작을 여기서도 그대로 재현한다 —
 *    문서에만 적어 두면 시연자가 그 한 단계를 잊는다.
 */

test('S4-① 설정에서 눌러 도달하고, 도달해도 셸이 바뀌지 않는다', async ({ page }) => {
  // 🔴 시연에서 이 화면을 URL 로 열지 않는다 — 대표 앞에서는 눌러서 간다.
  await page.goto(ROUTES.settings);
  await page.getByRole('link', { name: '자동 처리 권한' }).click();
  await expect(page).toHaveURL(/\/settings\/policy$/);

  await test.step('제목이 한 가지 이름이다', async () => {
    await expect(page.getByRole('heading', { level: 1, name: '자동 처리 권한' })).toBeVisible();
    // `위임`(delegation)은 내부 도메인 어휘다.
    await expect(page.getByText('정책 · 위임'), '구 이름이 남아 있다').toHaveCount(0);
  });

  await test.step('🔒 셸이 그대로다 — 구 `[surface]` 네비로 새지 않았다', async () => {
    // 구 셸의 표식. 하나라도 보이면 `/policies` 로 새어 시연 흐름이 끊긴 것이다.
    await expect(page.getByText('Workspace')).toHaveCount(0);
    await expect(page.getByRole('navigation', { name: '주요 메뉴' })).toBeVisible();
  });
});

test('S4-② 지금 적용 중인 정책이 한글 운영 문장으로 보인다', async ({ page }) => {
  await page.goto(ROUTES.policies);

  await expect(page.getByRole('heading', { name: '지금 적용 중인 정책' })).toBeVisible();
  // 서버 기본값이 영문(`Ask before acting; …`)이던 것을 한글 운영 문장으로 덮었다.
  // ⚠️ 같은 문장이 세 곳에 있다 — 현재 정책 본문 · 달라진 항목 목록 · 저장 폼의 기본값.
  //    (폼이 현재 값으로 채워져 있는 것은 의도된 동작이다.) 현재 정책 본문으로 좁힌다.
  await expect(
    page.getByRole('paragraph').filter({ hasText: '본사 확인 없이 매장에 나가는 조치를 만들지 않는다' }).first(),
  ).toBeVisible();
});

test('S4-③ 🔴 기능을 체크리스트로 바꾸면 override 체인이 나타난다', async ({ page }) => {
  await page.goto(ROUTES.policies);

  const feature = page.getByLabel('기능');
  await expect(feature).toBeVisible();
  await feature.selectOption({ label: '체크리스트' });

  await test.step('상속 기본값과 달라진 항목이 나온다', async () => {
    await expect(page.getByRole('heading', { name: '상속 기본값과 달라진 항목' })).toBeVisible();
  });

  await test.step('변경 이력이 쌓인다 — 덮어쓰지 않는다', async () => {
    await expect(page.getByRole('heading', { name: /변경 이력/ })).toBeVisible();
    // ⚠️ `v1` 은 정책 ref(`…:v1`)·근거 목록·되돌리기 select 에도 들어 있다.
    //    이력 항목의 제목만 본다.
    await expect(page.getByRole('strong').filter({ hasText: /^v1 · / }).first()).toBeVisible();
  });
});

test('S4-④ 🔒 정책 화면에 영문 은어가 없다', async ({ page }) => {
  await page.goto(ROUTES.policies);

  // 종전 문구: `source` · `허용 A0` · `hard deny` · `revocation epoch` · `digest` ·
  //            `Append-only version 이력` · `새 version 저장`
  for (const jargon of ['hard deny', 'revocation epoch', 'Append-only', '새 version 저장']) {
    await expect(page.getByText(jargon, { exact: false }), `은어 노출: ${jargon}`).toHaveCount(0);
  }
  await expect(page.getByText('절대 금지')).toBeVisible();
  await expect(page.getByText('권한 회수 차수')).toBeVisible();
});
