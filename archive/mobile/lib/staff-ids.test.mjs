import assert from 'node:assert/strict';
import test from 'node:test';
import { ACTOR_PREFIX_LENGTH, newIncidentReportId } from './staff-ids.ts';

const ACTOR = '33333333-3333-4333-a333-333333333333';

test('🔒 carries only the actor id prefix — not the whole uuid', () => {
  // 이 문자열은 오프라인 큐·로그·서버로 흘러간다. 전체 UUID를 실으면 안 된다.
  const id = newIncidentReportId(ACTOR, () => 1, () => 0.5);
  assert.ok(!id.includes(ACTOR), id);
  assert.ok(id.startsWith(ACTOR.slice(0, ACTOR_PREFIX_LENGTH)), id);
});

test('keeps the three-part shape the offline queue depends on', () => {
  // 형식이 무너지면 재전송이 중복 접수가 된다 — 멱등키로 쓰인다.
  const id = newIncidentReportId(ACTOR, () => 1_700_000_000_000, () => 0.123456789);
  assert.equal(id.split('-').length, 3, id);
});

test('is deterministic for a fixed clock and random source', () => {
  const a = newIncidentReportId(ACTOR, () => 42, () => 0.25);
  const b = newIncidentReportId(ACTOR, () => 42, () => 0.25);
  assert.equal(a, b);
});

test('changes when the clock advances', () => {
  const a = newIncidentReportId(ACTOR, () => 1, () => 0.25);
  const b = newIncidentReportId(ACTOR, () => 2, () => 0.25);
  assert.notEqual(a, b);
});

test('changes when the random source differs even within the same millisecond', () => {
  // 같은 밀리초에 두 번 접수하는 경우가 실제로 있다(빠른 재시도).
  const a = newIncidentReportId(ACTOR, () => 1, () => 0.11);
  const b = newIncidentReportId(ACTOR, () => 1, () => 0.99);
  assert.notEqual(a, b);
});

test('tolerates a short actor id without throwing', () => {
  const id = newIncidentReportId('abc', () => 1, () => 0.5);
  assert.ok(id.startsWith('abc-'), id);
});
