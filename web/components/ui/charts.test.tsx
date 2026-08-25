/**
 * 시각 어휘 프리미티브 계약 (PLAN_56 Phase 1).
 *
 * ## 왜 이 층이 필요한가
 *
 * 시연 캡처를 보고 나온 피드백은 *"단순 금액이 찍혀 있는 것보다 다른 형태면 좋겠다"*
 * 였다(P7). 그 답은 차트를 더하는 것이 아니라 **숫자를 결정 가능한 형태로 바꾸는 것**
 * 이고(PLAN_56 §0.4), 그러려면 화면마다 막대를 손으로 그리는 대신 **의미가 고정된
 * 어휘**가 있어야 한다. 프리미티브가 없으면 화면 47장이 또 각자 다른 막대를 그린다 —
 * PLAN_55 가 이미 같은 이유로 프리미티브 9종을 만들었다.
 *
 * ## 이 파일이 고정하는 것
 *
 * 픽셀이 아니라 **거짓말을 막는 규칙**이다. 시각화는 틀려도 렌더에 성공하므로
 * (`[[clipped-layout-passes-every-sensor]]` 와 같은 계열) 규칙을 여기서 못박는다:
 *
 * - 합이 안 맞는 구성은 **정규화하지 않고 거부**한다 — 조용히 맞추면 거짓 구성이 된다
 * - 자료 없는 칸은 **0 이 아니라 빈칸**이다 — 0 은 "쟀더니 0" 이라는 뜻이다
 * - 그림 옆에는 **같은 값의 텍스트**가 항상 있다 — 그림에서 값을 못 읽으면 화면이 숫자를 잃는다
 * - 조각이 2개뿐인 도넛은 **막대로 대체**한다 (PLAN_56 §0.4.1)
 */
import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import {
  CompositionBar,
  DeltaBar,
  Donut,
  HeatCell,
  ParetoList,
  Quadrant,
  Sparkline,
} from '@/components/ui/charts';

describe('CompositionBar — 합계를 구성으로', () => {
  it('조각을 비율대로 그리고 같은 값을 텍스트로도 낸다', () => {
    render(
      <CompositionBar
        label="매출 구성"
        total={1_000}
        parts={[
          { key: 'cost', label: '재료비', value: 400, tone: 'wait' },
          { key: 'margin', label: '마진', value: 600, tone: 'done' },
        ]}
      />,
    );
    const region = screen.getByRole('group', { name: '매출 구성' });
    // 🔒 그림만 두지 않는다 — 값이 텍스트로 읽혀야 한다.
    expect(within(region).getByText('재료비')).toBeTruthy();
    expect(within(region).getByText('마진')).toBeTruthy();
  });

  it('🔒 조각 합이 전체를 넘으면 정규화하지 않고 거부한다', () => {
    // 조용히 맞추면 "구성" 이 아니라 지어낸 그림이 된다.
    const { container } = render(
      <CompositionBar
        label="깨진 구성"
        total={100}
        parts={[
          { key: 'a', label: 'A', value: 80, tone: 'wait' },
          { key: 'b', label: 'B', value: 80, tone: 'done' },
        ]}
      />,
    );
    expect(container.firstChild).toBeNull();
  });

  it('전체가 0이면 그리지 않는다', () => {
    const { container } = render(
      <CompositionBar label="빈 구성" total={0} parts={[{ key: 'a', label: 'A', value: 0 }]} />,
    );
    expect(container.firstChild).toBeNull();
  });

  it('🔴 금액이 아닌 구성에 `원` 을 붙이지 않는다', () => {
    // 단위가 못박혀 있으면 매장 수 구성이 `12원` 이라고 말한다 — 렌더에는 성공하고
    // 거짓말만 한다. 그래서 단위를 받는다.
    render(
      <CompositionBar
        label="매장 구성"
        total={12}
        unit="곳"
        parts={[
          { key: 'a', label: '확인 필요', value: 3, tone: 'wait' },
          { key: 'b', label: '정상', value: 9, tone: 'done' },
        ]}
      />,
    );
    const region = screen.getByRole('group', { name: '매장 구성' });
    expect(within(region).getByText('3곳')).toBeTruthy();
    expect(within(region).queryByText(/원/)).toBeNull();
  });

  it('단위를 안 주면 금액으로 읽는다 — 기존 호출부가 그대로 산다', () => {
    render(
      <CompositionBar
        label="매출 구성"
        total={1_000}
        parts={[{ key: 'a', label: '재료비', value: 400, tone: 'wait' }]}
      />,
    );
    expect(
      within(screen.getByRole('group', { name: '매출 구성' })).getByText('400원'),
    ).toBeTruthy();
  });
});

