import { afterEach, describe, expect, it, vi } from 'vitest';
import { GET, POST } from './route';
import { command, STORE } from '@/lib/operation-scheduling.test-data';

vi.mock('@/lib/manager-route', () => ({ managerProxyContext: vi.fn(async () => ({
  ok: true as const, accessToken: 'verified-token', apiUrl: 'https://api.example.test', timeoutMs: 5000,
})) }));
afterEach(() => { vi.unstubAllGlobals(); vi.clearAllMocks(); });

describe('HQ03 explicit declaration BFF', () => {
  it('forwards an explicit reviewed pin and canonical store UUID', async () => {
    const upstream = vi.fn<typeof fetch>(async () => Response.json({ data: { sessionId: 'created' } }, { status: 201 }));
    vi.stubGlobal('fetch', upstream);
    const response = await POST(new Request('http://localhost/api/operations/sessions', {
      method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(command),
    }), { params: Promise.resolve({ operation: ['sessions'] }) });
    expect(response.status).toBe(201);
    expect(upstream).toHaveBeenCalledOnce();
    expect(JSON.parse(String(upstream.mock.calls[0][1]?.body))).toEqual(command);
  });
  it('forwards the current-effective store and kind query', async () => {
    const upstream = vi.fn<typeof fetch>(async () => Response.json({ data: {} })); vi.stubGlobal('fetch', upstream);
    const response = await GET(new Request(`http://localhost/api/operations/declarations/effective?storeId=${STORE}&operationKind=open`), {
      params: Promise.resolve({ operation: ['declarations', 'effective'] }),
    });
    expect(response.status).toBe(200);
    expect(String(upstream.mock.calls[0][0])).toContain(`/v1/operations/declarations/effective?storeId=${STORE}&operationKind=open`);
  });
  it.each([
    { ...command, tenantId: 'forged' }, { ...command, expectedContentSha256: undefined },
    { ...command, declarationRef: undefined }, { ...command, templateVersion: 2 },
  ])('rejects incomplete, mismatched or forged selector before upstream', async (body) => {
    const upstream = vi.fn(); vi.stubGlobal('fetch', upstream);
    const result = await POST(new Request('http://localhost/api/operations/sessions', {
      method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body),
    }), { params: Promise.resolve({ operation: ['sessions'] }) });
    expect(result.status).toBe(400); expect(upstream).not.toHaveBeenCalled();
  });
  it.each(['operationKind=open&operationKind=close', 'operationKind=other', 'operationKind=open&at=2099-01-01'])('rejects unsupported effective selector %s', async (query) => {
    const upstream = vi.fn(); vi.stubGlobal('fetch', upstream);
    const result = await GET(new Request(`http://localhost/api/operations/declarations/effective?storeId=${STORE}&${query}`), {
      params: Promise.resolve({ operation: ['declarations', 'effective'] }),
    });
    expect(result.status).toBe(400); expect(upstream).not.toHaveBeenCalled();
  });
});


it('forwards only the scoped F02 roster GET without extending shared staff-task selection',async()=>{
 const upstream=vi.fn<typeof fetch>(async()=>Response.json({items:[]}));vi.stubGlobal('fetch',upstream);
 const response=await GET(new Request(`http://localhost/api/operations/assignable-members?storeId=${STORE}`),{params:Promise.resolve({operation:['assignable-members']})});
 expect(response.status).toBe(200);
 expect(String(upstream.mock.calls[0][0])).toBe(`https://api.example.test/v1/operations/assignable-members?storeId=${STORE}`);
});


it('preserves F02 roster read denial from the authoritative backend',async()=>{
 const upstream=vi.fn<typeof fetch>(async()=>Response.json({detail:'forbidden'},{status:403}));vi.stubGlobal('fetch',upstream);
 const response=await GET(new Request(`http://localhost/api/operations/assignable-members?storeId=${STORE}`),{params:Promise.resolve({operation:['assignable-members']})});
 expect(response.status).toBe(403);
 expect(upstream).toHaveBeenCalledOnce();
});
