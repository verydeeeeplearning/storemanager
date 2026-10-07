import { expect, test } from '../fixtures/seed-state';
import { rows } from '../fixtures/table';

/**
 * 새 셸 승인 검토함 `/notifications/approvals` (PLAN_49 M4 잔여).
 *
 * 구 셸 `/approvals`(`SurfaceClient`)와 그 센서 `owner-approval.spec.ts` 는 PLAN_70 Phase 2 GS
 * (2026-10-07)에서 걷어냈다. 이 파일이 승인 검토함의 유일한 e2e 센서다.
 *
 * 🔒 **여기가 `components/ApprovalQueue.tsx` 의 유일한 센서다.** 이 레포의 vitest 는
 *    `environment: 'node'` 라 컴포넌트를 렌더하는 유닛 테스트가 없다. 승인 액션이
 *    조용히 깨지면 잡을 곳이 여기뿐이다.
 */

test('알림함에서 승인 검토함으로 들어가 제안을 채택한다', async ({ page, seedTo }) => {
  await seedTo('briefing:approval-pending');

  await page.goto('/notifications');
  await page.getByRole('link', { name: /승인 검토함/ }).click();
  await expect(page).toHaveURL(/\/notifications\/approvals$/);

  // 🔒 카드 → 표 (PLAN_55 Phase C2). 항목 제목은 `heading` 이 아니라 항목 칸의 `<b>` 다 —
  //    문구도 결정 버튼도 그대로고 **역할만** 바뀌었다.
  await expect(page.getByText('다음 주 근무표 확정')).toBeVisible();
  await expect(page.getByText(/실행 없는 제안/)).toBeVisible();

  await page.getByRole('button', { name: '제안 채택 (실행 없음)' }).click();
  await expect(page.getByText(/실행은 수행되지 않았습니다/)).toBeVisible();
  // 결정한 항목은 목록에서 빠진다 — 남아 있으면 두 번 누르게 된다.
  await expect(page.getByText('다음 주 근무표 확정')).toHaveCount(0);
});

test('실행 승인은 재개를 뜻하되 전송 완료를 뜻하지 않는다', async ({ page, seedTo }) => {
  await seedTo('runtime-approval');
  await page.goto('/notifications/approvals');

  // 🔒 `항목` 과 `대상` 이 같은 문구를 낼 수 있다 — 이 픽스처가 그렇다.
  //    문자열로 집으면 strict mode 위반이므로 표에서는 **행**을 세야 한다.
  const queue = page.getByRole('table', { name: '검토 대기 항목' });
  await expect(rows(queue).filter({ hasText: '카카오 캠페인 발송' })).toHaveCount(1);
  await page.getByRole('button', { name: '실행 승인 (재개 대기)' }).click();
  await expect(page.getByText(/외부 작업이 전송되지 않습니다/)).toBeVisible();
});

test('빈 검토함은 처리 건수를 만들어내지 않는다', async ({ page, seedTo }) => {
  await seedTo('approvals-empty');
  await page.goto('/notifications/approvals');

  await expect(page.getByText(/도착하면 여기에 표시됩니다/)).toBeVisible();
  await expect(page.getByRole('button', { name: /채택|승인|반려/ })).toHaveCount(0);
});

test('🔒 근거 해시가 없는 항목은 보이되 결정 버튼이 잠긴다', async ({ page, seedTo }) => {
  // 이 항목을 누르면 백엔드가 반드시 422 를 준다("제안 결정 요청 형식이 올바르지
  // 않습니다"). 사용자가 입력한 것이 없는데 입력을 탓하는 문구다 — 버튼을 잠그고
  // 이유를 밝히는 쪽이 맞다.
  await seedTo('approvals-unhashed');
  await page.goto('/notifications/approvals');

  await expect(page.getByText('소모품 발주 초안')).toBeVisible();
  await expect(page.getByRole('button', { name: '제안 채택 (실행 없음)' })).toBeDisabled();
  await expect(page.getByRole('button', { name: '제안 반려 (실행 없음)' })).toBeDisabled();
  await expect(page.getByText(/근거를 아직 확정하지 않아/)).toBeVisible();
});
