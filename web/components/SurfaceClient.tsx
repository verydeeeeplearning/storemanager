'use client';

import { displayDateTime } from '@/lib/display-date';
import { useEffect, useRef, useState, useTransition } from 'react';
import { isUuid } from '@/lib/bff-input';
import { approvedTerm, parseConsentTerms, parseCurrentConsents, termCommand, type ConsentCommand, type CurrentConsent, type PublishedConsentTerm } from '@/lib/consent-contract';
import { seoulToday } from '@/lib/business-date';
import { parseLiveFeature, type LiveFeatureView } from '@/lib/live-feature-types';
import { SurfaceHero } from '@/components/SurfaceHero';
import type { SurfaceDefinition, SurfaceKey } from '@/lib/surfaces';

type Props = {
  surface: SurfaceKey;
  definition: SurfaceDefinition;
  /** `AppShell` 이 제목을 그리는 화면 — 본문 `<h1>` 을 빼 중복을 없앤다. */
  shellOwnsHeading?: boolean;
};
type ProposalItem = {
  id: string;
  kind: 'proposal' | 'run';
  source: 'product_proposal' | 'runtime_approval';
  store_id: string | null;
  store_name: string;
  target_kind: string;
  action_risk_tier: string;
  /**
   * 🔴 `null` 이 온다 (PLAN_54 C3 Phase 6). 런타임 승인은 이 마이그레이션 이전에
   * 만들어진 행이면 문장을 가질 수 없고, 백엔드는 없는 것을 도구 이름으로 채우지
   * 않는다. `string` 으로 두면 템플릿 리터럴이 **문자 그대로 `null` 을 렌더**하고
   * tsc 는 그것을 잡지 않는다.
   */
  action_preview: string | null;
  preview_hash: string;
  preview_ref?: string;
};
type StoreOption = { id: string; name: string };
type ConsentItem = CurrentConsent & {
  id: string;
};
type PendingConsent = {
  method: 'DELETE' | 'POST';
  body: ConsentCommand | { consentId: string; expectedEventId: string | null; idempotencyKey: string };
};
type InquiryItem = {
  id: string;
  subject: string;
  created_at?: string;
};
type DashboardOverview = {
  redacted?: boolean;
  recent_runs?: {
    capability: string | null;
    status: string;
    termination_reason_recorded?: boolean;
    created_at?: string;
    updated_at?: string;
  }[];
  pending_approvals?: {
    runtime?: number;
    proposals?: number;
    by_risk?: Record<string, number>;
  };
  outbox_state_counts?: Record<string, number>;
  eval_canary?: {
    latest_evals?: {
      capability: string;
      passed: number;
      total: number;
      lower_bound: number;
      verdict: string;
      created_at?: string;
    }[];
    model_states?: {
      capability: string;
      status: string;
      traffic_percent: number;
      created_at?: string;
    }[];
    pending_promotion_count?: number;
  };
  tenant_policy_quota?: {
    configured?: boolean;
    monthly_model_budget_krw?: number | null;
    model_budget_usage_krw?: number | null;
    runs_today?: number;
    remaining_runs_today?: number | null;
  };
};
const dashboardSurfaces = new Set<SurfaceKey>(['owner', 'hq', 'agent-ops']);
const consentDefinitions = [
  { purpose: 'attendance_tracking', channel: 'web' },
  { purpose: 'location_verification', channel: 'web' },
  { purpose: 'photo_evidence', channel: 'web' },
  { purpose: 'work_notifications', channel: 'web' },
] as const;

function consentItems(payload: unknown): ConsentItem[] | null {
  const items = parseCurrentConsents(payload);
  return items?.every((item) => isUuid((item as { id?: unknown }).id)) ? items as ConsentItem[] : null;
}

