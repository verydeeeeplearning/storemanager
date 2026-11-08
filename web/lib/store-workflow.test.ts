import { describe, expect, it, vi, afterEach } from 'vitest';
import { WORKFLOW_BLOCKS, connectWorkflow, initialWorkflow, newWorkflowNode, workflowRequest } from './store-workflow';

afterEach(() => vi.unstubAllGlobals());
describe('workflow authoring', () => {
  it('makes independent templates with stable IDs and keeps IDs when connecting branches', () => {
    const a = initialWorkflow(true); const b = initialWorkflow(true);
    expect(a.definition.nodes[0].id).not.toBe(b.definition.nodes[0].id);
    const condition = newWorkflowNode('condition');
    const definition = { ...a.definition, nodes: [...a.definition.nodes, condition] };
    const result = connectWorkflow(definition, condition.id, a.definition.nodes[1].id, 'yes');
    expect(result.nodes).toBe(definition.nodes);
    expect(result.edges.at(-1)?.branch).toBe('yes');
  });
  it('rejects self connections, start destinations, wrong branch and multi-hop cycles', () => {
    const { definition } = initialWorkflow(true); const [start, read, calculate, verify] = definition.nodes;
    expect(() => connectWorkflow(definition, read.id, read.id, 'next')).toThrow();
    expect(() => connectWorkflow(definition, read.id, start.id, 'next')).toThrow();
    expect(() => connectWorkflow(definition, read.id, verify.id, 'yes')).toThrow();
    expect(() => connectWorkflow(definition, verify.id, read.id, 'next')).toThrow(/반복/);
    expect(connectWorkflow(definition, read.id, verify.id, 'next').edges.filter((e) => e.source === read.id)).toHaveLength(1);
    expect(definition.edges.find((e) => e.source === read.id)?.target).toBe(calculate.id);
  });
  it('keeps CAS failure distinct from a successful save and sends store scope', async () => {
    const fetch = vi.fn(async (_url: string, _init?: RequestInit) => new Response('{}', { status: 409 })); vi.stubGlobal('fetch', fetch);
    await expect(workflowRequest('store', '/workflow/draft', { expected_revision: 3 }, 'PATCH')).rejects.toMatchObject({ status: 409 });
    expect(fetch.mock.calls[0][0]).toBe('/api/manager/workflows/workflow/draft?store_id=store');
  });
  it('treats a Decision block like a condition: yes and no branches, never next', () => {
    const { definition } = initialWorkflow(true);
    const ask = newWorkflowNode('decide');
    expect(ask.parameters).toEqual({ question: '오늘 점주가 바로 확인해야 하는 상황인가요?' });
    expect(WORKFLOW_BLOCKS.decide.label).toBe('Decision 분기');
    const withAsk = { ...definition, nodes: [...definition.nodes, ask] };
    const notify = withAsk.nodes.find((node) => node.type === 'notify')!;
    expect(connectWorkflow(withAsk, ask.id, notify.id, 'yes').edges.at(-1)).toMatchObject({ source: ask.id, branch: 'yes' });
    expect(() => connectWorkflow(withAsk, ask.id, notify.id, 'next')).toThrow('이 단계에 맞는 경로를 선택해 주세요.');
  });
});
