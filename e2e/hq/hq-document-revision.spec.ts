import { expect, test } from '@playwright/test';
import { spawnSync } from 'node:child_process';
import { prepareHq02, futureKstDateTimeLocal, expectNoHorizontalOverflow, issueStaffSession,
  acknowledgeDistribution, HQ02_STAFF_ACTOR_ID, saveJsonEvidence } from './hq02-distribution-helper';
import { issueStaffBSession, prepareHq04StaffB } from './hq04-staff-b-helper';
import { createAndStartInspectionFromCurrentDeclaration, completeAssignedAcknowledgement,
  chooseInspectionStore, closeInspectionSession } from './hq03-execution-steps';
import { measureReadability } from '../fixtures/readable';

function processDocuments() {
  const result = spawnSync('uv', ['run', '--frozen', '--no-sync', 'python', 'scripts/e2e/process_document_revision_fixture.py'], {
    encoding: 'utf8', env: { ...process.env, STOREOS_DOCUMENT_REVIEW_FIXTURE: '1' },
  });
  expect(result.status, result.stdout + result.stderr).toBe(0);
  return JSON.parse(result.stdout);
}

test('문서 개정 재검토에서 새 기준 발행과 두 매장 별도 직원 수행까지 이어진다', async ({ browser, page, baseURL }, info) => {
  test.setTimeout(240000);
  const setup = prepareHq02();
  const staffB = prepareHq04StaffB();
  await page.goto('/ops/standards');
  await page.getByRole('combobox', { name: '운영일', exact: true }).selectOption('daily');
  await page.getByRole('button', { name: '점검 항목 추가', exact: true }).click();
  await page.getByLabel('항목 1 이름', { exact: true }).fill('문서 출처 냉장고 점검');
  await page.getByRole('combobox', { name: '항목 1 담당 역할', exact: true }).selectOption('staff');
  await page.getByLabel('항목 1 제출기한(기준 시각 대비 분)', { exact: true }).fill('30');
  await page.getByRole('combobox', { name: '항목 1 미제출 중요도', exact: true }).selectOption('warning');
  await page.getByRole('combobox', { name: '항목 1 완료 증빙', exact: true }).selectOption('acknowledgment');
  await page.getByRole('combobox', { name: '항목 1 정보 분류', exact: true }).selectOption('internal');
  await page.getByRole('textbox', { name: '항목 1 기준 설명(선택)', exact: true }).fill('냉장고 온도 4도 확인');

  async function publish() {
    await page.getByRole('button', { name: '초안 저장', exact: true }).click();
    await page.getByLabel('발효 시각(한국 표준시)', { exact: true }).fill(futureKstDateTimeLocal(-1));
    await page.getByRole('checkbox', { name: setup.storeA.name, exact: true }).check();
    await page.getByRole('checkbox', { name: setup.storeB.name, exact: true }).check();
    await page.getByRole('button', { name: '저장한 초안의 적용 범위 검토', exact: true }).click();
    await page.getByRole('checkbox', { name: '발효 시각, 매장별 적용 기준과 수신 대상을 확인했습니다.' }).check();
    await page.getByRole('button', { name: '검토한 기준 발행', exact: true }).click();
    await expect(page.getByRole('heading', { name: '발행 기록 확인' })).toBeVisible();
    const link = page.getByRole('link', { name: '배포 내용과 매장별 수신 확인 보기', exact: true });
    return new URL((await link.getAttribute('href'))!, page.url()).searchParams.get('distribution')!;
  }
  await publish();
  await page.getByRole('link', { name: '문서 출처 연결·개정 재검토' }).click();
  await expect(page.getByRole('heading', { name: '문서 개정 재검토', exact: true })).toBeVisible();
  for (const [name, text] of [['냉장고-이전.txt', '냉장고 온도 4도 확인'], ['냉장고-개정.txt', '냉장고 온도 5도 확인']]) {
    await page.getByLabel('업로드 문서', { exact: true }).setInputFiles({ name, mimeType: 'text/plain', buffer: Buffer.from(text) });
    await page.getByRole('button', { name: '문서 업로드', exact: true }).click();
    await expect(page.getByRole('status')).toContainText('문서를 접수했습니다.');
    const result = processDocuments();
    expect(result.ingestion.processed).toBe(1);
    await page.getByRole('button', { name: '처리 상태 새로고침' }).click();
    await expect(page.getByRole('status')).toContainText('문서 처리가 끝났습니다.');
  }
  await page.getByRole('button', { name: '발행된 기준 불러오기' }).click();
  const oldOption = await page.getByRole('combobox', { name: '이전 문서', exact: true }).locator('option').filter({ hasText: '냉장고-이전.txt' }).getAttribute('value');
  const newOption = await page.getByRole('combobox', { name: '개정 문서', exact: true }).locator('option').filter({ hasText: '냉장고-개정.txt' }).getAttribute('value');
  await page.getByRole('combobox', { name: '출처 문서', exact: true }).selectOption(oldOption!);
  await page.getByRole('button', { name: '문서 출처 연결', exact: true }).click();
  await expect(page.getByRole('status')).toContainText('문서 출처를 연결했습니다.');
  await page.getByRole('combobox', { name: '이전 문서', exact: true }).selectOption(oldOption!);
  await page.getByRole('combobox', { name: '개정 문서', exact: true }).selectOption(newOption!);
  await page.getByRole('combobox', { name: /^이전 1쪽:/ }).selectOption('0');
  await page.getByRole('checkbox', { name: '문서 범위와 이전·개정 페이지의 대응을 확인했습니다.' }).check();
  await page.getByRole('button', { name: '문서 개정 검토 요청' }).click();
  await expect(page.getByText('개정 영향 확인 대기', { exact: true })).toBeVisible();
  expect(processDocuments().revision_requests_handled).toBe(1);
  await page.getByRole('button', { name: '처리 상태 새로고침' }).click();
  await expect(page.getByText('재검토 대기', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: '이 변경으로 기준 개정', exact: true }).click();
  await page.getByRole('link', { name: '개정 초안 열기', exact: true }).click();
  await page.getByRole('textbox', { name: '항목 1 기준 설명(선택)', exact: true }).fill('냉장고 온도 5도 확인');
  const distributionId = await publish();
  await page.getByRole('link', { name: '문서 출처 연결·개정 재검토' }).click();
  await page.getByLabel('판단 이유', { exact: true }).fill('개정 매뉴얼에 따라 냉장고 확인 기준을 변경했습니다.');
  await page.getByRole('button', { name: '발행한 개정 기준으로 반영 완료', exact: true }).click();
  await expect(page.getByText('개정 기준 반영 완료', { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByText('개정 기준 반영 완료', { exact: true })).toBeVisible();
  await page.setViewportSize({ width: 375, height: 812 });
  await expectNoHorizontalOverflow(page);
  const readable = await measureReadability(page);
  expect(readable.unreadable).toEqual([]);
  await page.screenshot({ path: info.outputPath('document-revision-complete.png'), fullPage: true });

  function proof() {
    const result = spawnSync('uv', ['run', '--frozen', '--no-sync', 'python',
      'scripts/e2e/hq03_execution_probe.py', distributionId], { encoding: 'utf8' });
    expect(result.status, result.stderr).toBe(0);
    return JSON.parse(result.stdout) as { declarationRef: string; contentSha256: string;
      declarationItems: { item_id: string; label: string }[];
      sessions: { lifecycle: string; template_sha256: string; items: { status: string }[] }[] };
  }
  const published = proof();
  expect(published.declarationRef).toMatch(/@2$/);
  const contexts = await Promise.all([browser.newContext({ baseURL }), browser.newContext({ baseURL })]);
  try {
    const people = [
      { page: await contexts[0].newPage(), store: setup.storeA, actor: HQ02_STAFF_ACTOR_ID },
      { page: await contexts[1].newPage(), store: setup.storeB, actor: staffB.actorId },
    ];
    await issueStaffSession(people[0].page, baseURL);
    await issueStaffBSession(people[1].page, baseURL);
    await page.setViewportSize({ width: 1280, height: 900 });
    for (const person of people) {
      await person.page.goto(`/work/standards?distribution=${distributionId}&storeId=${person.store.id}`);
      await expect(person.page.getByText('냉장고 온도 5도 확인', { exact: true })).toBeVisible();
      await acknowledgeDistribution(person.page, distributionId, person.store.id,
        published.contentSha256, { actorId: person.actor, role: 'staff' });
      const sessionId = await createAndStartInspectionFromCurrentDeclaration(page, {
        storeId: person.store.id, storeName: person.store.name, operationKind: 'open',
        businessDate: futureKstDateTimeLocal(0).slice(0, 10), dueLocal: futureKstDateTimeLocal(30),
        declarationRef: published.declarationRef, contentSha256: published.contentSha256,
        assignments: published.declarationItems.map((item) => ({ itemId: item.item_id, label: item.label, assigneeId: person.actor })),
      }, info);
      await person.page.goto(`/work/inspections/${sessionId}?storeId=${person.store.id}`);
      await completeAssignedAcknowledgement(person.page, sessionId, '문서 출처 냉장고 점검', info);
      await chooseInspectionStore(page, person.store.name);
      await page.goto(`/ops/sessions/${sessionId}`);
      await closeInspectionSession(page, sessionId, info);
    }
    const result = proof();
    expect(result.sessions).toHaveLength(2);
    expect(result.sessions.every((session) => session.lifecycle === 'closed'
      && session.template_sha256 === published.contentSha256
      && session.items.every((item) => item.status === 'done'))).toBe(true);
    await saveJsonEvidence(info, 'document-revision-two-store-execution', result);
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
});
