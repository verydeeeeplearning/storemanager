/**
 * 직원 앱의 **단일 네트워크 관문** — `app/index.tsx`에서 추출 (PLAN_47 2.1).
 *
 * 화면이 15곳에서 이 함수를 쓴다. 그런데 **테스트가 0건**이었다 — 액세스 토큰을 싣는
 * 자리인데도. base URL 처리가 틀어지면 **토큰이 엉뚱한 곳으로 간다.**
 *
 * 🔒 `baseUrl`이 비면 **요청을 만들지 않는다.** 상대 경로로 떨어지면 앱 번들 호스트로
 * 토큰이 실려 나간다 — 설정 누락이 조용한 유출이 되면 안 된다.
 *
 * ⚠️ **헤더 병합 순서는 원본 그대로 유지했다**(호출자 헤더가 뒤에 온다). 즉 호출자가
 * `authorization`을 덮을 수 있다. 현재 호출자 15곳 중 그러는 곳은 없지만 **구조적으로는
 * 가능**하고, 이 파일의 테스트가 그 사실을 드러낸다. 바꾸는 것은 동작 변경이라 추출과
 * 섞지 않았다 — 고칠지는 별도 판단이다.
 */

export class ApiRequestError extends Error {
  // ⚠️ 파라미터 프로퍼티(`readonly status: number`)를 쓰지 않는다 — Node 의 strip-only
  //    TypeScript 모드가 지원하지 않아 `node --test` 에서 즉시 SyntaxError 다.
  //    원본 화면 코드는 파라미터 프로퍼티였고, 그래서 그 파일은 애초에 테스트가 불가능했다.
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiRequestError';
    this.status = status;
  }
}

export const MISSING_BASE_URL = 'EXPO_PUBLIC_STOREOS_API_URL이 설정되지 않았습니다.';

export type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

export type ApiRequestDeps = {
  baseUrl: string;
  accessToken: string;
  fetchImpl?: FetchLike;
  /** 응답 detail → 사용자 문구. 화면과 같은 매핑을 쓰도록 주입한다. */
  toMessage: (detail: string | undefined, status: number) => string;
};

export async function apiRequest<T>(
  deps: ApiRequestDeps,
  path: string,
  options: RequestInit = {},
): Promise<T> {
  // 🔒 base URL 이 없으면 **fetch 를 부르지 않는다** — 상대 경로 폴백은 토큰 유출이다.
  if (!deps.baseUrl) throw new Error(MISSING_BASE_URL);
  const call = deps.fetchImpl ?? fetch;
  const response = await call(`${deps.baseUrl}${path}`, {
    ...options,
    headers: {
      authorization: `Bearer ${deps.accessToken}`,
      'content-type': 'application/json',
      ...(options.headers as Record<string, string> | undefined),
    },
  });
  const payload = (await response.json().catch(() => ({}))) as { detail?: string };
  if (!response.ok) {
    throw new ApiRequestError(deps.toMessage(payload.detail, response.status), response.status);
  }
  return payload as T;
}

/** 끝 슬래시를 지운 base URL. `''`이면 미설정이다. */
export function normalizeBaseUrl(value: string | undefined | null): string {
  return (value ?? '').replace(/\/$/, '');
}
