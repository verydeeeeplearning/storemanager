import { afterEach, describe, expect, it, vi } from 'vitest';

import { loadManagerBriefing } from '@/lib/manager-server';

/**
 * 서버 로더 `loadManagerBriefing` -> FastAPI HTTP -> PostgreSQL 관통 시험.
 *
 * p8e2(2026-10-11, 사용자 결정): 브라우저가 부르지 않는 브리핑 BFF route 를 제거했다.
 * 화면은 서버 로더가 백엔드 `/v1/manager/briefings/today` 를 직접 부르므로, 이 시험도 같은 로더를 부른다.
 */

vi.mock('server-only', () => ({}));
vi.mock('@/lib/auth', () => ({ getVerifiedIdentity: vi.fn() }));
// `E2E_MOCK` 고정 fixture 훅은 요청 쿠키를 읽는다. 이 시험은 실제 FastAPI 응답을 보므로 훅을 끈다.
vi.mock('@/lib/manager-briefing-e2e', () => ({ e2eManagerBriefing: async () => undefined }));

const originalApiUrl = process.env.STOREOS_API_URL;

describe.skipIf(process.env.STOREOS_BFF_PG_INTEGRATION !== '1')(
  'Server loader -> FastAPI HTTP -> PostgreSQL',
  () => {
    afterEach(() => {
      if (originalApiUrl === undefined) delete process.env.STOREOS_API_URL;
      else process.env.STOREOS_API_URL = originalApiUrl;
    });

    it('returns the exact durable ManagerCase seeded by the pytest PG fixture', async () => {
      const apiUrl = process.env.STOREOS_BFF_LIVE_API_URL;
      const caseId = process.env.STOREOS_BFF_LIVE_CASE_ID;
      if (!apiUrl || !caseId) throw new Error('live loader integration inputs missing');

      process.env.STOREOS_API_URL = apiUrl;
      expect(vi.isMockFunction(globalThis.fetch)).toBe(false);
      const briefing = await loadManagerBriefing({
        actorId: 'bff-live-owner',
        tenantId: '11111111-1111-1111-1111-111111111111',
        role: 'owner',
        accessToken: 'bff-owner-token',
      });

      expect(briefing).not.toBeNull();
      const items = [...(briefing?.decision_items ?? []), ...(briefing?.in_progress_items ?? [])];
      const projected = items.filter((item) => item.case_id === caseId);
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
