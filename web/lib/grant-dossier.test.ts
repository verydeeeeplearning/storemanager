import { describe, expect, it } from 'vitest';

import { parseGrantDossier } from './grant-dossier';

/**
 * 준비실 읽기 (PLAN_54 C9 Phase 5).
 *
 * 픽스처의 모양은 `grants.py` 의 `GrantDossierDTO` 와 `_dossier_envelope` 에서 가져왔다.
 * 🔒 `available_actions` 는 **봉투**에 있다(`data` 가 아니다) — 파서가 그것을 놓치면
 *    "지금 할 수 있는 일" 이 영원히 비고, 그 빈 줄은 "막혔다" 와 구별되지 않는다.
 */

const DATA = {
  case_id: '7c9e6679-7425-40de-944b-e07fc1f90ae7',
  store_id: '3fa85f64-5717-4562-b3fc-2c963f66afa6',
  opportunity_id: '2f7f0b3c-0f2f-4a3a-8c6f-1a2b3c4d5e6f',
  source_ref: 'grants_catalog:PBLN-2026-0001',
  source_version: 'a'.repeat(64),
  current_source_version: 'a'.repeat(64),
  source_changed: false,
  goal_ref: 'goal:grant-preparation:PBLN-2026-0001',
  purpose: 'grant_application_preparation',
  consent_ref: 'consent:11111111-1111-4111-8111-111111111111',
  retention_until: '2027-02-23T00:00:00+00:00',
  retention_expired: false,
  deadline: '2026-08-28T00:00:00+00:00',
  deadline_passed: false,
  state: 'facts_needed',
  questions: [
    { field: 'employee_count', reason_ref: 'reason:x', expected_schema_ref: 'schema:x', answer_ref: null, answered: false },
    { field: 'region', reason_ref: 'reason:y', expected_schema_ref: 'schema:y', answer_ref: 'safe-fact:y', answered: true },
  ],
  document_candidates: [
    { document_ref: 'document:approved:business-registration', source_sha256: 'b'.repeat(64), purpose: 'grant_application_preparation', consent_ref: 'consent:1', retention_until: '2027-02-23T00:00:00+00:00', observed_at: '2026-08-22T00:00:00+00:00', selected_at: null, selected_by: null },
  ],
  deep_agent_job_ref: null,
  deep_agent_job_status: null,
  artifacts: [],
  manual_submission: null,
  supplements: [],
  result: null,
  version: 3,
  created_at: '2026-08-22T01:00:00+00:00',
  updated_at: '2026-08-22T02:00:00+00:00',
  submission_capability: 'USER_MANUAL_ONLY',
  external_effect_count: 0,
};

function parse(extra: Record<string, unknown> = {}, actions: string[] = ['answer_safe_facts', 'cancel']) {
  return parseGrantDossier({ data: { ...DATA, ...extra }, available_actions: actions });
}

function facts(extra: Record<string, unknown> = {}, actions?: string[]) {
  return Object.fromEntries((parse(extra, actions)!.facts ?? []).map((f) => [f.label, f.value]));
}

