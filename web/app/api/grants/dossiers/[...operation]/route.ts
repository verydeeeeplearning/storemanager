import { managerError, proxyManagerGet } from '@/lib/manager-bff';
import { dossierGetTarget, dossierPostTarget } from '@/lib/manager-catchall-routes';
import { proxyFeaturePost } from '@/lib/manager-feature-route';
import { managerProxyContext } from '@/lib/manager-route';
import { proxyDossierAttachmentDownload } from '@/lib/dossier-attachment-route';

/**
 * 경로 해소는 `manager-catchall-routes` 허용목록이 소유한다 (PLAN_49 M6.4).
 *
 * ⚠️ **거절 응답을 하나로 합쳤다**(2026-08-17). 전에는 식별자 오류 400 ·문서 참조 오류
 * 400 ·나머지 404 로 갈렸는데, 소비자가 0건이었고 갈라 두면 **추측 오라클**이 된다 —
 * 어느 조각이 맞았는지 응답이 알려준다. 허용목록 miss 는 전부 같은 404 다.
 */
type Context = { params: Promise<{ operation: string[] }> };

export async function GET(request: Request, { params }: Context) {
  const path = dossierGetTarget((await params).operation);
  if (!path) return managerError(404, 'dossier_route_not_found', '준비실을 찾을 수 없습니다.', false, '준비실 식별자를 다시 확인해 주세요.');
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({ ...context, path, requestSignal: request.signal });
}

export async function POST(request: Request, { params }: Context) {
  const parts = (await params).operation;
  if (parts.length === 3 && parts[1] === 'attachments' && parts[2] === 'download') {
    return proxyDossierAttachmentDownload(request, parts[0]);
  }
  const target = dossierPostTarget(parts);
  if (!target) return managerError(404, 'dossier_route_not_found', '지원하지 않는 준비실 변경입니다.', false, '준비실에서 다시 선택해 주세요.');
  return proxyFeaturePost(request, target.path, target.kind);
}
