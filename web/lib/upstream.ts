import { NextResponse } from 'next/server';

const UPSTREAM_TIMEOUT_MS = 10_000;

type UpstreamInit = { method?: string; headers?: Record<string, string>; body?: string };

// 레거시 표면 라우트 공용 업스트림 호출 — 연결 실패(502)/타임아웃(504)을 JSON으로 번역하고,
// 정상 응답은 status/body passthrough 계약을 유지한다(manager-bff의 하드닝 비대칭 해소).
export async function proxyUpstream(url: string, init: UpstreamInit = {}): Promise<NextResponse> {
  let upstream: Response;
  try {
    upstream = await fetch(url, {
      ...init,
      cache: 'no-store',
      signal: AbortSignal.timeout(UPSTREAM_TIMEOUT_MS),
    });
  } catch (error) {
    const timedOut = error instanceof Error && error.name === 'TimeoutError';
    return NextResponse.json(
      { detail: timedOut ? '운영 API 응답이 지연되고 있습니다. 잠시 후 다시 시도해 주세요.' : '운영 API에 연결할 수 없습니다.' },
      { status: timedOut ? 504 : 502 },
    );
  }
  return new NextResponse(await upstream.text(), {
    status: upstream.status,
    headers: { 'content-type': upstream.headers.get('content-type') ?? 'application/json' },
  });
}
