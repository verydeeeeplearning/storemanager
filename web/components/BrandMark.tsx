/**
 * 마이파이소 브랜드 마크 · 락업 (PLAN_49 M0 · `_설계브리프` §2).
 *
 * 스프라이트(`BrandSprite`)의 심볼을 `<use>` 로 참조한다. 마크를 화면마다 인라인하면
 * gradient `id` 가 문서에 수십 번 중복돼 렌더가 어긋난다.
 *
 * 🔒 최소 크기를 지킨다 — 마크 32px · 락업 120px. 그보다 작으면 안경 쓴 얼굴이
 *    뭉개져 마스코트가 식별되지 않는다(`_설계브리프` §2 표).
 */

const MIN = {
  mark: 32,
  lockup: 120,
  wave: 64,
  thumbsup: 64,
  shrug: 64,
  // J 계열 서비스 아이콘 — 길찾기 자리(내비·허브 카드) 전용, 24px (`_설계브리프` §2).
  today: 24,
  store: 24,
  ops: 24,
} as const;

type Symbol = keyof typeof MIN;

const RATIO: Record<Symbol, number> = {
  mark: 1, // 140×140
  lockup: 480 / 150,
  wave: 1,
  thumbsup: 1,
  shrug: 1,
  today: 1,
  store: 1,
  ops: 1,
};

export function BrandMark({
  symbol = 'mark',
  size,
  label,
}: {
  symbol?: Symbol;
  size?: number;
  /** 장식이면 생략한다 — 옆에 서비스명 텍스트가 있으면 마크는 장식이다. */
  label?: string;
}) {
  const height = Math.max(size ?? MIN[symbol], MIN[symbol]);
  return (
    <svg
      className={`brand-mark brand-mark--${symbol}`}
      width={height * RATIO[symbol]}
      height={height}
      role={label ? 'img' : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
      focusable="false"
    >
      <use href={`#brand-${symbol}`} />
    </svg>
  );
}
