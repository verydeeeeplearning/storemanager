import { describe, expect, it } from 'vitest';
import { draftCreateCommand, parseDraft, parseStandardHead, parseStandardSource } from './operation-standards';
import { head, manualBody, source, saved, STORE, TEMPLATE } from '@/test/operation-standards-revision-fixtures';

describe('HQ03 revision read boundary', () => {
  it('accepts existing PostgreSQL UUIDs through read, create and saved draft boundaries', () => {
    const storeId = 'aaaaaaaa-1111-1111-1111-111111111111';
    const command = { draftId: TEMPLATE, storeId, expectedBaseVersion: 0, body: manualBody };
    expect(parseStandardHead(head(0, storeId, true))?.storeId).toBe(storeId);
    expect(draftCreateCommand(command)).toEqual(command);
    expect(parseDraft(saved(command))?.storeId).toBe(storeId);
    expect(draftCreateCommand({ ...command, storeId: '------------------------------------' })).toBeNull();
  });
  it('keeps the future target head separate from the current effective source', () => {
    const parsed = parseStandardHead(head(3));
    expect(parsed?.head?.templateVersion).toBe(3);
    expect(parsed?.effective?.templateVersion).toBe(2);
  });
  it('accepts inherited content with no target head for the first store exception', () => {
    const parsed = parseStandardHead(head(0, STORE, true));
    expect(parsed?.storeId).toBe(STORE);
    expect(parsed?.head).toBeNull();
    expect(parsed?.effective?.storeId).toBeNull();
  });
  it('preserves manual item order, evidence, dependencies, and source identity', () => {
    expect(parseStandardSource(source())?.manualBody).toEqual(manualBody);
    expect(parseStandardSource({ ...source(), templateVersion: 2 })).toBeNull();
    expect(parseStandardSource({ ...source(), manualBody: { ...manualBody, operationKind: 'close' } })).toBeNull();
  });
  it('keeps unsupported source fields read-only and refuses contradictory editable bodies', () => {
    const raw = { ...source(), manualBody: null, unsupportedFields: ['gates'],
      declaration: { ...source().declaration, gates: [{ gateId: 'preflight', condition: '확인 근거 필요', onViolation: 'warn' }] } };
    expect(parseStandardSource(raw)?.declaration.gates).toEqual(raw.declaration.gates);
    expect(parseStandardSource(raw)?.manualBody).toBeNull();
    expect(parseStandardSource({ ...raw, manualBody })).toBeNull();
  });
  it('rejects mismatched target scope, operation, layer and future effective claims', () => {
    expect(parseStandardHead({ ...head(), head: source(1, STORE) })).toBeNull();
    expect(parseStandardHead({ ...head(), operationKind: 'close' })).toBeNull();
    expect(parseStandardHead({ ...head(), layer: 'store' })).toBeNull();
    expect(parseStandardHead({ ...head(3), effective: source(3) })).toBeNull();
  });
});
