import { expect, test } from '@playwright/test';
import { randomUUID } from 'node:crypto';

import { RUN_TAG, runManagerTicks, workControlFixture } from '../harness';
import { acceptNativeWork, caseDetail, nativeWork, requireNativeProfile } from '../fixtures/native-work';

test.beforeAll(() => { requireNativeProfile(); });

test.afterEach(() => { workControlFixture('cleanup-runs'); });

function mutation(version = 1) {
  return {
    expected_case_version: version,
    idempotency_key: randomUUID(),
    actor_intent: 'U05 합성 업무의 상태를 확인합니다',
    client_observed_at: new Date().toISOString(),
  };
}

test('실행 중 중단은 현재 단계 후 확인되며 맡긴 일로 돌아간다', async ({ page }) => {
  const ids = JSON.parse(workControlFixture('seed')) as { stop_case: string; run_id: string };
  await page.goto('/manager/work');
  await page.getByRole('link', { name: new RegExp(`U05 stop_case ${ids.stop_case}`) }).click();
  await expect(page).toHaveURL(new RegExp(`/cases/${ids.stop_case}\\?from=work`));
  await page.getByLabel('작업', { exact: true }).selectOption('stop');
  await page.getByLabel('지시 내용').fill('이 업무의 자동 처리를 중단합니다');
  await page.getByRole('button', { name: '이 케이스 자동 처리 중지', exact: true }).click();
  await expect(page.getByText('중단 요청됨 · 현재 단계 후 중단').first()).toBeVisible();
  await expect(page.getByText('실패 · 사람 개입 필요', { exact: true })).toHaveCount(0);
  workControlFixture('finish-stop', ids.run_id);
  await page.reload();
  await expect(page.getByText('자동 처리 중단 확인').first()).toBeVisible();
  await page.getByRole('link', { name: '← 맡긴 일', exact: true }).click();
  await expect(page).toHaveURL(/\/manager\/work$/);
});

test('등록된 다음 확인은 실제 worker heartbeat에 따라 예정과 지연을 구분한다', async ({ page }) => {
  const ids = JSON.parse(workControlFixture('seed')) as { monitor_case: string };
  const resume = await page.request.post(`/api/manager/cases/${ids.monitor_case}/resume-monitoring`, {
    data: { ...mutation(), monitoring_ref: 'monitoring:u05-e2e',
      next_check_at: new Date(Date.now() + 3600_000).toISOString(), evidence_refs: ['evidence:u05-e2e'] },
  });
  expect(resume.status(), await resume.text()).toBe(200);
  workControlFixture('heartbeat-live');
  await page.goto(`/cases/${ids.monitor_case}`);
  await expect(page.locator('[data-next-check="scheduled"]')).toContainText('다시 확인 예정');
  workControlFixture('heartbeat-missing');
  await page.reload();
  await expect(page.locator('[data-next-check="delayed"]')).toContainText('처리 지연');
  await expect(page.locator('[data-next-check="delayed"]')).not.toContainText(/\d월/);
});

test('다른 탭의 변경과 충돌하면 최신 버전을 불러와 다음 명령에 사용한다', async ({ page }) => {
  const ids = JSON.parse(workControlFixture('seed')) as { stop_case: string };
  await page.goto(`/cases/${ids.stop_case}`);
  const otherTab = await page.request.post(`/api/manager/cases/${ids.stop_case}/manual-result`, {
    data: { ...mutation(), result: 'unknown', human_attestation_ref: `attestation:u05-${randomUUID()}`, evidence_refs: [] },
  });
  expect(otherTab.status(), await otherTab.text()).toBe(200);
  await page.getByLabel('작업', { exact: true }).selectOption('stop');
  await page.getByLabel('지시 내용').fill('현재 상태를 확인했습니다');
  await page.getByRole('button', { name: '이 케이스 자동 처리 중지', exact: true }).click();
  await expect(page.getByRole('status').filter({ hasText: '다른 변경이 먼저 저장되었습니다' })).toBeVisible();
  await expect(page.getByText('관찰 중', { exact: true })).toBeVisible();
  // 새 관찰 상태는 takeover만 허용한다. 갱신된 액션과 버전을 함께 사용한다.
  await expect(page.getByRole('button', { name: '이 케이스 자동 처리 중지', exact: true })).toHaveCount(0);
  const saved = page.waitForResponse((response) => response.url().endsWith('/takeover') && response.status() === 200);
  await page.getByRole('button', { name: '내가 처리하기', exact: true }).click();
  await saved;
  await expect(page.getByText('서버에 기록했습니다. 최신 상태를 다시 불러옵니다.')).toBeVisible();
});

