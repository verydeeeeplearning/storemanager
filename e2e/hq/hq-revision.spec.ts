import { expect, test, type Page, type TestInfo } from '@playwright/test';
import { spawnSync } from 'node:child_process';
import { measureReadability } from '../fixtures/readable';
import {
  futureKstDateTimeLocal, issueStaffSession, saveJsonEvidence, expectNoHorizontalOverflow,
} from './hq02-distribution-helper';
import {
  chooseInspectionStore, expectPinnedInstructions, openInspectionFromStaffWork,
} from './hq03-execution-steps';
import { issueStaffBSession } from './hq04-staff-b-helper';

type Store = { id: string; name: string };
type Publication = {
  draftId: string; templateId: string; templateVersion: number; distributionId: string;
  contentSha256: string; effectiveFrom: string;
  stores: { storeId: string; layer: string; contentSha256: string; overridden: boolean }[];
};
type Proof = {
  declarations: { template_id: string; store_id: string | null; version: number; content_sha256: string }[];
  items: { template_id: string; template_version: number; item_id: string; label: string }[];
  sessions: { session_id: string; store_id: string; template_version: number; template_sha256: string; lifecycle: string; template_snapshot: unknown }[];
  evidence: { session_id: string; evidence_id: string }[];
  publications: { draft_id: string; receipt: Publication }[];
  relationships: { store_id: string; old_session_id: string; new_session_id: string; reason: string }[];
};
function local<T>(command: 'prepare' | 'probe'): T {
  const result = spawnSync('uv', ['run', '--frozen', '--no-sync', 'python', 'scripts/e2e/hq_revision_probe.py', command],
    { cwd: process.cwd(), encoding: 'utf8' });
  expect(result.status, result.stderr || result.error?.message).toBe(0);
  return JSON.parse(result.stdout) as T;
}
const historicalTime = (year: number) => `${year}-01-01T09:00`;
async function save(page: Page, expectedBase: number) {
  const posted = page.waitForResponse((response) => response.url().endsWith('/api/operation-standards/drafts') && response.request().method() === 'POST');
  await page.getByRole('button', { name: '초안 저장', exact: true }).click();
  const response = await posted;
  expect(response.status(), await response.text()).toBe(201);
  expect(response.request().postDataJSON().expectedBaseVersion).toBe(expectedBase);
  return response.json();
}
async function publish(page: Page, at: string, targets: Store[], version: number): Promise<Publication> {
  await page.getByLabel('발효 시각(한국 표준시)', { exact: true }).fill(at);
  for (const store of targets) await page.getByRole('checkbox', { name: store.name, exact: true }).check();
  await page.getByRole('button', { name: '저장한 초안의 적용 범위 검토', exact: true }).click();
  await expect(page.getByRole('heading', { name: '3. 검토한 기준 발행', exact: true })).toBeVisible();
  await page.getByRole('checkbox', { name: '발효 시각, 매장별 적용 기준과 수신 대상을 확인했습니다.' }).check();
  const posted = page.waitForResponse((response) => response.url().endsWith('/publish') && response.request().method() === 'POST');
  await page.getByRole('button', { name: '검토한 기준 발행', exact: true }).click();
  const response = await posted;
  expect(response.status(), await response.text()).toBe(200);
  const receipt = await response.json() as Publication;
  expect(receipt.templateVersion).toBe(version);
  await expect(page.getByRole('heading', { name: '발행 기록 확인', exact: true })).toBeVisible();
  return receipt;
}
async function selectTarget(page: Page, store: Store | null) {
  await page.goto('/ops/standards');
  await page.getByText('기존 기준 개정·매장 예외·과거 내용 복원', { exact: true }).click();
  await page.getByRole('combobox', { name: '새 초안 대상', exact: true }).selectOption(store?.id ?? '');
  await page.getByRole('button', { name: '선택한 대상의 기준 불러오기', exact: true }).click();
  await expect(page.getByRole('button', { name: '현재 적용 내용 선택', exact: true })).toBeVisible();
}
async function copySource(page: Page) {
  await page.getByRole('button', { name: '이 내용으로 새 버전 초안 작성', exact: true }).click();
  await expect(page.getByLabel('항목 1 이름', { exact: true })).not.toHaveValue('');
}
async function mobileProof(page: Page, info: TestInfo, name: string) {
  await page.setViewportSize({ width: 375, height: 812 });
  await expectNoHorizontalOverflow(page);
  const result = await measureReadability(page);
  expect(result.checked).toBeGreaterThan(10);
  expect(result.unreadable).toEqual([]);
  await saveJsonEvidence(info, `${name}-readability`, result);
  await page.screenshot({ path: info.outputPath(`${name}.png`), fullPage: true });
}

