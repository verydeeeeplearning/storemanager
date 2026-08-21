import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';

import { describe, expect, it } from 'vitest';

/**
 * *"지도가 확정됐는가"* 를 묻는 곳이 **하나뿐인가** (2026-08-21).
 *
 * 🔴 왜 생겼나: 같은 질문에 답하는 술어가 **넷**이었다 — 백엔드 `commit_store`,
 *    `StoreRegistrationBoard`, `settings/stores`, `store-context.storeBadge`. 실물
 *    데이터에서는 넷이 늘 같은 답을 낸다(확정 writer 가 두 컬럼을 한 문장에서 쓴다).
 *    그래서 **아무 테스트도 발산을 잡지 못했다**: 픽스처도 둘을 늘 같이 심는다.
 *
 *    드러난 것은 시드가 raw INSERT 로 *제품이 만들 수 없는 행*을 넣었을 때였다.
 *    `/settings/stores` 는 12곳 전부에 "🔒 지도 확인 전입니다" 를 붙였고, 같은 데이터를
 *    보는 등록 보드는 "확정"이라고 말했다 — **두 화면이 서로를 반박했다.**
 *
 * 🔒 **주석을 걷어내고 검사한다.** 이 레포는 설명 밀도가 높아, 결함을 기록한 문장 자체가
 *    문자열 센서에 걸린다([[grep-shaped-conclusions]] 다섯 번째 형태). 실제로 위 표를
 *    `onboarding-status.ts` 주석에 적어 두었고, 걷어내지 않으면 이 센서는 **자기 설명을
 *    위반으로 신고**한다.
 *
 * ⚠️ 이 센서는 **정적 리터럴**만 본다. 변수로 조립한 비교는 대상이 아니다. 그 한계 때문에
 *    행동 자체는 `onboarding-status.test.ts` 가 따로 고정한다.
 */

const WEB = process.cwd();

/** 판정이 사는 곳 — 여기서만 술어를 쓴다. */
const DEFINITION = 'lib/onboarding-status.ts';

/** 손으로 다시 묻는 형태들. 값을 **만드는** 객체 리터럴은 대상이 아니다(비교만 본다). */
const HAND_ROLLED: readonly { readonly pattern: RegExp; readonly what: string }[] = [
  { pattern: /mapState\s*[!=]==\s*['"]MATCH_CONFIRMED['"]/, what: "mapState === 'MATCH_CONFIRMED'" },
  { pattern: /mapPlaceRef\s*[!=]==\s*null/, what: 'mapPlaceRef !== null' },
];

/**
 * **다른 질문을 묻는 자리** — 면제가 아니라 구분이다.
 *
 * 🔒 `commitBlockers` 는 *"지도가 확정됐나"* 가 아니라 **"서버가 커밋을 허락할까"** 를
 *    묻는다. 백엔드 게이트(`commit_store` 의 `map_state != MATCH_CONFIRMED`)를 그대로
 *    흉내 내는 것이 그 함수의 계약이므로, 여기만은 **참조를 함께 묻지 않는다.**
 *
 *    보수적 술어로 바꾸면 오히려 나빠진다: 확정 상태인데 참조가 없는 매장에
 *    *"지도에서 위치를 확정해 주세요"* 를 띄우게 되는데, 전이표에 `(CONFIRMED, CONFIRM)`
 *    이 없어 사용자가 그 안내를 **따를 방법이 없다**. 막다른 길을 만드는 셈이다.
 */
const MIRRORS_THE_BACKEND_GATE: readonly string[] = ['lib/store-detail.ts'];

function stripComments(source: string): string {
  return source
    .replace(/\/\*[\s\S]*?\*\//g, '')
    // `http://` 같은 URL 을 주석으로 오인하지 않도록 앞 글자가 `:` 면 건너뛴다.
    .replace(/(^|[^:])\/\/[^\n]*/g, '$1');
}

function walk(dir: string): string[] {
  let entries: string[];
  try {
    entries = readdirSync(dir);
  } catch {
    return [];
  }
  const files: string[] = [];
  for (const entry of entries) {
    if (entry === 'node_modules' || entry.startsWith('.')) continue;
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) {
      files.push(...walk(full));
    } else if (/\.tsx?$/.test(entry) && !/\.test\.tsx?$/.test(entry)) {
      files.push(full);
    }
  }
  return files;
}

const SOURCES = ['app', 'components', 'lib']
  .flatMap((dir) => walk(join(WEB, dir)))
  .map((full) => relative(WEB, full).replaceAll('\\', '/'));

describe('지도 확정 술어는 한 곳에만 산다', () => {
  it('🔒 스캔 대상이 실재한다 (공허한 통과 방지)', () => {
    // 열거가 0건이면 아래 검사는 전부 참이 되고, 센서는 아무것도 막지 않으면서 초록이다.
    expect(SOURCES.length).toBeGreaterThan(100);
    expect(SOURCES).toContain(DEFINITION);
  });

  it('🔒 주석 제거기가 코드는 남기고 설명만 지운다 (양성 대조 · 양방향)', () => {
    const stripped = stripComments(readFileSync(join(WEB, DEFINITION), 'utf8'));

    // ① 코드는 남는다 — 안 남으면 아래 위반 검사가 통째로 공허해진다.
    expect(
      HAND_ROLLED.every((rule) => rule.pattern.test(stripped)),
      '정의부의 실제 술어가 제거기에 함께 지워졌다',
    ).toBe(true);

    // ② 설명은 지워진다 — 안 지워지면 정의부의 주석 표가 위반으로 신고된다.
    expect(stripped).not.toContain('두 화면이 서로를 반박했다');
  });

  it('🔒 허용 목록이 죽지 않았다 — 안 걸리는 항목은 지운다', () => {
    // 목록이 실물과 어긋나면 그때부터 그것은 설명이 아니라 **거짓말**이다.
    for (const path of MIRRORS_THE_BACKEND_GATE) {
      const code = stripComments(readFileSync(join(WEB, path), 'utf8'));
      expect(
        HAND_ROLLED.some((rule) => rule.pattern.test(code)),
        `${path} 는 더 이상 술어를 손으로 쓰지 않는다 — 허용 목록에서 지워라`,
      ).toBe(true);
    }
  });

  it('🔴 정의부 밖에서 같은 질문을 손으로 다시 묻지 않는다', () => {
    const offenders: string[] = [];
    for (const path of SOURCES) {
      if (path === DEFINITION || MIRRORS_THE_BACKEND_GATE.includes(path)) continue;
      const code = stripComments(readFileSync(join(WEB, path), 'utf8'));
      for (const rule of HAND_ROLLED) {
        if (rule.pattern.test(code)) offenders.push(`${path} → ${rule.what}`);
      }
    }

    expect(
      offenders,
      `지도 확정을 손으로 판정하는 곳이 있다. \`isMapConfirmed\` 를 쓴다:\n  ${offenders.join('\n  ')}`,
    ).toEqual([]);
  });
});
