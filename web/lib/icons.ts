/**
 * UI 아이콘 이름 — **의존 0 모듈** (PLAN_55 Phase A).
 *
 * 정본은 `archive/prototypes/데모웹앱/아이콘/` 의 SVG 28종이다. 이 목록은 그 파일명을 그대로
 * 옮긴 것이고, 생성기(`scripts/build-icon-sprite.mjs`)와 센서(`icon-sprite.test.ts`)가
 * 같은 목록을 읽는다.
 *
 * 🔒 **여기에 서버 전용 의존을 들이지 않는다.** 내비·셸·화면이 전부 이 파일을 읽으므로,
 *    import 하나가 클라이언트 번들을 통째로 오염시킨다 — tsc·vitest 는 통과하고
 *    `next build` 만 잡는다(`import-pulls-the-whole-file`).
 *
 * 🔒 **마스코트(J 계열)와 다른 계통이다.** J 는 *브랜드가 말을 거는* 자리(허브 카드·
 *    온보딩)에 쓰는 컬러 일러스트고, 여기 28종은 *길찾기·상태*를 뜻하는 24px 단색
 *    스트로크다. 한 줄에 섞으면 획 굵기와 색 계통이 갈린다 — 그것이 §0.1 B 다.
 */

export const ICON_NAMES = [
  'account',
  'alert',
  'bell',
  'bell-off',
  'camera',
  'campaign',
  'card',
  'check',
  'consent',
  'grant',
  'handraise',
  'help',
  'home',
  'key',
  'link',
  'lock',
  'more',
  'offline',
  'ops',
  'people',
  'pin',
  'register',
  'schedule',
  'search',
  'settlement',
  'settings',
  'shield',
  'signal',
  'store',
  'sync',
  'today',
  'warn',
] as const;

export type IconName = (typeof ICON_NAMES)[number];