async function createAndOpen(page: Page, info: TestInfo, store: Store, first: Publication,
  items: { itemId: string; label: string }[], actorId: string) {
  await chooseInspectionStore(page, store.name);
  const form = page.getByRole('region', { name: '기준으로 점검 만들기' });
  await form.getByRole('combobox', { name: '점검 종류', exact: true }).selectOption('open');
  await expect(form.getByRole('region', { name: '새 점검에 적용할 기준' })).toBeVisible();
  await form.getByLabel('영업일', { exact: true }).fill(futureKstDateTimeLocal(0).slice(0, 10));
  await form.getByLabel('마감 시각 (현재 기기의 시간대)', { exact: true }).fill(futureKstDateTimeLocal(120));
  for (const item of items) await form.getByRole('combobox', { name: `${item.label} 담당자`, exact: true }).selectOption(actorId);
  await form.getByLabel('매장·기준 버전·항목·담당자와 마감 시각을 확인했습니다.', { exact: true }).check();
  const created = page.waitForResponse((response) => response.url().endsWith('/api/operations/sessions') && response.request().method() === 'POST');
  await form.getByRole('button', { name: '이 기준으로 점검 생성', exact: true }).click();
  expect((await created).status()).toBe(201);
  const link = form.getByRole('link', { name: '생성한 점검 열기', exact: true });
  await expect(link).toBeVisible();
  const href = (await link.getAttribute('href'))!;
  const id = href.split('/').at(-1)!;
  await link.click();
  await expect(page).toHaveURL(new RegExp(`/ops/sessions/${id}$`));
  await expectPinnedInstructions(page, `template:${first.templateId}@${first.templateVersion}`, first.contentSha256, items.map((item) => item.label));
  const opened = page.waitForResponse((response) => response.url().includes(`/sessions/${id}/open?`) && response.request().method() === 'POST');
  await page.getByRole('button', { name: '점검 시작', exact: true }).click();
  expect((await opened).status()).toBe(200);
  await expect(page.getByRole('status').filter({ hasText: '진행 중' })).toBeVisible();
  const recovered = await page.request.get(`/api/operations/sessions/${id}?storeId=${store.id}`);
  expect(recovered.status()).toBe(200);
  const current = await recovered.json();
  expect(current.data).toMatchObject({ sessionId: id, lifecycle: 'open', templateSha256: first.contentSha256 });
  await saveJsonEvidence(info, 's1-opened-readback', current);
  return id;
}

async function addAcknowledgement(page: Page, index: number, label: string) {
  await page.getByRole('button', { name: '점검 항목 추가', exact: true }).click();
  await page.getByLabel(`항목 ${index} 이름`, { exact: true }).fill(label);
  await page.getByRole('combobox', { name: `항목 ${index} 담당 역할`, exact: true }).selectOption('staff');
  await page.getByLabel(`항목 ${index} 제출기한(기준 시각 대비 분)`, { exact: true }).fill('30');
  await page.getByRole('combobox', { name: `항목 ${index} 미제출 중요도`, exact: true }).selectOption('warning');
  await page.getByRole('combobox', { name: `항목 ${index} 완료 증빙`, exact: true }).selectOption('acknowledgment');
  await page.getByRole('combobox', { name: `항목 ${index} 정보 분류`, exact: true }).selectOption('internal');
}

async function acknowledge(page: Page, sessionId: string, label: string) {
  const item = page.locator('.gate-row').filter({ has: page.getByText(label, { exact: true }) });
  const posted = page.waitForResponse((response) => response.url().includes(`/sessions/${sessionId}/items/`)
    && response.url().includes('/evidence') && response.request().method() === 'POST');
  await item.getByRole('button', { name: '확인했습니다', exact: true }).click();
  expect((await posted).status()).toBe(200);
  await expect(item.getByText(/완료/)).toBeVisible();
}

