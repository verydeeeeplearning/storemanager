import { ScheduleApprovalRequest } from '@/components/ScheduleApprovalRequest';
import { BOUNDARY } from '@/lib/hint-glyph';
import { DataTable, Stat, StatGrid } from '@/components/ui/primitives';
import type { ScheduleBoardView, ScheduleDraftView } from '@/lib/ops-deep';
import {
  buildScheduleMatrix,
  dayLabel,
  hoursLabel,
  matrixTotals,
  seoulTime,
  shiftLabel,
  touchesNight,
  type MatrixCell,
  type ScheduleMatrix,
} from '@/lib/schedule-matrix';

/** 원화 합계. 🔒 `null` 은 0원이 아니라 **미상**이라 여기서 만들지 않는다. */
const KRW = new Intl.NumberFormat('ko-KR');

/**
 * 근무표 칸 하나. 🔒 **색만으로 말하지 않는다** — 색각 이상이면 야간·주의가 사라지고,
 *    흑백 인쇄에서도 사라진다. 표시는 글자로도 남긴다(`title` + 작은 배지).
 *
 * 🔴 **이름이 `HeatCell` 이었다** (리뷰 F-09). 공용 `@/components/ui/charts` 에 같은 이름의
 *    컴포넌트가 있고 그쪽은 `--st-*` 6톤을 쓴다 — 이 파일은 그것을 import 하지 않으므로
 *    **로컬 정의가 조용히 이겼다.** 같은 종류의 칸이 두 색 언어로 그려졌고, 이름이 같아서
 *    코드만 보고는 두 벌인 줄 알 수 없었다(`/settings/policy` 는 공용, 근무표는 이것).
 *
 * ⚠️ **합치지 않고 이름을 갈랐다.** 근무·야간·주의·휴무·공석은 상태 6톤과 뜻이 다르다 —
 *    `--st-*` 로 억지 매핑하면 휴무와 정상이 같은 색이 된다. 두 벌이라는 사실을 코드에서
 *    보이게 하는 쪽이 옳다(리뷰가 제시한 두 선택지 중 후자).
 */
function ShiftCell({ cell, warning }: { cell: MatrixCell; warning: boolean }) {
  if (cell.shifts.length === 0) {
    // 🔒 **휴무와 공석은 다른 사실이다.** 이 칸은 *그 사람이 안 나오는 날*이고,
    //    자리가 빈 것은 열 머리(`vacant`)가 말한다. 같은 회색으로 그리면 점주가
    //    "쉬는 날" 과 "채울 사람이 없는 날" 을 구별할 수 없다.
    return <span className="heat heat--off" title="휴무">·</span>;
  }
  return (
    <span className="sched-cell">
      {cell.shifts.map((shift) => {
        const night = touchesNight(shift);
        return (
          <span
            key={shift.id}
            className={`heat heat--work${night ? ' heat--night' : ''}${warning ? ' heat--warn' : ''}`}
            title={night ? '야간 근무 (22:00~06:00 포함)' : '근무'}
          >
            <span className="sched-shift">{shiftLabel(shift)}</span>
            {night && <small className="heat-tag">야간</small>}
            {shift.role && <small className="tbl-sub">{shift.role}</small>}
          </span>
        );
      })}
    </span>
  );
}

/**
 * 범례 — 색이 무엇을 뜻하는지 화면 안에서 말한다.
 *
 * 🔴 범례 없는 히트맵은 **읽는 법을 사람이 추측하게** 만든다. 추측이 갈리면 같은 표를
 *    보고 다른 결론을 낸다.
 *
 * ## 🔴 빈 견본은 옆 견본을 훔친다 (실측 2026-08-25 — 캡처를 **눈으로 보고** 찾았다)
 *
 * `휴무` 견본이 `&nbsp;` 였는데 `.heat--off` 는 배경도 테두리도 `transparent` 다. 표
 * 안에서는 그것이 옳다 — 쉬는 날은 조용해야 한다. 그런데 범례에서는 상자가 **통째로
 * 사라져서**, `flex` 간격 때문에 눈이 `휴무` 를 그 다음 견본(분홍 = 공석)과 짝지었다.
 * 곧 범례가 *"분홍은 휴무"* 라고 **틀린 말**을 하고 있었다 — 없는 것보다 나쁘다.
 *
 * 🥇 그래서 견본은 **셀이 실제로 그리는 것**을 그대로 보인다. `ShiftCell` 이 휴무 칸에
 *    `·` 를 찍으므로 여기서도 `·` 다. 색이 없는 표시는 글자로 남는다.
 * ⚠️ `toBeVisible()` 은 이것을 못 잡는다 — 요소도 있고 크기도 있다
 *    (`[[existence-check-is-not-correctness]]`: 클래스가 실재해도 그 배경에서 읽히는가).
 *    `09-ops-hub-and-schedule` 의 범례 검사가 계산된 스타일로 잰다.
 */
