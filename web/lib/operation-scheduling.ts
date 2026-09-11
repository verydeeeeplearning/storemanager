import type { components } from '@/lib/api/generated';
import { isDistributionId, parseDeclarationSnapshot, type DeclarationSnapshot } from '@/lib/operation-distributions';

export type EffectiveDeclaration = Omit<components['schemas']['OperationEffectiveDeclarationDTO'], 'declaration'> & { declaration: DeclarationSnapshot | null };
export type ExplicitSessionCommand = {
  storeId: string; operationKind: 'open' | 'close'; businessDate: string; templateVersion: number;
  dueAt: string; declarationRef: string; expectedContentSha256: string;
  assignments: { itemId: string; assigneeId: string }[];
};
const REF = /^template:([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})@([1-9][0-9]*)$/i;
const HASH = /^[a-f0-9]{64}$/;
const row = (value: unknown): Record<string, unknown> | null => value !== null && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : null;
const text = (value: unknown, max: number): value is string => typeof value === 'string' && value.trim().length > 0 && value.length <= max;
const instant = (value: unknown): value is string => typeof value === 'string' && /(?:Z|[+-]\d\d:\d\d)$/.test(value) && Number.isFinite(Date.parse(value));
const kind = (value: unknown): value is 'open' | 'close' => value === 'open' || value === 'close';

export function operationStoreId(query: URLSearchParams): string | null {
  const values = query.getAll('storeId');
  return values.length === 1 && isDistributionId(values[0]) ? values[0].toLowerCase() : null;
}
export function effectiveQuery(query: URLSearchParams): { storeId: string; operationKind: string } | null {
  const storeId = operationStoreId(query); const operationKind = query.get('operationKind');
  return storeId && kind(operationKind) && query.getAll('operationKind').length === 1
    && [...query.keys()].every((key) => ['storeId', 'operationKind'].includes(key)) ? { storeId, operationKind } : null;
}
export function validInstructionSnapshot(value: unknown): DeclarationSnapshot | null {
  const declaration = parseDeclarationSnapshot(value);
  if (!declaration || !REF.test(declaration.declarationRef) || declaration.items.length === 0
    || new Set(declaration.items.map((item) => item.itemId)).size !== declaration.items.length) return null;
  const ids = new Set(declaration.items.map((item) => item.itemId));
  return declaration.items.every((item) => item.dependsOn.every((id) => ids.has(id))) ? declaration : null;
}
export function parseEffectiveDeclaration(payload: unknown, storeId: string, operationKind: string): EffectiveDeclaration | null {
  const data = row(row(payload)?.data);
  if (!data || data.storeId !== storeId || data.operationKind !== operationKind || !instant(data.observedAt)
    || typeof data.overridden !== 'boolean' || !['brand', 'store', 'none'].includes(String(data.layer))) return null;
  if (data.layer === 'none') {
    return data.declaration === null && data.effectiveFrom === null && data.overridden === false
      && data.schedulingAvailability === 'no_effective_declaration' ? data as EffectiveDeclaration : null;
  }
  const declaration = validInstructionSnapshot(data.declaration);
  if (!declaration || declaration.operationKind !== operationKind || !instant(data.effectiveFrom)
    || Date.parse(data.effectiveFrom) > Date.parse(data.observedAt)
    || (data.layer === 'brand' && data.overridden)
    || data.schedulingAvailability !== (declaration.gates.length ? 'gate_evaluation_unavailable' : 'available')) return null;
  return { ...data, declaration } as EffectiveDeclaration;
}
export function explicitSessionCommand(value: unknown): ExplicitSessionCommand | null {
  const data = row(value);
  if (!data || Object.keys(data).some((key) => !['storeId','operationKind','businessDate','templateVersion','dueAt','declarationRef','expectedContentSha256','assignments'].includes(key))
    || !isDistributionId(data.storeId) || !kind(data.operationKind) || !text(data.businessDate, 10)
    || !/^\d{4}-\d\d-\d\d$/.test(data.businessDate) || !Number.isFinite(Date.parse(`${data.businessDate}T00:00:00Z`))
    || new Date(`${data.businessDate}T00:00:00Z`).toISOString().slice(0,10) !== data.businessDate
    || !Number.isSafeInteger(data.templateVersion) || Number(data.templateVersion) < 1
    || !instant(data.dueAt) || !text(data.declarationRef, 100) || !HASH.test(String(data.expectedContentSha256))
    || !Array.isArray(data.assignments) || data.assignments.length < 1 || data.assignments.length > 100) return null;
  const ref = REF.exec(data.declarationRef);
  if (!ref || Number(ref[2]) !== data.templateVersion) return null;
  const assignments: ExplicitSessionCommand['assignments'] = [];
  for (const value of data.assignments) {
    const item = row(value);
    if (!item || Object.keys(item).length !== 2 || !text(item.itemId,100) || !text(item.assigneeId,200)) return null;
    assignments.push({ itemId: item.itemId, assigneeId: item.assigneeId });
  }
  if (new Set(assignments.map((item) => item.itemId)).size !== assignments.length) return null;
  return { storeId: data.storeId.toLowerCase(), operationKind: data.operationKind,
    businessDate: data.businessDate, templateVersion: Number(data.templateVersion), dueAt: data.dueAt,
    declarationRef: `template:${ref[1].toLowerCase()}@${ref[2]}`, expectedContentSha256: String(data.expectedContentSha256), assignments };
}
export function sessionCreationMessage(status: number): string {
  if (status === 409) return '기준이 바뀌었거나 같은 날짜의 점검이 이미 있습니다. 최신 기준과 점검 목록을 확인한 뒤 다시 검토해 주세요.';
  if (status === 403) return '이 매장의 점검을 만들 권한이 없습니다. 현재 매장과 역할을 확인해 주세요.';
  if (status === 401) return '세션이 만료되었습니다. 다시 로그인해 주세요.';
  if (status === 422 || status === 400) return '담당자의 현재 매장·역할과 입력 내용을 확인해 주세요.';
  if (status === 429) return '요청이 많아 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.';
  if (status === 503) return '점검 기능을 현재 사용할 수 없습니다. 설정 또는 서비스 상태를 확인해 주세요.';
  if (status >= 400 && status < 500) return '요청을 처리하지 못했습니다. 매장과 입력 내용을 다시 확인해 주세요.';
  return '생성 결과를 확인하지 못했습니다. 아래에서 같은 요청으로 결과를 다시 확인할 수 있습니다.';
}
