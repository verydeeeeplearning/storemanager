export const STORE = 'aaaaaaaa-1111-1111-1111-111111111111';
export const TEMPLATE = 'bbbbbbbb-1111-4111-8111-111111111111';
export const SESSION_ID = 'cccccccc-1111-4111-8111-111111111111';
export const declaration = {
  declarationRef: `template:${TEMPLATE}@1`, contentSha256: 'a'.repeat(64), operationKind: 'open',
  timezone: 'Asia/Seoul', calendarRule: 'daily', recurrence: null, recurrenceExpr: null,
  triggerKind: 'schedule', anchor: 'forward', leadDays: [], gates: [],
  items: ['z-first', 'a-second'].map((itemId, index) => ({
    itemId, label: index === 0 ? '첫 번째 지시' : '두 번째 지시', requiredRole: 'staff',
    dueOffsetMinutes: index * 10, severityOnMiss: 'warning', privacyClass: 'internal',
    evidenceRule: { allowedKinds: ['acknowledgment'], minimumCount: 1, acknowledgmentRequired: false },
    standardText: index === 0 ? '먼저 확인할 본사 기준' : null, provisional: index === 1,
    defaultSource: index === 1 ? 'industry:test-only' : null, dependsOn: index === 1 ? ['z-first'] : [],
  })),
};
export const effective = { data: {
  storeId: STORE, operationKind: 'open', observedAt: '2026-09-10T00:00:00Z',
  layer: 'brand', overridden: false, declaration,
  effectiveFrom: '2026-09-01T00:00:00Z', schedulingAvailability: 'available',
} };
export const command = {
  storeId: STORE, operationKind: 'open', businessDate: '2026-09-10',
  templateVersion: 1, dueAt: '2026-09-10T09:00:00Z',
  declarationRef: declaration.declarationRef, expectedContentSha256: declaration.contentSha256,
  assignments: [{ itemId: 'z-first', assigneeId: 'staff-1' }, { itemId: 'a-second', assigneeId: 'staff-1' }],
};
export const session = { data: {
  sessionId: SESSION_ID, storeId: STORE, operationKind: 'open', businessDate: '2026-09-10',
  templateId: TEMPLATE, templateVersion: 1, templateSha256: declaration.contentSha256,
  dueAt: command.dueAt, lifecycle: 'scheduled', version: 1, attentionRequired: false,
  declaration,
  items: [...declaration.items].reverse().map((item) => ({
    ...item, status: 'missing', assigneeId: 'staff-1', evidence: [],
  })),
} };
export const members = { items: [
  { assignee_id: 'staff-1', name: '김직원', role: 'staff', is_self: false },
  { assignee_id: 'manager-1', name: '박매니저', role: 'store_manager', is_self: true },
] };
