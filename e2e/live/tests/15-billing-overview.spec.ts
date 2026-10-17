import { expect, test } from '@playwright/test';

import { probeDatabase } from '../harness';

/**
 * 결제 화면 - 구독 요약과 결제수단 변경 (L3, PAY-01). 작성만 했고 아직 실행하지 않았다.
 *
 * ## 전제
 *
 * `02-registration-completion.spec.ts`가 개발용 모의 결제로 구독을 활성으로 만든 뒤여야 한다.
 * 첫 단언이 그 전제를 직접 확인하므로, 순서가 어긋나면 다른 것을 재는 대신 즉시 실패한다.
 * `NEXT_PUBLIC_MOCK_BILLING=1`은 `playwright.live.config.ts`가 이미 켠다.
 *
 * ## 확인하는 것
 *
 * 1. 점주가 플랜, 결제수단, 다음 청구 예정일, 최근 청구 결과를 한곳에서 본다.
 *    승인된 수금 일정이 없는 live 시드에서는 다음 청구 예정일이 '미정'이어야 하며
 *    날짜가 지어져 있으면 안 된다.
 * 2. 결제가 활성인 점주가 결제수단을 바꿔도 구독은 활성으로 남는다.
 */

test.describe.configure({ mode: 'serial' });

test('결제 화면은 구독 요약을 보여주고 날짜를 지어내지 않는다', async ({ page }) => {
  expect(
    probeDatabase().billing,
    '이 파일은 결제 활성을 전제한다 - 02-* 보다 먼저 돌고 있지 않은지 확인하라',
  ).toBe('PAYMENT_ACTIVE');

  await page.goto('/settings/billing');

  const summary = page.getByRole('region', { name: '구독 요약' });
  await expect(summary).toBeVisible({ timeout: 15_000 });
  await expect(summary.getByText('개발용 모의')).toBeVisible();
  await expect(summary.getByText('카드 등록됨')).toBeVisible();
  await expect(summary.getByText(/미정/)).toBeVisible();
  await expect(summary.getByText('아직 청구 기록이 없습니다')).toBeVisible();
});

test('결제가 활성인 점주는 결제수단을 바꿔도 구독이 활성으로 남는다', async ({ page }) => {
  await page.goto('/settings/billing');
  await page.getByRole('button', { name: '개발용 모의 결제수단 변경' }).click();

  // 화면이 새로고침된 뒤에도 결제는 활성이고 카드는 등록된 채여야 한다.
  await expect(page.getByText('결제가 등록돼 있습니다')).toBeVisible({ timeout: 15_000 });
  await expect(
    page.getByRole('region', { name: '구독 요약' }).getByText('카드 등록됨'),
  ).toBeVisible();
  expect(probeDatabase().billing).toBe('PAYMENT_ACTIVE');
});
