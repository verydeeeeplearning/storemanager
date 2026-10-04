import type { NextResponse } from 'next/server';

import {
  managerError,
  managerRequestMaxBytes,
  proxyManagerGet,
  proxyManagerJson,
} from '@/lib/manager-bff';
import type { KeyedMutation } from '@/lib/manager-conversation-bff';
import { managerProxyContext } from '@/lib/manager-route';

/** 본문 크기를 먼저 재고 JSON 으로 읽는다. 실패는 `null` 로 접어 검사기가 거절하게 한다. */
export async function readBoundedJson(request: Request): Promise<unknown> {
  const declared = Number(request.headers.get('content-length') ?? '0');
  if (Number.isFinite(declared) && declared > managerRequestMaxBytes) return null;
  try {
    const text = await request.text();
    if (Buffer.byteLength(text, 'utf8') > managerRequestMaxBytes) return null;
    return JSON.parse(text);
  } catch {
    return null;
  }
}

export function invalidManagerRequest(code: string, message: string): NextResponse {
  return managerError(400, code, message, false, '화면을 새로 고친 뒤 다시 시도해 주세요.');
}

export async function proxyConversationGet(
  request: Request,
  path: string,
  query: Readonly<Record<string, string>>,
  upstreamDetails: ReadonlySet<string>,
) {
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerGet({
    ...context,
    path,
    query,
    upstreamDetails,
    requestSignal: request.signal,
  });
}

export async function proxyConversationPost<T>(
  request: Request,
  path: string,
  mutation: KeyedMutation<T>,
  upstreamDetails: ReadonlySet<string>,
) {
  const context = await managerProxyContext();
  if (!context.ok) return context.response;
  return proxyManagerJson({
    ...context,
    path,
    body: mutation.body,
    idempotencyKey: mutation.idempotencyKey,
    upstreamDetails,
    requestSignal: request.signal,
  });
}
