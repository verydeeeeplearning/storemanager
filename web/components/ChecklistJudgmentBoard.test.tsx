/**
 * 체크리스트 현황 — 지표 · 이행률 · 표 (PLAN_55 Phase C7 · 정본 `W-CHK`).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-25)
 *
 * 이 화면은 *"오늘 우리 매장이 얼마나 돌아갔나"* 를 보는 자리인데, 그 답인 **이행률이
 * 없었다.** `완료한 업무 7` 이라는 숫자만 있고 분모가 없어서, 7 이 좋은 건지 나쁜 건지
 * 화면만 봐서는 알 수 없었다. 정본 `W-CHK` 는 진행바로 그것을 먼저 보여 준다.
 *
 * 그리고 예외·체크 판정·자동 처리 셋이 전부 `<ul><li>` 였다 — 종류와 건수가 같은 줄에
 * 이어 붙어, 어느 예외가 많은지 세로로 비교되지 않았다.
 *
 * 🔒 **분모를 지어내지 않는다.** 서버가 센 `completedTasks` 와 우리가 받은 `tasks` 가
 *    어긋나면(필터·페이지네이션) 비율은 거짓이 된다. 그때는 **비율을 그리지 않고**
 *    원래 숫자만 보여 준다 — 틀린 비율은 없는 비율보다 나쁘다.
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { ChecklistJudgmentBoard } from './ChecklistJudgmentBoard';
import { parseChecklistBoard, type ChecklistBoardView } from '@/lib/ops-deep';

// 판정 칸이 `ManualCheckJudge` 를 그리고, 그것이 `useRouter` 를 쓴다.
vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: () => {} }) }));

function task(overrides: Partial<ChecklistBoardView['tasks'][number]> = {}) {
  return {
    id: `t-${Math.abs(Number(overrides.id ?? 1))}`,
    title: '마감 청소',
    status: 'done',
    assigneeId: 'staff-1',
    overdue: false,
    assignmentOrigin: 'manual',
    assignmentBasis: null,
    ...overrides,
  } as ChecklistBoardView['tasks'][number];
}

const board: ChecklistBoardView = {
  businessDate: '2026-08-25',
  checks: [
    { id: 'c-1', manualId: '냉장고 온도', status: 'PASS', submittedBy: 'staff-1', availableJudgments: [], hasPhoto: true, judgmentNote: null },
    { id: 'c-2', manualId: '주방 바닥', status: 'INVALID', submittedBy: 'staff-2', availableJudgments: ['PASS', 'FAIL'], hasPhoto: true, judgmentNote: '바닥이 흐립니다' },
  ],
  tasks: [
    task({ id: '1' }),
    task({ id: '2', title: '재고 확인', status: 'open', overdue: true, assigneeId: null }),
    task({ id: '3', title: '발주', status: 'open' }),
    task({ id: '4', title: '입고 확인', status: 'done' }),
  ],
  exceptionKinds: ['staff_task_missing', 'attendance_late', 'staff_task_missing'],
  completedTasks: 2,
  onTimeAttendance: 5,
  autoAssignedTasks: 0,
};

describe('ChecklistJudgmentBoard — 이행률', () => {
  it('🔴 진행바가 실제 비율을 낸다 — 분모 없는 숫자는 좋은지 나쁜지 알 수 없다', () => {
    render(<ChecklistJudgmentBoard board={board} />);
    const bar = screen.getByRole('progressbar', { name: /업무 이행률/ });
    expect(bar.getAttribute('aria-valuenow')).toBe('50'); // 2 / 4
  });

  it('🔒 분모가 어긋나면 비율을 그리지 않는다 — 틀린 비율은 없는 비율보다 나쁘다', () => {
    render(<ChecklistJudgmentBoard board={{ ...board, completedTasks: 9 }} />);
    expect(screen.queryByRole('progressbar')).toBeNull();
    // 🔒 숫자 자체는 사라지지 않는다. 못 그리는 것은 **비율**이지 사실이 아니다.
    expect(screen.getByText('9')).toBeTruthy();
  });

  it('🔒 업무가 0건이면 비율이 없다 — 0/0 은 100% 도 0% 도 아니다', () => {
    render(<ChecklistJudgmentBoard board={{ ...board, tasks: [], completedTasks: 0 }} />);
    expect(screen.queryByRole('progressbar')).toBeNull();
  });

  it('🔴 요약이 지표 타일이 된다', () => {
    const { container } = render(<ChecklistJudgmentBoard board={board} />);
    expect(container.querySelectorAll('.stat').length).toBeGreaterThanOrEqual(3);
  });
});

describe('ChecklistJudgmentBoard — 세 목록이 표가 된다', () => {
  it('🔴 예외가 종류·건수 표다', () => {
    render(<ChecklistJudgmentBoard board={board} />);
    expect(screen.getByRole('columnheader', { name: '예외' })).toBeTruthy();
    expect(screen.getByRole('columnheader', { name: '건수' })).toBeTruthy();
    // 🔒 서버가 센 kind 를 화면이 묶어 센다 — 같은 종류 2건이 한 행에 `2건` 으로.
    const row = screen.getByRole('cell', { name: '기한 지난 업무' }).closest('tr');
    expect(row?.querySelectorAll('td')[1]?.textContent).toBe('2건');
  });

  it('🔴 체크 판정이 표다 — 재확인이 통과와 다른 색이다', () => {
    render(<ChecklistJudgmentBoard board={board} />);
    expect(screen.getByRole('columnheader', { name: '점검 항목' })).toBeTruthy();
    const invalid = screen.getByText('재확인');
    expect(invalid.className).toContain('state-badge--wait');
    expect(screen.getByText('통과').className).toContain('state-badge--done');
  });

  /**
   * 🔴 **파서가 만든 board 로 그린다 — 손으로 적은 픽스처가 아니라** (PLAN_56 후속).
   *
   * 위 검사는 `judgment: 'PASS'` 를 **손으로** 적어서 통과했다. 그런데 실제 파서는
   * 거기에 **한글 라벨**(`'통과'`)을 넣는다. 그래서 프로덕션에서는
   *
   * * `judgmentClass('통과')` 가 `'PASS'` 와 안 맞아 **모든 행이 대기 색**이고,
   * * `judgmentLabel('통과')` 가 다시 번역돼 **모든 행이 "확인 필요"** 이고,
   * * `check.judgment !== 'PASS'` 가 늘 참이라 **모든 행이 잠긴 것**으로 표시됐다.
   *
   * 셋 다 시연 화면에 그대로 나갔을 결함인데, 그 표가 **비어 있어서** 아무도 못 봤다
   * (`[[narrow-test-runs-hide-broken-doubles]]` — 대역이 실물과 다른 값을 만들면
   * 테스트는 실물보다 관대해진다).
   *
   * 🥇 그래서 이 검사는 **백엔드가 보내는 봉투에서 출발**한다. 대역을 고치는 것으로는
   *    같은 종류의 거짓 초록을 다시 만들 뿐이다.
   */
  it('🔴 백엔드 봉투에서 그린 판정이 색과 글자를 제대로 갖는다', () => {
    const parsed = parseChecklistBoard({
      data: {
        business_date: '2026-08-25',
        tasks: [],
        manual_checks: [
          { id: 'm-pass', manual_id: '냉장고 온도', status: 'PASS', submitted_by: 'staff-1' },
          { id: 'm-invalid', manual_id: '주방 바닥', status: 'INVALID', submitted_by: 'staff-2' },
          { id: 'm-fail', manual_id: '마감 사진', status: 'FAIL', submitted_by: 'staff-3' },
        ],
        owner_exceptions: [],
        normal_summary: { completed_tasks: 0, on_time_attendance: 0 },
      },
    });
    expect(parsed, '봉투를 파서가 거부했다 — 아래 단언이 공허하다').not.toBeNull();

    render(
      <ChecklistJudgmentBoard
        board={parsed!}
        assigneeNames={
          new Map([
            ['staff-1', '최민지'],
            ['staff-2', '이서연'],
            ['staff-3', '박준호'],
          ])
        }
      />
    );

    expect(screen.getByText('통과').className).toContain('state-badge--done');
    expect(screen.getByText('재확인').className).toContain('state-badge--wait');
    expect(screen.getByText('미이행').className).toContain('state-badge--error');
    // 🔒 이중 번역이 되살아나면 여기가 먼저 빨개진다. 판정 표 안에서 센다 —
    //    `확인 필요` 는 제출자 이름표에도 쓰이는 말이라, 화면 전체로 세면 두 뜻이 섞인다.
    const judgments = screen.getByRole('table', { name: '제출된 체크의 판정' });
    expect(within(judgments).queryByText('확인 필요')).toBeNull();
    // 🔒 통과한 것만 "열림"이다 — 셋이 전부 잠기면 판정이 화면에서 아무 일도 안 한다.
    expect(screen.getByText('냉장고 온도').closest('tr')?.getAttribute('data-unlocked')).toBe(
      'true',
    );
    expect(screen.getByText('주방 바닥').closest('tr')?.getAttribute('data-unlocked')).toBe(
      'false',
    );
  });

  it('🔴 제출한 사람이 UUID 가 아니라 이름이다', () => {
    const parsed = parseChecklistBoard({
      data: {
        business_date: '2026-08-25',
        tasks: [],
        manual_checks: [
          {
            id: 'm-1',
            manual_id: '오픈 냉장고 온도',
            status: 'PASS',
            submitted_by: '8f0a1b2c-3d4e-5f60-8a9b-0c1d2e3f4a5b',
          },
        ],
        owner_exceptions: [],
        normal_summary: { completed_tasks: 0, on_time_attendance: 0 },
      },
    });
    render(
      <ChecklistJudgmentBoard
        board={parsed!}
        assigneeNames={new Map([['8f0a1b2c-3d4e-5f60-8a9b-0c1d2e3f4a5b', '최민지']])}
      />,
    );
    const row = screen.getByText('오픈 냉장고 온도').closest('tr');
    expect(row?.textContent).toContain('최민지');
    // 🔒 UUID 가 한 조각이라도 남으면 빨개진다 — 뜻 없는 글자는 열을 죽인다.
    expect(row?.textContent).not.toMatch(/[0-9a-f]{8}-[0-9a-f]{4}/i);
  });

  it('🔴 기한이 지난 업무가 표다 — 담당 미지정이 눈에 띈다', () => {
    render(<ChecklistJudgmentBoard board={board} />);
    expect(screen.getByRole('columnheader', { name: '업무' })).toBeTruthy();
    // ⚠️ 칸 안에 `기한 초과` 보조줄이 함께 들어 있어 접근성 이름이 둘을 이어 붙인다.
    //    그것을 모르고 `name: '재고 확인'` 로 찾으면 "표를 안 만들었다" 처럼 보인다.
    const row = screen.getByText('재고 확인').closest('tr');
    expect(row?.getAttribute('data-unlocked')).toBe('false');
    expect(row?.textContent).toContain('미지정');
  });

  /**
   * 🔴 *"사진 판독"* 도 실물이 없다 — `manual_checks` 를 쓰는 production 코드가 0건이라
   *    판독할 사진 자체가 제품 경로로 들어오지 않는다(`receive_manual_photo` 호출자 0건).
   *    판정 어휘를 설명하는 것은 참이고, 판독이 일어난다고 말하는 것은 거짓이다.
   */
  it('🔴 사진 자동 판독이 없으므로 그것을 말하지 않는다', () => {
    const { container } = render(<ChecklistJudgmentBoard board={board} />);
    expect(container.textContent, '없는 자동 판독을 화면이 주장한다').not.toContain('사진 판독');
  });

  it('🔒 비면 표를 만들지 않고 이유를 말한다', () => {
    render(
      <ChecklistJudgmentBoard
        board={{ ...board, checks: [], exceptionKinds: [], tasks: [], completedTasks: 0 }}
      />,
    );
    expect(screen.queryByRole('table')).toBeNull();
    expect(screen.getByText('확인이 필요한 항목이 없습니다.')).toBeTruthy();
    expect(screen.getByText('제출된 체크가 없습니다.')).toBeTruthy();
  });

});

