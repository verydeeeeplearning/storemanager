import { createHash } from 'node:crypto';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { DELETE, GET, POST } from '@/app/api/consents/route';
import { getVerifiedIdentity } from '@/lib/auth';
import {
  approvedConsentSatisfied, parseConsentTerms, parseCurrentConsents, termCommand,
} from '@/lib/consent-contract';
import { requiresConsent } from '@/lib/consent-server';
import { REQUIRED_PURPOSES } from '@/lib/consent-terms';

// Request-local bindings only. All fetch calls use the actual FastAPI server.
vi.mock('server-only', () => ({}));
vi.mock('next/headers', () => ({ cookies: async () => ({ get: () => undefined }) }));
vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: vi.fn() }));
vi.mock('@/lib/e2e-branch', () => ({ e2eBranch: async () => null }));

const identity = vi.mocked(getVerifiedIdentity);

function commandRequest(method: string, body: unknown): Request {
  return new Request('http://next.local/api/consents', {
    method, headers: { 'content-type': 'application/json' }, body: JSON.stringify(body),
  });
}

async function currentConsents() {
  const response = await GET(new Request('http://next.local/api/consents?view=mine'));
  expect(response.status).toBe(200);
  const records = parseCurrentConsents(await response.json());
  if (records === null) throw new Error('real current-consent response violated its contract');
  return records;
}

describe.skipIf(process.env.STOREOS_BFF_CONSENT_INTEGRATION !== '1')(
  'Consent BFF -> FastAPI HTTP -> PostgreSQL (session binding replaced; no browser)',
  () => {
    afterEach(() => vi.unstubAllEnvs());

    it('preserves consent commands and closes the real gate after revocation', async () => {
      const apiUrl = process.env.STOREOS_BFF_LIVE_API_URL;
      const tenantId = process.env.STOREOS_BFF_LIVE_TENANT_ID;
      const actorId = process.env.STOREOS_BFF_LIVE_ACTOR_ID;
      if (!apiUrl || !tenantId || !actorId) throw new Error('consent BFF integration inputs missing');
      vi.stubEnv('STOREOS_API_URL', apiUrl);
      vi.stubEnv('E2E_MOCK', '0');
      identity.mockResolvedValue({ actorId, tenantId, role: 'owner', accessToken: 'bff-owner-token' });
      expect(vi.isMockFunction(globalThis.fetch)).toBe(false);

      expect(await currentConsents()).toEqual([]);
      expect(await requiresConsent()).toBe(true);
      const termsResponse = await GET(new Request('http://next.local/api/consents?view=terms'));
      expect(termsResponse.status).toBe(200);
      const terms = parseConsentTerms(await termsResponse.json());
      if (terms === null) throw new Error('real terms response violated its contract');
      expect(terms.map((term) => term.purpose).sort()).toEqual([...REQUIRED_PURPOSES].sort());

      const grants = new Map<string, { id: string; event_id: string; content_digest: string }>();
      for (const purpose of REQUIRED_PURPOSES) {
        const term = terms.find((item) => item.purpose === purpose)!;
        const digest = createHash('sha256').update(`synthetic consent BFF proof:${purpose}`).digest('hex');
        expect(term).toMatchObject({ version: 'bff-proof-v1', content_digest: digest, approval_state: 'approved' });
        const command = termCommand(term, [], 'granted', `bff-grant:${purpose}`);
        const created = await POST(commandRequest('POST', command));
        expect(created.status).toBe(201);
        const body = await created.json();
        expect(body.item).toMatchObject({ subject_id: actorId, status: 'granted', content_digest: digest });
        expect(body.item.event_id).toEqual(expect.any(String));
        grants.set(purpose, body.item);
        const replay = await POST(commandRequest('POST', command));
        expect(replay.status).toBe(201);
        expect(await replay.json()).toEqual(body);
      }

      const granted = await currentConsents();
      expect(granted).toHaveLength(REQUIRED_PURPOSES.length);
      for (const record of granted) {
        expect(record.event_id).toBe(grants.get(record.purpose)?.event_id);
        expect(record.content_digest).toBe(grants.get(record.purpose)?.content_digest);
      }
      expect(approvedConsentSatisfied(granted, terms)).toBe(true);
      expect(await requiresConsent()).toBe(false);

      const serviceTerm = terms.find((term) => term.purpose === 'service_terms')!;
      const stale = await POST(commandRequest('POST', termCommand(serviceTerm, [], 'objected', 'bff-stale')));
      expect(stale.status).toBe(409);
      expect(await currentConsents()).toEqual(granted);

      const serviceGrant = grants.get('service_terms')!;
      const revoke = {
        consentId: serviceGrant.id, expectedEventId: serviceGrant.event_id, idempotencyKey: 'bff-revoke',
      };
      const revokedResponse = await DELETE(commandRequest('DELETE', revoke));
      expect(revokedResponse.status).toBe(200);
      const revoked = await revokedResponse.json();
      expect(revoked.item).toMatchObject({ id: serviceGrant.id, status: 'revoked', content_digest: serviceGrant.content_digest });
      expect(revoked.item.event_id).not.toBe(serviceGrant.event_id);
      const revokeReplay = await DELETE(commandRequest('DELETE', revoke));
      expect(revokeReplay.status).toBe(200);
      expect(await revokeReplay.json()).toEqual(revoked);

      const after = await currentConsents();
      expect(after.find((item) => item.purpose === 'service_terms')).toMatchObject({
        status: 'revoked', event_id: revoked.item.event_id, content_digest: serviceGrant.content_digest,
      });
      expect(approvedConsentSatisfied(after, terms)).toBe(false);
      expect(await requiresConsent()).toBe(true);
      const historyResponse = await GET(new Request('http://next.local/api/consents?view=history'));
      expect(historyResponse.status).toBe(200);
      const history = await historyResponse.json();
      expect(history.items).toHaveLength(REQUIRED_PURPOSES.length + 1);
      const serviceHistory = history.items.filter((item: { purpose: string }) => item.purpose === 'service_terms');
      expect(serviceHistory.map((item: { eventType: string }) => item.eventType)).toEqual(['granted', 'revoked']);
      expect(serviceHistory.map((item: { eventId: string }) => item.eventId)).toEqual([serviceGrant.event_id, revoked.item.event_id]);
      expect(vi.isMockFunction(globalThis.fetch)).toBe(false);
    }, 30_000);
  },
);
