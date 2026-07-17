import assert from 'node:assert/strict';
import test from 'node:test';

import {
  buildDailyStatusPath,
  projectDailyOperations,
  staffRightsNotice,
} from './daily-operations.ts';

const STORE = '22222222-2222-4222-8222-222222222222';

function source(sourceMode, isStale, missingFields = []) {
  return {
    source_ref: `state:${sourceMode}:${isStale}`,
    source_mode: sourceMode,
    observed_at: '2026-07-14T09:00:00Z',
    freshness: {
      source_mode: sourceMode,
      observed_at: '2026-07-14T09:00:00Z',
      stale_after: '2026-07-14T09:05:00Z',
      is_stale: isStale,
      missing_fields: missingFields,
      completeness_ratio: missingFields.length ? 0.5 : 1,
    },
  };
}

test('projects only server-provided daily tasks, evidence, and source freshness', () => {
  const result = projectDailyOperations({
    data: {
      store_id: STORE,
      business_date: '2026-07-14',
      tasks: [
        {
          id: 'task-1',
          title: '오픈 냉장고 확인',
          status: 'done',
          evidence_ref: 'object://proof-1',
          due_at: '2026-07-14T09:30:00Z',
        },
        {
          id: 'task-2',
          title: '마감 가스 확인',
          status: 'todo',
          evidence_ref: null,
          due_at: null,
        },
      ],
      attendance: [],
      manual_checks: [
        {
          id: 'evidence-1',
          manual_id: 'close-kitchen',
          submitted_by: 'staff-1',
          captured_at: '2026-07-14T08:58:00Z',
          status: 'received',
        },
      ],
      owner_exceptions: [],
      manager_notification_required: false,
      normal_summary: {},
    },
    primary_capability_id: 'exe01',
    contributing_capability_refs: ['peo02'],
    delivery_evidence_level: 'LOCAL_INTEGRATED',
    data_source_mode: 'MIXED',
    source_evidence: [source('LIVE', false), source('USER_INPUT', true, ['source_observed_at'])],
    effect_capability: 'READ_ONLY',
    available_actions: [],
    projection_as_of: '2026-07-14T09:01:00Z',
  });

  assert.equal(result.kind, 'ready');
  assert.equal(result.totalTaskCount, 2);
  assert.equal(result.completedTaskCount, 1);
  assert.equal(result.pendingTaskCount, 1);
  assert.equal(result.taskEvidenceRefCount, 1);
  assert.equal(result.manualEvidence.length, 1);
  assert.equal(result.sourceModeLabel, '여러 출처 혼합');
  assert.equal(result.sourceStatus, 'stale');
  assert.equal(result.staleSourceCount, 1);
  assert.deepEqual(result.availableActions, []);
});

test('does not claim fresh data or fabricate evidence when the server has no records', () => {
  const result = projectDailyOperations({
    data: {
      business_date: '2026-07-14',
      tasks: [],
      manual_checks: [],
    },
    delivery_evidence_level: 'LOCAL_INTEGRATED',
    data_source_mode: 'LIVE',
    source_evidence: [],
    effect_capability: 'READ_ONLY',
    available_actions: [],
    projection_as_of: '2026-07-14T09:01:00Z',
  });

  assert.equal(result.kind, 'ready');
  assert.equal(result.sourceStatus, 'unavailable');
  assert.equal(result.taskEvidenceRefCount, 0);
  assert.equal(result.manualEvidence.length, 0);
});

test('fails closed when a daily-status contract is malformed', () => {
  assert.deepEqual(
    projectDailyOperations({ data: { tasks: 'not-an-array' } }),
    { kind: 'unavailable', reason: '오픈·마감 응답 계약을 확인할 수 없습니다.' },
  );
});

test('builds the existing snake-case daily status query and validates scope', () => {
  assert.equal(
    buildDailyStatusPath(STORE, '2026-07-14'),
    `/v1/operations/daily-status?store_id=${STORE}&date=2026-07-14`,
  );
  assert.throws(() => buildDailyStatusPath('not-a-store', '2026-07-14'), /invalid_store_id/);
  assert.throws(() => buildDailyStatusPath(STORE, '07-14-2026'), /invalid_business_date/);
});

test('rights copy keeps proposals non-directive and exposes only implemented self actions', () => {
  assert.match(staffRightsNotice.agentProposal, /제안 또는 사실 확인 요청/);
  assert.match(staffRightsNotice.refusal, /거절하거나 이의를 제기/);
  assert.equal(staffRightsNotice.correction.actionAvailable, true);
  assert.equal(staffRightsNotice.vacancy.actionAvailable, true);
  assert.match(staffRightsNotice.pendingSync, /서버 접수나 완료를 뜻하지 않습니다/);
  assert.match(staffRightsNotice.conflict, /자동 덮어쓰기와 재시도를 멈춘/);
});
