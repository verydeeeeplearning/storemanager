/**
 * UI 아이콘 (PLAN_55 Phase A).
 *
 * 스프라이트(`IconSprite`)의 심볼을 `<use>` 로 참조한다. 원본이 `currentColor` 스트로크라
 * **글자색을 그대로 물려받는다** — 레일이 어두운 면에서 밝은 면으로 바뀌어도 아이콘이
 * 따라온다. 색을 여기서 정하지 않는 이유가 그것이다.
 *
 * 🔒 **길찾기 자리에 쓴다.** 데이터 표 안에 아이콘을 넣지 않는다(`_설계브리프` §2 규칙 6).
 *
 * 🔒 **기본은 장식이다.** 옆에 라벨 텍스트가 있으면 아이콘은 장식이고 스크린리더가 두 번
 *    읽으면 안 된다. 이름이 필요한 자리(아이콘 전용 버튼)만 `label` 을 준다.
 */

import type { IconName } from '@/lib/icons';

/** PoS 판독 하한 — `_설계브리프` §3.1 이 24px 을 서비스 아이콘 크기로 못박았다. */
const MIN = 16;

export function Icon({
  name,
  size = 24,
  label,
}: {
  name: IconName;
  size?: number;
  /** 생략하면 장식(`aria-hidden`). 아이콘 전용 버튼에서만 준다. */
  label?: string;
}) {
  const px = Math.max(size, MIN);
  return (
    <svg
      className="ic"
      width={px}
      height={px}
      viewBox="0 0 24 24"
      role={label ? 'img' : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
      focusable="false"
    >
      <use href={`#ic-${name}`} />
    </svg>
  );
}
