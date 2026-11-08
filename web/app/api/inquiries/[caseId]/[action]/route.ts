import { NextResponse } from 'next/server';

import { getVerifiedIdentity } from '@/lib/auth';
import { boundedText, isUuid } from '@/lib/bff-input';
import { supportCaseId } from '@/lib/support-inquiry';
import { proxyUpstream } from '@/lib/upstream';

type Context = { params: Promise<{ caseId: string; action: string }> };
type Action = 'assign' | 'reply' | 'confirm' | 'close' | 'reopen';

function scopedStore(request: Request): string | null {
  const value = new URL(request.url).searchParams.get('storeId');
  return isUuid(value) ? value : null;
}

function upstreamBase(): string | null {
  const value = process.env.STOREOS_API_URL;
  return value ? value.replace(/\/$/, '') : null;
}

function objectBody(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

function positiveVersion(value: unknown): number | null {
  return typeof value === 'number' && Number.isInteger(value) && value >= 1 ? value : null;
}

function supportMutation(action: Action, value: unknown): Record<string, unknown> | null {
  const input = objectBody(value);
  if (!input || Object.keys(input).some((key) => ![
    'expectedVersion', 'idempotencyKey', 'message', 'assigneeActorId',
  ].includes(key))) return null;
  const expectedVersion = positiveVersion(input.expectedVersion);
  const idempotencyKey = boundedText(input.idempotencyKey, 200);
  if (!expectedVersion || !idempotencyKey) return null;
  // 다시 열기는 답변처럼 이유 메시지가 필요하다. 담당자는 서버가 정한다.
  if (action === 'reply' || action === 'reopen') {
    const message = boundedText(input.message, 2000);
    return message ? { expectedVersion, message, idempotencyKey } : null;
  }
  if (action === 'assign') {
    if (input.assigneeActorId !== undefined) {
      const assigneeActorId = boundedText(input.assigneeActorId, 200);
      if (!assigneeActorId) return null;
      return { expectedVersion, assigneeActorId, idempotencyKey };
    }
    return { expectedVersion, idempotencyKey };
  }
  return { expectedVersion, idempotencyKey };
}

export async function POST(request: Request, { params }: Context) {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });
  const route = await params;
  const caseId = supportCaseId(route.caseId);
  const storeId = scopedStore(request);
  const base = upstreamBase();
  const actions: readonly Action[] = ['assign', 'reply', 'confirm', 'close', 'reopen'];
  if (!caseId || !storeId || !actions.includes(route.action as Action)) {
    return NextResponse.json({ detail: '문의 변경 범위가 올바르지 않습니다.' }, { status: 422 });
  }
  const raw = await request.json().catch(() => null);
  const body = supportMutation(route.action as Action, raw);
  if (!body) return NextResponse.json({ detail: '문의 변경 정보를 확인해 주세요.' }, { status: 422 });
  if (!base || !identity.accessToken) {
    return NextResponse.json({ detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' }, { status: 503 });
  }
  return proxyUpstream(
    `${base}/v1/inquiries/${encodeURIComponent(caseId)}/${route.action}?storeId=${encodeURIComponent(storeId)}`,
    {
      method: 'POST',
      headers: { authorization: `Bearer ${identity.accessToken}`, 'content-type': 'application/json' },
      body: JSON.stringify(body),
    },
  );
}
