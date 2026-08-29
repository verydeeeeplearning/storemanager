import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import {
  LINKAGE_REASON_FOR_TEST,
  RUN_TERMINATION_TEMPLATE,
  linkageReasonInKorean,
} from '@/lib/schedule-linkage-reason';

/**
 * 근무표 집행 연결 **사유가 한글인가** (2026-08-27).
 *
 * 🔴 **영문 진단 문구가 점주 화면으로 그대로 나가고 있었다.** 확정 요청을 보내면
 *    이렇게 떴다:
 *
 *    > 확정 요청을 접수했습니다 — 대기열에 올렸음
 *    > **(frozen LangGraph run is queued; approval and outbox do not exist yet)**.
 *
 *    한글 부분은 정확한데 괄호 안이 점주가 읽을 수 없는 내부 문구다. 이 레포는
 *    `feature-vocab` 에서 **똑같은 일**을 이미 겪었다 — 화면이 403 이라 안 보이던 본문이
 *    열리자 `annual_revenue_krw` 가 사용자 문장이 됐다.
 *
 * 🔒 **`no-jargon` 센서는 이것을 구조적으로 못 잡는다.** 그 파일이 스스로 적어 뒀다 —
 *    *"서버가 내려주는 값(enum 원문 등)은 여기서 못 잡는다"*. 소스의 JSX 텍스트만 보는데
 *    이 문구는 **런타임에 파이썬에서 온다**([[sensor-cannot-reach-across-the-boundary]]).
 *
 * ⚠️ 대조 대상은 **바깥에서 읽는다.** 센서가 사유 목록을 스스로 적으면 그것은 검사가
 *    아니라 정의가 되고, 파이썬에 사유가 하나 늘어도 조용하다.
 */

const ROOT = join(process.cwd(), '..');
const schedules = readFileSync(join(ROOT, 'src/infrastructure/api/schedules.py'), 'utf8');

/**
 * `schedules.py` 가 `runtime_linkage_reason` 으로 내보내는 문자열을 전부 뽑는다.
 *
 * 세 가지 모양이 있다:
 *   · `reason = "…"`                         (한 줄)
 *   · `reason = f"… {run_status}"`           (보간 — 자리표시자를 남긴다)
 *   · `"runtime_linkage_reason": (\n "…"\n "…"\n)`  (묵시적 이어붙이기)
 */
export function producedReasons(source: string): string[] {
  const lines = source.split('\n');
  const out: string[] = [];
  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index];

    const direct = /^\s*reason = f?"(.*)"\s*$/.exec(line);
    if (direct) {
      out.push(direct[1]);
      continue;
    }

    if (/^\s*"runtime_linkage_reason":\s*\(\s*$/.test(line)) {
      const parts: string[] = [];
      for (let cursor = index + 1; cursor < lines.length; cursor += 1) {
        if (/^\s*\)\s*,?\s*$/.test(lines[cursor])) break;
        const piece = /^\s*"(.*)"\s*$/.exec(lines[cursor]);
        if (piece) parts.push(piece[1]);
      }
      if (parts.length) out.push(parts.join(''));
    }
  }
  return out;
}

/**
 * 실행이 실패로 끝나는 종착 상태들 — 보간되는 사유가 이 값을 실어 나른다.
 *
 * 🔴 **`elif run_status in {` 는 둘이다** (실측: 첫 번째는 `{cancelled, approval_rejected}`).
 *    처음 쓴 앵커가 그 첫 번째를 집어 2개만 읽었고, 검사는 *"cancelled 가 번역되지 않았다"*
 *    라는 **엉뚱한 곳을 지목하는 실패**를 냈다. 그래서 위치가 아니라 **보간하는 그 줄에서
 *    거슬러 올라간다** — 블록이 하나 더 늘어도 이 식은 그대로다.
 */
export function terminationStatuses(source: string): string[] {
  const [head] = RUN_TERMINATION_TEMPLATE.split('{run_status}');
  const interpolation = source.indexOf(head);
  if (interpolation < 0) throw new Error('보간되는 사유를 정본에서 찾지 못했다');
  const anchor = source.lastIndexOf('run_status in {', interpolation);
  if (anchor < 0) throw new Error('보간 앞의 종착 상태 집합을 찾지 못했다');
  const end = source.indexOf('}', anchor);
  return [...source.slice(anchor, end).matchAll(/"([a-z_]+)"/g)].map((m) => m[1]);
}

const RAW_REASONS = producedReasons(schedules);
const STATUSES = terminationStatuses(schedules);
/**
 * 대조에 쓰는 목록 — 보간되는 템플릿은 **실제 상태로 펼쳐서** 넣는다.
 *
 * 🔒 템플릿 그대로 대조하면 `{run_status}` 는 어떤 상태도 아니므로 번역이 없는 것이
 *    맞는데, 검사는 그것을 *"번역 누락"* 으로 읽는다 — 옳은 상태에서 빨개지는 센서는
 *    사람이 끈다.
 */
