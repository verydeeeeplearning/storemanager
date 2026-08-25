/**
 * 시각 어휘 프리미티브 7종 (PLAN_56 Phase 1).
 *
 * ## 무엇을 위한 층인가
 *
 * 시연 피드백 P7 — *"단순 금액이 찍혀 있는 것보다 다른 형태면 좋겠다"* — 의 답은
 * 차트를 더하는 것이 아니라 **숫자를 결정 가능한 형태로 바꾸는 것**이다(PLAN_56 §0.4).
 * 그러려면 화면마다 막대를 손으로 그리는 대신 의미가 고정된 어휘가 있어야 한다.
 *
 * 🔒 **외부 차트 라이브러리를 넣지 않는다.** CSS 와 인라인 SVG 로 만든다 —
 *    `.margin-trend-bar` 가 이미 그 방식이고, 토큰 일관성·번들·CSP 를 그대로 지킨다.
 *
 * 🔒 **새 색을 만들지 않는다.** 톤은 `--st-*` 6쌍이 전부다. `web/lib/brand-tokens.test.ts`
 *    가 CSS 구조로 그것을 강제하므로 여기서 색 리터럴을 쓰면 그 센서가 깨진다.
 *
 * ## 이 파일의 규칙 — 시각화는 틀려도 렌더에 성공한다
 *
 * 그래서 **거짓말이 될 수 있는 입력을 렌더 전에 거부**한다. 아래 넷은 `charts.test.tsx`
 * 가 고정한다:
 *
 * 1. 합이 안 맞는 구성은 **정규화하지 않고 거부** — 조용히 맞추면 지어낸 그림이 된다
 * 2. 자료 없는 칸은 **0 이 아니라 빈칸** — 0 은 "쟀더니 0" 이라는 뜻이다
 * 3. 그림 옆에는 **같은 값의 텍스트** — 그림에서 값을 못 읽으면 화면이 숫자를 잃는다
 * 4. 조각이 2개뿐인 도넛은 **막대로 대체** — 2조각 파이는 막대보다 나은 게 없다(§0.4.1)
 */

import type { CSSProperties, ReactNode } from 'react';

/** `--st-*` 토큰 6쌍 + 자료 없음. 그 밖의 색은 없다. */
export type ChartTone = 'user' | 'sys' | 'wait' | 'done' | 'error' | 'policy' | 'none';

export type ChartPart = {
  readonly key: string;
  readonly label: string;
  readonly value: number;
  readonly tone?: ChartTone;
};

/** 톤 → 면 색. 글자를 얹지 않는 면이라 `-bg` 가 아니라 `-fg` 를 쓴다(대비 확보). */
const FILL: Record<ChartTone, string> = {
  user: 'var(--st-user-fg)',
  sys: 'var(--st-sys-fg)',
  wait: 'var(--st-wait-fg)',
  done: 'var(--st-done-fg)',
  error: 'var(--st-error-fg)',
  policy: 'var(--st-policy-fg)',
  none: 'var(--line)',
};

const TONES: ChartTone[] = ['done', 'wait', 'user', 'policy', 'error', 'sys'];

/**
 * 값 + 단위.
 *
 * 🔴 **단위가 `원` 으로 못박혀 있었다.** 그래서 금액이 아닌 구성(매장 수·건수)을
 *    이 어휘로 그리면 범례가 `12원` 이라고 말한다 — 렌더에는 성공하고 **거짓말만
 *    한다**(이 파일이 막으려는 바로 그 실패 모양이다).
 */
function amount(value: number, unit: string): string {
  return `${value.toLocaleString('ko-KR')}${unit}`;
}

/** 금액 표기 — `Sparkline`·`Pareto` 의 `format` 기본값이다. */
function won(value: number): string {
  return amount(value, '원');
}

function percent(part: number, total: number): string {
  return `${((part / total) * 100).toFixed(1)}%`;
}

/**
 * 🔒 **합이 전체를 넘으면 `null`.** 넘는 구성을 비율로 눌러 맞추면 그림은 그럴듯한데
 *    사실이 아니다 — 그리지 않는 편이 낫다.
 */