describe('DeltaBar — 기준 대비 격차', () => {
  it('음수는 왼쪽, 양수는 오른쪽으로 뻗는다', () => {
    render(<DeltaBar label="표준 대비" value={-4.2} max={10} unit="%p" />);
    const bar = screen.getByRole('img', { name: /표준 대비/ });
    expect(bar.getAttribute('data-sign')).toBe('negative');
  });

  it('🔒 0 은 막대 없이 "같다" 고 말한다', () => {
    // 0 을 길이 0 막대로 그리면 "자료가 없다" 와 구별되지 않는다.
    render(<DeltaBar label="표준 대비" value={0} max={10} unit="%p" />);
    expect(screen.getByRole('img', { name: /표준 대비/ }).getAttribute('data-sign')).toBe('zero');
  });

  it('기준이 없으면(null) 아무것도 그리지 않는다', () => {
    const { container } = render(<DeltaBar label="표준 대비" value={null} max={10} unit="%p" />);
    expect(container.firstChild).toBeNull();
  });
});

describe('🔴 실 데이터 캡처가 드러낸 것 (2026-08-25)', () => {
  /*
    🔴 **세 결함 다 렌더에는 성공했다.** 유닛 20건·타입체크·빌드가 전부 초록인 채로
       화면에만 틀려 있었다 — 이 파일 머리말이 경고한 바로 그 방식이다. 캡처를 눈으로
       보고서야 드러났으므로, 본 것을 여기 고정한다.
  */

  it('🔴 격차 막대가 원시 부동소수를 그대로 찍지 않는다', () => {
    // 화면에 `−4.1881%p` 가 떴다. 계약값은 `-4.1881…` 이고 표시는 소수 한 자리다.
    render(<DeltaBar label="표준 대비" value={-4.1881} max={10} unit="%p" />);
    const bar = screen.getByRole('img', { name: /표준 대비/ });
    expect(bar.getAttribute('aria-label')).toContain('4.2%p');
    expect(bar.getAttribute('aria-label')).not.toContain('4.1881');
  });

  it('🔴 사분면은 0 이 아니라 **관측 범위**에 맞춰 편다', () => {
    /*
      🔴 마진율이 0.53~0.73 인데 세로 위치를 `rate / max * 100%` 로 잡아서
         **점이 전부 위쪽 절반**에 몰리고 아래 절반이 통째로 비었다. 빈 구역은
         "그 구역에 메뉴가 없다" 로 읽히는데 사실이 아니다.
      🔒 가장 낮은 점은 아래쪽에, 가장 높은 점은 위쪽에 온다.
    */
    render(
      <Quadrant
        label="범위"
        xLabel="판매량"
        yLabel="마진율"
        points={[
          { key: 'low', label: '낮음', x: 18, y: 0.53 },
          { key: 'mid', label: '중간', x: 54, y: 0.62 },
          { key: 'high', label: '높음', x: 135, y: 0.73 },
        ]}
      />,
    );
    const nodes = screen.getAllByTestId('quadrant-point');
    const bottom = (node: HTMLElement) => Number.parseFloat(node.style.insetBlockEnd);
    const left = (node: HTMLElement) => Number.parseFloat(node.style.insetInlineStart);
    const [low, mid, high] = nodes as HTMLElement[];
    expect(bottom(low)).toBeLessThan(bottom(mid));
    expect(bottom(mid)).toBeLessThan(bottom(high));
    expect(left(low)).toBeLessThan(left(high));
    // 🔒 가장자리에 딱 붙이지 않는다 — 라벨이 상자 밖으로 잘려 나간다(실측: 아메리카노).
    expect(Math.min(...(nodes as HTMLElement[]).map(left))).toBeGreaterThan(0);
    expect(Math.max(...(nodes as HTMLElement[]).map(left))).toBeLessThan(100);
  });

  it('🔴 십자선이 **실제 중앙값 위치**에 온다 (50% 고정이 아니다)', () => {
    /*
      🔴 점은 관측 범위로 폈는데 십자선은 CSS 가 50% 에 고정으로 그렸다. 판매량
         18·31·36·40·54·72·135 의 중앙값은 40 이고 편 좌표로는 24% 근처인데, 선은
         50% 에 있어 **중앙값보다 작은 점이 선 오른쪽에 떴다.** `data-zone` 은 맞으니
         테스트는 통과하고 사람 눈에만 틀린다.
    */
    render(
      <Quadrant
        label="십자선"
        xLabel="판매량"
        yLabel="마진율"
        points={[
          { key: 'a', label: 'A', x: 18, y: 0.55 },
          { key: 'b', label: 'B', x: 40, y: 0.6 },
          { key: 'c', label: 'C', x: 135, y: 0.65 },
        ]}
      />,
    );
    const plot = screen.getByTestId('quadrant-plot');
    const midX = Number.parseFloat(plot.style.getPropertyValue('--chart-mid-x'));
    // 중앙값 40 은 18~135 범위에서 앞쪽에 있다 — 선도 앞쪽이어야 한다.
    expect(midX).toBeGreaterThan(8);
    expect(midX).toBeLessThan(40);
    const b = screen.getAllByTestId('quadrant-point')[1] as HTMLElement;
    // 중앙값과 같은 값을 가진 점은 선 **위**에 온다.
    expect(Number.parseFloat(b.style.insetInlineStart)).toBeCloseTo(midX, 3);
  });

  it('🔒 축의 값이 하나뿐이면 가운데에 둔다 (0 으로 나누지 않는다)', () => {
    render(
      <Quadrant
        label="같은 값"
        xLabel="판매량"
        yLabel="마진율"
        points={[
          { key: 'a', label: 'A', x: 10, y: 0.5 },
          { key: 'b', label: 'B', x: 20, y: 0.5 },
        ]}
      />,
    );
    const bottoms = screen
      .getAllByTestId('quadrant-point')
      .map((node) => Number.parseFloat((node as HTMLElement).style.insetBlockEnd));
    expect(bottoms.every((value) => Number.isFinite(value))).toBe(true);
    expect(new Set(bottoms).size).toBe(1);
  });

  it('🔴 파레토 경계 문구가 실제 누적을 말한다', () => {
    // "점선 위까지가 80%" 라고 적었는데 실제로는 87% 였다 — 문구가 값과 어긋난다.
    render(
      <ParetoList
        label="마진 기여"
        items={[
          { key: 'a', label: 'A', value: 60 },
          { key: 'b', label: 'B', value: 30 },
          { key: 'c', label: 'C', value: 10 },
        ]}
      />,
    );
    const cutoff = screen
      .getAllByTestId('pareto-row')
      .find((row) => row.getAttribute('data-cutoff') === 'true');
    expect(cutoff?.getAttribute('data-cumulative')).toBe('90');
  });
});

