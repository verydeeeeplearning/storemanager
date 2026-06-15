import { test, expect } from '@playwright/test';

// 공개 데모 앱 스모크 — 킷 골격(작성/실행/검증) 확인용.
// semantic locator + 조건 기반 대기 (flaky-prevention 준수).
test('할 일 추가 critical flow', async ({ page }) => {
  await test.step('앱 진입', async () => {
    await page.goto('https://demo.playwright.dev/todomvc/');
  });

  await test.step('할 일 입력', async () => {
    const input = page.getByPlaceholder(/what needs to be done/i);
    await input.fill('하네스 부트스트랩 검증');
    await input.press('Enter');
  });

  await test.step('추가 결과 확인', async () => {
    await expect(page.getByText('하네스 부트스트랩 검증')).toBeVisible();
    await expect(page.getByTestId('todo-count')).toContainText('1');
  });
});
