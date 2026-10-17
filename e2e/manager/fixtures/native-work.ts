import { expect, type Page } from '@playwright/test';
import type { components } from '../../../web/lib/api/generated';
import { openConversation, sendMessage, waitForReview } from '../flow';
import { DEV_STORE_ID, MANAGER_APP_DSN, MANAGER_ADMIN_DSN, marginReobserveFixture, RUN_TAG, runManagerTicks, workControlFixture } from '../harness';

type Draft = components['schemas']['IntentReviewItemDTO'];
type Detail = components['schemas']['CaseDetailDTO'];
export type NativeWork = {
  case: { case_id: string; version: number; lifecycle: string; owner_kind: string; source_ref: string };
  commitments: Array<{ status: string; purpose: string; due_at: string; reason_code: string }>;
  runs: Array<{ run_id: string; status: string; kind: string; business_date: string | null }>;
  tool_receipts: Array<{ action: string; run_id: string; terminal: boolean; result_ref: string }>;
  human_confirmation_required: boolean | null;
  human_confirmation_count: number;
};

/**
 * 확정 버튼 이름. 제품이 초안 종류마다 다른 문구를 쓴다(`web/lib/manager-conversation-view.ts`
 * 의 `confirmLabel`). 반복 책임은 '계속 살피도록 맡기기' 라서 '이 업무 맡기기' 만 기다리면 버튼을
 * 찾지 못한다. 문구가 바뀌면 `test/unit/test_manager_native_e2e_fixtures.py` 가 실패한다.
 */
const CONFIRM_LABEL: Readonly<Record<string, string>> = {
  responsibility: '계속 살피도록 맡기기',
  change: '이 변경 맡기기',
  stop: '중단 맡기기',
};
const DEFAULT_CONFIRM_LABEL = '이 업무 맡기기';

export function confirmButtonName(kind: string): string {
  return CONFIRM_LABEL[kind] ?? DEFAULT_CONFIRM_LABEL;
}

export function requireNativeProfile(): void {
  for (const dsn of [MANAGER_APP_DSN, MANAGER_ADMIN_DSN]) {
    if (new URL(dsn).pathname !== '/storeos_dev_plan70_e2e') {
      throw new Error('Phase 6 browser flows require storeos_dev_plan70_e2e; the protected old profile is forbidden');
    }
  }
}

export function nativeWork(caseId: string): NativeWork {
  requireNativeProfile();
  return JSON.parse(workControlFixture('native-probe', caseId)) as NativeWork;
}

export async function acceptNativeWork(page: Page, text: string): Promise<{ caseId: string; href: string; draft: Draft }> {
  requireNativeProfile();
  await openConversation(page);
  await sendMessage(page, text);
  const answer = await waitForReview(page, text);
  const reviewResponse = page.waitForResponse((response) => response.request().method() === 'GET'
    && response.url().includes('/api/manager/intents?'));
  await answer.getByRole('button', { name: '맡길 내용 확인하기' }).click();
  const reviewed = await (await reviewResponse).json() as components['schemas']['IntentDraftListDTO'];
  expect(reviewed.items).toHaveLength(1);
  const draft = reviewed.items[0];
  expect(draft.producer_run_id).toMatch(/^[0-9a-f-]{36}$/);
  expect(draft.store_id).toBe(DEV_STORE_ID);
  const confirmedResponse = page.waitForResponse((response) => response.request().method() === 'POST'
    && response.url().endsWith('/api/manager/intents/confirm'));
  await answer.getByRole('button', { name: confirmButtonName(draft.kind), exact: true }).click();
  const confirmed = await confirmedResponse;
  expect(confirmed.ok(), await confirmed.text()).toBeTruthy();
  const command = await confirmed.json() as components['schemas']['IntentCommandDTO'];
  expect(command.outcomes).toHaveLength(1);
  const outcome = command.outcomes[0];
  expect(outcome.status).toBe('accepted');
  expect(outcome.intent_id).toBe(draft.intent_id);
  expect(outcome.acceptance_decision_id).toBeNull();
  expect(outcome.snapshot_id).toMatch(/^[0-9a-f-]{36}$/);
  expect(outcome.case_ids).toHaveLength(1);
  const caseId = outcome.case_ids[0];
  const href = `/cases/${caseId}`;
  await expect(answer.getByRole('link', { name: '업무 보기' })).toHaveAttribute('href', href);
  return { caseId, href, draft };
}

export async function caseDetail(page: Page, caseId: string): Promise<Detail> {
  const response = await page.request.get(`/api/manager/cases/${caseId}`);
  expect(response.ok(), await response.text()).toBeTruthy();
  return response.json() as Promise<Detail>;
}

export async function publishMarginInputs(page: Page, day: string, marker: string): Promise<string> {
  const menu = `${marker}-${RUN_TAG}`;
  const missing = JSON.parse(marginReobserveFixture('prepare', [day])) as string[];
  for (const code of new Set([...missing, menu])) {
    const cost = await page.request.post('/api/finance/menu-costs', {
      data: { store_id: DEV_STORE_ID, menu_id: code, name: '시연 메뉴', effective_from: day,
        sell_price_krw: 6000, unit_cost_krw: 2000 },
    });
    expect(cost.ok(), await cost.text()).toBeTruthy();
  }
  const sales = await page.request.post('/api/finance/sales-entries', {
    data: { store_id: DEV_STORE_ID, menu_id: menu, business_date: day, units_sold: 3,
      idempotency_key: `native-${menu}` },
  });
  expect(sales.ok(), await sales.text()).toBeTruthy();
  return menu;
}

/** Settle both committed source events before reviewing the current Case version. */
export async function settleNativeMargin(page: Page, caseId: string, day: string, menu: string): Promise<Detail> {
  requireNativeProfile();
  for (let round = 0; round < 4; round += 1) {
    runManagerTicks(8);
    const work = JSON.parse(marginReobserveFixture('probe', [caseId, day, menu])) as NativeWork & {
      receipts: Array<{ status: string }>;
      read_observations: Array<{ result_ref: string }>;
      current_source: { coverage: string; expected_read_ref: string };
    };
    if (work.receipts.length === 2 && work.receipts.every((item) => item.status === 'done')
      && work.runs.length >= 2 && work.runs.every((item) => item.status === 'completed')
      && work.tool_receipts.some((item) => item.action === 'record_result')
      && work.read_observations.at(-1)?.result_ref === work.current_source.expected_read_ref) {
      return caseDetail(page, caseId);
    }
  }
  throw new Error('Native margin source receipts and actual bound runs did not settle');
}
