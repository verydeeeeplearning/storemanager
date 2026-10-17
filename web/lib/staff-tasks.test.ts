import { describe, expect, it } from 'vitest';

import { seoulDate } from '@/lib/business-date';
import { ROLE_LABEL } from '@/lib/role-label';
import {
  AUTO_ASSIGN_DUE_TIMES,
  AUTO_ASSIGN_REFUSAL_COPY,
  autoAssignRefusalCopy,
  completionNote,
  staffTaskAutoAssignBody,
  memberLabel,
  nextStatus,
  parseAssignableMembers,
  parseTaskList,
  staffTaskBody,
  remainingTaskLabel,
  TASK_STATUS_LABEL,
  taskStatusLabel,
} from '@/lib/staff-tasks';

/**
 * 업무 지시 (PLAN_54 C5 Phase 6).
 *
 * 🔴 상류 3라우트가 다 있었는데 웹 소비자가 0건이었다. 알림 설정에는 "업무 지시" 채널이
 *    이미 있어서 **켤 수는 있는데 배정할 자리가 없었다.**
 */

describe('업무 목록 파싱', () => {
  it('봉투에서 업무를 읽는다', () => {
    const parsed = parseTaskList({
      items: [
        {
          id: 't-1',
          title: '마감 청소',
          status: 'todo',
          assignee_id: 'staff-1',
          due_at: '2026-07-14T12:00:00Z',
        },
      ],
    });

    expect(parsed).toEqual([
      {
        id: 't-1',
        title: '마감 청소',
        status: 'todo',
        assigneeId: 'staff-1',
        dueAt: '2026-07-14T12:00:00Z',
      },
    ]);
  });

  it('🔒 못 읽은 것과 빈 목록을 구별한다', () => {
    // 실패를 `[]` 로 접으면 화면이 "지시한 업무가 없습니다" 라고 말한다 — 정반대 결론이다.
    expect(parseTaskList(null)).toBeNull();
    expect(parseTaskList({})).toBeNull();
    expect(parseTaskList({ items: [] })).toEqual([]);
  });

  it('그릴 수 없는 한 줄이 목록 전체를 삼키지 않는다', () => {
    const parsed = parseTaskList({
      items: [{ title: '이름 없는 업무' }, { id: 't-2', title: '재고 확인', status: 'done', assignee_id: 's' }],
    });

    expect(parsed).toHaveLength(1);
    expect(parsed?.[0].id).toBe('t-2');
    expect(parsed?.[0].dueAt).toBeNull();
  });
});

describe('업무 상태 어휘', () => {
  it('계약의 세 상태를 모두 번역한다', () => {
    expect(Object.keys(TASK_STATUS_LABEL).sort()).toEqual(['done', 'in_progress', 'todo']);
    expect(new Set(Object.values(TASK_STATUS_LABEL)).size).toBe(3);
  });

  it('모르는 값을 아무 데나 접지 않는다', () => {
    expect(taskStatusLabel('something_new')).toBe('something_new');
  });

  it('🔒 끝난 업무에는 다음 단계 버튼을 주지 않는다', () => {
    // 백엔드가 거부할 행동에 버튼을 달면 누른 사람이 100% 실패한다.
    expect(nextStatus('todo')).toBe('in_progress');
    expect(nextStatus('in_progress')).toBe('done');
    expect(nextStatus('done')).toBeNull();
    expect(nextStatus('something_new')).toBeNull();
  });

  it('🔒 "0건 남음" 과 "아직 지시가 없음" 을 같게 적지 않는다', () => {
    const task = (status: string) => ({
      id: status,
      title: 't',
      status,
      assigneeId: 'a',
      dueAt: null,
    });

    expect(remainingTaskLabel([])).toBe('지시한 업무 없음');
    expect(remainingTaskLabel([task('done'), task('done2')])).toBe('2건 중 1건 진행 중');
    expect(remainingTaskLabel([task('done')])).toBe('1건 모두 완료');
  });
});

