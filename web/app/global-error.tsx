'use client';

import './globals.css';

/**
 * `G2` 최후 바운더리 — **루트 레이아웃 자체가 터졌을 때** (스토리보드 `G2`).
 *
 * 🔒 **`app/error.tsx` 로는 이 경우를 못 잡는다.** 그 바운더리는 루트 레이아웃 *안*에서
 *    살기 때문에, 레이아웃이 던지면 함께 무너진다. Next 는 그때 이 파일로 문서를 통째로
 *    대체하므로 여기서는 `<html>`·`<body>` 를 직접 그려야 한다.
 *
 * 🔒 **여기서는 `next/link` 도 공용 컴포넌트도 쓰지 않는다.** 레이아웃이 무너진 상황에서
 *    라우터에 기대면 오류 화면조차 못 그린다. 순수 `<a>` 로 문서를 새로 연다 — 이 화면은
 *    "예쁘게"가 아니라 **반드시 뜨는 것**이 목적이다.
 *
 * 🔒 `error.message` 를 싣지 않는다 — 서버 예외 문구가 그대로 새어 나가면 내부 경로가
 *    노출된다. 사용자에게 필요한 것은 원인이 아니라 **다음 행동**이다.
 */
export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <html lang="ko">
      <body>
        <main className="error-boundary">
          <section className="deep-state deep-state--transient">
            <p className="deep-state-title">일시적인 오류입니다.</p>
            <p className="deep-state-hint">
              잠시 후 다시 시도해 주세요. 여러 번 눌러도 같은 처리가 두 번 일어나지 않습니다.
            </p>
            <p className="deep-state-actions">
              <button className="deep-state-action" type="button" onClick={reset}>
                다시 시도
              </button>
              {/* 역할 분기는 루트가 한다(`B0`) — 여기서 `/today` 로 보내면 직원이 못 여는
                  화면에 떨어진다. */}
              <a className="deep-state-action" href="/">
                홈으로 가기
              </a>
            </p>
            {error.digest && <p className="deep-state-hint">오류 참조 {error.digest}</p>}
          </section>
        </main>
      </body>
    </html>
  );
}
