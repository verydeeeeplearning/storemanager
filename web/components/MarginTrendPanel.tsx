import { barHeights, parseTrendView } from '@/lib/margin-trend';

/**
 * 최근 매출·마진 **추이** (PLAN_54 C2 Phase 5).
 *
 * 🔴 이 화면을 "매출 분석" 이라 부르기 어려웠다 — 매출 금액도, 기간 비교도, 추이도 없는
 *    **단일 시점 마진표**였다.
 *
 * 🔒 **자료가 없는 날을 0 막대로 그리지 않는다.** 휴무일과 "매출이 0원인 날" 은 다르다.
 *    빈 자리로 두고, 몇 날이 비었는지 글자로 말한다.
 *
 * 🔒 **차트 라이브러리를 들이지 않는다.** 막대 N개에 번들을 얹으면 이 화면만 무거워지고,
 *    이 레포는 CSP·자립성 제약이 있는 자리도 있다. 높이 비율은 `margin-trend.ts` 가
 *    계산하고 여기는 그리기만 한다.
 */
export function MarginTrendPanel({ payload }: { payload: unknown }) {
  const view = parseTrendView(payload);
  // 🔒 못 읽었으면 아무것도 그리지 않는다 — 빈 상자를 남기면 "추이가 없다" 로 읽힌다.
  if (!view || view.points.length === 0) return null;

  const heights = barHeights(view.points);
  return (
    <section className="margin-trend" aria-labelledby="margin-trend-title">
      <h2 id="margin-trend-title" className="pending-wiring-what">
        최근 추이
      </h2>
      {view.comparison && <p className="reg-hint">{view.comparison}</p>}
      <ol className="margin-trend-bars">
        {view.points.map((point, index) => {
          const height = heights[index];
          return (
            <li key={point.date}>
              <span
                className="margin-trend-bar"
                data-empty={height === null}
                style={height === null ? undefined : { blockSize: `${Math.max(4, height * 100)}%` }}
                aria-hidden
              />
              {/* 🔒 값을 **글자로도** 남긴다 — 막대만 두면 화면 낭독기에는 아무것도 없다. */}
              <span className="reg-hint">
                {point.date.slice(5)}{' '}
                {point.salesKrw === null
                  ? '자료 없음'
                  : `${point.salesKrw.toLocaleString('ko-KR')}원`}
              </span>
            </li>
          );
        })}
      </ol>
      {view.quietDays > 0 && (
        <p className="reg-hint">
          {view.quietDays}일은 자료가 없어 비워 뒀습니다. 0원으로 세지 않았습니다.
        </p>
      )}
    </section>
  );
}
