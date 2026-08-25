/**
 * 공용 프리미티브 계약 (PLAN_55 Phase 3).
 *
 * ## 왜 이것이 "UI/UX 가 허접하다" 의 답인가
 *
 * 설계 정본(`prototypes/데모웹앱/웹버전`)은 화면을 **조합 가능한 프리미티브 15종**으로
 * 짠다 — `stat`·`kv`·`tbl`·`bar`·`tl`·`bulk`·`cb`·`chips`·`fld`·`opt`·`steps`·`blk`…
 * 그 덕에 26화면이 같은 밀도·같은 위계·같은 조작 어휘를 갖는다.
 *
 * 🔴 **우리에겐 그 층이 없었다**(실측 2026-08-24: 프로토타입 클래스 13종이 `globals.css`
 * 에 **전부 0건**). 대신 화면마다 자기 전용 클래스를 새로 만들었다(`briefing-row`·
 * `briefing-meta`·`briefing-counts`…). 그래서 화면 47장이 서로 닮지 않고, 각각이 얇다.
 *
 * 색을 아무리 고쳐도 이건 안 고쳐진다 — **구성요소가 없는 것**이기 때문이다.
 *
 * ## 이 파일이 고정하는 것
 *
 * 마크업 모양이 아니라 **계약**이다. 클래스 이름을 바꿔도 안 깨지고, 의미가 바뀌면 깨진다.
 */
import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import {
  AlertBanner,
  Block,
  BulkBar,
  DataTable,
  KeyValue,
  ProgressBar,
  Stat,
  StatGrid,
  Timeline,
  Stepper,
} from './primitives';

describe('Block — 구획', () => {
  it('제목을 heading 으로 낸다', () => {
    render(<Block title="승인 대기 2건">본문</Block>);
    expect(screen.getByRole('heading', { name: '승인 대기 2건' })).toBeTruthy();
  });

  it('🔒 제목이 없으면 **빈 헤더를 남기지 않는다**', () => {
    // 빈 헤더는 보이지 않는 여백을 만든다 — 운영 허브의 대량 여백이 이렇게 생겼다.
    const { container } = render(<Block>본문</Block>);
    expect(container.querySelector('.blk-h')).toBeNull();
  });

  it('제목 없이 extra 만 있어도 헤더가 선다', () => {
    render(<Block extra={<span>보조</span>}>본문</Block>);
    expect(screen.getByText('보조')).toBeTruthy();
  });
});

describe('Stat — 지표 타일', () => {
  it('레이블·값·보조설명을 낸다', () => {
    render(<Stat label="승인 대기" value="2" detail="기한 오늘 18:00" />);
    expect(screen.getByText('승인 대기')).toBeTruthy();
    expect(screen.getByText('2')).toBeTruthy();
    expect(screen.getByText('기한 오늘 18:00')).toBeTruthy();
  });

  it('🔒 값이 없으면 "null"·"undefined" 를 그리지 않고 대시를 낸다', () => {
    // 자료 미도착을 문자열로 흘리면 점주가 그것을 값으로 읽는다.
    render(<Stat label="마진" value={null} />);
    expect(screen.queryByText(/null|undefined|NaN/)).toBeNull();
    expect(screen.getByText('—')).toBeTruthy();
  });

  it('보조설명이 없으면 빈 줄을 남기지 않는다', () => {
    const { container } = render(<Stat label="긴급" value="1" />);
    expect(container.querySelector('.stat-d')).toBeNull();
  });

  it('tone 이 데이터 속성으로 나간다 (색은 CSS 가 소유)', () => {
    const { container } = render(<Stat label="긴급" value="1" tone="urgent" />);
    expect(container.querySelector('[data-tone="urgent"]')).toBeTruthy();
  });
});

describe('StatGrid — 지표 줄', () => {
  it('자식 개수를 열 수로 알린다', () => {
    const { container } = render(
      <StatGrid>
        <Stat label="a" value="1" />
        <Stat label="b" value="2" />
        <Stat label="c" value="3" />
      </StatGrid>,
    );
    expect(container.querySelector('[data-count="3"]')).toBeTruthy();
  });
});

