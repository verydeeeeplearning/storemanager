import { managerCaseId } from '@/lib/manager-bff';
import { COMPLETION_DETAILS, completionConfirmMutation, completionReviewQuery } from '@/lib/manager-completion';
import { invalidManagerRequest, proxyConversationGet, proxyConversationPost, readBoundedJson } from '@/lib/manager-conversation-route';

type Context = { params: Promise<{ caseId: string }> };
export async function GET(request: Request, context: Context) {
  const caseId = managerCaseId((await context.params).caseId);
  const query = completionReviewQuery(new URL(request.url).searchParams);
  if (!caseId || !query) return invalidManagerRequest('invalid_completion_review', '현재 매장과 업무를 다시 확인해 주세요.');
  return proxyConversationGet(request, `/v1/manager/cases/${caseId}/completion-attestation`, query, COMPLETION_DETAILS);
}
export async function POST(request: Request, context: Context) {
  const caseId = managerCaseId((await context.params).caseId);
  const mutation = completionConfirmMutation(await readBoundedJson(request));
  if (!caseId || !mutation || new URL(request.url).searchParams.size) {
    return invalidManagerRequest('invalid_completion_confirmation', '완료 조건과 확인 내용을 다시 확인해 주세요.');
  }
  return proxyConversationPost(request, `/v1/manager/cases/${caseId}/completion-attestation`, mutation, COMPLETION_DETAILS);
}
