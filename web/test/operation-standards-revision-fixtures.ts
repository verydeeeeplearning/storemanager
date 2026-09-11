import type { ManualPlan } from '@/lib/operation-standards';

export const TEMPLATE = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
export const STORE = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
export const OTHER_STORE = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
export const stores = [{ id: STORE, name: '서면점' }, { id: OTHER_STORE, name: '광안점' }];
export const manualBody: ManualPlan = {
  operationKind: 'open', timezone: 'Asia/Seoul', calendarRule: 'daily', items: [{
    itemId: 'z-first', label: '개점 준비 확인', requiredRole: 'staff', dueOffsetMinutes: 30,
    severityOnMiss: 'warning', evidenceRule: { allowedKinds: ['acknowledgment'], minimumCount: 1, acknowledgmentRequired: true },
    privacyClass: 'internal', standardText: '입구와 준비 상태를 확인합니다.', dependsOn: [],
  }, {
    itemId: 'a-second', label: '서비스 시작 확인', requiredRole: 'staff', dueOffsetMinutes: 45,
    severityOnMiss: 'warning', evidenceRule: { allowedKinds: ['check'], minimumCount: 1, acknowledgmentRequired: false },
    privacyClass: 'internal', standardText: null, dependsOn: ['z-first'],
  }],
};
export function source(version = 1, storeId: string | null = null, body = manualBody) {
  return {
    templateId: storeId ?? TEMPLATE, templateVersion: version, storeId,
    effectiveFrom: version >= 3 ? '2027-09-10T00:00:00Z' : '2026-09-01T00:00:00Z',
    declaration: {
      declarationRef: `template:${storeId ?? TEMPLATE}@${version}`, contentSha256: String(version).repeat(64),
      operationKind: body.operationKind, timezone: body.timezone!, calendarRule: body.calendarRule!,
      items: body.items.map((item) => ({ ...item, provisional: false, defaultSource: null })),
      recurrence: null, recurrenceExpr: null, triggerKind: 'schedule', anchor: 'forward', leadDays: [], gates: [],
    }, manualBody: body, unsupportedFields: [],
  };
}
export function head(version = 1, storeId: string | null = null, inherited = false) {
  return { storeId, operationKind: 'open', observedAt: '2026-09-10T00:00:00Z',
    layer: storeId && !inherited ? 'store' : version || inherited ? 'brand' : 'none', overridden: false,
    effective: version || inherited ? source(Math.min(version || 1, 2), inherited ? null : storeId) : null,
    head: version ? source(version, storeId) : null };
}
export const jsonResponse = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
export function saved(command: { draftId: string; storeId: string | null; expectedBaseVersion: number; body: ManualPlan }) {
  return { draftId: command.draftId, templateId: command.storeId ?? TEMPLATE, storeId: command.storeId,
    revision: 1, baseVersion: command.expectedBaseVersion, body: command.body, bodyDigest: 'a'.repeat(64),
    missingFields: [], isEffectiveDeclaration: false };
}
