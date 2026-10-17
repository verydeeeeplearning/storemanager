export type ManagerContactReview = {
  schemaVersion: 1 | 2 | 3;
  followupAt: string | null;
  purpose: 'transactional_information' | 'advertisement';
  recipientIds: string[];
  channel: 'app';
  message: string;
  startAt: string;
  endAt: string;
  initialCount: 1;
  followupCount: 0 | 1;
  senderKind: 'human' | 'service';
  senderId: string;
  storeId: string;
  caseId: string;
  caseVersion: number;
  // v1/v2는 Decision 결속이고 v3(native 직원 연락)는 아래 `native`로 결속한다. 한쪽의 필드는 null이다.
  decisionId: string | null;
  decisionVersion: number | null;
  headVersion: number | null;
  policyVersion: number | null;
  native: NativeContactBinding | null;
  preparedAt: string;
  reviewExpiresAt: string;
};

export type NativeContactBinding = {
  runId: string;
  acceptedSnapshotId: string;
  actingForActorId: string;
  actingForRole: 'owner' | 'hq_admin' | 'store_manager';
  requesterActorId: string;
  vacancyId: string;
  preparedHash: string;
};

const record = (v: unknown): v is Record<string, unknown> => v !== null && typeof v === 'object' && !Array.isArray(v);
const uuid = (v: unknown): v is string => typeof v === 'string' && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(v);
const digest = (v: unknown): v is string => typeof v === 'string' && /^[0-9a-f]{64}$/.test(v);
const version = (v: unknown): v is number => typeof v === 'number' && Number.isSafeInteger(v) && v >= 1;
const time = (v: unknown): v is string => typeof v === 'string' && /(?:Z|[+-]\d{2}:\d{2})$/.test(v) && Number.isFinite(Date.parse(v));
const exact = (v: Record<string, unknown>, names: string[]) => Object.keys(v).length === names.length && names.every((name) => Object.hasOwn(v, name));

// Public canonical timestamps retain Python datetime microseconds in exact due boundaries.
function microseconds(value: string): bigint {
  const fraction = value.match(/\.(\d+)(?:Z|[+-]\d{2}:\d{2})$/)?.[1] ?? '';
  const whole = value.replace(/\.\d+(?=Z|[+-]\d{2}:\d{2}$)/, '');
  return BigInt(Date.parse(whole)) * 1000n + BigInt(fraction.padEnd(6, '0').slice(0, 6));
}

const NATIVE_KEYS = ['schema_version', 'contact', 'native_binding', 'prepared_at', 'review_expires_at', 'prepared_hash'];
const NATIVE_CONTACT_KEYS = ['purpose', 'recipient_ids', 'channel', 'message', 'window_start', 'window_end', 'initial_count', 'followup_count', 'sender'];
const NATIVE_BINDING_KEYS = ['tenant_id', 'store_id', 'case_id', 'case_version', 'run_id', 'tool_call_ref', 'accepted_snapshot_id', 'acting_for_actor_id', 'acting_for_role', 'requester_actor_id', 'vacancy_id'];
const WEEK_MS = 7 * 24 * 60 * 60 * 1000;

/** v3: native run/Case/준비본 hash 결속. Decision·head 필드를 요구하지 않고, 있으면 거부한다. */
function parseNativeContactReview(value: Record<string, unknown>): ManagerContactReview | null {
  if (!exact(value, NATIVE_KEYS) || !digest(value.prepared_hash) || !time(value.prepared_at) || !time(value.review_expires_at)
    || !record(value.contact) || !record(value.native_binding)) return null;
  const contact = value.contact;
  const binding = value.native_binding;
  if (!exact(contact, NATIVE_CONTACT_KEYS) || !exact(binding, NATIVE_BINDING_KEYS)
    || contact.purpose !== 'transactional_information' || contact.channel !== 'app'
    || typeof contact.message !== 'string' || !contact.message.trim() || contact.message.length > 2000
    || !Array.isArray(contact.recipient_ids) || contact.recipient_ids.length === 0 || contact.recipient_ids.length > 10
    || !contact.recipient_ids.every(uuid) || new Set(contact.recipient_ids).size !== contact.recipient_ids.length
    || !time(contact.window_start) || !time(contact.window_end)
    || Date.parse(contact.window_start) >= Date.parse(contact.window_end)
    || Date.parse(contact.window_end) - Date.parse(contact.window_start) > WEEK_MS
    || contact.initial_count !== 1 || contact.followup_count !== 0
    || !record(contact.sender) || !exact(contact.sender, ['kind', 'principal_id'])
    || contact.sender.kind !== 'human' || !uuid(contact.sender.principal_id)) return null;
  if (!uuid(binding.tenant_id) || !uuid(binding.store_id) || !uuid(binding.case_id) || !version(binding.case_version)
    || !uuid(binding.run_id) || !uuid(binding.tool_call_ref) || !uuid(binding.accepted_snapshot_id)
    || !uuid(binding.acting_for_actor_id) || !uuid(binding.requester_actor_id) || !uuid(binding.vacancy_id)
    || (binding.acting_for_role !== 'owner' && binding.acting_for_role !== 'hq_admin' && binding.acting_for_role !== 'store_manager')
    || binding.requester_actor_id === binding.acting_for_actor_id
    || contact.sender.principal_id !== binding.acting_for_actor_id
    || contact.recipient_ids.includes(binding.acting_for_actor_id)) return null;
  // 검토 기한은 연락 기간의 끝과 같아야 한다. 더 길면 기간이 끝난 뒤에도 승인할 수 있어 보인다.
  if (microseconds(value.prepared_at) >= microseconds(value.review_expires_at)
    || microseconds(value.review_expires_at) !== microseconds(contact.window_end)) return null;
  return {
    schemaVersion: 3, followupAt: null,
    purpose: 'transactional_information', recipientIds: [...contact.recipient_ids], channel: 'app',
    message: contact.message, startAt: contact.window_start, endAt: contact.window_end,
    initialCount: 1, followupCount: 0,
    senderKind: 'human', senderId: contact.sender.principal_id,
    storeId: binding.store_id, caseId: binding.case_id, caseVersion: binding.case_version,
    decisionId: null, decisionVersion: null, headVersion: null, policyVersion: null,
    native: {
      runId: binding.run_id, acceptedSnapshotId: binding.accepted_snapshot_id,
      actingForActorId: binding.acting_for_actor_id, actingForRole: binding.acting_for_role,
      requesterActorId: binding.requester_actor_id, vacancyId: binding.vacancy_id, preparedHash: value.prepared_hash,
    },
    preparedAt: value.prepared_at, reviewExpiresAt: value.review_expires_at,
  };
}