function usableParts(total: number, parts: readonly ChartPart[]): ChartPart[] | null {
  if (!Number.isFinite(total) || total <= 0) return null;
  const usable = parts.filter((part) => Number.isFinite(part.value) && part.value > 0);
  if (usable.length === 0) return null;
  const sum = usable.reduce((acc, part) => acc + part.value, 0);
  if (sum > total) return null;
  return usable;
}

function Legend({
  total,
  parts,
  unit,
}: {
  total: number;
  parts: readonly ChartPart[];
  unit: string;
}) {
  return (
    <dl className="chart-legend">
      {parts.map((part, index) => (
        <div key={part.key} data-testid="chart-legend-row">
          <dt>
            <i className="chart-swatch" style={{ background: FILL[part.tone ?? TONES[index % TONES.length]] }} />
            {part.label}
          </dt>
          <dd>
            {amount(part.value, unit)}{' '}
            <span className="chart-share">{percent(part.value, total)}</span>
          </dd>
        </div>
      ))}
    </dl>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// ① 구성 막대 — 합계를 구성으로
// ─────────────────────────────────────────────────────────────────────────────

export function CompositionBar({
  label,
  total,
  parts,
  caption,
  unit = '원',
}: {
  label: string;
  total: number;
  parts: readonly ChartPart[];
  caption?: ReactNode;
  /** 범례가 붙일 단위. 기본은 금액이지만 **구성은 금액만이 아니다**(매장 수·건수). */
  unit?: string;
}) {
  const usable = usableParts(total, parts);
  if (!usable) return null;

  return (
    <div className="chart-composition" role="group" aria-label={label}>
      <div className="chart-composition-bar">
        {usable.map((part, index) => (
          <i
            key={part.key}
            data-testid="composition-segment"
            style={{
              inlineSize: percent(part.value, total),
              background: FILL[part.tone ?? TONES[index % TONES.length]],
            }}
          />
        ))}
      </div>
      {/* 🔒 그림만 두지 않는다 — 같은 값이 텍스트로도 읽혀야 한다. */}
      <Legend total={total} parts={usable} unit={unit} />
      {caption ? <p className="reg-hint">{caption}</p> : null}
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// ② 격차 막대 — 기준 대비 (0 중심 diverging)
// ─────────────────────────────────────────────────────────────────────────────

export function DeltaBar({
  label,
  value,
  max,
  unit,
  positiveIsGood = true,
}: {
  label: string;
  /** `null` 이면 비교 기준이 없다는 뜻 — 0 과 다르다. */
  value: number | null;
  max: number;
  unit: string;
  positiveIsGood?: boolean;
}) {
  // 🔒 기준이 없으면 그리지 않는다. 0%p 로 그리면 "기준과 같다" 는 거짓 신호가 된다.
  if (value === null || !Number.isFinite(value) || max <= 0) return null;

  const sign = value === 0 ? 'zero' : value > 0 ? 'positive' : 'negative';
  const good = value === 0 ? null : value > 0 === positiveIsGood;
  const share = Math.min(Math.abs(value) / max, 1) * 50;
  /*
    🔴 **원시 부동소수가 그대로 화면에 떴다** (실측 2026-08-25: `−4.1881%p`).
       계약값은 계산 결과라 자리수가 없고, **표시 자리수를 정하는 것은 화면의 일**이다.
       그 한 줄을 안 해서 격차 막대가 소수 넷째 자리까지 읽어 줬다.
    🔒 값을 반올림하는 것이 아니라 **문구만** 반올림한다 — 막대 길이는 원값을 쓴다.
  */
  const shown = Math.abs(value).toFixed(1);
  const text =
    sign === 'zero'
      ? `${label} — 기준과 같습니다`
      : `${label} — ${value > 0 ? '+' : '−'}${shown}${unit}`;

  return (
    <div className="chart-delta" role="img" aria-label={text} data-sign={sign} data-good={good}>
      <span className="chart-delta-track">
        {sign !== 'zero' && (
          <i
            style={
              {
                insetInlineStart: sign === 'negative' ? `${50 - share}%` : '50%',
                inlineSize: `${share}%`,
              } as CSSProperties
            }
          />
        )}
      </span>
      <span className="chart-delta-text">{text}</span>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// ③ 스파크라인 — 추이 + 기준선
// ─────────────────────────────────────────────────────────────────────────────

export type SparkPoint = {
  readonly key: string;
  /** 🔒 `null` = 그날 자료가 없다. **0 과 다르다.** */
  readonly value: number | null;
};

export function Sparkline({
  label,
  points,
  baseline,
  format = won,
}: {
  label: string;
  points: readonly SparkPoint[];
  baseline?: { value: number; label: string };
  format?: (value: number) => string;
}) {
  if (points.length === 0) return null;
  const values = points.map((point) => point.value).filter((v): v is number => v !== null);
  const peak = Math.max(...values, baseline?.value ?? 0, 1);

  return (
    <div className="chart-spark" role="group" aria-label={label}>
      <ol className="chart-spark-bars">
        {points.map((point) => (
          <li key={point.key}>
            {/* 🔒 막대는 자기만의 트랙 안에서 자란다 — `.margin-trend-track` 과 같은 이유다.
                라벨과 한 상자에 두면 flex 가 높은 막대만 눌러 **값 차이를 지운다**. */}
            <span className="chart-spark-track">
              <span
                data-testid="spark-point"
                /* 🔴 자료 없는 날을 0 높이로 그리면 "그날 매출이 0" 이라는 거짓이 된다.
                   점선 빈 칸으로 그려 **재지 못했다** 를 말한다(`.margin-trend-bar` 선례). */
                data-empty={point.value === null ? 'true' : 'false'}
                style={
                  point.value === null
                    ? undefined
                    : { blockSize: `${Math.max(4, (point.value / peak) * 100)}%` }
                }
              />
            </span>
            <span className="reg-hint">
              {point.key}
              <br />
              {point.value === null ? '자료 없음' : format(point.value)}
            </span>
          </li>
        ))}
      </ol>
      {baseline ? (
        <p className="chart-spark-baseline" data-testid="spark-baseline">
          {baseline.label} — {format(baseline.value)}
        </p>
      ) : null}
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// ④ 사분면 — 두 축의 중앙값으로 나눈 네 구역
// ─────────────────────────────────────────────────────────────────────────────

export type QuadrantPoint = {
  readonly key: string;
  readonly label: string;
  readonly x: number;
  readonly y: number;
};

/**
 * 관측 **범위**를 상자 안쪽(8~92%)으로 편다.
 *
 * 🔴 처음엔 `value / max * 100%` 였다. 마진율이 0.53~0.73 이면 점이 전부 위쪽
 *    절반에 몰리고 **아래 절반이 통째로 빈다** — 빈 구역은 *"그 구역에 메뉴가 없다"*
 *    로 읽히는데 사실이 아니다. 0 이 의미 있는 원점이 아닌 축에서 0 기준 배치는 거짓말이다.
 *
 * 🔒 **가장자리에 딱 붙이지 않는다.** 100% 에 놓인 라벨은 상자 밖으로 잘려 나갔다
 *    (실측: 아메리카노). 안쪽 여백을 남긴다.
 *
 * 🔒 **값이 하나뿐이면 가운데.** 범위가 0 이면 나눗셈이 `Infinity`/`NaN` 이 되고,
 *    그 값은 CSS 에서 조용히 무시돼 점이 좌상단에 겹친다.
 */
const PLOT_PAD = 8;

function axis(values: readonly number[]): (value: number) => number {
  const low = Math.min(...values);
  const high = Math.max(...values);
  const span = high - low;
  if (span === 0) return () => 50;
  return (value) => PLOT_PAD + ((value - low) / span) * (100 - PLOT_PAD * 2);
}

function median(values: readonly number[]): number {
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 0 ? (sorted[mid - 1] + sorted[mid]) / 2 : sorted[mid];
}

export function Quadrant({
  label,
  points,
  xLabel,
  yLabel,
}: {
  label: string;
  points: readonly QuadrantPoint[];
  xLabel: string;
  yLabel: string;
}) {
  /* 🔒 점이 하나면 중앙값이 자기 자신이라 네 구역이 무의미하다 — 빈 사분면은
     "문제 없음" 으로 읽히므로 그리지 않는다. */
  if (points.length < 2) return null;

  const midX = median(points.map((point) => point.x));
  const midY = median(points.map((point) => point.y));
  const placeX = axis(points.map((point) => point.x));
  const placeY = axis(points.map((point) => point.y));

  return (
    <div className="chart-quadrant" role="group" aria-label={label}>
      {/* 🔒 십자선은 **중앙값 위치**를 따라간다. 50% 로 고정하면 편 좌표와 어긋나
          중앙값보다 작은 점이 선 오른쪽에 뜬다(실측 2026-08-25). */}
      <div
        className="chart-quadrant-plot"
        data-testid="quadrant-plot"
        style={
          {
            '--chart-mid-x': `${placeX(midX)}`,
            '--chart-mid-y': `${placeY(midY)}`,
          } as CSSProperties
        }
      >
        {points.map((point) => (
          <span
            key={point.key}
            data-testid="quadrant-point"
            data-zone={`${point.x >= midX ? 'high' : 'low'}-${point.y >= midY ? 'high' : 'low'}`}
            style={{
              insetInlineStart: `${placeX(point.x)}%`,
              insetBlockEnd: `${placeY(point.y)}%`,
            }}
          >
            {point.label}
          </span>
        ))}
      </div>
      <p className="reg-hint">
        가로 {xLabel} · 세로 {yLabel} · 가운데 선은 중앙값입니다
      </p>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// ⑤ 히트맵 셀 — 근무표
// ─────────────────────────────────────────────────────────────────────────────

export function HeatCell({ tone, label, note }: { tone: ChartTone; label: string; note?: string }) {
  /* 🔒 **비어 있음과 휴무는 다른 셀이다.** 배정이 없는 것(공석)과 쉬는 날을 같게
     그리면 공석이 안 보인다 — 근무표를 여는 이유가 대개 그것이다. */
  return (
    <span className="chart-heat" data-tone={tone}>
      {label}
      {note ? <small>{note}</small> : null}
    </span>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// ⑥ 파레토 — 기여 순위와 누적
// ─────────────────────────────────────────────────────────────────────────────

/** 상위 몇 개가 대부분을 만드는가 — 관례적 경계. */
export const PARETO_CUTOFF = 0.8;

export function ParetoList({
  label,
  items,
  format = won,
}: {
  label: string;
  items: readonly ChartPart[];
  format?: (value: number) => string;
}) {
  const usable = items.filter((item) => Number.isFinite(item.value) && item.value > 0);
  if (usable.length === 0) return null;

  const sorted = [...usable].sort((a, b) => b.value - a.value);
  const total = sorted.reduce((acc, item) => acc + item.value, 0);
  const peak = sorted[0].value;

  let running = 0;
  let cutoffMarked = false;

  return (
    <ol className="chart-pareto" aria-label={label}>
      {sorted.map((item) => {
        running += item.value;
        const cumulative = running / total;
        /* 🔒 경계는 **하나뿐**이다. 80% 를 넘는 모든 줄에 표시하면 "상위 몇 개" 라는
           문장이 성립하지 않는다. */
        const cutoff = !cutoffMarked && cumulative >= PARETO_CUTOFF;
        if (cutoff) cutoffMarked = true;
        return (
          /* 🔴 경계 줄이 **몇 %인지**를 싣는다. 화면이 "여기까지가 80%" 라고 적었는데
             실제 누적은 87% 였다 — 관례값(80)과 관측값(87)은 다른 숫자다. */
          <li
            key={item.key}
            data-testid="pareto-row"
            data-cutoff={cutoff ? 'true' : 'false'}
            data-cumulative={Math.round(cumulative * 100)}
          >
            <span className="chart-pareto-name">{item.label}</span>
            <span className="chart-pareto-bar">
              <i style={{ inlineSize: `${(item.value / peak) * 100}%` }} />
            </span>
            <span className="chart-pareto-value">{format(item.value)}</span>
            <span className="chart-pareto-cum">누적 {(cumulative * 100).toFixed(0)}%</span>
          </li>
        );
      })}
    </ol>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// ⑦ 도넛 — 한 단위의 구성 (PLAN_56 §0.4.1)
// ─────────────────────────────────────────────────────────────────────────────

/** 이보다 조각이 적으면 도넛으로 그리지 않는다 — 막대가 더 잘 읽힌다. */
export const DONUT_MIN_PARTS = 3;

export function Donut({
  label,
  total,
  parts,
  centerValue,
  centerLabel,
  unit = '원',
}: {
  label: string;
  total: number;
  parts: readonly ChartPart[];
  centerValue?: string;
  centerLabel?: string;
  /** 범례가 붙일 단위. `CompositionBar` 와 같은 뜻이다. */
  unit?: string;
}) {
  const usable = parts.filter((part) => Number.isFinite(part.value) && part.value > 0);
  if (!Number.isFinite(total) || total <= 0 || usable.length === 0) return null;
  /* 🔒 **합이 전체와 다르면 거부한다.** 도넛은 "전체가 100%" 라는 약속 위에 서므로,
     조각이 전체를 이루지 못하면 그림 자체가 거짓말이다. 구성 막대보다 엄격하다
     (막대는 남는 자리를 빈 칸으로 그릴 수 있지만 원은 그럴 수 없다). */
  const sum = usable.reduce((acc, part) => acc + part.value, 0);
  if (sum !== total) return null;

  /* 🔴 **2조각 파이는 막대 하나보다 나은 게 없다** (PLAN_56 §0.4.1). 각도로 두 값을
     비교할 일이 없고, 자리만 크게 먹는다. 조각이 늘면 그때 원이 값을 한다. */
  const shape = usable.length >= DONUT_MIN_PARTS ? 'donut' : 'bar';

  let cursor = 0;
  const stops = usable.map((part, index) => {
    const from = (cursor / total) * 100;
    cursor += part.value;
    const to = (cursor / total) * 100;
    const fill = FILL[part.tone ?? TONES[index % TONES.length]];
    return `${fill} ${from.toFixed(3)}% ${to.toFixed(3)}%`;
  });

  return (
    <div className="chart-donut" role="group" aria-label={label} data-shape={shape}>
      {shape === 'donut' ? (
        <div className="chart-donut-ring" style={{ background: `conic-gradient(${stops.join(', ')})` }}>
          {centerValue ? (
            <span className="chart-donut-center" data-testid="donut-center">
              <strong>{centerValue}</strong>
              {centerLabel ? <small>{centerLabel}</small> : null}
            </span>
          ) : null}
        </div>
      ) : (
        <div className="chart-composition-bar">
          {usable.map((part, index) => (
            <i
              key={part.key}
              style={{
                inlineSize: percent(part.value, total),
                background: FILL[part.tone ?? TONES[index % TONES.length]],
              }}
            />
          ))}
        </div>
      )}
      {/* 🔒 **모양이 바뀌어도 이름은 같다.** 가운데 값은 원이면 고리 안, 막대면 아래
          줄에 놓이지만 하는 일은 하나다 — *전체를 한마디로 부르는 값*. 테스트가 모양마다
          다른 이름을 찾게 하면 Phase 3 에서 조각이 늘어 원이 되는 순간 조용히 빗나간다. */}
      {shape === 'bar' && centerValue ? (
        <p className="chart-donut-inline" data-testid="donut-center">
          <strong>{centerValue}</strong>
          {centerLabel ? <span className="reg-hint"> {centerLabel}</span> : null}
        </p>
      ) : null}
      {/* 🔒 그림 옆에 같은 값의 텍스트가 항상 있다 — `conic-gradient` 는 표현이고
          정본은 이 목록이다. */}
      <Legend total={total} parts={usable} unit={unit} />
    </div>
  );
}
