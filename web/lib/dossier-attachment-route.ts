import { createHash } from 'node:crypto';
import { hasSameOrigin, isUuid } from './bff-input';
import { attachmentDownloadCommand } from './dossier-attachments';
import { managerError } from './manager-bff';
import { managerProxyContext } from './manager-route';

export async function proxyDossierAttachmentDownload(request: Request, caseId: string) {
  if(!isUuid(caseId)||new URL(request.url).searchParams.size) return managerError(404,'dossier_route_not_found','준비실을 찾을 수 없습니다.',false,'준비실에서 다시 선택해 주세요.');
  const context=await managerProxyContext(['owner','hq_admin','store_manager']);
  if(!context.ok)return context.response;
  if(!hasSameOrigin(request))return managerError(403,'invalid_origin','요청 출처를 확인할 수 없습니다.',false,'준비실에서 다시 선택해 주세요.');
  if(request.headers.get('content-type')?.split(';')[0].trim()!=='application/json')return managerError(415,'json_required','요청 형식을 확인해 주세요.',false,'준비실에서 다시 선택해 주세요.');
  if(Number(request.headers.get('content-length')??0)>16384)return managerError(413,'request_too_large','선택한 자료가 너무 많습니다.',false,'자료를 나누어 선택해 주세요.');
  const raw=await request.text().catch(()=>null);
  if(raw===null||Buffer.byteLength(raw,'utf8')>16384)return managerError(413,'request_too_large','선택한 자료가 너무 많습니다.',false,'자료를 나누어 선택해 주세요.');
  let body;
  try{body=attachmentDownloadCommand(JSON.parse(raw));}catch{body=null;}
  if(!body)return managerError(422,'invalid_attachment_download','선택과 확인 항목을 확인해 주세요.',false,'원본 목록을 다시 확인해 주세요.');
  try{
    const upstream=await fetch(`${context.apiUrl.replace(/\/$/,'')}/v1/grants/dossiers/${caseId}/attachments/download`,{
      method:'POST',cache:'no-store',signal:AbortSignal.any([request.signal,AbortSignal.timeout(context.timeoutMs)]),
      headers:{authorization:`Bearer ${context.accessToken}`,'content-type':'application/json'},body:JSON.stringify(body),
    });
    if(!upstream.ok)return managerError(upstream.status,'attachment_download_refused','원본 자료를 내려받지 못했습니다.',upstream.status>=500,'원본 목록과 동의를 다시 확인해 주세요.');
    if(upstream.headers.get('content-type')!=='application/zip'||Number(upstream.headers.get('content-length')??0)>42*1024*1024)throw Error('invalid archive');
    const bytes=await upstream.arrayBuffer();
    const digest=createHash('sha256').update(Buffer.from(bytes)).digest('hex');
    if(bytes.byteLength>42*1024*1024||digest!==upstream.headers.get('x-content-sha256'))throw Error('archive differs');
    return new Response(bytes,{headers:{'content-type':'application/zip','cache-control':'no-store',
      'content-disposition':`attachment; filename="dossier-attachments-${caseId}.zip"`,'x-content-sha256':digest}});
  }catch{return managerError(503,'attachment_download_unavailable','원본 자료를 확인하지 못했습니다.',true,'잠시 뒤 원본 목록을 다시 확인해 주세요.');}
}
