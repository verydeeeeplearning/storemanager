/**
 * `/today` 브리핑 헤더가 **말하는 숫자** (PLAN_54 C1 Phase 1).
 *
 * 🔒 이 파일과 `InboxInfoPanel.test.tsx` 는 **한 함수를 함께 붙잡는다.**
 *    `briefingScope()` 를 흔들면 둘이 같이 빨개져야 한다 — 그것이 "두 화면이 같은
 *    사실을 말한다"의 유일한 기계적 증거다. 문구를 양쪽에서 똑같이 적어 두는 것으로는
 *    다음에 한쪽만 바뀌는 것을 막지 못한다.
 */
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { BriefingBoard } from './BriefingBoard';
import { briefingFixture, briefingItem } from '@/test/briefing-fixture';
import { normalSummary } from '@/lib/normal-summary';

describe('BriefingBoard — 매장 수', () => {
  it('일부만 확인이 필요하면 분자와 분모를 함께 말한다', () => {
    render(
      <BriefingBoard
        briefing={briefingFixture({
          store_scope: ['s1', 's2', 's3'],
          decision_items: [briefingItem({ id: 'a', store: { id: 's1', name: '칠곡점' } })],
        })}
      />,
    );

    expect(screen.getByText('매장 3곳 중 1곳만 확인하면 됩니다.')).toBeTruthy();
  });

  it('확인할 것이 없으면 "모두 정상"', () => {
    render(<BriefingBoard briefing={briefingFixture()} />);
    expect(screen.getByText('매장 3곳 모두 정상입니다.')).toBeTruthy();
  });
});

describe('BriefingBoard — 얼마나 줄였는지', () => {
  it('🔴 접힌 결정 수를 화면에 낸다 — 백엔드가 세는데 렌더하는 코드가 0건이었다', () => {
    render(
      <BriefingBoard
        briefing={briefingFixture({
          normal_summary: normalSummary({ suppressed_nonurgent_decision_count: 5 }),
        })}
      />,
    );

    expect(screen.getByText(/덜 급한 결정 5건/)).toBeTruthy();
  });

  it('접은 것이 없으면 없다고 말한다 — 빈 칸을 남기지 않는다', () => {
    render(
      <BriefingBoard
        briefing={briefingFixture({
          store_scope: ['s1'],
          decision_items: [briefingItem({ id: 'a', store: { id: 's1', name: '칠곡점' } })],
        })}
      />,
    );

    expect(screen.getByText('접어 둔 항목은 없습니다')).toBeTruthy();
  });

  it('⚠️ 자동 종결은 이 컴포넌트가 말하지 않는다 — `/today` 가 전용 구획으로 그린다', () => {
    render(
      <BriefingBoard
        briefing={briefingFixture({
          normal_summary: normalSummary({
            suppressed_nonurgent_decision_count: 2,
            auto_closed_count: 4,
          }),
        })}
      />,
    );

    expect(screen.getByText(/덜 급한 결정 2건/)).toBeTruthy();
    // 한 화면이 같은 사실을 두 번 말하면 점주는 두 개의 일로 센다.
    expect(screen.queryByText(/끝난 일 4건/)).toBeNull();
  });
});

describe('BriefingBoard — 비가용', () => {
  it('브리핑이 없으면 정적 예시 수치를 운영 사실처럼 표시하지 않는다', () => {
    render(<BriefingBoard briefing={null} />);
    expect(screen.getByText(/실시간 운영 브리핑 연결을 기다리고 있어요/)).toBeTruthy();
    expect(screen.queryByText(/모두 정상입니다/)).toBeNull();
  });
});
