'use client';

import { useEffect, useState } from 'react';

import {
  INCIDENT_TYPES,
  incidentDraftIssues,
  intakeBody,
  intakeOutcome,
  summaryOutcome,
  summaryRejectionCopy,
  type IncidentDraft,
} from '@/lib/incident-intake';
import { pickDefaultStore } from '@/lib/staff-store';

/**
 * `F4` 직원 사고 접수 (`PLAN_50` Phase 3 · `SPEC_화면_배선` §7.4).
 *
 * 🔴 **제출은 두 호출이고 순서가 계약이다** — 요약 저장 → 사고 접수. 요약이 실패하면
 *    사고를 내지 않는다. 백엔드가 참조의 **형식만** 보기 때문에, 화면이 이 순서를 지키지
 *    않으면 `redacted:` + 아무 문자열이 통과해 *"사고가 무엇인지 아무도 모르는"* 상태가
 *    다시 만들어진다.
 *
 * 🔒 **거부(422)에서 입력을 지우지 않는다.** 급한 사고를 적던 사람이 처음부터 다시 쓰게
 *    되면, 이 화면은 사고 대응을 **방해하는** 물건이 된다.
 */

type Phase =
  | { kind: 'idle' }
  | { kind: 'sending' }
  | { kind: 'blocked'; text: string }
  | { kind: 'done'; id: string | null; deduplicated: boolean };

const EMPTY: IncidentDraft = {
  incidentType: '',
  summary: '',
  currentDanger: null,
  majorOperationalImpact: false,
};

