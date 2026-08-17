import { expect, test } from '../fixtures/seed-state';

/**
 * 매장 스위처 `E0` (`docs/specs/SPEC_화면_배선.md` §7.5 · 스토리보드 `E0`).
 *
 * 🔴 **무엇이 있었나**: 점주 화면 5곳이 전부 `status.stores[0]` 로 첫 매장을 하드코딩해
 *    다점포 점주가 **2호점을 영원히 볼 수 없었다.** 화면은 정상으로 보이고 오류도 없다 —
 *    그냥 늘 같은 매장이다. 유닛·타입체크로는 드러나지 않는다.
 */

const RAIL = { name: '주요 메뉴' } as const;

test('스위처가 지금 매장과 상태 배지를 함께 보여준다 [E0]', async ({ page, seedTo }) => {
  await seedTo('onboarding:multi-store');
  await page.goto('/today');

  const picker = page.getByRole('button', { name: /성수점/ });
  await expect(picker).toBeVisible();
  await expect(picker.getByText('사용 중')).toBeVisible();
});

test('🔒 다른 매장으로 전환하면 화면이 그 매장으로 바뀐다 [E0]', async ({ page, seedTo }) => {
  await seedTo('onboarding:multi-store');
  await page.goto('/today');

  await page.getByRole('button', { name: /성수점/ }).click();
  await page.getByRole('option', { name: /연남점/ }).click();

  // 🔒 셸이 다시 그려져야 한다 — 클라이언트 상태만 바꾸면 헤더만 바뀌고 본문은 이전
  //    매장 데이터로 남는다. 스위처 라벨이 바뀌었다는 것이 서버 재렌더의 증거다.
  await expect(page.getByRole('button', { name: /연남점/ })).toBeVisible();
  await expect(page.getByRole('button', { name: /성수점/ })).toHaveCount(0);
});

test('🔒 전환이 새로고침 뒤에도 남는다 [E0]', async ({ page, seedTo }) => {
  // 설계: "로컬: 마지막 선택 매장 persist". 화면 상태로만 들면 점주 화면 전부가
  // `storeId` 로 조회하므로 새로고침마다 1호점으로 되돌아간다.
  await seedTo('onboarding:multi-store');
  await page.goto('/today');
  await page.getByRole('button', { name: /성수점/ }).click();
  await page.getByRole('option', { name: /연남점/ }).click();
  await expect(page.getByRole('button', { name: /연남점/ })).toBeVisible();

  await page.goto('/ops');
  await expect(page.getByRole('button', { name: /연남점/ })).toBeVisible();
});

test('🔒 잠긴 매장을 숨기지 않고 왜 잠겼는지 말한다 [E0]', async ({ page, seedTo }) => {
  // 설계 원문: "미등록·진행 중 업장도 목록에 남긴다 — 숨기면 사용자가 진행 상황을 잃는다".
  await seedTo('onboarding:multi-store');
  await page.goto('/today');
  await page.getByRole('button', { name: /성수점/ }).click();

  const locked = page.getByRole('option', { name: /연남점/ });
  await expect(locked).toBeVisible();
  await expect(locked.getByText('등록 진행 중')).toBeVisible();
  await expect(locked.getByText(/지도/)).toBeVisible();
});

test('🔒 소멸한 개념을 되살리지 않는다 [E0 · D10]', async ({ page, seedTo }) => {
  // 스토리보드(08-14)는 `CONSENT_PENDING 명의자 동의 대기`·`등록 충돌` 카드를 그렸는데
  // D10(08-16)이 둘 다 지웠다. 그대로 옮기면 폐기한 흐름이 문구로 되살아난다.
  await seedTo('onboarding:multi-store');
  await page.goto('/today');
  await page.getByRole('button', { name: /성수점/ }).click();

  const rail = page.getByRole('navigation', { name: RAIL.name });
  await expect(rail.getByText(/명의자/)).toHaveCount(0);
  await expect(rail.getByText(/등록 충돌/)).toHaveCount(0);
});

test('매장이 하나뿐이면 그 이름만 보여준다 [E0]', async ({ page, seedTo }) => {
  await seedTo('onboarding:active');
  await page.goto('/today');

  await expect(page.getByRole('button', { name: /성수점/ })).toBeVisible();
});
