import { managerCaseId, managerError, proxyManagerGet } from '@/lib/manager-bff';
import { proxyFeaturePost } from '@/lib/manager-feature-route';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ operation: string[] }> };

export async function GET(request: Request, { params }: Context) {
  const parts = (await params).operation;
  const caseId = parts.length === 1 ? managerCaseId(parts[0]) : null;
  if (!caseId) return managerError(404, 'dossier_route_not_found', '준비실을 찾을 수 없습니다.', false, '준비실 식별자를 다시 확인해 주세요.');
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({ ...context, path: `/v1/grants/dossiers/${caseId}`, requestSignal: request.signal });
}

export async function POST(request: Request, { params }: Context) {
  const parts = (await params).operation;
  const caseId = managerCaseId(parts[0] ?? '');
  if (!caseId) return managerError(400, 'invalid_dossier_id', '준비실 식별자가 올바르지 않습니다.', false, '준비실을 다시 선택해 주세요.');
  const actionKinds = {
    answers: 'dossier-answers', cancel: 'dossier-version', review: 'dossier-review',
    'manual-submission': 'dossier-manual-submission', supplements: 'dossier-supplement',
  } as const;
  if (parts.length === 2 && Object.hasOwn(actionKinds, parts[1])) {
    const action = parts[1] as keyof typeof actionKinds;
    return proxyFeaturePost(request, `/v1/grants/dossiers/${caseId}/${action}`, actionKinds[action]);
  }
  if (parts.length >= 4 && parts[1] === 'documents' && parts.at(-1) === 'select') {
    const documentRef = parts.slice(2, -1).join('/');
    if (!/^document:approved:[A-Za-z0-9._:/-]+$/.test(documentRef) || documentRef.length > 500) {
      return managerError(400, 'invalid_dossier_document_ref', '문서 참조가 올바르지 않습니다.', false, '승인된 문서 후보를 다시 선택해 주세요.');
    }
    return proxyFeaturePost(request, `/v1/grants/dossiers/${caseId}/documents/${documentRef}/select`, 'dossier-version');
  }
  return managerError(404, 'dossier_route_not_found', '지원하지 않는 준비실 변경입니다.', false, '준비실에서 다시 선택해 주세요.');
}