describe('DataTable — 표', () => {
  const COLUMNS = [
    { key: 'name', header: '항목' },
    { key: 'amount', header: '금액 영향', align: 'right' as const, numeric: true, width: '96px' },
  ];
  const ROWS = [
    { id: 'a', cells: { name: '발주안 승인', amount: '32.4만원' } },
    { id: 'b', cells: { name: '근무표 확정', amount: '412만원' } },
  ];

  it('헤더와 행을 낸다', () => {
    render(<DataTable columns={COLUMNS} rows={ROWS} caption="승인 대기" />);
    expect(screen.getByRole('columnheader', { name: '금액 영향' })).toBeTruthy();
    expect(screen.getAllByRole('row')).toHaveLength(3); // 헤더 1 + 본문 2
  });

  it('🔒 수치 열은 **자릿수 정렬**된다 — 금액이 흔들리면 비교가 안 된다', () => {
    const { container } = render(<DataTable columns={COLUMNS} rows={ROWS} caption="x" />);
    const numericCell = container.querySelector('td[data-numeric="true"]');
    expect(numericCell).toBeTruthy();
    expect(numericCell?.getAttribute('data-align')).toBe('right');
  });

  it('🔒 행이 없으면 **머리만 있는 표를 남기지 않는다**', () => {
    // 빈 표는 "자료가 없다" 가 아니라 "고장났다" 로 읽힌다.
    render(<DataTable columns={COLUMNS} rows={[]} caption="승인 대기" empty="승인 대기 건이 없어요" />);
    expect(screen.queryByRole('table')).toBeNull();
    expect(screen.getByText('승인 대기 건이 없어요')).toBeTruthy();
  });

  it('caption 이 표의 접근 가능한 이름이 된다', () => {
    render(<DataTable columns={COLUMNS} rows={ROWS} caption="승인 대기 목록" />);
    expect(screen.getByRole('table', { name: '승인 대기 목록' })).toBeTruthy();
  });
});

describe('ProgressBar — 진행률', () => {
  it('접근 가능한 progressbar 로 값을 알린다', () => {
    render(<ProgressBar percent={79} label="오픈 체크" />);
    const bar = screen.getByRole('progressbar', { name: '오픈 체크' });
    expect(bar.getAttribute('aria-valuenow')).toBe('79');
  });

  it('🔒 범위를 벗어난 값을 **잘라낸다** — 110% 짜리 막대는 레이아웃을 부순다', () => {
    render(<ProgressBar percent={140} label="a" />);
    expect(screen.getByRole('progressbar', { name: 'a' }).getAttribute('aria-valuenow')).toBe('100');
  });

  it('🔒 음수·NaN 도 막는다', () => {
    render(<ProgressBar percent={-20} label="b" />);
    render(<ProgressBar percent={Number.NaN} label="c" />);
    expect(screen.getByRole('progressbar', { name: 'b' }).getAttribute('aria-valuenow')).toBe('0');
    expect(screen.getByRole('progressbar', { name: 'c' }).getAttribute('aria-valuenow')).toBe('0');
  });
});

describe('Timeline — 실행 상태', () => {
  const ITEMS = [
    { title: '초안 생성 완료', detail: '08-12 06:00', done: true },
    { title: '점주 승인 대기', detail: '기한 오늘 18:00' },
  ];

  it('끝난 단계와 남은 단계를 구별한다', () => {
    const { container } = render(<Timeline items={ITEMS} label="실행 상태" />);
    expect(container.querySelectorAll('[data-done="true"]')).toHaveLength(1);
    expect(container.querySelectorAll('[data-done="false"]')).toHaveLength(1);
  });

  it('목록으로 읽힌다', () => {
    render(<Timeline items={ITEMS} label="실행 상태" />);
    const list = screen.getByRole('list', { name: '실행 상태' });
    expect(within(list).getAllByRole('listitem')).toHaveLength(2);
  });
});

describe('BulkBar — 일괄 처리', () => {
  it('선택 건수를 말한다', () => {
    render(<BulkBar selectedCount={2} actions={<button type="button">승인</button>} />);
    expect(screen.getByText(/2건 선택/)).toBeTruthy();
  });

  it('🔒 0건이면 **바 자체가 없다** — 누를 수 없는 버튼을 보여주지 않는다', () => {
    const { container } = render(
      <BulkBar selectedCount={0} actions={<button type="button">승인</button>} />,
    );
    expect(container.firstChild).toBeNull();
  });
});

