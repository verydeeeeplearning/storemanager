import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import {
  PLAN40_FLAGS,
  gateFlagOf,
  gatedFeatureNotice,
  isPlan40Flag,
} from '@/lib/feature-flags';

/**
 * 기능 게이트 어휘와 판별 (PLAN_49 M4).
 *
 * 🔒 웹 사본이 정본에서 표류하면 **새 플래그가 조용히 "모르는 값"이 되어** 게이트 문구가
 *    일반 문구로 떨어진다. 렌더에는 성공하므로 화면을 봐서는 알 수 없다 — 여기서 고정한다.
 */

const SOURCE = join(process.cwd(), '..', 'src', 'infrastructure', 'api', 'feature_flags.py');
const python = readFileSync(SOURCE, 'utf8');

function frozensetOf(name: string): string[] {
  const start = python.indexOf(`${name} = frozenset(`);
  if (start < 0) throw new Error(`${name} 를 정본에서 찾지 못했다`);
  const end = python.indexOf('\n)', start);
  if (end < 0) throw new Error(`${name} 블록의 끝을 찾지 못했다`);
  return [...python.slice(start, end).matchAll(/"([A-Z][A-Z0-9_]*)"/g)].map((m) => m[1]);
}

describe('PLAN_40 기능 플래그 어휘', () => {
  const feature = frozensetOf('PLAN40_FEATURE_FLAGS');

  it('정본 추출 자체가 비어 있지 않다', () => {
    // 🔒 추출이 0건이면 아래 부분집합 단언이 **전부 공허하게 통과**한다.
    expect(feature.length).toBeGreaterThanOrEqual(10);
    // positive control — 정본에 확실히 있는 이름이 실제로 잡혔는지.
    expect(feature).toContain('F03_SCHEDULE_CYCLES');
  });

  it('웹 사본이 정본과 정확히 일치한다', () => {
    expect([...PLAN40_FLAGS].sort()).toEqual([...feature].sort());
  });

  it('폐기한 커넥터 플래그 이름은 어휘 밖이다', () => {
    // PLAN_70 Phase 2 에서 커넥터 플래그 7개를 지웠다. 소비하는 코드가 없었다.
    expect(isPlan40Flag('CONNECTOR_POS_READ')).toBe(false);
    expect(isPlan40Flag('CONNECTOR_KAKAO_EMPLOYEE_NOTIFY')).toBe(false);
    expect(PLAN40_FLAGS.some((flag) => flag.startsWith('CONNECTOR_'))).toBe(false);
  });

  it('정본에 없는 이름은 플래그가 아니다', () => {
    expect(isPlan40Flag('F99_MADE_UP')).toBe(false);
    expect(isPlan40Flag('')).toBe(false);
    expect(isPlan40Flag(null)).toBe(false);
    expect(isPlan40Flag(123)).toBe(false);
  });
});

describe('게이트 판별', () => {
  it('feature_disabled 코드일 때만 게이트로 읽는다', () => {
    expect(
      gateFlagOf({
        code: 'manager_upstream_feature_disabled',
        featureFlag: 'F03_SCHEDULE_CYCLES',
      }),
    ).toBe('F03_SCHEDULE_CYCLES');
  });

  it('일반 503 을 게이트로 접지 않는다', () => {
    // 🔒 upstream 과부하도 503 이다. status 만 보고 접으면 진짜 장애가 "준비 중"으로 위장된다.
    expect(gateFlagOf({ code: 'manager_upstream_503', retryable: true })).toBeUndefined();
    expect(gateFlagOf(null)).toBeUndefined();
    expect(gateFlagOf('feature_disabled')).toBeUndefined();
  });

  it('모르는 플래그 이름은 버리되 게이트라는 사실은 남긴다', () => {
    // null = "게이트지만 이름 미상" — undefined(게이트 아님)와 구별되어야 한다.
    expect(
      gateFlagOf({ code: 'manager_upstream_feature_disabled', featureFlag: '../../etc/passwd' }),
    ).toBeNull();
    expect(gateFlagOf({ code: 'manager_upstream_feature_disabled' })).toBeNull();
  });
});

describe('게이트 문구', () => {
  it('아는 기능은 무엇이 준비 중인지 말한다', () => {
    expect(gatedFeatureNotice('F03_SCHEDULE_CYCLES')).toContain('근무표');
    expect(gatedFeatureNotice('F03_SCHEDULE_CYCLES')).toContain('준비 중');
  });

  it('모르는 플래그여도 준비 중이라는 사실은 말한다', () => {
    expect(gatedFeatureNotice(null)).toContain('준비 중');
    expect(gatedFeatureNotice('F99_MADE_UP')).toContain('준비 중');
  });

  it('플래그 코드를 화면에 노출하지 않는다', () => {
    // 🔒 `F03_SCHEDULE_CYCLES` 같은 내부 이름이 문구로 새면 화면이 구현을 읽어 준다.
    for (const flag of PLAN40_FLAGS) {
      expect(gatedFeatureNotice(flag)).not.toContain(flag);
      expect(gatedFeatureNotice(flag)).not.toMatch(/[A-Z]{3,}_[A-Z]/);
    }
  });
});
