import { expect, test } from '@playwright/test';

import { measureReadability } from '../fixtures/readable';
import {
  DEV_STORE_ID,
  HQ02_MANAGER_ACTOR_ID,
  HQ02_STAFF_ACTOR_ID,
  HQ02_STORE_B_ID,
  acknowledgeDistribution,
  expectForeignStoreDenied,
  expectNoHorizontalOverflow,
  expectReplayDeniedAfterRevocation,
  futureKstDateTimeLocal,
  newManagerPage,
  newStaffPage,
  prepareHq02,
  probeHq02,
  replayAcknowledgement,
  restoreHq02Staff,
  revokeHq02Staff,
  saveMobileScreenshot,
  saveJsonEvidence,
} from './hq02-distribution-helper';

test.describe.configure({ mode: 'serial' });

test.describe('HQ02 declaration distribution inbox and receipt contract', () => {
  test('creates a two-store HQ publication, records scoped staff and manager receipts, and preserves denial boundaries', async ({ browser, baseURL, page }, testInfo) => {
    test.setTimeout(180_000);
    const seed = prepareHq02();
    const title = 'HQ02 수신확인 ' + seed.runTag;
    const pinnedBody = 'HQ02 pinned body ' + seed.runTag;

    await page.goto('/ops/standards');
    await expect(page.getByRole('heading', { name: '본사 점검 기준 작성', exact: true })).toBeVisible();

    await page.getByRole('button', { name: '초안 저장', exact: true }).click();
    await expect(page.getByText('검토 전에 채울 항목:')).toBeVisible();
    await expect(page.getByRole('button', { name: '저장한 초안의 적용 범위 검토' })).toBeDisabled();

    await page.getByRole('combobox', { name: '운영일', exact: true }).selectOption('daily');
    await page.getByRole('button', { name: '점검 항목 추가' }).click();
    await page.getByLabel('항목 1 이름', { exact: true }).fill(title);
    await page.getByRole('combobox', { name: '항목 1 담당 역할', exact: true }).selectOption('staff');
    await page.getByLabel('항목 1 제출기한(기준 시각 대비 분)', { exact: true }).fill('30');
    await page.getByRole('combobox', { name: '항목 1 미제출 중요도', exact: true }).selectOption('warning');
    await page.getByRole('combobox', { name: '항목 1 완료 증빙', exact: true }).selectOption('acknowledgment');
    await page.getByRole('combobox', { name: '항목 1 정보 분류', exact: true }).selectOption('internal');
    await page.getByLabel('항목 1 기준 설명(선택)', { exact: true }).fill(pinnedBody);
    await page.getByRole('button', { name: '초안 저장', exact: true }).click();
    await expect(page.getByText('검토 전에 채울 항목:')).toHaveCount(0);

    await page.getByLabel('발효 시각(한국 표준시)', { exact: true }).fill(futureKstDateTimeLocal());
    await page.getByRole('checkbox', { name: seed.storeA.name, exact: true }).check();
    await page.getByRole('checkbox', { name: seed.storeB.name, exact: true }).check();
    await page.getByRole('button', { name: '저장한 초안의 적용 범위 검토' }).click();

    const applications = page.getByRole('list', { name: '발효 시각의 매장별 적용 기준' });
    await expect(applications.getByText('본사 공통 기준 적용')).toHaveCount(2);
    await expect(applications.getByText('수신 대상으로 기록', { exact: true })).toHaveCount(2);
    await expect(page.getByRole('region', { name: '검토한 기준 발행' }).getByText(pinnedBody)).toBeVisible();
    await expect(page.getByText('기준 근거 확인 전 · 자동 차단 권한 없음')).toBeVisible();

    await page.setViewportSize({ width: 375, height: 812 });
    await expectNoHorizontalOverflow(page);
    const authoringReadability = await measureReadability(page);
    expect(authoringReadability.checked).toBeGreaterThan(10);
    expect(authoringReadability.unreadable).toEqual([]);
    await saveJsonEvidence(testInfo, 'authoring-readability', authoringReadability);
    await saveMobileScreenshot(page, testInfo, 'hq02-authoring-review-mobile.png');

    await page.getByRole('checkbox', { name: '발효 시각, 매장별 적용 기준과 수신 대상을 확인했습니다.' }).check();
    await page.getByRole('button', { name: '검토한 기준 발행', exact: true }).click();
    await expect(page.getByText('검토한 기준의 발행 기록을 확인했습니다.')).toBeVisible();

    const distributionLink = page.getByRole('link', { name: '배포 내용과 매장별 수신 확인 보기' });
    await expect(distributionLink).toBeVisible();
    const href = await distributionLink.getAttribute('href');
    expect(href).toBeTruthy();
    const distributionId = new URL(href!, baseURL).searchParams.get('distribution');
    expect(distributionId).toBeTruthy();

    const beforeAck = probeHq02(distributionId!);
    expect(beforeAck.contentSha256).toMatch(/^[a-f0-9]{64}$/);
    expect(beforeAck.operationKind).toBe('open');
    expect(beforeAck.declarationStoreId).toBeNull();
    expect(beforeAck.targets).toHaveLength(2);
    expect(beforeAck.confirmedStores).toBe(0);
    expect(beforeAck.unconfirmedStores).toBe(2);
    expect(beforeAck.receiptCount).toBe(0);
    expect(beforeAck.operationSessionCount).toBe(0);
    expect(beforeAck.standardConfirmationCount).toBe(0);

    await page.setViewportSize({ width: 1280, height: 900 });
    await page.goto('/ops/distributions');
    await expect(page.getByRole('heading', { name: '본사 배포 목록' })).toBeVisible();
    await expect(page.getByRole('heading', { name: '개점 점검 · 기준 v1' })).toBeVisible();
    await expect(page.getByText('통지 대상 2곳 · 수신 확인 0곳 · 미확인 2곳')).toBeVisible();
    await expect(page.getByText('모든 대상 매장 수신 미확인')).toBeVisible();
    await expect(page.getByText('효력 시작 예약')).toBeVisible();
    await expect(page.getByRole('link', { name: '배포 내용과 수신 현황 보기' })).toHaveAttribute('href', '/ops/distributions?distribution=' + distributionId);
    await expect(page.getByText('수행 완료')).toHaveCount(0);

    const foreignContext = await browser.newContext({ baseURL });
    try {
      const foreignPage = await newStaffPage(foreignContext, baseURL);
      await expectForeignStoreDenied(foreignPage, distributionId!, HQ02_STORE_B_ID);
    } finally {
      await foreignContext.close();
    }

    const staffContext = await browser.newContext({ baseURL, viewport: { width: 375, height: 812 } });
    try {
      const staffPage = await newStaffPage(staffContext, baseURL);
      await staffPage.goto('/work/standards?distribution=' + distributionId + '&storeId=' + DEV_STORE_ID);
      await expect(staffPage.getByRole('heading', { name: seed.storeA.name })).toBeVisible();
      await expect(staffPage.getByText(title)).toBeVisible();
      await expect(staffPage.getByText(pinnedBody)).toBeVisible();
      await expect(staffPage.getByText('효력 시작 예약')).toBeVisible();
      await expect(staffPage.getByText('수신 확인은 이 배포 내용을 읽었다는 기록입니다')).toBeVisible();
      await expect(staffPage.getByText('수행 결과와 기준 승인 상태는 별도로 관리하며 자동 차단 권한은 바뀌지 않습니다')).toBeVisible();

      await staffPage.getByText('기준의 일정과 식별 정보').click();
      await expect(staffPage.getByText(beforeAck.contentSha256)).toBeVisible();
      await expectNoHorizontalOverflow(staffPage);
      const staffReadability = await measureReadability(staffPage);
      expect(staffReadability.checked).toBeGreaterThan(10);
      expect(staffReadability.unreadable).toEqual([]);
      await saveJsonEvidence(testInfo, 'staff-readability', staffReadability);
      await saveMobileScreenshot(staffPage, testInfo, 'hq02-staff-inbox-mobile.png');

      const receipt = await acknowledgeDistribution(staffPage, distributionId!, DEV_STORE_ID, beforeAck.contentSha256);
      expect(receipt.actorId).toBe(HQ02_STAFF_ACTOR_ID);
      expect(receipt.membershipStoreId).toBe(DEV_STORE_ID);

      const replay = await replayAcknowledgement(staffPage, baseURL, distributionId!, DEV_STORE_ID, beforeAck.contentSha256);
      expect(replay).toEqual(receipt);

      await staffPage.reload();
      await expect(staffPage.getByText('내 수신 확인 기록 있음')).toBeVisible();
      await expect(staffPage.getByRole('button', { name: '내 수신 확인 기록' })).toHaveCount(0);
    } finally {
      await staffContext.close();
    }

    const afterStaffAck = probeHq02(distributionId!);
    expect(afterStaffAck.receiptCount).toBe(1);
    expect(afterStaffAck.confirmedStores).toBe(1);
    expect(afterStaffAck.unconfirmedStores).toBe(1);
    expect(afterStaffAck.operationSessionCount).toBe(0);
    expect(afterStaffAck.standardConfirmationCount).toBe(0);
    expect(afterStaffAck.targets.find((target) => target.storeId === DEV_STORE_ID)?.receiptState).toBe('confirmed');
    expect(afterStaffAck.targets.find((target) => target.storeId === HQ02_STORE_B_ID)?.receiptState).toBe('unconfirmed');
    expect(afterStaffAck.targets.find((target) => target.storeId === DEV_STORE_ID)?.myStaffReceipt?.actorId).toBe(HQ02_STAFF_ACTOR_ID);
    expect(afterStaffAck.targets.find((target) => target.storeId === DEV_STORE_ID)?.myManagerReceipt).toBeNull();

    const managerContext = await browser.newContext({ baseURL, viewport: { width: 375, height: 812 } });
    try {
      const managerPage = await newManagerPage(managerContext, baseURL);
      await managerPage.goto('/notifications/standards?distribution=' + distributionId + '&storeId=' + DEV_STORE_ID);
      await expect(managerPage.getByRole('heading', { name: seed.storeA.name })).toBeVisible();
      await expect(managerPage.getByText(title)).toBeVisible();
      await expect(managerPage.getByText(pinnedBody)).toBeVisible();
      await expect(managerPage.getByText('다른 구성원의 수신 확인 기록 있음')).toBeVisible();
      await expect(managerPage.getByText('수신 확인은 이 배포 내용을 읽었다는 기록입니다')).toBeVisible();
      await expectForeignStoreDenied(managerPage, distributionId!, HQ02_STORE_B_ID);
      await expectNoHorizontalOverflow(managerPage);
      const managerReadability = await measureReadability(managerPage);
      expect(managerReadability.checked).toBeGreaterThan(10);
      expect(managerReadability.unreadable).toEqual([]);
      await saveJsonEvidence(testInfo, 'manager-readability', managerReadability);
      await saveMobileScreenshot(managerPage, testInfo, 'hq02-manager-inbox-mobile.png');

      const managerReceipt = await acknowledgeDistribution(managerPage, distributionId!, DEV_STORE_ID, beforeAck.contentSha256, {
        actorId: HQ02_MANAGER_ACTOR_ID,
        role: 'store_manager',
      });
      expect(managerReceipt.actorId).toBe(HQ02_MANAGER_ACTOR_ID);
      expect(managerReceipt.actorId).not.toBe(HQ02_STAFF_ACTOR_ID);
      expect(managerReceipt.actorRole).toBe('store_manager');
      expect(managerReceipt.membershipStoreId).toBe(DEV_STORE_ID);
    } finally {
      await managerContext.close();
    }

    const afterAck = probeHq02(distributionId!);
    expect(afterAck.receiptCount).toBe(2);
    expect(afterAck.confirmedStores).toBe(1);
    expect(afterAck.unconfirmedStores).toBe(1);
    expect(afterAck.operationSessionCount).toBe(0);
    expect(afterAck.standardConfirmationCount).toBe(0);
    const storeATarget = afterAck.targets.find((target) => target.storeId === DEV_STORE_ID);
    expect(storeATarget?.receiptState).toBe('confirmed');
    expect(storeATarget?.confirmationCount).toBe(2);
    expect(storeATarget?.myStaffReceipt?.actorId).toBe(HQ02_STAFF_ACTOR_ID);
    expect(storeATarget?.myManagerReceipt?.actorId).toBe(HQ02_MANAGER_ACTOR_ID);
    expect(storeATarget?.myManagerReceipt?.actorRole).toBe('store_manager');
    expect(afterAck.targets.find((target) => target.storeId === HQ02_STORE_B_ID)?.receiptState).toBe('unconfirmed');

    await page.goto('/ops/distributions');
    await expect(page.getByText('통지 대상 2곳 · 수신 확인 1곳 · 미확인 1곳')).toBeVisible();
    await expect(page.getByText('일부 매장만 수신 확인')).toBeVisible();
    await expect(page.getByText('수행 완료')).toHaveCount(0);

    await page.goto('/ops/distributions?distribution=' + distributionId);
    await expect(page.getByText(title)).toBeVisible();
    await expect(page.getByText(pinnedBody)).toBeVisible();
    await page.getByText('기준의 일정과 식별 정보').click();
    await expect(page.getByText(beforeAck.contentSha256)).toBeVisible();
    const recipients = page.getByRole('region', { name: '통지 대상과 수신 확인' });
    await expect(recipients.getByRole('heading', { name: seed.storeA.name, exact: true })).toBeVisible();
    await expect(recipients.getByRole('heading', { name: seed.storeB.name, exact: true })).toBeVisible();
    await expect(page.getByText('수신 확인 기록 있음')).toBeVisible();
    await expect(page.getByText('수신 확인 기록 없음')).toBeVisible();

    revokeHq02Staff();
    const revokedContext = await browser.newContext({ baseURL });
    try {
      const revokedPage = await newStaffPage(revokedContext, baseURL);
      await expectReplayDeniedAfterRevocation(revokedPage, baseURL, distributionId!, DEV_STORE_ID, beforeAck.contentSha256);
    } finally {
      await revokedContext.close();
      restoreHq02Staff();
    }

    const afterRevocation = probeHq02(distributionId!);
    expect(afterRevocation.receiptCount).toBe(2);
    expect(afterRevocation.targets.find((target) => target.storeId === DEV_STORE_ID)?.firstReceipt?.actorId).toBe(HQ02_STAFF_ACTOR_ID);
    await saveJsonEvidence(testInfo, 'final-database-proof', afterRevocation);
  });
});