describe('Sparkline — 추이', () => {
  it('🔒 자료 없는 날은 0 이 아니라 빈칸이다', () => {
    // 0 으로 그리면 "그날 매출이 0" 이라는 거짓이 된다.
    render(
      <Sparkline
        label="최근 추이"
        points={[
          { key: '08-24', value: null },
          { key: '08-25', value: 1_632_500 },
        ]}
      />,
    );
    const chart = screen.getByRole('group', { name: '최근 추이' });
    const empty = within(chart).getAllByTestId('spark-point').filter(
      (node) => node.getAttribute('data-empty') === 'true',
    );
    expect(empty).toHaveLength(1);
  });

  it('기준선을 받으면 함께 그린다', () => {
    render(
      <Sparkline
        label="최근 추이"
        points={[{ key: 'a', value: 10 }, { key: 'b', value: 20 }]}
        baseline={{ value: 15, label: '표준' }}
      />,
    );
    expect(screen.getByTestId('spark-baseline')).toBeTruthy();
  });

  it('점이 하나도 없으면 그리지 않는다', () => {
    const { container } = render(<Sparkline label="빈 추이" points={[]} />);
    expect(container.firstChild).toBeNull();
  });
});

describe('Quadrant — 판매량 × 마진율', () => {
  const points = [
    { key: 'a', label: '아메리카노', x: 120, y: 0.64 },
    { key: 'b', label: '크루아상', x: 20, y: 0.53 },
    { key: 'c', label: '카페라떼', x: 90, y: 0.62 },
  ];

  it('네 구역으로 나누고 점마다 이름을 붙인다', () => {
    render(<Quadrant label="메뉴 판단" points={points} xLabel="판매량" yLabel="마진율" />);
    const chart = screen.getByRole('group', { name: '메뉴 판단' });
    expect(within(chart).getAllByTestId('quadrant-point')).toHaveLength(3);
  });

  it('🔒 점이 하나뿐이면 그리지 않는다 — 중앙값이 자기 자신이라 구역이 무의미하다', () => {
    const { container } = render(
      <Quadrant label="메뉴 판단" points={[points[0]]} xLabel="판매량" yLabel="마진율" />,
    );
    expect(container.firstChild).toBeNull();
  });
});

