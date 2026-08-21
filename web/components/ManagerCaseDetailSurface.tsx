'use client';


import { useRouter } from 'next/navigation';
import { type FormEvent, useMemo, useState } from 'react';

import {
  BASIS_LABEL,
  COMPLETION_LABEL,
  EXECUTION_LABEL,
  LIFECYCLE_LABEL,
  dropInternalText,
  label,
} from '@/lib/case-labels';
import { featureLabel } from '@/lib/entitlements';
import { caseScreenHref } from '@/lib/feature-screens';
import { goalLabel } from '@/lib/goal-labels';
import { refDisplay } from '@/lib/ref-display';
import { summaryIdOf } from '@/lib/redacted-summary';
import { RedactedSummaryPanel } from '@/components/RedactedSummaryPanel';
import type { ManagerCaseBundle } from '@/lib/manager-types';

type Props = { bundle: ManagerCaseBundle };
type SupportedCommand =
  | 'acknowledge'
  | 'assign'
  | 'reopen'
  | 'manual-result'
  | 'revise-plan'
  | 'resume-monitoring'
  | 'stop'
  | 'takeover';

const commandLabel: Record<SupportedCommand, string> = {
  acknowledge: '내가 확인함',
  assign: '담당자 지정',
  reopen: '다시 열기',
  'manual-result': '처리 결과 직접 입력',
  'revise-plan': '계획 수정',
  'resume-monitoring': '다시 지켜보기',
  stop: '중지',
  takeover: '내가 처리하기',
};

const supportedCommands = Object.keys(commandLabel) as SupportedCommand[];

function displayTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) return '시각 확인 불가';
  return new Intl.DateTimeFormat('ko-KR', {
    timeZone: 'Asia/Seoul',
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date);
}

function valueText(value: unknown): string {
  if (value === null || value === undefined) return '없음';
  if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') {
    return String(value);
  }
  return JSON.stringify(value);
}

function parseRefs(value: string): string[] {
  return [...new Set(value.split('\n').map((item) => item.trim()).filter(Boolean))];
}

/** 감사 이벤트 종류 → 사람 말. 매핑에 없으면 원문이 그대로 나온다. */
const EVENT_LABEL: Record<string, string> = {
  'case.opened': '사안 등록',
  'case.lifecycle_transitioned': '상태 변경',
  'case.plan_revised': '계획 수정',
  'case.assigned': '담당자 지정',
  'case.acknowledged': '확인함',
  'case.taken_over': '사람이 이어받음',
  'case.stopped': '진행 중지',
  'case.resolved': '종결',
  'case.reopened': '다시 열림',
};

/** 누가 한 일인가. `redaction_profile` 은 화면에서 뺐다 — 사용자에게 의미가 없다. */
const ACTOR_LABEL: Record<string, string> = {
  platform_service_account: '시스템',
  user: '사람',
  agent: '에이전트',
};

/** 기록 항목의 키 → 사람 말. 매핑에 없으면 원문을 그대로 둔다(새 키가 조용히 숨지 않게). */
const FACT_KEY_LABEL: Record<string, string> = {
  ref: '참조',
  step: '단계',
  at: '시각',
  by: '작성자',
  note: '메모',
  source: '출처',
  kind: '종류',
};

/** 항목이 전부 `{ ref: … }` 하나뿐인가 — 그러면 표가 아니라 목록이 맞다. */
function isRefOnly(items: Record<string, unknown>[]): boolean {
  return (
    items.length > 0 &&
    items.every((item) => Object.keys(item).length === 1 && typeof item.ref === 'string')
  );
}

/**
 * 🔴 **빈 카드를 만들지 않는다** (2026-08-21). 종전에는 항목이 0개여도 카드를 그리고
 *    안에 `기록된 항목이 없습니다.` 를 넣었다. 그래서 케이스 상세에 **속 빈 상자 여러
 *    개가 나란히** 서서 제품이 비어 보였다.
 *
 * 🔒 **그렇다고 없는 것을 감추지도 않는다.** 무엇이 아직 안 채워졌는지는 부모가
 *    `MissingSections` 로 **한 줄에 모아** 말한다 — 상자 N개가 아니라 문장 하나로.
 *
 * 🔴 그리고 `{ ref: … }` 하나뿐인 항목을 `dt`/`dd` 표로 그려서 화면에 **`1. ref`** 가
 *    떴다. 키가 하나면 그건 표가 아니라 목록이다.
 */