describe('🔴 기한 초과 표는 사람이 읽는 말로 쓴다 (PLAN_56 Phase 8)', () => {
  /*
    🔴 시연 캡처를 **눈으로 열어** 찾았다: `담당` 열에 UUID 원문이, `상태` 열에 영문
       `todo` 가 23줄씩 떠 있었다. 이 화면은 `ROUTES` 에 없어서 은어·가독성 검사를
       한 번도 받은 적이 없다(`[[register-gaps-as-sensors]]`).
    ⚠️ `taskStatusLabel` 은 **이미 있었다** — 이 소비자만 안 쓰고 있었다. 번역기가
       있다는 것과 모든 소비자가 그것을 쓴다는 것은 다른 사실이다.
  */
  const uuid = '00000000-0000-4000-8000-0000000000a1';
  const overdue: ChecklistBoardView = {
    ...board,
    tasks: [
      task({ id: '9', title: '오픈 체크리스트 제출', status: 'todo', overdue: true, assigneeId: uuid }),
      task({ id: '8', title: '폐기 로그 정리', status: 'todo', overdue: true, assigneeId: 'unknown-id' }),
      task({ id: '7', title: '냉장 온도 확인', status: 'todo', overdue: true, assigneeId: null }),
    ],
  };

  it('영문 상태 코드를 그대로 찍지 않는다', () => {
    render(<ChecklistJudgmentBoard board={overdue} />);
    expect(screen.queryByText('todo')).toBeNull();
    expect(screen.getAllByText('대기').length).toBe(3);
  });

  it('담당을 **이름**으로 쓰고, 모르면 id 로 되돌아가지 않는다', () => {
    render(
      <ChecklistJudgmentBoard
        assigneeNames={new Map([[uuid, '김도윤']])}
        board={overdue}
      />,
    );
    expect(screen.getByText('김도윤')).toBeTruthy();
    // 🔒 셋을 가른다 — 이름 · 이름 모름 · 담당 없음. 셋이 같은 글자면 구별이 사라진다.
    //
    // ⚠️ **표 안으로 좁혀 센다.** `제출` 열도 같은 세 갈래를 쓰게 되면서 `확인 필요` 가
    //    화면에 여럿 뜬다 — `getByText` 는 그때 *"여러 개 찾았다"* 로 죽고, 그 실패는
    //    이름표 결함처럼 보인다(원인이 증상을 안 닮는다).
    const autoTable = screen.getByRole('table', { name: '기한이 지난 업무' });
    expect(within(autoTable).getByText('확인 필요')).toBeTruthy();
    expect(within(autoTable).getByText('미지정')).toBeTruthy();
    expect(screen.queryByText(uuid)).toBeNull();
  });

  /**
   * 🔴 **화면이 없는 기능을 말하고 있었다** (PLAN_57 Phase 1 · 실측 2026-08-25).
   *
   * 이 구획은 `자동 처리된 것` 이라는 제목으로 `tasks.filter(t => t.overdue)` —
   * **그냥 기한 지난 업무** — 를 그렸다. 봉투에는 자동처리 신호가 아예 없다
   * (`tasks` 키 = `id·title·status·assignee_id·due_at·evidence_ref`).
   *
   * 🔒 하필 이 제품의 서사가 *"제안만 하고 실행하지 않는다"* 다. 근거 없이
   *    *"에이전트가 자동으로 처리했다"* 고 말하는 것은 그 서사와 정면으로 부딪힌다.
   *
   * ⇒ 신호가 생기기 전까지 **그 말을 하지 않는다**.
   *
   * 🔵 **PLAN_57 Phase 5 가 그 신호를 만들었다.** 그래서 이 단언은 사라지지 않고
   *    **조건부**가 됐다 — *"봉투에 자동배정 행이 없으면 이름표가 자동을 말하지 않는다"*.
   *    반대 방향은 바로 아래 `describe` 가 지킨다. 등재한 공백을 채울 때는 단언을 지우는
   *    것이 아니라 **양방향으로 만드는 것**이 맞다([[register-gaps-as-sensors]]).
   */
  it('🔴 자동배정된 행이 없으면 "자동 처리" 라고 말하지 않는다', () => {
    const { container } = render(<ChecklistJudgmentBoard board={overdue} />);

    expect(screen.getByRole('heading', { name: '기한이 지난 업무' })).toBeTruthy();
    /*
      ⚠️ **본문 전체를 정규식으로 훑지 않는다.** 처음엔 그렇게 썼는데, 새로 넣은
         *"자동으로 처리하지 않고 여기에 그대로 올립니다"* 라는 **부정문**이 그 정규식에
         걸렸다 — 문자열 센서는 긍정과 부정을 가르지 못한다([[grep-shaped-conclusions]]).
         그 부정문은 참이고 유용하므로 지울 이유가 없다.

      🥇 그래서 **자료에 이름을 붙이는 자리**만 검사한다 — 제목·캡션·열 이름. 거짓 주장은
         거기에 살았다(`자동 처리된 것` · `자동으로 처리된 항목` · `자동 처리된 업무`).
    */
    const labels = [
      ...container.querySelectorAll('h2, h3, caption, th'),
    ].map((node) => node.textContent ?? '');
    // 🥇 양성 대조 — 이름표를 하나도 못 골랐으면 아래 단언은 공허하다.
    expect(labels.length, '검사할 이름표를 못 골랐다').toBeGreaterThan(4);
    expect(
      labels.filter((text) => text.includes('자동')),
      '봉투에 자동배정 행이 없는데 이름표가 자동 처리를 주장한다',
    ).toEqual([]);
    expect(screen.getByRole('table', { name: '기한이 지난 업무' })).toBeTruthy();
  });

  it('🔒 이름표가 없어도 UUID 로 떨어지지 않는다', () => {
    render(<ChecklistJudgmentBoard board={overdue} />);
    expect(screen.queryByText(uuid)).toBeNull();
    expect(screen.queryByText('unknown-id')).toBeNull();
  });
});


