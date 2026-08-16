import { existsSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { surfaces } from './surfaces';

/**
 * 정적 표면이 **지어낸 수치를 실측처럼** 보여주지 않는지 고정한다 (2026-08-16 진단).
 *
 * 무엇이 있었나: `tax` 는 파킹 적립 `₩1,240,000`, `ops` 는 성공률 `98.6%` · p95 `1.8s` ·
 * 오늘 비용 `₩18,420`, `reports` 는 주간 활성 `86%` 와 **"청춘로 커피 · 사진 체크 누락 -37%"**
 * 를 보여주고 있었다. 셋 다 백엔드 read model 이 없는 순수 하드코딩인데, 화면에서는 live
 * 표면과 **똑같은 지표 카드**로 렌더된다 — "샘플"·"데모" 표시가 코드 어디에도 없었다.
 *
 * 왜 위험한가:
 * - 점주는 `₩1,240,000` 을 자기 적립금으로 읽는다. 숫자가 그럴듯할수록 더 그렇다.
 * - `청춘로 커피` 는 `AGENTS.md` 가 **실제 파일럿 현장**으로 적어 둔 업체다. 실존 업체에
 *   지어낸 개선률을 붙이면 그건 목업이 아니라 **허위 실적**이 된다.
 *
 * 레포는 이미 옳은 원칙을 안다 — `SurfaceClient.tsx` 에 *"🔒 실패를 정적 mockup 으로 덮지
 * 않는다"* 가 적혀 있다. 이 셋이 그 원칙을 빠져나가 있었을 뿐이다.
 */

/** 백엔드 read model 이 없어 **정적 정의만으로** 렌더되는 표면. */
const STATIC_ONLY = ['tax', 'reports', 'agent-ops'] as const;

const HAS_DIGIT = /\d/;

describe('정적 표면은 수치를 지어내지 않는다', () => {
  it('공허한 통과 방지 — 검사 대상과 정규식이 실제로 동작한다', () => {
    // 목록이 비면 아래 루프가 0회 돌아 "통과"한다. 그 통과는 아무것도 뜻하지 않는다.
    expect(STATIC_ONLY.length).toBe(3);
    for (const key of STATIC_ONLY) expect(surfaces[key].metrics.length).toBeGreaterThan(0);
    // 정규식이 실제로 걸러내는지 — 걷어낸 원래 값들로 확인한다.
    for (const removed of ['₩1,240,000', '98.6%', '1.8s', '86%', '+21%']) {
      expect(removed).toMatch(HAS_DIGIT);
    }
  });

  it.each(STATIC_ONLY)('%s 지표에 숫자가 없다', (key) => {
    for (const metric of surfaces[key].metrics) {
      expect(metric.value, `${key} — "${metric.label}"`).not.toMatch(HAS_DIGIT);
    }
  });

  it('실존 파일럿 매장 이름에 지어낸 실적을 붙이지 않는다', () => {
    // 🔒 이름을 쓰지 말라는 게 아니라, **정적 정의 안에서** 성과와 묶지 말라는 것이다.
    const serialized = JSON.stringify(surfaces);
    expect(serialized).not.toContain('청춘로');
  });
});

/**
 * 🔒 정적 라우트가 `[surface]` 표면을 **가리지 않는지** 고정한다.
 *
 * 무엇이 있었나(2026-08-16): PLAN_49 가 `app/ops/page.tsx` 와 `app/onboarding/page.tsx` 를
 * 새로 만들었는데, `surfaces` 에는 이미 `ops`(AgentOps 제어면)와 `onboarding`(연결 요청
 * 폼)이 있었다. Next 는 정적 라우트를 동적 `[surface]` 보다 우선하므로 **기존 두 표면이
 * 조용히 도달 불가**가 됐다. 빌드도 타입체크도 통과했고, 새 화면이 정상 렌더되므로
 * 눈으로도 안 보였다 — E2E 를 처음 돌리고서야 드러났다.
 *
 * 같은 계열: 목적지가 실재하는지만 보는 검사는 **가려졌는지**를 묻지 않는다.
 */
describe('라우트 섀도잉', () => {
  const appDir = join(process.cwd(), 'app');
  const keys = Object.keys(surfaces);

  it('공허한 통과 방지 — 표면 목록과 app 디렉터리가 실재한다', () => {
    expect(keys.length).toBeGreaterThan(10);
    expect(existsSync(appDir)).toBe(true);
    // positive control: 새 MyPAISO 라우트는 실제로 정적 라우트로 존재한다.
    expect(existsSync(join(appDir, 'ops', 'page.tsx'))).toBe(true);
  });

  it('🔒 표면 키와 같은 이름의 정적 라우트가 없다', () => {
    for (const key of keys) {
      expect(
        existsSync(join(appDir, key, 'page.tsx')),
        `/${key} 정적 라우트가 [surface] 표면 "${key}" 를 가린다 — 둘 중 하나를 옮겨야 한다`,
      ).toBe(false);
    }
  });
});