function FactRows({ title, items }: { title: string; items: Record<string, unknown>[] }) {
  if (items.length === 0) return null;
  return (
    <section className="case-card" aria-label={title}>
      <h2>{title}</h2>
      {isRefOnly(items) ? (
        // 🔒 ref 문자열은 **일부러 남긴다** — 추적 가능하다는 증거다(시연 시나리오 S2).
        //    다만 통째로 두면 `evidence:cheongsolro9-demo:…` 가 그대로 뜬다. 종류만
        //    사람 말로 앞세우고 식별자는 그대로 둔다 — 읽을 문장과 추적할 토큰을 둘 다.
        <ul className="case-refs">
          {items.map((item) => {
            const ref = String(item.ref);
            const shown = refDisplay(ref);
            return (
              <li key={ref}>
                {shown.kind && <span className="case-ref-kind">{shown.kind}</span>}
                {/*
                  🔴 **근거가 눌러 들어갈 곳 없는 문자열이었다** (PLAN_54 C1 Phase 5).
                     `redacted:` 참조는 실제로 저장된 문장을 가리키는데, 그것을 읽는
                     BFF 경로가 없어서 점주는 직원이 뭐라고 썼는지 볼 수 없었다.

                  🔒 **다른 종류의 참조에는 아무것도 붙이지 않는다.** 열 수 없는 것에
                     열리는 것처럼 보이는 장치를 달면, 눌러 보고 아무 일도 안 일어나는
                     것이 결함처럼 읽힌다. 토큰만 남겨 추적 가능성만 유지한다.
                */}
                {summaryIdOf(ref) ? (
                  <RedactedSummaryPanel summaryRef={ref} />
                ) : (
                  <code>{shown.token}</code>
                )}
              </li>
            );
          })}
        </ul>
      ) : (
        <ol className="case-records">
          {items.map((item, index) => (
            <li key={`${title}-${index}`}>
              <dl>
                {Object.entries(item).map(([key, value]) => (
                  <div key={key}>
                    <dt>{FACT_KEY_LABEL[key] ?? key}</dt>
                    <dd>{valueText(value)}</dd>
                  </div>
                ))}
              </dl>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

/** 아직 안 채워진 구역을 **한 줄로** 말한다. 빈 상자 여러 개를 대신하는 자리다. */
function MissingSections({ names }: { names: string[] }) {
  if (names.length === 0) return null;
  return (
    <p className="case-missing">
      아직 기록되지 않았습니다 — {names.join(' · ')}
    </p>
  );
}

export function ManagerCaseDetailSurface({ bundle }: Props) {
  const router = useRouter();
  const { detail, events } = bundle;
  const allowedCommands = useMemo(
    () => detail.available_actions.filter(
      (action): action is SupportedCommand => supportedCommands.includes(action as SupportedCommand),
    ),
    [detail.available_actions],
  );
  const [command, setCommand] = useState<SupportedCommand>(allowedCommands[0] ?? 'acknowledge');
  const [actorIntent, setActorIntent] = useState('케이스 상태를 확인하고 요청한 작업을 기록합니다.');
  const [assigneeRef, setAssigneeRef] = useState('');
  const [reopenSignal, setReopenSignal] = useState('new_evidence');
  const [evidenceRef, setEvidenceRef] = useState('');
  const [manualResult, setManualResult] = useState('performed');
  const [attestationRef, setAttestationRef] = useState('');
  const [manualEvidence, setManualEvidence] = useState('');
  const [supersededPlanRef, setSupersededPlanRef] = useState('');
  const [replacementPlanRef, setReplacementPlanRef] = useState('');
  const [revisionEvidence, setRevisionEvidence] = useState('');
  const [monitoringRef, setMonitoringRef] = useState('');
  const [monitoringNextCheckAt, setMonitoringNextCheckAt] = useState('');
  const [monitoringEvidence, setMonitoringEvidence] = useState('');
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState('');
  const selectedCommand = allowedCommands.includes(command) ? command : allowedCommands[0];

  /**
   * 이 케이스의 **매장으로 전환한 뒤** 기능 화면을 연다.
   *
   * 🔴 **평범한 링크로는 틀린 매장을 보여준다** (2026-08-21 실측). 기능 화면은
   *    `loadStoreContext()` 가 읽는 **선택 매장 쿠키**로 대상을 정하는데, 그 쿠키는
   *    `POST /api/stores/select` 로만 바뀐다. 그래서 칠곡점 케이스에서 링크를 누르면
   *    광안점 마진이 떴다 — 잘못된 매장의 숫자를 보여주는 링크는 없느니만 못하다.
   *
   * 🔒 전환에 실패하면 **이동하지 않는다.** 이동해 버리면 다른 매장 데이터를 이 케이스의
   *    것으로 읽게 된다. 실패는 조용히 넘기지 않고 문구로 말한다.
   */
  async function openFeatureScreen() {
    const href = caseScreenHref(detail.case.feature_id);
    if (!href || pending) return;
    setPending(true);
    setMessage('');
    try {
      const response = await fetch('/api/stores/select', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ storeId: detail.case.store_id }),
      });
      if (!response.ok) {
        setMessage('이 케이스의 매장으로 전환하지 못했습니다. 좌측 상단에서 매장을 바꿔 주세요.');
        return;
      }
      router.push(href);
    } catch {
      setMessage('이 케이스의 매장으로 전환하지 못했습니다. 좌측 상단에서 매장을 바꿔 주세요.');
    } finally {
      setPending(false);
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedCommand || pending) return;
    const common = {
      expected_case_version: detail.case.version,
      idempotency_key: `case-${selectedCommand}-${crypto.randomUUID()}`,
      actor_intent: actorIntent,
      client_observed_at: new Date().toISOString(),
    };
    let body: Record<string, unknown> = common;
    if (selectedCommand === 'assign') {
      body = { ...common, assignee_ref: assigneeRef };
    } else if (selectedCommand === 'reopen') {
      body = { ...common, reopen_signal: reopenSignal, evidence_ref: evidenceRef };
    } else if (selectedCommand === 'manual-result') {
      body = {
        ...common,
        result: manualResult,
        human_attestation_ref: attestationRef,
        evidence_refs: parseRefs(manualEvidence),
      };
    } else if (selectedCommand === 'revise-plan') {
      body = {
        ...common,
        superseded_plan_ref: supersededPlanRef,
        replacement_plan_ref: replacementPlanRef,
        evidence_refs: parseRefs(revisionEvidence),
      };
    } else if (selectedCommand === 'resume-monitoring') {
      const nextCheck = new Date(monitoringNextCheckAt);
      if (!monitoringNextCheckAt || Number.isNaN(nextCheck.valueOf())) {
        setMessage('다음 확인 시각을 입력해 주세요.');
        return;
      }
      body = {
        ...common,
        monitoring_ref: monitoringRef,
        next_check_at: nextCheck.toISOString(),
        evidence_refs: parseRefs(monitoringEvidence),
      };
    }
    setPending(true);
    setMessage('');
    try {
      const response = await fetch(
        `/api/manager/cases/${detail.case.case_id}/${selectedCommand}`,
        {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify(body),
        },
      );
      if (!response.ok) {
        setMessage(response.status === 409
          ? '다른 변경이 먼저 저장되었습니다. 새 상태를 불러온 뒤 다시 시도해 주세요.'
          : '요청을 저장하지 못했습니다. 입력과 권한을 확인해 주세요.');
        return;
      }
      setMessage('서버에 기록했습니다. 최신 상태를 다시 불러옵니다.');
      router.refresh();
    } catch {
      setMessage('운영 API에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요.');
    } finally {
      setPending(false);
    }
  }

  return (
    <>
      <header className="case-hero">
        <div>
          {/* 🔒 `primary_capability_id`(`exe01`)는 런타임 식별자다 — 화면에서 할 일이 없다. */}
          <p className="eyebrow">{featureLabel(detail.case.feature_id)}</p>
          <h1>{detail.case.title}</h1>
          {/*
            🔴 **같은 문장을 두 번 그리지 않는다.** 실 백엔드에서 `summary` 가 제목과
               동일하게 내려오는 경우가 있었다(2026-08-21 실측). 요약이 없거나 제목과
               같으면 그 줄을 통째로 뺀다 — 대체 문구를 지어내지 않는다.
          */}
          {detail.summary?.trim() && detail.summary.trim() !== detail.case.title && (
            <p>{detail.summary}</p>
          )}
          {/*
            🔴 **여기가 막다른 길이었다** (2026-08-21 실측). 케이스 상세에서 나가는 링크가
               **0개**라, *"칠곡점 마진이 4.2%p 낮습니다"* 를 눌러 들어오면 끝이었다 —
               그 마진을 **자세히 보는 화면**(`/store/margin`)으로 가는 길이 없었다.
               사용자는 무슨 일인지 알게 된 자리에서 다시 좌측 네비로 나가 매장 → 마진을
               찾아 들어가야 했다. 업무는 "문제를 본다 → 파고든다 → 조치한다" 로 이어지는데
               제품이 두 번째에서 끊고 있었다.

            🔒 **케이스가 이미 자기 기능을 안다** (`feature_id`). 새 값을 만들지 않고
               `caseScreenHref` 레지스트리를 그대로 쓴다 — F05~F10 은 `/store/*`,
               F02~F04 는 `/ops/*` 다.

            ⚠️ 한동안 F02·F03·F04 가 빠져 있어 체크리스트·근무표·근태 케이스는 여전히
               막다른 길이었다. 화면은 셋 다 실재했고 레지스트리만 좁았다.
               F01 은 일부러 비어 있다 — 브리핑에서 온 케이스를 브리핑으로 돌려보내면
               제자리다.
          */}
          {caseScreenHref(detail.case.feature_id) && (
            <p className="case-feature-link">
              <button type="button" onClick={openFeatureScreen} disabled={pending}>
                {featureLabel(detail.case.feature_id)} 화면에서 자세히 보기 →
              </button>
            </p>
          )}
        </div>
        <dl className="case-status-grid">
          <div><dt>상태</dt><dd>{label(LIFECYCLE_LABEL, detail.state)}</dd></div>
          <div><dt>실행</dt><dd>{label(EXECUTION_LABEL, detail.execution_status)}</dd></div>
          <div><dt>완료 근거</dt><dd>{label(COMPLETION_LABEL, detail.completion_status)}</dd></div>
          
        </dl>
      </header>

      <div className="case-layout">
        <div className="case-main">
          <section className="case-card" aria-labelledby="case-goal-title">
            <h2 id="case-goal-title">목표와 현재 판단</h2>
            <dl className="case-summary-list">
              {/*
                🔴 **상세의 첫 줄이 `goal:daily-store-operations` 였다** (2026-08-21 실측).
                   브리핑 카드를 눌러 들어온 사람이 가장 먼저 읽는 자리다. 값은 옳고
                   렌더도 성공하니 어떤 검사도 걸리지 않았다 — 읽을 수 없다는 것만이
                   문제였다.

                🔒 원문은 `title` 로 남긴다. 추적 가능하다는 주장을 잃지 않으면서
                   읽히는 문장을 준다.
              */}
              <div>
                <dt>목표</dt>
                <dd title={detail.goal}>{goalLabel(detail.goal)}</dd>
              </div>
              {/* 🔴 `manager.py:1071` 이 여기에 `"durable ManagerCase snapshot version N"` 을 넣는다. */}
              {dropInternalText(detail.state_reason) && (
                <div><dt>상태 이유</dt><dd>{dropInternalText(detail.state_reason)}</dd></div>
              )}
              <div><dt>상태 근거</dt><dd>{label(BASIS_LABEL, detail.status_basis)}</dd></div>
              <div><dt>마지막 변경</dt><dd>{displayTime(detail.case.updated_at)}</dd></div>
            </dl>
            {detail.privacy_notice && <p className="case-notice">{detail.privacy_notice}</p>}
          </section>
          <FactRows title="계획" items={detail.plan_steps} />
          <FactRows title="확정 사실" items={detail.canonical_facts} />
          <FactRows title="근거" items={detail.evidence} />
          <MissingSections
            names={(
              [
                ['계획', detail.plan_steps],
                ['확정 사실', detail.canonical_facts],
                ['근거', detail.evidence],
              ] as const
            )
              .filter(([, items]) => items.length === 0)
              .map(([name]) => name)}
          />
          <section className="case-card" aria-labelledby="case-timeline-title">
            <h2 id="case-timeline-title">변경 이력</h2>
            <ol className="case-timeline">
              {events.items.map((item) => (
                <li key={item.event_id}>
                  {/* 🔴 셋 다 원문 enum 이 그대로 떴다 — `case.lifecycle_transitioned` ·
                      `platform_service_account` · `audit_safe_v1`. 감사 이력은 대표에게
                      보여주는 화면이라 읽히는 말이어야 한다. */}
                  <strong>{label(EVENT_LABEL, item.event_type)}</strong>
                  <span>
                    {displayTime(item.occurred_at)} · {label(ACTOR_LABEL, item.actor_type)}
                  </span>
                  <small>근거 {item.evidence_refs.length}건</small>
                </li>
              ))}
            </ol>
          </section>
        </div>

        <aside className="case-command-panel" aria-labelledby="case-command-title">
          <h2 id="case-command-title">다음 작업</h2>
          {allowedCommands.length === 0 ? (
            <p>현재 허용된 명령이 없습니다.</p>
          ) : (
            <form onSubmit={submit}>
              <div className="field">
                <label htmlFor="case-command">작업</label>
                <select
                  id="case-command"
                  value={selectedCommand}
                  onChange={(event) => setCommand(event.target.value as SupportedCommand)}
                  disabled={pending}
                >
                  {allowedCommands.map((item) => <option key={item} value={item}>{commandLabel[item]}</option>)}
                </select>
              </div>
              <div className="field">
                <label htmlFor="case-intent">지시 내용</label>
                <textarea id="case-intent" required maxLength={500} value={actorIntent} onChange={(event) => setActorIntent(event.target.value)} disabled={pending} />
              </div>
              {selectedCommand === 'assign' && (
                <div className="field">
                  <label htmlFor="case-assignee">담당 직원</label>
                  <input id="case-assignee" required maxLength={200} value={assigneeRef} onChange={(event) => setAssigneeRef(event.target.value)} disabled={pending} />
                </div>
              )}
              {selectedCommand === 'reopen' && (
                <>
                  <div className="field">
                    <label htmlFor="case-reopen-signal">다시 여는 이유</label>
                    <select id="case-reopen-signal" value={reopenSignal} onChange={(event) => setReopenSignal(event.target.value)} disabled={pending}>
                      <option value="new_evidence">새 근거</option>
                      <option value="human_dispute">사람의 이의 제기</option>
                      <option value="provider_follow_up">외부 제공자 후속 신호</option>
                    </select>
                  </div>
                  <div className="field">
                    <label htmlFor="case-reopen-evidence">근거 참조</label>
                    <input id="case-reopen-evidence" required maxLength={500} value={evidenceRef} onChange={(event) => setEvidenceRef(event.target.value)} disabled={pending} />
                  </div>
                </>
              )}
              {selectedCommand === 'manual-result' && (
                <>
                  <div className="field">
                    <label htmlFor="case-manual-result">사람이 확인한 결과</label>
                    <select id="case-manual-result" value={manualResult} onChange={(event) => setManualResult(event.target.value)} disabled={pending}>
                      <option value="performed">수행함</option>
                      <option value="not_performed">수행하지 않음</option>
                      <option value="unknown">확인 불가</option>
                    </select>
                  </div>
                  <div className="field">
                    <label htmlFor="case-attestation">사람 확인 참조</label>
                    <input id="case-attestation" required pattern="attestation:[A-Za-z0-9._:/-]+" placeholder="attestation:manager:..." maxLength={500} value={attestationRef} onChange={(event) => setAttestationRef(event.target.value)} disabled={pending} />
                  </div>
                  <div className="field">
                    <label htmlFor="case-manual-evidence">추가 근거 참조 (한 줄에 하나)</label>
                    <textarea id="case-manual-evidence" value={manualEvidence} onChange={(event) => setManualEvidence(event.target.value)} disabled={pending} />
                  </div>
                  <p className="case-guardrail">이 기록은 사람의 확인이며 provider receipt나 업무 완료 증명이 아닙니다.</p>
                </>
              )}
              {selectedCommand === 'revise-plan' && (
                <>
                  <div className="field">
                    <label htmlFor="case-superseded-plan">교체할 현재 계획 참조</label>
                    <input id="case-superseded-plan" required pattern="plan:[A-Za-z0-9._:/-]+" placeholder="plan:case:v1" maxLength={500} value={supersededPlanRef} onChange={(event) => setSupersededPlanRef(event.target.value)} disabled={pending} />
                  </div>
                  <div className="field">
                    <label htmlFor="case-replacement-plan">새 계획 참조</label>
                    <input id="case-replacement-plan" required pattern="plan:[A-Za-z0-9._:/-]+" placeholder="plan:case:v2" maxLength={500} value={replacementPlanRef} onChange={(event) => setReplacementPlanRef(event.target.value)} disabled={pending} />
                  </div>
                  <div className="field">
                    <label htmlFor="case-revision-evidence">수정 근거 참조 (한 줄에 하나)</label>
                    <textarea id="case-revision-evidence" value={revisionEvidence} onChange={(event) => setRevisionEvidence(event.target.value)} disabled={pending} />
                  </div>
                  <p className="case-guardrail">기존 실행 단계와 승인·전송·영수증 증거는 보존되고, 현재 계획 참조만 새 계획으로 교체됩니다.</p>
                </>
              )}
              {selectedCommand === 'resume-monitoring' && (
                <>
                  <div className="field">
                    <label htmlFor="case-monitoring-ref">모니터링 참조</label>
                    <input id="case-monitoring-ref" required pattern="monitoring:[A-Za-z0-9._:/-]+" placeholder="monitoring:case:follow-up" maxLength={500} value={monitoringRef} onChange={(event) => setMonitoringRef(event.target.value)} disabled={pending} />
                  </div>
                  <div className="field">
                    <label htmlFor="case-monitoring-next-check">다음 확인 시각</label>
                    <input id="case-monitoring-next-check" type="datetime-local" required value={monitoringNextCheckAt} onChange={(event) => setMonitoringNextCheckAt(event.target.value)} disabled={pending} />
                  </div>
                  <div className="field">
                    <label htmlFor="case-monitoring-evidence">재개 근거 참조 (한 줄에 하나)</label>
                    <textarea id="case-monitoring-evidence" value={monitoringEvidence} onChange={(event) => setMonitoringEvidence(event.target.value)} disabled={pending} />
                  </div>
                  <p className="case-guardrail">사람 인계로 실행 권한을 먼저 중지한 뒤 모니터링만 재개합니다. 새 실행이나 전송함 작업은 만들지 않습니다.</p>
                </>
              )}
              <button className="button primary" type="submit" disabled={pending}>
                {pending ? '저장 중…' : commandLabel[selectedCommand!]}
              </button>
            </form>
          )}
          <p className="case-command-message" role="status" aria-live="polite">{message}</p>
          {detail.limitations.length > 0 && (
            <section aria-labelledby="case-limit-title">
              <h3 id="case-limit-title">제한</h3>
              <ul>{detail.limitations.map((item) => <li key={item}>{item}</li>)}</ul>
            </section>
          )}
        </aside>
      </div>
    </>
  );
}