test('실제 화면으로 기준 개정·매장 예외·미래 head·과거 복원과 keep 기록 보존을 확인한다', async ({ page, browser, baseURL }, info) => {
  test.setTimeout(600_000);
  const setup = local<{ ownerActorId: string; staffActorId: string; storeA: Store; storeB: Store; storeC: Store }>('prepare');
  const login = await page.request.post('/api/test/session', { data: { email: setup.ownerActorId, role: 'owner', secret: 'local-only' } });
  expect(login.status()).toBe(200);
  let first!: Publication;
  let draftBody: { items: { itemId: string; label: string }[] };
  await test.step('빈 화면에서 본사 v1의 두 항목을 작성하고 발행한다', async () => {
    await page.goto('/ops/standards');
    await page.getByRole('combobox', { name: '운영일', exact: true }).selectOption('daily');
    for (const index of [1, 2]) {
      await page.getByRole('button', { name: '점검 항목 추가', exact: true }).click();
      await page.getByLabel(`항목 ${index} 이름`, { exact: true }).fill(`원본 점검 ${index}`);
      await page.getByRole('combobox', { name: `항목 ${index} 담당 역할`, exact: true }).selectOption('staff');
      await page.getByLabel(`항목 ${index} 제출기한(기준 시각 대비 분)`, { exact: true }).fill('30');
      await page.getByRole('combobox', { name: `항목 ${index} 미제출 중요도`, exact: true }).selectOption('warning');
      await page.getByRole('combobox', { name: `항목 ${index} 완료 증빙`, exact: true }).selectOption('acknowledgment');
      await page.getByRole('combobox', { name: `항목 ${index} 정보 분류`, exact: true }).selectOption('internal');
      await page.getByLabel(`항목 ${index} 기준 설명(선택)`, { exact: true }).fill(`순서와 본문을 보존할 원본 ${index}`);
    }
    draftBody = (await save(page, 0)).body;
    first = await publish(page, historicalTime(2000), [setup.storeA, setup.storeB], 1);
  });
  const staffContext = await browser.newContext({ baseURL, timezoneId: 'Asia/Seoul', viewport: { width: 375, height: 812 } });
  const staff = await staffContext.newPage();
  try {
    await issueStaffSession(staff, baseURL);
    const sessionId = await createAndOpen(page, info, setup.storeA, first, draftBody!.items, setup.staffActorId);
    await openInspectionFromStaffWork(staff, { storeId: setup.storeA.id, sessionId }, info);
    const item = staff.locator('.gate-row').filter({ has: staff.getByText('원본 점검 1', { exact: true }) });
    const submitted = staff.waitForResponse((response) => response.url().includes(`/sessions/${sessionId}/items/`) && response.url().includes('/evidence') && response.request().method() === 'POST');
    await item.getByRole('button', { name: '확인했습니다', exact: true }).click();
    expect((await submitted).status()).toBe(200);
    await expect(item.getByText(/완료/)).toBeVisible();
    const before = local<Proof>('probe');
    expect(before.evidence).toHaveLength(1);
    let second!: Publication;
    await test.step('v1 원문을 복사해 v2를 발행하고 기존 pin과 증빙을 보존한다', async () => {
      await selectTarget(page, null);
      await copySource(page);
      await page.getByLabel('항목 1 이름', { exact: true }).fill('개정 점검 1');
      await save(page, 1);
      second = await publish(page, historicalTime(2001), [setup.storeB], 2);
      const after = local<Proof>('probe');
      expect(after.sessions).toEqual(before.sessions);
      expect(after.evidence).toEqual(before.evidence);
      expect(after.declarations.find((row) => row.version === 1)).toEqual(before.declarations[0]);
      await mobileProof(page, info, 'revision-v2');
      await staff.reload();
      await expect(staff.getByRole('region', { name: '이 점검에 고정된 기준' }).getByRole('heading', { level: 4 })).toHaveText(['원본 점검 1', '원본 점검 2']);
    });
    let exception!: Publication;
    await test.step('상속 중인 A에 base 0의 매장 예외를 발행한다', async () => {
      await selectTarget(page, setup.storeA);
      await expect(page.getByText('선택한 대상에 발행한 기준이 없습니다.', { exact: true })).toBeVisible();
      await copySource(page);
      await page.getByLabel('항목 1 이름', { exact: true }).fill('A 매장 예외 점검');
      const saved = await save(page, 0);
      expect(saved.storeId).toBe(setup.storeA.id);
      exception = await publish(page, historicalTime(2002), [setup.storeA], 1);
      expect(exception.templateId).not.toBe(first.templateId);
      expect(exception.stores).toHaveLength(1);
      await mobileProof(page, info, 'store-exception');
    });
    await test.step('미래 v3과 현재 v2를 구분하고 과거 v1 본문을 v4로 복원한다', async () => {
      await selectTarget(page, null);
      await copySource(page);
      await page.getByLabel('항목 1 이름', { exact: true }).fill('미래 예약 점검');
      await save(page, 2);
      await publish(page, historicalTime(2099), [setup.storeB], 3);
      await selectTarget(page, null);
      await expect(page.getByText('현재 적용 기준: 본사 공통 기준 · 버전 2', { exact: true })).toBeVisible();
      await expect(page.getByText(/^최고 발행 기준: 버전 3 · 발효 예정/)).toBeVisible();
      await page.getByLabel('복원할 원본 기준 ID', { exact: true }).fill(first.templateId);
      await page.getByLabel('복원할 원본 버전', { exact: true }).fill('1');
      await page.getByRole('button', { name: '과거 원본 불러오기', exact: true }).click();
      await expect(page.getByText('선택한 원본: 본사 공통 기준 · 버전 1', { exact: true })).toBeVisible();
      await copySource(page);
      await expect(page.getByLabel('항목 1 이름', { exact: true })).toHaveValue('원본 점검 1');
      await save(page, 3);
      const restored = await publish(page, historicalTime(1999), [setup.storeB], 4);
      expect(restored.contentSha256).not.toBe(first.contentSha256);
      await page.reload();
      await expect(page.getByRole('heading', { name: '발행 기록 확인', exact: true })).toBeVisible();
      await selectTarget(page, null);
      await expect(page.getByText('현재 적용 기준: 본사 공통 기준 · 버전 2', { exact: true })).toBeVisible();
      await expect(page.getByText(/^최고 발행 기준: 버전 4/)).toBeVisible();
      const current = await page.request.get('/api/operation-standards/head?operationKind=open');
      expect((await current.json()).effective.declaration.contentSha256).toBe(second.contentSha256);
      await mobileProof(page, info, 'historical-restoration');
    });
    await test.step('새 현재 v5를 발행해도 A 예외와 수신 대상 밖 C의 상속 의미를 유지한다', async () => {
      await copySource(page);
      await save(page, 4);
      const fifth = await publish(page, historicalTime(2003), [setup.storeB], 5);
      expect(fifth.stores.find((row) => row.storeId === setup.storeA.id)).toMatchObject({ layer: 'store', overridden: true, contentSha256: exception.contentSha256 });
      for (const store of [setup.storeB, setup.storeC]) {
        const response = await page.request.get(`/api/operation-standards/head?operationKind=open&storeId=${store.id}`);
        expect(response.status()).toBe(200);
        expect((await response.json()).effective.declaration.contentSha256).toBe(fifth.contentSha256);
      }
      const final = local<Proof>('probe');
      expect(final.evidence).toEqual(before.evidence);
      expect(final.sessions).toEqual(before.sessions);
      expect(final.declarations).toHaveLength(6);
      expect(final.publications).toHaveLength(6);
      const firstItems = final.items.filter((row) => row.template_id === first.templateId && row.template_version === 1);
      const restoredItems = final.items.filter((row) => row.template_id === first.templateId && row.template_version === 4);
      expect(restoredItems.map(({ item_id, label }) => ({ item_id, label }))).toEqual(firstItems.map(({ item_id, label }) => ({ item_id, label })));
      await saveJsonEvidence(info, 's1-database-proof', final);
      await expect((await staff.request.get('/api/operation-standards/head?operationKind=open')).status()).toBe(403);
    });
  } finally { await staffContext.close(); }
});

