/**
 * 승인 검토함의 `대상` 라벨 — 제안의 `target_kind` 를 한글로 (PLAN_70 Phase 2 선행 P2).
 *
 * 🔴 **이 라벨은 구 `[surface]` 레지스트리(`surfaces.ts`)의 제목을 빌려 쓰고 있었다.** 제안의
 *    `target_kind` 가 표면 키(`orders`, `schedule`, ...)이기 때문이다. 그 레지스트리에서 키를
 *    지우면 검사에서 빠져 라벨이 원문 키(`orders`)로 떨어진다 — **오류도 시험 실패도 없이
 *    사용자 표면만 영문으로 바뀐다.** 당시 라벨을 단언하는 시험이 0개였다(`ApprovalQueue.test.tsx`
 *    는 `target_kind: 'orders'` 를 쓰지만 라벨은 보지 않는다).
 *
 * 🔒 그래서 표를 `ApprovalQueue` 안으로 옮기고, 여기서 **그려진 결과**를 본다. 기대 표를 이
 *    시험이 따로 들고 있는 이유는 컴포넌트의 표를 import 해 대조하면 *같은 표끼리의 합의*가
 *    되어, 표가 통째로 틀려도 초록이기 때문이다.
 *
 * 🔒 값의 전수는 **백엔드가 정한다.** 제안의 `target_kind` 는 `product_approvals.py` 가
 *    `pending_writes.target AS target_kind` 로 내보내고, 그 값은 `product_actions.py` 의
 *    `_RISK_BY_SURFACE` 키만 들어올 수 있다(그 밖은 `InvalidValue`). 아래 첫 시험이 그 키
 *    집합과 이 파일의 기대 표를 맞댄다 — 백엔드에 표면이 하나 늘면 이 시험이 먼저 빨개진다.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ApprovalQueue } from './ApprovalQueue';

const HASH = 'a'.repeat(64);

/** 키 → 점주가 읽는 `대상` 라벨. 20개는 구 `surfaces` 제목 그대로, 둘(`onboarding`·`ops`)은 새로 정했다. */
const EXPECTED: Record<string, string> = {
  consent: '빠른 동의',
  staff: '오늘 할 일',
  inquiries: '문의하기',
  owner: '오늘, 가게는 잘 돌고 있어요',
  hq: '본사 운영 대시보드',
  margin: '상품 마진 가드',
  monitoring: '매장 모니터링',
  forecast: '수요·인력 예측',
  location: '상권·입지 브리프',
  grants: '지원사업 매칭',
  schedule: 'AI 근무표',
  labor: '인건비·노무 요약',
  reviews: '고객 케이스',
  social: 'SNS 콘텐츠',
  franchise: '프랜차이즈 로드맵',
  tax: '세무 검토 패키지',
  reports: '파일럿 리포트',
  approvals: '제안 검토함',
  campaigns: '고객 캠페인',
  orders: '재고·발주 추천',
  // 🔴 이 둘은 `surfaces` 에 같은 키가 없어서 **원문 영문 키가 그대로 떴다**(`onboarding`, `ops`).
  //    `[surface]` 에는 `store-onboarding` 만 있었고, `ops` 는 내비 항목 이름('운영')뿐이었다.
  onboarding: '매장 온보딩',
  ops: '운영',
};

/** 백엔드가 받는 표면 키 전수 — `_RISK_BY_SURFACE` 딕셔너리의 키. */
function backendSurfaceKeys(): string[] {
  const source = readFileSync(
    join(process.cwd(), '..', 'src', 'application', 'use_cases', 'product_actions.py'),
    'utf8',
  );
  const start = source.indexOf('_RISK_BY_SURFACE');
  if (start < 0) throw new Error('_RISK_BY_SURFACE 를 정본에서 찾지 못했다');
  const open = source.indexOf('= {', start);
  const end = source.indexOf('\n}', open);
  if (open < 0 || end < 0) throw new Error('_RISK_BY_SURFACE 블록의 끝을 찾지 못했다');
  return [...source.slice(open, end).matchAll(/^\s+"([a-z][a-z0-9_-]*)":/gm)].map((m) => m[1]);
}

function proposalId(index: number): string {
  return `proposal:${String(index + 1).padStart(8, '0')}-1111-4111-8111-111111111111`;
}

function stubQueue(items: unknown[]) {
  vi.stubGlobal(
    'fetch',
    async () =>
      new Response(JSON.stringify({ items }), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      }),
  );
}

function proposal(targetKind: string, index = 0) {
  return {
    id: proposalId(index),
    kind: 'proposal',
    store_name: '칠곡점',
    target_kind: targetKind,
    action_preview: `${targetKind} 변경 제안`,
    action_risk_tier: 'R2',
    preview_hash: HASH,
  };
}

afterEach(() => vi.unstubAllGlobals());

describe('승인 검토함 — 제안 대상 라벨', () => {
  it('🔒 이 시험의 기대 표가 백엔드의 표면 키 전수와 같다', () => {
    const keys = backendSurfaceKeys();

    // 공허하지 않다 — 추출이 0건이면 아래 비교가 무엇이든 통과한다.
    expect(keys.length).toBeGreaterThanOrEqual(20);
    expect(keys).toContain('orders');
    expect([...keys].sort()).toEqual(Object.keys(EXPECTED).sort());
  });

  it.each(Object.entries(EXPECTED))('%s 는 한글 라벨 %s 로 보인다', async (key, label) => {
    stubQueue([proposal(key)]);
    render(<ApprovalQueue />);

    expect(await screen.findByRole('cell', { name: label })).toBeTruthy();
    // 🔴 원문 키가 사용자 표면에 남으면 영문 스네이크 은어다.
    expect(screen.queryByRole('cell', { name: key })).toBeNull();
  });

  it('🔒 표에 없는 값은 지어내지 않고 그대로 보인다 — 서버가 말한 것을 가리지 않는다', async () => {
    // 파서가 `target_kind` 가 비면 `대상 미기재` 를 채운다. "설명이 없다" 와 "설명이 이것이다"
    // 가 화면에서 구별되도록, 표 밖의 값은 라벨 함수가 건드리지 않는다.
    stubQueue([proposal('', 0)]);
    render(<ApprovalQueue />);

    expect(await screen.findByRole('cell', { name: '대상 미기재' })).toBeTruthy();
  });

  it.each([
    ['agent_execute', '매장 운영'],
    // 같은 칸에 두 어휘가 들어온다 — 종류로 가른다. 제안 표의 키(`orders`)가 실행 승인에 와도
    // 제안 표의 라벨('재고·발주 추천')로 읽히지 않는다.
    ['orders', '자동 실행'],
  ])('실행 승인의 %s 는 제안 표가 아니라 런타임 도구 이름 표로 읽혀 %s 이다', async (key, label) => {
    stubQueue([
      {
        id: 'approval:11111111-1111-4111-8111-111111111111',
        kind: 'run',
        store_name: '칠곡점',
        target_kind: key,
        action_preview: '발주안 승인',
        action_risk_tier: 'R3',
        preview_hash: HASH,
      },
    ]);
    render(<ApprovalQueue />);

    expect(await screen.findByRole('cell', { name: label })).toBeTruthy();
    expect(screen.queryByRole('cell', { name: EXPECTED.orders })).toBeNull();
  });
});
