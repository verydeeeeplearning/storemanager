'use client';

import Link from 'next/link';

import { failureCopy } from '@/lib/error-surface';

/**
 * `G2` 전역 오류 바운더리 — 렌더·서버 컴포넌트에서 **잡히지 않은** 예외 (스토리보드 `G2`).
 *
 * 🔒 **여기까지 온 예외는 종류를 모른다.** 상태코드도 본문도 없이 `Error` 하나뿐이므로
 *    일시 장애로 본다 — 영구 차단으로 접으면 곧 복구될 장애에 "다시 시도할 수 없다"고
 *    말하게 된다. 상태를 아는 실패는 이 화면에 오지 않고 `DeepSurfaceState` 가 갈라 준다.
 *
 * 🔒 **막다른 곳에 두지 않는다.** 다시 시도(`reset`)와 홈(역할 분기)을 항상 준다.
 *
 * ⚠️ `digest` 는 서버가 남긴 오류 지문이다. 사용자에게 원인을 말해 주지는 못하지만
 *    문의할 때 읽어 줄 수 있는 유일한 값이라 그대로 보여 준다 — `G3`(오류 신고)이 아직
 *    없기 때문이다. 🔒 `error.message` 는 **싣지 않는다**: 서버 예외 문구가 그대로
 *    새어 나가면 내부 경로·질의가 노출된다.
 */
export default function GlobalRouteError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  const copy = failureCopy('transient');

  return (
    <main className="error-boundary">
      <section className="deep-state deep-state--transient">
        <p className="deep-state-title">{copy.title}</p>
        <p className="deep-state-hint">{copy.what}</p>
        <p className="deep-state-actions">
          <button className="deep-state-action" type="button" onClick={reset}>
            다시 시도
          </button>
          {copy.actions.map((action) => (
            <Link key={action.href} className="deep-state-action" href={action.href}>
              {action.label}
            </Link>
          ))}
        </p>
        {error.digest && <p className="deep-state-hint">오류 참조 {error.digest}</p>}
      </section>
    </main>
  );
}
