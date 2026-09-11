import { expect, type Page, type TestInfo } from '@playwright/test';
import { expectNoHorizontalOverflow, saveJsonEvidence } from './hq02-distribution-helper';

function waitForSessionReadback(page: Page, sessionId: string) {
  return page.waitForResponse((response) =>
    new URL(response.url()).pathname === `/api/operations/sessions/${sessionId}`
      && response.request().method() === 'GET', { timeout: 20_000 });
}

/** Draft steps for root's real HQ01→HQ02→HQ03 browser flow. No work-data seed. */
export async function chooseInspectionStore(page: Page, storeName: string): Promise<void> {
  await page.goto('/ops/checklist-status');
  // StoreSwitcher renders this class and an accessible list named 매장 선택.
  await page.locator('.pos-storepick-current').click();
  await page.getByRole('list', { name:'매장 선택' }).getByText(storeName, { exact:true }).click();
  await expect(page.getByRole('region', { name:'기준으로 점검 만들기' }).getByText(`점검할 매장: ${storeName}`, { exact:true })).toBeVisible();
}

export async function createAndStartInspectionFromCurrentDeclaration(page: Page, input: {
  storeId:string; storeName:string; operationKind:'open'|'close'; businessDate:string; dueLocal:string;
  declarationRef:string; contentSha256:string;
  assignments:{ itemId:string; label:string; assigneeId:string }[];
}, testInfo: TestInfo): Promise<string> {
  await chooseInspectionStore(page,input.storeName);
  const create = page.getByRole('region', { name:'기준으로 점검 만들기' });
  await create.getByRole('combobox', { name:'점검 종류', exact:true }).selectOption(input.operationKind);
  await expect(create.getByRole('region', { name:'새 점검에 적용할 기준' })).toBeVisible();
  await create.getByText('기준의 일정과 식별 정보', { exact:true }).click();
  await expect(create.getByText(`기준 참조 ${input.declarationRef}`, { exact:true })).toBeVisible();
  await expect(create.getByText(`내용 식별값 ${input.contentSha256}`, { exact:true })).toBeVisible();
  await create.getByLabel('영업일', { exact:true }).fill(input.businessDate);
  await create.getByLabel('마감 시각 (현재 기기의 시간대)', { exact:true }).fill(input.dueLocal);
  for (const assignment of input.assignments) {
    await create.getByRole('combobox', { name:`${assignment.label} 담당자`, exact:true }).selectOption(assignment.assigneeId);
  }
  await create.getByLabel('매장·기준 버전·항목·담당자와 마감 시각을 확인했습니다.', { exact:true }).check();
  const posted = page.waitForResponse((response) => response.url().endsWith('/api/operations/sessions') && response.request().method() === 'POST');
  const [response] = await Promise.all([
    posted,
    create.getByRole('button', { name:'이 기준으로 점검 생성', exact:true }).click(),
  ]);
  expect(response.status(),await response.text()).toBe(201);
  expect(response.request().postDataJSON()).toMatchObject({
    storeId:input.storeId, declarationRef:input.declarationRef, expectedContentSha256:input.contentSha256,
    assignments:input.assignments.map(({ itemId,assigneeId }) => ({ itemId,assigneeId })),
  });
  const payload = await response.json();
  expect(payload.data.storeId).toBe(input.storeId);
  expect(payload.data.declaration.declarationRef).toBe(input.declarationRef);
  expect(payload.data.templateSha256).toBe(input.contentSha256);
  await saveJsonEvidence(testInfo,`hq03-created-${input.storeId}`,payload);
  const link = create.getByRole('link', { name:'생성한 점검 열기', exact:true });
  await expect(link).toHaveAttribute('href',`/ops/sessions/${payload.data.sessionId}`);
  const sessionUrl = new URL(`/ops/sessions/${payload.data.sessionId}`, page.url()).toString();
  await link.click();
  await expect(page).toHaveURL(sessionUrl);
  await page.reload();
  await expectPinnedInstructions(page,input.declarationRef,input.contentSha256,input.assignments.map((item) => item.label));
  await startInspectionSession(page,payload.data.sessionId as string,testInfo);
  return payload.data.sessionId as string;
}

export async function expectPinnedInstructions(page:Page, declarationRef:string, sha:string, labels:string[]):Promise<void> {
  const pinned = page.getByRole('region', { name:'이 점검에 고정된 기준' });
  await expect(pinned).toBeVisible();
  await expect(pinned.getByRole('heading', { level:4 })).toHaveText(labels);
  await pinned.getByText('기준의 일정과 식별 정보', { exact:true }).click();
  await expect(pinned.getByText(`기준 참조 ${declarationRef}`, { exact:true })).toBeVisible();
  await expect(pinned.getByText(`내용 식별값 ${sha}`, { exact:true })).toBeVisible();
  await expectNoHorizontalOverflow(page);
}

