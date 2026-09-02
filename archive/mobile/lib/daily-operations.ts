type JsonRecord = Record<string, unknown>;

export type DailySourceStatus = 'fresh' | 'stale' | 'unavailable';

export type DailyTaskView = {
  id: string;
  title: string;
  status: string;
  dueAt: string | null;
  hasEvidenceRef: boolean;
};

export type DailyManualEvidenceView = {
  id: string;
  manualId: string | null;
  status: string;
  capturedAt: string;
};

export type DailySourceView = {
  sourceMode: string;
  sourceModeLabel: string;
  observedAt: string;
  isStale: boolean;
  missingFieldCount: number;
};

export type DailyOperationsProjection =
  | {
      kind: 'ready';
      businessDate: string;
      projectionAsOf: string;
      sourceMode: string;
      sourceModeLabel: string;
      sourceStatus: DailySourceStatus;
      sourceStatusLabel: string;
      deliveryEvidenceLevel: string;
      effectCapability: string;
      tasks: DailyTaskView[];
      manualEvidence: DailyManualEvidenceView[];
      sources: DailySourceView[];
      totalTaskCount: number;
      completedTaskCount: number;
      pendingTaskCount: number;
      taskEvidenceRefCount: number;
      staleSourceCount: number;
      availableActions: string[];
    }
  | {
      kind: 'unavailable';
      reason: string;
    };

export const staffRightsNotice = {
  agentProposal:
    'Agent가 만든 안내는 제안 또는 사실 확인 요청이며, 점주가 확정한 지시로 자동 간주되지 않습니다.',
  purpose:
    '목적: 오늘 오픈·마감 운영과 본인에게 배정된 업무·증빙 상태를 확인합니다.',
  visibility:
    '가시성: 본인 업무·본인 근태·본인이 제출한 증빙만 직원 본인과 권한 있는 운영 담당자가 확인합니다.',
  refusal:
    '사실과 다르거나 수행하기 어려운 요청은 거절하거나 이의를 제기할 수 있습니다. 미응답·거절은 자동 불이익 근거로 사용되지 않습니다.',
  correction: {
    title: '출퇴근 정정 · A2 사람 검토',
    body: '본인 원기록을 선택해 정정을 요청하고 상태를 조회할 수 있습니다. 원기록은 수정하지 않으며 철회와 결정 이의제기는 별도 이력으로 남습니다.',
    actionAvailable: true,
  },
  vacancy: {
    title: '결원 응답 · 본인 직접 입력',
    body: '알림이나 앱 링크의 결원 ID에 가능·불가능·질문을 응답하고, 가능 응답 철회와 배정 이의를 제기할 수 있습니다. 거절·무응답은 자동 불이익으로 이어지지 않습니다.',
    actionAvailable: true,
  },
  pendingSync:
    'pending_sync는 기기 보호 저장소에 대기 중이라는 뜻이며, 서버 접수나 완료를 뜻하지 않습니다.',
  conflict:
    'conflict는 서버 상태와 맞지 않아 자동 덮어쓰기와 재시도를 멈춘 상태입니다. 새로고침으로 서버 상태를 확인한 뒤 운영 담당자에게 비교 확인 또는 이의제기를 요청하세요.',
} as const;

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const DATE_PATTERN = /^\d{4}-(0[1-9]|1[0-2])-([0-2]\d|3[01])$/;

function record(value: unknown): JsonRecord | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as JsonRecord
    : null;
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value.length > 0 ? value : null;
}

function nullableText(value: unknown): string | null | undefined {
  if (value === null) return null;
  return text(value) ?? undefined;
}

function stringList(value: unknown): string[] | null {
  if (!Array.isArray(value) || value.some((item) => typeof item !== 'string')) return null;
  return [...value];
}

export function sourceModeLabel(mode: string): string {
  const labels: Record<string, string> = {
    LIVE: '실시간 연동',
    USER_INPUT: '사용자 입력',
    CSV: 'CSV 입력',
    MANUAL_ATTESTATION: '수동 확인',
    MIXED: '여러 출처 혼합',
  };
  return labels[mode] ?? `서버 표기 ${mode}`;
}

export function buildDailyStatusPath(storeId: string, businessDate: string): string {
  if (!UUID_PATTERN.test(storeId)) throw new Error('invalid_store_id');
  if (!DATE_PATTERN.test(businessDate)) throw new Error('invalid_business_date');
  return `/v1/operations/daily-status?store_id=${encodeURIComponent(storeId)}&date=${encodeURIComponent(businessDate)}`;
}