test('진행 중 두 매장 점검을 검토한 새 기준으로 전환하고 직원이 새 점검을 수행한다', async ({ page, browser, baseURL }, info) => {
  test.setTimeout(600_000);
  const setup = local<{ ownerActorId: string; staffActorId: string; staffB: { actorId: string }; storeA: Store; storeB: Store; storeC: Store }>('prepare');
  expect((await page.request.post('/api/test/session', { data: { email: setup.ownerActorId, role: 'owner', secret: 'local-only' } })).status()).toBe(200);
  await page.goto('/ops/standards');
  await page.getByRole('combobox', { name: '운영일', exact: true }).selectOption('daily');
  await addAcknowledgement(page, 1, '이전 첫 확인');
  await addAcknowledgement(page, 2, '이전 두 번째 확인');
  const original = await save(page, 0);
  const first = await publish(page, historicalTime(2000), [setup.storeA, setup.storeB], 1);
  const contexts = await Promise.all([0, 1].map(() => browser.newContext({ baseURL, timezoneId: 'Asia/Seoul', viewport: { width: 375, height: 812 } })));
  const staffPages = await Promise.all(contexts.map((context) => context.newPage()));
  const people = [
    { store: setup.storeA, actorId: setup.staffActorId, page: staffPages[0], oldId: '' },
    { store: setup.storeB, actorId: setup.staffB.actorId, page: staffPages[1], oldId: '' },
  ];
  try {
    await issueStaffSession(staffPages[0], baseURL); await issueStaffBSession(staffPages[1], baseURL);
    await test.step('각 매장 점검을 실제 화면에서 만들고 기존 증빙을 남긴다', async () => {
      for (const person of people) person.oldId = await createAndOpen(page, info, person.store, first, original.body.items, person.actorId);
      await openInspectionFromStaffWork(staffPages[0], { storeId: setup.storeA.id, sessionId: people[0].oldId }, info);
      await acknowledge(staffPages[0], people[0].oldId, '이전 첫 확인');
    });
    const before = local<Proof>('probe');
    expect(before.sessions).toHaveLength(2); expect(before.evidence).toHaveLength(1);
    await selectTarget(page, null); await copySource(page);
    await page.getByLabel('항목 1 이름', { exact: true }).fill('개정 첫 확인');
    await addAcknowledgement(page, 3, '추가한 안전 확인');
    const next = await save(page, 1);
    await page.getByLabel('발효 시각(한국 표준시)', { exact: true }).fill(historicalTime(2001));
    await page.getByRole('checkbox', { name: setup.storeA.name, exact: true }).check();
    const initialReview = page.waitForResponse((response) => response.url().endsWith('/reviews') && response.request().method() === 'POST');
    await page.getByRole('button', { name: '저장한 초안의 적용 범위 검토', exact: true }).click();
    const observed = await (await initialReview).json();
    expect(observed.sessionImpacts.map((item: { sessionId: string }) => item.sessionId).sort()).toEqual(people.map((item) => item.oldId).sort());
    await page.getByRole('button', { name: '새 기준으로 전환할 점검 검토', exact: true }).click();
    for (const person of people) for (const item of next.body.items) {
      await page.getByRole('combobox', { name: `${person.store.name} ${item.label} 새 담당자`, exact: true }).selectOption(person.actorId);
    }
    const reason = '영업 중 안전 확인 항목을 추가하여 새 기준으로 다시 수행';
    await page.getByLabel('전환 사유', { exact: true }).fill(reason);
    await page.getByRole('button', { name: '선택한 담당자로 전환 다시 검토', exact: true }).click();
    await expect(page.getByText(`확정할 전환 사유: ${reason}`, { exact: true })).toBeVisible();
    await mobileProof(page, info, 's2-reviewed-impact');

    type Switched = Publication & { cancelledSessionIds: string[]; replacementSessions: { storeId: string; oldSessionId: string; newSessionId: string }[] };
    let committed!: Switched; let firstCommand = '';
    const publishPath = `**/api/operation-standards/drafts/${next.draftId}/publish`;
    await page.route(publishPath, async (route) => {
      firstCommand = route.request().postData()!;
      const response = await route.fetch(); expect(response.status()).toBe(200);
      committed = await response.json() as Switched;
      await route.abort('failed');
    });
    await test.step('실제 commit 뒤 응답을 유실시키고 동일 요청으로 한 결과를 복구한다', async () => {
      await page.getByRole('checkbox', { name: '발효 시각, 매장별 적용 기준과 수신 대상을 확인했습니다.' }).check();
      await page.getByRole('button', { name: '검토한 기준 발행', exact: true }).click();
      const retry = page.getByRole('button', { name: '같은 발행 요청의 결과 다시 확인', exact: true });
      await expect(retry).toBeVisible();
      await page.unroute(publishPath);
      const replay = page.waitForResponse((response) => response.url().endsWith('/publish') && response.request().method() === 'POST');
      await retry.click(); const recovered = await replay;
      expect(recovered.request().postData()).toBe(firstCommand);
      expect(await recovered.json()).toEqual(committed);
      expect(committed.replacementSessions).toHaveLength(2);
      const result = local<Proof>('probe');
      expect(result.relationships).toHaveLength(2);
      expect(result.sessions.filter((item) => item.lifecycle === 'cancelled')).toHaveLength(2);
      expect(result.sessions.filter((item) => item.lifecycle === 'scheduled')).toHaveLength(2);
      expect(result.evidence).toEqual(before.evidence);
      expect(result.publications).toHaveLength(2);
      await saveJsonEvidence(info, 's2-atomic-switch-proof', result);
    });

    await chooseInspectionStore(page, setup.storeA.name);
    await test.step('다른 매장 링크는 명시 선택 후 헤더와 본문을 일치시키고 구·신 점검을 연결한다', async () => {
      for (const person of [...people].reverse()) {
        const replacement = committed.replacementSessions.find((item) => item.storeId === person.store.id)!;
        await page.goto(`/ops/standards?draft=${next.draftId}`);
        const href = `/ops/sessions/${replacement.newSessionId}?storeId=${person.store.id}`;
        await page.locator(`a[href="${href}"]`).click();
        const gate = page.getByRole('region', { name: '점검 매장 확인', exact: true });
        await expect(gate).toBeVisible();
        await expect(page.getByRole('region', { name: '점검 항목', exact: true })).toHaveCount(0);
        await gate.getByRole('button', { name: `${person.store.name} 선택 후 점검 열기`, exact: true }).click();
        await expect(page.locator('.pos-storepick-current')).toContainText(person.store.name);
        await expectPinnedInstructions(page, `template:${committed.templateId}@2`, committed.contentSha256, next.body.items.map((item: { label: string }) => item.label));
        await page.getByRole('link', { name: '이전 점검 기록 보기', exact: true }).click();
        await expect(page.getByRole('status').filter({ hasText: '취소됨' })).toBeVisible();
        await expect(page.getByRole('button', { name: '확인했습니다', exact: true })).toHaveCount(0);
        await page.getByRole('link', { name: '전환된 새 점검 보기', exact: true }).click();
        const opened = page.waitForResponse((response) => response.url().includes(`/sessions/${replacement.newSessionId}/open?`) && response.request().method() === 'POST');
        await page.getByRole('button', { name: '점검 시작', exact: true }).click();
        expect((await opened).status()).toBe(200);
        await expect(page.getByRole('status').filter({ hasText: '진행 중' })).toBeVisible();
      }
    });
    await test.step('두 직원이 각자의 업무 목록에서 새 점검을 찾아 수행하고 본사가 결과를 확인한다', async () => {
      for (const person of people) {
        const replacement = committed.replacementSessions.find((item) => item.storeId === person.store.id)!;
        await openInspectionFromStaffWork(person.page, { storeId: person.store.id, sessionId: replacement.newSessionId }, info);
        await expect(person.page.getByRole('link', { name: '이전 점검 기록 보기', exact: true })).toHaveAttribute('href', `/work/inspections/${person.oldId}?storeId=${person.store.id}`);
        for (const item of next.body.items) await acknowledge(person.page, replacement.newSessionId, item.label);
        await mobileProof(person.page, info, `s2-staff-${person.store.id}`);
        const other = committed.replacementSessions.find((item) => item.storeId !== person.store.id)!;
        expect((await person.page.request.get(`/api/operations/sessions/${other.newSessionId}?storeId=${other.storeId}`)).status()).toBe(403);
      }
      const result = local<Proof>('probe');
      expect(result.evidence).toHaveLength(7);
      for (const originalSession of before.sessions) {
        const old = result.sessions.find((item) => item.session_id === originalSession.session_id)!;
        expect(old.template_snapshot).toEqual(originalSession.template_snapshot);
        expect(old.template_sha256).toBe(originalSession.template_sha256);
        expect(old.lifecycle).toBe('cancelled');
      }
      for (const replacement of committed.replacementSessions) {
        await page.goto(`/ops/sessions/${replacement.newSessionId}?storeId=${replacement.storeId}`);
        const gate = page.getByRole('button', { name: `${people.find((person) => person.store.id === replacement.storeId)!.store.name} 선택 후 점검 열기`, exact: true });
        if (await gate.isVisible()) await gate.click();
        await expect(page.getByRole('button', { name: '점검 종료', exact: true })).toBeEnabled();
      }
      await saveJsonEvidence(info, 's2-final-evidence-preservation', result);
    });
  } finally { await Promise.all(contexts.map((context) => context.close())); }
});
