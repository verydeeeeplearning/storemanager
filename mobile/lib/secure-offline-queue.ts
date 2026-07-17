export type OfflineActionKind =
  | 'incident_report'
  | 'task_status'
  | 'clock_in'
  | 'clock_out'
  | 'vacancy_response'
  | 'vacancy_withdrawal'
  | 'vacancy_objection'
  | 'attendance_correction'
  | 'attendance_correction_dispute'
  | 'attendance_correction_withdrawal'
  | 'evidence_metadata';

export type QueueStatus = 'pending_sync' | 'conflict' | 'terminal_failure';

export type QueueStatusCounts = {
  pendingSync: number;
  conflict: number;
  terminalFailure: number;
};

export type QueuedRequest = {
  method: 'POST' | 'PATCH';
  path: string;
  body: Record<string, unknown>;
};

export type SecureQueueItem = {
  queueId: string;
  idempotencyKey: string;
  actionKind: OfflineActionKind;
  subjectId: string;
  storeId: string;
  purpose: string;
  deviceOccurredAt: string;
  queuedAt: string;
  expiresAt: string;
  retryCount: number;
  maxRetries: number;
  status: QueueStatus;
  request: QueuedRequest;
};

export type QueueInput = Omit<
  SecureQueueItem,
  'queueId' | 'queuedAt' | 'retryCount' | 'status'
>;

export interface ProtectedQueueStorage {
  isAvailable(): Promise<boolean>;
  read(): Promise<string | null>;
  write(value: string): Promise<void>;
  remove(): Promise<void>;
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const UUID_PATH = '[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}';
const OPAQUE = /^[A-Za-z0-9][A-Za-z0-9:._/-]{2,255}$/;
const FORBIDDEN_BODY_KEY = /raw|photo|image|latitude|longitude|location|phone|email|name|memo|description|message/i;
const MAX_SERIALIZED_BYTES = 16_000;
const MAX_ITEMS = 20;

function requestMatchesAction(item: SecureQueueItem): boolean {
  const { actionKind, request } = item;
  if (actionKind === 'incident_report') {
    return request.method === 'POST' && request.path === '/v1/incidents';
  }
  if (actionKind === 'task_status') {
    return request.method === 'PATCH' && /^\/v1\/staff-tasks\/[A-Za-z0-9._:-]+$/.test(request.path);
  }
  if (actionKind === 'clock_in') {
    return request.method === 'POST' && request.path === '/v1/attendance/clock-in';
  }
  if (actionKind === 'clock_out') {
    return request.method === 'POST' && request.path === '/v1/attendance/clock-out';
  }
  if (actionKind === 'vacancy_response') {
    return request.method === 'POST'
      && new RegExp(`^/v1/vacancies/${UUID_PATH}/responses/me$`, 'i').test(request.path);
  }
  if (actionKind === 'vacancy_withdrawal') {
    return request.method === 'POST'
      && new RegExp(`^/v1/vacancies/${UUID_PATH}/withdrawals/me$`, 'i').test(request.path);
  }
  if (actionKind === 'vacancy_objection') {
    return request.method === 'POST'
      && new RegExp(`^/v1/vacancies/${UUID_PATH}/objections/me$`, 'i').test(request.path);
  }
  if (actionKind === 'attendance_correction') {
    return request.method === 'POST' && request.path === '/v1/attendance/corrections';
  }
  if (actionKind === 'attendance_correction_dispute') {
    return request.method === 'POST'
      && new RegExp(`^/v1/attendance/corrections/${UUID_PATH}/dispute$`, 'i').test(request.path);
  }
  if (actionKind === 'attendance_correction_withdrawal') {
    return request.method === 'POST'
      && new RegExp(`^/v1/attendance/corrections/${UUID_PATH}/withdraw$`, 'i').test(request.path);
  }
  return request.method === 'POST' && /^\/v1\/operations\/sessions\/[A-Za-z0-9._:-]+\/evidence$/.test(request.path);
}

function iso(value: string, label: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime()) || !/(?:z|[+-]\d\d:\d\d)$/i.test(value)) {
    throw new Error(`${label}_must_be_iso8601`);
  }
  return parsed.toISOString();
}

function validateBody(value: unknown, path = 'body'): void {
  if (Array.isArray(value)) {
    value.forEach((item, index) => validateBody(item, `${path}[${index}]`));
    return;
  }
  if (value === null || typeof value !== 'object') return;
  for (const [key, nested] of Object.entries(value)) {
    if (FORBIDDEN_BODY_KEY.test(key)) throw new Error('restricted_offline_payload_forbidden');
    validateBody(nested, `${path}.${key}`);
  }
}

function validateItem(item: SecureQueueItem): void {
  if (!OPAQUE.test(item.idempotencyKey) || !OPAQUE.test(item.queueId)) {
    throw new Error('invalid_queue_identity');
  }
  if (!UUID.test(item.subjectId) || !UUID.test(item.storeId)) {
    throw new Error('invalid_queue_scope');
  }
  if (!OPAQUE.test(item.purpose) || !item.request.path.startsWith('/v1/')) {
    throw new Error('invalid_queue_request');
  }
  if (!requestMatchesAction(item)) throw new Error('invalid_queue_request');
  const occurred = iso(item.deviceOccurredAt, 'device_occurred_at');
  const queued = iso(item.queuedAt, 'queued_at');
  const expires = iso(item.expiresAt, 'expires_at');
  if (expires <= queued || queued < occurred) throw new Error('invalid_queue_retention_window');
  if (!Number.isInteger(item.retryCount) || item.retryCount < 0) {
    throw new Error('invalid_retry_count');
  }
  if (!Number.isInteger(item.maxRetries) || item.maxRetries < 1 || item.maxRetries > 10) {
    throw new Error('invalid_max_retries');
  }
  validateBody(item.request.body);
}

