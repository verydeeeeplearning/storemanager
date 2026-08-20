import 'server-only';

import { cookies } from 'next/headers';
import { getVerifiedIdentity } from '@/lib/auth';
import { shouldServeFixture } from '@/lib/e2e-mock';
import {
  parseAttendanceExceptions,
  parseCorrection,
  parseDecisionResult,
} from '@/lib/labor-correction-types';
import { parseLiveFeature } from '@/lib/live-feature-types';

/**
 * E2E 전용 F04 근태/급여 upstream mock (SSOT §5 server-side mock 정책).
 * `/v1/attendance/exceptions`·`/v1/attendance/corrections/{id}`(+decision)·`/v1/labor/close`는
 * BFF Route Handler의 서버측 fetch라 브라우저 route 인터셉트가 불가능하다. E2E_MOCK=1이고
 * seed branch cookie(`storeos_e2e_branch`)가 `labor:*` 갈래일 때만 고정 fixture를 반환한다.
 * production에서는 isE2EMockEnabled() 가드로 항상 비활성.
 *
 * fixture는 서빙 전에 실제 표면 파서(labor-correction-types·live-feature-types)를 통과시켜
 * 검증한다 — 파서를 못 넘는 fixture는 500으로 시끄럽게 실패시켜 shape drift를 숨기지 않는다.
 * 훅 호출은 각 route에서 인증(managerProxyContext)·본문 검증(featureMutation) **이후**에만
 * 이루어져 E2E에서도 실제 가드 경로를 그대로 지난다.
 */

const STORE_ID = '11111111-1111-4111-8111-111111111111';
const RECORD_LATE = 'aaaaaaaa-1111-4aaa-8aaa-aaaaaaaaaaa1';
const RECORD_MISSING = 'aaaaaaaa-1111-4aaa-8aaa-aaaaaaaaaaa2';
const CORRECTION_ID = 'bbbbbbbb-2222-4bbb-8bbb-bbbbbbbbbbb1';
const PREVIEW_HASH = 'c'.repeat(64);
const AS_OF = '2026-07-16T09:00:00+09:00';

const REQUESTED_EVENT = {
  id: 'eeeeeeee-3333-4eee-8eee-eeeeeeeeeee1',
  sequence: 1,
  event_type: 'requested',
  resulting_state: 'pending',
  actor_id: 'staff-suyeon',
  actor_role: 'staff',
  reason: '버스 지연으로 실제 출근은 9시였습니다',
  evidence_refs: ['note:bus-delay-2026-07-15'],
  decision_ref: null,
  supersedes_event_id: null,
  created_at: '2026-07-15T21:10:00+09:00',
} as const;

const APPROVED_EVENT = {
  id: 'eeeeeeee-3333-4eee-8eee-eeeeeeeeeee2',
  sequence: 2,
  event_type: 'approved',
  resulting_state: 'approved',
  actor_id: 'e2e-owner@example.test',
  actor_role: 'owner',
  reason: '기록과 사유를 확인했습니다',
  evidence_refs: [],
  decision_ref: `a2:${PREVIEW_HASH}`,
  supersedes_event_id: null,
  created_at: '2026-07-16T09:05:00+09:00',
} as const;

function correctionDto(state: 'pending' | 'approved') {
  return {
    id: CORRECTION_ID,
    store_id: STORE_ID,
    staff_id: 'staff-suyeon',
    original_attendance_id: RECORD_LATE,
    proposed_change: { actual_in: '2026-07-15T09:00:00+09:00' },
    reason: '버스 지연으로 실제 출근은 9시였습니다',
    evidence_refs: ['note:bus-delay-2026-07-15'],
    payroll_impact: true,
    approval_contract: 'A2',
    preview_hash: PREVIEW_HASH,
    requested_by: 'staff-suyeon',
    requested_role: 'staff',
    requested_at: REQUESTED_EVENT.created_at,
    state,
    version: state === 'pending' ? 1 : 2,
    events: state === 'pending' ? [REQUESTED_EVENT] : [REQUESTED_EVENT, APPROVED_EVENT],
  };
}

function envelope(data: Record<string, unknown>, actions: string[]) {
  return {
    data,
    primary_capability_id: 'peo02',
    contributing_capability_refs: [],
    delivery_evidence_level: 'LOCAL_INTEGRATED',
    data_source_mode: 'USER_INPUT',
    source_evidence: [],
    effect_capability: 'INTERNAL_WRITE',
    available_actions: actions,
    projection_as_of: AS_OF,
  };
}

function exceptionsEnvelope() {
  return envelope(
    {
      store_id: STORE_ID,
      date_from: '2026-07-01',
      date_to: '2026-07-31',
      exceptions: [
        {
          record_ref: `state:attendance_records:${RECORD_LATE}`,
          work_date: '2026-07-15',
          staff_id: 'staff-suyeon',
          type: 'late',
          status: 'late',
          deterministic_basis: {
            rule_ref: 'rule:attendance_grace_5m',
            late_minutes: 12,
            early_minutes: 0,
            planned_hours: 8,
            worked_hours: 7.8,
          },
          payroll_impact: true,
          employee_fault_confirmed: false,
          correction: { id: CORRECTION_ID, state: 'pending', version: 1, approval_contract: 'A2' },
        },
        {
          record_ref: `state:attendance_records:${RECORD_MISSING}`,
          work_date: '2026-07-15',
          staff_id: 'staff-minjun',
          type: 'missing_in_or_record',
          status: 'record_missing',
          deterministic_basis: {
            rule_ref: 'rule:attendance_record_missing',
            late_minutes: 0,
            early_minutes: 0,
            planned_hours: 8,
            worked_hours: 0,
          },
          payroll_impact: true,
          employee_fault_confirmed: false,
          correction: null,
        },
      ],
      exception_counts: { late: 1, missing_in_or_record: 1 },
      normal_hidden_count: 20,
      normal_records_folded: true,
      employee_fault_inference: false,
    },
    ['request_a2_correction'],
  );
}

