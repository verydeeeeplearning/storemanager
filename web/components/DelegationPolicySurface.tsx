'use client';

import { useEffect, useState, useTransition } from 'react';

import { DeepSurfaceState } from '@/components/DeepSurfaceState';
import {
  decidePolicyLoad,
  policyWriteMessage,
  type PolicyLoad,
} from '@/lib/delegation-policy-load';
import { featureLabel } from '@/lib/entitlements';
import type { SurfaceDefinition } from '@/lib/surfaces';

const features = [
  'F01', 'F02', 'F03', 'F04', 'F05', 'F06', 'F07', 'F08', 'F09', 'F10',
] as const;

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

export function DelegationPolicySurface({ definition }: { definition?: SurfaceDefinition }) {
  const [featureId, setFeatureId] = useState<(typeof features)[number]>('F01');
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
   */
  async function reload(signal?: AbortSignal) {
    const response = await fetch(`/api/manager/policies/${featureId}/versions`, {
      cache: 'no-store', signal,
    });
    const payload: unknown = await response.json().catch(() => null);
    const next = decidePolicyLoad(response.status, response.ok, payload, featureId);
    setLoad(next);
    if (next.kind !== 'ok') return;
    const latest = next.data.versions.find((item) => (
      item.scope_kind === 'FEATURE' && item.feature_id === featureId && item.store_id === null
    ));
    const effective = next.data.effective.find((item) => item.feature_id === featureId);
    setGoal(latest?.goal ?? effective?.goal ?? 'Ask before acting; report only verified exceptions.');
    setAllowed((latest?.allowed_a0_actions ?? []).join(', '));
    setForbidden((latest?.forbidden_actions ?? []).join(', '));
    setTargetVersion(latest ? String(latest.version) : '');
  }

  useEffect(() => {
    const controller = new AbortController();
    setLoad({ kind: 'loading' });
    setMessage('');
    reload(controller.signal).catch((error: unknown) => {
      // 🔒 취소는 실패가 아니다. 기능을 바꿀 때마다 앞 요청이 취소되는데, 그것을 장애로
      //    그리면 화면이 전환할 때마다 오류를 번쩍인다.
      if (!(error instanceof DOMException && error.name === 'AbortError')) {
        setLoad({ kind: 'unavailable', reason: 'transient' });
      }
    });
    return () => controller.abort();
  }, [featureId]);

  function save() {
    const latest = data?.versions.find((item) => (
      item.scope_kind === 'FEATURE' && item.feature_id === featureId && item.store_id === null
    ));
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
      setMessage('새 policy version이 저장되었습니다. 이미 생성된 run은 기존 snapshot을 유지합니다.');
    });
  }

  function activate() {
    const versions = (data?.versions ?? []).filter((item) => (
      item.scope_kind === 'FEATURE' && item.feature_id === featureId && item.store_id === null
    ));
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
      setMessage(`v${target} 내용을 복사한 새 활성 version을 기록했습니다. 기존 이력은 변경하지 않았습니다.`);
    });
  }

  // 🔒 **요청한 기능의 유효 정책**을 고른다. `effective[0]` 는 목록이 여러 기능을 담을 때
  //    엉뚱한 기능의 정책을 이 기능의 것으로 그린다.
  const effective = data?.effective.find((item) => item.feature_id === featureId);
  const featureVersions = (data?.versions ?? []).filter((item) => (
    item.scope_kind === 'FEATURE' && item.feature_id === featureId && item.store_id === null
  ));

  const featurePicker = (
    <div className="field">
      <label htmlFor="policy-feature">기능</label>
      <select
        id="policy-feature"
        value={featureId}
        onChange={(event) => setFeatureId(event.target.value as (typeof features)[number])}
      >
        {features.map((feature) => (
          <option key={feature} value={feature}>{featureLabel(feature)}</option>
        ))}
      </select>
    </div>
  );

  const header = definition && (
    <section className="hero">
      <p className="eyebrow">{definition.eyebrow}</p>
      <h1>{definition.title}</h1>
      <p className="hero-summary">{definition.summary}</p>
    </section>
  );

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
        <section className="content-grid">
          <div className="panel">
            {featurePicker}
            {load.kind === 'loading' && <p role="status">정책을 불러오는 중입니다.</p>}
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
      <section className="content-grid">
        <div className="panel">
          {featurePicker}
          {/*
            🔒 `decidePolicyLoad` 가 이 기능의 유효 정책이 있을 때만 `ok` 를 준다. 계약상
               닿지 않는 갈래지만, **닿았을 때 "불러오는 중" 이라고 말하지는 않는다** —
               그 거짓말이 이 화면의 원래 결함이었다.
          */}
          {!effective ? (
            <DeepSurfaceState load={{ kind: 'unavailable', reason: 'transient' }} />
          ) : (
            <>
              <h2>지금 적용 중인 정책</h2>
              <p>{effective.goal}</p>
              <dl className="canary-summary">
                <div><dt>근거 정책</dt><dd>{effective.policy_refs.join(' → ') || '서버 기본값 (보수적)'}</dd></div>
                <div><dt>승인 없이 실행 허용</dt><dd>{effective.allowed_a0_actions.join(', ') || '없음'}</dd></div>
                <div><dt>절대 금지</dt><dd>{effective.forbidden_actions.join(', ') || '없음'}</dd></div>
                <div><dt>권한 회수 차수</dt><dd>{effective.revocation_epoch}</dd></div>
                <div><dt>정책 지문</dt><dd>{effective.compiled_authorization_digest}</dd></div>
              </dl>
              <h3>상속 기본값과 달라진 항목</h3>
              {Object.keys(effective.compiled_diff).length === 0 ? <p>상속받은 기본값을 그대로 씁니다.</p> : (
                <ul>
                  {Object.entries(effective.compiled_diff).map(([key, value]) => (
                    <li key={key}>
                      <strong>{DIFF_LABEL[key] ?? key}</strong>:{' '}
                      {Array.isArray(value) ? value.join(', ') : String(value)}
                    </li>
                  ))}
                </ul>
              )}
              <h3>변경 이력 — 덮어쓰지 않고 쌓입니다</h3>
              {featureVersions.length === 0 ? <p>이 기능에 저장된 변경이 없습니다.</p> : (
                <ol className="case-timeline">
                  {featureVersions.map((version) => (
                    <li key={version.version}>
                      <strong>v{version.version} · {version.goal}</strong>
                      <span>{new Date(version.effective_from).toLocaleString('ko-KR', { timeZone: 'Asia/Seoul' })}</span>
                      <small>{version.canonical_hash}</small>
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
              disabled={pending || featureVersions.length === 0}
            >
              {featureVersions.map((version) => (
                <option key={version.version} value={version.version}>v{version.version} · {version.goal}</option>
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
