import {
  invalidManagerRequest, proxyConversationGet, proxyConversationPost, readBoundedJson,
} from '@/lib/manager-conversation-route';
import { MEMORY_DETAILS, memoryListQuery, memoryWriteMutation } from '@/lib/manager-memory';

export async function GET(request: Request) {
  const query = memoryListQuery(new URL(request.url).searchParams);
  if (!query) return invalidManagerRequest('invalid_memory_store', '기억을 볼 매장을 선택해 주세요.');
  return proxyConversationGet(request, '/v1/manager/memories', query, MEMORY_DETAILS);
}

export async function POST(request: Request) {
  const mutation = memoryWriteMutation(await readBoundedJson(request));
  if (!mutation) return invalidManagerRequest('invalid_memory_write', '기억할 내용을 다시 확인해 주세요.');
  return proxyConversationPost(request, '/v1/manager/memories', mutation, MEMORY_DETAILS);
}
