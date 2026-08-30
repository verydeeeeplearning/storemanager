'use client';

import { useEffect, useState, useTransition } from 'react';
import { digestLabel, policyRefLabel, revocationLabel } from '@/lib/policy-identity';

import { DeepSurfaceState } from '@/components/DeepSurfaceState';
import { HeatCell } from '@/components/ui/charts';
import { DataTable } from '@/components/ui/primitives';
import {
  decidePolicyLoad,
  policyWriteMessage,
  type PolicyLoad,
} from '@/lib/delegation-policy-load';
import {
  POLICY_FEATURES,
  policyChain,
  policyHistory,
  policyMatrix,
  type PolicyFeatureId,
  type PolicyMatrixRow,
} from '@/lib/delegation-policy-view';
import { featureLabel } from '@/lib/entitlements';
import {
  digestScheduleLabel,
  escalationRoleLabel,
  policyActionLabel,
  policyLimitLabel,
  policyLimitValue,
} from '@/lib/feature-vocab';
import type { DelegationPolicyVersion } from '@/lib/manager-types';
import { SurfaceHero } from '@/components/SurfaceHero';
import type { SurfaceDefinition } from '@/lib/surfaces';

function actions(value: string): string[] {
  return [...new Set(value.split(',').map((item) => item.trim()).filter(Boolean))];
}

/**
 * 🔒 `definition` 은 **선택**이다. 구 `[surface]` 셸은 이 컴포넌트가 제목을 그리길 기대하지만,
 *    새 마이파이소 셸은 `AppShell` 이 이미 제목·부제를 그린다. 넘기지 않으면 헤더를 생략한다 —
 *    제목이 두 번 나오는 것을 피하려고 컴포넌트를 복제하면 정책 편집 로직이 둘이 된다.
 */
/**
 * 유효 정책 diff 의 필드명 → 사람 말.
 *
 * 🔒 매핑에 없으면 원문 키를 그대로 보여준다 — 계약에 필드가 늘었을 때 조용히 사라지면
 *    "달라진 항목이 없다"로 잘못 읽힌다.
 */
const DIFF_LABEL: Record<string, string> = {
  goal: '운영 목표',
  allowed_a0_actions: '승인 없이 실행 허용',
  forbidden_actions: '절대 금지',
  policy_refs: '근거 정책',
  escalation_chain: '보고 순서',
  thresholds: '임계값',
  digest_schedule: '요약 발송 주기',
  retention_days: '보관 기간(일)',
  a1_bundle_limits: '묶음 승인 상한',
};

/**
 * 달라진 항목의 **값**을 사람 말로 (PLAN_55 Phase D).
 *
 * 🔴 요약 목록은 고쳤는데 **이 목록이 같은 UUID 를 다시 내고 있었다**(실측 2026-08-25 —
 *    화면을 고친 뒤 라이브에서 되읽어 확인). 같은 값을 그리는 자리가 둘인데 한쪽만
 *    고친 모양이다(`upsert-tests-half-the-code`).
 *
 * 🔴 **그리고 값 쪽도 원문이 새고 있었다** (PLAN_56 Phase 4 실측). 라벨은 `요약 발송
 *    주기` 로 옮겨 놓고 값은 `daily_09` 를 그대로 찍었다 — 시연 화면에 영문 키가
 *    박히는 그 모양이다. 라벨만 번역하고 값을 두면 절반만 고친 것이다.
 *
 * 🔒 목표·허용·금지는 이미 사람 말이라 손대면 오히려 뜻이 준다.
 */
function diffText(key: string, value: unknown): string {
  if (key === 'policy_refs' && Array.isArray(value)) {
    return value.map((item) => policyRefLabel(String(item)).text).join(', ');
  }
  if (key === 'digest_schedule' && Array.isArray(value)) {
    return value.map((item) => digestScheduleLabel(String(item))).join(', ');
  }
  if (key === 'escalation_chain' && Array.isArray(value)) {
    return value.map((item) => escalationRoleLabel(String(item))).join(' → ');
  }
  if ((key === 'thresholds' || key === 'a1_bundle_limits') && isNumberMap(value)) {
    return Object.entries(value)
      .map(([name, amount]) => `${policyLimitLabel(name)} ${policyLimitValue(name, amount)}`)
      .join(' · ');
  }
  return Array.isArray(value) ? value.join(', ') : String(value);
}

