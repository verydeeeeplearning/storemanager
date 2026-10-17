import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';
import { hasSameOrigin, isUuid } from '@/lib/bff-input';
import {
  SALES_IMPORT_MAX_BASE64_CHARS,
  confirmCommand,
  importCommand,
} from '@/lib/sales-import';
import { proxyUpstream } from '@/lib/upstream';

/**
 * 매출 파일 가져오기 BFF 공용 전달 함수 (P71-F050·F051).
 *
 * 🔒 브라우저가 보낸 본문을 그대로 넘기지 않는다. 허용 필드만 다시 만들어 전달한다
 *    (`importCommand`, `confirmCommand`). 업스트림이 엄격해서 안전한 것과 BFF가 막는 것은 다르다.
 * 🔒 파일은 base64로 오므로 다른 BFF보다 본문 한도가 크다. 한도는 파일 한도(1MiB)에서 계산한다.
 * 🔒 역할 판정은 하지 않는다. 역할과 매장 범위는 백엔드가 같은 트랜잭션에서 판정하고, 여기서는
 *    그 결과(403)를 그대로 돌려준다. BFF가 역할 표를 따로 가지면 두 곳이 갈라진다.
 */

const BODY_LIMIT = SALES_IMPORT_MAX_BASE64_CHARS + 8192;
const DATE = /^\d{4}-\d{2}-\d{2}$/;

type Input = {
  /** 업스트림 경로. 센서가 `path:` 이름 인자를 읽으므로 리터럴로 넘긴다. */
  path: string;
  method: 'GET' | 'POST';
  command?: 'preview' | 'confirm';
  /** GET에서 통과시킬 질의 인자 이름. 값은 이름별 규칙으로 다시 검증한다. */
  query?: readonly ('store_id' | 'limit' | 'date_from' | 'date_to')[];
};

function safeQuery(request: Request, allowed: readonly string[]): string | null {
  const incoming = new URL(request.url).searchParams;
  const out = new URLSearchParams();
  for (const [name, value] of incoming) {
    if (!allowed.includes(name) || out.has(name)) return null;
    const valid =
      (name === 'store_id' && isUuid(value)) ||
      (name === 'limit' && /^[1-9]\d{0,2}$/.test(value)) ||
      ((name === 'date_from' || name === 'date_to') && DATE.test(value));
    if (!valid) return null;
    out.set(name, value);
  }
  return out.toString();
}

export async function forwardSalesImport(request: Request, input: Input): Promise<NextResponse> {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });
  const api = process.env.STOREOS_API_URL;
  if (!api || !identity.accessToken) {
    return NextResponse.json({ detail: 'sales_import_not_configured' }, { status: 503 });
  }

  let body: string | undefined;
  if (input.method === 'POST') {
    if (!hasSameOrigin(request)) return NextResponse.json({ detail: 'invalid_origin' }, { status: 403 });
    if (request.headers.get('content-type')?.split(';')[0].trim().toLowerCase() !== 'application/json') {
      return NextResponse.json({ detail: 'json_required' }, { status: 415 });
    }
    if (Number(request.headers.get('content-length') ?? 0) > BODY_LIMIT) {
      return NextResponse.json({ detail: 'request_too_large' }, { status: 413 });
    }
    const raw = await request.text().catch(() => null);
    if (raw === null || raw.length > BODY_LIMIT) {
      return NextResponse.json({ detail: 'request_too_large' }, { status: 413 });
    }
    let parsed: unknown = null;
    try {
      const json: unknown = JSON.parse(raw);
      parsed = input.command === 'confirm' ? confirmCommand(json) : importCommand(json);
    } catch {
      parsed = null;
    }
    if (parsed === null) return NextResponse.json({ detail: 'invalid_sales_import' }, { status: 422 });
    body = JSON.stringify(parsed);
  }

  let search = '';
  if (input.method === 'GET') {
    const query = safeQuery(request, input.query ?? []);
    if (query === null) return NextResponse.json({ detail: 'invalid_query' }, { status: 422 });
    search = query ? `?${query}` : '';
  }

  const response = await proxyUpstream(`${api.replace(/\/$/, '')}${input.path}${search}`, {
    method: input.method,
    headers: {
      authorization: `Bearer ${identity.accessToken}`,
      ...(body === undefined ? {} : { 'content-type': 'application/json' }),
    },
    ...(body === undefined ? {} : { body }),
  });
  response.headers.set('cache-control', 'no-store');
  return response;
}
