'use client';


import { displayDateTime } from '@/lib/display-date';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { type FormEvent, useMemo, useState } from 'react';

import {
  BASIS_LABEL,
  COMPLETION_LABEL,
  NEXT_CHECK_LABEL,
  dropInternalText,
  label,
} from '@/lib/case-labels';
import { featureLabel } from '@/lib/entitlements';
import { caseScreenHref } from '@/lib/feature-screens';
import { goalLabel } from '@/lib/goal-labels';
import { refDisplay } from '@/lib/ref-display';
import { summaryIdOf } from '@/lib/redacted-summary';
import { RedactedSummaryPanel } from '@/components/RedactedSummaryPanel';
import { CaseNotificationNotice } from '@/components/CaseNotificationNotice';
import { ManagerQuestionsPanel } from '@/components/ManagerQuestionsPanel';
import { ManagerCompletionPanel } from '@/components/ManagerCompletionPanel';
import { ManagerTaskInteraction } from '@/components/ManagerTaskInteraction';
import { ManagerTaskFeedbackPanel } from '@/components/ManagerTaskFeedbackPanel';
import type { ManagerCaseBundle } from '@/lib/manager-types';
import { nextCheckDisplay, workStatus } from '@/lib/manager-work-state';
import { ROLE_LABEL } from '@/lib/role-label';
import { vacancyReviewHref } from '@/lib/vacancy-review';
import { managerConversationLocation, managerReturnHref } from '@/lib/manager-return-context';

type Props = {
  bundle: ManagerCaseBundle;
  /**
   * **이 케이스의 매장** 이름 (리뷰 A-04).
   *
   * 🔒 셸이 고른 매장이 아니라 **케이스가 속한 매장**이다. 둘은 다를 수 있고, 실제로
   *    달랐다 — 수성점 케이스를 열었는데 화면의 유일한 매장명이 셸의 `광안점` 이었다.
   * ⚠️ 목록에서 못 찾으면 `null` 이다. 그때는 **적지 않는다** — 지어낸 이름을 적는 것이
   *    안 적는 것보다 나쁘다.
   */
  storeName: string | null;
  /**
   * 이 화면을 열 때 **셸이 보고 있던** 매장 (리뷰 A-19).
   *
   * 🔒 기능 점프는 전역 선택 매장을 바꾼다. 어디서 왔는지를 목적지에 실어 보내야
   *    도착 화면이 *"지금 수성점으로 보고 있습니다 · 광안점으로 되돌리기"* 를 말할 수
   *    있다. 쿠키만으로는 **방금 바뀐 것**과 어제 바꾼 것이 구별되지 않는다.
   */
  shellStoreId: string | null;
};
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
  // 🔴 `중지` 만 있어 **무엇이** 멈추는지 화면에 없었다 (리뷰 A-22).
  stop: '이 케이스 자동 처리 중지',
  takeover: '내가 처리하기',
};

const supportedCommands = Object.keys(commandLabel) as SupportedCommand[];

function displayTime(value: string): string {
  return displayDateTime(value) ?? '시각 확인 불가';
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
  'case.feedback_requested': '산출물 의견 요청',
  'case.opened': '사안 등록',
  'case.lifecycle_transitioned': '상태 변경',
  'case.plan_revised': '계획 수정',
  'case.assigned': '담당자 지정',
  'case.acknowledged': '확인함',
  'case.taken_over': '사람이 이어받음',
  'case.stopped': '진행 중지',
  'case.resolved': '종결',
  'case.reopened': '다시 열림',
  'case.recheck_advanced': '다시 확인함',
  'case.recheck_scheduled': '다음 확인 등록',
  'case.monitoring_resumed': '다시 지켜보기 시작',
  'case.source_data_awaited': '새 자료 대기',
  'case.manual_result_attested': '사람이 처리 결과를 확인함',
};