function correctionEnvelope() {
  return envelope(
    {
      correction: correctionDto('pending'),
      original_record: {
        record_ref: `state:attendance_records:${RECORD_LATE}`,
        work_date: '2026-07-15',
        staff_id: 'staff-suyeon',
        status: 'late',
        planned_start: '2026-07-15T08:48:00+09:00',
        planned_end: '2026-07-15T17:48:00+09:00',
        actual_in: '2026-07-15T09:00:00+09:00',
        actual_out: '2026-07-15T17:48:00+09:00',
        break_minutes: 60,
      },
      original_record_mutated: false,
      external_effect: false,
      completion_language: '출퇴근 예외 검토 중',
      forbidden_claims: ['employee_fault_confirmed', 'payroll_finalized', 'payment_completed'],
    },
    ['record_a2_decision'],
  );
}

function closeEnvelope() {
  return {
    ...envelope(
      {
        store_id: STORE_ID,
        month: '2026-07',
        state: 'blocked_pending_independent_review',
        completion_language: '전문가 검수 대기',
        attendance_exception_counts: { late: 1, record_missing: 1 },
        normal_attendance_hidden_count: 20,
        correction_counts: { pending: 1 },
        unresolved_refs: [CORRECTION_ID],
        approved_correction_refs: [],
        rate_set_version: null,
        holiday_calendar_version: null,
        drafts: [
          {
            id: 'ffffffff-4444-4fff-8fff-fffffffffff1',
            staff_id: 'staff-suyeon',
            month: '2026-07',
            draft: true,
            external_effect: false,
            rate_set_version: null,
            review_status: 'blocked_pending_independent_review',
            calculation_scope: 'deterministic_payroll_review_draft',
            source_record_refs: [`state:attendance_records:${RECORD_LATE}`],
            correction_refs: [`state:attendance_corrections:${CORRECTION_ID}`],
            warnings: ['attendance_correction_unresolved'],
          },
        ],
        draft: true,
        external_effect: false,
        payment_or_filing_performed: false,
        expert_readiness: {
          status: 'pending',
          independent_expert_signoff: false,
          requirements: { lab01_calc_accuracy: false, lab01_eligibility_exposure: false },
          persisted_rule_provenance_matches: false,
          review_target_sha256: null,
          approval_file_sha256: null,
          reviewer_key_id: null,
        },
        blockers: [
          'independent_lab01_ed25519_review_missing_or_invalid',
          'attendance_corrections_unresolved',
        ],
        forbidden_claims: [
          'payroll_finalized',
          'payment_completed',
          'leave_or_severance_eligibility_finalized',
          'legal_judgment_completed',
        ],
      },
      ['resolve_attendance_corrections', 'obtain_independent_expert_review'],
    ),
    primary_capability_id: 'lab01',
    contributing_capability_refs: ['peo02'],
  };
}

export type LaborFixtureKind = 'exceptions' | 'close' | 'correction' | 'decision';

async function laborBranch(): Promise<string | null> {
  // 인증 게이트는 유지한다(briefing 훅 전례) — 세션 없는 요청은 fixture도 받지 못한다.
  // 🔒 **상류가 붙어 있으면 fixture 를 내보내지 않는다** (PLAN_53 Phase 3).
  //    `isE2EMockEnabled()` + 쿠키 직접 읽기로는 그 판단이 빠진다 — 그 조합이 F3 을
  //    만들었다(이 화면은 fixture 신원, 옆 라우트는 실 권한 → 403).
  //    ⚠️ 예전 주석은 *"upstream 구성만 불요: fixture가 upstream을 대신한다"* 였다.
  //    그 말이 맞는 것은 **upstream 이 없을 때**뿐이다 — 있으면 대신하는 게 아니라 섞인다.
  const identity = await getVerifiedIdentity();
  if (!identity?.accessToken) return null;
  const branch = (await cookies()).get('storeos_e2e_branch')?.value;
  if (!shouldServeFixture(branch)) return null;
  return branch.startsWith('labor:') ? branch : null;
}

/** @returns `undefined` = mock 미적용(실경로 계속), Response = 고정 fixture. */
export async function e2eLaborFixture(kind: LaborFixtureKind): Promise<Response | undefined> {
  const branch = await laborBranch();
  if (branch !== 'labor:correction-review') return undefined;
  if (kind === 'exceptions') {
    const body = exceptionsEnvelope();
    if (!parseAttendanceExceptions(body)) return invalidFixture(kind);
    return Response.json(body);
  }
  if (kind === 'correction') {
    const body = correctionEnvelope();
    if (!parseCorrection(body)) return invalidFixture(kind);
    return Response.json(body);
  }
  if (kind === 'decision') {
    const body = correctionDto('approved');
    if (!parseDecisionResult(body)) return invalidFixture(kind);
    return Response.json(body);
  }
  const body = closeEnvelope();
  if (!parseLiveFeature('labor', body)) return invalidFixture(kind);
  return Response.json(body);
}

function invalidFixture(kind: LaborFixtureKind): Response {
  // fixture가 자기 파서를 못 넘으면 조용히 실경로로 빠지지 않고 시끄럽게 실패시킨다.
  return Response.json(
    { detail: `e2e labor fixture(${kind}) failed its own surface parser — fix the fixture shape` },
    { status: 500 },
  );
}
