import { expect, type Page } from '@playwright/test';
import type { components } from '../../../web/lib/api/generated';
import { DEV_STORE_ID, responsibilityFixture, runManagerTicks } from '../harness';
import { requireNativeProfile } from './native-work';

type Responsibility = components['schemas']['ManagerResponsibilityDTO'];

/** `e2e/manager/fixtures/responsibilities.py probe` 의 출력. 읽기 전용 오라클이다. */
export type ResponsibilityProbe =
  | { adopted: false }
  | {
    adopted: true;
    parent: {
      responsibility_id: string; state: 'active' | 'stopped'; version: number; stop_epoch: number;
      recurrence_seconds: number; feature_id: string; stopped_at: string | null;
    };
    promises: Array<{ status: string; due_at: string; reason_code: string }>;
    active_promises: number;
    rounds: Array<{
      round_id: string; ordinal: number; business_date: string; slot_at: string;
      child_case_id: string; child_lifecycle: string;
    }>;
    round_runs: Array<{ case_id: string; kind: string; status: string }>;
    round_receipts: Array<{ case_id: string; action: string; terminal: boolean }>;
    origin_case: { lifecycle: string; version: number };
  };

export type AdoptedResponsibility = Extract<ResponsibilityProbe, { adopted: true }>;

export function responsibilityProbe(originCaseId: string): ResponsibilityProbe {
  requireNativeProfile();
  return JSON.parse(responsibilityFixture(originCaseId)) as ResponsibilityProbe;
}

export function adopted(originCaseId: string): AdoptedResponsibility {
  const probe = responsibilityProbe(originCaseId);
  if (!probe.adopted) throw new Error(`접수한 업무 ${originCaseId} 의 반복 책임이 인수되지 않았다`);
  return probe;
}

/**
 * 접수 1초 뒤 첫 약속이 도래한다. tick 이 그 약속으로 회차 1개를 열고 같은 tick 에서 회차 run 을
 * 끝낸다. 한 번에 끝나지 않을 수 있어 상한을 두고 반복하며, 넘으면 실패한다.
 */
export function settleFirstRound(originCaseId: string, attempts = 6): AdoptedResponsibility {
  const reports: string[] = [];
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    reports.push(runManagerTicks());
    const probe = adopted(originCaseId);
    if (probe.rounds.length >= 1 && probe.round_runs.length >= 1
      && probe.round_runs.every((run) => run.status === 'completed')) return probe;
  }
  throw new Error(`tick ${attempts}회 뒤에도 업무 ${originCaseId} 의 첫 회차 run 이 끝나지 않았다\n${reports.join('\n')}`);
}

/**
 * 앞선 실행이 남긴 활성 반복 책임을 제품 중지 API 로 닫는다. 화면의 카드가 서로 구분되지 않아
 * 활성 카드가 정확히 1개일 때만 시험이 의미 있기 때문이다. DB 를 직접 고치지 않는다.
 */
export async function stopActiveResponsibilities(page: Page): Promise<number> {
  const listed = await page.request.get(`/api/manager/responsibilities?store_id=${DEV_STORE_ID}`);
  expect(listed.ok(), await listed.text()).toBeTruthy();
  const { items } = await listed.json() as { items: Responsibility[] };
  const active = items.filter((item) => item.state === 'active');
  for (const item of active) {
    const stopped = await page.request.post(`/api/manager/responsibilities/${item.responsibility_id}/stop`, {
      data: { store_id: DEV_STORE_ID, expected_version: item.version, expected_stop_epoch: item.stop_epoch,
        idempotency_key: `cleanup-stop-${item.responsibility_id}` },
    });
    expect(stopped.ok(), await stopped.text()).toBeTruthy();
  }
  return active.length;
}
