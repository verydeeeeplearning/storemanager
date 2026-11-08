import { describe, expect, it, vi } from 'vitest';

import {
  managerApiBase,
  managerCaseId,
  managerCaseCommandMutation,
  grantMatchQuery,
  grantOpportunityId,
  attendanceExceptionQuery,
  customerCaseQuery,
  delegationPolicyMutation,
  delegationPolicyActivationMutation,
  delegationPolicyQuery,
  incidentQuery,
  managerSkuToken,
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

describe('준비실 실제 사실 답변', () => {
  const body = { expected_version: 1, idempotency_key: 'facts-1',
    answers: [{ field: 'annual_revenue_krw', value: '9007199254740993' }, { field: 'employee_count', value: '4' }] };
  it('큰 금액 문자열과 멱등 키를 그대로 통과시킨다', () => {
    expect(featureMutation('dossier-answers', body)).toEqual(body);
  });
  it('키 없는 실제 값과 원본 참조가 섞인 답변을 거절한다', () => {
    expect(featureMutation('dossier-answers', { expected_version: 1, answers: body.answers })).toBeNull();
    expect(featureMutation('dossier-answers', { ...body, answers: [body.answers[0],
      { field: 'employee_count', safe_fact_ref: 'safe-fact:old', source_sha256: 'a'.repeat(64) }] })).toBeNull();
    expect(featureMutation('dossier-answers', { ...body, answers: [{ field: 'employee_count', value: true }] })).toBeNull();
  });
});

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

  it('🔒 session evidence never carries a judgment or a confidence from the browser', () => {
    const photo = {
      expectedVersion: 3,
      evidenceRef: 'manual-check:aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      kind: 'photo',
      targetStatus: 'uncertain',
      deterministicCheckRefs: [],
      purpose: 'operation_evidence',
    };
    // 사진은 서버가 보관한 해시·시각을 쓰므로 둘 없이 통과한다.
    expect(featureMutation('operation-evidence', photo)).toEqual(photo);
    expect(featureMutation('operation-evidence', { ...photo, visionConfidence: 0.95 })).toBeNull();
    expect(featureMutation('operation-evidence', { ...photo, visionJudgmentRef: 'vision:made-up' })).toBeNull();
    expect(
      featureMutation('operation-evidence', {
        ...photo,
        kind: 'acknowledgment',
        observedAt: '2026-07-14T09:00:00+09:00',
        contentSha256: 'b'.repeat(64),
      }),
    ).not.toBeNull();
  });

  it('🔒 a photo decision carries only the manager verdict, a note and a key', () => {
    const decision = {
      expectedVersion: 4,
      evidenceRef: 'manual-check:aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      decision: 'pass',
      idempotencyKey: 'decision-0001',
    };
    expect(featureMutation('operation-evidence-decision', decision)).toEqual(decision);
    expect(featureMutation('operation-evidence-decision', { ...decision, note: '온도계가 읽힙니다.' }))
      .not.toBeNull();
    expect(featureMutation('operation-evidence-decision', { ...decision, decision: 'approved' })).toBeNull();
    expect(featureMutation('operation-evidence-decision', { ...decision, visionConfidence: 1 })).toBeNull();
    expect(featureMutation('operation-evidence-decision', { ...decision, judgedBy: 'owner' })).toBeNull();
  });

  it('🔒 opening a missing attendance record names only the shift, never the staff or the date', () => {
    const body = {
      storeId: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      shiftId: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
    };
    expect(featureMutation('attendance-open-record', body)).toEqual(body);
    expect(featureMutation('attendance-open-record', { ...body, staffId: 'someone' })).toBeNull();
    expect(featureMutation('attendance-open-record', { ...body, workDate: '2026-06-01' })).toBeNull();
    expect(featureMutation('attendance-open-record', { ...body, status: 'late' })).toBeNull();
    expect(featureMutation('attendance-open-record', { storeId: body.storeId })).toBeNull();
  });

  it('accepts a clock-session close with only the time, break and reason', () => {
    const body = {
      storeId: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      actualOut: '2026-06-24T16:00:00+09:00',
      breakMinutes: 30,
      reason: '퇴근을 누르지 못했다고 직원이 알려 왔습니다',
    };
    expect(featureMutation('attendance-close-session', body)).toEqual(body);
    expect(featureMutation('attendance-close-session', { ...body, earlyLeaveReason: '몸이 안 좋았습니다' })).not.toBeNull();
    expect(featureMutation('attendance-close-session', { ...body, staffId: 'someone' })).toBeNull();
    expect(featureMutation('attendance-close-session', { ...body, workDate: '2026-06-01' })).toBeNull();
    expect(featureMutation('attendance-close-session', { ...body, actualOut: '2026-06-24T16:00:00' })).toBeNull();
    expect(featureMutation('attendance-close-session', { ...body, reason: '' })).toBeNull();
    expect(featureMutation('attendance-close-session', { storeId: body.storeId })).toBeNull();
  });

  it('accepts a vacancy selection and revision draft with only their ids', () => {
    expect(featureMutation('vacancy-selection', { candidate_id: 'staff-b', idempotency_key: 'select:1' })).not.toBeNull();
    expect(featureMutation('vacancy-selection', { candidate_id: 'staff-b', idempotency_key: 'k', tenant_id: 't' })).toBeNull();
    expect(featureMutation('vacancy-selection', { candidate_id: '', idempotency_key: 'k' })).toBeNull();
    const id = '22222222-2222-4222-8222-222222222222';
    expect(featureMutation('vacancy-revision-draft', { selection_proposal_id: id })).toEqual({ selection_proposal_id: id });
    expect(featureMutation('vacancy-revision-draft', { selection_proposal_id: id, staff_id: 'x' })).toBeNull();
    expect(featureMutation('vacancy-revision-draft', { selection_proposal_id: 'not-a-uuid' })).toBeNull();
    expect(featureMutation('vacancy-revision-draft', { assignments: [] })).toBeNull();
  });

  it('accepts a staffing demand only with valid slots and no browser authority', () => {
    const body = {
      store_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      expected_version: 0,
      idempotency_key: 'demand:1',
      slots: [{ weekday: 1, start_minute: 600, end_minute: 840, required: 2 }],
    };
    expect(featureMutation('staffing-demand', body)).toEqual(body);
    expect(featureMutation('staffing-demand', { ...body, slots: [] })).toBeNull();
    expect(featureMutation('staffing-demand', { ...body, tenant_id: 'tenant-b' })).toBeNull();
    for (const bad of [
      { weekday: 0 }, { weekday: 8 }, { start_minute: -1 }, { end_minute: 1441 },
      { end_minute: 0 }, { required: 0 }, { required: 101 }, { required: 1.5 },
    ]) {
      expect(featureMutation('staffing-demand', { ...body, slots: [{ ...body.slots[0], ...bad }] })).toBeNull();
    }
    expect(featureMutation('staffing-demand', {
      ...body, slots: [{ ...body.slots[0], note: 'x' }],
    })).toBeNull();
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

    const preparation = {
      expected_version: 4,
      expected_source_version: dossier.expected_source_version,
      consent_ref: dossier.consent_ref,
      retention_until: dossier.retention_until,
      idempotency_key: 'dossier-round-1',
    };
    expect(featureMutation('dossier-preparation', preparation)).toEqual(preparation);
    expect(featureMutation('dossier-preparation', { ...preparation, store_id: dossier.store_id })).toBeNull();
    expect(featureMutation('dossier-preparation', { ...preparation, role: 'owner' })).toBeNull();
    expect(featureMutation('dossier-preparation', { ...preparation, expected_version: -1 })).toBeNull();
    expect(featureMutation('dossier-preparation', { ...preparation, expected_source_version: 'old' })).toBeNull();
    expect(featureMutation('dossier-preparation', { ...preparation, retention_until: '2026-08-14' })).toBeNull();

    // 점주의 공고 요건 확인 (P71-F030 후보 3) - 본문은 매장, 본 버전, 결과, 멱등 키뿐이다.
    const confirmation = {
      store_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      expected_source_version: 'a'.repeat(64),
      outcome: 'not_applicable',
      idempotency_key: 'grant-confirm-1',
    };
    expect(featureMutation('grant-requirement-confirmation', confirmation)).toEqual(confirmation);
    expect(featureMutation('grant-requirement-confirmation', { ...confirmation, role: 'owner' })).toBeNull();
    expect(featureMutation('grant-requirement-confirmation', { ...confirmation, outcome: 'pass' })).toBeNull();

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

  /**
   * 재고 쓰기 (PLAN_54 C8 Phase 3).
   *
   * 🔴 이 두 문은 백엔드에 처음부터 있었는데 **BFF 가 없었다.** 그래서 재고 화면은
   *    *"정책이 없습니다"* 를 보여 주면서 그 정책을 넣을 방법을 주지 않았다.
   */
  it('재고 발주 정책 — 첫 등록(0)을 막지 않는다', () => {
    const policy = {
      storeId: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', expectedVersion: 0, unit: 'kg',
      targetCoverDays: 3, safetyStockUnits: 5, leadTimeDays: 2, packSize: 10,
      minOrderQty: 20, supplierId: 'sup-1', idempotencyKey: 'inventory-policy-1',
    };
    // 🔒 공용 `expectedVersion`(=integer(1))을 쓰면 여기가 null 이 되고, 그러면
    //    **아무도 첫 정책을 만들 수 없다.** 증상은 "입력을 확인해 주세요" 한 줄이다.
    expect(featureMutation('inventory-policy', policy)).toEqual(policy);
    expect(featureMutation('inventory-policy', { ...policy, freshnessMaxHours: 12 })).not.toBeNull();
    expect(featureMutation('inventory-policy', { ...policy, tenantId: 'attacker' })).toBeNull();
    // 🔒 묶음 수량 0 은 0 으로 나누는 계산이 된다(`ceil(need / pack_size)`).
    expect(featureMutation('inventory-policy', { ...policy, packSize: 0 })).toBeNull();
  });

  it('재고 스냅샷 — 손으로 넣은 값을 자동 수집으로 기록하지 않는다', () => {
    const snapshot = {
      storeId: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      observedAt: '2026-08-23T11:00:00+09:00', sourceMode: 'USER_INPUT',
      sourceWatermark: '수기 입력', idempotencyKey: 'inventory-snapshot-1',
      lines: [{ sku: '원두-1kg', quantity: 4, unit: 'kg', dailyUsageUnits: 0.5, unitCostKrw: 1000, confidence: 1 }],
    };
    expect(featureMutation('inventory-snapshot', snapshot)).toEqual(snapshot);
    expect(featureMutation('inventory-snapshot', { ...snapshot, sourceMode: 'POS' })).toBeNull();
    expect(featureMutation('inventory-snapshot', { ...snapshot, lines: [] })).toBeNull();
    // 시간대가 없으면 상류가 422 로 답하고 화면에는 원인이 안 보인다.
    expect(featureMutation('inventory-snapshot', { ...snapshot, observedAt: '2026-08-23T11:00:00' })).toBeNull();
    expect(featureMutation('inventory-snapshot', {
      ...snapshot, lines: [{ ...snapshot.lines[0], confidence: 1.5 }],
    })).toBeNull();
  });

  it('🔴 품목 이름은 한글도 경로에 실린다 — 못 실으면 그 품목은 영원히 정책이 없다', () => {
    expect(managerSkuToken('원두-1kg')).toBe('원두-1kg');
    expect(managerSkuToken('  원두-1kg  ')).toBe('원두-1kg');
    // 🔒 막는 것은 경로를 깨뜨리는 것뿐이다.
    expect(managerSkuToken('a/b')).toBeNull();
    expect(managerSkuToken('a\\b')).toBeNull();
    expect(managerSkuToken('a\nb')).toBeNull();
    expect(managerSkuToken('   ')).toBeNull();
    expect(managerSkuToken('x'.repeat(201))).toBeNull();
    expect(managerSkuToken('x'.repeat(200))).toHaveLength(200);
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

/**
 * 공헌이익·손익분기 입력구 (PLAN_56 Phase 3).
 *
 * 🔒 BFF 검증은 **상류와 같은 경계**를 써야 한다. 느슨하면 화면에는
 *    상류 일반 오류만 뜼고 무엇이 틀렸는지가 사라진다.
 */
describe('featureMutation — 변동비·고정비', () => {
  const VARIABLE = {
    store_id: '11111111-1111-4111-8111-111111111111',
    menu_id: 'm1',
    packaging_krw: 300,
    supplies_krw: 120,
    other_krw: 0,
    effective_from: '2026-08-25',
  };
  const FIXED = {
    store_id: '11111111-1111-4111-8111-111111111111',
    monthly_fixed_cost_krw: 6_000_000,
    operating_days_per_month: 25,
    effective_from: '2026-08-25',
  };

  it('세 항목을 전부 받고, 하나라도 빠지면 거부한다', () => {
    // 🔴 부분 갱신을 허용하면 *"나머지를 지운 것"* 과 *"그대로 둔 것"* 을 가를 수 없다.
    expect(featureMutation('menu-variable-cost-entry', VARIABLE)).toEqual(VARIABLE);
    const { other_krw: _dropped, ...partial } = VARIABLE;
    expect(featureMutation('menu-variable-cost-entry', partial)).toBeNull();
  });

  it('🔒 음수와 테넌트 필드를 거부한다', () => {
    expect(featureMutation('menu-variable-cost-entry', { ...VARIABLE, packaging_krw: -1 })).toBeNull();
    expect(featureMutation('menu-variable-cost-entry', { ...VARIABLE, tenant_id: 'x' })).toBeNull();
  });

  it('🔒 영업일수는 `null` 을 허용하고 0 은 거부한다', () => {
    // "안 적음"(null)과 "0일 영업"은 다른 뜻이고, 뒤쪽은 상류가 거부한다.
    expect(featureMutation('store-fixed-cost-entry', { ...FIXED, operating_days_per_month: null }))
      .toEqual({ ...FIXED, operating_days_per_month: null });
    expect(featureMutation('store-fixed-cost-entry', { ...FIXED, operating_days_per_month: 0 })).toBeNull();
    expect(featureMutation('store-fixed-cost-entry', { ...FIXED, operating_days_per_month: 32 })).toBeNull();
  });

  it('월 고정비만 있어도 통과한다', () => {
    const minimal = { store_id: FIXED.store_id, monthly_fixed_cost_krw: 6_000_000 };
    expect(featureMutation('store-fixed-cost-entry', minimal)).toEqual(minimal);
  });
});

describe('manager conversation proxy options', () => {
  const ok = () =>
    vi.fn(
      async (_input: RequestInfo | URL, _init?: RequestInit) =>
        new Response(JSON.stringify({ ok: true }), {
          status: 201,
          headers: { 'content-type': 'application/json' },
        }),
    );

  it('forwards the idempotency key as the upstream header and nothing else', async () => {
    const fetchImpl = ok();
    const response = await proxyManagerJson({
      accessToken: 'verified-token',
      apiUrl: 'https://api.example.com',
      path: '/v1/manager/conversations',
      requestSignal: signal,
      body: { store_ids: [] },
      idempotencyKey: 'manager-create-0001',
      fetchImpl,
    });
    expect(response.status).toBe(201);
    expect(fetchImpl.mock.calls[0][1]?.headers).toEqual({
      authorization: 'Bearer verified-token',
      'content-type': 'application/json',
      'idempotency-key': 'manager-create-0001',
    });
  });

  const failing = (status: number, body: unknown) =>
    proxyManagerGet({
      accessToken: 'verified-token',
      apiUrl: 'https://api.example.com',
      path: '/v1/manager/conversations',
      requestSignal: signal,
      upstreamDetails: new Set(['manager_message_processing_not_configured']),
      fetchImpl: vi.fn(
        async () =>
          new Response(JSON.stringify(body), {
            status,
            headers: { 'content-type': 'application/json' },
          }),
      ),
    });

  it('passes an allowlisted upstream detail code through', async () => {
    const response = await failing(503, {
      detail: 'manager_message_processing_not_configured',
    });
    expect(response.status).toBe(503);
    const payload = await response.json();
    expect(payload.code).toBe('manager_upstream_503');
    expect(payload.detail).toBe('manager_message_processing_not_configured');
  });

  it('drops a detail that is not allowlisted', async () => {
    const payload = await (await failing(503, { detail: 'internal cred://leak' })).json();
    expect(payload.detail).toBeUndefined();
    expect(JSON.stringify(payload)).not.toContain('cred://');
  });

  it('still maps the feature gate when details are allowlisted', async () => {
    const payload = await (
      await failing(503, { detail: 'feature_disabled', featureFlag: 'AGENT_MANAGER_CONVERSATION' })
    ).json();
    expect(payload.code).toBe('manager_upstream_feature_disabled');
    expect(payload.featureFlag).toBe('AGENT_MANAGER_CONVERSATION');
  });
});
