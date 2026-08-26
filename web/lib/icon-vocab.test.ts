import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { primaryNav } from '@/lib/nav';
import { SETTINGS_ENTRIES } from '@/lib/settings-nav';

/**
 * **한 글리프 = 한 뜻** (PLAN_59 Phase 8 · 리뷰 F-09 · F-11).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-26)
 *
 * | 항목 | 글리프 | 그 글리프의 `<title>` |
 * |---|---|---|
 * | `결제 · 구독` | `ic-key` | `로그인 · 인증` |
 * | `등록 진행` | `ic-grant` | `지원사업 공고` (그 화면은 `/store/grants` 로 따로 있다) |
 * | `계정` | `ic-settings` | `설정` — **부모 내비와 같은 글리프** |
 *
 * `lib/icons.ts` 머리말이 이미 규칙을 적어 두었다 — *"길찾기·상태를 뜻하는 24px 단색
 * 스트로크"*, 한 글리프 한 뜻. 어휘에 결제·등록·계정 글리프가 **없었던 것**이 근인이다.
 *
 * ## 🔒 이 센서가 지키는 사실
 *
 * *"글리프가 31개 있다"* 가 아니라 **"두 항목이 같은 글리프를 쓰지 않는다"** 다. 앞엣것은
 * 파일이 존재하기만 해도 참이고, 그렇게 참인 채로 셋이 남의 글리프를 빌려 쓰고 있었다.
 */

const NAV_ITEMS = [
  ...primaryNav.map((item) => ({ where: `내비 ${item.label}`, icon: item.icon })),
  ...SETTINGS_ENTRIES.map((entry) => ({ where: `설정 ${entry.label}`, icon: entry.icon })),
];

/**
 * **뜻이 같아서** 같은 글리프를 쓰는 짝 — 여기 없는 중복은 결함이다.
 *
 * 🔒 규칙은 *한 글리프 한 뜻*이지 *한 글리프 한 자리*가 아니다. 알림함과 알림 설정은
 *    같은 것을 가리키므로 같은 종을 쓰는 편이 낫다 — 그 설정이 무엇을 조정하는지
 *    말해 준다. 리뷰가 지목한 `설정`/`계정` 은 그 반대였다: 계정은 설정의 일부가
 *    아닌데 **계정 글리프가 없어서** 부모 것을 빌렸다.
 *
 * 🔴 첫 판은 *중복 개수*를 세다가 이 둘을 결함으로 보고했다. 잰 것이 규칙이 아니라
 *    규칙의 그림자였다.
 *
 * ⚠️ 뜻이 같은지는 기계가 못 판단한다. 그래서 등재하고 **여집합**을 센다 — 새 충돌은
 *    빨개지고(결정을 강제한다), 여기 적힌 공유가 사라져도 빨개진다(낡은 목록을 막는다).
 *    [[register-gaps-as-sensors]]
 */
const SHARED_ON_PURPOSE: Record<string, string> = {
  bell: '알림 — 받은 알림함과 그 설정',
  store: '매장 — 매장 화면과 그 등록·관리',
};

function duplicatedIcons(items: readonly { where: string; icon: string }[]): string[] {
  const byIcon = new Map<string, string[]>();
  for (const { where, icon } of items) byIcon.set(icon, [...(byIcon.get(icon) ?? []), where]);
  return Array.from(byIcon.entries())
    .filter(([, users]) => users.length > 1)
    .map(([icon]) => icon)
    .sort();
}

