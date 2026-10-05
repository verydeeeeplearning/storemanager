# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: single-owner.spec.ts >> 단일 점주 초안 작성 → 실제 승인 → 정상 재개와 저장 → 직원 본인 근무 확인
- Location: ../../../2026-10-06/task/plan68-single-owner-draft/browser/tests/single-owner.spec.ts:23:5

# Error details

```
Error: expect(received).toBe(expected) // Object.is equality

Expected: 1
Received: 0
```

# Test source

```ts
  1   | import { spawnSync } from 'node:child_process';
  2   | import { mkdirSync, writeFileSync } from 'node:fs';
  3   | import { join } from 'node:path';
  4   | import { test, expect } from '/Users/second_brain/Documents/Codex/2026-10-05/task-4/storemanager/node_modules/.pnpm/@playwright+test@1.61.0/node_modules/@playwright/test';
  5   | import { identity } from '/Users/second_brain/Documents/Codex/2026-10-05/task-4/m3-critical-browser-draft/harness';
  6   | import { managerTestChildEnv } from '/Users/second_brain/Documents/Codex/2026-10-05/task-4/storemanager/e2e/manager/dsn';
  7   | import { MANAGER_ADMIN_DSN, MANAGER_APP_DSN, DEV_ACTOR_ID, seedManagerDemo } from '/Users/second_brain/Documents/Codex/2026-10-05/task-4/storemanager/e2e/manager/harness';
  8   | 
  9   | const root = '/Users/second_brain/Documents/Codex/2026-10-06/task/plan68-single-owner-draft/browser';
  10  | const repo = '/Users/second_brain/Documents/Codex/2026-10-05/task-4/storemanager';
  11  | function oracle(command: 'preflight' | 'prepare' | 'draft' | 'stage' | 'resume' | 'probe', args: string[] = []): any {
  12  |   const result = spawnSync('uv', ['run', '--frozen', '--no-sync', 'python', join(root, 'fixtures/single_owner.py'),
  13  |     command, MANAGER_APP_DSN, MANAGER_ADMIN_DSN, ...args], { cwd: repo, encoding: 'utf8', shell: false, timeout: 60_000,
  14  |     env: { ...managerTestChildEnv(process.env, MANAGER_APP_DSN, MANAGER_ADMIN_DSN), PYTHONUTF8: '1', PYTHONDONTWRITEBYTECODE: '1' } });
  15  |   expect(result.status, `${command}: ${result.stderr || result.error?.name || 'synthetic fixture failed'}`).toBe(0);
  16  |   return JSON.parse(result.stdout);
  17  | }
  18  | test.beforeAll(() => {
  19  |   expect(oracle('preflight').read_only).toBe(true);
  20  |   seedManagerDemo(); mkdirSync(join(root, 'artifacts'), { recursive: true });
  21  | });
  22  | 
  23  | test('단일 점주 초안 작성 → 실제 승인 → 정상 재개와 저장 → 직원 본인 근무 확인', async ({ browser }) => {
  24  |   const fixture = oracle('prepare');
  25  |   const owner = await identity(browser, 'owner'), staff = await identity(browser, 'staffA', true);
  26  |   let draftBody: any = null;
  27  |   try {
  28  |     await owner.page.goto('/ops/schedule');
  29  |     const authoring = owner.page.getByRole('region', { name: '근무표 작성', exact: true });
  30  |     if (await authoring.getByLabel('어느 주기의 초안인가요', { exact: true }).count()) {
  31  |       await authoring.getByLabel('어느 주기의 초안인가요', { exact: true }).selectOption(fixture.cycle_id);
  32  |     }
  33  |     await authoring.getByRole('button', { name: '배정 한 줄 추가', exact: true }).click();
  34  |     const row = authoring.locator('.sched-assign-row').last();
  35  |     await row.locator('select').selectOption(fixture.staff_id);
  36  |     await row.locator('input[type=date]').fill(fixture.date);
  37  |     await row.locator('input[type=time]').nth(0).fill('09:00');
  38  |     await row.locator('input[type=time]').nth(1).fill('13:00');
  39  |     await row.locator('input[type=number]').fill('30');
  40  |     const posted = owner.page.waitForResponse((r) => new URL(r.url()).pathname === `/api/schedules/cycles/${fixture.cycle_id}/drafts` && r.request().method() === 'POST');
  41  |     await authoring.getByRole('button', { name: '초안 만들기', exact: true }).click();
  42  |     const created = await posted; expect(created.status()).toBe(201);
  43  |     draftBody = created.request().postDataJSON();
  44  |     const draft = oracle('draft', [draftBody.idempotency_key]);
  45  |     expect(draft.approval_ready).toBe(true);
  46  |     expect(draft.version).toBe(fixture.expected_version + 1);
  47  |     const card = owner.page.locator(`article[aria-labelledby="draft-${draft.id}"]`);
  48  |     await expect(card.getByText('확정 가능', { exact: true })).toBeVisible();
  49  |     const preparedResponse = owner.page.waitForResponse((r) => new URL(r.url()).pathname === `/api/schedules/drafts/${draft.id}/approval-request` && r.request().method() === 'POST');
  50  |     await card.getByRole('button', { name: '확정 승인 요청 보내기', exact: true }).click();
  51  |     const prepared = await preparedResponse; expect(prepared.status()).toBe(201);
  52  |     const preparation = await prepared.json();
  53  |     writeFileSync(join(root, 'artifacts/preparation.json'), JSON.stringify({ fixture, draft, preparation, draftBody }, null, 2));
  54  |     expect(preparation.runtime_linkage_status).toBe('queued');
  55  |     expect(preparation.run_id).toBeTruthy();
  56  |     const before = oracle('probe', [preparation.run_id]);
  57  |     expect(before.approval).toBeNull(); expect(before.shifts).toEqual([]); expect(before.outbox).toBe(0);
  58  |     const staged = oracle('stage', [preparation.run_id]);
  59  |     expect(staged.other_runs_unchanged).toBe(true);
  60  |     expect(staged.default_composition_used).toBe(true);
  61  |     expect(staged.run.status).toBe('waiting_approval');
  62  |     expect(staged.approval.requester_actor_id).not.toBe(DEV_ACTOR_ID);
  63  |     expect(staged.approval.caller_actor_id).toBe(DEV_ACTOR_ID);
  64  |     expect(staged.approval.auth_type).toBe('on_behalf_of');
  65  |     expect(staged.shifts).toEqual([]); expect(staged.outbox).toBe(0);
  66  |     const queueRead = owner.page.waitForResponse((r) => new URL(r.url()).pathname === '/api/approvals' && r.request().method() === 'GET');
  67  |     await owner.page.goto('/notifications/approvals');
  68  |     const read = await queueRead; expect(read.status()).toBe(200);
  69  |     const queue = await read.json();
  70  |     const approvalId = `approval:${staged.approval.id}`;
  71  |     const item = queue.items.find((entry: any) => entry.id === approvalId);
  72  |     expect(item).toBeTruthy();
  73  |     const approvalRow = owner.page.locator('tr').filter({ hasText: staged.approval.preview_hash.slice(0, 8) });
  74  |     await expect(approvalRow).toHaveCount(1);
  75  |     const approvedResponse = owner.page.waitForResponse((r) => new URL(r.url()).pathname === '/api/approvals' && r.request().method() === 'POST' && r.request().postDataJSON()?.approvalId === approvalId);
  76  |     await approvalRow.getByRole('button', { name: /실행 승인 \(재개 대기\)$/ }).click({ timeout: 15_000 });
  77  |     const approved = await approvedResponse; expect(approved.status()).toBe(200);
  78  |     const afterDecision = oracle('probe', [preparation.run_id]);
  79  |     expect(afterDecision.approval.decided_by).toBe(DEV_ACTOR_ID);
  80  |     expect(afterDecision.run.status).toBe('resuming');
> 81  |     expect(afterDecision.shifts).toEqual([]); expect(afterDecision.outbox).toBe(1);
      |                                                                            ^ Error: expect(received).toBe(expected) // Object.is equality
  82  |     const after = oracle('resume', [preparation.run_id]);
  83  |     expect(after.run.status).toBe('completed'); expect(after.run.termination_reason).toBe('completed');
  84  |     expect(after.consumed_resumes).toBe(1); expect(after.shifts).toHaveLength(1);
  85  |     expect(after.shifts[0].status).toBe('committed');
  86  |     expect(after.queued_app_notifications).toBe(1);
  87  |     expect(after.other_runs_unchanged).toBe(true);
  88  |     const staffRead = staff.page.waitForResponse((r) => new URL(r.url()).pathname === '/api/schedules/me' && r.request().method() === 'GET');
  89  |     await staff.page.goto('/work/schedule');
  90  |     const published = await staffRead; expect(published.status()).toBe(200);
  91  |     const own = await published.json();
  92  |     const assignment = own.data.shifts.find((shift: any) => shift.shift_id === draftBody.assignments[0].assignment_id);
  93  |     expect(assignment).toBeTruthy();
  94  |     expect(new Date(assignment.start_at).toISOString()).toBe(new Date(fixture.start_at).toISOString());
  95  |     expect(new Date(assignment.end_at).toISOString()).toBe(new Date(fixture.end_at).toISOString());
  96  |     await expect(staff.page.getByText(/09:00.*13:00/).first()).toBeVisible();
  97  |     await owner.page.screenshot({ path: join(root, 'artifacts/owner-approved.png'), fullPage: true });
  98  |     await staff.page.screenshot({ path: join(root, 'artifacts/staff-published.png'), fullPage: true });
  99  |     writeFileSync(join(root, 'artifacts/single-owner.json'), JSON.stringify({ fixture, draft, before, staged,
  100 |       afterDecision, after, publicStaffShift: assignment, real_bff_api_postgres: true,
  101 |       browser_fixture_auth: true, model_called: false, live_auth_tested: false, physical_device_tested: false,
  102 |       notification_queued_only: true, participant_acknowledged: false, no_external_delivery: true }, null, 2));
  103 |   } finally { await owner.context.close(); await staff.context.close(); }
  104 | });
  105 | 
```