function HeatLegend() {
  return (
    <ul className="heat-legend" aria-label="근무표 표시 설명">
      <li><span className="heat heat--work" aria-hidden>&nbsp;</span> 근무</li>
      <li><span className="heat heat--night" aria-hidden>&nbsp;</span> 야간(22:00~06:00)</li>
      <li><span className="heat heat--warn" aria-hidden>&nbsp;</span> 연속근무 7일 이상</li>
      <li><span className="heat heat--off" aria-hidden>·</span> 휴무</li>
      <li><span className="heat heat--vacant" aria-hidden>&nbsp;</span> 공석 있는 날</li>
    </ul>
  );
}

/**
 * 직원 × 날짜 근무표 (PLAN_55 Phase C4).
 *
 * 🔒 **열은 근무가 있는 날만** 만든다. 주 7칸을 고정하면 배정이 화·수뿐인 주에도 빈 칸
 *    다섯이 생기고, 좁은 화면에서 그 다섯이 실제 근무를 밀어낸다.
 * 🔒 표는 **자기 안에서** 가로로 스크롤한다(`.tbl-wrap`). PoS 에서 페이지가 가로로
 *    밀리는 것은 결함이다(`_설계브리프` §3.1).
 */
function ScheduleMatrixTable({ matrix }: { matrix: ScheduleMatrix }) {
  // 🔒 머리만 있는 표를 만들지 않는다 — 빈 표는 "자료 없음"이 아니라 "고장"으로 읽힌다.
  if (matrix.dates.length === 0) {
    return <p className="reg-hint">이 초안에는 아직 배정된 근무가 없습니다.</p>;
  }

  return (
    <>
      <DataTable
        caption="직원별 근무표"
        columns={[
          { key: 'who', header: '직원', width: '148px' },
          ...matrix.dates.map((date) => ({
            key: `d:${date}`,
            // 🔒 날짜만 두면 무슨 요일인지 세어야 한다. 근무표를 읽는 사람은 요일로 읽는다.
            //    공석이 있는 날은 머리에서 말한다 — 그 사실은 사람이 아니라 **날**의 것이다.
            header:
              matrix.coverage[date] === 'vacant'
                ? `${date.slice(5)} ${dayLabel(date)} · 공석`
                : `${date.slice(5)} ${dayLabel(date)}`,
            align: 'center' as const,
            width: '116px',
          })),
          { key: 'sum', header: '주간', align: 'right', numeric: true, width: '108px' },
        ]}
        rows={matrix.rows.map((row) => ({
          id: row.staffId,
          cells: {
            // 🔴 예전에는 여기가 `staffId` 였다 — 점주는 `a7f3…` 를 보고 누구인지 모른다.
            //    이름이 없으면 id 로 떨어지되, **없다는 사실을 감추지 않는다.**
            who: (
              <span className="sched-who">
                <b>{row.staffName ?? row.staffId}</b>
                {/* 🔒 연소자는 야간·연장이 제한된다(제69·70조). 백엔드가 위반을
                    계산해 주지만, 점주는 **짜기 전에** 알아야 안 짠다. */}
                {row.isMinor === true && <small className="heat-tag">연소자</small>}
                {row.consecutiveWarning && (
                  <small className="heat-tag heat-tag--warn">
                    연속 {row.consecutiveDays}일
                  </small>
                )}
              </span>
            ),
            ...Object.fromEntries(
              row.cells.map((cell) => [
                `d:${cell.date}`,
                <ShiftCell key={cell.date} cell={cell} warning={row.consecutiveWarning} />,
              ]),
            ),
            sum: hoursLabel(row.workedMinutes),
          },
        }))}
      />
      <HeatLegend />
    </>
  );
}

