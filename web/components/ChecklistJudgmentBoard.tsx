import { DataTable, ProgressBar, Stat, StatGrid } from '@/components/ui/primitives';
import { BOUNDARY } from '@/lib/hint-glyph';
import { judgmentLabel, type ChecklistBoardView } from '@/lib/ops-deep';
import { assignmentBasisLabel } from '@/lib/assignment-basis';
import { taskStatusLabel } from '@/lib/staff-tasks';

import { ManualCheckJudge } from './ManualCheckJudge';
import { ManualCheckPhoto } from './ManualCheckPhoto';

/**
 * 체크리스트 예외·판정 현황 (PLAN_49 M4 · 데모 `W-CHK` · `41` §3 F02 · PLAN_55 Phase C7).
 *
 * ## 🔴 왜 다시 손댔나 (실측 2026-08-25)
 *
 * 이 화면은 *"오늘 우리 매장이 얼마나 돌아갔나"* 를 보는 자리인데 **그 답인 이행률이
 * 없었다.** `완료한 업무 7` 이라는 숫자만 있고 분모가 없어서, 7 이 좋은 건지 나쁜 건지
 * 화면만 봐서는 알 수 없었다. 그리고 예외·판정·자동처리 셋이 전부 `<ul><li>` 라
 * 종류와 건수가 한 줄에 이어 붙어 세로로 비교되지 않았다.
 *
 * 🔒 **자동 처리를 숨기지 않는다**(데모 states). 미완료 업무가 자동 배정되는 것은 L4
 *    자동화이고, 점주가 그 사실을 모른 채 결과만 보면 자기가 시킨 적 없는 배정을 자기
 *    결정으로 오해한다.
 *
 * 🔒 **판독이 모호한 항목을 통과로 접지 않는다.** `INVALID` 는 "판정할 수 없음"이지
 *    "괜찮음"이 아니다 — 재확인으로 올린다.
 *
 * 🔒 **여기서 직원에게 메시지를 보내지 않는다**(데모 states). 직원 외부 메시지는 승인
 *    경계다.
 */

const KIND_LABEL: Record<string, string> = {
  staff_task_missing: '기한 지난 업무',
  manual_check_incomplete: '확인이 필요한 체크',
  attendance_late: '지각 기록',
  attendance_early_leave: '조퇴 기록',
  attendance_record_missing: '출퇴근 기록 누락',
  attendance_confirmed_absence: '확인된 결근',
  attendance_sick_leave: '병가',
  attendance_unscheduled: '예정 외 근무 기록',
};

function kindLabel(kind: string): string {
  // 🔒 모르는 kind 를 버리지 않는다 — 버리면 예외 건수가 조용히 줄어든다.
  return KIND_LABEL[kind] ?? '확인 필요';
}

/** 🔒 판정 → 배지 색. 재확인(`INVALID`)이 통과와 같은 색이면 그 구별이 사라진다. */
function judgmentClass(judgment: string): string {
  if (judgment === 'PASS') return 'state-badge--done';
  if (judgment === 'FAIL') return 'state-badge--error';
  // `INVALID` 와 모르는 값은 **대기**다 — 사람이 다시 봐야 한다.
  return 'state-badge--wait';
}

/**
 * 담당 칸의 세 갈래 (PLAN_56 Phase 8).
 *
 * 🔒 `id` 로 되돌아가지 **않는다.** UUID 는 점주에게 아무 뜻이 없고, 뜻 없는 글자가
 *    23줄 이어지면 그 열은 읽히지 않는 채 자리만 차지한다.
 */
function assigneeLabel(id: string | null, names?: ReadonlyMap<string, string>): string {
  if (!id) return '미지정';
  return names?.get(id) ?? '확인 필요';
}