function canonical(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(canonical).join(',')}]`;
  if (value !== null && typeof value === 'object') {
    return `{${Object.entries(value)
      .sort(([left], [right]) => left.localeCompare(right))
      .map(([key, nested]) => `${JSON.stringify(key)}:${canonical(nested)}`)
      .join(',')}}`;
  }
  return JSON.stringify(value);
}

export class SecureOfflineQueue {
  private readonly storage: ProtectedQueueStorage;
  private readonly now: () => Date;

  constructor(
    storage: ProtectedQueueStorage,
    now: () => Date = () => new Date(),
  ) {
    this.storage = storage;
    this.now = now;
  }

  async available(): Promise<boolean> {
    return this.storage.isAvailable();
  }

  private async requireAvailable(): Promise<void> {
    if (!(await this.available())) throw new Error('secure_storage_unavailable');
  }

  private async read(): Promise<SecureQueueItem[]> {
    await this.requireAvailable();
    const encoded = await this.storage.read();
    if (!encoded) return [];
    try {
      const parsed = JSON.parse(encoded) as unknown;
      if (!Array.isArray(parsed)) throw new Error('not_an_array');
      const items = parsed as SecureQueueItem[];
      items.forEach(validateItem);
      return items;
    } catch {
      await this.storage.remove();
      throw new Error('secure_queue_corrupt_purged');
    }
  }

  private async write(items: SecureQueueItem[]): Promise<void> {
    if (items.length === 0) {
      await this.storage.remove();
      return;
    }
    const encoded = JSON.stringify(items);
    if (new TextEncoder().encode(encoded).byteLength > MAX_SERIALIZED_BYTES) {
      throw new Error('secure_queue_capacity_exceeded');
    }
    await this.storage.write(encoded);
  }

  async enqueue(input: QueueInput): Promise<SecureQueueItem> {
    const now = this.now().toISOString();
    const item: SecureQueueItem = {
      ...input,
      queueId: `${input.actionKind}:${input.idempotencyKey}`,
      queuedAt: now,
      retryCount: 0,
      status: 'pending_sync',
    };
    validateItem(item);
    let items = await this.read();
    items = items.filter((candidate) => new Date(candidate.expiresAt) > this.now());
    const existing = items.find((candidate) => candidate.queueId === item.queueId);
    if (existing) {
      if (canonical(existing.request) !== canonical(item.request)) {
        throw new Error('idempotency_key_rebound');
      }
      return existing;
    }
    if (items.length >= MAX_ITEMS) throw new Error('secure_queue_capacity_exceeded');
    await this.write([...items, item]);
    return item;
  }

  async pending(subjectId: string): Promise<SecureQueueItem[]> {
    const items = await this.sweepExpired();
    return items.filter(
      (item) => item.subjectId === subjectId && item.status === 'pending_sync',
    );
  }

  async statusCounts(subjectId: string): Promise<QueueStatusCounts> {
    if (!UUID.test(subjectId)) throw new Error('invalid_queue_scope');
    const items = (await this.sweepExpired()).filter((item) => item.subjectId === subjectId);
    return {
      pendingSync: items.filter((item) => item.status === 'pending_sync').length,
      conflict: items.filter((item) => item.status === 'conflict').length,
      terminalFailure: items.filter((item) => item.status === 'terminal_failure').length,
    };
  }

  async remove(queueId: string): Promise<void> {
    const items = await this.read();
    await this.write(items.filter((item) => item.queueId !== queueId));
  }

  async recordFailure(queueId: string, conflict = false): Promise<SecureQueueItem> {
    const items = await this.read();
    const index = items.findIndex((item) => item.queueId === queueId);
    if (index < 0) throw new Error('queue_item_not_found');
    const current = items[index];
    const retryCount = current.retryCount + 1;
    const updated: SecureQueueItem = {
      ...current,
      retryCount,
      status: conflict
        ? 'conflict'
        : retryCount >= current.maxRetries
          ? 'terminal_failure'
          : 'pending_sync',
    };
    items[index] = updated;
    await this.write(items);
    return updated;
  }

  async sweepExpired(): Promise<SecureQueueItem[]> {
    const items = await this.read();
    const active = items.filter((item) => new Date(item.expiresAt) > this.now());
    if (active.length !== items.length) await this.write(active);
    return active;
  }

  async purgeScope(subjectId: string, purpose?: string): Promise<void> {
    const items = await this.read();
    await this.write(items.filter(
      (item) => item.subjectId !== subjectId || (purpose !== undefined && item.purpose !== purpose),
    ));
  }

  async purgeAll(): Promise<void> {
    await this.requireAvailable();
    await this.storage.remove();
  }
}
