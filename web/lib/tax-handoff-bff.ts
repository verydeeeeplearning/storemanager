import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';
import { isUuid } from '@/lib/bff-input';
import { proxyUpstream } from '@/lib/upstream';

/**
 * 세무 담당자 전달 파일 BFF 공용 전달 함수 (P71-F027).
 *
 * 🔒 읽기 전용이다. 질의 인자는 이름별로 다시 검증하고 모르는 이름과 중복은 거절한다.
 * 🔒 역할 판정은 하지 않는다. 역할, 매장 범위, 유료 기능은 백엔드가 같은 트랜잭션에서 판정하고
 *    BFF는 그 결과(403)를 그대로 돌려준다. BFF가 역할 표를 따로 가지면 두 곳이 갈라진다.
 * 🔒 파일은 바이트 그대로 전달한다. 본문을 문자열로 읽으면 UTF-8 BOM이 사라져 표 계산
 *    프로그램에서 한글이 깨지므로 `proxyUpstream`(문자열 전달)을 쓰지 않는다.
 */

const DATE = /^\d{4}-\d{2}-\d{2}$/;
const ALLOWED = ['store_id', 'period_start', 'period_end'] as const;
const FILE_TIMEOUT_MS = 20_000;

type Input = {
  /** 업스트림 경로. 센서가 `path:` 이름 인자를 읽으므로 리터럴로 넘긴다. */
  path: string;
  /** 참이면 CSV 바이트를 그대로 전달한다. */
  binary?: boolean;
};

function safeQuery(request: Request): string | null {
  const incoming = new URL(request.url).searchParams;
  const out = new URLSearchParams();
  for (const [name, value] of incoming) {
    if (!(ALLOWED as readonly string[]).includes(name) || out.has(name)) return null;
    const valid = name === 'store_id' ? isUuid(value) : DATE.test(value);
    if (!valid) return null;
    out.set(name, value);
  }
  return ALLOWED.every((name) => out.has(name)) ? out.toString() : null;
}

function passHeaders(upstream: Response): Headers {
  const headers = new Headers();
  for (const name of ['content-type', 'content-disposition', 'x-content-sha256']) {
    const value = upstream.headers.get(name);
    if (value) headers.set(name, value);
  }
  headers.set('cache-control', 'no-store');
  return headers;
}

export async function forwardTaxHandoff(request: Request, input: Input): Promise<NextResponse> {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });
  const api = process.env.STOREOS_API_URL;
  if (!api || !identity.accessToken) {
    return NextResponse.json({ detail: 'tax_handoff_not_configured' }, { status: 503 });
  }
  const query = safeQuery(request);
  if (query === null) return NextResponse.json({ detail: 'invalid_query' }, { status: 422 });
  const url = `${api.replace(/\/$/, '')}${input.path}?${query}`;
  const headers = { authorization: `Bearer ${identity.accessToken}` };

  if (!input.binary) {
    const response = await proxyUpstream(url, { method: 'GET', headers });
    response.headers.set('cache-control', 'no-store');
    return response;
  }

  let upstream: Response;
  try {
    upstream = await fetch(url, {
      method: 'GET',
      headers,
      cache: 'no-store',
      signal: AbortSignal.timeout(FILE_TIMEOUT_MS),
    });
  } catch {
    return NextResponse.json({ detail: '운영 API에 연결할 수 없습니다.' }, { status: 502 });
  }
  if (!upstream.ok) {
    // 오류 본문은 새로 쓴다. 상태만 전달하고 업스트림 문구를 그대로 내보내지 않는다.
    return NextResponse.json(
      { detail: 'tax_handoff_upstream_error' },
      { status: upstream.status, headers: { 'cache-control': 'no-store' } },
    );
  }
  return new NextResponse(await upstream.arrayBuffer(), {
    status: upstream.status,
    headers: passHeaders(upstream),
  });
}