/** 🔒 `Object.entries` 를 아무 값에나 부르지 않는다 — 계약이 늘면 배열도 온다. */
function isNumberMap(value: unknown): value is Record<string, number> {
  return (
    typeof value === 'object'
    && value !== null
    && !Array.isArray(value)
    && Object.values(value).every((item) => typeof item === 'number')
  );
}

/** 자율성 → 셀 색. 🔒 좋고 나쁨이 아니라 **누가 결정하나**를 색으로 가른다. */
const AUTONOMY_TONE = { auto: 'policy', approval: 'wait', unset: 'none' } as const;

export function DelegationPolicySurface({
  definition,
  shellOwnsHeading,
}: {
  definition?: SurfaceDefinition;
  /** `AppShell` 이 제목을 그리는 화면 — 본문 `<h1>` 을 빼 중복을 없앤다. */
  shellOwnsHeading?: boolean;
}) {
  const [featureId, setFeatureId] = useState<PolicyFeatureId>('F01');
  const [load, setLoad] = useState<PolicyLoad>({ kind: 'loading' });
  const [goal, setGoal] = useState('');
  const [allowed, setAllowed] = useState('');
  const [forbidden, setForbidden] = useState('');
  const [targetVersion, setTargetVersion] = useState('');
  const [message, setMessage] = useState('');
  const [pending, startTransition] = useTransition();
  const data = load.kind === 'ok' ? load.data : null;

  /**
   * 🔒 **던지지 않는다.** 예전에는 어떤 실패든 `throw` 해서 호출자가 한 문장으로 접었고,
   *    그 문장이 게이트에도 장애에도 *"권한을 확인해 주세요"* 라고 말했다. 이제 실패의
   *    종류가 상태로 남아 화면이 다음 행동을 고를 수 있다.
   *
   * 🔴 **기능별이 아니라 전체를 한 번 부른다** (PLAN_56 Phase 4). 예전에는
   *    `/policies/{featureId}/versions` 를 기능을 바꿀 때마다 다시 불렀고, 그래서
   *    화면이 **한 번에 한 기능**밖에 알지 못했다 — 매트릭스를 그릴 재료가 없었다.
   *    `featureId` 없이 `/v1/manager/policies` 를 부르면 백엔드가 **열 기능을 전부**
   *    컴파일해 돌려준다(실측 2026-08-25: `effective` 10건).
   */
  async function reload(signal?: AbortSignal) {
    const response = await fetch('/api/manager/policies', { cache: 'no-store', signal });
    const payload: unknown = await response.json().catch(() => null);
    setLoad(decidePolicyLoad(response.status, response.ok, payload, featureId));
  }

  useEffect(() => {
    const controller = new AbortController();
    setLoad({ kind: 'loading' });
    setMessage('');
    reload(controller.signal).catch((error: unknown) => {
      // 🔒 취소는 실패가 아니다. 떠날 때 취소되는데 그것을 장애로 그리면 오류가 번쩍인다.
      if (!(error instanceof DOMException && error.name === 'AbortError')) {
        setLoad({ kind: 'unavailable', reason: 'transient' });
      }
    });
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /*
   * 🔒 편집 폼은 **선택한 기능의 현재 값**을 따라간다. 예전에는 기능을 바꿀 때마다
   *    다시 fetch 했기 때문에 이 일이 로드 안에서 함께 일어났다. 요청이 하나가 된 뒤에도
   *    폼이 따라오지 않으면, 기능을 바꿔도 앞 기능의 문장이 남아 **엉뚱한 기능에 저장**된다.
   */
  useEffect(() => {
    if (!data) return;
    const latest = ownVersions(data.versions, featureId).at(-1);
    const effective = data.effective.find((item) => item.feature_id === featureId);
    setGoal(latest?.goal ?? effective?.goal ?? '');
    setAllowed((latest?.allowed_a0_actions ?? []).join(', '));
    setForbidden((latest?.forbidden_actions ?? []).join(', '));
    setTargetVersion(latest ? String(latest.version) : '');
  }, [data, featureId]);

  function save() {
    const latest = ownVersions(data?.versions ?? [], featureId).at(-1);
    startTransition(async () => {
      setMessage('');
      const response = await fetch('/api/manager/policies', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          scope_kind: 'FEATURE',
          feature_id: featureId,
          expected_version: latest?.version ?? 0,
          goal: goal.trim(),
          thresholds: latest?.thresholds ?? {},
          digest_schedule: latest?.digest_schedule ?? [],
          escalation_chain: latest?.escalation_chain ?? [],
          allowed_a0_actions: actions(allowed),
          a1_bundle_limits: latest?.a1_bundle_limits ?? {},
          forbidden_actions: actions(forbidden),
          ...(latest?.retention_days ? { retention_days: latest.retention_days } : {}),
          idempotency_key: `policy:${featureId}:${crypto.randomUUID()}`,
        }),
      });
      if (!response.ok) {
        setMessage(
          policyWriteMessage('save', response.status, await response.json().catch(() => null)),
        );
        return;
      }
      await reload();
      // 🔒 은어를 쓰지 않는다 — 이 문장은 점주가 읽는다(`04-policies` S4-④).
      setMessage('새 정책이 기록되었습니다. 이미 시작된 작업은 예전 정책 그대로 끝납니다.');
    });
  }

  function activate() {
    const versions = ownVersions(data?.versions ?? [], featureId);
    const latestVersion = Math.max(0, ...versions.map((item) => item.version));
    const target = Number(targetVersion);
    if (!Number.isInteger(target) || target < 1 || latestVersion < 1) return;
    startTransition(async () => {
      setMessage('');
      const response = await fetch(`/api/manager/policies/${featureId}/activate`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          target_version: target,
          expected_version: latestVersion,
          idempotency_key: `policy-activate:${featureId}:${crypto.randomUUID()}`,
        }),
      });
      if (!response.ok) {
        setMessage(
          policyWriteMessage('activate', response.status, await response.json().catch(() => null)),
        );
        return;
      }
      await reload();
      setMessage(`v${target} 내용을 그대로 옮겨 새 정책으로 적용했습니다. 지난 기록은 그대로 남습니다.`);
    });
  }

  // 🔒 **요청한 기능의 유효 정책**을 고른다. `effective[0]` 는 목록이 여러 기능을 담을 때
  //    엉뚱한 기능의 정책을 이 기능의 것으로 그린다.
  const effective = data?.effective.find((item) => item.feature_id === featureId);
  const matrix = data ? policyMatrix(data) : [];
  const current = matrix.find((row) => row.featureId === featureId) ?? null;
  const history = data ? policyHistory(data, featureId) : [];
  // 🔴 사슬의 두 링크가 같은 이름(`위임 정책`)이라 상속 관계가 안 읽혔다.
  const chain = data ? policyChain(data, featureId) : [];

  const featurePicker = (
    <div className="field">
      <label htmlFor="policy-feature">기능</label>
      <select
        id="policy-feature"
        value={featureId}
        onChange={(event) => setFeatureId(event.target.value as PolicyFeatureId)}
      >
        {POLICY_FEATURES.map((feature) => (
          <option key={feature} value={feature}>{featureLabel(feature)}</option>
        ))}
      </select>
    </div>
  );

  const header = <SurfaceHero definition={definition} shellOwnsHeading={shellOwnsHeading} />;

  /*
   * 🔴 **여기가 이 Phase 의 요점이다.** 예전에는 `effective` 가 없으면 무조건
   *    *"정책을 불러오는 중입니다"* 였다 — 실패한 뒤에도 영원히. 그리고 실패 문구는
   *    옆 패널 토스트에만 떠서 본문과 서로 다른 사실을 말했다.
   * 🔒 정상이 아닐 때는 **편집 패널을 그리지 않는다.** 기대 version 을 모르는 채 저장하면
   *    CAS 가 무의미해지고, 잠긴 기능에 저장 버튼을 보이는 것은 안내가 아니라 함정이다.
   * 🔒 기능 선택은 **남긴다.** 한 기능이 막혔다고 다른 기능까지 못 보게 되면 막다른 길이다.
   */
  if (load.kind !== 'ok') {
    return (
      <>
        {header}
        {/*
          🔴 **로딩 화면과 완료 화면이 서로 다른 화면이었다** (리뷰 E-03). 로딩 중에는
             기능 선택 `<select>` 가 y=147 에 떠 있고 조작도 가능한데, 자료가 도착하면
             그 위에 표가 통째로 삽입되면서 같은 컨트롤이 **y=1011 로 864px 내려가
             뷰포트 밖**으로 나갔다. 손을 뻗던 사용자의 손가락 아래에서 컨트롤이 사라지고
             그 자리에는 표의 `자세히` 버튼이 들어온다.
          🔒 **CLS 는 이것을 못 본다** — 두 갈래가 다른 위치의 **다른 타입**으로 그려져
             React 가 노드를 버리고 새로 만들기 때문에 `layout-shift` 엔트리가 안 난다
             (실측 `cls: 0`). 표준 지표가 조용하다고 없는 결함이 아니다.
          🔒 그래서 표가 들어갈 자리를 **먼저 잡아 둔다.** 그러면 도착해도 아래 패널이
             제자리에 있다.
        */}
        {load.kind === 'loading' && (
          <div className="policy-matrix-hold" aria-hidden="true">
            <div className="reg-skeleton">
              <div className="reg-skeleton-bar" />
              <div className="reg-skeleton-bar" />
            </div>
          </div>
        )}
        <section className="content-grid">
          <div className="panel">
            {featurePicker}
            {load.kind === 'loading' && <p className="surface-state--busy" role="status" aria-busy="true">정책을 불러오는 중입니다.</p>}
          </div>
        </section>
        {/*
          🔒 **패널 밖에 그린다.** `.deep-state` 의 `transient` 변형은 배경·테두리가
             `.panel` 과 같은 토큰이라(`--panel`·`--line`) 패널 안에 넣으면 상자가 사라져
             보인다 — 이 레포는 *"클래스가 실재해도 그 배경에서 읽히는가"* 를 이미 겪었다.
             다른 심화 화면(`FeatureScreenShell`)도 셸 본문에 직접 그린다.
        */}
        {load.kind !== 'loading' && <DeepSurfaceState load={load} />}
      </>
    );
  }

  return (
    <>
      {header}

      {/*
        🔴 **이 화면은 한 번에 한 기능만 보여 줬다** (PLAN_56 Phase 4). 그런데 점주가
           여기서 묻는 것은 *"이 에이전트가 우리 가게에서 **어디까지** 맘대로 하나"* 이고,
           그 답은 기능 열 개를 **나란히 놓아야** 나온다. 하나씩 열어 열 번 기억하는 것은
           답이 아니다 — 시연에서 대표가 이 표 하나로 판단한다.
      */}
      <PolicyMatrix rows={matrix} selected={featureId} onSelect={setFeatureId} />

      <section className="content-grid">
        <div className="panel">
          {featurePicker}
          {/*
            🔒 `decidePolicyLoad` 가 이 기능의 유효 정책이 있을 때만 `ok` 를 준다. 계약상
               닿지 않는 갈래지만, **닿았을 때 "불러오는 중" 이라고 말하지는 않는다** —
               그 거짓말이 이 화면의 원래 결함이었다.
          */}
          {!effective || !current ? (
            <DeepSurfaceState load={{ kind: 'unavailable', reason: 'transient' }} />
          ) : (
            <>
              <h2>지금 적용 중인 정책</h2>
              <p>{effective.goal}</p>
              {/*
                🔴 **이 세 줄이 UUID·해시·은어였다** (PLAN_55 Phase D · 실측 2026-08-25).
                   이 화면은 점주가 *"이 에이전트가 내 가게에서 뭘 맘대로 할 수 있나"* 를
                   이해하고 바꾸는 자리인데, 가장 긴 세 줄이 읽을 수 없는 값이면 점주는
                   이 화면을 자기 것이 아니라고 판단하고 읽기를 그만둔다.
                🔒 **감추는 것이 아니라 줄이는 것**이다 — 원문은 `title` 로 남는다.
                   지우면 문의·감사·재현에서 지목할 것이 사라진다.
              */}
              <dl className="canary-summary">
                <div>
                  <dt>근거 정책</dt>
                  <dd>
                    {chain.length === 0
                      ? '서버 기본값 (보수적)'
                      : chain.map((ref, index) => (
                          <span key={ref.full} title={ref.full}>
                            {index > 0 ? ' → ' : ''}
                            {ref.text}
                          </span>
                        ))}
                  </dd>
                </div>
                <div><dt>승인 없이 실행 허용</dt><dd>
                  {/* 🔒 내부 식별자를 그대로 찍지 않는다 — 점주가 쓴 문장은 그대로 남는다. */}
                  {effective.allowed_a0_actions.map(policyActionLabel).join(', ') || '없음'}
                </dd></div>
                <div><dt>절대 금지</dt><dd>{effective.forbidden_actions.join(', ') || '없음'}</dd></div>
                {/*
                  🔴 **아래 네 줄이 이 Phase 에서 처음 화면에 뜬다.** 백엔드는 계속
                     보내고 있었고 화면은 *저장 payload 를 되돌려 보낼 때만* 읽었다 —
                     `latest?.thresholds ?? {}`. 읽되 그리지 않는 상태라
                     `contract-coverage` 센서도 "읽음" 으로 셌다(그 센서의 사각지대다).
                */}
                <div>
                  <dt>스스로 정할 수 있는 한도</dt>
                  <dd>
                    {current.limits.length === 0
                      ? '정해 둔 한도가 없습니다'
                      : current.limits.map((limit) => `${limit.label} ${limit.value}`).join(' · ')}
                  </dd>
                </div>
                <div>
                  <dt>보고 주기</dt>
                  <dd>{current.digest.length === 0 ? '정기 보고 없음 (생길 때만 올림)' : current.digest.join(' · ')}</dd>
                </div>
                <div>
                  <dt>보고 순서</dt>
                  <dd>{current.escalation.length === 0 ? '지정 없음' : current.escalation.join(' → ')}</dd>
                </div>
                <div>
                  <dt>기록 보관</dt>
                  <dd>{current.retentionDays === null ? '기본 보관 기간' : `${current.retentionDays}일`}</dd>
                </div>
                <div><dt>권한 회수</dt><dd>{revocationLabel(effective.revocation_epoch)}</dd></div>
                <div>
                  <dt>정책 지문</dt>
                  <dd title={digestLabel(effective.compiled_authorization_digest).full ?? undefined}>
                    {digestLabel(effective.compiled_authorization_digest).text}
                  </dd>
                </div>
              </dl>
              <h3>상속 기본값과 달라진 항목</h3>
              {Object.keys(effective.compiled_diff).length === 0 ? <p>상속받은 기본값을 그대로 씁니다.</p> : (
                <ul>
                  {Object.entries(effective.compiled_diff).map(([key, value]) => (
                    <li key={key}>
                      <strong>{DIFF_LABEL[key] ?? key}</strong>: {diffText(key, value)}
                    </li>
                  ))}
                </ul>
              )}
              <h3>변경 이력 — 덮어쓰지 않고 쌓입니다</h3>
              {history.length === 0 ? <p>이 기능에 저장된 변경이 없습니다.</p> : (
                <ol className="case-timeline">
                  {history.map((entry) => (
                    <li key={entry.version}>
                      <strong>v{entry.version} · {entry.goal}</strong>
                      <span>{entry.at}</span>
                      {/*
                        🔴 **누가 승인했나를 UUID 로 적지 않는다.** `created_by`·
                           `approved_by` 는 actor id 라 점주에게 뜻이 없다. 뜻이 있는 것은
                           *자기 결재였는가* 다 — 그것이 이 화면의 실제 통제다.
                        🔒 지문은 이력에서도 줄인다. 64자 해시가 줄마다 붙으면 이력 자체가
                           안 읽히고, 이력은 *"언제 무엇이 바뀌었나"* 를 보는 자리다.
                      */}
                      <span className="reg-hint">
                        {entry.scope} · {entry.approval} · {entry.supersedes} · {entry.expires}
                      </span>
                      <small title={digestLabel(entry.hash).full ?? undefined}>
                        {digestLabel(entry.hash).text}
                      </small>
                    </li>
                  ))}
                </ol>
              )}
            </>
          )}
        </div>
        <aside className="panel action-panel">
          <h2>{featureLabel(featureId)} 정책 새로 저장</h2>
          <div className="field">
            <label htmlFor="policy-goal">운영 목표</label>
            <textarea id="policy-goal" rows={4} value={goal} onChange={(event) => setGoal(event.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="policy-allowed">승인 없이 실행 허용 (쉼표 구분)</label>
            <input id="policy-allowed" value={allowed} onChange={(event) => setAllowed(event.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="policy-forbidden">절대 금지 (쉼표 구분)</label>
            <input id="policy-forbidden" value={forbidden} onChange={(event) => setForbidden(event.target.value)} />
          </div>
          <button className="button primary" disabled={pending || !data || !goal.trim()} onClick={save}>
            {pending ? '저장 중…' : '새 정책 저장'}
          </button>
          <div className="field">
            <label htmlFor="policy-activate-version">이전 정책으로 되돌리기</label>
            <select
              id="policy-activate-version"
              value={targetVersion}
              onChange={(event) => setTargetVersion(event.target.value)}
              disabled={pending || history.length === 0}
            >
              {history.map((entry) => (
                <option key={entry.version} value={entry.version}>v{entry.version} · {entry.goal}</option>
              ))}
            </select>
          </div>
          <button className="button secondary" disabled={pending || !targetVersion} onClick={activate}>
            선택한 정책을 다시 적용
          </button>
          <div className="guardrail">자동 학습이나 반복 승인만으로는 이 정책이 바뀌지 않습니다. 금지가 허용보다 항상 우선합니다.</div>
          {message && <div className="toast" role="status">{message}</div>}
        </aside>
      </section>
    </>
  );
}

/**
 * 기능 10종 × 자율성 매트릭스.
 *
 * 🔒 **한 줄도 빠지지 않는다.** 정책이 없는 기능이 목록에서 사라지면 그 부재가 아무 말도
 *    하지 않는다 — 사라진 줄은 "괜찮다" 처럼 읽힌다. `policyMatrix` 가 항상 열 줄을 준다.
 */
function PolicyMatrix({
  rows,
  selected,
  onSelect,
}: {
  rows: readonly PolicyMatrixRow[];
  selected: PolicyFeatureId;
  onSelect: (feature: PolicyFeatureId) => void;
}) {
  return (
    <section className="policy-matrix" aria-labelledby="policy-matrix-title">
      <h2 id="policy-matrix-title">기능별 자동 처리 권한</h2>
      <DataTable
        caption="기능별 자동 처리 권한"
        /*
          🔴 **일곱 열은 1280px 에서 짓눌렸다** (실측 2026-08-25: `보고` 칸이
             58×117px — 글자가 세로로 쌓였다). 열 폭을 지정해도 표가 좁아지면
             자동 열이 먼저 무너지고, 그 결과는 오류가 아니라 **읽을 수 없는 표**다.
          🔒 그래서 매트릭스는 *"어디까지 자동인가"* 한 질문만 답한다. 한도·보고·
             보관은 아래 상세가 맡는다 — 한 표에 다 넣으려다 아무것도 안 읽히는 것보다
             낫다. `08-legibility` 의 `policies` 2건이 이 결정을 고정한다.
        */
        columns={[
          { key: 'feature', header: '기능', width: '160px' },
          { key: 'autonomy', header: '자동 처리', width: '176px' },
          { key: 'allowed', header: '승인 없이 실행 허용' },
          { key: 'forbidden', header: '절대 금지' },
          // 🔴 `자세히` 10개가 375·768px 에서 가로 스크롤 너머였다(보이는 끝 355 vs 920,
          //    리뷰 C-05). 표는 5열 912px 이고 이 버튼이 각 행의 유일한 입구다.
          { key: 'act', header: '', align: 'right', width: '96px', sticky: 'right' },
        ]}
        rows={rows.map((row) => ({
          id: row.featureId,
          selected: row.featureId === selected,
          cells: {
            feature: <b>{row.label}</b>,
            autonomy: (
              <HeatCell
                tone={AUTONOMY_TONE[row.autonomy]}
                label={row.autonomyLabel}
                /* 🔒 물려받았는지 따로 정했는지가 이 화면의 두 번째 질문이다. */
                note={row.autonomy === 'unset' ? undefined : row.own ? '따로 정함' : '기본값 상속'}
              />
            ),
            allowed: row.allowed.length === 0 ? '없음' : row.allowed.join(', '),
            forbidden: row.forbidden.length === 0 ? '없음' : row.forbidden.join(', '),
            act: (
              <span className="tbl-act">
                {/* 🔒 보이는 글자는 `자세히` 로 둔다 — 열 폭이 그것을 요구한다.
                    접근 이름만 행의 주어로 늘린다(리뷰 A-21). */}
                <button
                  type="button"
                  className="button secondary"
                  aria-label={`${row.label} 자동 처리 권한 자세히`}
                  onClick={() => onSelect(row.featureId)}
                >
                  자세히
                </button>
              </span>
            ),
          },
        }))}
      />
      <p className="reg-hint">
        &lsquo;아직 정해지지 않음&rsquo;은 제한이 없다는 뜻이 아닙니다. 정해진 것이 없으면 실행하지 않습니다.
      </p>
    </section>
  );
}

/** 이 기능 **전용** 정책만, 버전 오름차순. 🔒 정렬을 고정해야 `.at(-1)` 이 최신이다. */
function ownVersions(
  versions: readonly DelegationPolicyVersion[],
  featureId: PolicyFeatureId,
): DelegationPolicyVersion[] {
  return versions
    .filter(
      (item) =>
        item.scope_kind === 'FEATURE' && item.feature_id === featureId && item.store_id === null,
    )
    .slice()
    .sort((left, right) => left.version - right.version);
}