export function unavailableDailyOperations(
  reason = '오픈·마감 현황을 불러오지 못했습니다.',
): DailyOperationsProjection {
  return { kind: 'unavailable', reason };
}

export function projectDailyOperations(payload: unknown): DailyOperationsProjection {
  const envelope = record(payload);
  const data = record(envelope?.data);
  const rawTasks = data?.tasks;
  const rawManualEvidence = data?.manual_checks;
  const rawSources = envelope?.source_evidence;
  const businessDate = text(data?.business_date);
  const projectionAsOf = text(envelope?.projection_as_of);
  const sourceMode = text(envelope?.data_source_mode);
  const deliveryEvidenceLevel = text(envelope?.delivery_evidence_level);
  const effectCapability = text(envelope?.effect_capability);
  const availableActions = stringList(envelope?.available_actions);

  if (
    !data
    || !Array.isArray(rawTasks)
    || !Array.isArray(rawManualEvidence)
    || !Array.isArray(rawSources)
    || !businessDate
    || !projectionAsOf
    || !sourceMode
    || !deliveryEvidenceLevel
    || !effectCapability
    || !availableActions
  ) {
    return unavailableDailyOperations('오픈·마감 응답 계약을 확인할 수 없습니다.');
  }

  const tasks: DailyTaskView[] = [];
  for (const value of rawTasks) {
    const item = record(value);
    const id = text(item?.id);
    const title = text(item?.title);
    const status = text(item?.status);
    const dueAt = nullableText(item?.due_at);
    const evidenceRef = nullableText(item?.evidence_ref);
    if (!item || !id || !title || !status || dueAt === undefined || evidenceRef === undefined) {
      return unavailableDailyOperations('오픈·마감 업무 응답 계약을 확인할 수 없습니다.');
    }
    tasks.push({ id, title, status, dueAt, hasEvidenceRef: evidenceRef !== null });
  }

  const manualEvidence: DailyManualEvidenceView[] = [];
  for (const value of rawManualEvidence) {
    const item = record(value);
    const id = text(item?.id);
    const manualId = nullableText(item?.manual_id);
    const status = text(item?.status);
    const capturedAt = text(item?.captured_at);
    if (!item || !id || manualId === undefined || !status || !capturedAt) {
      return unavailableDailyOperations('오픈·마감 증빙 응답 계약을 확인할 수 없습니다.');
    }
    manualEvidence.push({ id, manualId, status, capturedAt });
  }

  const sources: DailySourceView[] = [];
  for (const value of rawSources) {
    const item = record(value);
    const freshness = record(item?.freshness);
    const source = text(item?.source_mode);
    const observedAt = text(item?.observed_at);
    const missingFields = stringList(freshness?.missing_fields);
    if (
      !item
      || !freshness
      || !source
      || !observedAt
      || typeof freshness.is_stale !== 'boolean'
      || !missingFields
    ) {
      return unavailableDailyOperations('오픈·마감 출처 응답 계약을 확인할 수 없습니다.');
    }
    sources.push({
      sourceMode: source,
      sourceModeLabel: sourceModeLabel(source),
      observedAt,
      isStale: freshness.is_stale,
      missingFieldCount: missingFields.length,
    });
  }

  const completedTaskCount = tasks.filter((item) => item.status === 'done').length;
  const staleSourceCount = sources.filter((item) => item.isStale).length;
  const sourceStatus: DailySourceStatus = sources.length === 0
    ? 'unavailable'
    : staleSourceCount > 0
      ? 'stale'
      : 'fresh';
  const sourceStatusLabel = sourceStatus === 'fresh'
    ? '출처 최신 상태'
    : sourceStatus === 'stale'
      ? `오래되었거나 불완전한 출처 ${staleSourceCount}건`
      : '조회된 출처 기록 없음';

  return {
    kind: 'ready',
    businessDate,
    projectionAsOf,
    sourceMode,
    sourceModeLabel: sourceModeLabel(sourceMode),
    sourceStatus,
    sourceStatusLabel,
    deliveryEvidenceLevel,
    effectCapability,
    tasks,
    manualEvidence,
    sources,
    totalTaskCount: tasks.length,
    completedTaskCount,
    pendingTaskCount: tasks.length - completedTaskCount,
    taskEvidenceRefCount: tasks.filter((item) => item.hasEvidenceRef).length,
    staleSourceCount,
    availableActions,
  };
}