/**
 * 예상 인건비 한 칸 (PLAN_56 Phase 7 · D4a).
 *
 * 🔴 **`null` 을 0원으로 그리지 않는다.** 시급을 한 명도 못 구한 것과 인건비가 0원인
 *    것은 정반대의 사실인데, 0원으로 그리면 점주는 없는 안심을 얻고 그 숫자를 믿고
 *    근무표를 확정한다.
 * 🔒 일부만 빠졌을 때도 **빠진 사람 수를 말한다** — 합계만 보이면 그것이 전부인 줄 안다.
 */
function LaborCostStat({ draft }: { draft: ScheduleDraftView }) {
  const missing = draft.laborCostMissingStaffCount;
  if (draft.estimatedLaborCostKrw === null) {
    return (
      <Stat
        label="예상 인건비"
        value="시급 미입력"
        detail={missing > 0 ? `${missing}명의 시급이 없습니다` : '직원 시급을 먼저 적어 주세요'}
        tone="urgent"
      />
    );
  }
  return (
    <Stat
      label="예상 인건비"
      value={`${KRW.format(draft.estimatedLaborCostKrw)}원`}
      detail={missing > 0 ? `${missing}명 제외 — 실제는 더 큽니다` : '배정 시간 × 직원 시급'}
      tone={missing > 0 ? 'urgent' : 'default'}
    />
  );
}

/**
 * 근무표 확정 — 승인 경계 (PLAN_49 M4 · 데모 `W-SCHED` · `41` §3 F03).
 *
 * 🔒 **확정 버튼을 여기서 만들지 않는다.** 확정·공유는 승인 경계(L3)이고 단회성 nonce 와
 *    Outbox 발송을 지난다(`POST /v1/schedules/drafts/{id}/approval-request` → 승인 결정).
 *    그 경로가 아직 웹에 배선되지 않았는데 버튼만 두면, 눌리는 순간 무슨 일이 일어나는지
 *    화면이 약속할 수 없다. 지금 정직하게 말할 수 있는 것은 **확정이 가능한 상태인지와
 *    막고 있는 이유**이고, 그것이 이 화면의 실제 가치다.
 *
 * 🔒 **시스템이 위반을 자동으로 고치지 않는다**(데모 states). 위반 목록은 점주가 무엇을
 *    바꿔야 하는지 알 수 있게 건별로 보여준다 — "위반 2건"만 띄우면 고칠 수가 없다.
 */