/** 누가 한 일인가. `redaction_profile` 은 화면에서 뺐다 — 사용자에게 의미가 없다. */
const ACTOR_LABEL: Record<string, string> = {
  platform_service_account: '시스템',
  user: '사람',
  /*
    🔴 **변경 이력에 `product_user` 가 원문으로 떠 있었다** (리뷰 A-11). 커널이
       제품 표면에서 사람이 한 일에 이 값을 쓴다(`manager_case.py` 8군데).
       읽는 사람에게는 `user` 와 같은 사실이다 — *사람이 했다*.
  */
  product_user: '사람',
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
  const linkedRuns = items.every((item) => Object.keys(item).sort().join(',') === 'run_ref,status'
    && typeof item.run_ref === 'string' && item.run_ref.startsWith('manager-run:') && item.status === 'linked_not_inferred');
  const refs = linkedRuns ? items.map((item) => String(item.run_ref))
    : isRefOnly(items) ? items.map((item) => String(item.ref)) : null;
  const heading = linkedRuns ? '연결된 처리 기록' : title;
  return (
    <section className="case-card" aria-label={heading}>
      <h2>{heading}</h2>
      {refs ? (
        // 🔒 ref 문자열은 **일부러 남긴다**. 추적 가능하다는 증거이기 때문이다.
        //    다만 통째로 두면 `evidence:franchise-demo:…` 같은 원문이 그대로 뜬다. 종류만
        //    사람 말로 앞세우고 식별자는 그대로 둔다 — 읽을 문장과 추적할 토큰을 둘 다.
        <ul className="case-refs">
          {refs.map((ref) => {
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
                  <code title={shown.full}>{shown.token}</code>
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

/** PLAN68 K05: 원장에 등록된 약속일 때만 시각을 예정으로 보인다. */
function NextCheck({ detail }: { detail: ManagerCaseBundle['detail'] }) {
  const state = nextCheckDisplay(detail);
  if (state === 'none') return null;
  const showsTime = state === 'scheduled' || state === 'overdue';
  const at =
    showsTime && detail.execution_next_check_at ? displayTime(detail.execution_next_check_at) : null;
  const reason = NEXT_CHECK_LABEL[state] ?? state;
  return (
    <div>
      <dt>다음 확인</dt>
      <dd data-next-check={state}>
        {at}
        {reason ? <span className="case-next-check-reason"> {reason}</span> : null}
      </dd>
    </div>
  );
}

export function ManagerCaseDetailSurface({ bundle, storeName, shellStoreId }: Props) {
  const router = useRouter();
  const { detail, events } = bundle;
  const interactionAvailable = detail.case.kind === 'task' && (detail.task_interaction_available === true || Boolean(detail.reviewed_goal));
  const vacancyTargets = new Set(detail.case.feature_id === 'F03'
    ? detail.canonical_facts.map((item) => vacancyReviewHref(item.ref)).filter((href): href is string => href !== null) : []);
  const vacancyReviewTarget = vacancyTargets.size === 1 ? [...vacancyTargets][0] : null;
  const status = workStatus(detail);
  const isHumanConfirmation = (item: Record<string, unknown>) =>
    typeof item.ref === 'string' && item.ref.startsWith('attestation:');
  const humanConfirmations = detail.evidence.filter(isHumanConfirmation);
  const sourceEvidence = detail.evidence.filter((item) => !isHumanConfirmation(item));
  const allowedCommands = useMemo(
    () => detail.available_actions.filter(
      (action): action is SupportedCommand => supportedCommands.includes(action as SupportedCommand),
    ),
    [detail.available_actions],
  );
  const [command, setCommand] = useState<SupportedCommand>(allowedCommands[0] ?? 'acknowledge');
  /*
    🔴 **화면 설명이 폼 기본값으로 앉아 있었다** (리뷰 A-22). `지시 내용` 칸이
       *"케이스 상태를 확인하고 요청한 작업을 기록합니다."* 라는 **값**(placeholder 가
       아니라 `value`)으로 채워져 있었고, 바로 아래 `내가 확인함` 이 활성이라 그대로
       누르면 **그 문장이 지시 내용으로 기록**됐다. 그 문장은 지시가 아니라 우리가 이
       화면을 설명하는 말이다(이전 진단서 §2.2 ②가 지적한 바로 그 모양).
    🔒 값은 비우고, 그 문장은 **placeholder 로 내린다** — 무엇을 적는 칸인지는 여전히
       말해 주되 기록되지는 않는다.
  */
  const [actorIntent, setActorIntent] = useState('');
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
  async function openFeatureScreen(href: string | null = caseScreenHref(detail.case.feature_id)) {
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
      /*
        🔴 **바뀐 것을 말하지 않았다** (리뷰 A-19). 전환은 옳지만 조용했다 — 도착한 뒤로
           `운영`·`매장` 탭 전체가 새 매장 기준으로 남고, 되돌리려면 전환기를 직접 다시
           열어야 했다.
        🔒 **바꾼 쪽이** 어디서 왔는지를 주소에 싣는다. 셸(`StoreScopeNotice`)이 그 값을
           읽어 되돌리는 길을 준다 — 목적지마다 따로 배선하지 않는다.
        ⚠️ 이미 그 매장을 보고 있었으면 아무것도 붙이지 않는다. 붙여도 안내는 안 뜨지만
           (같은 매장이면 셸이 그리지 않는다) 주소에 뜻 없는 값을 남기지 않는다.
      */
      const returnTo = shellStoreId && shellStoreId !== detail.case.store_id ? shellStoreId : null;
      router.push(returnTo ? `${href}?from=${encodeURIComponent(returnTo)}` : href);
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
        if (response.status === 409) router.refresh();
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
          {/* 🔒 `primary_capability_id`(`exe01`)는 런타임 식별자다 — 화면에서 할 일이 없다.
              🔴 **매장을 앞에 붙인다** (리뷰 A-04). 브리핑 카드가 이 케이스를 소개할 때
                 쓰는 형식(`수성점 · 마진 분석`)과 같게 맞춘다 — 같은 사건을 두 화면이
                 다른 모양으로 부르면 같은 것인지 알 수 없다. */}
          <p className="eyebrow">
            {storeName ? `${storeName} · ` : ''}
            {featureLabel(detail.case.feature_id)}
          </p>
          {/*
            🔴 **여기가 `<h1>` 이었다 — 셸 제목과 함께 문서에 `h1` 이 둘이었다**
               (PLAN_59 Phase 9 · 리뷰 Z-03 · WCAG 2.2 A 1.3.1). 낭독기 사용자에게
               *"이 문서의 제목"* 이 둘로 보인다.

            🔒 **보이는 크기는 그대로다.** 바꾼 것은 태그이고 스타일은 `.case-hero h2`
               가 이어받는다 — 위계는 낭독 순서의 문제이지 크기의 문제가 아니다.
          */}
          <h2 className="case-hero-title">{detail.case.title}</h2>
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
          {vacancyReviewTarget ? <p className="case-feature-link">
            <button type="button" onClick={() => void openFeatureScreen(vacancyReviewTarget)} disabled={pending}>
              직원 근무 요청 검토
            </button>
          </p> : null}
          {caseScreenHref(detail.case.feature_id) && (
            <p className="case-feature-link">
              <button type="button" onClick={() => void openFeatureScreen()} disabled={pending}>
                {featureLabel(detail.case.feature_id)} 화면에서 자세히 보기 →
              </button>
            </p>
          )}
        </div>
        <dl className="case-status-grid">
          <div><dt>상태</dt><dd>{status.state}</dd></div>
          <div><dt>실행</dt><dd>{status.execution}</dd></div>
          <div><dt>완료 근거</dt><dd>{label(COMPLETION_LABEL, detail.completion_status)}</dd></div>
          <NextCheck detail={detail} />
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
                <dd>{detail.reviewed_goal ?? (detail.goal.startsWith('accepted-intent:')
                  ? detail.case.title : goalLabel(detail.goal))}</dd>
              </div>
              {/* 🔴 `manager.py:1071` 이 여기에 `"durable ManagerCase snapshot version N"` 을 넣는다. */}
              {dropInternalText(detail.state_reason) && (
                <div><dt>상태 이유</dt><dd>{dropInternalText(detail.state_reason)}</dd></div>
              )}
              <div><dt>상태 근거</dt><dd>{label(BASIS_LABEL, detail.status_basis)}</dd></div>
              <div><dt>마지막 변경</dt><dd>{displayTime(detail.case.updated_at)}</dd></div>
              <div><dt>기한</dt><dd>{detail.due_at ? displayTime(detail.due_at) : '기한 미정'}</dd></div>
              {detail.waiting_for && (
                <div>
                  <dt>판단 대기</dt>
                  <dd>
                    {detail.waiting_for.label}
                    {detail.waiting_for.required_role && ` · ${label(ROLE_LABEL, detail.waiting_for.required_role)}`}
                    {detail.waiting_for.expires_at && ` · ${displayTime(detail.waiting_for.expires_at)}까지`}
                    {detail.waiting_for.is_expired && ' · 판단 기한이 지났습니다. 새 상태를 확인해 주세요.'}
                  </dd>
                </div>
              )}
              {detail.case.freshness?.observed_at && (
                <div><dt>자료 확인 시각</dt><dd>{displayTime(detail.case.freshness.observed_at)}</dd></div>
              )}
            </dl>
            {detail.case.freshness?.is_stale && <p className="case-notice">자료가 오래되어 최신 확인이 필요합니다.</p>}
            {status.delivery && <p className="case-notice">{status.delivery}</p>}
            <CaseNotificationNotice notification={detail.notification} />
            {detail.reassessment_pending && <p className="case-notice" role="status">새 자료로 다시 판단할 준비를 하고 있습니다.</p>}
            {detail.privacy_notice && <p className="case-notice">{detail.privacy_notice}</p>}
          </section>
          <FactRows title="계획" items={detail.plan_steps} />
          {detail.state === 'needs_takeover' && detail.waiting_for?.kind === 'PROVIDE_FACTS' && detail.case.store_id && <ManagerQuestionsPanel
            store={{ id: detail.case.store_id, name: storeName ?? '이 매장' }}
            caseId={detail.case.case_id}
            onAnswered={() => router.refresh()}
          />}
          {detail.operational_result && <section className="case-card" aria-label="기록된 확인 결과">
            <h2>기록된 확인 결과</h2>
            <p className="reg-hint">기록 시각 · {displayTime(detail.operational_result.created_at)}</p>
            <p style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{detail.operational_result.body}</p>
            <p className="case-notice">매니저가 남긴 기록입니다. 현재 완료 근거는 업무 상태에 표시됩니다.</p>
          </section>}
          <FactRows title="확정 사실" items={detail.canonical_facts} />
          <FactRows title="근거" items={sourceEvidence} />
          {interactionAvailable && detail.case.store_id && <ManagerTaskInteraction
            key={detail.case.case_id} caseId={detail.case.case_id} storeId={detail.case.store_id} />}
          {interactionAvailable && detail.case.kind === 'task' && detail.conversation_context
            && detail.conversation_context.store_id === detail.case.store_id && <p>
            <Link className="manager-context-link" href={managerReturnHref(managerConversationLocation({
              ...detail.conversation_context, target_case_id: detail.case.case_id,
            }))}>진행 방식을 대화로 변경</Link>
          </p>}
          {interactionAvailable && detail.case.store_id && <ManagerTaskFeedbackPanel
            caseId={detail.case.case_id} store={{ id: detail.case.store_id, name: storeName ?? '' }} />}
          {(detail.goal.startsWith('accepted-intent:') || detail.canonical_facts.some(item => typeof item.ref === 'string' && item.ref.startsWith('accepted-intent:')))
            && detail.case.store_id && <ManagerCompletionPanel
            key={`${detail.case.case_id}:${detail.case.version}`}
            caseId={detail.case.case_id} storeId={detail.case.store_id}
          />}
          {humanConfirmations.length > 0 && <>
            <FactRows title="사람의 처리 확인" items={humanConfirmations} />
            <p className="case-notice">사람이 남긴 확인입니다. 외부 수신 확인이나 업무 완료 판정과 구분합니다.</p>
          </>}
          <FactRows title="외부 수신 확인" items={detail.execution_receipts.map((item) => ({ ref: item.ref }))} />
          <MissingSections
            names={(
              [
                ['계획', detail.plan_steps],
                ['확정 사실', detail.canonical_facts],
                ['근거', sourceEvidence],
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
                <textarea
                  id="case-intent"
                  required
                  maxLength={500}
                  placeholder="무엇을 왜 하는지 적어 주세요. 이 문장이 이력에 남습니다."
                  value={actorIntent}
                  onChange={(event) => setActorIntent(event.target.value)}
                  disabled={pending}
                />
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
