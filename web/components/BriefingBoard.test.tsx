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
import { InboxItemCard } from './InboxItemCard';
import { inboxItemView } from '@/lib/inbox-item';
import { briefingFixture, briefingItem } from '@/test/briefing-fixture';
import { isManagerBriefing } from '@/lib/manager-types';
import type { ManagerBriefingItem } from '@/lib/manager-types';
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

describe('BriefingBoard — native 재알림', () => {
  it('shows the same native suppression in the notification inbox', () => {
    const item = briefingItem({ notification: { status: 'suppressed', delivery_stage: null,
      reason: 'publication_failed', retry_at: null } });
    render(<ul><InboxItemCard view={inboxItemView(item, '2026-10-19T00:00:00Z')} /></ul>);
    expect(screen.getByText(/앱 알림을 게시하지 못했습니다/)).toBeTruthy();
    expect(screen.getByText(/업무는 이 화면에서 계속 확인할 수 있습니다/)).toBeTruthy();
  });
  it('shows suppression and its alternative on the same Case', () => {
    render(<BriefingBoard briefing={briefingFixture({ decision_items: [briefingItem({
      id: 'case:held', case_id: 'held', title: '확인할 자료',
      notification: { status: 'suppressed', delivery_stage: null, reason: 'repeat_limit', retry_at: null },
    })] })} />);
    expect(screen.getByText(/재알림 횟수에 도달해 추가 알림을 보류했습니다/)).toBeTruthy();
    expect(screen.getByText(/업무는 이 화면에서 계속 확인할 수 있습니다/)).toBeTruthy();
    expect(screen.getAllByRole('row', { name: /확인할 자료/ })).toHaveLength(1);
  });
});

/**
 * KPI 타일의 **보조설명** (PLAN_55 Phase 3 — 프리미티브 배선).
 *
 * 🔴 종전에는 맨 숫자 3개(`dl.briefing-counts`)였다. 설계 정본(W-TODAY)은 지표마다
 * *"왜 이 숫자가 중요한지"* 를 한 줄 달고, 그 차이가 밀도 차이로 보였다.
 *
 * 🔒 보조설명은 **이미 세는 값**에서만 만든다 — 화면이 백엔드보다 많이 아는 척하면
 * 그 문장은 다음 사람에게 "그 값이 있다"는 잘못된 신호가 된다.
 */
describe('BriefingBoard — KPI 타일 보조설명', () => {
  it('접어 둔 항목이 있으면 "지금 볼 일" 이 몇 건을 접었는지 말한다', () => {
    render(
      <BriefingBoard
        briefing={briefingFixture({
          store_scope: ['s1', 's2'],
          decision_items: [briefingItem({ id: 'a', store: { id: 's1', name: '칠곡점' } })],
          normal_summary: normalSummary({ suppressed_nonurgent_decision_count: 4 }),
        })}
      />,
    );

    expect(screen.getByText('덜 급한 4건은 접어 뒀어요')).toBeTruthy();
  });

  it('🔒 접어 둔 것이 없으면 **보조설명 줄 자체가 없다** — 빈 줄은 타일 높이를 흔든다', () => {
    const { container } = render(
      <BriefingBoard
        briefing={briefingFixture({
          store_scope: ['s1'],
          decision_items: [],
          normal_summary: normalSummary({ suppressed_nonurgent_decision_count: 0 }),
        })}
      />,
    );

    const decisionTile = [...container.querySelectorAll('.stat')].find((el) =>
      el.textContent?.startsWith('지금 볼 일'),
    );
    expect(decisionTile, '"지금 볼 일" 타일을 못 찾았다').toBeTruthy();
    expect(decisionTile?.querySelector('.stat-d')).toBeNull();
  });

  it('확인할 매장이 없으면 "관리 매장" 이 전부 정상이라고 말한다', () => {
    render(
      <BriefingBoard
        briefing={briefingFixture({ store_scope: ['s1', 's2'], decision_items: [], in_progress_items: [] })}
      />,
    );

    expect(screen.getByText('전부 정상')).toBeTruthy();
  });

  it('확인할 매장이 있으면 몇 곳인지 말한다', () => {
    render(
      <BriefingBoard
        briefing={briefingFixture({
          store_scope: ['s1', 's2', 's3'],
          decision_items: [
            briefingItem({ id: 'a', store: { id: 's1', name: '칠곡점' } }),
            briefingItem({ id: 'b', store: { id: 's2', name: '해운대점' } }),
          ],
        })}
      />,
    );

    expect(screen.getByText('확인할 곳 2곳')).toBeTruthy();
  });
});