describe('배정 대상', () => {
  it('봉투에서 사람을 읽는다', () => {
    const parsed = parseAssignableMembers({
      items: [
        { assignee_id: 'staff-1', name: '김직원', role: 'staff', is_self: false },
        { assignee_id: 'owner-1', name: null, role: 'owner', is_self: true },
      ],
    });

    expect(parsed).toEqual([
      { assigneeId: 'staff-1', name: '김직원', role: 'staff', isSelf: false },
      { assigneeId: 'owner-1', name: null, role: 'owner', isSelf: true },
    ]);
  });

  it('🔴 인증 id 를 화면에 그대로 쓰지 않는다', () => {
    // `assignee_id` 는 내부 주체 식별자다. 화면에 뜨면 사용자는 그것이 누구인지 알 수 없다.
    // 이름은 **초대 수락**이 만드는 `staff` 행에서 오므로 점주에게는 없다 — 역할로 부른다.
    const of = (over: Partial<Parameters<typeof memberLabel>[0]>) =>
      memberLabel({ assigneeId: 'auth|abc123', name: null, role: 'owner', isSelf: false, ...over });

    expect(of({ name: '김직원', role: 'staff' })).toBe('김직원');
    // 점주는 이름이 없다 — 자기 자신은 "나" 로 부른다.
    expect(of({ isSelf: true })).toBe('나');
    // 🔒 역할 표의 **문구**를 여기에 베끼지 않는다. 이 브랜치의 `owner` 는 'ADMIN · 본사'
    //    이고 main 은 '점주' 라, 문자열을 박으면 브랜치가 바뀔 때 이 테스트가 화면과
    //    무관하게 빨개진다. 고정할 것은 **그 표로 떨어진다**는 동작이다.
    expect(of({})).toBe(ROLE_LABEL.owner);
    expect(of({})).not.toContain('auth|');
  });

  it('모르는 역할이면 그 값이라도 보인다 — 빈 칸을 남기지 않는다', () => {
    expect(memberLabel({ assigneeId: 'x', name: null, role: 'future_role', isSelf: false })).toBe(
      'future_role',
    );
  });

  it('읽을 수 없으면 null 이다 — 선택지를 지어내지 않는다', () => {
    expect(parseAssignableMembers(null)).toBeNull();
    expect(parseAssignableMembers({ items: [{ name: '이름만' }] })).toEqual([]);
  });
});

describe('staffTaskBody', () => {
  const base = { storeId: 'store-1', assigneeId: 'actor-1', title: '마감 청소' };

  it('🔴 마감 시각을 반드시 싣는다 — 없으면 직원 화면에 영원히 안 뜬다', () => {
    // 상류는 `(due_at AT TIME ZONE 'Asia/Seoul')::date = 오늘` 로 거른다
    // (`operations.py` `get_daily_operation_status`). `due_at` 이 NULL 이면 그 비교가
    // NULL 이라 **한 번도 참이 되지 않는다** — 점주 목록과 DB 에는 멀쩡히 보이므로
    // 결함이 직원 화면에서만 드러난다(2026-08-24 리허설에서 그렇게 드러났다).
    const body = staffTaskBody({ ...base, dueDate: '2026-08-24' });
    expect(body).not.toBeNull();
    expect(body?.dueAt, 'dueAt 이 payload 에 없다').toBeTruthy();
  });

  it('마감은 그 날짜의 **서울 하루 안**에 떨어진다', () => {
    const body = staffTaskBody({ ...base, dueDate: '2026-08-24' });
    expect(seoulDate(new Date(body!.dueAt))).toBe('2026-08-24');
  });

  it('🔒 서울 자정 직전이라도 날짜가 밀리지 않는다', () => {
    // UTC 로 적으면 KST 09:00 이전 구간이 전날로 박힌다 — 이 레포가 여러 번 겪은 결함이다.
    const body = staffTaskBody({ ...base, dueDate: '2026-01-01' });
    expect(seoulDate(new Date(body!.dueAt))).toBe('2026-01-01');
  });

  it('빈 값이면 만들지 않는다 — 절반짜리 지시를 보내지 않는다', () => {
    expect(staffTaskBody({ ...base, title: '   ', dueDate: '2026-08-24' })).toBeNull();
    expect(staffTaskBody({ ...base, assigneeId: '', dueDate: '2026-08-24' })).toBeNull();
    expect(staffTaskBody({ ...base, dueDate: '' })).toBeNull();
    expect(staffTaskBody({ ...base, dueDate: '2026-13-99' })).toBeNull();
  });

  it('제목의 앞뒤 공백은 떼고 보낸다', () => {
    expect(staffTaskBody({ ...base, title: '  마감 청소  ', dueDate: '2026-08-24' })?.title).toBe(
      '마감 청소',
    );
  });
});

/**
 * 🔵 **자동배정 payload** (PLAN_57 Phase 5).
 *
 * 🔴 `staffTaskBody` 와 **다른 시각 규칙**을 쓴다. 직접 지시는 *"그날까지"*(23:59)면
 *    충분하지만, 자동배정은 *"그 시각에 근무 중인 사람"* 을 고르므로 23:59 로 잡으면
 *    **언제나 근무자 없음으로 거절**한다 — 기능이 있는데 한 번도 성공하지 못하는 모양이다.
 */
