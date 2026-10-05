import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { LOGIN_REASON_CODES, loginReasonNotice } from '@/lib/login-reason';

/**
 * **튕겨 보내는 쪽이 만든 코드는 전부 화면에서 말이 된다** (PLAN_59 Phase 6 · 리뷰 A-23).
 *
 * ## 🔴 무엇이 있었나
 *
 * `/login?reason=auth_not_configured` 로 튕기는데 화면에는 아무 안내도 없었다. 이제
 * 안내가 생겼지만, **표를 손으로 들고 있으면** 새 리디렉트가 생긴 날 그 코드만 조용히
 * 아무 말도 안 하게 된다 — 그 침묵은 고쳐지기 전과 **똑같은 모양**이다.
 *
 * 🔒 그래서 **만드는 쪽에서 역추적한다**([[readers-without-a-writer]]). 코드를 만드는
 *    자리는 두 종류다:
 *    ① `'/login?reason=<코드>'` 리터럴
 *    ② `onboarding-bootstrap.ts` 의 `failure('<코드>')`
 *    ③ `staffRequestAuthPath`의 로그인 사유와 auth route의 검증된 `login(reason)` 전달자
 */

const ROOT = join(process.cwd(), '..');

function sources(dir: string): string[] {
  const out: string[] = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === 'node_modules' || entry.name.startsWith('.next')) continue;
      out.push(...sources(full));
    } else if (/\.tsx?$/.test(entry.name) && !/\.test\.tsx?$/.test(entry.name)) {
      out.push(full);
    }
  }
  return out;
}

/** 🔒 주석을 걷어낸다 — 설명은 대상 안에 산다([[grep-shaped-conclusions]]). */
function stripComments(source: string): string {
  return source.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
}

function producedCodes(): string[] {
  const found = new Set<string>();
  for (const dir of ['web/app', 'web/lib']) {
    for (const file of sources(join(ROOT, dir))) {
      const source = stripComments(readFileSync(file, 'utf8'));
      for (const match of source.matchAll(/\/login\?reason=([a-z_]+)/g)) found.add(match[1]);
      // ③ 공통 복귀 경로: 세 번째 리터럴 인자 또는 auth route의 reason 전달자.
      for (const match of source.matchAll(/staffRequestAuthPath\(\s*['"]\/login['"]\s*,\s*\w+\s*,\s*['"]([a-z_]+)['"]\s*\)/g)) found.add(match[1]);
      if (/[/\\]auth[/\\](?:callback|confirm)[/\\]route\.ts$/.test(file)
        && /staffRequestAuthPath\(\s*['"]\/login['"]\s*,\s*\w+\s*,\s*reason\s*\)/.test(source)) {
        for (const match of source.matchAll(/\blogin\(\s*['"]([a-z_]+)['"]\s*\)/g)) found.add(match[1]);
      }
      // ② 동적으로 만드는 자리 — 인자가 곧 코드다.
      if (file.endsWith('onboarding-bootstrap.ts')) {
        for (const match of source.matchAll(/failure\('([a-z_]+)'\)/g)) found.add(match[1]);
      }
    }
  }
  return [...found].sort();
}

describe('로그인 리디렉트 이유 (리뷰 A-23)', () => {
  const produced = producedCodes();

  it('전제 — 코드를 만드는 자리를 실제로 찾아낸다', () => {
    // 🔒 0건이면 아래가 전부 공허하다([[register-gaps-as-sensors]]).
    expect(produced).toContain('auth_not_configured');
    expect(produced).toContain('provisioning_unavailable');
    expect(produced.length).toBeGreaterThan(5);
  });

  it('만들어지는 코드마다 화면 문구가 있다', () => {
    const silent = produced.filter((code) => loginReasonNotice(code) === null);
    expect(silent, `화면에서 아무 말도 안 하는 코드: ${silent.join(', ')}`).toEqual([]);
  });

  it('🔒 쓰이지 않는 문구를 남겨 두지 않는다', () => {
    // ⚠️ 반대 방향도 잰다 — 죽은 문구는 *"이 상황이 처리된다"* 는 잘못된 인상을 준다.
    const orphan = LOGIN_REASON_CODES.filter((code) => !produced.includes(code));
    expect(orphan, `아무도 만들지 않는 코드: ${orphan.join(', ')}`).toEqual([]);
  });

  it('🔒 모르는 코드에는 설명을 지어내지 않는다 (음성 대조)', () => {
    expect(loginReasonNotice('made_up_code')).toBeNull();
    expect(loginReasonNotice('')).toBeNull();
    expect(loginReasonNotice(null)).toBeNull();
  });

  it('🔒 여기서 풀리지 않는 것을 "다시 시도" 로 말하지 않는다', () => {
    // 서버 설정 문제는 매직링크를 몇 번 눌러도 같은 화면이다.
    expect(loginReasonNotice('auth_not_configured')?.retryable).toBe(false);
    expect(loginReasonNotice('invalid_invite')?.retryable).toBe(false);
    // 양성 대조 — 여기서 풀리는 것은 풀린다고 말한다.
    expect(loginReasonNotice('expired')?.retryable).toBe(true);
  });
});