function DraftCard({ draft }: { draft: ScheduleDraftView }) {
  // ⚠️ 캐스트를 쓰지 않는다 — `UncoveredSlot` 이 `MatrixVacancy` 를 **구조적으로**
  //    만족한다. 캐스트로 눌러 두면 나중에 모양이 갈려도 컴파일러가 조용해진다.
  const matrix = buildScheduleMatrix(draft.assignments, draft.uncovered);
  const totals = matrixTotals(matrix);
  const violations = draft.blockers.filter((item) => item.kind === 'hard_violation').length;

  return (
    <article className="sched-draft" aria-labelledby={`draft-${draft.id}`}>
      <header>
        <h3 id={`draft-${draft.id}`}>초안 v{draft.version}</h3>
        <span
          className={`state-badge state-badge--${draft.confirmable ? 'done' : 'wait'}`}
        >
          {draft.confirmable ? '확정 가능' : '확정 불가'}
        </span>
      </header>

      {/*
        🔴 **예전에는 이 자리가 "배정 27건 · 미충족 1건" 한 줄이었다.** 점주가 근무표를
           확정하기 전에 답을 원하는 질문 — *누가 몇 명인가 · 법에 걸리나 · 총 몇 시간인가 ·
           얼마인가* — 에 아무것도 답하지 않는 줄이다.
        🔒 숫자는 전부 **같은 매트릭스**에서 파생한다. 두 번째 출처를 만들면 표와 KPI 가
           서로 다른 말을 하게 되고, 그 불일치는 어느 쪽도 빨갛게 만들지 않는다.
      */}
      <StatGrid>
        <Stat label="배정 인원" value={`${totals.staffCount}명`} detail={`${draft.assignmentCount}건`} />
        <Stat
          label="법정 제약"
          value={violations === 0 ? '통과' : `${violations}건 위반`}
          tone={violations === 0 ? 'up' : 'urgent'}
          detail={
            totals.consecutiveWarningCount > 0
              ? `연속근무 주의 ${totals.consecutiveWarningCount}명`
              : undefined
          }
        />
        <Stat
          label="주간 총 시간"
          value={hoursLabel(totals.totalMinutes) ?? '0시간'}
          detail={totals.nightShiftCount > 0 ? `야간 ${totals.nightShiftCount}건` : undefined}
        />
        <Stat
          label="공석"
          value={draft.uncovered.length === 0 ? '없음' : `${draft.uncovered.length}자리`}
          tone={draft.uncovered.length === 0 ? 'up' : 'urgent'}
          detail={totals.vacantDayCount > 0 ? `${totals.vacantDayCount}일에 걸쳐` : undefined}
        />
        <LaborCostStat draft={draft} />
      </StatGrid>

      {/*
        🔴 **이 매트릭스가 근무표다** (PLAN_55 Phase C4). 백엔드는 배정을 온전히 보내고
           있었는데(`staff_id`·`start_at`·`end_at`·`role`) 파서가 개수만 남기고 버려서,
           이 화면이 점주에게 말할 수 있는 것이 *"배정 27건"* 뿐이었다 — 누가 언제
           일하는지가 이 화면의 전부인데.
        🔒 날짜 칸은 **서울 기준**으로 접는다. UTC 로 자르면 KST 00~09시 근무가 전날
           칸으로 들어가고, 낮에 확인하면 영원히 정상으로 보인다.
      */}
      <ScheduleMatrixTable matrix={matrix} />

      {draft.blockers.length > 0 && (
        <div className="sched-blockers">
          <h4>확정을 막고 있는 것</h4>
          <DataTable
            caption="확정을 막고 있는 것"
            columns={[
              { key: 'what', header: '막는 것', width: '220px' },
              { key: 'detail', header: '상세' },
            ]}
            rows={draft.blockers.map((blocker, index) => ({
              id: `${blocker.kind}-${index}`,
              locked: true,
              cells: { what: <b>{blocker.label}</b>, detail: blocker.detail },
            }))}
          />
          {/* 🔒 자동 수정 기대를 만들지 않는다. */}
          <p className="reg-hint">시스템이 대신 고치지 않습니다 — 초안을 수정해야 합니다.</p>
        </div>
      )}

      {draft.uncovered.length > 0 && (
        <div className="sched-gaps">
          <h4>공석</h4>
          <DataTable
            caption="채워지지 않은 자리"
            columns={[
              { key: 'when', header: '시간대' },
              { key: 'role', header: '역할', width: '140px' },
              { key: 'short', header: '부족', align: 'right', numeric: true, width: '96px' },
            ]}
            rows={draft.uncovered.map((slot) => ({
              id: `${slot.startAt}-${slot.endAt}-${slot.role ?? ''}`,
              locked: true,
              cells: {
                when: `${seoulTime(slot.startAt) ?? slot.startAt}–${seoulTime(slot.endAt) ?? slot.endAt}`,
                role: slot.role,
                short: `${slot.shortfall}명`,
              },
            }))}
          />
          <p className="reg-hint">
            공석이 남은 채로 확정하면 그대로 공유됩니다 — 채워지지 않습니다.
          </p>
        </div>
      )}

      {/* 🔒 **확정 가능일 때만** 요청 버튼을 준다. 상류가 `approval_ready=false` 를
          거절하는데 그 거절은 화면에 "보내지 못했습니다" 로만 보인다 — 이미 이유를
          알고 있으므로(바로 위 차단 목록) 버튼을 주지 않는 것이 맞다. */}
      {draft.confirmable ? <ScheduleApprovalRequest draftId={draft.id} /> : null}
    </article>
  );
}

export function ScheduleApprovalBoard({ board }: { board: ScheduleBoardView }) {
  return (
    <div className="sched-board">
      <p className="ops-boundary">
        {BOUNDARY} 근무표 확정과 직원 공유는 점주 승인 없이 일어나지 않습니다. 승인 뒤에만
        발송되며, 이 화면에서 직접 발송하지 않습니다.
      </p>

      <StatGrid>
        <Stat label="계획 주기" value={board.cycleCount} />
        <Stat label="검토할 초안" value={board.drafts.length} />
        <Stat label="확정된 시프트" value={board.confirmedShiftCount} />
      </StatGrid>

      {board.drafts.length === 0 ? (
        <p className="reg-hint">검토할 초안이 없습니다.</p>
      ) : (
        board.drafts.map((draft) => <DraftCard key={draft.id} draft={draft} />)
      )}

      <p className="reg-hint">
        확정 승인 요청은 검토함으로 올라갑니다. 이 화면은 확정하지도, 직원에게
        공유하지도 않습니다.
      </p>
    </div>
  );
}
