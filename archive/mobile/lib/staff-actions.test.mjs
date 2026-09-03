import assert from 'node:assert/strict';
import test from 'node:test';

import {
  attendanceCorrectionDisputeRequest,
  attendanceCorrectionRequest,
  attendanceCorrectionStatusPath,
  attendanceMonthPath,
  parseStaffActionUrl,
  projectAttendanceRecords,
  projectCorrectionDetail,
  vacancyObjectionRequest,
  vacancyResponseRequest,
  vacancySelfStatusPath,
  vacancyWithdrawalRequest,
  projectVacancySelfStatus,
} from './staff-actions.ts';

const STORE = '22222222-2222-4222-8222-222222222222';
const ACTOR = '11111111-1111-4111-8111-111111111111';
const VACANCY = '33333333-3333-4333-8333-333333333333';
const ATTENDANCE = '44444444-4444-4444-8444-444444444444';
const CORRECTION = '55555555-5555-4555-8555-555555555555';
const NOW = new Date('2026-07-14T09:00:00Z');

test('builds exact F03 employee response, withdrawal, and objection contracts', () => {
  const response = vacancyResponseRequest(VACANCY, 'available', NOW);
  assert.equal(response.path, `/v1/vacancies/${VACANCY}/responses/me`);
  assert.deepEqual(response.body, {
    response: 'available',
    idempotency_key: response.idempotencyKey,
  });

  const withdrawal = vacancyWithdrawalRequest(VACANCY, '근무 가능 시간이 바뀌었습니다', NOW);
  assert.equal(withdrawal.path, `/v1/vacancies/${VACANCY}/withdrawals/me`);
  assert.equal(withdrawal.body.reason, '근무 가능 시간이 바뀌었습니다');

  const objection = vacancyObjectionRequest(VACANCY, '배정 순서를 다시 확인해 주세요', NOW);
  assert.equal(objection.path, `/v1/vacancies/${VACANCY}/objections/me`);
  assert.deepEqual(objection.body.evidence_refs, []);
  assert.throws(() => vacancyResponseRequest('not-a-uuid', 'available', NOW), /invalid_vacancy_id/);
});

test('builds exact F04 correction and follow-up contracts without client authority fields', () => {
  assert.equal(
    attendanceMonthPath(STORE, '2026-07-14'),
    `/v1/attendance?storeId=${STORE}&month=2026-07`,
  );
  const correction = attendanceCorrectionRequest({
    storeId: STORE,
    actorId: ACTOR,
    attendanceId: ATTENDANCE,
    actualIn: '2026-07-14T09:05:00+09:00',
    actualOut: '2026-07-14T18:00:00+09:00',
    correctionReason: '단말기 기록과 실제 시간이 다릅니다',
    now: NOW,
  });
  assert.equal(correction.path, '/v1/attendance/corrections');
  assert.deepEqual(correction.body.proposedChange, {
    actualIn: '2026-07-14T00:05:00.000Z',
    actualOut: '2026-07-14T09:00:00.000Z',
  });
  assert.equal('tenantId' in correction.body, false);

  const dispute = attendanceCorrectionDisputeRequest(CORRECTION, 2, '결정 시각이 다릅니다', NOW);
  assert.equal(dispute.path, `/v1/attendance/corrections/${CORRECTION}/dispute`);
  assert.deepEqual(dispute.body, {
    expectedVersion: 2,
    reason: '결정 시각이 다릅니다',
    evidenceRefs: [],
  });
  assert.equal(attendanceCorrectionStatusPath(CORRECTION), `/v1/attendance/corrections/${CORRECTION}`);
  assert.throws(
    () => attendanceCorrectionRequest({
      storeId: STORE,
      actorId: ACTOR,
      attendanceId: ATTENDANCE,
      correctionReason: '수정 요청',
      now: NOW,
    }),
    /attendance_change_required/,
  );
});

test('projects only the authenticated employee records and correction status', () => {
  const records = projectAttendanceRecords({
    items: [{
      id: ATTENDANCE,
      staff_id: ACTOR,
      work_date: '2026-07-14',
      status: 'late',
      actual_in: '2026-07-14T09:05:00Z',
      actual_out: null,
    }],
  }, ACTOR);
  assert.equal(records[0].status, 'late');
  assert.throws(
    () => projectAttendanceRecords({ items: [{ ...records[0], staff_id: STORE }] }, ACTOR),
    /invalid_attendance_response/,
  );

  const detail = projectCorrectionDetail({
    data: {
      correction: {
        id: CORRECTION,
        staff_id: ACTOR,
        original_attendance_id: ATTENDANCE,
        state: 'approved',
        version: 2,
      },
      original_record: { work_date: '2026-07-14', status: 'late' },
    },
    available_actions: ['dispute'],
  }, ACTOR);
  assert.deepEqual(detail.availableActions, ['dispute']);
  assert.equal(detail.originalStatus, 'late');
});

test('extracts only bounded UUID action targets from the existing deep-link flow', () => {
  assert.deepEqual(
    parseStaffActionUrl(`store-os://staff?vacancy_id=${VACANCY}&correction_id=${CORRECTION}`),
    { vacancyId: VACANCY, correctionId: CORRECTION },
  );
  assert.deepEqual(
    parseStaffActionUrl('store-os://auth?access_token=secret&vacancy_id=bad'),
    { vacancyId: null, correctionId: null },
  );
});

test('projects the minimal self-scoped vacancy status and server-authorized actions', () => {
  assert.equal(vacancySelfStatusPath(VACANCY), `/v1/vacancies/${VACANCY}/me`);
  const status = projectVacancySelfStatus({
    data: {
      id: VACANCY,
      vacancy_ref: `state:schedule_vacancies:${VACANCY}`,
      shift_ref: 'state:shifts:shift-1',
      shift_start_at: '2026-07-15T09:00:00+09:00',
      shift_end_at: '2026-07-15T18:00:00+09:00',
      relations: ['candidate'],
      candidate_eligible: true,
      candidate_snapshot_ref: 'state:schedule_vacancy_artifacts:snapshot-1',
      response_state: 'not_responded',
      latest_response_ref: null,
      objection_state: 'none',
      latest_objection_ref: null,
      available_response_options: ['available', 'unavailable', 'question'],
      external_effect_count: 0,
    },
    effect_capability: 'PROPOSAL_ONLY',
    available_actions: ['submit_response', 'submit_objection'],
  }, VACANCY);

  assert.equal(status.shiftStartAt, '2026-07-15T00:00:00.000Z');
  assert.deepEqual(status.responseOptions, ['available', 'unavailable', 'question']);
  assert.deepEqual(status.availableActions, ['submit_response', 'submit_objection']);
  assert.throws(
    () => projectVacancySelfStatus({
      data: { id: VACANCY, external_effect_count: 1 },
      effect_capability: 'INTERNAL_WRITE',
      available_actions: [],
    }, VACANCY),
    /invalid_vacancy_self_response/,
  );
});