/**
 * 🔴 **판정 칸** (PLAN_57 Phase 4).
 *
 * 이 표는 오랫동안 *"제출된 체크의 판정"* 을 **보여 주기만** 했다. 판정을 붙이는 경로가
 * production 에 없었으므로(`judge_manual_check_evidence` 호출자 0건), 화면이 적어 둔
 * `통과`·`재확인` 은 시연 시드가 심어 둔 값이었다([[readers-without-a-writer]]).
 */
describe('ChecklistJudgmentBoard — 사진 열람과 판정 사유 (P71-F016)', () => {
  it('판정할 수 있는 화면에서만 사진 보기 버튼이 선다', () => {
    const { unmount } = render(<ChecklistJudgmentBoard board={board} />);
    expect(screen.queryByRole('button', { name: /사진 보기/ })).toBeNull();
    unmount();

    render(<ChecklistJudgmentBoard board={board} judgeable />);
    expect(screen.getAllByRole('button', { name: /사진 보기/ })).toHaveLength(2);
  });

  it('사진이 없는 증빙은 열람 버튼 대신 없다고 말한다', () => {
    const noPhoto: ChecklistBoardView = {
      ...board,
      checks: [{ ...board.checks[0], hasPhoto: false }],
    };
    render(<ChecklistJudgmentBoard board={noPhoto} judgeable />);
    expect(screen.queryByRole('button', { name: /사진 보기/ })).toBeNull();
    expect(screen.getByText('사진이 없습니다.')).toBeTruthy();
  });

  it('가장 최근 판정 사유를 판정 배지 아래에 보인다', () => {
    render(<ChecklistJudgmentBoard board={board} />);
    expect(screen.getByText('사유: 바닥이 흐립니다')).toBeTruthy();
  });
});

