export function managerContactFixture() {
  return {
    schema_version: 1,
    contact: {
      purpose: 'transactional_information',
      recipient_ids: ['aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1', 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2'],
      channel: 'app', message: '오늘 17시부터 21시까지 근무 가능한 시간을 알려 주세요.',
      window_start: '2026-10-05T08:00:00+00:00', window_end: '2026-10-05T12:00:00+00:00',
      initial_count: 1, followup_count: 1,
      sender: { kind: 'service', principal_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa3' },
    },
    manager_binding: {
      tenant_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa4', store_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa5',
      decision_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa6', decision_version: 2, head_version: 3,
      subject_kind: 'case', subject_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa7', subject_version: 4,
      stop_epoch: 0, policy_version: 1, policy_hash: 'a'.repeat(64), basis_hash: 'b'.repeat(64),
      canonical_decision_hash: 'c'.repeat(64),
    },
    prepared_at: '2026-10-05T07:00:00+00:00', review_expires_at: '2026-10-05T10:00:00+00:00',
    private_snapshot_hash: 'd'.repeat(64),
  };
}

/** schema v3: native run·Case 버전·준비본 hash 결속. Decision/head 필드가 없다. */
export function nativeContactFixture() {
  return {
    schema_version: 3,
    contact: {
      purpose: 'transactional_information',
      recipient_ids: ['bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb1', 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb2'],
      channel: 'app', message: '내일 오전 근무 가능 여부를 앱에서 답해 주세요.',
      window_start: '2026-10-12T01:59:59+00:00', window_end: '2026-10-12T08:00:00+00:00',
      initial_count: 1, followup_count: 0,
      sender: { kind: 'human', principal_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa6' },
    },
    native_binding: {
      tenant_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1', store_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2',
      case_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa3', case_version: 3,
      run_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa4', tool_call_ref: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa9',
      accepted_snapshot_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa5',
      acting_for_actor_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa6', acting_for_role: 'owner',
      requester_actor_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa7', vacancy_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa8',
    },
    prepared_at: '2026-10-12T02:00:00+00:00', review_expires_at: '2026-10-12T08:00:00+00:00',
    prepared_hash: 'd'.repeat(64),
  };
}
