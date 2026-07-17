import { describe, expect, it } from 'vitest';

import { parseIncidentList } from './incident-types';

describe('incident owner contract', () => {
  it('accepts the bounded incident summary and rejects completion-like drift', () => {
    const value = {
      items: [{
        incidentId: 'incident-1',
        storeId: 'store-1',
        incidentType: 'facility_issue_reported',
        severity: 'S2',
        confidence: 0.8,
        state: 'needs_takeover',
        startedAt: '2026-07-14T07:00:00Z',
        nextCheckAt: '2026-07-14T07:15:00Z',
        humanFirstRequired: true,
        runbookStatus: 'blocked_unreviewed',
      }],
    };

    expect(parseIncidentList(value)).toHaveLength(1);
    expect(parseIncidentList({ ...value, items: [{ ...value.items[0], state: 'safe' }] }))
      .toBeNull();
    expect(parseIncidentList({ ...value, items: [{ ...value.items[0], severity: 'done' }] }))
      .toBeNull();
  });
});
