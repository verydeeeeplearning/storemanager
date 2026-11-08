/**
 * login-readable — 로그인 화면(E01)의 사유 안내 색과 입력칸 대비 (webapp-upgrade F8).
 *
 * 🔴 `.login-card > p` 가 사유 안내(`.login-reason--retry`·`--blocked`)보다 구체적이라 안내의
 *    글자색을 보조색으로 덮었다. 소스만 보면 의도한 색이 보여 계산된 값을 재야 한다.
 */
import { expect, test } from '../fixtures/seed-state';
import { contrast } from '../../web/lib/contrast';

function hex(color: string): string {
  return `#${color.match(/\d+/g)!.slice(0, 3).map((value) => Number(value).toString(16).padStart(2, '0')).join('')}`;
}

for (const [reason, tone] of [['expired', 'retry'], ['invalid_invite', 'blocked']] as const) {
  test(`🔒 사유 안내(${tone})는 자기 색으로 그려지고 배경 위 4.5:1 이상이다`, async ({ page }) => {
    await page.goto(`/login?reason=${reason}`);
    const notice = page.locator(`.login-reason--${tone}`);
    await expect(notice).toBeVisible();
    const colors = await notice.evaluate((element) => {
      const style = getComputedStyle(element);
      return { text: style.color, background: style.backgroundColor };
    });
    const textHex = hex(colors.text);
    expect(contrast(textHex, hex(colors.background))).toBeGreaterThanOrEqual(4.5);
    // 덮였으면 보조색이 된다.
    expect(textHex).not.toBe('#6b7280');
  });
}

test('이메일 입력칸 테두리는 흰 배경 위 3:1 이상이고 라벨은 15px 이상이다', async ({ page }) => {
  await page.goto('/login');
  // 이메일 링크는 이미 가입한 계정만 받는다 — 입력칸 이름도 그 사람을 가리킨다(webapp-upgrade R10).
  const input = page.getByRole('textbox', { name: '가입한 이메일' });
  await expect(input).toBeVisible();
  const measured = await input.evaluate((element) => {
    const label = document.querySelector(`label[for="${element.id}"]`)!;
    return {
      border: getComputedStyle(element).borderTopColor,
      labelSize: parseFloat(getComputedStyle(label).fontSize),
    };
  });
  expect(contrast(hex(measured.border), '#ffffff')).toBeGreaterThanOrEqual(3);
  expect(measured.labelSize).toBeGreaterThanOrEqual(15);
});
