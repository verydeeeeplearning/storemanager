import { describe, expect, it } from 'vitest';
import { explicitSessionCommand, parseEffectiveDeclaration } from '@/lib/operation-scheduling';
import { orderedSessionItems, parseSession, sessionDependencyMessage } from '@/lib/operation-session';
import { command, declaration, effective, session, STORE } from '@/lib/operation-scheduling.test-data';

describe('current-effective declaration contract', () => {
  it.each([
    { ...effective.data, storeId:'another' }, { ...effective.data, operationKind:'close' },
    { ...effective.data, effectiveFrom:'2099-01-01T00:00:00Z' },
    { ...effective.data, layer:'none' }, { ...effective.data, overridden:true },
    { ...effective.data, declaration:{ ...declaration, declarationRef:'anything' } },
    { ...effective.data, declaration:{ ...declaration, items:[declaration.items[0],declaration.items[0]] } },
    { ...effective.data, declaration:{ ...declaration, gates:[{ gateId:'g', condition:'unknown', onViolation:'block' }] } },
  ])('rejects a wrong scope, time, identity or availability claim', (data) => {
    expect(parseEffectiveDeclaration({ data }, STORE, 'open')).toBeNull();
  });
  it('does not infer an absent nullable declaration field', () => {
    const { declaration:_unused, ...rest } = effective.data;
    void _unused;
    expect(parseEffectiveDeclaration({ data:{ ...rest, layer:'none', effectiveFrom:null, schedulingAvailability:'no_effective_declaration' } }, STORE, 'open')).toBeNull();
  });
});
describe('exact reviewed command', () => {
  it.each([
    { ...command, businessDate:'2026-02-31' }, { ...command, dueAt:'2026-09-10T10:00' },
    { ...command, declarationRef:`template:${STORE}@2` },
    { ...command, assignments:[command.assignments[0],command.assignments[0]] },
    { ...command, assignments:[{ ...command.assignments[0], role:'owner' }] },
  ])('rejects malformed commands before transport', (body) => expect(explicitSessionCommand(body)).toBeNull());
});
describe('assigned projection and dependency readiness', () => {
  it('joins visible execution rows by ID in declaration author order', () => {
    const parsed = parseSession(session)!;
    expect(parsed.items.map((item) => item.itemId)).toEqual(['a-second','z-first']);
    expect(orderedSessionItems(parsed).map((item) => item.itemId)).toEqual(['z-first','a-second']);
  });
  it.each([true,false,null])('uses server readiness %s without revealing hidden predecessor rows', (readiness) => {
    const data = { ...session.data, items:[{ ...session.data.items[0], dependenciesSatisfied:readiness }] };
    const parsed = parseSession({ data })!;
    expect(parsed.items).toHaveLength(1);
    expect(sessionDependencyMessage(parsed, parsed.items[0]) === null).toBe(readiness === true);
  });
  it.each(['done','waived','missing'])('falls back only to visible predecessor status %s', (status) => {
    const parsed = parseSession({ data:{ ...session.data, items:[session.data.items[0],{ ...session.data.items[1],status }] } })!;
    expect(sessionDependencyMessage(parsed, parsed.items[0]) === null).toBe(status !== 'missing');
  });
  it('rejects a malformed authoritative readiness hint', () => {
    expect(parseSession({ data:{ ...session.data, items:[{ ...session.data.items[0], dependenciesSatisfied:'true' }] } })).toBeNull();
  });
});


it('an authoritative false hint blocks even a legacy snapshot with no visible dependencies', () => {
  const parsed = parseSession({ data:{ ...session.data, declaration:null,
    items:[{ ...session.data.items[0], dependsOn:[], dependenciesSatisfied:false }] } })!;
  expect(sessionDependencyMessage(parsed,parsed.items[0])).toBe('선행 항목 완료 후 확인할 수 있습니다.');
});