export function StaffIncidentIntake() {
  const [storeId, setStoreId] = useState<string | null>(null);
  const [storeReady, setStoreReady] = useState(false);
  const [draft, setDraft] = useState<IncidentDraft>(EMPTY);
  const [phase, setPhase] = useState<Phase>({ kind: 'idle' });

  useEffect(() => {
    const controller = new AbortController();
    fetch('/api/stores', { cache: 'no-store', signal: controller.signal })
      .then(async (response) => (response.ok ? response.json() : null))
      .then((payload) => {
        setStoreId(pickDefaultStore(payload));
        setStoreReady(true);
      })
      .catch(() => {
        if (!controller.signal.aborted) setStoreReady(true);
      });
    return () => controller.abort();
  }, []);

  const issues = incidentDraftIssues(draft);
  const canSubmit = Boolean(storeId) && issues.length === 0 && phase.kind !== 'sending';

  async function submit() {
    if (!storeId || !canSubmit) return;
    setPhase({ kind: 'sending' });

    // ── 1단계: 정제 요약 저장 ──────────────────────────────────────────────
    let summaryRef: string;
    try {
      const response = await fetch('/api/redacted-summaries', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          storeId,
          purpose: 'incident_summary',
          body: draft.summary.trim(),
          idempotencyKey: `incident-${crypto.randomUUID()}`,
        }),
      });
      const outcome = summaryOutcome(response.status, await response.json().catch(() => null));
      if (outcome.kind !== 'stored') {
        // 🔒 **여기서 멈춘다.** 사고를 내지 않는다 — 가리킬 것이 없는 참조를 만들지 않는다.
        setPhase({
          kind: 'blocked',
          text:
            outcome.kind === 'rejected'
              ? summaryRejectionCopy(outcome.reason)
              : outcome.kind === 'denied'
                ? '이 매장에 사고를 접수할 권한이 없습니다.'
                : outcome.kind === 'gated'
                  ? '사고 접수 기능이 아직 열리지 않았습니다. 점주에게 알려 주세요.'
                  : '내용을 저장하지 못했습니다. 잠시 후 다시 시도해 주세요.',
        });
        return; // 🔒 입력은 그대로 둔다.
      }
      summaryRef = outcome.ref;
    } catch {
      setPhase({ kind: 'blocked', text: '내용을 저장하지 못했습니다. 잠시 후 다시 시도해 주세요.' });
      return;
    }

    // ── 2단계: 사고 접수 ──────────────────────────────────────────────────
    try {
      const response = await fetch('/api/incidents', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(intakeBody(draft, { storeId, summaryRef, now: new Date() })),
      });
      const outcome = intakeOutcome(response.status, await response.json().catch(() => null));
      if (outcome.kind === 'filed') {
        setPhase({ kind: 'done', id: outcome.id, deduplicated: outcome.deduplicated });
        setDraft(EMPTY);
        return;
      }
      setPhase({
        kind: 'blocked',
        text:
          outcome.kind === 'denied'
            ? '이 매장에 사고를 접수할 권한이 없습니다.'
            : outcome.kind === 'gated'
              ? '사고 접수 기능이 아직 열리지 않았습니다. 점주에게 알려 주세요.'
              : outcome.kind === 'invalid'
                ? '접수 내용을 다시 확인해 주세요.'
                : '접수하지 못했습니다. 잠시 후 다시 시도해 주세요.',
      });
    } catch {
      setPhase({ kind: 'blocked', text: '접수하지 못했습니다. 잠시 후 다시 시도해 주세요.' });
    }
  }

  if (storeReady && !storeId) {
    return (
      <section className="staff-card">
        <h2 className="staff-card-title">사고 접수</h2>
        <p className="shell-warn">
          소속된 매장이 없어 접수할 수 없습니다. 급한 사고는 점주에게 직접 연락해 주세요.
        </p>
      </section>
    );
  }

  if (phase.kind === 'done') {
    return (
      <section className="staff-card">
        <h2 className="staff-card-title">접수했습니다</h2>
        <p className="reg-hint">
          {phase.deduplicated
            ? '같은 사고가 이미 접수되어 있어 하나로 묶었습니다. 신고가 사라진 것이 아닙니다.'
            : '점주와 매장 관리자에게 전달됐습니다.'}
        </p>
        {phase.id ? <p className="reg-hint">접수 번호 {phase.id}</p> : null}
        <div className="actions">
          <button className="button secondary" type="button" onClick={() => setPhase({ kind: 'idle' })}>
            추가로 접수하기
          </button>
        </div>
      </section>
    );
  }

  return (
    <section className="staff-card">
      <h2 className="staff-card-title">사고 접수</h2>
      {/* 🔒 급한 사고에서 앱을 먼저 켜게 만들지 않는다. 순서를 말해 준다. */}
      <p className="shell-warn">
        다치거나 위험한 상황이면 <b>먼저 안전을 확보하고 119·점주에게 연락</b>한 뒤 접수해 주세요.
      </p>

      <div className="support-form">
        <label htmlFor="incident-type">무슨 일인가요</label>
        <select
          id="incident-type"
          value={draft.incidentType}
          onChange={(event) => setDraft({ ...draft, incidentType: event.target.value })}
        >
          <option value="">고르기</option>
          {INCIDENT_TYPES.map((type) => (
            <option key={type.value} value={type.value}>
              {type.label} — {type.hint}
            </option>
          ))}
        </select>

        <label htmlFor="incident-summary">어떻게 된 일인지 적어 주세요</label>
        <textarea
          id="incident-summary"
          rows={5}
          value={draft.summary}
          onChange={(event) => setDraft({ ...draft, summary: event.target.value })}
          placeholder="예) 3번 냉장고에서 물이 새서 바닥에 고였습니다."
        />
        {/* 🔒 무엇을 쓰면 안 되는지 **미리** 말한다. 쓰고 나서 거부당하는 것보다 낫다. */}
        <p className="reg-hint">
          전화번호·주민등록번호·계좌번호 같은 개인정보는 적지 말아 주세요. 사람은 “홀 담당자”
          처럼 역할로 적어 주시면 됩니다.
        </p>

        <label className="support-consent">
          <input
            type="checkbox"
            checked={draft.currentDanger === true}
            onChange={(event) =>
              setDraft({ ...draft, currentDanger: event.target.checked ? true : false })
            }
          />
          <span>지금도 위험한 상황입니다 (사람이 다칠 수 있음)</span>
        </label>
        {/* 🔒 `null`(안 물어봄)과 `false`(아니라고 답함)를 구분한다 — 사고 분류에서
            "위험하지 않다" 와 "모른다" 는 전혀 다르다. */}
        {draft.currentDanger === null ? (
          <div className="actions">
            <button
              className="button secondary"
              type="button"
              onClick={() => setDraft({ ...draft, currentDanger: false })}
            >
              지금은 위험하지 않습니다
            </button>
          </div>
        ) : null}

        <label className="support-consent">
          <input
            type="checkbox"
            checked={draft.majorOperationalImpact}
            onChange={(event) =>
              setDraft({ ...draft, majorOperationalImpact: event.target.checked })
            }
          />
          <span>영업을 계속하기 어렵습니다</span>
        </label>

        {issues.length > 0 && (draft.incidentType || draft.summary) ? (
          <ul className="support-issues">
            {issues.map((issue) => (
              <li key={issue}>{issue}</li>
            ))}
          </ul>
        ) : null}

        <div className="actions">
          <button className="button" type="button" disabled={!canSubmit} onClick={() => void submit()}>
            {phase.kind === 'sending' ? '접수하는 중…' : '접수하기'}
          </button>
        </div>

        {phase.kind === 'blocked' ? (
          <p className="shell-warn" role="status">
            {phase.text}
          </p>
        ) : null}
      </div>
    </section>
  );
}
