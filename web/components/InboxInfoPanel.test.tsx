/**
 * `/notifications` 정보 칸이 **말하는 숫자** (PLAN_54 C1 Phase 1).
 *
 * 🔴 이 칸은 "정상 운영 매장 12곳" 이라 말했고 같은 시각 `/today` 는 "12곳 중 3곳만
 *    확인하면 됩니다" 라 말했다. 둘 다 렌더에 성공하고 각자만 보면 멀쩡하다 —
 *    **나란히 놓아야** 어긋남이 보인다. 그래서 사람 눈 대신 이 두 파일이 본다.
 *
 * 🔒 `BriefingBoard.test.tsx` 와 **같은 함수**(`briefingScope`)를 붙잡는다. 그 함수를
 *    흔들면 둘이 함께 빨개진다.
 */
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { InboxInfoPanel } from './InboxInfoPanel';
import { briefingScope } from '@/lib/briefing-scope';
import { normalSummary } from '@/lib/normal-summary';
import { briefingFixture, briefingItem } from '@/test/briefing-fixture';

describe('InboxInfoPanel — /today 와 같은 사실을 말한다', () => {
  it('매장 수 문장이 브리핑 헤더와 같은 함수에서 나온다', () => {
    const briefing = briefingFixture({
      store_scope: ['s1', 's2', 's3'],
      decision_items: [briefingItem({ id: 'a', store: { id: 's1', name: '칠곡점' } })],
    });

    render(<InboxInfoPanel scope={briefingScope(briefing)} />);

    // 🔒 `BriefingBoard.test.tsx` 의 같은 문장과 **글자까지** 같아야 한다.
    expect(screen.getByText('매장 3곳 중 1곳만 확인하면 됩니다.')).toBeTruthy();
  });

  it('🔴 "정상 운영 매장 N곳" 이라는 옛 문장을 더 이상 말하지 않는다', () => {
    const briefing = briefingFixture({
      store_scope: ['s1', 's2', 's3'],
      decision_items: [briefingItem({ id: 'a', store: { id: 's1', name: '칠곡점' } })],
      // 옛 코드가 읽던 필드 — *정상* 매장 수가 아니라 **전체** 매장 수다.
      normal_summary: normalSummary({ store_count: 3 }),
    });

    render(<InboxInfoPanel scope={briefingScope(briefing)} />);

    expect(screen.queryByText(/정상 운영 매장 3곳/)).toBeNull();
  });

  it('접힌 결정 수를 낸다', () => {
    const briefing = briefingFixture({
      normal_summary: normalSummary({ suppressed_nonurgent_decision_count: 5 }),
    });

    render(<InboxInfoPanel scope={briefingScope(briefing)} />);

    expect(screen.getByText(/덜 급한 결정 5건/)).toBeTruthy();
  });

  it('브리핑을 못 읽으면 숫자를 지어내지 않는다', () => {
    render(<InboxInfoPanel scope={null} />);
    expect(screen.getByText('정상 운영 요약을 확인하지 못했습니다.')).toBeTruthy();
    expect(screen.queryByText(/매장 .*곳/)).toBeNull();
  });
});
