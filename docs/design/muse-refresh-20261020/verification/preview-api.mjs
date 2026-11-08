// Local visual verification only. No database, model, or external service.
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
const store = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const conversation = { conversation_id: 'dddddddd-dddd-4ddd-8ddd-dddddddddddd', version: 3,
  last_sequence: 2, status: 'active', store_ids: [store], created_at: '2026-10-20T00:00:00Z',
  updated_at: '2026-10-20T00:00:05Z', expires_at: '2026-11-20T00:00:00Z' };
const messages = [
  { message_id: 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee', sequence: 1, role: 'user',
    text: '이번 주 우유가 부족하지 않게 챙겨 줘. 재고부터 확인해 줘.',
    created_at: '2026-10-20T00:00:00Z',
    processing: { status: 'completed', result_message_id: 'answer-1', error_code: null } },
  { message_id: 'answer-1', sequence: 2, role: 'assistant',
    text: '우유 재고를 확인할 업무를 준비했어요.\n매장 재고와 이번 주 예상 사용량을 확인해 부족한 수량을 정리할게요.',
    created_at: '2026-10-20T00:00:05Z' },
];
const caseBase = { store_id: store, feature_id: 'F05', primary_capability_id: 'f05_margin',
  kind: 'task', lifecycle: 'planned', severity: 'normal', user_attention: 'none', confidence: .5,
  execution_status: 'not_executed', status_basis: 'unknown', retry_state: 'none',
  cancel_outcome: 'none', available_actions: [], evidence_count: 0, version: 1, updated_at: '2026-10-20T00:00:00Z' };
const cases = [
  { ...caseBase, case_id: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc', title: '이번 주 우유 재고 확인', lifecycle: 'assessing' },
  { ...caseBase, case_id: 'cccccccc-cccc-4ccc-8ccc-cccccccccccd', title: '주말 근무표 준비' },
  { ...caseBase, case_id: 'cccccccc-cccc-4ccc-8ccc-ccccccccccce', title: '지난주 상품별 마진 확인', lifecycle: 'resolved' },
];
assert(messages.length === conversation.last_sequence && cases.every(c => c.store_id === store));
const responses = {
  '/health': { synthetic: true },
  '/v1/onboarding/status': { workspaceState: 'ONBOARDING_ACTIVE', ddayAt: '2026-10-01T00:00:00+09:00',
    daysRemaining: 0, billing: { state: 'PAYMENT_ACTIVE', billableStores: 1 },
    stores: [{ id: store, name: '성수점 · 디자인 검증용', address: '합성 주소', mapState: 'MATCH_CONFIRMED',
      onboardingState: 'STORE_ACTIVE', mapPlaceRef: 'synthetic-place', candidates: [] }] },
  '/v1/manager/conversations': { items: [conversation], next_cursor: null },
  [`/v1/manager/conversations/${conversation.conversation_id}`]: conversation,
  [`/v1/manager/conversations/${conversation.conversation_id}/messages`]: { items: messages, next_cursor: null },
  '/v1/manager/cases': { items: cases, next_cursor: null },
  '/v1/manager/questions': { items: [] },
  '/v1/manager/memories': { items: [], next_cursor: null },
  '/v1/manager/goals': { items: [], next_cursor: null },
  '/v1/manager/intents': { items: [], next_cursor: null },
};
createServer(async (request, response) => {
  const path = new URL(request.url, 'http://127.0.0.1').pathname;
  let status = 200;
  let payload = responses[path];
  if (request.method === 'POST' && path === '/__reset') {
    messages.splice(2);
    conversation.version = 3;
    conversation.last_sequence = 2;
    payload = { synthetic: true };
  } else if (request.method === 'POST' && path.endsWith('/messages')) {
    let raw = '';
    for await (const chunk of request) raw += chunk;
    const body = JSON.parse(raw);
    assert.equal(typeof body.message, 'string');
    if (!messages.some(m => m.message_id === body.client_message_id)) {
      messages.push({ message_id: body.client_message_id, sequence: messages.length + 1,
        role: 'user', text: body.message, created_at: new Date().toISOString(),
        processing: { status: 'completed', result_message_id: null, error_code: null } });
      conversation.version += 1;
      conversation.last_sequence = messages.length;
    }
    payload = { conversation_id: conversation.conversation_id, message_id: body.client_message_id };
  } else if (request.method !== 'GET') { status = 405; payload = {}; }
  else if (!payload) { status = 404; payload = { detail: 'visual_fixture_not_available' }; }
  response.writeHead(status, { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' });
  response.end(JSON.stringify(payload));
}).listen(33280, '127.0.0.1', () => console.log('Synthetic UI API at 127.0.0.1:33280'));
