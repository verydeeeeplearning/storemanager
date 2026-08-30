import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { FEATURE_CODES, featureLabel } from '@/lib/entitlements';
import { featureDestination } from '@/lib/feature-destinations';
import { OPS_AREAS } from '@/lib/ops-areas';
import { SETTINGS_ENTRIES } from '@/lib/settings-nav';

/**
 * **누르기 전에 읽은 이름과 도착해서 읽는 이름이 같다** (PLAN_59 Phase 6 · 리뷰 A-09).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-26)
 *
 * 링크 라벨과 도착 화면 이름이 **23쌍 중 5쌍** 어긋났다.
 *
 * | 눌렀을 때 읽은 것 | 도착해서 읽은 것 |
 * |---|---|
 * | `자동화 범위 바꾸기` | `자동 처리 권한` |
 * | `근무표 보기` | `근무표 확정` |
 * | `근태·급여` | `근태 정정` |
 * | `재고·발주` | `재고 · 발주` |
 * | `사고 접수` | `사고 현황` |
 *
 * 가장 나쁜 것은 마지막이다 — 카드는 `사고 **접수**`(사용 가능)라고 했는데 도착 화면은
 * 조작 요소가 **0개**였다. 카드가 약속한 동사를 수행할 수 없다.
 *
 * ## 🔒 기존 센서가 못 보던 자리
 *
 * `e2e/demo/tests/06-no-contradiction.spec.ts:30` 이 *"허브가 `사용 가능` 이라 한 기능은
 * 눌러도 **잠겨 있지 않다**"* 를 지킨다 — **잠금 상태만** 본다. 이름과 동사가 맞는지는
 * 보지 않아서 `사고 접수` → `사고 현황` 이 통과했다.
 *
 * ⚠️ **화면 제목은 소스에서 읽는다.** 레지스트리에 제목을 한 벌 더 적으면 그것이 곧 두
 *    번째 정본이 되고, 화면 제목만 바뀐 날 이 검사가 **옛 이름에 대해 초록**이 된다
 *    ([[sync-list-cannot-count-itself]]).
 */

const ROOT = join(process.cwd(), '..');
const APP = join(ROOT, 'web', 'app');

/** 라우트 → 그 화면이 셸에 넘기는 `title`. */
function screenTitles(): Map<string, string> {
  const out = new Map<string, string>();
  const walk = (dir: string, segments: string[]) => {
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const full = join(dir, entry.name);
      if (entry.isDirectory()) {
        const isGroup = entry.name.startsWith('(') && entry.name.endsWith(')');
        walk(full, isGroup ? segments : [...segments, entry.name]);
      } else if (entry.name === 'page.tsx') {
        const source = readFileSync(full, 'utf8');
        const title = /\btitle="([^"]+)"/.exec(source)?.[1];
        if (title) out.set(`/${segments.join('/')}`, title);
      }
    }
  };
  walk(APP, []);
  return out;
}

/**
 * 두 이름이 **같은 것을 가리키는가**.
 *
 * 🔒 글자가 똑같기를 요구하지 않는다 — `체크리스트 현황 보기` → `체크리스트 현황` 처럼
 *    링크가 동사를 더하는 것은 옳다. 요구하는 것은 **한쪽이 다른 쪽을 담는 것**이다.
 * ⚠️ 가운뎃점 주위의 공백은 무시한다. `재고·발주` 와 `재고 · 발주` 는 같은 이름의 두 표기
 *    였고, 그것도 결함이었지만 이 검사가 잡을 종류는 아니다(표기 통일은 Phase 8).
 */
function agrees(label: string, title: string): boolean {
  const norm = (value: string) => value.replace(/\s*·\s*/g, '·').replace(/\s+/g, ' ').trim();
  const a = norm(label);
  const b = norm(title);
  return a.includes(b) || b.includes(a);
}

type Pair = { where: string; label: string; href: string };

describe('약속과 목적지 (리뷰 A-09)', () => {
  const titles = screenTitles();

  const pairs: Pair[] = [
    ...FEATURE_CODES.flatMap((feature) => {
      const destination = featureDestination(feature);
      return destination
        ? [{ where: `/store 카드 ${feature}`, label: featureLabel(feature), href: destination.href }]
        : [];
    }),
    ...OPS_AREAS.map((area) => ({
      where: `/ops ${area.id}`,
      label: area.hrefLabel,
      href: area.href,
    })),
    ...SETTINGS_ENTRIES.map((entry) => ({
      where: `/settings ${entry.id}`,
      label: entry.label,
      href: entry.href,
    })),
  ];

  it('전제 — 화면 제목과 링크 쌍을 실제로 읽어 낸다', () => {
    // 🔒 0건이면 아래가 전부 공허하다([[register-gaps-as-sensors]]).
    expect(titles.get('/store/incidents')).toBe('사고 현황');
    expect(titles.get('/settings/policy')).toBe('자동 처리 권한');
    expect(pairs.length).toBeGreaterThan(15);
  });

  it('링크가 약속한 이름이 도착 화면 이름과 어긋나지 않는다', () => {
    const broken = pairs
      .filter((pair) => {
        const title = titles.get(pair.href);
        // 🔒 제목을 못 읽은 목적지는 **통과시키지 않는다** — 아래 단언이 따로 잡는다.
        return title !== undefined && !agrees(pair.label, title);
      })
      .map((pair) => `${pair.where}: "${pair.label}" → ${pair.href} "${titles.get(pair.href)}"`);
    expect(broken, `약속과 목적지가 어긋난다:\n${broken.join('\n')}`).toEqual([]);
  });

  it('🔒 목적지의 제목을 하나도 빠짐없이 읽어 낸다', () => {
    /*
      ⚠️ 위 단언은 제목을 못 읽으면 **조용히 건너뛴다** — 페이지가 제목을 변수로 넘기게
         바뀌면 그 쌍이 검사에서 사라지고, 사라진 쌍은 실패하지 않는다
         (`[[refactor-blinds-the-sensor]]`). 그래서 읽어 낸 수를 따로 못박는다.
    */
    const unreadable = [
      ...new Set(pairs.filter((pair) => !titles.has(pair.href)).map((pair) => pair.href)),
    ];
    expect(unreadable, `제목을 못 읽은 목적지: ${unreadable.join(', ')}`).toEqual([]);
  });

  it('🔒 대조기가 실제로 어긋남을 잡는다 (양성 대조)', () => {
    expect(agrees('사고 접수', '사고 현황')).toBe(false);
    expect(agrees('근무표 보기', '근무표 확정')).toBe(false);
    // 음성 대조 — 옳은 쌍을 결함으로 세지 않는다.
    expect(agrees('체크리스트 현황 보기', '체크리스트 현황')).toBe(true);
    expect(agrees('재고·발주', '재고 · 발주')).toBe(true);
  });
});
