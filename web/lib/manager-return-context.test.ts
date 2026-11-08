import { expect, it } from 'vitest';
import { managerConversationLocation, managerReturnContext, managerReturnHref, readConversationTask } from './manager-return-context';
const ID = '11111111-1111-4111-8111-111111111111';
it('builds a local return path only from complete opaque context', () => {
  const context = managerReturnContext({ conversation_id: ID, message_id: ID, store_id: ID });
  expect(managerReturnHref(context)).toContain(`/manager?conversation_id=${ID}`);
  expect(managerReturnContext({ conversation_id: 'https://elsewhere.test', message_id: ID, store_id: ID })).toBeNull();
  expect(managerReturnHref(managerReturnContext({ conversation_id: ID }))).toBe('/manager');
});
it('keeps a requested Task opaque and verifies its current private conversation before selection', () => {
  const context = { conversation_id: ID, message_id: ID, store_id: ID };
  expect(managerReturnHref(managerConversationLocation({ ...context, target_case_id: ID })))
    .toContain(`target_case_id=${ID}`);
  expect(managerConversationLocation({ ...context, target_case_id: '../other' })).toBeNull();
  const task = { case: { case_id: ID, store_id: ID, title: '근무표 확인', kind: 'task' }, conversation_context: context };
  expect(readConversationTask(task, ID, ID, [ID])).toEqual({ title: '근무표 확인', storeId: ID });
  expect(readConversationTask(task, ID, 'other-conversation', [ID])).toBeNull();
  expect(readConversationTask(task, ID, ID, [])).toBeNull();
  expect(readConversationTask({ ...task, case: { ...task.case, kind: 'decision' } }, ID, ID, [ID])).toBeNull();
});
