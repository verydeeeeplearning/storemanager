// 로컬 합성 API입니다. 질문 답변도 메모리만 바꾸며 DB·모델·공급자를 호출하지 않습니다.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createServer } from 'node:http';

const fixture = JSON.parse(readFileSync(new URL('./data.json', import.meta.url), 'utf8'));
const notificationCases = JSON.parse(readFileSync(new URL('./notification-cases.json', import.meta.url), 'utf8'));
assert(fixture.cycles.length === 2 && fixture.cycles.every((cycle) => cycle.confirmed_version === 1));
const responses = {
  '/health': { ready: true, synthetic: true },
  '/v1/onboarding/status': {
    workspaceState: 'ONBOARDING_ACTIVE', ddayAt: '2026-10-01T00:00:00+09:00', daysRemaining: 0,
    billing: { state: 'PAYMENT_ACTIVE', billableStores: 1 },
    stores: [{ id: fixture.storeId, name: '합성 매장', address: '합성 주소', mapState: 'MATCH_CONFIRMED',
      onboardingState: 'STORE_ACTIVE', mapPlaceRef: 'synthetic-place', candidates: [] }],
  },
  '/v1/schedules': { data: { external_effect_count: 0, static_prototype: false,
    current_drafts: [], confirmed_shifts: [], cycles: fixture.cycles } },
};
// Public DTOs captured from synthetic native PG scenarios; the browser uses local API fixtures.
for (const detail of Object.values(notificationCases)) {
  responses[`/v1/manager/cases/${detail.case.case_id}`] = detail;
  responses[`/v1/manager/cases/${detail.case.case_id}/events`] = { items: [], next_cursor: null };
  const stores = responses['/v1/onboarding/status'].stores;
  if (!stores.some((store) => store.id === detail.case.store_id)) {
    stores.push({ ...stores[0], id: detail.case.store_id, name: '합성 점주 매장' });
  }
}
const replyReceipts = new Map();
const questionFor = (detail) => {
  const ref = detail.evidence.find((item) => item.ref?.startsWith('manager-agent-case-question:'))?.ref;
  return ref ? { note_id: ref.split(':').at(-1), case_id: detail.case.case_id, store_id: detail.case.store_id,
    kind: 'question', result_ref: ref, body: '합성 질문: 이 업무에 필요한 자료를 알려 주세요.',
    created_at: detail.case.updated_at, conflicting_instructions: false } : null;
};
createServer(async (request, response) => {
  const url = new URL(request.url, 'http://127.0.0.1');
  const path = url.pathname;
  const send = (status, payload) => {
    response.writeHead(status, { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' });
    response.end(JSON.stringify(payload));
  };
  if (request.method === 'GET' && path === '/v1/manager/questions') {
    const detail = Object.values(notificationCases).find((item) => item.case.case_id === url.searchParams.get('case_id')
      && item.case.store_id === url.searchParams.get('store_id') && item.state === 'needs_takeover');
    const question = detail && questionFor(detail);
    send(200, { items: question ? [question] : [] }); return;
  }
  if (request.method === 'POST' && /^\/v1\/manager\/questions\/[^/]+\/reply$/.test(path)) {
    const note = path.split('/').at(-2);
    let raw = '';
    for await (const chunk of request) { raw += chunk; if (raw.length > 8192) break; }
    let body;
    try { body = JSON.parse(raw); } catch { send(422, {}); return; }
    const key = request.headers['idempotency-key'];
    const prior = replyReceipts.get(note);
    if (prior) {
      send(prior.key === key && prior.raw === raw ? 200 : 409, prior.result); return;
    }
    const detail = Object.values(notificationCases).find((item) => questionFor(item)?.note_id === note);
    if (!detail || body.store_id !== detail.case.store_id || !body.body || !key) { send(422, {}); return; }
    const next = new Date(Date.now() + 60000).toISOString();
    const result = { note_id: note, case_id: detail.case.case_id, store_id: body.store_id,
      response_ref: `manager-owner-reply:${note}`, case_version: detail.case.version + 1, next_check_at: next };
    replyReceipts.set(note, { key, raw, result });
    Object.assign(detail.case, { version: result.case_version, lifecycle: 'monitoring', user_attention: 'digest',
      execution_status: 'not_executed', retry_state: 'SCHEDULED' });
    Object.assign(detail, { state: 'monitoring', execution_status: 'not_executed', retry_state: 'SCHEDULED',
      waiting_for: null, notification: null, stop_progress: { state: 'none', delivery: 'none' },
      execution_next_check_at: next, next_check_state: 'scheduled', next_check_display: 'disconnected' });
    send(503, { detail: 'synthetic response lost after commit' }); return;
  }
  const payload = responses[path];
  response.writeHead(request.method === 'GET' && payload ? 200 : 404, {
    'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store',
  });
  response.end(JSON.stringify(request.method === 'GET' && payload ? payload : { detail: 'synthetic endpoint unavailable' }));
}).listen(33272, '127.0.0.1');
