import {
  managerCaseId,
  managerCaseCommandMutation,
  managerError,
  managerRequestMaxBytes,
  proxyManagerJson,
  type ManagerCaseCommand,
} from '@/lib/manager-bff';
import { managerProxyContext } from '@/lib/manager-route';

type Context = { params: Promise<{ caseId: string; command: string }> };

export async function POST(request: Request, { params }: Context) {
  const route = await params;
  const caseId = managerCaseId(route.caseId);
  const commands: ManagerCaseCommand[] = [
    'acknowledge', 'assign', 'reopen', 'manual-result', 'revise-plan',
    'resume-monitoring', 'stop', 'takeover',
  ];
  if (!caseId || !commands.includes(route.command as ManagerCaseCommand)) {
    return managerError(400, 'invalid_case_command', '케이스 제어 요청이 올바르지 않습니다.', false, '케이스에서 제공하는 작업을 다시 선택해 주세요.');
  }
  let raw: unknown;
  try {
    const text = await request.text();
    if (Buffer.byteLength(text, 'utf8') > managerRequestMaxBytes) throw new Error('too large');
    raw = JSON.parse(text);
  } catch {
    raw = null;
  }
  const command = route.command as ManagerCaseCommand;
  const body = managerCaseCommandMutation(command, raw);
  if (!body) {
    return managerError(400, 'invalid_case_mutation', '케이스 변경 정보가 올바르지 않습니다.', false, '화면을 새로 고친 뒤 다시 시도해 주세요.');
  }
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerJson({
    ...context,
    path: `/v1/manager/cases/${caseId}/${command}`,
    requestSignal: request.signal,
    body,
  });
}
