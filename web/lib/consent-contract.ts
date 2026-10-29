import { boundedText, isUuid } from './bff-input';
import { CONSENT_TERMS, REQUIRED_PURPOSES } from './consent-terms';

export type PublishedConsentTerm = {
  purpose: string;
  channel: string;
  version: string;
  content_digest: string;
  source_ref: string;
  approval_state: string;
};
export type CurrentConsent = {
  purpose: string;
  channel: string;
  version: string;
  status: string;
  event_id: string | null;
  content_digest: string | null;
};
export type ConsentCommand = {
  purpose: string;
  channel: string;
  version: string;
  status: 'granted' | 'objected';
  contentDigest: string;
  expectedEventId: string | null;
  idempotencyKey: string;
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown> : null;
}

export function approvedTerm(term: PublishedConsentTerm): boolean {
  try {
    const url = new URL(term.source_ref);
    return term.approval_state === 'approved' && !term.version.startsWith('draft-')
      && /^[0-9a-f]{64}$/.test(term.content_digest)
      && url.protocol === 'https:' && !url.username && !url.password;
  } catch { return false; }
}

export function parseConsentTerms(payload: unknown): PublishedConsentTerm[] | null {
  const items = record(payload)?.items;
  if (!Array.isArray(items)) return null;
  const result: PublishedConsentTerm[] = [];
  for (const value of items) {
    const row = record(value);
    if (!row || !['purpose', 'channel', 'version', 'content_digest', 'source_ref', 'approval_state']
      .every((key) => typeof row[key] === 'string')) return null;
    result.push(row as PublishedConsentTerm);
  }
  return result;
}

export function parseCurrentConsents(payload: unknown): CurrentConsent[] | null {
  const items = record(payload)?.items;
  if (!Array.isArray(items)) return null;
  const result: CurrentConsent[] = [];
  for (const value of items) {
    const row = record(value);
    if (!row || !['purpose', 'channel', 'version', 'status'].every((key) => typeof row[key] === 'string')) return null;
    if (row.event_id != null && !isUuid(row.event_id)) return null;
    if (row.content_digest != null && (typeof row.content_digest !== 'string' || !/^[0-9a-f]{64}$/.test(row.content_digest))) return null;
    result.push({ ...row, event_id: row.event_id ?? null, content_digest: row.content_digest ?? null } as CurrentConsent);
  }
  return result;
}

export function approvedConsentSatisfied(records: readonly CurrentConsent[], terms: readonly PublishedConsentTerm[]): boolean {
  return REQUIRED_PURPOSES.every((purpose) => {
    const term = terms.find((item) => item.purpose === purpose && item.channel === 'web');
    const consent = records.find((item) => item.purpose === purpose && item.channel === 'web');
    return term && approvedTerm(term) && consent?.status === 'granted'
      && consent.event_id !== null && consent.version === term.version
      && consent.content_digest === term.content_digest;
  });
}

export function consentCommand(value: unknown): ConsentCommand | null {
  const body = record(value);
  if (!body) return null;
  const purpose = boundedText(body.purpose, 200);
  const channel = boundedText(body.channel, 100);
  const version = boundedText(body.version, 100);
  const idempotencyKey = boundedText(body.idempotencyKey, 200);
  if (!purpose || !channel || !version || !idempotencyKey
    || (body.status !== 'granted' && body.status !== 'objected')
    || typeof body.contentDigest !== 'string' || !/^[0-9a-f]{64}$/.test(body.contentDigest)
    || (body.expectedEventId !== null && !isUuid(body.expectedEventId))) return null;
  return { purpose, channel, version, idempotencyKey, status: body.status,
    contentDigest: body.contentDigest, expectedEventId: body.expectedEventId as string | null };
}

export function termCommand(term: PublishedConsentTerm, records: readonly CurrentConsent[], status: 'granted' | 'objected', key: string): ConsentCommand {
  return { purpose: term.purpose, channel: term.channel, version: term.version, status,
    contentDigest: term.content_digest, idempotencyKey: key,
    expectedEventId: records.find((item) => item.purpose === term.purpose && item.channel === term.channel)?.event_id ?? null };
}

export async function loadConsentContext(): Promise<{ terms: PublishedConsentTerm[]; records: CurrentConsent[] } | null> {
  try {
    const [termsResponse, recordsResponse] = await Promise.all([
      fetch('/api/consents?view=terms', { cache: 'no-store' }),
      fetch('/api/consents?view=mine', { cache: 'no-store' }),
    ]);
    if (!termsResponse.ok || !recordsResponse.ok) return null;
    const terms = parseConsentTerms(await termsResponse.json());
    const records = parseCurrentConsents(await recordsResponse.json());
    return terms && records ? { terms, records } : null;
  } catch { return null; }
}

/** Synthetic fixture metadata is only returned by the existing non-production E2E branch. */
export const E2E_CONSENT_TERMS: PublishedConsentTerm[] = [
  ...CONSENT_TERMS.map((term) => ({ purpose: term.purpose, channel: 'web' })),
  ...['attendance_tracking', 'location_verification', 'photo_evidence', 'work_notifications']
    .map((purpose) => ({ purpose, channel: 'web' })),
  { purpose: 'grant_application_preparation', channel: 'product' },
].map((term) => ({ ...term, version: 'e2e-only-v1', content_digest: 'a'.repeat(64),
  source_ref: 'https://example.invalid/e2e-only-consent', approval_state: 'approved' }));
