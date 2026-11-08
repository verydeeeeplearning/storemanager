import { execFileSync } from 'node:child_process';
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { ICON_NAMES, type IconName } from './icons';
import { primaryNav } from './nav';
import { withSpriteCopy } from '@/test/sprite-sandbox';

/**
 * UI 아이콘 스프라이트가 설계 정본과 어긋나지 않는가 (PLAN_55 Phase A).
 *
 * 🔴 **왜 이제야 만드나.** `lib/nav.ts` 와 `build-brand-sprite.mjs` 가 *"J 세트가 6종뿐이라
 * 알림함·등록 진행·설정에는 대응 아이콘이 **없다**"* 고 적고 그 셋을 이모지로 뒀다. 그
 * 문장은 **J 계열(마스코트 서비스 아이콘)에 대해서만 참**이다 — 정본에는 UI 아이콘 세트가
 * 따로 있고(`archive/prototypes/데모웹앱/아이콘/` 28종) 거기에 `bell`·`settings`·`grant` 가 전부
 * 있다. 세는 대상이 틀리면 "없음"은 도구의 성질이지 사실이 아니다.
 *
 * 정본의 `build-icons.js` 머리말이 이모지를 쓰면 안 되는 이유를 이미 적어 뒀다 —
 * *"플랫폼마다 모양·굵기·색이 제각각이고, 브랜드 팔레트를 따르지 않으며, 24px 탭바에서
 * 획이 뭉갠다."* 그 주입기는 앱버전에만, 그것도 드라이런으로 걸려 있어 웹에는 온 적이 없다.
 */

const SPRITE = join(process.cwd(), 'components/IconSprite.tsx');
const SOURCE = join(process.cwd(), '..', 'archive', 'prototypes', '데모웹앱', '아이콘');

function sprite(): string {
  return readFileSync(SPRITE, 'utf8');
}

function check(webRoot = process.cwd()): void {
  execFileSync('node', ['scripts/build-icon-sprite.mjs', '--check'], {
    cwd: webRoot,
    windowsHide: true,
    stdio: 'pipe',
  });
}

/** 파일을 고쳐 센서를 흔들어 본 뒤 반드시 되돌린다. */
function withMutated(mutate: (text: string) => string, assert: (webRoot: string) => void): void {
  withSpriteCopy('icon', (copy, webRoot) => {
    const original = readFileSync(copy, 'utf8');
    const mutated = mutate(original);
    expect(mutated, '뮤테이션이 아무것도 안 바꿨다 — 대조가 공허하다').not.toBe(original);
    writeFileSync(copy, mutated, 'utf8');
    assert(webRoot);
  });
}

describe('UI 아이콘 스프라이트', () => {
  it('원본 SVG 와 일치한다 (drift 없음)', () => {
    // 생성기의 --check 를 그대로 쓴다. 검사 로직이 두 곳이면 한쪽만 고쳐진다.
    expect(() => check()).not.toThrow();
  });

  it('정본 32종을 빠짐없이 담는다', () => {
    const text = sprite();
    /*
      🔴 **28 이었다.** 리뷰 F-11 이 세 자리를 지목했다 — `결제 · 구독` 이
         `ic-key`(뜻: 로그인 · 인증)를, `등록 진행` 이 `ic-grant`(뜻: 지원사업 공고)를,
         `계정` 이 부모 내비와 같은 `ic-settings` 를 쓰고 있었다.

      🔒 **어휘가 없어서 남의 글리프를 빌린 것**이 근인이다 — 그것이야말로 이 상한이
         막으려던 실패다. `card` · `register` · `account` 를 그려 넣고 상한을 그만큼
         올린다. ⚠️ 늘릴 때는 *뜻이 없어서* 여야 한다 — 모양이 예뻐서가 아니다.
    */
    // 정산 비교는 결제·구독과 다른 뜻이므로 별도 글리프를 둡니다.
    expect(ICON_NAMES.length, '정본 아이콘은 32종이다').toBe(32);
    for (const name of ICON_NAMES) {
      expect(text, `#ic-${name} 누락`).toContain(`id="ic-${name}"`);
    }
  });

  it('심볼 개수가 어휘 수와 정확히 같다 — 남는 심볼도 결함이다', () => {
    // 🔒 `toContain` 은 "어딘가에 있다"만 묻는다. 개수를 못박지 않으면 지워도 초록인
    //    상태가 생긴다(`grep-shaped-conclusions` 네 번째 형태).
    const symbols = sprite().match(/<symbol[^>]*>/g) ?? [];
    expect(symbols.length).toBe(ICON_NAMES.length);
  });

  it('심볼마다 viewBox 가 있다 (크기 대응 불가 방지)', () => {
    for (const symbol of sprite().match(/<symbol[^>]*>/g) ?? []) {
      expect(symbol, `viewBox 없는 심볼: ${symbol}`).toMatch(/viewBox="/);
    }
  });

  it('🔒 색을 갖지 않는다 — 전부 currentColor 다', () => {
    // 레일이 어두운 면에서 밝은 면으로 바뀔 때 아이콘 색이 **따라와야** 한다. 원본에
    // hex 가 박혀 있으면 라이트 전환에서 아이콘만 안 보인다 — 렌더는 성공하고 센서도
    // 통과하는 종류의 결함이다(`existence-check-is-not-correctness`).
    const body = sprite().replace(/eslint-disable|\/\*[\s\S]*?\*\//g, '');
    expect(body, '스프라이트에 hex 색이 박혀 있다').not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    expect(body).toContain('currentColor');
  });

  it('🔒 내비에 이모지가 남아 있지 않다', () => {
    // 4개 SVG · 3개 이모지 혼재는 **전부 이모지보다 더 나쁘다** — 같은 줄에서 획 굵기와
    // 색 계통이 갈린다(PLAN_55 §0.1 B).
    for (const item of primaryNav) {
      expect(item.icon, `${item.key} 에 아이콘 이름이 없다`).toBeTruthy();
      expect(ICON_NAMES, `${item.key} 의 아이콘 ${item.icon} 이 정본에 없다`).toContain(
        item.icon as IconName,
      );
      expect(
        JSON.stringify(item),
        `${item.key} 에 이모지가 남아 있다`,
      ).not.toMatch(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\u{FE0F}]/u);
    }
  });

  it('🔒 공허한 통과 방지 — 심볼을 지우면 drift 검사가 실제로 실패한다', () => {
    const published = sprite();
    withMutated(
      (text) => text.replace('id="ic-bell"', 'id="ic-bell-x"'),
      (webRoot) => {
        expect(sprite()).toBe(published);
        expect(() => check(webRoot)).toThrow();
      },
    );
  });

  it('🔒 공허한 통과 방지 — 원본이 실제로 읽히고 있다', () => {
    // 생성기가 원본을 안 읽고 하드코딩한 문자열을 쓰고 있다면 위 검사들은 전부 공허하다.
    // 원본 하나의 특징적 경로를 스프라이트에서 되찾아 확인한다.
    const bell = readFileSync(join(SOURCE, 'bell.svg'), 'utf8');
    const path = bell.match(/d="(M12 3\.5[^"]+)"/);
    expect(path, '원본 bell.svg 의 모양이 바뀌었다 — 이 대조를 갱신하라').toBeTruthy();
    expect(sprite()).toContain((path as RegExpMatchArray)[1]);
  });
});
