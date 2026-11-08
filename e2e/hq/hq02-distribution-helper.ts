import { expect, type BrowserContext, type Page, type TestInfo } from '@playwright/test';
import { spawnSync } from 'node:child_process';
import { writeFile } from 'node:fs/promises';
import path from 'node:path';

import { INVITEE_ACCESS_TOKEN, LIVE_BASE_URL, MANAGER_ACCESS_TOKEN } from '../live/harness';

type JsonRecord = Record<string, unknown>;

export const DEV_STORE_ID = '22222222-2222-4222-8222-222222222222';
export const HQ02_STORE_B_ID = '66666666-6666-4666-8666-666666666622';
export const HQ02_STAFF_ACTOR_ID = '00000000-0000-4000-8000-0000000000b1';
export const HQ02_MANAGER_ACTOR_ID = '00000000-0000-4000-8000-0000000000c1';
export const HQ02_HELPER = path.join(process.cwd(), 'scripts/e2e/hq02_distribution_probe.py');

export interface Hq02StoreSeed {
  id: string;
  name: string;
}

export interface Hq02Seed {
  tenantId: string;
  ownerActorId: string;
  staffActorId: string;
  managerActorId: string;
  storeA: Hq02StoreSeed;
  storeB: Hq02StoreSeed;
  runTag: string;
}

export interface Hq02ProbeReceipt {
  receiptId: string;
  distributionId: string;
  storeId: string;
  actorId: string;
  actorRole: string;
  membershipId: string;
  membershipStoreId: string | null;
  scope: string;
  contentSha256: string;
  confirmedAt: string;
}

export interface Hq02ProbeTarget {
  storeId: string;
  receiptState: 'confirmed' | 'legacy_unattributed' | 'unconfirmed';
  confirmationCount: number;
  firstReceipt: Hq02ProbeReceipt | null;
  myStaffReceipt: Hq02ProbeReceipt | null;
  myManagerReceipt: Hq02ProbeReceipt | null;
}

export interface Hq02Probe {
  distributionId: string;
  contentSha256: string;
  operationKind: string;
  declarationStoreId: string | null;
  effectiveFrom: string;
  distributedAt: string;
  targets: Hq02ProbeTarget[];
  receiptCount: number;
  confirmedStores: number;
  unconfirmedStores: number;
  operationSessionCount: number;
  standardConfirmationCount: number;
}

function runProbe(command: string, ...args: string[]): JsonRecord {
  const result = spawnSync(process.platform === 'win32' ? 'uv.exe' : 'uv', ['run', '--frozen', '--no-sync', 'python', HQ02_HELPER, command, ...args], {
    cwd: process.cwd(),
    encoding: 'utf8',
    shell: false,
    windowsHide: true,
  });
  expect(result.status, result.stderr).toBe(0);
  return JSON.parse(result.stdout) as JsonRecord;
}

export function prepareHq02(): Hq02Seed {
  return runProbe('prepare') as unknown as Hq02Seed;
}

export function probeHq02(distributionId: string): Hq02Probe {
  return runProbe('probe', distributionId) as unknown as Hq02Probe;
}

export function revokeHq02Staff(): void {
  runProbe('revoke-staff');
}

export function restoreHq02Staff(): void {
  runProbe('restore-staff');
}

export async function issueStaffSession(page: Page, baseURL: string | undefined): Promise<void> {
  const webBase = baseURL ?? LIVE_BASE_URL;
  const response = await page.context().request.post(`${webBase}/api/test/session`, {
    data: {
      email: HQ02_STAFF_ACTOR_ID,
      role: 'staff',
      accessToken: INVITEE_ACCESS_TOKEN,
      secret: process.env.E2E_TEST_SECRET ?? 'local-only',
    },
  });

  const status = response.status();
  const errorBody = status === 200 ? '' : await response.text();
  expect(status, errorBody).toBe(200);
}

export async function issueManagerSession(page: Page, baseURL: string | undefined): Promise<void> {
  const webBase = baseURL ?? LIVE_BASE_URL;
  const response = await page.context().request.post(`${webBase}/api/test/session`, {
    data: {
      email: HQ02_MANAGER_ACTOR_ID,
      role: 'store_manager',
      accessToken: MANAGER_ACCESS_TOKEN,
      secret: process.env.E2E_TEST_SECRET ?? 'local-only',
    },
  });

  const status = response.status();
  const errorBody = status === 200 ? '' : await response.text();
  expect(status, errorBody).toBe(200);
}

export async function newStaffPage(context: BrowserContext, baseURL: string | undefined): Promise<Page> {
  const page = await context.newPage();
  await issueStaffSession(page, baseURL);
  return page;
}

