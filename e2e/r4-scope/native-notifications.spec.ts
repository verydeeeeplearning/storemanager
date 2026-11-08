import snapshots from './notification-cases.json';
import { expect, test } from '../fixtures/seed-state';

// Actual app/Chromium with public DTOs captured from synthetic PG; no model/provider calls.
for (const [name, detail] of Object.entries(snapshots)) {
  test(`모바일 업무 상세에서 ${name} 알림 근거를 재방문해 확인한다`, async ({ page, seedTo }, info) => {
    await seedTo('onboarding:active');
    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto(`/cases/${detail.case.case_id}`);
    await expect(page.getByRole('heading', { name: detail.case.title, exact: true })).toBeVisible();
    const notice = page.getByLabel('알림 상태', { exact: true });
    const expected = name === 'published' ? '앱에 게시됨'
      : name === 'cooldown' ? '알림 간격에 따라 재알림을 보류했습니다.'
        : name === 'opt-out' ? '수신 설정에 따라 앱 알림을 보내지 않았습니다.'
        : '앱 알림을 게시하지 못했습니다.';
    await expect(notice).toContainText(expected);
    if (name === 'published') {
      await expect(notice).toContainText('열람 여부는 아직 확인하지 못했습니다.');
      await expect(notice).not.toContainText('열람 확인됨');
    } else {
      await expect(notice).toContainText('업무는 이 화면에서 계속 확인할 수 있습니다.');
    }
    if (name === 'cooldown') await expect(notice).toContainText('다음 알림 가능 시각');
    await page.reload();
    await expect(notice).toContainText(expected);
    await expect(page.getByText('점주 답변 기다림', { exact: true })).toBeVisible();
    const questions = page.getByRole('region', { name: '현재 점주 질문' });
    await expect(questions.getByText('합성 질문: 이 업무에 필요한 자료를 알려 주세요.')).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
    await page.screenshot({ path: info.outputPath(`notification-${name}-375.png`), fullPage: true });
    if (name === 'published') {
      await questions.getByLabel('이 질문에 대한 답변').fill('합성 자료를 확인했습니다.');
      await questions.getByRole('button', { name: '답변 보내고 다시 확인하기' }).click();
      await expect(questions.getByRole('alert')).toContainText('답변 접수 여부를 확인하지 못했습니다.');
      await questions.getByRole('button', { name: '같은 답변으로 다시 확인' }).click();
      await expect(page.getByRole('region', { name: '현재 점주 질문' })).toHaveCount(0);
      await expect(page.getByText('점주 답변 기다림', { exact: true })).toHaveCount(0);
      await page.reload();
      await expect(page.getByRole('region', { name: '현재 점주 질문' })).toHaveCount(0);
      await page.screenshot({ path: info.outputPath('answered-375.png'), fullPage: true });
    }
  });
}