describe('자동배정 payload', () => {
  const base = { storeId: 's1', title: '마감 점검', dueDate: '2026-08-25', dueTime: '22:00' };

  it('🔒 담당자를 담지 않는다 — 담으면 "auto" 라는 기록이 거짓이 된다', () => {
    const body = staffTaskAutoAssignBody(base);
    expect(body).not.toBeNull();
    expect(Object.keys(body!).sort()).toEqual(['dueAt', 'storeId', 'title']);
  });

  it('🔒 마감 시각을 **서울 기준**으로 못박는다', () => {
    // 22:00 서울 = 13:00 UTC. 오프셋을 안 적으면 브라우저 시간대가 답을 바꾼다.
    expect(staffTaskAutoAssignBody(base)!.dueAt).toBe('2026-08-25T13:00:00.000Z');
  });

  it('🔒 우리가 제시하지 않은 시각은 거부한다', () => {
    // 자유 입력을 그대로 이어 붙이면 `T25:99:00+09:00` 같은 문자열이 만들어지고
    // 그 실패는 상류에서 난다 — 여기서 막는 편이 원인과 증상이 가깝다.
    expect(staffTaskAutoAssignBody({ ...base, dueTime: '25:99' })).toBeNull();
    expect(staffTaskAutoAssignBody({ ...base, dueTime: '' })).toBeNull();
  });

  it('제목·매장·날짜가 비면 보내지 않는다', () => {
    expect(staffTaskAutoAssignBody({ ...base, title: '  ' })).toBeNull();
    expect(staffTaskAutoAssignBody({ ...base, storeId: '' })).toBeNull();
    expect(staffTaskAutoAssignBody({ ...base, dueDate: '2026-8-25' })).toBeNull();
  });

  it('🥇 제시하는 시각이 실제로 선택지가 된다 — 목록이 비면 이 기능은 못 쓴다', () => {
    expect(AUTO_ASSIGN_DUE_TIMES.length).toBeGreaterThan(0);
    for (const time of AUTO_ASSIGN_DUE_TIMES) {
      expect(staffTaskAutoAssignBody({ ...base, dueTime: time })).not.toBeNull();
    }
  });
});

describe('자동배정 거절 문구', () => {
  it('🔒 세 이유가 서로 다른 말을 한다 — 점주가 할 행동이 다르다', () => {
    const said = Object.values(AUTO_ASSIGN_REFUSAL_COPY);
    expect(new Set(said).size).toBe(said.length);
  });

  it('모르는 이유를 지어내지 않는다', () => {
    expect(autoAssignRefusalCopy('policy_absent')).toContain('위임');
    expect(autoAssignRefusalCopy('no_candidate')).toContain('근무');
    // ⚠️ 상류가 새 이유를 만들면 여기로 떨어진다 — 조용히 통과가 아니라 **일반 안내**다.
    expect(autoAssignRefusalCopy('brand_new_reason')).toContain('직접');
    expect(autoAssignRefusalCopy(null)).toContain('직접');
  });
});

describe('P71-F022 완료 기록 문장', () => {
  it('완료자와 시각을 업무 행에서 읽는다', () => {
    const parsed = parseTaskList({
      items: [{
        id: 't-1', title: '마감 청소', status: 'done', assignee_id: 'staff-1',
        completed_by: 'staff-1', completed_at: '2026-10-10T05:05:00Z',
      }],
    });

    expect(parsed?.[0].completedBy).toBe('staff-1');
    expect(parsed?.[0].completedAt).toBe('2026-10-10T05:05:00Z');
  });

  it('담당자가 직접 표시한 것과 대신 표시한 것을 구별한다', () => {
    const at = '2026-10-10T05:05:00Z';
    expect(completionNote({ completedBy: 's1', completedAt: at, assigneeId: 's1' }))
      .toBe('담당자가 14:05에 완료 표시');
    expect(completionNote({ completedBy: 'owner', completedAt: at, assigneeId: 's1' }))
      .toBe('관리자가 14:05에 대신 완료 표시');
  });

  it('🔒 기록이 없는 완료에는 문장을 지어내지 않는다', () => {
    expect(completionNote({ completedBy: null, completedAt: null, assigneeId: 's1' })).toBeNull();
    expect(completionNote({ completedBy: 's1', completedAt: null, assigneeId: 's1' })).toBeNull();
  });
});