/* ─────────────────────────────────────────────────────────────────────────────
   지표 행의 자리 (PLAN_55 Phase C)

   🔴 **스탯 3개가 132px 세로 기둥에 쌓여 있었다** (실측 2026-08-25, 라이브 DOM:
   `.briefing-heading` 이 `986px 132px` 2컬럼). `.stats` 의 `auto-fit minmax(132px,1fr)`
   가 `auto` 컬럼 안에서 1컬럼으로 접힌 것이다. 제목은 48px 인데 헤더가 302px 이 되면서
   왼쪽에 **약 200px 사공간**이 생겼다 — 캡처에서 "허전하다"로 보이던 자리가 여기다.

   설계 정본(`웹버전` W-TODAY)은 지표를 **전폭 행**으로 깐다(`blk(P,P.cols,'',stats,'flat')`).
   ───────────────────────────────────────────────────────────────────────────── */
describe('BriefingBoard — 지표 행', () => {
  it('🔒 지표가 제목 헤더 안에 있지 않다 — 좁은 컬럼에 갇히면 세로로 쌓인다', () => {
    const { container } = render(<BriefingBoard briefing={briefingFixture({})} />);
    const heading = container.querySelector('.briefing-heading');
    expect(heading, '.briefing-heading 이 없다').toBeTruthy();
    expect(
      (heading as Element).querySelector('.stats'),
      '지표가 다시 헤더 안으로 들어갔다 — 좁은 컬럼에 갇힌다',
    ).toBeNull();
  });

  it('🔒 지표 행이 보드의 직접 자식이다 — 전폭을 받는 자리', () => {
    const { container } = render(<BriefingBoard briefing={briefingFixture({})} />);
    const stats = container.querySelector('.briefing-stats');
    expect(stats, '.briefing-stats 행이 없다').toBeTruthy();
    expect((stats as Element).parentElement?.classList.contains('briefing-board')).toBe(true);
    // 양성 대조 — 지표 자체는 여전히 있다.
    expect((stats as Element).querySelector('.stats')).toBeTruthy();
  });
});

/* ─────────────────────────────────────────────────────────────────────────────
   결정 목록의 형태 (PLAN_55 Phase C1 · 정본 W-TODAY)

   🔴 **카드 목록이라 12개 매장을 훑을 수 없었다.** 정본 W-TODAY 는 승인 대기를 **표**로
   깐다 — 매장·기능·분류·근거·기한이 열로 서야 세로로 비교된다. 카드는 한 건씩 읽는
   형태라 본사가 "어디가 제일 급한가"를 한눈에 못 본다. `41` §2 가 웹에 위임한 일이
   *"대량·정밀 작업"* 인 이유다.

   ⚠️ **금액 영향·기한 열은 만들지 않는다.** `ManagerBriefingItem` 에 그 필드가 없다
   (실측). 빈 열은 "모른다"가 아니라 "0"으로 읽힌다 — 사용자 결정 2026-08-25.
   ───────────────────────────────────────────────────────────────────────────── */