const REASONS = RAW_REASONS.flatMap((reason) =>
  reason === RUN_TERMINATION_TEMPLATE
    ? STATUSES.map((status) => reason.replace('{run_status}', status))
    : [reason],
);
/** 영문 낱말이 남았는지 — 두 글자 이상 이어진 라틴 문자를 찾는다. */
const LATIN_WORD = /[A-Za-z]{2,}/;

describe('집행 연결 사유 — 정본 추출', () => {
  it('🔒 양성 대조 — 추출이 비어 있으면 아래가 전부 공허하게 통과한다', () => {
    expect(REASONS.length).toBeGreaterThanOrEqual(10);
    expect(REASONS).toContain('frozen LangGraph run is queued; approval and outbox do not exist yet');
    expect(REASONS).toContain('kakao_alimtalk connector is not bound; no runtime run was created');
    expect(STATUSES.length).toBeGreaterThanOrEqual(6);
    expect(STATUSES).toContain('budget_exhausted');
  });
});

describe('집행 연결 사유 — 한글 번역', () => {
  it('🔒 파이썬이 내보내는 사유가 **전부** 번역돼 있다', () => {
    const missing = REASONS.filter((reason) => linkageReasonInKorean(reason) === null);
    expect(missing, `번역이 없는 사유 — 그대로 점주 화면에 영문으로 샌다:\n${missing.join('\n')}`)
      .toEqual([]);
  });

  it('번역문에 영문 낱말이 남아 있지 않다', () => {
    for (const reason of REASONS) {
      const korean = linkageReasonInKorean(reason);
      expect(korean, `${reason} → ${korean}`).not.toMatch(LATIN_WORD);
    }
  });

  it('보간되는 종착 상태도 전부 번역돼 있다', () => {
    for (const status of STATUSES) {
      const korean = linkageReasonInKorean(RUN_TERMINATION_TEMPLATE.replace('{run_status}', status));
      expect(korean, `${status} 가 번역되지 않았다`).not.toBeNull();
      expect(korean).not.toMatch(LATIN_WORD);
    }
  });

  it('🔒 모르는 사유는 **버린다** — 지어내지도, 흘려보내지도 않는다', () => {
    // ⚠️ 여기가 fail-closed 의 자리다. 파이썬에 사유가 하나 늘고 번역을 잊으면 위 검사가
    //    빨개지는데, 그 사이에 배포되더라도 점주는 영문을 보지 않는다.
    expect(linkageReasonInKorean('some brand new upstream diagnostic')).toBeNull();
    expect(linkageReasonInKorean('')).toBeNull();
  });

  it('🔒 화면 문구를 만드는 쪽이 **원문을 끼워 넣지 않는다**', () => {
    // 🔴 번역 표만 있고 배선이 없으면 이 파일 전체가 [[readers-without-a-writer]] 다 —
    //    검사는 초록인데 점주는 여전히 영문을 본다. 그래서 소비자 소스를 직접 본다.
    const consumer = readFileSync(join(process.cwd(), 'lib/schedule-approval.ts'), 'utf8');
    const withoutComments = consumer
      .replace(/\/\*[\s\S]*?\*\//g, '')
      .replace(/\/\/[^\n]*/g, '');

    // ⚠️ **처음 쓴 검사가 옳은 배선을 위반으로 잡았다** — `${...}` 안에 `linkageReason` 이
    //    있으면 다 걸리게 썼는데, 고친 코드가 바로 그 모양(`${koreanReason(…)}`)이다.
    //    그래서 패턴이 아니라 **불변식을 직접** 적는다: 이 값을 읽는 자리는 전부 번역을 거친다.
    const uses = [...withoutComments.matchAll(/[\w.]*\bpreparation\.linkageReason\b/g)];
    const wired = [...withoutComments.matchAll(/koreanReason\(preparation\.linkageReason\)/g)];

    expect(uses.length, '사유를 읽는 자리가 0건이다 — 아래 대조가 공허하다').toBe(2);
    expect(
      wired.length,
      `사유를 읽는 자리 ${uses.length}곳 중 ${wired.length}곳만 번역을 거친다`,
    ).toBe(uses.length);
  });

  it('표에 죽은 항목이 없다 — 파이썬이 더는 안 쓰는 사유는 지운다', () => {
    const dead = Object.keys(LINKAGE_REASON_FOR_TEST.exact)
      .filter((reason) => !RAW_REASONS.includes(reason));
    expect(dead, `정본에 없는 사유가 표에 남아 있다:\n${dead.join('\n')}`).toEqual([]);

    const deadStatus = Object.keys(LINKAGE_REASON_FOR_TEST.termination)
      .filter((status) => !STATUSES.includes(status));
    expect(deadStatus, `정본에 없는 종착 상태가 표에 남아 있다: ${deadStatus.join(', ')}`)
      .toEqual([]);
  });
});