describe('준비실', () => {
  it('연결 거절 사유는 읽을 수 있는 말로 표시하고 새 준비 권한을 따른다', () => {
    const rejected_result = { reason: 'content_digest_mismatch', connection_status: 'rejected' };
    expect(parse({ state: 'dossier_researching', rejected_result })?.state).toBe('초안 연결을 확인해야 합니다');
    expect(facts({ rejected_result }, ['prepare_next_round'])['초안 연결']).toMatch(/다시 조사할 수/);
    expect(facts({ rejected_result }, [])['초안 연결']).not.toMatch(/다시 조사할 수/);
    expect(facts({ rejected_result }, [])['초안 연결']).not.toContain('content_digest_mismatch');
    expect(facts({ rejected_result: { ...rejected_result, connection_status: 'unavailable' } })['초안 연결'])
      .toMatch(/확인하지 못했습니다/);
    expect(facts({ rejected_result: { ...rejected_result, connection_status: 'valid' } })['초안 연결'])
      .toMatch(/다음 확인/);
  });
  it('준비실 답변의 큰 금액을 반올림하지 않고 표시한다', () => {
    const view = parse({ artifacts: [{ version: 1, field_previews: [
      { field: 'annual_revenue_krw', value: '9007199254740993', source_kind: 'answer', status: 'available' },
    ] }] });
    expect(view?.dossierDrafts?.[0].fields[0]).toEqual({ label: '연 매출',
      value: '9,007,199,254,740,993원', source: '준비실에서 답한 정보' });
  });
  it('누락 질문을 조치 입력으로 넘기고 답변 기준 불충족을 표시한다', () => {
    expect(parse()?.dossier?.missingFactFields).toEqual(['employee_count']);
    expect(facts({ fact_eligibility_status: 'fail' })['준비실 정보로 검토한 조건'])
      .toMatch(/맞지 않습니다/);
  });
  it('초안의 고정된 값과 쪽 번호를 표시하고 사용할 수 없는 본문은 버린다', () => {
    const view = parse({ artifacts: [{ version: 2, conflict_refs: ['conflict:1'], citations: ['https://example.com/notice'],
      field_previews: [
        { field: 'employee_count', value: '4', status: 'available', source_kind: 'store_profile' },
        { field: 'annual_revenue_krw', value: '매출 5000만원', status: 'available', source_kind: 'document', page_number: 3 },
        { field: 'region', value: '철회된 본문', status: 'unavailable', source_kind: 'document' },
      ],
    }] });
    expect(view?.dossierDrafts?.[0].fields).toEqual([
      { label: '직원 수', value: '4명', source: '준비 당시 매장 정보' },
      { label: '연 매출', value: '매출 5000만원', source: '승인된 매장 문서 · 3쪽 발췌' },
      { label: '지역', value: null, source: '근거를 확인할 수 없습니다' },
    ]);
    expect(view?.dossierDrafts?.[0].conflictCount).toBe(1);
  });
  it('이전·다음 준비 회차와 현재 생성 기준을 읽는다', () => {
    const view = parse({
      parent_preparation: { case_id: 'previous-case' },
      next_preparations: [{ case_id: 'next-case' }],
      preparation_context: { source_version: 'b'.repeat(64), deadline: DATA.deadline },
    }, ['prepare_next_round']);
    expect(view?.dossier?.parentPreparationCaseId).toBe('previous-case');
    expect(view?.dossier?.nextPreparationCaseIds).toEqual(['next-case']);
    expect(view?.dossier?.nextRoundContext?.sourceVersion).toBe('b'.repeat(64));
    expect(facts({ next_preparations: [{ case_id: 'next-case' }] }, [])['지금 할 수 있는 일'])
      .toBe('새 준비실에서 이어서 진행합니다');
  });

  it('상태가 사람 말로 온다 — 원문 코드는 따로 싣는다', () => {
    expect(parse()!.state).toMatch(/[가-힣]/);
    expect(parse()!.state).not.toContain('facts_needed');
    expect(parse()!.stateCode).toBe('facts_needed');
  });

  it('🔴 `version` 을 싣는다 — 준비실의 쓰기는 전부 판 번호를 요구한다', () => {
    // 공고 상세와 반대다. 판 번호를 모르면 어떤 조치도 422 이고, 그때 버튼이 있는 것은
    // 없는 것보다 나쁘다.
    expect(parse()!.version).toBe(3);
  });

  it('🔴 "지금 할 수 있는 일" 은 **봉투가** 정한다 — 화면이 상태를 보고 짐작하지 않는다', () => {
    const said = facts()['지금 할 수 있는 일'];
    expect(said).toMatch(/매장 정보 채우기/);
    expect(said).toMatch(/준비 중단하기/);
    expect(said).not.toContain('answer_safe_facts');
  });

  it('🔒 할 수 있는 일이 없으면 **없다고 말한다** — 빈 줄은 "안 그렸다" 와 구별되지 않는다', () => {
    const said = facts({}, []);
    expect(said['지금 할 수 있는 일']).toMatch(/없습니다/);
    expect(said['지금 할 수 있는 일']).toMatch(/마감|보존|공고/);
  });

  it('🔴 공고가 바뀌면 그 사실이 화면에 뜬다 — 백엔드가 모든 조치를 닫는 이유다', () => {
    const said = facts({ source_changed: true, current_source_version: 'c'.repeat(64) });
    expect(said['공고가 바뀌었습니다']).toMatch(/그대로 쓸 수 없습니다/);
    // 바뀌지 않았으면 줄을 만들지 않는다 — 없는 걱정을 만들지 않는다.
    expect(facts()['공고가 바뀌었습니다']).toBeUndefined();
  });

  it('채워야 할 매장 정보는 **안 채운 것만** 센다', () => {
    expect(facts()['채워야 할 매장 정보']).toBe('직원 수');
    const done = DATA.questions.map((q) => ({ ...q, answered: true }));
    expect(facts({ questions: done })['채워야 할 매장 정보']).toBe('모두 채웠습니다');
  });

  it('서류는 고른 개수를 함께 말한다', () => {
    expect(facts()['제출할 서류']).toBe('1개 중 0개를 골랐습니다');
  });

  it('🔴 참조만 있고 상태가 없으면 "진행 중" 이라 말하지 않는다', () => {
    // `deep_agent_jobs` 행이 사라졌거나 아직 안 생긴 경우가 실재한다. 진행 중이라고
    // 말하면 영원히 오지 않는 것을 기다리게 된다.
    const said = facts({ deep_agent_job_ref: 'deep-agent-job:abc', deep_agent_job_status: null });
    expect(said['자료 수집']).toMatch(/찾지 못했습니다/);
    expect(said['자료 수집']).not.toMatch(/모으는 중/);
  });

  it('🔒 예산 소진과 실패를 한 단어로 뭉치지 않는다 — 점주가 할 일이 다르다', () => {
    const exhausted = facts({ deep_agent_job_ref: 'deep-agent-job:a', deep_agent_job_status: 'budget_exhausted' });
    const failed = facts({ deep_agent_job_ref: 'deep-agent-job:a', deep_agent_job_status: 'failed' });
    expect(exhausted['자료 수집']).not.toBe(failed['자료 수집']);
    expect(exhausted['자료 수집']).toMatch(/한도/);
  });

  it('마감·보존 기한이 지났으면 라벨이 그 사실을 말한다', () => {
    const said = facts({ deadline_passed: true, retention_expired: true });
    expect(Object.keys(said).some((label) => label.startsWith('마감') && label.includes('지났'))).toBe(true);
    expect(Object.keys(said).some((label) => label.startsWith('보존') && label.includes('지났'))).toBe(true);
  });

  it('🔴 접수 기록은 "접수됐다" 가 아니라 "기록하셨다" 다', () => {
    const detail = parse({
      state: 'submitted_manually',
      manual_submission: {
        submitted_by: 'u1',
        submitted_at: '2026-08-25T02:00:00+00:00',
        portal: '기업마당',
        receipt_or_reference: 'R-1',
        attachment_refs: [],
        manual: true,
        provider_receipt_confirmed: false,
      },
    });
    const said = detail!.timeline.map((entry) => entry.value).join(' ');
    expect(said).toMatch(/기록하셨습니다/);
    expect(detail!.limits.join(' ')).toMatch(/실제로 받았는지는 확인하지 않습니다/);
  });

  it('보완 요청과 결과가 기록으로 남는다', () => {
    const detail = parse({
      supplements: [{ request_ref: 'req:1', requested_fields: ['annual_revenue_krw'], recorded_by: 'u1', recorded_at: '2026-09-01T00:00:00+00:00' }],
      result: { result_ref: 'r:1', outcome: 'awarded', source_basis: 'manual_attestation', provider_receipt_ref: null, recorded_by: 'u1', recorded_at: '2026-10-01T00:00:00+00:00' },
    });
    const said = detail!.timeline.map((entry) => entry.value).join(' | ');
    expect(said).toMatch(/보완 요청 — 연 매출/);
    expect(said).toMatch(/결과 — 선정/);
  });

  it('🔒 "하지 않는 일" 은 읽어서 낸다 — 계약이 넓어지면 옛 약속을 계속 말하지 않는다', () => {
    expect(parse()!.limits.join(' ')).toMatch(/직접/);
    expect(parse({ submission_capability: 'AUTO_SUBMIT' })!.limits.join(' ')).toMatch(/확인하지 못했습니다/);
  });

  it('🔒 봉투가 아니거나 case_id·state 가 없으면 null', () => {
    expect(parseGrantDossier(null)).toBeNull();
    expect(parseGrantDossier({ data: { ...DATA, case_id: '' } })).toBeNull();
    expect(parseGrantDossier({ data: { ...DATA, state: '' } })).toBeNull();
  });

  it('🔒 목표가 사람 말로 떨어진다 — 어휘 밖 값이면 원문을 남긴다', () => {
    // `goal_ref` 는 **호출자가 준 값**을 그대로 저장한다(`grants.py` 는 패턴만 검증한다).
    expect(facts()['목표']).toContain('goal:grant-preparation');
    expect(facts({ goal_ref: 'goal:prepare-inventory-order' })['목표']).toBe('발주안을 준비합니다');
  });
});
