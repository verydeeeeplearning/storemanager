import { test, expect } from '@playwright/test';

// 킷 골격(작성/실행/검증) 확인용 스모크 — 앱 코드 없이도 도는 유일한 테스트.
// 공개 데모 앱(demo.playwright.dev/todomvc)을 대상으로 한다.
// semantic locator + 조건 기반 대기 (flaky-prevention 준수).
//
// 수용 기준(킷 README §selftest):
//  1. 첫 critical-flow 스모크가 green.
//  2. 의도적으로 selector를 깨뜨린 뒤 healer 지침대로 trace 분석→수정→green 1회 데모.
test('할 일 추가 critical flow (킷 스모크)', async ({ page }) => {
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