describe('AlertBanner — 긴급', () => {
  it('role=alert 로 즉시 읽힌다', () => {
    render(<AlertBanner title="긴급 — 주방 안전 사고" detail="박알바 · 3분 전" />);
    expect(screen.getByRole('alert')).toBeTruthy();
  });

  it('행동을 함께 낸다', () => {
    render(
      <AlertBanner
        title="긴급"
        detail="d"
        action={<button type="button">지금 확인</button>}
      />,
    );
    expect(screen.getByRole('button', { name: '지금 확인' })).toBeTruthy();
  });
});

describe('KeyValue — 레이블·값 행', () => {
  it('레이블과 값을 쌍으로 낸다', () => {
    render(<KeyValue label="무슨 일" value="근무표 초안 완성" />);
    expect(screen.getByText('무슨 일')).toBeTruthy();
    expect(screen.getByText('근무표 초안 완성')).toBeTruthy();
  });

  it('🔒 값이 비면 대시를 낸다', () => {
    render(<KeyValue label="기한" value={null} />);
    expect(screen.getByText('—')).toBeTruthy();
  });
});


describe('Stepper — 수량 (PLAN_55 Phase C5)', () => {
  /**
   * 🔴 **PoS 화면에서 수량은 타이핑이 아니라 두드림이다.** 정본 웹 16화면 중 7화면이
   *    스텝퍼를 쓴다(발주·재고·근무 인원). 우리는 전부 자유 텍스트 입력이었고, 그러면
   *    ① 한 손으로 못 고치고 ② 오타가 검증 오류로만 돌아온다.
   *
   * 🔒 **자유 입력을 없애지 않는다.** 12 → 300 을 스텝퍼로 두드릴 수는 없다. 스텝퍼는
   *    입력을 감싸는 것이지 대체하는 것이 아니다.
   */
  it('🔴 두 버튼과 입력칸을 함께 낸다', () => {
    render(<Stepper label="원두 1kg" value="4" onChange={() => {}} />);
    expect(screen.getByRole('button', { name: '하나 줄임' })).toBeTruthy();
    expect(screen.getByRole('button', { name: '하나 늘림' })).toBeTruthy();
    expect((screen.getByLabelText('원두 1kg') as HTMLInputElement).value).toBe('4');
  });

  it('🔴 두드리면 값이 1씩 움직인다', () => {
    const seen: string[] = [];
    render(<Stepper label="원두" value="4" onChange={(next) => seen.push(next)} />);
    fireEvent.click(screen.getByRole('button', { name: '하나 늘림' }));
    fireEvent.click(screen.getByRole('button', { name: '하나 줄임' }));
    expect(seen).toEqual(['5', '3']);
  });

  it('🔒 0 아래로 내려가지 않는다 — 음수 발주는 검증 오류가 아니라 무의미다', () => {
    const seen: string[] = [];
    render(<Stepper label="원두" value="0" onChange={(next) => seen.push(next)} />);
    fireEvent.click(screen.getByRole('button', { name: '하나 줄임' }));
    expect(seen).toEqual([]);
    expect(screen.getByRole('button', { name: '하나 줄임' }).hasAttribute('disabled')).toBe(true);
  });

  it('🔒 자유 입력이 살아 있다 — 12에서 300 을 두드릴 수는 없다', () => {
    const seen: string[] = [];
    render(<Stepper label="원두" value="12" onChange={(next) => seen.push(next)} />);
    fireEvent.change(screen.getByLabelText('원두'), { target: { value: '300' } });
    expect(seen).toEqual(['300']);
  });

  it('⚠️ 숫자가 아닌 값에서는 두드림을 잠금다 — 추측해서 고치지 않는다', () => {
    render(<Stepper label="원두" value="열개" onChange={() => {}} />);
    // 값을 0 으로 가정해 1 로 만들면, 사용자가 적은 것을 화면이 조용히 버린다.
    expect(screen.getByRole('button', { name: '하나 늘림' }).hasAttribute('disabled')).toBe(true);
    expect(screen.getByRole('button', { name: '하나 줄임' }).hasAttribute('disabled')).toBe(true);
  });
});
