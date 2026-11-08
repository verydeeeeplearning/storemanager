import { describe, expect, it } from 'vitest';
import { avatarState, conversationMotion } from './manager-avatar-state';
import type { ManagerCaseDetail } from './manager-types';

const now = 100_000;
const base = { observedAt: now, now, messages: [], pending: [], questions: 0 };
describe('conversation motion', () => {
  it('follows local send, server receipt, active reply and its matching answer', () => {
    expect(conversationMotion({...base,observedAt:0,pending:[{state:'sending',clientMessageId:'local'}]})).toEqual({motion:'sending',event:'local'});
    const user={message_id:'m',role:'user',processing:{status:'pending',result_message_id:null}};
    expect(conversationMotion({...base,messages:[user]})).toEqual({motion:'waiting',event:'m'});
    expect(conversationMotion({...base,messages:[{...user,agent_running:true}]}).motion).toBe('waiting');
    const claimed={...user,agent_running:false,processing:{status:'processing',result_message_id:null}};
    expect(conversationMotion({...base,messages:[claimed]})).toEqual({motion:'waiting',event:'m'});
    expect(avatarState({...base,messages:[claimed]}).label).toBe('답변을 기다리고 있어요');
    const messages=[{...user,processing:{status:'completed',result_message_id:'answer'}},{message_id:'answer',role:'assistant'}];
    expect(conversationMotion({...base,messages})).toEqual({motion:'reply',event:'answer'});
    expect(avatarState({...base,messages}).state).toBe('idle');
    expect(conversationMotion({...base,messages:[...messages,{...user,message_id:'next'}]})).toEqual({motion:'waiting',event:'next'});
  });
  it('stops waiting on unknown receipt, errors, stale reads and questions', () => {
    const messages=[{message_id:'m',role:'user',agent_running:true,processing:{status:'pending'}}];
    for(const change of [{pending:[{state:'unknown'}]},{pending:[{state:'not_received'}]}, {unavailable:true}, {now:now+30_001}, {questions:1},
      {messages:[{...messages[0],processing:{status:'failed'}}]}])
      expect(conversationMotion({...base,messages,...change}).motion).toBe('rest');
  });
  it('does not smile for an unrelated or missing answer', () => {
    const user={message_id:'m',role:'user',processing:{status:'completed',result_message_id:'wanted'}};
    expect(conversationMotion({...base,messages:[user,{message_id:'old',role:'assistant'}]}).motion).toBe('rest');
  });
});
describe('avatar truth boundary', () => {
  it('rejects future timestamps and stale questions without hiding a fresh case',()=>{
    expect(avatarState({...base,observedAt:now+1,messages:[{message_id:'m',role:'user',agent_running:true}]}).state).toBe('idle');
    const detail={case:{case_id:'c',version:4},state:'needs_takeover',execution_status:'failed_takeover'} as ManagerCaseDetail;
    expect(avatarState({...base,questions:1,questionIds:['q'],questionsObservedAt:now-30_000,detail}).state).toBe('interrupted');
    const first=avatarState({...base,questions:1,questionIds:['a'],questionsObservedAt:now});
    const second=avatarState({...base,questions:1,questionIds:['b'],questionsObservedAt:now});
    expect(first.event).not.toBe(second.event);
  });
  it('never promotes message completion to business completion', () => {
    expect(avatarState({ ...base, messages: [{ message_id: 'm', role: 'user', processing: { status: 'completed' } }] }).state).toBe('idle');
  });
  it('requires current running evidence and expires it without more network calls', () => {
    const messages = [{ message_id: 'm', role: 'user', agent_running: true }];
    expect(avatarState({ ...base, messages }).state).toBe('working');
    expect(avatarState({ ...base, messages, now: now + 30_001 }).state).toBe('idle');
  });
  it('does not hide unknown receipt behind a happy acknowledgment', () => {
    expect(avatarState({ ...base, pending: [{ state: 'unknown' }] }).label).toContain('접수 여부');
  });
  it('current questions outrank running work and historic completion', () => {
    expect(avatarState({ ...base, questions: 1, messages: [{ message_id: 'm', role: 'user', agent_running: true }] }).state).toBe('attention');
  });
  it('loading, denied and failed reads cannot expose previous work', () => {
    for (const input of [{ observedAt: 0 }, { unavailable: true }]) {
      expect(avatarState({ ...base, ...input, questions: 2 }).state).toBe('idle');
    }
  });
  it('only acknowledges server-pending user messages', () => {
    expect(avatarState({ ...base, messages: [{ message_id: 'm', role: 'user', processing: { status: 'pending' } }] }).state).toBe('acknowledge');
    expect(avatarState({ ...base, pending: [{ state: 'sending' }] }).label).toBe('메시지를 보내고 있어요');
  });
  it('requires verified completion, fresh evidence and an allowed claim', () => {
    const detail = { case:{case_id:'c',version:2,title:'재고 확인',freshness:{is_stale:false,stale_after:new Date(now+60_000).toISOString(),source_mode:'LIVE'}},
      state:'resolved',completion_status:'satisfied',execution_status:'business_completed',status_basis:'COMPLETION_PREDICATE',forbidden_claims:[] } as unknown as ManagerCaseDetail;
    expect(avatarState({...base,detail}).state).toBe('completed');
    for(const patch of [{completion_status:'not_satisfied'}, {status_basis:'INTERNAL_STATE'}, {execution_status:'provider_accepted'}, {forbidden_claims:['business_completed']}])
      expect(avatarState({...base,detail:{...detail,...patch}}).state).not.toBe('completed');
    expect(avatarState({...base,detail:{...detail,case:{...detail.case,freshness:{...detail.case.freshness!,source_mode:'FIXTURE'}}}}).state).not.toBe('completed');
    expect(avatarState({...base,detail:{...detail,state:'cancelled'}}).state).toBe('interrupted');
  });
  it('shows a freshly read business failure after the message itself has finished', () => {
    const detail={case:{case_id:'c',version:4},state:'needs_takeover',execution_status:'failed_takeover'} as ManagerCaseDetail;
    expect(avatarState({...base, observedAt:now-60_000, detailObservedAt:now, detail,
      messages:[{message_id:'old',role:'user',agent_running:true}]}).state).toBe('interrupted');
    expect(avatarState({...base, observedAt:now-60_000, detailObservedAt:now-30_001, detail}).state).toBe('idle');
  });
  it('applies conditional server claim rules to the actual completion predicate', () => {
    const detail={case:{case_id:'c',version:5,title:'마진 점검',freshness:{is_stale:false,stale_after:new Date(now+60_000).toISOString(),source_mode:'USER_INPUT'}},
      state:'resolved',completion_status:'satisfied',execution_status:'business_completed',status_basis:'COMPLETION_PREDICATE',
      forbidden_claims:['provider_delivery_without_normalized_receipt','business_completion_without_completion_predicate']} as unknown as ManagerCaseDetail;
    expect(avatarState({...base,detail}).state).toBe('completed');
    expect(avatarState({...base,detail:{...detail,completion_status:'not_satisfied'}}).state).not.toBe('completed');
    expect(avatarState({...base,detail:{...detail,forbidden_claims:[...detail.forbidden_claims,'unverified_result']}}).state).not.toBe('completed');
  });
});