describe('ChecklistJudgmentBoard — 판정 칸', () => {
  it('🔒 기본은 판정할 수 없다 — 넘기지 않은 화면에 버튼이 조용히 생기지 않는다', () => {
    render(<ChecklistJudgmentBoard board={board} />);
    expect(screen.queryByRole('columnheader', { name: '판정하기' })).toBeNull();
    const judgments = screen.getByRole('table', { name: '제출된 체크의 판정' });
    expect(within(judgments).queryByRole('button')).toBeNull();
  });

  it('🔒 판정할 수 있으면 열이 서고, **봉투가 허용한 것만** 버튼이 된다', () => {
    render(<ChecklistJudgmentBoard board={board} judgeable />);
    expect(screen.getByRole('columnheader', { name: '판정하기' })).toBeTruthy();

    // c-1 은 이미 `PASS` 라 갈 곳이 없다 — 버튼 0개.
    // 사진 열람 버튼(P71-F016)은 판정 버튼이 아니므로 판정 이름으로만 센다.
    const judgmentButtons = { name: /^(통과|재확인|미이행)$/ };
    const passed = screen.getByText('냉장고 온도').closest('tr')!;
    expect(within(passed).queryByRole('button', judgmentButtons)).toBeNull();

    // c-2 는 `INVALID` 라 `PASS`·`FAIL` 둘 — 화면이 세 번째를 지어내지 않는다.
    const invalid = screen.getByText('주방 바닥').closest('tr')!;
    expect(
      within(invalid).getAllByRole('button', judgmentButtons).map((node) => node.textContent),
    ).toEqual(['통과', '미이행']);
  });

  /**
   * 🥇 **파서가 백엔드가 보낸 것을 버리지 않는가** ([[parser-discards-what-backend-sends]]).
   *
   * 화면이 얇을 때 백엔드부터 의심하기 쉬운데, 이 레포는 DTO 가 상세를 통째로 버려
   * *"배정 27건"* 만 남긴 적이 있다. 그러니 봉투 → 파서 → 버튼까지 한 번에 걷는다.
   */
  it('🔴 봉투의 available_judgments 가 실제 버튼이 된다', () => {
    const parsed = parseChecklistBoard({
      data: {
        business_date: '2026-08-25',
        tasks: [],
        manual_checks: [
          {
            id: 'm-invalid',
            manual_id: '손 세정제 잔량',
            status: 'INVALID',
            submitted_by: 'staff-1',
            available_judgments: ['PASS', 'FAIL'],
          },
        ],
        owner_exceptions: [],
        normal_summary: { completed_tasks: 0, on_time_attendance: 0 },
      },
    });
    expect(parsed, '봉투를 파서가 거부했다 — 아래 단언이 공허하다').not.toBeNull();

    render(<ChecklistJudgmentBoard board={parsed!} judgeable />);
    const row = screen.getByText('손 세정제 잔량').closest('tr')!;
    expect(within(row).getAllByRole('button').map((node) => node.textContent)).toEqual([
      '통과',
      '미이행',
    ]);
  });

  it('🔒 봉투가 판정을 안 실어 보내면 버튼이 없다 — 모르면 못 하는 쪽이 안전하다', () => {
    const parsed = parseChecklistBoard({
      data: {
        business_date: '2026-08-25',
        tasks: [],
        manual_checks: [
          { id: 'm-1', manual_id: '홀 청소 상태', status: 'INVALID', submitted_by: 'staff-1' },
        ],
        owner_exceptions: [],
        normal_summary: { completed_tasks: 0, on_time_attendance: 0 },
      },
    });
    render(<ChecklistJudgmentBoard board={parsed!} judgeable />);
    const row = screen.getByText('홀 청소 상태').closest('tr')!;
    expect(within(row).queryByRole('button')).toBeNull();
  });

  it('🔴 누른 판정이 그 증빙의 경로로 나간다 — 행마다 다른 id 여야 한다', async () => {
    const calls: string[] = [];
    vi.stubGlobal('fetch', async (url: string) => {
      calls.push(url);
      return {
        ok: true,
        status: 200,
        json: async () => ({ status: 'judged', item: { id: 'j-1' } }),
      } as Response;
    });
    try {
      render(<ChecklistJudgmentBoard board={board} judgeable />);
      const invalid = screen.getByText('주방 바닥').closest('tr')!;
      fireEvent.click(within(invalid).getByRole('button', { name: '통과' }));
      await waitFor(() => expect(calls).toHaveLength(1));
      expect(calls[0]).toBe('/api/manual-checks/c-2/judge');
    } finally {
      vi.unstubAllGlobals();
    }
  });
});