async function loadSurfaceConsents(signal?: AbortSignal) {
  const [records, terms] = await Promise.all([
    fetch('/api/consents?view=mine', { cache: 'no-store', signal }).then(async (response) => {
      const items = response.ok ? consentItems(await response.json()) : null;
      if (!items) throw new Error('consent load failed');
      return items;
    }),
    fetch('/api/consents?view=terms', { cache: 'no-store', signal })
      .then(async (response) => response.ok ? parseConsentTerms(await response.json()) ?? [] : [])
      .catch(() => [] as PublishedConsentTerm[]),
  ]);
  return { records, terms };
}
const riskTiers = ['R0', 'R1', 'R2', 'R3', 'R4'] as const;
const outboxStates = [
  ['pending', '대기'],
  ['leased', '처리 중'],
  ['dispatched', '전송 완료'],
  ['failed', '실패'],
  ['dead_letter', '격리'],
] as const;
const runStatusLabels: Record<string, string> = {
  pending: '대기',
  running: '실행 중',
  interrupted: '승인 대기',
  completed: '완료',
  failed: '실패',
  cancelled: '취소',
};
const evalVerdictLabels: Record<string, string> = {
  pass: '통과',
  passed: '통과',
  fail: '실패',
  failed: '실패',
  hold: '보류',
  insufficient: '근거 부족',
};

function safeCount(value: number | undefined): number {
  return Number.isFinite(value) && (value ?? 0) > 0 ? Math.floor(value ?? 0) : 0;
}

function safePercent(value: number | undefined): number {
  if (!Number.isFinite(value)) return 0;
  return Math.min(100, Math.max(0, Number(value)));
}

/**
 * 🔴 여기에는 **`timeZone` 이 아예 없었다** — 보는 사람의 시간대로 그려서, 서울
 *    밖에서 열면 다른 시각이 떴다. 같은 앱의 다른 화면은 전부 서울 기준이라
 *    화면을 옮기면 값이 어긋났다.
 */
function displayRunTime(value: string | undefined): string {
  return displayDateTime(value) ?? '시각 없음';
}

/**
 * 이번 달 모델 비용 한 칸.
 *
 * 🔴 **`null` 과 `0` 을 갈라야 한다.** 이 값은 오래 하드코딩된 `null` 이었고(백엔드가
 *    아무것도 세지 않았다), 그때 화면에 `0원` 을 그렸다면 *"아직 안 썼다"* 로 읽혔을
 *    것이다 — 즉 **집계가 없다는 사실이 정상처럼 보인다**. 그래서 없으면 그렇게 말한다.
 */
function modelSpendLabel(quota: DashboardOverview['tenant_policy_quota']): string {
  const spent = quota?.model_budget_usage_krw;
  if (typeof spent !== 'number' || !Number.isFinite(spent)) return '집계 없음';
  return `${Math.max(0, Math.floor(spent)).toLocaleString('ko-KR')}원`;
}

function isAbortError(error: unknown): boolean {
  return error instanceof Error && error.name === 'AbortError';
}

