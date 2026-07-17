import assert from 'node:assert/strict';
import test from 'node:test';

import { buildIncidentIntake, incidentOptions } from './incident-intake.ts';

test('builds a structured ref-only incident report with a bounded follow-up', () => {
  const payload = buildIncidentIntake({
    storeId: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
    incidentType: 'safety_or_medical',
    reportId: 'report-20260714-0001',
    currentDanger: true,
    majorOperationalImpact: true,
    now: new Date('2026-07-14T07:00:00Z'),
  });

  assert.equal(payload.sourceRef, 'mobile-report:report-20260714-0001');
  assert.equal(
    payload.redactedSummaryRef,
    'redacted:structured-mobile-report:report-20260714-0001',
  );
  assert.equal(payload.nextCheckAt, '2026-07-14T07:15:00.000Z');
  assert.deepEqual(payload.facts, []);
  assert.equal(JSON.stringify(payload).includes('description'), false);
});

test('keeps the mobile incident type allowlist aligned with the bounded domain', () => {
  assert.deepEqual(
    incidentOptions.map((item) => item.value),
    [
      'payment_system_outage',
      'critical_staff_absence',
      'agent_connector_failure',
      'facility_issue_reported',
      'safety_or_medical',
      'privacy_or_security',
    ],
  );
});

test('preserves unknown current danger instead of assuming safety', () => {
  const payload = buildIncidentIntake({
    storeId: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
    incidentType: 'facility_issue_reported',
    reportId: 'report-20260714-unknown',
    currentDanger: null,
    majorOperationalImpact: false,
    now: new Date('2026-07-14T07:00:00Z'),
  });

  assert.equal(payload.currentDanger, null);
});
