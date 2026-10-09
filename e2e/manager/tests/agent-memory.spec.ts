import { expect, test } from '@playwright/test';

import { DEV_STORE_ID, RUN_TAG } from '../harness';

/** Browser → BFF → actual API/agent_store/owner approval; no browser route mocks. */
test('점주가 매장 기억을 고치고 잊으며 행동 규칙의 승인 대기를 구별한다', async ({ page }) => {
  const factText = `월요일은 휴무입니다 [memory-fact ${RUN_TAG}]`;
  const editedText = `화요일은 휴무입니다 [memory-edit ${RUN_TAG}]`;
  const ruleText = `직원에게 오후에 연락합니다 [memory-rule ${RUN_TAG}]`;

  // Seed only this run's memories through the same authenticated BFF as the UI.
  // The test never edits agent_store or manufactures an approval row directly.
  const fact = await page.request.post('/api/manager/memories', {
    data: { store_id: DEV_STORE_ID, category: 'store_fact', text: factText,
      idempotency_key: `memory-fact-${RUN_TAG}` },
  });
  expect(fact.ok(), `매장 정보 저장 실패 (${fact.status()})`).toBeTruthy();
  const factValue = await fact.json() as { memory_id: string };
  const rule = await page.request.post('/api/manager/memories', {
    data: { store_id: DEV_STORE_ID, category: 'behavior_rule', text: ruleText,
      idempotency_key: `memory-rule-${RUN_TAG}` },
  });
  expect(rule.ok(), `행동 규칙 제안 실패 (${rule.status()})`).toBeTruthy();
  const ruleValue = await rule.json() as { memory_id: string; approval_id: string };

  await page.goto('/manager');
  const memory = page.getByRole('region', { name: '매장 기억', exact: true });
  await memory.getByRole('button', { name: '매장 기억 보기' }).click();
  const factRow = memory.locator(`[data-memory-id="${factValue.memory_id}"]`);
  const ruleRow = memory.locator(`[data-memory-id="${ruleValue.memory_id}"]`);
  await expect(factRow.getByText(factText, { exact: true })).toBeVisible();
  await expect(ruleRow.getByText('승인 대기 · 아직 적용되지 않았습니다')).toBeVisible();

  await factRow.getByRole('button', { name: '고치기', exact: true }).click();
  await factRow.getByLabel('기억 내용 수정').fill(editedText);
  await factRow.getByRole('button', { name: '변경 저장', exact: true }).click();
  // The textarea contains this text before the server commits. Wait for the
  // saved paragraph so a reload cannot cancel a still-pending PATCH.
  await expect(factRow.locator('.mgr-text')).toHaveText(editedText);
  await page.reload();
  await memory.getByRole('button', { name: '매장 기억 보기' }).click();
  await expect(factRow.locator('.mgr-text')).toHaveText(editedText);
  await expect(factRow.getByText(factText, { exact: true })).toHaveCount(0);

  await page.setViewportSize({ width: 320, height: 700 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  await page.setViewportSize({ width: 1280, height: 800 });

  await ruleRow.getByRole('link', { name: '검토함에서 승인하기' }).click();
  await expect(page).toHaveURL(/\/notifications\/approvals$/);
  const approval = page.getByRole('row').filter({ hasText: ruleText });
  await expect(approval).toHaveCount(1);
  await expect(approval.getByText('매장 기억', { exact: true })).toBeVisible();
  await expect(approval.getByText('승인한 행동 규칙을 매니저의 기억 문맥에 적용합니다.')).toBeVisible();
  await approval.getByRole('button', { name: /제안 반려/ }).click();
  // The existing Inbox offers five seconds to undo before it records the decision.
  await expect(approval).toHaveCount(0, { timeout: 15_000 });

  await page.goto('/manager');
  await memory.getByRole('button', { name: '매장 기억 보기' }).click();
  await expect(ruleRow.getByText('반려됨 · 아직 적용되지 않았습니다')).toBeVisible();
  await expect(ruleRow.getByRole('link', { name: '검토함에서 승인하기' })).toHaveCount(0);
  const rerequest = page.waitForResponse((response) => response.request().method() === 'PATCH'
    && response.url().includes(`/api/manager/memories/${ruleValue.memory_id}`));
  await ruleRow.getByRole('button', { name: '다시 승인 요청' }).click();
  const pending = await (await rerequest).json() as {
    version: number; approval_id: string; text: string; review_status: string;
  };
  expect(pending.version).toBe(2);
  expect(pending.approval_id).not.toBe(ruleValue.approval_id);
  expect(pending.text).toBe(ruleText);
  expect(pending.review_status).toBe('pending');
  await expect(ruleRow.getByText('승인 대기 · 아직 적용되지 않았습니다')).toBeVisible();
  await ruleRow.getByRole('link', { name: '검토함에서 승인하기' }).click();
  await approval.getByRole('button', { name: /제안 채택/ }).click();
  await expect(approval).toHaveCount(0, { timeout: 15_000 });

  await page.goto('/manager');
  await memory.getByRole('button', { name: '매장 기억 보기' }).click();
  await expect(ruleRow.getByText('승인 완료 · 적용 중')).toBeVisible();
  await factRow.getByRole('button', { name: '잊기', exact: true }).click();
  await expect(factRow).toHaveCount(0);
  await ruleRow.getByRole('button', { name: '잊기', exact: true }).click();
  await expect(ruleRow).toHaveCount(0);
  await page.reload();
  await memory.getByRole('button', { name: '매장 기억 보기' }).click();
  await expect(factRow).toHaveCount(0);
  await expect(ruleRow).toHaveCount(0);
});