export async function completeAssignedAcknowledgement(page:Page, sessionId:string, itemLabel:string, testInfo:TestInfo):Promise<void> {
  // .gate-row is the existing result list, separate from the full instruction <ol>.
  const item = page.locator('.gate-row').filter({ has:page.getByText(itemLabel,{ exact:true }) });
  await expect(item).toHaveCount(1);
  const readback = waitForSessionReadback(page, sessionId);
  const posted = page.waitForResponse((response) => response.url().includes(`/api/operations/sessions/${sessionId}/items/`) && response.url().includes('/evidence') && response.request().method() === 'POST', { timeout: 20_000 });
  const [response, current] = await Promise.all([
    posted, readback, item.getByRole('button',{ name:'확인했습니다',exact:true }).click(),
  ]);
  expect(response.ok(), `evidence POST returned ${response.status()}`).toBe(true);
  expect(current.status()).toBe(200);
  const payload = await current.json();
  const itemId = decodeURIComponent(new URL(response.url()).pathname.split('/items/')[1].split('/')[0]);
  expect(payload.data.sessionId).toBe(sessionId);
  expect(payload.data.items.find((row: { itemId: string }) => row.itemId === itemId)?.status).toBe('done');
  await expect(item.getByText(/완료/)).toBeVisible();
  await saveJsonEvidence(testInfo,`hq03-completed-${sessionId}-${itemLabel}`,payload);
}

export async function expectStaffCannotManageInspection(page:Page):Promise<void> {
  await expect(page.getByRole('button',{ name:'면제 · 재배정',exact:true })).toHaveCount(0);
  await expect(page.getByRole('region',{ name:'기준으로 점검 만들기' })).toHaveCount(0);
}


export async function startInspectionSession(page:Page, sessionId:string, testInfo:TestInfo):Promise<void> {
  const readback = waitForSessionReadback(page, sessionId);
  const posted=page.waitForResponse((response) => response.url().includes(`/api/operations/sessions/${sessionId}/open?`) && response.request().method()==='POST', { timeout: 20_000 });
  const [response, current] = await Promise.all([
    posted, readback, page.getByRole('button',{ name:'점검 시작',exact:true }).click(),
  ]);
  expect(response.status()).toBe(200);
  expect(response.request().postDataJSON()).toEqual({});
  expect(current.status()).toBe(200);
  const payload = await current.json();
  expect(payload.data.sessionId).toBe(sessionId);
  expect(payload.data.lifecycle).toBe('open');
  await expect(page.getByRole('status').filter({hasText:'진행 중'})).toBeVisible();
  await saveJsonEvidence(testInfo,`hq03-opened-${sessionId}`,payload);
}

export async function closeInspectionSession(page:Page, sessionId:string, testInfo:TestInfo):Promise<void> {
  await page.reload();
  const button=page.getByRole('button',{name:'점검 종료',exact:true});
  await expect(button).toBeEnabled();
  const readback = waitForSessionReadback(page, sessionId);
  const posted=page.waitForResponse((response) => response.url().includes(`/api/operations/sessions/${sessionId}/close?`) && response.request().method()==='POST', { timeout: 20_000 });
  const [response, current] = await Promise.all([posted, readback, button.click()]);
  expect(response.status()).toBe(200);
  expect(response.request().postDataJSON()).toEqual({});
  expect(current.status()).toBe(200);
  const payload = await current.json();
  expect(payload.data.sessionId).toBe(sessionId);
  expect(payload.data.lifecycle).toBe('closed');
  await expect(page.getByText('마감된 점검입니다. 기록은 그대로 남고 더 고칠 수 없습니다.',{exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'확인했습니다',exact:true})).toHaveCount(0);
  await saveJsonEvidence(testInfo,`hq03-closed-${sessionId}`,payload);
}


/** Discover the session through the personal list; no direct owner-detail goto. */
export async function openInspectionFromStaffWork(page:Page,input:{storeId:string;sessionId:string},testInfo:TestInfo):Promise<void> {
  await page.goto(`/work?storeId=${encodeURIComponent(input.storeId)}`);
  const expected=`/work/inspections/${input.sessionId}?storeId=${encodeURIComponent(input.storeId)}`;
  const list=page.getByRole('region',{name:'내 점검',exact:true});
  const link=list.locator('a').filter({hasText:/개점 점검|마감 점검/});
  // Wait for the concrete customer link before selecting it from the actual list.
  const target=list.locator(`a[href="${expected}"]`);
  await expect(target).toBeVisible();
  const discovered=await link.evaluateAll((nodes)=>nodes.map(node=>node.getAttribute('href')));
  await target.click();
  await expect(page).toHaveURL(new RegExp(`/work/inspections/${input.sessionId}\\?storeId=${input.storeId}$`));
  await expect(page.getByRole('heading',{name:'내 점검 상세',exact:true})).toBeVisible();
  await expect(page.getByRole('navigation',{name:'직원 메뉴',exact:true})).toBeVisible();
  await expect(page.locator('a[href^="/ops"], a[href^="/margin"], a[href^="/store"]')).toHaveCount(0);
  await saveJsonEvidence(testInfo,`hq03-staff-discovery-${input.storeId}`,{href:expected,observedLinks:discovered});
}

export async function returnToStaffInspectionList(page:Page,input:{storeId:string;sessionId:string}):Promise<void> {
  await page.getByRole('link',{name:'내 점검 목록으로 돌아가기',exact:true}).click();
  const expected=`/work/inspections/${input.sessionId}?storeId=${encodeURIComponent(input.storeId)}`;
  await expect(page.getByRole('region',{name:'내 점검',exact:true}).locator(`a[href="${expected}"]`)).toBeVisible();
}
