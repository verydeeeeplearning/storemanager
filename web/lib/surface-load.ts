import { gateFlagOf } from '@/lib/feature-flags';
import { decideOpsLoad, type OpsLoad } from '@/lib/ops-deep';

/**
 * **클라이언트 구획 하나를 불러오고 3상태로 판정한다** (PLAN_59 Phase 5).
 *
 * ## 🔴 왜 이것이 없어서 아홉 화면이 같은 실수를 했나
 *
 * 판정 기계(`decideOpsLoad` · `classifyFailure` · `failureCopy`)는 **이미 다 있었는데**
 * 그것을 부르는 클라이언트 경로가 없었다. 그래서 화면마다 자기 `Load` 타입을 새로 만들고
 * (`{loading|failed|forbidden|ok}` 식), **응답 status 를 버린 뒤** 403 말고는 전부
 * `failed` 하나로 접었다. 그 결과가 리뷰 B-02 다 — 게이트(503)와 장애(500)가
 * **11화면 중 9화면에서 글자 하나 다르지 않았다.**
 *
 * 🔒 **status 를 버리지 않는 것이 요점이다.** 버리는 순간 "다시 시도하면 열릴 실패" 와
 *    "영원히 안 열릴 차단" 이 같은 값이 되고, 그 뒤로는 어떤 문구를 써도 둘을 가를 수 없다.
 *
 * ⚠️ **중단(abort)은 실패가 아니다.** 화면을 떠나서 취소된 요청을 `unavailable` 로 그리면
 *    사용자가 보지도 않는 화면에 오류가 남고, 되돌아왔을 때 그 오류가 먼저 보인다.
 *    그래서 중단은 `null` 로 돌려주고 **호출자가 아무것도 하지 않게** 한다.
 */
export async function loadSurface<T>(
  url: string,
  parse: (value: unknown) => T | null,
  signal?: AbortSignal,
): Promise<OpsLoad<T> | null> {
  let status = 0;
  let ok = false;
  let payload: unknown = null;
  try {
    const response = await fetch(url, { cache: 'no-store', signal });
    status = response.status;
    ok = response.ok;
    payload = await response.json().catch(() => null);
  } catch {
    if (signal?.aborted) return null;
    // 🔒 연결 자체가 안 된 것은 **일시 장애**다 — 다시 시도하면 열릴 수 있다.
    return { kind: 'unavailable', reason: 'transient' };
  }
  if (signal?.aborted) return null;
  return decideOpsLoad(status, ok, payload, parse, gateFlagOf);
}

/**
 * 한 구획이 **두 경로**를 함께 읽을 때의 판정.
 *
 * 🔒 **게이트가 이긴다.** 둘 중 하나가 안 열렸으면 화면이 성립하지 않으므로, 그것을
 *    일시 장애로 말하면 사용자가 열리지 않을 재시도를 반복한다.
 * 🔒 그다음이 실패다. 둘 다 성공해야 `ok` — 한쪽만 읽고 그리면 **없는 것**과
 *    **확인 못 한 것**이 같아진다.
 */
export function combineLoads<A, B>(a: OpsLoad<A>, b: OpsLoad<B>): OpsLoad<[A, B]> {
  if (a.kind === 'gated') return a;
  if (b.kind === 'gated') return b;
  if (a.kind === 'unavailable') return a;
  if (b.kind === 'unavailable') return b;
  return { kind: 'ok', data: [a.data, b.data] };
}
