import { expect, test, type Page, type TestInfo } from '@playwright/test';
import { spawnSync } from 'node:child_process';
import { measureReadability } from '../fixtures/readable';
import {
  acknowledgeDistribution, expectNoHorizontalOverflow, futureKstDateTimeLocal,
  issueStaffSession, prepareHq02, probeHq02, saveJsonEvidence, saveMobileScreenshot,
  HQ02_STAFF_ACTOR_ID,
} from './hq02-distribution-helper';
import { issueStaffBSession, prepareHq04StaffB } from './hq04-staff-b-helper';
import {
  chooseInspectionStore, closeInspectionSession, completeAssignedAcknowledgement,
  createAndStartInspectionFromCurrentDeclaration, expectPinnedInstructions,
  expectStaffCannotManageInspection,
} from './hq03-execution-steps';

type ExecutionProbe = {
  distributionId: string; declarationRef: string; contentSha256: string;
  declarationItems: { item_id: string; label: string }[];
  sessions: {
    session_id: string; store_id: string; lifecycle: string; version: number;
    template_sha256: string; snapshot_version: string;
    items: { item_id: string; assignee_id: string; status: string }[];
    evidence: { evidence_id: string; item_id: string; submitted_by: string; kind: string }[];
  }[];
};

function executionProbe(distributionId: string): ExecutionProbe {
  const result = spawnSync('uv', [
    'run', '--frozen', '--no-sync', 'python', 'scripts/e2e/hq03_execution_probe.py', distributionId,
  ], { cwd: process.cwd(), encoding: 'utf8' });
  expect(result.status, result.stderr || result.error?.message).toBe(0);
  return JSON.parse(result.stdout) as ExecutionProbe;
}

async function readability(page: Page, info: TestInfo, label: string) {
  await page.setViewportSize({ width: 375, height: 812 });
  await expectNoHorizontalOverflow(page);
  const result = await measureReadability(page);
  expect(result.checked).toBeGreaterThan(10);
  expect(result.unreadable).toEqual([]);
  await saveJsonEvidence(info, label + '-readability', result);
  await saveMobileScreenshot(page, info, label + '.png');
}