function RunInspector({ overview }: { overview: DashboardOverview }) {
  if (overview.redacted !== true) return null;
  const runs = (overview.recent_runs ?? []).slice(0, 5);
  const runtimeApprovals = safeCount(overview.pending_approvals?.runtime);
  const proposalApprovals = safeCount(overview.pending_approvals?.proposals);
  const canaries = (overview.eval_canary?.model_states ?? [])
    .filter((model) => model.status === 'canary');
  const canaryTraffic = canaries.reduce(
    (highest, model) => Math.max(highest, safePercent(model.traffic_percent)),
    0,
  );
  const latestEval = overview.eval_canary?.latest_evals?.[0];
  const latestVerdict = latestEval
    ? (evalVerdictLabels[latestEval.verdict] ?? '검토 필요')
    : '평가 없음';

  // 🔒 `run-inspector` 를 뺐다 (PLAN_54 C6 Phase 2). 규칙이 한 줄도 없는 죽은 토큰이었고
  //    — 이 상자는 `.live-overview` 가 전부 그린다 — 선택자로 쓰는 곳도 0건이었다.
  //    없는 클래스는 조용하므로, 남겨 두면 "스타일이 있다" 고 읽힌다.
  return (
    <section className="live-overview" aria-label="운영 실시간 현황">
      <header className="inspector-heading">
        <div>
          <p className="eyebrow">실시간 운영 현황</p>
          <h2>Run inspector</h2>
        </div>
        <span className="read-only-badge">Read only · Redacted</span>
      </header>
      <dl className="inspector-kpis">
        <div><dt>대기 승인</dt><dd>{runtimeApprovals + proposalApprovals}</dd></div>
        <div><dt>Outbox 대기</dt><dd>{safeCount(overview.outbox_state_counts?.pending)}</dd></div>
        <div><dt>Canary</dt><dd>{canaries.length}</dd></div>
        <div><dt>승급 대기</dt><dd>{safeCount(overview.eval_canary?.pending_promotion_count)}</dd></div>
        <div><dt>이번 달 모델 비용</dt><dd>{modelSpendLabel(overview.tenant_policy_quota)}</dd></div>
      </dl>
      <div className="inspector-details" role="group" aria-label="읽기 전용 Run inspector">
        <div className="run-table-wrap">
          <table className="run-table">
            <caption>최근 Run 메타데이터</caption>
            <thead>
              <tr>
                <th scope="col">순서</th>
                <th scope="col">Capability</th>
                <th scope="col">상태</th>
                <th scope="col">종료 기록</th>
                <th scope="col">업데이트</th>
              </tr>
            </thead>
            <tbody>
              {runs.length === 0 ? (
                <tr><td colSpan={5} className="empty-run">표시할 Run 메타데이터가 없습니다.</td></tr>
              ) : runs.map((run, index) => (
                <tr key={`${run.capability ?? 'unknown'}:${run.created_at ?? index}:${index}`}>
                  <td>RUN {String(index + 1).padStart(2, '0')}</td>
                  <td>{run.capability ?? '미분류'}</td>
                  <td><span className="run-state">{runStatusLabels[run.status] ?? '기타'}</span></td>
                  <td>{run.termination_reason_recorded ? '기록됨' : '없음'}</td>
                  <td><time dateTime={run.updated_at ?? run.created_at}>{displayRunTime(run.updated_at ?? run.created_at)}</time></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <aside className="inspector-summaries" aria-label="승인과 전달 상태 요약">
          <section aria-label="승인 위험 등급">
            <h3>승인 위험</h3>
            <dl className="compact-counts">
              {riskTiers.map((tier) => (
                <div key={tier} aria-label={`${tier} 승인 ${safeCount(overview.pending_approvals?.by_risk?.[tier])}건`}><dt>{tier}</dt><dd>{safeCount(overview.pending_approvals?.by_risk?.[tier])}</dd></div>
              ))}
            </dl>
          </section>
          <section aria-label="Outbox 상태">
            <h3>Outbox</h3>
            <dl className="compact-counts outbox-counts">
              {outboxStates.map(([state, label]) => (
                <div key={state} aria-label={`Outbox ${label} ${safeCount(overview.outbox_state_counts?.[state])}건`}><dt>{label}</dt><dd>{safeCount(overview.outbox_state_counts?.[state])}</dd></div>
              ))}
            </dl>
          </section>
          <section aria-label="Canary와 승급 상태">
            <h3>Canary · Promotion</h3>
            <dl className="canary-summary">
              <div><dt>대상 capability</dt><dd>{canaries.length > 0 ? canaries.map((item) => item.capability).join(', ') : '없음'}</dd></div>
              <div><dt>최대 트래픽</dt><dd>{canaryTraffic}%</dd></div>
              <div><dt>최근 평가</dt><dd>{latestVerdict}</dd></div>
              <div><dt>승급 대기</dt><dd>{safeCount(overview.eval_canary?.pending_promotion_count)}</dd></div>
            </dl>
          </section>
        </aside>
      </div>
    </section>
  );
}

export function SurfaceClient({ surface, definition, shellOwnsHeading }: Props) {
  const [requested, setRequested] = useState<Set<number>>(new Set());
  const [message, setMessage] = useState('');
  const [staffConsented, setStaffConsented] = useState(false);
  const [consents, setConsents] = useState<ConsentItem[]>([]);
  const [consentTerms, setConsentTerms] = useState<PublishedConsentTerm[]>([]);
  const [consentLoading, setConsentLoading] = useState(surface === 'consent');
  const [consentLoaded, setConsentLoaded] = useState(false);
  const pendingConsents = useRef(new Map<number, PendingConsent>());
  const [inquiryMessage, setInquiryMessage] = useState('');
  const [inquiries, setInquiries] = useState<InquiryItem[]>([]);
  const [inquiryListVisible, setInquiryListVisible] = useState(false);
  const [staffToday, setStaffToday] = useState<LiveFeatureView | null>(null);
  const [onboardingStatus, setOnboardingStatus] = useState<LiveFeatureView | null>(null);
  const [proposals, setProposals] = useState<ProposalItem[]>([]);
  const [selectedProposalId, setSelectedProposalId] = useState('');
  const [proposalLoading, setProposalLoading] = useState(surface === 'approvals');
  const [stores, setStores] = useState<StoreOption[]>([]);
  const [selectedStoreId, setSelectedStoreId] = useState('');
  const [storeLoading, setStoreLoading] = useState(surface !== 'approvals' && surface !== 'consent');
  const [dashboardOverview, setDashboardOverview] = useState<DashboardOverview | null>(null);
  const [pending, startTransition] = useTransition();
  const requestCount = requested.size;
  const selectedProposal = proposals.find((item) => item.id === selectedProposalId);
  const selectedIsRuntimeApproval = selectedProposal?.kind === 'run';

  useEffect(() => {
    if (surface !== 'approvals') return;
    const controller = new AbortController();
    fetch('/api/approvals', { signal: controller.signal })
      .then((response) => response.ok ? response.json() : Promise.reject(new Error('approval load failed')))
      .then((data: { items?: ProposalItem[] }) => {
        if (controller.signal.aborted) return;
        const items = data.items ?? [];
        setProposals(items);
        setSelectedProposalId(items[0]?.id ?? '');
      })
      .catch((error: unknown) => {
        if (!isAbortError(error)) setMessage('제안 목록을 불러오지 못했습니다.');
      })
      .finally(() => {
        if (!controller.signal.aborted) setProposalLoading(false);
      });
    return () => controller.abort();
  }, [surface]);

  useEffect(() => {
    if (!dashboardSurfaces.has(surface)) return;
    const controller = new AbortController();
    fetch('/api/dashboard', { signal: controller.signal })
      .then((response) => response.ok ? response.json() : Promise.reject(new Error('dashboard load failed')))
      .then((data: { overview?: DashboardOverview }) => {
        if (!controller.signal.aborted) {
          setDashboardOverview(data.overview?.redacted === true ? data.overview : null);
        }
      })
      .catch((error: unknown) => {
        if (!isAbortError(error)) setDashboardOverview(null);
      });
    return () => controller.abort();
  }, [surface]);

  useEffect(() => {
    if (surface === 'approvals' || surface === 'consent') return;
    const controller = new AbortController();
    fetch('/api/stores', { signal: controller.signal })
      .then((response) => response.ok ? response.json() : Promise.reject(new Error('store load failed')))
      .then((data: { items?: StoreOption[]; default_store_id?: string | null }) => {
        if (controller.signal.aborted) return;
        const items = data.items ?? [];
        const defaultStoreId = data.default_store_id ?? '';
        const preferred = items.some((item) => item.id === defaultStoreId)
          ? defaultStoreId
          : (items[0]?.id ?? '');
        setStores(items);
        setSelectedStoreId(preferred);
      })
      .catch((error: unknown) => {
        if (!isAbortError(error)) setMessage('선택할 수 있는 매장을 불러오지 못했습니다.');
      })
      .finally(() => {
        if (!controller.signal.aborted) setStoreLoading(false);
      });
    return () => controller.abort();
  }, [surface]);

  useEffect(() => {
    if (surface !== 'staff' || !selectedStoreId) return;
    const controller = new AbortController();
    const date = seoulToday();
    fetch(`/api/operations/daily-status?storeId=${selectedStoreId}&date=${date}`, {
      cache: 'no-store', signal: controller.signal,
    })
      .then((response) => response.ok ? response.json() : Promise.reject(new Error('daily status load failed')))
      .then((payload: unknown) => {
        if (!controller.signal.aborted) setStaffToday(parseLiveFeature('staff', payload));
      })
      .catch((error: unknown) => {
        // 🔒 실패를 정적 mockup 으로 덮지 않는다 — null 이면 아래에서 definition 으로 떨어지고
        //    그 사실이 화면에 드러나야 한다(정적 값을 live 인 척 그리지 않는다).
        if (!isAbortError(error)) setStaffToday(null);
      });
    return () => controller.abort();
  }, [surface, selectedStoreId]);

  useEffect(() => {
    // 🔒 **매장 선택에 의존하지 않는다.** 온보딩 상태는 tenant 범위이고, 이 화면의
    //    대상은 정확히 **아직 매장이 없는 사용자**다. store 스코프에 묶으면 신규
    //    가입자가 영원히 빈 화면을 본다(`LiveFeatureSurface` 는 store 없이 fetch 하지 않는다).
    if (surface !== 'store-onboarding') return;
    const controller = new AbortController();
    fetch('/api/onboarding', { cache: 'no-store', signal: controller.signal })
      .then((response) => response.ok ? response.json() : Promise.reject(new Error('onboarding load failed')))
      .then((payload: unknown) => {
        if (!controller.signal.aborted) setOnboardingStatus(parseLiveFeature('store-onboarding', payload));
      })
      .catch((error: unknown) => {
        // 🔒 실패를 정적 값으로 덮지 않는다 — 특히 "결제 필요"를 숨기면 안 된다.
        if (!isAbortError(error)) setOnboardingStatus(null);
      });
    return () => controller.abort();
  }, [surface]);

  useEffect(() => {
    if (surface !== 'consent') return;
    const controller = new AbortController();
    loadSurfaceConsents(controller.signal)
      .then(({ records, terms }) => {
        if (!controller.signal.aborted) {
          setConsents(records);
          setConsentTerms(terms);
          setConsentLoaded(true);
        }
      })
      .catch((error: unknown) => {
        if (!isAbortError(error)) setMessage('동의 현황을 불러오지 못했습니다.');
      })
      .finally(() => {
        if (!controller.signal.aborted) setConsentLoading(false);
      });
    return () => controller.abort();
  }, [surface]);

  function consentFor(index: number) {
    const consentDefinition = consentDefinitions[index];
    return consentDefinition && consents.find((item) => (
      item.purpose === consentDefinition.purpose
      && item.channel === consentDefinition.channel
    ));
  }

  function approvedTermFor(index: number) {
    const consentDefinition = consentDefinitions[index];
    const term = consentDefinition && consentTerms.find((item) => (
      item.purpose === consentDefinition.purpose && item.channel === consentDefinition.channel
    ));
    return term && approvedTerm(term) ? term : undefined;
  }

  function toggleConsent(index: number) {
    const consent = consentFor(index);
    const consentDefinition = consentDefinitions[index];
    const section = definition.sections[index];
    const term = approvedTermFor(index);
    const revoking = consent?.status === 'granted';
    if (!consentDefinition || !section || !consentLoaded || pending || (!revoking && !term)) return;
    startTransition(async () => {
      setMessage('');
      try {
        const command: PendingConsent = pendingConsents.current.get(index) ?? (revoking ? {
          method: 'DELETE', body: { consentId: consent.id, expectedEventId: consent.event_id,
            idempotencyKey: crypto.randomUUID() },
        } : { method: 'POST', body: termCommand(term!, consents, 'granted', crypto.randomUUID()) });
        pendingConsents.current.set(index, command);
        const response = await fetch('/api/consents', {
          method: command.method,
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify(command.body),
        });
        const data = await response.json().catch(() => ({})) as { detail?: string; item?: unknown };
        const item = consentItems({ items: [data.item] })?.[0];
        if (response.ok && item) {
          pendingConsents.current.delete(index);
          setConsents((current) => [
            ...current.filter((item) => !(
              item.purpose === consentDefinition.purpose
              && item.channel === consentDefinition.channel
            )),
            item,
          ]);
        }
        if (response.status === 409 || response.status === 422) {
          pendingConsents.current.clear();
          setConsentLoaded(false);
          const context = await loadSurfaceConsents();
          setConsents(context.records);
          setConsentTerms(context.terms);
          setConsentLoaded(true);
        }
        setMessage(response.ok && item
          ? (data.detail ?? `${section.title} 동의가 ${revoking ? '철회되었습니다.' : '저장되었습니다.'}`)
          : (data.detail ?? '동의 상태를 변경하지 못했습니다.'));
      } catch {
        setMessage('네트워크 연결을 확인한 뒤 다시 요청해 주세요.');
      }
    });
  }

  function submitInquiry() {
    startTransition(async () => {
      setMessage('');
      try {
        const response = await fetch('/api/inquiries', {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify({
            storeId: selectedStoreId,
            subject: '웹 문의',
            message: inquiryMessage.trim(),
          }),
        });
        const data = await response.json().catch(() => ({})) as { detail?: string };
        if (response.ok) setInquiryMessage('');
        setMessage(response.ok
          ? (data.detail ?? '문의가 담당 역할의 검토함에 접수되었습니다.')
          : (data.detail ?? '문의를 접수하지 못했습니다.'));
      } catch {
        setMessage('네트워크 연결을 확인한 뒤 다시 요청해 주세요.');
      }
    });
  }

  function loadInquiries() {
    startTransition(async () => {
      setMessage('');
      try {
        const response = await fetch(`/api/inquiries?storeId=${encodeURIComponent(selectedStoreId)}`);
        const data = await response.json().catch(() => ({})) as { detail?: string; items?: InquiryItem[] };
        if (response.ok) {
          const items = data.items ?? [];
          setInquiries(items);
          setInquiryListVisible(true);
          setMessage(items.length > 0 ? `내 문의 ${items.length}건을 불러왔습니다.` : '표시할 문의가 없습니다.');
          return;
        }
        setMessage(data.detail ?? '내 문의를 불러오지 못했습니다.');
      } catch {
        setMessage('네트워크 연결을 확인한 뒤 다시 요청해 주세요.');
      }
    });
  }

  function act(action: string, explicitDecision?: 'approve' | 'reject', onRecorded?: () => void) {
    startTransition(async () => {
      setMessage('');
      try {
        const proposal = surface === 'approvals' ? selectedProposal : undefined;
        const proposalDecision = explicitDecision ?? (action === definition.secondary ? 'reject' : 'approve');
        const response = await fetch(proposal ? '/api/approvals' : '/api/actions', {
          method: 'POST', headers: { 'content-type': 'application/json' },
          body: JSON.stringify(proposal ? { approvalId: proposal.id, decision: proposalDecision, expectedPreviewHash: proposal.preview_hash } : {
            surface, action, storeId: selectedStoreId, idempotencyKey: `${surface}:${action}:${crypto.randomUUID()}`,
          }),
        });
        const data = await response.json().catch(() => ({})) as { status?: string; detail?: string };
        if (response.ok && proposal) {
          const remaining = proposals.filter((item) => item.id !== proposal.id);
          setProposals(remaining);
          setSelectedProposalId(remaining[0]?.id ?? '');
        }
        if (response.ok && !proposal) onRecorded?.();
        setMessage(response.ok ? (data.detail ?? '요청이 안전하게 반영되었습니다.') : (data.detail ?? '요청을 처리하지 못했습니다.'));
      } catch {
        setMessage('네트워크 연결을 확인한 뒤 다시 요청해 주세요.');
      }
    });
  }

  const isConsent = surface === 'consent';
  const isInquiry = surface === 'inquiries';
  const isStaff = surface === 'staff';
  const secondaryActionDisabled = pending
    || (surface === 'approvals' ? !selectedProposal : storeLoading || !selectedStoreId);
  const primaryActionDisabled = secondaryActionDisabled
    || (isStaff && !staffConsented)
    || (isInquiry && !inquiryMessage.trim());
  const displayedMetrics: SurfaceDefinition['metrics'] = surface === 'approvals' ? [
    { label: '검토 대기', value: proposalLoading ? '—' : String(proposals.length), tone: proposals.length > 0 ? 'warn' : 'good' },
    { label: '현재 선택', value: selectedProposal ? (selectedIsRuntimeApproval ? '실행 승인' : '제안') : '없음' },
  ] : (surface === 'staff' && staffToday ? staffToday.metrics
    : surface === 'store-onboarding' && onboardingStatus ? onboardingStatus.metrics
    : definition.metrics);
  const displayedSections = surface === 'approvals' ? proposals.map((item) => ({
    key: item.id,
    title: item.target_kind,
    body: `${item.store_name || item.store_id?.slice(0, 8) || '전체 매장'} · ${item.kind === 'run' ? '실행 승인' : '실행 없는 제안'} · ${item.action_preview ?? '내용 미기재'}`,
    status: `${item.action_risk_tier} 검토`,
  })) : (surface === 'staff' && staffToday
    ? staffToday.cards.map((card) => ({ key: card.id, title: card.title, body: card.body, status: card.status }))
    : surface === 'store-onboarding' && onboardingStatus
    ? onboardingStatus.cards.map((card) => ({ key: card.id, title: card.title, body: card.body, status: card.status }))
    : definition.sections.map((section, index) => ({ ...section, key: `${index}:${section.title}` })));
  const requestLabel = (label: string) => label.endsWith('요청') ? label : `${label} 요청`;

  return (
    <>
      <SurfaceHero definition={definition} shellOwnsHeading={shellOwnsHeading} />
      <section className="metrics" aria-label="핵심 지표">
        {displayedMetrics.map((metric) => (
          <article className="metric" data-tone={metric.tone} key={metric.label}>
            <div className="metric-label">{metric.label}</div>
            <div className="metric-value">{metric.value}</div>
          </article>
        ))}
      </section>
      {dashboardOverview && dashboardSurfaces.has(surface) && (
        <RunInspector overview={dashboardOverview} />
      )}
      <section className="content-grid">
        <div className="panel">
          <h2 className="panel-title">{surface === 'approvals' ? `검토 대기 ${proposals.length}건` : '지금 확인할 것'} {isStaff && requestCount > 0 ? `· ${requestCount}개 요청됨` : ''}</h2>
          {surface === 'approvals' && !proposalLoading && proposals.length === 0 && (
            <article className="list-row"><div><h3>대기 중인 검토 항목이 없습니다</h3><p>검토가 필요한 제안이나 실행 승인 요청이 도착하면 여기에 표시됩니다.</p></div></article>
          )}
          {displayedSections.map((section, index) => (
            <article className="list-row" key={section.key}>
              <div><h3>{section.title}</h3><p>{section.body}</p>
                {isConsent && approvedTermFor(index) && (
                  <p><a href={approvedTermFor(index)!.source_ref} target="_blank" rel="noopener noreferrer"
                    aria-label={`승인된 문안 읽기 · ${approvedTermFor(index)!.version} (새 창)`}>
                    승인된 문안 읽기 · {approvedTermFor(index)!.version}
                    <span className="sr-only"> (새 창)</span>
                  </a></p>
                )}
                {isConsent && !consentLoading && !approvedTermFor(index) && <p>승인된 문안 확인 대기</p>}
              </div>
              {isConsent ? (
                <button
                  className="toggle"
                  data-on={consentFor(index)?.status === 'granted'}
                  aria-label={`${section.title} ${consentFor(index)?.status === 'granted' ? '동의함' : '동의 안 함'}`}
                  disabled={pending || consentLoading || !consentLoaded || (consentFor(index)?.status !== 'granted' && !approvedTermFor(index))}
                  onClick={() => toggleConsent(index)}
                />
              ) : isStaff ? (
                <button className="button secondary" aria-pressed={requested.has(index)} disabled={pending || storeLoading || !selectedStoreId || requested.has(index)} onClick={() => act(`업무 완료 요청: ${section.title}`, undefined, () => setRequested((current) => new Set(current).add(index)))}>{requested.has(index) ? '요청됨' : `${section.status} 요청`}</button>
              ) : surface === 'approvals' && proposals[index] ? (
                <button className="button secondary" aria-pressed={selectedProposalId === proposals[index].id} onClick={() => setSelectedProposalId(proposals[index].id)}>{selectedProposalId === proposals[index].id ? '선택됨' : '선택'}</button>
              ) : <span className="status">{section.status}</span>}
            </article>
          ))}
        </div>
        <aside className="panel action-panel">
          <h2>다음 행동</h2>
          <p>{surface === 'approvals' ? (selectedIsRuntimeApproval ? '승인하면 실행이 재개되지만, 완료 전에는 외부 작업이 전송되지 않습니다.' : '채택과 반려는 제안 상태만 바꾸며 실제 실행은 하지 않습니다.') : isConsent ? '각 항목을 누르면 선택 또는 철회가 즉시 저장됩니다.' : '요청 전에 권한·동의·비용·중복 여부를 다시 확인합니다.'}</p>
          {surface !== 'approvals' && !isConsent && <div className="field">
            <label htmlFor="store-selector">대상 매장</label>
            <select id="store-selector" aria-busy={storeLoading ? 'true' : undefined} value={selectedStoreId} disabled={storeLoading || stores.length === 0} onChange={(event) => setSelectedStoreId(event.target.value)}>
              {storeLoading && <option value="">매장 불러오는 중…</option>}
              {!storeLoading && stores.length === 0 && <option value="">선택 가능한 매장 없음</option>}
              {stores.map((store) => <option key={store.id} value={store.id}>{store.name}</option>)}
            </select>
            <small>활성 멤버십이 확인된 매장만 표시됩니다.</small>
          </div>}
          {isInquiry && <div className="field"><label htmlFor="inquiry-message">내용</label><textarea id="inquiry-message" rows={4} value={inquiryMessage} onChange={(event) => setInquiryMessage(event.target.value)} placeholder="필요한 내용을 적어 주세요" /></div>}
          {surface === 'store-onboarding' && <div className="field"><label htmlFor="note">내용</label><textarea id="note" rows={4} placeholder="필요한 내용을 적어 주세요" /></div>}
          {isStaff && <div className="field"><label><input type="checkbox" checked={staffConsented} onChange={(event) => setStaffConsented(event.target.checked)} /> 민감 기능 동의 완료</label></div>}
          {!isConsent && <div className="actions">
            <button className="button primary" disabled={primaryActionDisabled} onClick={() => isInquiry ? submitInquiry() : act(definition.primary, selectedProposal ? 'approve' : undefined)}>{pending ? '확인 중…' : selectedProposal ? (selectedIsRuntimeApproval ? '실행 승인 (재개 대기)' : '제안 채택 (실행 없음)') : requestLabel(definition.primary)}</button>
            {definition.secondary && <button className="button secondary" disabled={secondaryActionDisabled} onClick={() => isInquiry ? loadInquiries() : act(definition.secondary!, selectedProposal ? 'reject' : undefined)}>{selectedProposal ? (selectedIsRuntimeApproval ? '실행 반려' : '제안 반려 (실행 없음)') : requestLabel(definition.secondary)}</button>}
          </div>}
          {isInquiry && inquiryListVisible && <section aria-label="내 문의 목록">
            <h3>내 문의</h3>
            {inquiries.length === 0 ? <p>표시할 문의가 없습니다.</p> : <ul>
              {inquiries.map((inquiry) => <li key={inquiry.id}>
                <strong>{inquiry.subject}</strong>{inquiry.created_at && <time dateTime={inquiry.created_at}> · {displayRunTime(inquiry.created_at)}</time>}
              </li>)}
            </ul>}
          </section>}
          {definition.guardrail && <div className="guardrail">{definition.guardrail}</div>}
          {isStaff && !staffConsented && <div className="guardrail">동의 전에는 출퇴근·사진 기능이 잠깁니다.</div>}
          {message && <div className="toast" role="status">{message}</div>}
        </aside>
      </section>
    </>
  );
}