describe('BriefingBoard — 결정 목록', () => {
  it('결정 항목을 표로 그린다', () => {
    render(
      <BriefingBoard
        briefing={briefingFixture({
          decision_items: [briefingItem({ id: 'a', store: { id: 's1', name: '칠곡점' } })],
        })}
      />,
    );
    expect(screen.getAllByRole('table').length).toBeGreaterThan(0);
    expect(screen.getByRole('columnheader', { name: '매장' })).toBeTruthy();
    expect(screen.getByRole('columnheader', { name: '기능' })).toBeTruthy();
    expect(screen.getByRole('columnheader', { name: '근거' })).toBeTruthy();
    expect(screen.getByRole('cell', { name: '칠곡점' })).toBeTruthy();
  });

  it('🔒 매장이 12곳이면 12행이다 — 세로로 비교되는 것이 표의 이유다', () => {
    const items = Array.from({ length: 12 }, (_, index) =>
      briefingItem({ id: `i${index}`, store: { id: `s${index}`, name: `${index}호점` } }),
    );
    render(<BriefingBoard briefing={briefingFixture({ decision_items: items })} />);
    // 결정 표의 본문 행 수. 머리 행은 thead 라 rowgroup 으로 갈린다.
    const bodies = screen.getAllByRole('rowgroup').filter((node) => node.tagName === 'TBODY');
    expect(bodies[0].querySelectorAll('tr')).toHaveLength(12);
  });

  it('🔒 비어 있으면 표가 아니라 문장이다 — 머리만 있는 표는 고장으로 읽힌다', () => {
    render(<BriefingBoard briefing={briefingFixture({ decision_items: [] })} />);
    expect(screen.getByText('지금 결정할 일은 없습니다.')).toBeTruthy();
  });

  it('🔴 실행 상태를 잃지 않는다 — 카드→표 전환이 안전 문장을 떨어뜨렸다', () => {
    /*
     * 🔴 **표로 옮기면서 `아직 실행 안 함` 이 사라졌다** (실측 2026-08-25, 웹 E2E 8건 실패).
     *    카드에는 `<span>{label(EXECUTION_LABEL, item.execution_status)}</span>` 가 있었는데
     *    열을 고르면서 빠졌다. 그 문장은 장식이 아니라 **이 제품의 안전 주장**이다 —
     *    *"에이전트가 아직 아무것도 실행하지 않았다"*. 없어지면 점주는 표에 뜬 항목이
     *    이미 나간 것으로 읽는다.
     *
     * 🔒 이 결함은 **유닛이 못 잡고 E2E 만 잡았다.** 유닛은 "표가 되는가"·"열이 몇 개인가"
     *    를 물었고, 사라진 것은 **아무도 세지 않던 문장**이었다. 그래서 여기에 등재한다.
     */
    render(
      <BriefingBoard
        briefing={briefingFixture({
          decision_items: [briefingItem({ id: 'a', execution_status: 'not_executed' })],
        })}
      />,
    );
    expect(screen.getByText('아직 실행 안 함')).toBeTruthy();
  });

  it('🔒 모르는 실행 상태는 원문을 낸다 — 조용히 사라지면 "실행 안 함"으로 읽힌다', () => {
    /*
      ⚠️ **유니온 밖으로 일부러 나간다.** 백엔드가 `ExecutionStatus` 에 값을 더하면
         웹의 유니온은 배포 전까지 그것을 모른다 — 런타임에 실제로 도착하는 것이
         바로 그 상황이다. 타입이 막아 쓸 수 없는 값이라고 검사를 안 하면,
         그때 `label()` 이 조용히 빈 문자열을 내는지 아무도 모른다.
    */
    const unknown = 'brand_new_state' as ManagerBriefingItem['execution_status'];
    render(
      <BriefingBoard
        briefing={briefingFixture({
          decision_items: [briefingItem({ id: 'a', execution_status: unknown })],
        })}
      />,
    );
    expect(screen.getByText('brand_new_state')).toBeTruthy();
  });

  it('🔒 금액·기한 열을 만들지 않는다 — 계약에 없는 값이다', () => {
    render(
      <BriefingBoard
        briefing={briefingFixture({ decision_items: [briefingItem({ id: 'a' })] })}
      />,
    );
    expect(screen.queryByRole('columnheader', { name: /금액/ })).toBeNull();
    expect(screen.queryByRole('columnheader', { name: /기한/ })).toBeNull();
  });
});


it('keeps the owner opt-out reason and its Case visible', () => {
  const raw: unknown = {
    ...briefingFixture(),
    decision_items: [{
      ...briefingItem({ id: 'case:optout', case_id: 'optout', title: '확인 요청' }),
      notification: { status: 'suppressed', delivery_stage: null, reason: 'opt_out', retry_at: null },
    }],
  };
  expect(isManagerBriefing(raw)).toBe(true);
  if (!isManagerBriefing(raw)) throw new Error('The owner preference was rejected at the API boundary');
  render(<BriefingBoard briefing={raw} />);
  expect(screen.getByText(/수신 설정에 따라 앱 알림을 보내지 않았습니다/)).toBeTruthy();
  expect(screen.getByText(/업무는 이 화면에서 계속 확인할 수 있습니다/)).toBeTruthy();
  expect(screen.getAllByRole('row', { name: /확인 요청/ })).toHaveLength(1);
});
