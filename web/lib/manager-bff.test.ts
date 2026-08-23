import { describe, expect, it, vi } from 'vitest';

import {
  managerApiBase,
  managerCaseId,
  managerCaseCommandMutation,
  managerCaseMutation,
  managerCaseQuery,
  grantMatchQuery,
  grantOpportunityId,
  attendanceExceptionQuery,
  customerCaseQuery,
  delegationPolicyMutation,
  delegationPolicyActivationMutation,
  delegationPolicyQuery,
  incidentQuery,
  managerStoreId,
  managerTimeoutMs,
  featureMutation,
  proxyManagerGet,
  proxyManagerJson,
  proxyManagerPatch,
  storeDateQuery,
  storeMonthQuery,
  storeRangeQuery,
} from './manager-bff';

const signal = new AbortController().signal;

describe('manager BFF boundary', () => {
  it('allowlists API origins, store scope, and timeout bounds', () => {
    expect(managerApiBase('https://api.example.com/')).toBe('https://api.example.com');
    expect(managerApiBase('file:///secret')).toBeNull();
    expect(managerApiBase('https://user:pass@example.com')).toBeNull();
    expect(managerStoreId(new URLSearchParams())).toBeUndefined();
    expect(managerStoreId(new URLSearchParams('storeId=not-a-uuid'))).toBeNull();
    expect(managerStoreId(new URLSearchParams('storeId=a&storeId=b'))).toBeNull();
    expect(managerTimeoutMs('999')).toBe(5000);
    expect(managerTimeoutMs('15000')).toBe(15_000);
  });

  it('forwards only the verified bearer and allowlisted store query', async () => {
    const fetchImpl = vi.fn(
      async (_input: RequestInfo | URL, _init?: RequestInit) =>
        new Response(JSON.stringify({ status: 'ok', briefing: { decision_items: [] } }), {
          status: 200,
          headers: { 'content-type': 'application/json' },
        }),
    );
    const response = await proxyManagerGet({
      accessToken: 'verified-token',
      apiUrl: 'https://api.example.com',
      path: '/v1/manager/briefings/today',
      requestSignal: signal,
      searchParams: new URLSearchParams(
        'storeId=AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA&tenantId=attacker',
      ),
      fetchImpl,
    });

    expect(response.status).toBe(200);
    const [url, init] = fetchImpl.mock.calls[0];
    expect(String(url)).toBe(
      'https://api.example.com/v1/manager/briefings/today?storeId=aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
    );
    expect(init?.headers).toEqual({ authorization: 'Bearer verified-token' });
    expect(init?.cache).toBe('no-store');
  });

  it('never forwards raw upstream errors or trace values outside the allowlist', async () => {
    const response = await proxyManagerGet({
      accessToken: 'verified-token',
      apiUrl: 'https://api.example.com',
      path: '/v1/manager/briefings/today',
      requestSignal: signal,
      fetchImpl: vi.fn(async () =>
        new Response(JSON.stringify({ detail: 'secret vendor payload cred://key' }), {
          status: 500,
          headers: {
            'content-type': 'application/json',
            'x-trace-ref': 'unsafe trace value',
          },
        }),
      ),
    });

    expect(response.status).toBe(502);
    const text = await response.text();
    expect(text).not.toContain('secret vendor payload');
    expect(text).not.toContain('cred://');
    expect(JSON.parse(text).trace_ref).toBeNull();
  });

  /**
   * 기능 게이트(503 `feature_disabled`)는 **재시도 대상이 아니다**.
   *
   * 🔒 플래그가 꺼진 기능은 다시 조회해도 열리지 않는다. 일반 503 으로 접어 버리면
   *    "잠시 후 다시 조회해 주세요"가 나가고, 그 "잠시 후"는 오지 않는다.
   */
  const gateResponse = (body: unknown) =>
    new Response(JSON.stringify(body), {
      status: 503,
      headers: { 'content-type': 'application/json' },
    });

  const proxyWith = (body: unknown) =>
    proxyManagerGet({
      accessToken: 'verified-token',
      apiUrl: 'https://api.example.com',
      path: '/v1/schedules',
      requestSignal: signal,
      fetchImpl: vi.fn(async () => gateResponse(body)),
    });

  it('feature_disabled 503 을 재시도 불가 게이트로 옮긴다', async () => {
    const response = await proxyWith({
      detail: 'feature_disabled',
      featureFlag: 'F03_SCHEDULE_CYCLES',
    });

    expect(response.status).toBe(503);
    const payload = await response.json();
    expect(payload.code).toBe('manager_upstream_feature_disabled');
    expect(payload.retryable).toBe(false);
    expect(payload.featureFlag).toBe('F03_SCHEDULE_CYCLES');
    expect(payload.next_safe_action).not.toContain('잠시 후');
  });

  it('게이트가 아닌 503 은 종전대로 재시도 가능이다', async () => {
    // 🔒 positive control — 503 전체를 게이트로 접지 않았음을 확인한다.
    const response = await proxyWith({ detail: 'upstream busy' });

    expect(response.status).toBe(503);
    const payload = await response.json();
    expect(payload.code).toBe('manager_upstream_503');
    expect(payload.retryable).toBe(true);
  });

  it('모르는 플래그 이름은 버리고 게이트 사실만 남긴다', async () => {
    const response = await proxyWith({
      detail: 'feature_disabled',
      featureFlag: 'F99_NOT_IN_VOCABULARY',
    });

    const payload = await response.json();
    expect(payload.code).toBe('manager_upstream_feature_disabled');
    expect(payload.featureFlag).toBeNull();
  });

  it('게이트 응답에서도 upstream 본문을 흘려보내지 않는다', async () => {
    const response = await proxyWith({
      detail: 'feature_disabled',
      featureFlag: 'F03_SCHEDULE_CYCLES',
      hint: 'internal cred://leak',
    });

    expect(await response.text()).not.toContain('cred://');
  });

  describe('영구 실패에 재시도를 권하지 않는다', () => {
    // 🔒 로컬 관통 스모크에서 드러났다 — 위조 토큰으로 실 백엔드를 부르니 401 이 돌아왔고,
    //    BFF 가 `retryable:false` 를 달면서 본문에는 "잠시 후 다시 조회해 주세요"를 실었다.
    //    두 신호가 서로 반대다. 그리고 세션 만료는 다시 조회해서 풀리지 않는다.
    const withStatus = (status: number) =>
      proxyManagerGet({
        accessToken: 'verified-token',
        apiUrl: 'https://api.example.com',
        path: '/v1/manager/cases',
        requestSignal: signal,
        fetchImpl: vi.fn(
          async () =>
            new Response(JSON.stringify({ detail: 'nope' }), {
              status,
              headers: { 'content-type': 'application/json' },
            }),
        ),
      });

    it('401 은 재조회가 아니라 재로그인으로 안내한다', async () => {
      const payload = await (await withStatus(401)).json();

      expect(payload.retryable).toBe(false);
      expect(payload.next_safe_action).not.toContain('잠시 후');
      expect(payload.next_safe_action).toContain('로그인');
    });

    it('404 는 사라진 자원이므로 재조회를 권하지 않는다', async () => {
      const payload = await (await withStatus(404)).json();

      expect(payload.retryable).toBe(false);
      expect(payload.next_safe_action).not.toContain('잠시 후');
    });

    it('429 는 여전히 잠시 후 재시도다', async () => {
      // 🔒 positive control — 재시도 안내를 전부 걷어낸 것이 아님을 확인한다.
      const payload = await (await withStatus(429)).json();

      expect(payload.retryable).toBe(true);
      expect(payload.next_safe_action).toContain('잠시 후');
    });
  });

  it('rejects malformed store scope before calling upstream', async () => {
    const fetchImpl = vi.fn();
    const response = await proxyManagerGet({
      accessToken: 'verified-token',
      apiUrl: 'https://api.example.com',
      path: '/v1/manager/briefings/today',
      requestSignal: signal,
      searchParams: new URLSearchParams('storeId=../../tenant-b'),
      fetchImpl,
    });

    expect(response.status).toBe(400);
    expect(fetchImpl).not.toHaveBeenCalled();
  });

  it('validates case ids, filters, and exact CAS mutation bodies', () => {
    const caseId = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
    expect(managerCaseId(caseId.toUpperCase())).toBe(caseId);
    expect(managerCaseId('../tenant-b')).toBeNull();
    expect(managerCaseQuery(new URLSearchParams('featureId=F08&state=assessing&limit=25')))
      .toEqual({ featureId: 'F08', state: 'assessing', limit: '25' });
    expect(managerCaseQuery(new URLSearchParams('state=unknown'))).toBeNull();
    expect(
      managerCaseMutation({
        expected_case_version: 2,
        idempotency_key: 'case-command-1',
        actor_intent: 'take over',
        client_observed_at: '2026-07-14T02:00:00+09:00',
      }),
    ).not.toBeNull();
    expect(
      managerCaseMutation({
        expected_case_version: 2,
        idempotency_key: 'case-command-1',
        actor_intent: 'take over',
        client_observed_at: '2026-07-14T02:00:00+09:00',
        tenant_id: 'attacker',
      }),
    ).toBeNull();
    const common = {
      expected_case_version: 2,
      idempotency_key: 'case-command-2',
      actor_intent: 'assign a scoped manager',
      client_observed_at: '2026-07-14T02:00:00+09:00',
    };
    expect(managerCaseCommandMutation('assign', { ...common, assignee_ref: 'manager-1' }))
      .not.toBeNull();
    expect(managerCaseCommandMutation('assign', { ...common, assignee_ref: 'manager-1', role: 'owner' }))
      .toBeNull();
    expect(managerCaseCommandMutation('reopen', {
      ...common, reopen_signal: 'human_dispute', evidence_ref: 'evidence:dispute:1',
    })).not.toBeNull();
    expect(managerCaseCommandMutation('manual-result', {
      ...common, result: 'performed', human_attestation_ref: 'attestation:manager:1',
      evidence_refs: ['evidence:manual:1'],
    })).not.toBeNull();
    expect(managerCaseCommandMutation('manual-result', {
      ...common, result: 'performed', human_attestation_ref: 'receipt:provider:1',
      evidence_refs: [],
    })).toBeNull();
    expect(managerCaseCommandMutation('revise-plan', {
      ...common, superseded_plan_ref: 'plan:case:v1', replacement_plan_ref: 'plan:case:v2',
      evidence_refs: ['evidence:revision:1'],
    })).not.toBeNull();
    expect(managerCaseCommandMutation('revise-plan', {
      ...common, superseded_plan_ref: 'grant:42', replacement_plan_ref: 'plan:case:v2',
      evidence_refs: [],
    })).toBeNull();
    expect(managerCaseCommandMutation('resume-monitoring', {
      ...common, monitoring_ref: 'monitoring:case:after-takeover',
      next_check_at: '2026-07-14T03:00:00+09:00', evidence_refs: ['evidence:stop:1'],
    })).not.toBeNull();
    expect(managerCaseCommandMutation('resume-monitoring', {
      ...common, monitoring_ref: 'run:new-effect',
      next_check_at: '2026-07-14T03:00:00+09:00', evidence_refs: [], outbox_ref: 'forged',
    })).toBeNull();
  });

  it('accepts only purpose-bound redacted customer fact responses', () => {
    const body = {
      expectedVersion: 3,
      factRequestRef: 'fact-request:request-1',
      redactedValueRef: 'redacted:fact-value:request-1',
      redactedEvidenceRefs: ['redacted:fact-evidence:request-1'],
      idempotencyKey: 'fact-response-1',
      occurredAt: '2026-07-14T09:05:00+09:00',
    };
    expect(featureMutation('customer-fact-response', body)).toEqual(body);
    expect(featureMutation('customer-fact-response', { ...body, rawValue: 'secret' }))
      .toBeNull();
    expect(featureMutation('customer-fact-response', {
      ...body,
      redactedEvidenceRefs: ['evidence:raw-upload'],
    })).toBeNull();
  });

  it('validates delegation policy scope, CAS, and strips query authority', () => {
    const store = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
    expect(delegationPolicyQuery(
      new URLSearchParams(`storeId=${store}&featureId=F10&tenantId=attacker`),
    )).toEqual({ storeId: store, featureId: 'F10' });
    const body = {
      scope_kind: 'FEATURE', feature_id: 'F10', expected_version: 0,
      goal: 'Draft only', thresholds: {}, digest_schedule: [], escalation_chain: ['owner'],
      allowed_a0_actions: ['draft_campaign'], a1_bundle_limits: {},
      forbidden_actions: ['external_notify'], idempotency_key: 'policy-feature-1',
    };
    expect(delegationPolicyMutation(body)).toEqual(body);
    expect(delegationPolicyMutation({ ...body, store_id: store })).toBeNull();
    expect(delegationPolicyMutation({ ...body, tenant_id: 'attacker' })).toBeNull();
    expect(delegationPolicyActivationMutation({
      target_version: 2, expected_version: 2, idempotency_key: 'activate-policy-2',
    })).not.toBeNull();
    expect(delegationPolicyActivationMutation({
      target_version: 2, expected_version: 2, idempotency_key: 'activate-policy-2', role: 'owner',
    })).toBeNull();
  });

  it('builds grant queries from an allowlisted store and eligibility status', () => {
    const opportunityId = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
    expect(grantOpportunityId(opportunityId.toUpperCase())).toBe(opportunityId);
    expect(grantOpportunityId('../tenant-b')).toBeNull();
    expect(
      grantMatchQuery(
        new URLSearchParams(
          'storeId=AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA&status=unknown&tenantId=attacker',
        ),
      ),
    ).toEqual({ store_id: opportunityId, status: 'unknown' });
    expect(grantMatchQuery(new URLSearchParams('status=pass'))).toBeNull();
    expect(
      grantMatchQuery(
        new URLSearchParams(
          'storeId=aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa&status=qualified',
        ),
      ),
    ).toBeNull();
  });

  it('normalizes bounded feature read queries without forwarding client authority', () => {
    const store = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
    expect(storeDateQuery(new URLSearchParams(`storeId=${store}&date=2026-07-14&role=owner`)))
      .toEqual({ store_id: store, date: '2026-07-14' });
    expect(storeDateQuery(new URLSearchParams(`storeId=${store}&date=2026-02-30`))).toBeNull();
    expect(storeMonthQuery(new URLSearchParams(`storeId=${store}&month=2026-07`)))
      .toEqual({ store_id: store, month: '2026-07' });
    expect(
      attendanceExceptionQuery(
        new URLSearchParams(`storeId=${store}&dateFrom=2026-07-01&dateTo=2026-07-14`),
      ),
    ).toEqual({ store_id: store, date_from: '2026-07-01', date_to: '2026-07-14' });
    expect(customerCaseQuery(new URLSearchParams(`storeId=${store}&state=reopened`)))
      .toEqual({ storeId: store, state: 'reopened' });
    expect(customerCaseQuery(new URLSearchParams(`storeId=${store}&state=published`)))
      .toBeNull();
    expect(incidentQuery(new URLSearchParams(`storeId=${store}&state=needs_takeover`)))
      .toEqual({ storeId: store, state: 'needs_takeover' });
    expect(incidentQuery(new URLSearchParams(`storeId=${store}&state=safe`))).toBeNull();
    expect(storeRangeQuery(new URLSearchParams(`storeId=${store}&dateFrom=2026-07-13&dateTo=2026-07-19&actor=forged`)))
      .toEqual({ store_id: store, date_from: '2026-07-13', date_to: '2026-07-19' });
    expect(storeRangeQuery(new URLSearchParams(`storeId=${store}&dateFrom=2026-01-01&dateTo=2026-07-19`)))
      .toBeNull();
  });

  it('accepts only exact feature mutation bodies and rejects browser authority', () => {
    const version = { expectedVersion: 2, reasonRef: 'reason:manager-review' };
    expect(featureMutation('operation-waive', version)).toEqual(version);
    expect(featureMutation('operation-waive', { ...version, tenantId: 'tenant-b' })).toBeNull();

    const dossier = {
      store_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      expected_source_version: 'a'.repeat(64),
      goal_ref: 'goal:prepare-only',
      consent_ref: 'consent:aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      retention_until: '2026-08-14T00:00:00+09:00',
      missing_fact_fields: ['employee_count'],
      document_candidates: [],
      idempotency_key: 'dossier-create-1',
    };
    expect(featureMutation('dossier-create', dossier)).toEqual(dossier);
    expect(featureMutation('dossier-create', { ...dossier, role: 'owner' })).toBeNull();

    const campaign = {
      campaign_id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', expected_version: 0,
      template_version: 'reviewed-v1', message_body: '오늘 10% 혜택',
      offer: {
        benefit_type: 'percent_discount', benefit_value: 10, message_fact_token: '10%',
        menu_scope: ['menu:latte'], inventory_cap: 20,
        valid_from: '2026-07-14T08:00:00+09:00', valid_until: '2026-07-15T08:00:00+09:00',
        budget_cap_krw: 50000, margin_floor_rate: 0.2,
      },
      scheduled_at: '2026-07-14T15:00:00+09:00', expected_cost_krw: 1000,
      status: 'preview', idempotency_key: 'campaign-plan-1',
    };
    expect(featureMutation('campaign-plan', campaign)).toEqual(campaign);
    expect(featureMutation('campaign-plan', { ...campaign, actorId: 'forged' })).toBeNull();
  });

  it('forwards a validated JSON mutation without client authority headers', async () => {
    const fetchImpl = vi.fn(
      async (_input: RequestInfo | URL, _init?: RequestInit) =>
        new Response(JSON.stringify({ lifecycle: 'cancelled' }), {
          status: 200,
          headers: { 'content-type': 'application/json' },
        }),
    );
    const body = {
      expected_case_version: 1,
      idempotency_key: 'case-stop-1',
      actor_intent: 'stop',
      client_observed_at: '2026-07-14T02:00:00Z',
    };

    const response = await proxyManagerJson({
      accessToken: 'verified-token',
      apiUrl: 'https://api.example.com',
      path: '/v1/manager/cases/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa/stop',
      requestSignal: signal,
      body,
      fetchImpl,
    });

    expect(response.status).toBe(200);
    const [, init] = fetchImpl.mock.calls[0];
    expect(init?.method).toBe('POST');
    expect(init?.headers).toEqual({
      authorization: 'Bearer verified-token',
      'content-type': 'application/json',
    });
    expect(init?.body).toBe(JSON.stringify(body));
  });

  /**
   * PLAN_54 C5 Phase 6 — 이 레포에서 BFF 를 통과하는 **첫 `PATCH`**.
   *
   * 🔴 그전까지 `proxyManager` 가 `'GET' | 'POST'` 뿐이라 백엔드의 비-POST 쓰기 7개는
   *    통과할 길 자체가 없었다. 열면서 본문 인코딩 조건도 함께 고쳐야 했다 —
   *    `method === 'POST'` 로 두면 **PATCH 의 본문이 조용히 사라지고**, 상류는 빈 본문을
   *    422 로 돌려주는데 화면에는 일반 오류만 뜬다.
   */
  it('PATCH 도 본문을 실어 보낸다 — 메서드가 늘 때 조용히 빠지지 않는다', async () => {
    const fetchImpl = vi.fn(
      async (_input: RequestInfo | URL, _init?: RequestInit) =>
        new Response(JSON.stringify({ status: 'updated' }), {
          status: 200,
          headers: { 'content-type': 'application/json' },
        }),
    );
    const body = { status: 'in_progress' };

    const response = await proxyManagerPatch({
      accessToken: 'verified-token',
      apiUrl: 'https://api.example.com',
      path: '/v1/staff-tasks/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      requestSignal: signal,
      body,
      fetchImpl,
    });

    expect(response.status).toBe(200);
    const [url, init] = fetchImpl.mock.calls[0];
    expect(String(url)).toBe(
      'https://api.example.com/v1/staff-tasks/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
    );
    expect(init?.method).toBe('PATCH');
    // 🔒 이 두 줄이 핵심이다 — 본문이 비면 상류가 422 를 내고 원인은 화면에 안 보인다.
    expect(init?.body).toBe(JSON.stringify(body));
    expect(init?.headers).toEqual({
      authorization: 'Bearer verified-token',
      'content-type': 'application/json',
    });
  });

  it('🔒 GET 은 여전히 본문을 만들지 않는다 — 넓힌 조건이 반대쪽을 망치지 않았다', async () => {
    const fetchImpl = vi.fn(
      async (_input: RequestInfo | URL, _init?: RequestInit) =>
        new Response(JSON.stringify({ status: 'ok' }), {
          status: 200,
          headers: { 'content-type': 'application/json' },
        }),
    );

    await proxyManagerGet({
      accessToken: 'verified-token',
      apiUrl: 'https://api.example.com',
      path: '/v1/staff-tasks',
      requestSignal: signal,
      fetchImpl,
    });

    const [, init] = fetchImpl.mock.calls[0];
    expect(init?.body).toBeUndefined();
    expect(init?.headers).toEqual({ authorization: 'Bearer verified-token' });
  });
});
