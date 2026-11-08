import { expect, it } from 'vitest';
import { offboardingCommand, parseReturnArtifact } from './data-return';

const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
it('requires a valid scope and cutoff, and refuses caller identity fields', () => {
  const body = { storeId: id, effectiveAt: '2026-09-11T00:00:00Z', returnCutoffAt: '2026-09-10T00:00:00Z',
    returnKinds: ['sales'], authorityRef: 'contract:synthetic' };
  expect(offboardingCommand(body)).toEqual(body);
  expect(offboardingCommand({ ...body, actorId: id })).toBeNull();
  expect(offboardingCommand({ ...body, returnCutoffAt: '2026-09-12T00:00:00Z' })).toBeNull();
  expect(offboardingCommand({ ...body, returnKinds: ['credentials'] })).toBeNull();
});
it('binds the downloadable artifact reference to its actual id and digest', () => {
  const hash = 'a'.repeat(64);
  const item = { artifactId: id, artifactRef: `urn:storeos:return:${id}:${hash}`, version: 1,
    contentSha256: hash, byteCount: 200, rowCounts: { sales: 1 }, preparedAt: '2026-09-11T00:00:00Z' };
  expect(parseReturnArtifact({ status: 'prepared', item })).toEqual(item);
  expect(parseReturnArtifact({ status: 'prepared', item: { ...item, artifactRef: 'https://unverified.invalid/file' } })).toBeNull();
});
it('accepts the manager record kinds as a return scope', () => {
  const body = { storeId: id, effectiveAt: '2026-09-11T00:00:00Z', returnCutoffAt: '2026-09-10T00:00:00Z',
    returnKinds: ['manager_conversations', 'manager_intents', 'manager_cases', 'manager_memory', 'agent_workspace'],
    authorityRef: 'contract:synthetic' };
  expect(offboardingCommand(body)).toEqual(body);
  expect(offboardingCommand({ ...body, returnKinds: ['manager_conversation'] })).toBeNull();
});

it('세무 자료의 원장과 실제 준비본을 반환 범위에서 선택할 수 있다', () => {
  const body = { storeId: id, effectiveAt: '2026-10-18T00:00:00Z', returnCutoffAt: '2026-10-17T00:00:00Z',
    returnKinds: ['tax_handoff_recipients', 'tax_handoff_recipient_revocations', 'tax_handoff_evidence_policies',
      'tax_handoff_evidence_links', 'tax_handoff_evidence_link_changes', 'tax_handoff_packets', 'tax_handoff_packet_approvals', 'tax_handoff_owner_reports'],
    authorityRef: 'contract:synthetic' };
  expect(offboardingCommand(body)).toEqual(body);
});