/** Only a current server-authorized approval projection is a review source; this parser grants no authority. */
export function parseManagerContactReview(value: unknown): ManagerContactReview | null {
  if (record(value) && value.schema_version === 3) return parseNativeContactReview(value);
  if (!record(value) || !exact(value, ['schema_version', 'contact', 'manager_binding', 'prepared_at', 'review_expires_at', 'private_snapshot_hash'])
    || (value.schema_version !== 1 && value.schema_version !== 2) || !digest(value.private_snapshot_hash)
    || !time(value.prepared_at) || !time(value.review_expires_at)
    || !record(value.contact) || !record(value.manager_binding)) return null;
  const contact = value.contact;
  const binding = value.manager_binding;
  const contactKeys = ['purpose', 'recipient_ids', 'channel', 'message', 'window_start', 'window_end', 'initial_count', 'followup_count', 'sender'];
  if (value.schema_version === 2) contactKeys.push('followup_at');
  if (!exact(contact, contactKeys)
    || (contact.purpose !== 'transactional_information' && contact.purpose !== 'advertisement')
    || contact.channel !== 'app' || typeof contact.message !== 'string' || !contact.message.trim() || contact.message.length > 4500
    || !Array.isArray(contact.recipient_ids) || contact.recipient_ids.length === 0 || !contact.recipient_ids.every(uuid)
    || new Set(contact.recipient_ids).size !== contact.recipient_ids.length
    || !time(contact.window_start) || !time(contact.window_end) || Date.parse(contact.window_start) >= Date.parse(contact.window_end)
    || contact.initial_count !== 1 || (contact.followup_count !== 0 && contact.followup_count !== 1)
    || !record(contact.sender) || !exact(contact.sender, ['kind', 'principal_id'])
    || (contact.sender.kind !== 'human' && contact.sender.kind !== 'service') || !uuid(contact.sender.principal_id)
    || !exact(binding, ['tenant_id', 'store_id', 'decision_id', 'decision_version', 'head_version', 'subject_kind', 'subject_id', 'subject_version', 'stop_epoch', 'policy_version', 'policy_hash', 'basis_hash', 'canonical_decision_hash'])
    || !uuid(binding.tenant_id) || !uuid(binding.store_id) || !uuid(binding.decision_id) || !uuid(binding.subject_id)
    || binding.subject_kind !== 'case' || binding.stop_epoch !== 0
    || !version(binding.decision_version) || !version(binding.head_version) || !version(binding.subject_version) || !version(binding.policy_version)
    || !digest(binding.policy_hash) || !digest(binding.basis_hash) || !digest(binding.canonical_decision_hash)
    || Date.parse(value.prepared_at) >= Date.parse(value.review_expires_at)
    || Date.parse(value.review_expires_at) > Date.parse(contact.window_end)) return null;
  if (value.schema_version === 2 && (!time(contact.followup_at) || contact.followup_count !== 1
    || microseconds(contact.followup_at) <= microseconds(contact.window_start)
    || microseconds(contact.followup_at) >= microseconds(contact.window_end))) return null;
  return {
    schemaVersion: value.schema_version, followupAt: value.schema_version === 2 ? contact.followup_at as string : null,
    purpose: contact.purpose, recipientIds: [...contact.recipient_ids], channel: contact.channel,
    message: contact.message, startAt: contact.window_start, endAt: contact.window_end,
    initialCount: contact.initial_count, followupCount: contact.followup_count,
    senderKind: contact.sender.kind, senderId: contact.sender.principal_id,
    storeId: binding.store_id, caseId: binding.subject_id, caseVersion: binding.subject_version,
    decisionId: binding.decision_id, decisionVersion: binding.decision_version, headVersion: binding.head_version,
    policyVersion: binding.policy_version, native: null,
    preparedAt: value.prepared_at, reviewExpiresAt: value.review_expires_at,
  };
}
