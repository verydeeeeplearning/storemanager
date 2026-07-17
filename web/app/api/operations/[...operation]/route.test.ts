import { describe, expect, it, vi } from 'vitest';

import { POST } from './route';

vi.mock('@/lib/manager-route', () => ({
  managerProxyContext: vi.fn(async () => ({
    ok: true as const, accessToken: 'verified-token', apiUrl: 'https://api.example.com', timeoutMs: 5000,
  })),
}));

describe('POST /api/operations allowlist', () => {
  it('rejects client authority fields before authentication or upstream', async () => {
    const upstream = vi.fn(); vi.stubGlobal('fetch', upstream);
    const response = await POST(new Request('http://localhost/api/operations/templates', {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({
        storeId: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', operationKind: 'open',
        effectiveFrom: '2026-07-14T08:00:00+09:00', timezone: 'Asia/Seoul',
        calendarRule: 'daily', items: [{
          itemId: 'temperature', label: '냉장고 온도', requiredRole: 'staff', dueOffsetMinutes: 0,
          severityOnMiss: 'warning', evidenceRule: {
            allowedKinds: ['check'], minimumCount: 1, acknowledgmentRequired: false,
          }, privacyClass: 'internal',
        }],
        tenantId: 'attacker',
      }),
    }), { params: Promise.resolve({ operation: ['templates'] }) });
    expect(response.status).toBe(400);
    expect(upstream).not.toHaveBeenCalled();
  });

  it('rejects an oversized mutation before parsing or upstream', async () => {
    const upstream = vi.fn(); vi.stubGlobal('fetch', upstream);
    const response = await POST(new Request('http://localhost/api/operations/templates', {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ payload: 'x'.repeat(33 * 1024) }),
    }), { params: Promise.resolve({ operation: ['templates'] }) });
    expect(response.status).toBe(400);
    expect((await response.json()).code).toBe('manager_request_too_large');
    expect(upstream).not.toHaveBeenCalled();
  });
});
