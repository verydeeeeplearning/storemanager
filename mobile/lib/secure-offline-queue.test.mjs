import assert from 'node:assert/strict';
import test from 'node:test';

import { SecureOfflineQueue } from './secure-offline-queue.ts';

const SUBJECT = '11111111-1111-4111-8111-111111111111';
const STORE = '22222222-2222-4222-8222-222222222222';
const NOW = new Date('2026-07-14T09:00:00Z');

function memoryStorage(available = true) {
  let value = null;
  return {
    storage: {
      async isAvailable() { return available; },
      async read() { return value; },
      async write(next) { value = next; },
      async remove() { value = null; },
    },
    value: () => value,
  };
}

function input(overrides = {}) {
  return {
    idempotencyKey: 'mobile-report:report-1',
    actionKind: 'incident_report',
    subjectId: SUBJECT,
    storeId: STORE,
    purpose: 'incident-report:v1',
    deviceOccurredAt: NOW.toISOString(),
    expiresAt: '2026-07-15T09:00:00Z',
    maxRetries: 3,
    request: {
      method: 'POST',
      path: '/v1/incidents',
      body: {
        storeId: STORE,
        incidentType: 'facility_issue_reported',
        sourceRef: 'mobile-report:report-1',
        redactedSummaryRef: 'redacted:structured-report-1',
      },
    },
    ...overrides,
  };
}

test('fails closed when protected storage is unavailable', async () => {
  const { storage } = memoryStorage(false);
  const queue = new SecureOfflineQueue(storage, () => NOW);

  await assert.rejects(queue.enqueue(input()), /secure_storage_unavailable/);
});

test('stores only a pending-sync structured request and deduplicates exact retry', async () => {
  const { storage, value } = memoryStorage();
  const queue = new SecureOfflineQueue(storage, () => NOW);

  const first = await queue.enqueue(input());
  const replay = await queue.enqueue(input());

  assert.equal(first.queueId, replay.queueId);
  assert.equal(first.status, 'pending_sync');
  assert.equal((await queue.pending(SUBJECT)).length, 1);
  assert.equal(value().includes('pending_sync'), true);
  assert.equal(value().includes('description'), false);
});

test('rejects raw restricted fields and idempotency rebinding', async () => {
  const { storage } = memoryStorage();
  const queue = new SecureOfflineQueue(storage, () => NOW);

  await assert.rejects(
    queue.enqueue(input({ request: { method: 'POST', path: '/v1/incidents', body: { rawMemo: 'pii' } } })),
    /restricted_offline_payload_forbidden/,
  );
  await queue.enqueue(input());
  await assert.rejects(
    queue.enqueue(input({ request: { ...input().request, body: { ...input().request.body, currentDanger: true } } })),
    /idempotency_key_rebound/,
  );
});

test('conflict stops automatic retry and expiry or logout purges protected data', async () => {
  const { storage, value } = memoryStorage();
  const queue = new SecureOfflineQueue(storage, () => NOW);
  const item = await queue.enqueue(input());

  const conflict = await queue.recordFailure(item.queueId, true);
  assert.equal(conflict.status, 'conflict');
  assert.equal((await queue.pending(SUBJECT)).length, 0);
  assert.deepEqual(await queue.statusCounts(SUBJECT), {
    pendingSync: 0,
    conflict: 1,
    terminalFailure: 0,
  });
  await queue.purgeScope(SUBJECT, 'incident-report:v1');
  assert.equal(value(), null);

  const expiredQueue = new SecureOfflineQueue(storage, () => new Date('2026-07-16T09:00:00Z'));
  await assert.rejects(
    expiredQueue.enqueue(input()),
    /invalid_queue_retention_window/,
  );
  await queue.enqueue(input());
  await queue.purgeAll();
  assert.equal(value(), null);
});

test('keeps action paths allowlisted and consent withdrawal purges only that purpose', async () => {
  const { storage } = memoryStorage();
  const queue = new SecureOfflineQueue(storage, () => NOW);
  await queue.enqueue(input({
    idempotencyKey: 'task-status:task-1:done',
    actionKind: 'task_status',
    purpose: 'staff-task:v1',
    request: { method: 'PATCH', path: '/v1/staff-tasks/task-1', body: { status: 'done' } },
  }));
  await queue.enqueue(input({
    idempotencyKey: 'attendance:subject:2026-07-14:clock_in',
    actionKind: 'clock_in',
    purpose: 'attendance_clock',
    request: { method: 'POST', path: '/v1/attendance/clock-in', body: { storeId: STORE } },
  }));

  await queue.purgeScope(SUBJECT, 'attendance_clock');
  const remaining = await queue.pending(SUBJECT);
  assert.deepEqual(remaining.map((item) => item.actionKind), ['task_status']);
  await assert.rejects(
    queue.enqueue(input({
      idempotencyKey: 'bad-path:1',
      actionKind: 'task_status',
      request: { method: 'PATCH', path: '/v1/incidents', body: { status: 'done' } },
    })),
    /invalid_queue_request/,
  );
});

test('allowlists only the exact F03 and F04 employee self-action routes', async () => {
  const { storage } = memoryStorage();
  const queue = new SecureOfflineQueue(storage, () => NOW);
  const vacancy = '33333333-3333-4333-8333-333333333333';
  const correction = '44444444-4444-4444-8444-444444444444';

  await queue.enqueue(input({
    idempotencyKey: 'f03-response:1',
    actionKind: 'vacancy_response',
    purpose: 'vacancy-response:v1',
    request: {
      method: 'POST',
      path: `/v1/vacancies/${vacancy}/responses/me`,
      body: { response: 'available', idempotency_key: 'f03-response:1' },
    },
  }));
  await queue.enqueue(input({
    idempotencyKey: 'f04-dispute:1',
    actionKind: 'attendance_correction_dispute',
    purpose: 'attendance-correction:v1',
    request: {
      method: 'POST',
      path: `/v1/attendance/corrections/${correction}/dispute`,
      body: { expectedVersion: 2, reason: '다시 확인 요청', evidenceRefs: [] },
    },
  }));

  assert.deepEqual(
    (await queue.pending(SUBJECT)).map((item) => item.actionKind),
    ['vacancy_response', 'attendance_correction_dispute'],
  );
  await assert.rejects(
    queue.enqueue(input({
      idempotencyKey: 'f03-cross-subject:1',
      actionKind: 'vacancy_response',
      request: {
        method: 'POST',
        path: `/v1/vacancies/${vacancy}/responses/another-user`,
        body: { response: 'available' },
      },
    })),
    /invalid_queue_request/,
  );
});
