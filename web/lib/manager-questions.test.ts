import { describe, expect, it } from 'vitest';
import { parseManagerQuestions, questionsQuery } from './manager-questions';

const STORE = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const ID = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const CASE = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
const question = { note_id: ID, case_id: CASE, store_id: STORE, kind: 'question',
  result_ref: `manager-agent-case-question:${ID}`, body: '어느 지시를 먼저 적용할까요?',
  created_at: '2026-10-09T00:00:00Z', conflicting_instructions: false };
describe('private current questions', () => {
  it('uses the exact retained body and a verified Case link', () => {
    expect(parseManagerQuestions({ items: [question] }, STORE)).toEqual([{ ...question, href: `/cases/${CASE}?from=work` }]);
  });
  it('carries the conflict flag exactly and refuses a missing or non-boolean one', () => {
    expect(parseManagerQuestions({ items: [{ ...question, conflicting_instructions: true }] }, STORE)?.[0]
      .conflicting_instructions).toBe(true);
    const { conflicting_instructions: _omitted, ...withoutFlag } = question;
    expect(parseManagerQuestions({ items: [withoutFlag] }, STORE)).toBeNull();
    for (const value of ['true', 1, null]) {
      expect(parseManagerQuestions({ items: [{ ...question, conflicting_instructions: value }] }, STORE)).toBeNull();
    }
  });
  it('refuses another store, a mismatched note reference, leaked authority and duplicated items', () => {
    for (const changes of [{ store_id: CASE }, { result_ref: `manager-agent-case-question:${CASE}` },
      { actor_id: ID }, { kind: 'result' }, { case_id: '../case' }, { body: '' }, { body: 'a'.repeat(8001) }]) {
      expect(parseManagerQuestions({ items: [{ ...question, ...changes }] }, STORE)).toBeNull();
    }
    expect(parseManagerQuestions({ items: [question, question] }, STORE)).toBeNull();
  });
  it('requires one explicit store and forbids injected role or actor queries', () => {
    expect(questionsQuery(new URLSearchParams(`store_id=${STORE}`))).toEqual({ store_id: STORE });
    for (const query of ['', `store_id=${STORE}&store_id=${STORE}`, `store_id=${STORE}&role=owner`]) {
      expect(questionsQuery(new URLSearchParams(query))).toBeNull();
    }
  });
});