describe('길찾기 글리프 — 한 글리프 한 뜻 (리뷰 F-11)', () => {
  it('전제 — 항목을 실제로 훑는다', () => {
    // 🔒 0건이면 아래가 공허하다([[register-gaps-as-sensors]]).
    expect(NAV_ITEMS.length).toBeGreaterThan(8);
  });

  it('뜻이 갈리는데 같은 글리프를 쓰는 자리가 없다', () => {
    expect(
      duplicatedIcons(NAV_ITEMS),
      '중복 목록이 등재와 어긋난다 — 새 충돌이거나 낡은 등재다',
    ).toEqual(Object.keys(SHARED_ON_PURPOSE).sort());
  });

  it('등재된 공유마다 왜 같은 뜻인지 적혀 있다', () => {
    for (const [icon, why] of Object.entries(SHARED_ON_PURPOSE)) {
      expect(why.length, icon + ' 의 사유가 비어 있다').toBeGreaterThan(5);
    }
  });

  it('🔒 검사기가 실제로 잡는다 (양성·음성 대조)', () => {
    // 양성 — 고치기 전 상태 그대로. `설정`(내비)과 `계정`(설정 목록)이 같은 글리프였다.
    expect(
      duplicatedIcons([
        { where: '내비 설정', icon: 'settings' },
        { where: '설정 계정', icon: 'settings' },
      ]),
    ).toEqual(['settings']);
    // 음성 — 서로 다른 글리프는 잡지 않는다.
    expect(
      duplicatedIcons([
        { where: '내비 설정', icon: 'settings' },
        { where: '설정 계정', icon: 'account' },
      ]),
    ).toEqual([]);
  });
});

/* ────────────────────────────────────────────────────────────────────────────
   F-09 — 이름이 같은 컴포넌트가 둘
   ──────────────────────────────────────────────────────────────────────── */

const ROOT = join(process.cwd(), '..');
const COMPONENTS = join(ROOT, 'web', 'components');

function files(dir: string): string[] {
  const out: string[] = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...files(full));
    else if (/\.tsx$/.test(entry.name) && !/\.test\.tsx$/.test(entry.name)) out.push(full);
  }
  return out;
}

/** `components/ui/charts.tsx` 가 내보내는 이름 — 공용 어휘다. */
function sharedChartNames(): string[] {
  const source = readFileSync(join(COMPONENTS, 'ui', 'charts.tsx'), 'utf8');
  return [...source.matchAll(/^export function ([A-Z]\w+)/gm)].map((m) => m[1]);
}

describe('공용 차트 어휘를 가리는 로컬 정의 (리뷰 F-09)', () => {
  const shared = sharedChartNames();

  it('전제 — 공용 어휘를 실제로 읽는다', () => {
    expect(shared.length).toBeGreaterThan(3);
    expect(shared).toContain('HeatCell');
  });

  it('같은 이름을 다른 파일이 다시 정의하지 않는다', () => {
    /*
      🔴 `ScheduleApprovalBoard.tsx` 가 자기 `HeatCell` 을 따로 정의했고, 그 파일은 공용
         모듈을 import 하지 않으므로 **로컬 정의가 조용히 이겼다**. 같은 종류의 칸이 두 색
         언어(`--st-*` 6톤 vs `.heat--{work,night,warn,off,vacant}` 5종)로 그려졌다.
      ⚠️ 두 벌인 것 자체가 결함은 아니다 — 뜻이 다르면 두 벌이 옳다. 결함은 **이름이
         같아서 코드만 보고는 두 벌인 줄 알 수 없는 것**이다. 그래서 이름을 센다.
    */
    const clashes: string[] = [];
    for (const file of files(COMPONENTS)) {
      if (file.endsWith(join('ui', 'charts.tsx'))) continue;
      const source = readFileSync(file, 'utf8');
      for (const name of shared) {
        if (new RegExp(`^(?:export )?function ${name}\\b`, 'm').test(source)) {
          clashes.push(`${file.split(/[\\/]/).slice(-2).join('/')}: ${name}`);
        }
      }
    }
    expect(clashes).toEqual([]);
  });

  it('🔒 검사기가 실제로 잡는다 (양성·음성 대조)', () => {
    const probe = (source: string) => /^(?:export )?function HeatCell\b/m.test(source);
    expect(probe('function HeatCell({ cell }) {')).toBe(true);
    expect(probe('export function HeatCell({ tone }) {')).toBe(true);
    // 음성 — **사용**은 재정의가 아니다. 이것까지 잡으면 공용 어휘를 쓰는 것이 금지된다.
    expect(probe('  <HeatCell tone={t} label={l} />')).toBe(false);
  });
});
