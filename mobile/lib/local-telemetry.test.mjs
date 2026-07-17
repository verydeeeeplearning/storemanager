import assert from 'node:assert/strict';
import test from 'node:test';

import { LocalTelemetry } from './local-telemetry.ts';

test('keeps a bounded local-only event contract with no payload or subject fields', () => {
  const telemetry = new LocalTelemetry(2);
  telemetry.record('vacancy_response', 'attempted', new Date('2026-07-14T09:00:00Z'));
  telemetry.record('vacancy_response', 'succeeded', new Date('2026-07-14T09:00:01Z'));
  telemetry.record('attendance_correction_status', 'failed', new Date('2026-07-14T09:00:02Z'));

  const snapshot = telemetry.snapshot();
  assert.equal(snapshot.length, 2);
  assert.deepEqual(Object.keys(snapshot[0]).sort(), ['name', 'occurredAt', 'outcome']);
  assert.equal(JSON.stringify(snapshot).includes('actor'), false);
  assert.equal(JSON.stringify(snapshot).includes('payload'), false);
  telemetry.clear();
  assert.deepEqual(telemetry.snapshot(), []);
});