export function ChecklistJudgmentBoard({
  board,
  assigneeNames,
  judgeable = false,
}: {
  board: ChecklistBoardView;
  /**
   * id → 이름. 🔴 없으면 이 화면이 **UUID 를 그대로 찍는다**(실측 2026-08-25:
   * `담당` 열에 같은 UUID 가 23줄). 근무표에서 이미 고친 결함인데 여기는 그 밖이었다.
   * 🔒 못 얻었을 때 **id 로 되돌아가지 않는다** — 이름을 모르는 것과 담당이 없는 것은
   *    다른 사실이고, 둘 중 어느 쪽도 UUID 로 말할 일이 아니다.
   */
  assigneeNames?: ReadonlyMap<string, string>;
  /**
   * 이 사람이 판정할 수 있는가 — 역할이 정한다(PLAN_57 Phase 4).
   *
   * 🔒 기본은 **못 한다**다. 넘기지 않은 화면에 버튼이 조용히 생기지 않는다
   *    ([[hard-fail-default-needs-a-supplier]]).
   */
  judgeable?: boolean;
}) {
  const counted = new Map<string, number>();
  for (const kind of board.exceptionKinds) {
    counted.set(kind, (counted.get(kind) ?? 0) + 1);
  }
  // 🔒 이름이 사실을 말하게 둔다 — 예전 이름(`autoAssigned`)이 화면 문구를 끌고 갔다.
  const overdueTasks = board.tasks.filter((task) => task.overdue);
  /*
    🔒 **여기서 세지 않고 거른다.** 건수는 서버가 센 `autoAssignedTasks` 를 쓴다 —
       서버가 거른 창과 화면이 받은 목록이 어긋나면 화면이 센 숫자는 조용히 거짓이 된다.
  */
  const autoTasks = board.tasks.filter((task) => task.assignmentOrigin === 'auto');

  /*
   * 🔒 **분모를 지어내지 않는다.** `completedTasks` 는 서버가 센 값이고 `tasks` 는 우리가
   *    받은 목록이다. 둘이 어긋나면(필터·페이지네이션·집계 시점 차이) 비율이 거짓이 된다.
   *    그때는 비율을 **아예 그리지 않고** 원래 숫자만 남긴다 — `ProgressBar` 가 110% 를
   *    100 으로 잘라 주기는 하지만, 잘린 100% 는 "다 했다"는 **틀린 사실**을 말한다.
   */
  const total = board.tasks.length;
  const rate =
    total > 0 && board.completedTasks <= total
      ? Math.round((board.completedTasks / total) * 100)
      : null;

  return (
    <div className="chk-board">
      <p className="ops-boundary">
        {BOUNDARY} 예외 판정과 면제는 점주가 승인해야 반영됩니다. 직원에게 나가는 메시지는 이
        화면에서 발송하지 않습니다.
      </p>

      <StatGrid>
        <Stat label="영업일" value={board.businessDate} />
        <Stat
          label="완료한 업무"
          value={board.completedTasks}
          detail={total > 0 ? `전체 ${total}건` : undefined}
        />
        <Stat label="정시 출퇴근" value={board.onTimeAttendance} />
      </StatGrid>

      {/* 🔴 **이 진행바가 이 화면의 답이다** (PLAN_55 Phase C7). 나머지는 그 답이 왜
          그런지를 설명하는 자료다. */}
      {rate !== null && (
        <div className="chk-rate">
          <div className="chk-rate-k">
            업무 이행률 <b>{rate}%</b>
          </div>
          <ProgressBar percent={rate} label="업무 이행률" />
        </div>
      )}

      <section aria-labelledby="chk-exceptions">
        <h2 className="section-title" id="chk-exceptions">확인이 필요한 것</h2>
        {counted.size === 0 ? (
          <p className="reg-hint">확인이 필요한 항목이 없습니다.</p>
        ) : (
          <DataTable
            caption="확인이 필요한 항목"
            columns={[
              { key: 'kind', header: '예외' },
              { key: 'count', header: '건수', align: 'right', numeric: true, width: '104px' },
            ]}
            rows={[...counted].map(([kind, count]) => ({
              id: kind,
              locked: true,
              cells: { kind: <b>{kindLabel(kind)}</b>, count: `${count}건` },
            }))}
          />
        )}
      </section>

      <section aria-labelledby="chk-judgments">
        <h2 className="section-title" id="chk-judgments">체크 판정</h2>
        {board.checks.length === 0 ? (
          <p className="reg-hint">제출된 체크가 없습니다.</p>
        ) : (
          <DataTable
            caption="제출된 체크의 판정"
            columns={[
              { key: 'what', header: '점검 항목' },
              { key: 'who', header: '제출', width: '160px' },
              { key: 'judgment', header: '판정', align: 'right', width: '124px' },
              // 🔒 **판정할 수 있을 때만** 열이 선다. 감사자·직원에게는 이 열이 없다 —
              //    누를 수 없는 버튼을 보여 주는 것보다 안 보여 주는 것이 정직하다.
              ...(judgeable
                ? [{ key: 'act', header: '판정하기', align: 'right', sticky: 'right' } as const]
                : []),
            ]}
            rows={board.checks.map((check) => ({
              id: check.id,
              // 🔒 통과가 아닌 것은 행도 "열림"으로 표시하지 않는다.
              locked: check.status !== 'PASS',
              cells: {
                what: (
                  <>
                    <b>{check.manualId ?? '항목 미상'}</b>
                    {/*
                      🔒 판정하기 전에 사진 원본을 볼 수 있어야 한다(P71-F016). 누를 때만 불러온다.
                      백엔드가 사진 열람을 판정 역할에만 열어 두므로(감사자 제외) 판정할 수 없는
                      화면에는 열람 버튼도 그리지 않는다. 눌러도 거부되는 버튼을 만들지 않는다.
                    */}
                    {judgeable ? (
                      <ManualCheckPhoto
                        checkId={check.id}
                        hasPhoto={check.hasPhoto}
                        label={check.manualId ?? '항목 미상'}
                      />
                    ) : null}
                  </>
                ),
                // 🔴 여기도 UUID 를 그대로 찍고 있었다 — `담당` 열과 같은 결함인데
                //    표가 비어 있어서 안 보였다(`[[existence-check-is-not-correctness]]`).
                who: assigneeLabel(check.submittedBy, assigneeNames),
                judgment: (
                  <>
                    <span className={`state-badge ${judgmentClass(check.status)}`}>
                      {judgmentLabel(check.status)}
                    </span>
                    {/* 직원에게 전달된 가장 최근 판정 사유. 점주가 무엇을 요청했는지 다시 볼 수 있다. */}
                    {check.judgmentNote ? (
                      <small className="tbl-sub">사유: {check.judgmentNote}</small>
                    ) : null}
                  </>
                ),
                ...(judgeable
                  ? {
                      act: (
                        <ManualCheckJudge
                          available={check.availableJudgments}
                          checkId={check.id}
                        />
                      ),
                    }
                  : {}),
              },
            }))}
          />
        )}
        {/*
          🔒 **판정 어휘를 설명한다 — 판독이 일어난다고 말하지 않는다.**
             예전 문구는 *"사진 판독이 모호한 항목은…"* 이었는데, `manual_checks` 를 쓰는
             production 코드가 **0건**이라(`receive_manual_photo` 호출자 0) 판독할 사진이
             제품 경로로 들어오지도 않는다. 어휘를 설명하는 것은 참이고, 판독이 일어난다고
             말하는 것은 거짓이다. `PLAN_57` Phase 3~4 가 제출·판정을 만들면 넓힌다.
        */}
        <p className="reg-hint">
          판정은 통과·재확인·미이행 세 갈래입니다. 모호한 것은 통과로 접지 않고 재확인으로
          남습니다.
        </p>
      </section>

      {/*
        🔴 **이 구획은 `자동 처리된 것` 이라는 제목을 달고 있었다** (PLAN_57 Phase 1).
           그런데 그리는 것은 `tasks.filter(t => t.overdue)` — **그냥 기한 지난 업무**다.
           봉투에 자동처리 신호가 **아예 없다**(`tasks` 키 여섯 개를 실측했다).

        🔒 하필 이 제품의 서사가 *"제안만 하고 실행하지 않는다"* 다. 근거 없이
           *"에이전트가 자동으로 처리했다"* 고 말하는 것은 그 서사와 정면으로 부딪히고,
           시연에서 그 문장을 설명하려는 순간 뒷받침할 것이 없다.

        ⇒ 신호가 생기기 전까지 **그 말을 하지 않는다.** `PLAN_57` Phase 5 가 위임 정책
           뒤에서 자동배정을 실제로 만들면 그때 제목을 되돌린다 — 테스트 두 개가
           그 되돌림을 강제한다(웹 유닛 · 데모 E2E).
      */}
      <section aria-labelledby="chk-auto">
        <h2 className="section-title" id="chk-auto">기한이 지난 업무</h2>
        {overdueTasks.length === 0 ? (
          <p className="reg-hint">기한이 지난 업무가 없습니다.</p>
        ) : (
          <DataTable
            caption="기한이 지난 업무"
            columns={[
              { key: 'title', header: '업무' },
              { key: 'who', header: '담당', width: '160px' },
              { key: 'status', header: '상태', align: 'right', width: '124px' },
            ]}
            rows={overdueTasks.map((task) => ({
              id: task.id,
              // 🔒 기한을 넘긴 것은 전부 확인 대상이다 — 행을 '열림'으로 표시하지 않는다.
              locked: true,
              cells: {
                title: (
                  <>
                    <b>{task.title}</b>
                    <small className="tbl-sub">기한 초과</small>
                  </>
                ),
                // ⚠️ 담당이 비어 있으면 `—` 가 아니라 **미지정**이라고 쓴다. 이 열의
                //    빈칸은 "자료 없음"이 아니라 "아무도 안 맡았다"는 사실이다.
                // 🔴 그런데 **비어 있지 않을 때 UUID 를 찍고 있었다.** 셋을 가른다:
                //    담당 없음(`미지정`) · 있는데 이름을 모름(`확인 필요`) · 이름.
                who: assigneeLabel(task.assigneeId, assigneeNames),
                status: (
                  <span className="state-badge state-badge--sys">
                    {/* 🔴 `todo` 가 그대로 떴다 — 번역기(`taskStatusLabel`)가 이미 있는데
                        이 소비자만 안 쓰고 있었다. 점주에게 영문 enum 을 보이지 않는다. */}
                    {taskStatusLabel(task.status)}
                  </span>
                ),
              },
            }))}
          />
        )}
        <p className="reg-hint">
          기한이 지난 업무는 자동으로 처리하지 않고 여기에 그대로 올립니다 — 무엇을 할지는
          점주가 정합니다.
        </p>
      </section>

      {/*
        🔵 **PLAN_57 Phase 5 — 이제 근거가 있다.**

        Phase 1 은 `자동 처리된 것` 이라는 제목을 지웠다. 봉투에 자동배정 표식이 없어서
        그 말이 근거 없는 주장이었기 때문이다. 이제 백엔드가 담당자를 고른 행을
        `assignment_origin='auto'` 로 적고 **왜 이 사람인지**까지 함께 싣는다.

        🔒 **행이 있을 때만 이 구획이 선다.** 빈 표로 세워 두면 *"자동배정이 도는데 오늘은
           0건"* 처럼 읽히는데, 실제로는 점주가 위임한 적이 없어서 애초에 돌지 않는 것이
           보통이다 — 두 상태가 같은 화면이면 다시 거짓말이 된다.
      */}
      {autoTasks.length > 0 ? (
        <section aria-labelledby="chk-auto-assigned">
          <h2 className="section-title" id="chk-auto-assigned">자동으로 배정된 업무</h2>
          <DataTable
            caption="자동으로 배정된 업무"
            columns={[
              { key: 'title', header: '업무' },
              { key: 'who', header: '담당', width: '160px' },
              { key: 'why', header: '고른 근거', align: 'right', width: '176px' },
            ]}
            rows={autoTasks.map((task) => ({
              id: task.id,
              locked: task.status !== 'done',
              cells: {
                title: (
                  <>
                    <b>{task.title}</b>
                    <small className="tbl-sub">{taskStatusLabel(task.status)}</small>
                  </>
                ),
                who: assigneeLabel(task.assigneeId, assigneeNames),
                /*
                  🔒 근거를 못 읽으면 **원문을 띄우지 않는다.** `shift:2026-…/…` 은 점주에게
                     아무 뜻이 없고, 뜻 없는 글자는 그 열을 죽인다. 대신 근거가 없다고
                     말한다 — 그것도 사실이고, 검증 가능한 사실이다.
                */
                why: assignmentBasisLabel(task.assignmentBasis) ?? '근거 확인 필요',
              },
            }))}
          />
          <p className="reg-hint">
            근무 중인 사람 중에서 시스템이 담당을 골랐습니다. 바꾸려면 업무 지시에서 다시
            지정해 주세요.
          </p>
        </section>
      ) : null}
    </div>
  );
}