for (const command of ['stop', 'takeover'] as const) {
  test(`native로 접수한 확인을 ${command === 'stop' ? '중지' : '직접 인수'}하면 실제 약속을 닫고 tick이 새 실행을 열지 않는다`,
    async ({ page }) => {
      const accepted = await acceptNativeWork(page,
        `지원사업을 확인으로 맡겨 주세요. [owner-question native-${command}-${RUN_TAG}]`);
      expect(accepted.draft.kind).toBe('check');
      const before = nativeWork(accepted.caseId);
      expect(before.case.source_ref).toMatch(/^accepted-intent:/);
      expect(before.commitments.some((item) => item.purpose === 'case_agent_followup' && item.status === 'active')).toBeTruthy();
      await page.goto(`${accepted.href}?from=work`);
      // 예정 확인은 관찰 중(monitoring)이다. 정본 상태 기계는 이 상태에 '내가 처리하기'만
      // 제시하고, 실행 전 업무에만 쓰는 '중지' 메뉴는 보이지 않는다.
      const commandSelect = page.getByLabel('작업', { exact: true });
      await expect(commandSelect.locator('option[value="stop"]')).toHaveCount(0);
      if (command === 'takeover') {
        await commandSelect.selectOption('takeover');
        await page.getByLabel('지시 내용').fill('이 확인은 제가 직접 맡습니다');
        const saved = page.waitForResponse((response) => response.request().method() === 'POST'
          && response.url().endsWith('/takeover'));
        await page.getByRole('button', { name: '내가 처리하기', exact: true }).click();
        expect((await saved).ok()).toBeTruthy();
      } else {
        // API 중지는 관찰 중 업무에도 허용된다(사람 인수 대기로 전이).
        const stop = await page.request.post(`/api/manager/cases/${accepted.caseId}/stop`, {
          data: { expected_case_version: before.case.version, idempotency_key: `native-stop-${RUN_TAG}`,
            actor_intent: '이 확인을 중지합니다', client_observed_at: new Date().toISOString() },
        });
        expect(stop.ok(), await stop.text()).toBeTruthy();
      }
      const controlled = nativeWork(accepted.caseId);
      expect(controlled.commitments.some((item) => item.status === 'active')).toBeFalsy();
      expect(controlled.commitments.some((item) => item.status === 'cancelled')).toBeTruthy();
      // 중지와 인수 모두 자동 처리를 멈추고 사람 인수 대기로 둔다. 담당자 배정은 별도 명령이다.
      expect(controlled.case.lifecycle).toBe('needs_takeover');
      runManagerTicks();
      const after = nativeWork(accepted.caseId);
      expect(after.runs.map((item) => item.run_id)).toEqual(controlled.runs.map((item) => item.run_id));
      expect(after.commitments.some((item) => item.status === 'active')).toBeFalsy();
      await page.reload();
      const detail = await caseDetail(page, accepted.caseId);
      expect(detail.case.case_id).toBe(accepted.caseId);
      await page.getByRole('link', { name: '← 맡긴 일', exact: true }).click();
      await expect(page).toHaveURL(/\/manager\/work$/);
    });
}
