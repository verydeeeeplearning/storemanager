import { expect, test } from '../fixtures/seed-state';
import { rows } from '../fixtures/table';

test('점주 홈 → 승인 Inbox → 온보딩', async ({ page, seedTo }) => {
  // ManagerBriefingSurface 전환(PLAN_40C F01-P1): 정적 '핵심 지표'/'운영 실시간 현황' 카드 대신
  // briefing 결정 카드가 '확인 필요' 신호다. 홈 표면 상세 단언은 owner-briefing.spec.ts가 담당.
  await seedTo('briefing:approval-pending');
  await page.goto('/owner');
  await expect(page.getByRole('heading', { name: '오늘, 가게는 잘 돌고 있어요' })).toBeVisible();
  const decisions = page.getByRole('region', { name: '내 결정이 필요한 일' });
  // 🔒 카드 → 표 (PLAN_55 Phase C1).
  await expect(rows(decisions)).toHaveCount(1);
  await expect(decisions.getByRole('link', { name: '승인 검토' })).toBeVisible();

  await page.goto('/approvals');
  await expect(page.getByText('다음 주 근무표 확정')).toBeVisible();
  await expect(page.getByText(/실행 없는 제안/)).toBeVisible();
  await page.getByRole('button', { name: '제안 채택 (실행 없음)' }).click();
  await expect(page.getByRole('status')).toContainText('실행은 수행되지 않았습니다');

  await page.goto('/store-onboarding');
  await page.getByLabel('내용').fill('성수 2호점 POS 연결');
  await page.getByRole('button', { name: '연결 계속 요청' }).click();
  await expect(page.getByRole('status')).toContainText('실행은 수행되지 않았습니다');
});

test('runtime 실행 승인은 Inbox에서 검토하고 안전하게 재개한다', async ({ page, seedTo }) => {
  await seedTo('runtime-approval');
  await page.goto('/approvals');
  await expect(page.getByRole('heading', { name: '카카오 캠페인 발송' })).toBeVisible();
  await expect(page.getByRole('button', { name: '실행 승인 (재개 대기)' })).toBeVisible();
  await page.getByRole('button', { name: '실행 승인 (재개 대기)' }).click();
  await expect(page.getByRole('status')).toContainText('외부 작업이 전송되지 않습니다');
});

test('승인 Inbox 빈 상태는 정적 항목이나 처리 건수를 만들지 않는다', async ({ page, seedTo }) => {
  await seedTo('approvals-empty');
  await page.goto('/approvals');
  await expect(page.getByText('대기 중인 검토 항목이 없습니다')).toBeVisible();
  await expect(page.getByRole('heading', { name: '검토 대기 0건' })).toBeVisible();
  await expect(page.getByText('오늘 처리')).toHaveCount(0);
});

test('다매장 owner는 활성 매장을 선택해 action storeId를 고정한다', async ({ page, seedTo }) => {
  await seedTo('owner-attention');
  await page.goto('/store-onboarding');
  const selector = page.getByLabel('대상 매장');
  await expect(selector).toBeEnabled();
  await expect(selector.locator('option')).toHaveCount(2);
  await selector.selectOption({ label: '연남점' });

  const actionRequest = page.waitForRequest((request) => request.url().endsWith('/api/actions') && request.method() === 'POST');
  await page.getByRole('button', { name: '연결 계속 요청' }).click();
  const body = (await actionRequest).postDataJSON() as { storeId?: string };
  expect(body.storeId).toBe('22222222-2222-4222-8222-222222222222');
  await expect(page.getByRole('status')).toContainText('실행은 수행되지 않았습니다.');
});
