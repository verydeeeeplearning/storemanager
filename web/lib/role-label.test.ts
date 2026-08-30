import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { ROLE_LABEL, subjectParticle } from '@/lib/role-label';

/**
 * **역할을 부르는 이름은 하나다** (PLAN_59 Phase 8 · 리뷰 F-04 · A-10).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-26)
 *
 * 같은 역할이 화면마다, **심지어 한 화면 안에서** 다른 이름으로 불렸다 —
 * `/settings/members` 명부 열은 `매니저`(td)인데 같은 화면 초대 폼 선택지는
 * `매장 관리자`(option)다. 둘 다 `store_manager` 다.
 *
 * | 출처 | owner | store_manager |
 * |---|---|---|
 * | `role-label.ts` (**자칭** 단일 출처) | `ADMIN · 본사` | `매니저` |
 * | `support-inquiry.ts` | `점주` | `매장 관리자` |
 * | `approval-decision-context.ts` | `점주` | `매장 관리자` |
 * | `redacted-summary.ts` | `점주가 작성` | `점장이 작성` |
 * | `MemberInvites.tsx` | — | `매장 관리자`(하드코딩) |
 *
 * 그리고 영문 원문 **`ADMIN`** 이 26개 화면 전부의 좌하단에 떠 있었다(A-10).
 *
 * ## 🔒 이 센서가 지키는 사실
 *
 * *"단일 출처가 있다"* 가 아니라 **"두 번째 표가 없다"** 를 잰다. 첫 번째는 파일이
 * 존재하기만 해도 참이고, 실제로 `role-label.ts` 는 스스로를 단일 출처라 부르면서
 * 네 벌과 공존했다([[existence-check-is-not-correctness]]).
 */

const ROOT = join(process.cwd(), '..');
const SCAN = ['web/lib', 'web/components', 'web/app'];

/** 🔒 주석을 걷어낸다 — 설명은 대상 안에 산다([[grep-shaped-conclusions]]). */
function stripComments(source: string): string {
  return source.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
}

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

const FILES = SCAN.flatMap((dir) => sources(join(ROOT, dir)));

/**
 * 역할 코드가 **객체 키로** 쓰인 자리 — 즉 그 파일이 자기 역할 표를 들고 있다는 뜻.
 *
 * ⚠️ `role === 'owner'` 같은 **비교**는 표가 아니다. 키 형태(`owner:`)만 센다.
 */
const TABLE_KEY = /^\s*(?:owner|store_manager|hq_admin|staff)\s*:\s*'/m;

describe('역할 어휘 단일 출처 (리뷰 F-04)', () => {
  it('전제 — 소스를 실제로 훑는다', () => {
    // 🔒 0건이면 아래가 전부 공허하다([[register-gaps-as-sensors]]).
    expect(FILES.length).toBeGreaterThan(100);
  });

  it('역할 표는 `role-label.ts` 에만 있다', () => {
    const owners = FILES.filter((file) => TABLE_KEY.test(stripComments(readFileSync(file, 'utf8'))))
      .map((file) => file.split(/[\\/]/).slice(-2).join('/'));
    /*
      ⚠️ **면제가 아니라 여집합이다.** `support-inquiry.ts` 는 역할 → *수신자* 사슬을
         들고 있어 같은 키를 쓴다(`staff: 'store_manager'`) — 그것은 이름표가 아니라
         라우팅 규칙이다. 새 파일이 표를 만들면 여기서 이름이 뜬다.
    */
    expect(owners.sort()).toEqual(['lib/role-label.ts', 'lib/support-inquiry.ts']);
  });

  it('🔒 영문 원문을 라벨로 쓰지 않는다 (리뷰 A-10)', () => {
    for (const [role, label] of Object.entries(ROLE_LABEL)) {
      expect(label, `${role} 라벨에 영문 대문자 토큰이 남아 있다: ${label}`).not.toMatch(/[A-Z]{2,}/);
    }
  });

  it('🔒 한 역할이 두 이름을 갖지 않는다 — 커널 철자도 같은 이름이다', () => {
    // `store_mgr` 은 `store_manager` 와 **같은 사람**이다. 다르게 부르면 한 사람이
    // 두 역할처럼 보인다.
    expect(ROLE_LABEL.store_mgr).toBe(ROLE_LABEL.store_manager);
    expect(ROLE_LABEL.owner).toBe(ROLE_LABEL.hq_admin);
  });

  it('🔒 검사기가 실제로 표를 잡는다 (양성 대조)', () => {
    expect(TABLE_KEY.test("const X = {\n  owner: '점주',\n};")).toBe(true);
    // 음성 대조 — 비교문은 표가 아니다.
    expect(TABLE_KEY.test("if (role === 'owner') return true;")).toBe(false);
  });
});

describe('주격 조사 (리뷰 F-04 — 통일이 틀린 한국어를 낳지 않게)', () => {
  it('받침이 있으면 `이`, 없으면 `가`', () => {
    expect(subjectParticle('직원')).toBe('이');
    expect(subjectParticle('매장 관리자')).toBe('가');
    expect(subjectParticle('본사 관리자')).toBe('가');
    expect(subjectParticle('에이전트')).toBe('가');
    expect(subjectParticle('감사')).toBe('가');
  });

  it('한글이 아니거나 비어 있으면 `가` 로 둔다', () => {
    expect(subjectParticle('')).toBe('가');
    expect(subjectParticle('   ')).toBe('가');
    expect(subjectParticle('admin')).toBe('가');
  });

  it('🔒 지금 쓰는 모든 라벨이 말이 되는 문장을 만든다', () => {
    for (const label of Object.values(ROLE_LABEL)) {
      const sentence = `${label}${subjectParticle(label)} 작성`;
      expect(sentence).not.toContain('자이 ');
      expect(sentence).not.toContain('트이 ');
    }
  });
});