describe('HeatCell — 근무표 셀', () => {
  it('토큰 톤만 받는다', () => {
    render(<HeatCell tone="user" label="09:00-18:00" />);
    expect(screen.getByText('09:00-18:00').getAttribute('data-tone')).toBe('user');
  });

  it('🔒 비어 있음과 휴무는 다른 셀이다', () => {
    // 배정이 없는 것("공석")과 쉬는 날("휴무")을 같게 그리면 공석이 안 보인다.
    render(
      <>
        <HeatCell tone="none" label="휴무" />
        <HeatCell tone="error" label="미배정" />
      </>,
    );
    expect(screen.getByText('휴무').getAttribute('data-tone')).toBe('none');
    expect(screen.getByText('미배정').getAttribute('data-tone')).toBe('error');
  });
});

describe('ParetoList — 기여 순위', () => {
  const items = [
    { key: 'a', label: '아메리카노', value: 304_155 },
    { key: 'b', label: '카페라떼', value: 202_392 },
    { key: 'c', label: '복숭아 아이스티', value: 158_328 },
    { key: 'd', label: '바닐라라떼', value: 123_600 },
  ];

  it('내림차순으로 정렬하고 누적 비율을 낸다', () => {
    render(<ParetoList label="마진 기여" items={items} />);
    const rows = screen.getAllByTestId('pareto-row');
    expect(rows[0].textContent).toContain('아메리카노');
    expect(rows.at(-1)?.textContent).toContain('바닐라라떼');
  });

  it('🔒 누적 80% 를 넘는 첫 항목에 경계를 표시한다', () => {
    render(<ParetoList label="마진 기여" items={items} />);
    const marked = screen
      .getAllByTestId('pareto-row')
      .filter((row) => row.getAttribute('data-cutoff') === 'true');
    // 경계는 하나뿐이다 — 여럿이면 "상위 몇 개" 라는 문장이 성립하지 않는다.
    expect(marked).toHaveLength(1);
  });

  it('항목이 없으면 그리지 않는다', () => {
    const { container } = render(<ParetoList label="마진 기여" items={[]} />);
    expect(container.firstChild).toBeNull();
  });
});

describe('Donut — 한 단위의 구성 (PLAN_56 §0.4.1)', () => {
  const five = [
    { key: 'ingredient', label: '재료비', value: 1_200, tone: 'wait' as const },
    { key: 'sub', label: '부자재', value: 300, tone: 'sys' as const },
    { key: 'pack', label: '포장', value: 200, tone: 'policy' as const },
    { key: 'etc', label: '기타', value: 100, tone: 'error' as const },
    { key: 'margin', label: '공헌이익', value: 2_700, tone: 'done' as const },
  ];

  it('가운데 값과 정의 목록을 함께 낸다', () => {
    render(<Donut label="1잔 원가 구성" total={4_500} parts={five} centerValue="60.0%" centerLabel="공헌이익률" />);
    const chart = screen.getByRole('group', { name: '1잔 원가 구성' });
    // ⚠️ `getByText('60.0%')` 로는 못 잡는다 — 범례의 공헌이익 조각도 **같은 60.0%** 다.
    //    둘이 같은 것이 옳으므로(가운데 값은 한 조각의 요약이다) 자리로 집는다.
    expect(within(chart).getByTestId('donut-center').textContent).toContain('60.0%');
    expect(within(chart).getByTestId('donut-center').textContent).toContain('공헌이익률');
    // 🔒 그림 옆에 같은 값의 텍스트가 항상 있다.
    for (const part of five) {
      expect(within(chart).getByText(part.label)).toBeTruthy();
    }
  });

  it('🔒 조각이 2개 이하면 도넛 대신 막대로 그린다', () => {
    // 2조각 파이는 막대 하나보다 나은 게 없다 (PLAN_56 §0.4.1).
    render(
      <Donut
        label="1잔 원가 구성"
        total={4_500}
        parts={[
          { key: 'ingredient', label: '재료비', value: 1_800, tone: 'wait' },
          { key: 'margin', label: '마진', value: 2_700, tone: 'done' },
        ]}
      />,
    );
    expect(screen.getByRole('group', { name: '1잔 원가 구성' }).getAttribute('data-shape')).toBe(
      'bar',
    );
  });

  it('조각이 3개 이상이면 도넛이다', () => {
    render(<Donut label="1잔 원가 구성" total={4_500} parts={five} />);
    expect(screen.getByRole('group', { name: '1잔 원가 구성' }).getAttribute('data-shape')).toBe(
      'donut',
    );
  });

  it('🔒 조각 합이 전체와 다르면 거부한다', () => {
    const { container } = render(
      <Donut
        label="깨진 구성"
        total={4_500}
        parts={[
          { key: 'a', label: 'A', value: 1_000, tone: 'wait' },
          { key: 'b', label: 'B', value: 1_000, tone: 'sys' },
          { key: 'c', label: 'C', value: 1_000, tone: 'done' },
        ]}
      />,
    );
    expect(container.firstChild).toBeNull();
  });
});