/**
 * 🔵 **자동으로 배정된 업무** (PLAN_57 Phase 5).
 *
 * 위 `describe` 는 *"근거가 없으면 자동이라고 말하지 마라"* 를 지킨다. 여기는 그 **반대
 * 방향**이다 — 근거가 생겼는데도 화면이 그것을 말하지 않으면, 백엔드가 만든 사실이
 * 사용자에게 도달하지 않는다([[parser-discards-what-backend-sends]]).
 */
describe('ChecklistJudgmentBoard — 자동배정', () => {
  const autoBoard: ChecklistBoardView = {
    ...board,
    tasks: [
      task({ id: '1', title: '마감 냉장고 온도', status: 'todo', assigneeId: 'staff-9',
        assignmentOrigin: 'auto',
        assignmentBasis: 'shift:2026-08-25T04:00:00+00:00/2026-08-25T13:00:00+00:00' }),
      task({ id: '2', title: '직접 지시한 것', status: 'done' }),
    ],
    autoAssignedTasks: 1,
  };

  it('🔴 자동배정 행이 있으면 그 구획이 선다', () => {
    render(<ChecklistJudgmentBoard board={autoBoard} />);
    expect(screen.getByRole('heading', { name: '자동으로 배정된 업무' })).toBeTruthy();
    const table = screen.getByRole('table', { name: '자동으로 배정된 업무' });
    // 🔒 사람이 고른 업무가 이 표에 섞이면 화면 전체가 거짓말이 된다.
    expect(within(table).queryByText('직접 지시한 것')).toBeNull();
    expect(within(table).getByText('마감 냉장고 온도')).toBeTruthy();
  });

  it('🔒 "왜 이 사람인가" 를 서울 시간으로 말한다', () => {
    /*
      🔴 근거는 UTC 로 저장된다(`04:00Z`~`13:00Z`). 그대로 그리면 마감 근무가 **오전**으로
         보인다 — 그리고 그 오류는 화면상 완전히 정상으로 읽힌다
         ([[timezone-boundary-defects]]).
    */
    render(<ChecklistJudgmentBoard board={autoBoard} />);
    const table = screen.getByRole('table', { name: '자동으로 배정된 업무' });
    expect(within(table).getByText('근무 13:00–22:00')).toBeTruthy();
  });

  it('🔒 읽을 수 없는 근거를 원문 그대로 띄우지 않는다', () => {
    render(
      <ChecklistJudgmentBoard
        board={{
          ...autoBoard,
          tasks: [
            task({ id: '3', title: '모르는 근거', assignmentOrigin: 'auto',
              assignmentBasis: 'roster#7' }),
          ],
        }}
      />,
    );
    const table = screen.getByRole('table', { name: '자동으로 배정된 업무' });
    expect(within(table).queryByText('roster#7')).toBeNull();
    expect(within(table).getByText('근거 확인 필요')).toBeTruthy();
  });

  it('🔒 자동배정 행이 없으면 그 구획을 세우지 않는다 — 빈 표는 "0건" 처럼 읽힌다', () => {
    render(<ChecklistJudgmentBoard board={board} />);
    expect(screen.queryByRole('heading', { name: '자동으로 배정된 업무' })).toBeNull();
  });

  /**
   * 🥇 **백엔드 봉투에서 출발한다.** 손으로 적은 `assignmentOrigin` 은 파서를 건너뛴다 —
   *    파서가 그 칸을 버리면 화면은 영원히 빈 채로 모든 테스트를 통과한다.
   */
  it('🔴 봉투의 assignment_origin 이 실제로 이 표가 된다', () => {
    const parsed = parseChecklistBoard({
      data: {
        business_date: '2026-08-25',
        tasks: [
          {
            id: 'auto-1',
            title: '마감 점검',
            status: 'todo',
            assignee_id: 'staff-9',
            assignment_origin: 'auto',
            assignment_basis: 'shift:2026-08-25T04:00:00+00:00/2026-08-25T13:00:00+00:00',
          },
        ],
        manual_checks: [],
        owner_exceptions: [],
        normal_summary: {
          completed_tasks: 0,
          on_time_attendance: 0,
          auto_assigned_tasks: 1,
        },
      },
    });
    expect(parsed, '봉투를 파서가 거부했다 — 아래 단언이 공허하다').not.toBeNull();
    expect(parsed!.autoAssignedTasks).toBe(1);

    render(
      <ChecklistJudgmentBoard
        assigneeNames={new Map([['staff-9', '최민지']])}
        board={parsed!}
      />,
    );
    const table = screen.getByRole('table', { name: '자동으로 배정된 업무' });
    expect(within(table).getByText('최민지')).toBeTruthy();
    expect(within(table).getByText('근무 13:00–22:00')).toBeTruthy();
  });

  it('🔒 옛 봉투(자동배정 칸 없음)도 그린다 — 다만 그 구획은 서지 않는다', () => {
    /*
      ⚠️ 배포 순서 때문에 백엔드가 이 칸을 아직 안 보내는 순간이 있다. 그때 파서가 봉투를
         통째로 거부하면 **점검 현황이 전부 빈다** — 새 기능 하나 때문에 있던 화면이
         사라지는 것은 과한 대가다.
    */
    const parsed = parseChecklistBoard({
      data: {
        business_date: '2026-08-25',
        tasks: [{ id: 't-1', title: '마감 점검', status: 'todo', assignee_id: 'staff-9' }],
        manual_checks: [],
        owner_exceptions: [],
        normal_summary: { completed_tasks: 0, on_time_attendance: 0 },
      },
    });
    expect(parsed).not.toBeNull();
    expect(parsed!.autoAssignedTasks).toBe(0);
    render(<ChecklistJudgmentBoard board={parsed!} />);
    expect(screen.queryByRole('heading', { name: '자동으로 배정된 업무' })).toBeNull();
  });
});