export async function newManagerPage(context: BrowserContext, baseURL: string | undefined): Promise<Page> {
  const page = await context.newPage();
  await issueManagerSession(page, baseURL);
  return page;
}

export async function expectNoHorizontalOverflow(page: Page): Promise<void> {
  await expect.poll(
    async () => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    { message: 'page should not overflow horizontally at the configured viewport width' },
  ).toBe(true);
}

export async function acknowledgeDistribution(
  page: Page,
  distributionId: string,
  storeId: string,
  expectedContentSha256: string,
  expectedActor: { actorId: string; role: 'owner' | 'store_manager' | 'staff' } = { actorId: HQ02_STAFF_ACTOR_ID, role: 'staff' },
): Promise<Hq02ProbeReceipt> {
  const responsePromise = page.waitForResponse(
    (response) =>
      response.url().includes(`/api/operation-distributions/${distributionId}/acknowledgements`) &&
      response.request().method() === 'POST',
  );

  await page.getByLabel('이 매장에 배포된 기준 내용을 읽었습니다.').check();
  await page.getByRole('button', { name: '내 수신 확인 기록' }).click();
  const response = await responsePromise;
  const status = response.status();
  const errorBody = status === 200 ? '' : await response.text();
  expect(status, errorBody).toBe(200);

  const receipt = (await response.json()) as Hq02ProbeReceipt;
  expect(receipt.storeId).toBe(storeId);
  expect(receipt.actorId).toBe(expectedActor.actorId);
  expect(receipt.actorRole).toBe(expectedActor.role);
  expect(receipt.scope).toBe('distribution_receipt');
  expect(receipt.contentSha256).toBe(expectedContentSha256);
  return receipt;
}

export async function replayAcknowledgement(
  page: Page,
  baseURL: string | undefined,
  distributionId: string,
  storeId: string,
  expectedContentSha256: string,
): Promise<Hq02ProbeReceipt> {
  const webBase = baseURL ?? LIVE_BASE_URL;
  const response = await page.request.post(`/api/operation-distributions/${distributionId}/acknowledgements`, {
    data: { storeId, expectedContentSha256 },
    headers: { origin: new URL(webBase).origin },
  });
  const status = response.status();
  const errorBody = status === 200 ? '' : await response.text();
  expect(status, errorBody).toBe(200);
  return (await response.json()) as Hq02ProbeReceipt;
}

export async function expectForeignStoreDenied(
  page: Page,
  distributionId: string,
  foreignStoreId: string,
): Promise<void> {
  const response = await page.request.get(`/api/operation-distributions/${distributionId}?storeId=${foreignStoreId}`);
  expect(response.status(), await response.text()).toBe(403);
}

export async function expectReplayDeniedAfterRevocation(
  page: Page,
  baseURL: string | undefined,
  distributionId: string,
  storeId: string,
  expectedContentSha256: string,
): Promise<void> {
  const webBase = baseURL ?? LIVE_BASE_URL;
  const replay = await page.request.post(`/api/operation-distributions/${distributionId}/acknowledgements`, {
    data: { storeId, expectedContentSha256 },
    headers: { origin: new URL(webBase).origin },
  });
  expect(replay.status(), await replay.text()).toBe(403);

  const history = await page.request.get(`/api/operation-distributions/${distributionId}/acknowledgements?storeId=${storeId}`);
  expect(history.status(), await history.text()).toBe(403);
}

export async function saveMobileScreenshot(page: Page, testInfo: TestInfo, fileName: string): Promise<void> {
  await page.screenshot({ path: testInfo.outputPath(fileName), fullPage: true });
}

export async function saveJsonEvidence(testInfo: TestInfo, name: string, value: unknown): Promise<void> {
  const output = testInfo.outputPath(`${name}.json`);
  await writeFile(output, JSON.stringify(value, null, 2));
  await testInfo.attach(name, { path: output, contentType: 'application/json' });
}

export function futureKstDateTimeLocal(minutesFromNow = 7): string {
  const now = new Date();
  const kst = new Date(now.getTime() + minutesFromNow * 60_000 + 9 * 60 * 60_000);
  const year = kst.getUTCFullYear();
  const month = `${kst.getUTCMonth() + 1}`.padStart(2, '0');
  const day = `${kst.getUTCDate()}`.padStart(2, '0');
  const hour = `${kst.getUTCHours()}`.padStart(2, '0');
  const minute = `${kst.getUTCMinutes()}`.padStart(2, '0');
  return `${year}-${month}-${day}T${hour}:${minute}`;
}
