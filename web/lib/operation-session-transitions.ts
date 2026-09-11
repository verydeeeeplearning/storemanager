import { isDistributionId as isUuid } from './operation-distributions';

export type SessionTransition = {
  storeId: string; oldSessionId: string; newSessionId: string;
  oldDeclarationRef: string; newDeclarationRef: string; reason: string;
};

export function parseSessionTransitions(value: unknown): SessionTransition[] | null {
  if (value === undefined) return [];
  if (!Array.isArray(value)) return null;
  const result: SessionTransition[] = [];
  for (const entry of value) {
    if (!entry || typeof entry !== 'object' || !isUuid(entry.storeId)
      || !isUuid(entry.oldSessionId) || !isUuid(entry.newSessionId) || entry.oldSessionId === entry.newSessionId
      || typeof entry.oldDeclarationRef !== 'string' || !/^template:[0-9a-f-]{36}@[1-9]\d*$/.test(entry.oldDeclarationRef)
      || typeof entry.newDeclarationRef !== 'string' || !/^template:[0-9a-f-]{36}@[1-9]\d*$/.test(entry.newDeclarationRef)
      || typeof entry.reason !== 'string' || !entry.reason.trim() || entry.reason.length > 1000) return null;
    result.push({ storeId: entry.storeId, oldSessionId: entry.oldSessionId, newSessionId: entry.newSessionId,
      oldDeclarationRef: entry.oldDeclarationRef, newDeclarationRef: entry.newDeclarationRef, reason: entry.reason });
  }
  return new Set(result.map((row) => row.oldSessionId)).size === result.length
    && new Set(result.map((row) => row.newSessionId)).size === result.length ? result : null;
}
