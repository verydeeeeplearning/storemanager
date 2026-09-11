import { describe, expect, it } from 'vitest';
import { approvedConsentSatisfied, approvedTerm, consentCommand, E2E_CONSENT_TERMS, termCommand, type CurrentConsent } from './consent-contract';

const eventId = '99999999-9999-4999-8999-999999999999';
const terms = E2E_CONSENT_TERMS.filter((term) => term.channel === 'web');
const records: CurrentConsent[] = terms.map((term) => ({ ...term, status: 'granted', event_id: eventId }));

describe('approved consent decision contract', () => {
  it('requires the current exact document and an immutable event for every required purpose', () => {
    expect(approvedConsentSatisfied(records, terms)).toBe(true);
    for (const change of [{ status: 'revoked' }, { event_id: null }, { content_digest: 'b'.repeat(64) }, { version: 'old' }]) {
      expect(approvedConsentSatisfied([{ ...records[0], ...change }, ...records.slice(1)], terms)).toBe(false);
    }
    expect(approvedConsentSatisfied(records, [])).toBe(false);
  });
  it('rejects drafts, retired terms and unsafe document links', () => {
    for (const change of [{ version: 'draft-v1' }, { approval_state: 'retired' }, { source_ref: 'javascript:alert(1)' }, { source_ref: 'https://user:password@terms.example/test' }]) {
      expect(approvedTerm({ ...terms[0], ...change })).toBe(false);
    }
  });
  it('the form command crosses the real BFF parser with exact digest and current event', () => {
    const body = termCommand(terms[0], records, 'granted', 'same-command');
    expect(consentCommand(body)).toEqual(body);
    expect(body.expectedEventId).toBe(eventId);
    expect(body.contentDigest).toBe(terms[0].content_digest);
    expect(consentCommand({ ...body, expectedEventId: undefined })).toBeNull();
    expect(consentCommand({ ...body, contentDigest: undefined })).toBeNull();
    expect(consentCommand({ ...body, idempotencyKey: ' ' })).toBeNull();
  });
});
