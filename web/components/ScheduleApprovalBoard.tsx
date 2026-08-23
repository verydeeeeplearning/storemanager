import { ScheduleApprovalRequest } from '@/components/ScheduleApprovalRequest';
import type { ScheduleBoardView, ScheduleDraftView } from '@/lib/ops-deep';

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

      <p className="sched-counts">
        배정 {draft.assignmentCount}건 · 미충족 {draft.uncovered.length}건
      </p>

      {draft.blockers.length > 0 && (
        <div className="sched-blockers">
          <h4>확정을 막고 있는 것</h4>
          <ul>
            {draft.blockers.map((blocker, index) => (
              <li key={`${blocker.kind}-${index}`} data-kind={blocker.kind}>
                <b>{blocker.label}</b>
                <span>{blocker.detail}</span>
              </li>
            ))}
          </ul>
          {/* 🔒 자동 수정 기대를 만들지 않는다. */}
          <p className="reg-hint">시스템이 대신 고치지 않습니다 — 초안을 수정해야 합니다.</p>
        </div>
      )}

      {draft.uncovered.length > 0 && (
        <div className="sched-gaps">
          <h4>공석</h4>
          <ul>
            {draft.uncovered.map((slot) => (
              <li key={`${slot.startAt}-${slot.endAt}-${slot.role ?? ''}`}>
                {slot.startAt} → {slot.endAt}
                {slot.role ? ` · ${slot.role}` : ''} · {slot.shortfall}명 부족
              </li>
            ))}
          </ul>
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
        🔒 근무표 확정과 직원 공유는 점주 승인 없이 일어나지 않습니다. 공유 발송은 Outbox 를
        지나며, 이 화면에서 직접 발송하지 않습니다.
      </p>

      <dl className="sched-summary">
        <div>
          <dt>계획 주기</dt>
          <dd>{board.cycleCount}</dd>
        </div>
        <div>
          <dt>검토할 초안</dt>
          <dd>{board.drafts.length}</dd>
        </div>
        <div>
          <dt>확정된 시프트</dt>
          <dd>{board.confirmedShiftCount}</dd>
        </div>
      </dl>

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
