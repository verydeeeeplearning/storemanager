import { afterEach, describe, expect, it, vi } from 'vitest';

import { getVerifiedIdentity } from '@/lib/auth';

import { GET } from '@/app/api/manager/briefing/route';

vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: vi.fn() }));

const identity = vi.mocked(getVerifiedIdentity);
const originalApiUrl = process.env.STOREOS_API_URL;

describe.skipIf(process.env.STOREOS_BFF_PG_INTEGRATION !== '1')(
  'Next BFF -> FastAPI HTTP -> PostgreSQL',
  () => {
    afterEach(() => {
      if (originalApiUrl === undefined) delete process.env.STOREOS_API_URL;
      else process.env.STOREOS_API_URL = originalApiUrl;
    });

    it('returns the exact durable ManagerCase seeded by the pytest PG fixture', async () => {
      const apiUrl = process.env.STOREOS_BFF_LIVE_API_URL;
      const storeId = process.env.STOREOS_BFF_LIVE_STORE_ID;
      const caseId = process.env.STOREOS_BFF_LIVE_CASE_ID;
      if (!apiUrl || !storeId || !caseId) throw new Error('live BFF integration inputs missing');

      process.env.STOREOS_API_URL = apiUrl;
      identity.mockResolvedValue({
        actorId: 'bff-live-owner',
        tenantId: '11111111-1111-1111-1111-111111111111',
        role: 'owner',
        accessToken: 'bff-owner-token',
      });

      expect(vi.isMockFunction(globalThis.fetch)).toBe(false);
      const response = await GET(
        new Request(`http://next.local/api/manager/briefing?storeId=${storeId}`),
      );

      expect(response.status).toBe(200);
      expect(response.headers.get('cache-control')).toBe('no-store');
      const body = await response.json();
      const items = [...body.decision_items, ...body.in_progress_items];
      const projected = items.filter((item: { case_id: string }) => item.case_id === caseId);
      expect(projected).toHaveLength(1);
      expect(projected[0]).toMatchObject({
        case_id: caseId,
        feature_id: 'F06',
        title: '지원사업 검토',
        execution_status: 'not_executed',
        status_basis: 'INTERNAL_STATE',
        data_source_mode: 'LIVE',
      });
    });
  },
);
