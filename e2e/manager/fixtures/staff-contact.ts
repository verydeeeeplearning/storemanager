import { runManagerTicks, staffContactFixture } from '../harness';
import { requireNativeProfile } from './native-work';

/** `e2e/manager/fixtures/staff_contact.py seed` 의 출력. 접수 전부터 있는 근무 사실이다. */
export type StaffContactSeed = {
  vacancy_id: string; recipient_ids: string[]; day: string; shift_start_at: string;
};

/** `staff_contact.py probe` 의 출력. 읽기 전용 오라클이다. */
export type StaffContactProbe =
  | { prepared: false }
  | {
    prepared: true;
    preparation: {
      id: string; run_id: string; case_version: number; vacancy_id: string; execute_before: string;
      window_start: string; window_end: string; message: string; recipient_ids: string[];
    };
    run_status: string;
    approval: { id: string; status: string } | null;
    grants: number;
    steps: Array<{ status: string; attempt_count: number; not_before: string; started_at: string | null }>;
    deferrals: Array<{ release_at: string; will_expire: boolean }>;
    receipts: number;
    deliveries: Array<{ channel: string; target_ref: string; status: string }>;
    deliveries_by_channel: Record<string, number>;
    non_saga_outbox: number;
  };

export type PreparedContact = Extract<StaffContactProbe, { prepared: true }>;

/** 접수 전부터 있는 직원·결원을 만든다. 접수·Case·준비본·승인·발송은 만들지 않는다. */
export function seedStaffContact(): StaffContactSeed {
  requireNativeProfile();
  return JSON.parse(staffContactFixture('seed')) as StaffContactSeed;
}

/**
 * 고정 모델이 읽는 표지. 결원·수신자·영업일은 위에서 만든 행의 ID 다. 모델이 도구에 그대로 싣고,
 * 도구는 서버가 현재 DB 와 대조해 검증한다(없는 결원·자격 없는 수신자는 거부된다).
 */
export function contactMarker(tag: string, seed: StaffContactSeed): string {
  return `[contact ${tag} vacancy=${seed.vacancy_id} to=${seed.recipient_ids.join(',')} day=${seed.day}]`;
}

/** 고정 모델이 승인 요청에 싣는 정확한 문구(`Plan70DemoGateway._contact_step`). */
export function contactMessage(tag: string): string {
  return `고정 모델 시연: 결원 대체 근무가 가능한지 앱에서 응답해 주세요. (${tag})`;
}

export function staffContactProbe(caseId: string): StaffContactProbe {
  requireNativeProfile();
  return JSON.parse(staffContactFixture('probe', caseId)) as StaffContactProbe;
}

export function preparedContact(caseId: string): PreparedContact {
  const probe = staffContactProbe(caseId);
  if (!probe.prepared) throw new Error(`업무 ${caseId} 의 직원 연락 준비본이 아직 없다`);
  return probe;
}

/**
 * DB 시계 함수 하나만 고정하거나 되돌린다(`app.staff_contact_dispatch_now`). 연락 기간 안의
 * 시각이라 실행 시각에 의존하지 않는다. 반드시 `restore` 로 되돌린다.
 */
export function setContactClock(action: 'night' | 'day' | 'release' | 'restore', caseId?: string): string {
  requireNativeProfile();
  return staffContactFixture('clock', action, ...(caseId ? [caseId] : []));
}

/**
 * 예약 시각이 지나면 tick 의 due pass 가 업무의 run 을 열고, 고정 모델이 연락을 1건 준비한다.
 * 한 번에 끝나지 않을 수 있어 상한을 두고 반복하며, 넘으면 실패한다.
 */
export function settleContactPreparation(caseId: string, attempts = 6): PreparedContact {
  const reports: string[] = [];
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    reports.push(runManagerTicks());
    const probe = staffContactProbe(caseId);
    if (probe.prepared && probe.approval?.status === 'pending' && probe.run_status === 'completed') return probe;
  }
  throw new Error(`tick ${attempts}회 뒤에도 업무 ${caseId} 의 직원 연락 준비가 끝나지 않았다\n${reports.join('\n')}`);
}
