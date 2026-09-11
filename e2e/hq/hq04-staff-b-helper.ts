import { expect, type Page } from '@playwright/test';
import { spawnSync } from 'node:child_process';

import { LIVE_BASE_URL, STAFF_B_ACCESS_TOKEN } from '../live/harness';
import { HQ02_STORE_B_ID } from './hq02-distribution-helper';

export const HQ04_STAFF_B_ACTOR_ID = '00000000-0000-4000-8000-0000000000d2';
export const HQ04_STAFF_B_STORE_ID = HQ02_STORE_B_ID;

export type Hq04StaffBSeed = {
  tenantId: string;
  storeId: string;
  actorId: string;
  membershipId: string;
  name: string;
  role: 'staff';
  status: 'active';
};

/** Run after prepareHq02: this inserts only the fixed B employee's account/membership. */
export function prepareHq04StaffB(): Hq04StaffBSeed {
  const result = spawnSync('uv', [
    'run', '--frozen', '--no-sync', 'python', 'scripts/e2e/hq04_staff_b_probe.py', 'prepare',
  ], { cwd: process.cwd(), encoding: 'utf8' });
  expect(result.status, result.stderr || result.error?.message).toBe(0);
  const data = JSON.parse(result.stdout) as Hq04StaffBSeed;
  expect(data).toMatchObject({
    actorId: HQ04_STAFF_B_ACTOR_ID,
    storeId: HQ04_STAFF_B_STORE_ID,
    role: 'staff',
    status: 'active',
  });
  expect(data.membershipId).toMatch(/^[0-9a-f-]{36}$/);
  return data;
}

/** New browser context + this token yields the fixed backend B principal, not a role-only cookie. */
export async function issueStaffBSession(page: Page, baseURL: string | undefined): Promise<void> {
  const response = await page.context().request.post(`${baseURL ?? LIVE_BASE_URL}/api/test/session`, {
    data: {
      email: HQ04_STAFF_B_ACTOR_ID,
      role: 'staff',
      accessToken: STAFF_B_ACCESS_TOKEN,
      secret: process.env.E2E_TEST_SECRET ?? 'local-only',
    },
  });
  expect(response.status(), response.status() === 200 ? '' : await response.text()).toBe(200);
}
