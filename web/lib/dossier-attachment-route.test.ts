import { afterEach, describe, expect, it, vi } from 'vitest';
import { createHash } from 'node:crypto';
vi.mock('./manager-route',()=>({managerProxyContext:vi.fn(async()=>({ok:true,apiUrl:'http://api.test',accessToken:'server-token',timeoutMs:1000}))}));
import { proxyDossierAttachmentDownload } from './dossier-attachment-route';
const id='11111111-1111-4111-8111-111111111111';
const body={expected_version:3,document_refs:['document:approved:file'],acknowledgements:['facts_checked','privacy_checked','attachments_checked','manual_submission_understood']};
function request(data:unknown=body,origin='http://local.test') {return new Request(`http://local.test/api/grants/dossiers/${id}/attachments/download`,{method:'POST',headers:{origin,'content-type':'application/json'},body:JSON.stringify(data)});}
afterEach(()=>vi.unstubAllGlobals());
describe('첨부 원본 binary BFF',()=>{
  it('실바이트와 해시를 유지하고 요청자가 보낸 권한 필드는 전달하지 않는다',async()=>{
    const bytes=new Uint8Array([0,255,1,254]);const digest=createHash('sha256').update(bytes).digest('hex');
    const fetcher=vi.fn<typeof fetch>(async()=>new Response(bytes,{headers:{'content-type':'application/zip','x-content-sha256':digest}}));
    vi.stubGlobal('fetch',fetcher);
    const response=await proxyDossierAttachmentDownload(request(),id);
    expect(new Uint8Array(await response.arrayBuffer())).toEqual(bytes);
    expect(response.headers.get('cache-control')).toBe('no-store');
    expect(new Headers(fetcher.mock.calls[0][1]?.headers).get('authorization')).toBe('Bearer server-token');
    expect((await proxyDossierAttachmentDownload(request({...body,actor_id:'spoof'}),id)).status).toBe(422);
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
  it('다른 출처와 내용이 다른 archive는 내려주지 않는다',async()=>{
    const fetcher=vi.fn(async()=>new Response(new Uint8Array([1]),{headers:{'content-type':'application/zip','x-content-sha256':'a'.repeat(64)}}));
    vi.stubGlobal('fetch',fetcher);
    expect((await proxyDossierAttachmentDownload(request(body,'https://foreign.test'),id)).status).toBe(403);
    expect(fetcher).not.toHaveBeenCalled();
    expect((await proxyDossierAttachmentDownload(request(),id)).status).toBe(503);
  });
});