test('본사 작성부터 두 매장 직원 수신·수행과 관리자 마감까지 실제 화면으로 연결한다', async ({ browser, page, baseURL }, info) => {
  test.setTimeout(240_000);
  const setup = prepareHq02();
  const staffB = prepareHq04StaffB();
  const labels = [`HQ03 첫 확인 ${setup.runTag}`, `HQ03 두 번째 확인 ${setup.runTag}`];
  const bodies = [`첫 지시 원문 ${setup.runTag}`, `두 번째 지시 원문 ${setup.runTag}`];
  let distributionId = '';

  await test.step('본사가 빈 초안에서 두 항목을 작성·검토하고 두 매장에 발행한다', async () => {
    await page.goto('/ops/standards');
    await expect(page.getByRole('heading', { name: '본사 점검 기준 작성', exact: true })).toBeVisible();
    await page.getByRole('combobox', { name: '운영일', exact: true }).selectOption('daily');
    for (let index = 0; index < labels.length; index += 1) {
      const name = `항목 ${index + 1}`;
      await page.getByRole('button', { name: '점검 항목 추가', exact: true }).click();
      await page.getByLabel(name + ' 이름', { exact: true }).fill(labels[index]);
      await page.getByRole('combobox', { name: name + ' 담당 역할', exact: true }).selectOption('staff');
      await page.getByLabel(name + ' 제출기한(기준 시각 대비 분)', { exact: true }).fill('30');
      await page.getByRole('combobox', { name: name + ' 미제출 중요도', exact: true }).selectOption('warning');
      await page.getByRole('combobox', { name: name + ' 완료 증빙', exact: true }).selectOption('acknowledgment');
      await page.getByRole('combobox', { name: name + ' 정보 분류', exact: true }).selectOption('internal');
      await page.getByLabel(name + ' 기준 설명(선택)', { exact: true }).fill(bodies[index]);
    }
    await page.getByRole('button', { name: '초안 저장', exact: true }).click();
    await expect(page.getByText('검토 전에 채울 항목:')).toHaveCount(0);
    // Already effective via the same real UI. Do not mutate effectivity in SQL or sleep seven minutes.
    await page.getByLabel('발효 시각(한국 표준시)', { exact: true }).fill(futureKstDateTimeLocal(-1));
    await page.getByRole('checkbox', { name: setup.storeA.name, exact: true }).check();
    await page.getByRole('checkbox', { name: setup.storeB.name, exact: true }).check();
    await page.getByRole('button', { name: '저장한 초안의 적용 범위 검토', exact: true }).click();
    await expect(page.getByRole('list', { name: '발효 시각의 매장별 적용 기준' }).getByText('본사 공통 기준 적용')).toHaveCount(2);
    await page.getByRole('checkbox', { name: '발효 시각, 매장별 적용 기준과 수신 대상을 확인했습니다.' }).check();
    await page.getByRole('button', { name: '검토한 기준 발행', exact: true }).click();
    const publication = page.getByRole('link', { name: '배포 내용과 매장별 수신 확인 보기', exact: true });
    await expect(publication).toBeVisible();
    distributionId = new URL((await publication.getAttribute('href'))!, baseURL).searchParams.get('distribution')!;
    expect(distributionId).toMatch(/^[0-9a-f-]{36}$/);
  });

  const published = executionProbe(distributionId);
  expect(published.sessions).toEqual([]);
  expect(published.declarationItems.map((item) => item.label)).toEqual(labels);
  const staffContexts = await Promise.all([
    browser.newContext({ baseURL, timezoneId: 'Asia/Seoul', viewport: { width: 375, height: 812 } }),
    browser.newContext({ baseURL, timezoneId: 'Asia/Seoul', viewport: { width: 375, height: 812 } }),
  ]);
  const staffPages = await Promise.all(staffContexts.map((context) => context.newPage()));
  const people = [
    { page: staffPages[0], store: setup.storeA, actorId: HQ02_STAFF_ACTOR_ID },
    { page: staffPages[1], store: setup.storeB, actorId: staffB.actorId },
  ];
  const sessions: { sessionId: string; store: typeof setup.storeA; actorId: string; page: Page }[] = [];
  let flowFailed = false;
  try {
    await issueStaffSession(staffPages[0], baseURL);
    await issueStaffBSession(staffPages[1], baseURL);
    await test.step('각 매장의 별도 직원이 기준을 읽고 자신의 수신 확인을 남긴다', async () => {
      for (const person of people) {
        await person.page.goto(`/work/standards?distribution=${distributionId}&storeId=${person.store.id}`);
        for (const body of bodies) await expect(person.page.getByText(body, { exact: true })).toBeVisible();
        const receipt = await acknowledgeDistribution(person.page, distributionId, person.store.id, published.contentSha256, { actorId: person.actorId, role: 'staff' });
        expect(receipt.actorId).toBe(person.actorId);
        expect(receipt.membershipStoreId).toBe(person.store.id);
      }
      const receipts = probeHq02(distributionId);
      expect(receipts.confirmedStores).toBe(2);
      expect(receipts.receiptCount).toBe(2);
      expect(receipts.operationSessionCount).toBe(0);
      await saveJsonEvidence(info, 'hq03-two-staff-receipts', receipts);
    });

    await test.step('본사가 현재 원문과 담당자를 확인하여 각 매장 점검을 만들고 시작한다', async () => {
      const day = futureKstDateTimeLocal(0).slice(0, 10);
      for (const person of people) {
        const sessionId = await createAndStartInspectionFromCurrentDeclaration(page, {
          storeId: person.store.id, storeName: person.store.name, operationKind: 'open', businessDate: day,
          dueLocal: futureKstDateTimeLocal(30), declarationRef: published.declarationRef,
          contentSha256: published.contentSha256,
          assignments: published.declarationItems.map((item) => ({ itemId: item.item_id, label: item.label, assigneeId: person.actorId })),
        }, info);
        sessions.push({ ...person, sessionId });
      }
      expect(new Set(sessions.map((item) => item.sessionId)).size).toBe(2);
    });

    await test.step('직원은 오늘 화면의 자신의 목록에서 점검을 발견하고 수행한다', async () => {
      for (const item of sessions) {
        await item.page.goto('/work');
        const list = item.page.getByRole('region', { name: '내 점검', exact: true });
        const link = list.getByRole('link');
        await expect(link).toHaveCount(1);
        await expect(link).toHaveAttribute('href', `/work/inspections/${item.sessionId}?storeId=${item.store.id}`);
        await link.click();
        await expect(item.page.locator('.staff-shell')).toBeVisible();
        await expect(item.page.locator('.staff-shell a[href^="/ops"]')).toHaveCount(0);
        await expectStaffCannotManageInspection(item.page);
        await expect(item.page.getByRole('button', { name: '점검 시작', exact: true })).toHaveCount(0);
        await expect(item.page.getByRole('button', { name: '점검 종료', exact: true })).toHaveCount(0);
        await expectPinnedInstructions(item.page, published.declarationRef, published.contentSha256, labels);
        await readability(item.page, info, `hq03-staff-${item.store.id}-before`);
        for (const label of labels) await completeAssignedAcknowledgement(item.page, item.sessionId, label, info);
        await item.page.reload();
        await expect(item.page.getByRole('button', { name: '확인했습니다', exact: true })).toHaveCount(0);
        const other = sessions.find((candidate) => candidate.store.id !== item.store.id)!;
        const denied = await item.page.request.get(`/api/operations/sessions/${other.sessionId}?storeId=${other.store.id}`);
        expect(denied.status()).toBe(403);
      }
    });

    await test.step('본사가 각 매장의 실제 수행을 확인하고 마감하며 DB 기록을 대조한다', async () => {
      for (const item of sessions) {
        await page.setViewportSize({ width: 1280, height: 900 });
        await chooseInspectionStore(page, item.store.name);
        await page.goto(`/ops/sessions/${item.sessionId}`);
        await closeInspectionSession(page, item.sessionId, info);
        await readability(page, info, `hq03-closed-${item.store.id}`);
      }
      const result = executionProbe(distributionId);
      expect(result.sessions).toHaveLength(2);
      for (const item of result.sessions) {
        const actor = sessions.find((expected) => expected.store.id === item.store_id)!.actorId;
        expect(item.lifecycle).toBe('closed');
        expect(item.snapshot_version).toBe('1');
        expect(item.template_sha256).toBe(published.contentSha256);
        expect(item.items).toHaveLength(labels.length);
        expect(item.items.every((row) => row.status === 'done' && row.assignee_id === actor)).toBe(true);
        expect(item.evidence).toHaveLength(labels.length);
        expect(item.evidence.every((row) => row.submitted_by === actor && row.kind === 'acknowledgment')).toBe(true);
        expect(new Set(item.evidence.map((row) => row.evidence_id)).size).toBe(labels.length);
      }
      await saveJsonEvidence(info, 'hq03-final-database-proof', result);
    });
  } catch (error) {
    flowFailed = true;
    throw error;
  } finally {
    const cleanup = await Promise.allSettled(staffContexts.map((context) => context.close()));
    if (!flowFailed) {
      for (const result of cleanup) {
        if (result.status === 'rejected') throw result.reason;
      }
    }
  }
});
