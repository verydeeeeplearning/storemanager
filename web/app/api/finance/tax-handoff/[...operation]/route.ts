import { NextResponse } from 'next/server';
import { isUuid } from '@/lib/bff-input';
import { forwardTaxHandoff, forwardTaxHandoffMutation } from '@/lib/tax-handoff-bff';

type Context = { params: Promise<{ operation: string[] }> };
export async function GET(request: Request, context: Context) {
  const parts = (await context.params).operation;
  if (parts.length === 1 && parts[0] === 'workspace') {
    return forwardTaxHandoff(request, { path: '/v1/finance/tax-handoff/workspace' });
  }
  if (parts.length === 2 && parts[0] === 'jobs' && isUuid(parts[1])) {
    return forwardTaxHandoff(request, { path: `/v1/knowledge/ingest-jobs/${parts[1]}`, query: 'none' });
  }
  if (parts.length === 2 && parts[0] === 'originals' && isUuid(parts[1])) {
    return forwardTaxHandoff(request, { path: `/v1/finance/tax-handoff/originals/${parts[1]}`, query: 'store' });
  }
  if (parts[0] === 'packets' && isUuid(parts[1])) {
    if (parts.length === 2) return forwardTaxHandoff(request, { path: `/v1/finance/tax-handoff/packets/${parts[1]}`, query: 'store' });
    if (parts.length === 3 && parts[2] === 'file') return forwardTaxHandoff(request, { path: `/v1/finance/tax-handoff/packets/${parts[1]}/file`, query: 'store', binary: true });
  }
  return NextResponse.json({ detail: 'not_found' }, { status: 404 });
}
export async function POST(request: Request, context: Context) {
  const parts = (await context.params).operation;
  if (parts.length === 1) {
    if (parts[0] === 'recipients') return forwardTaxHandoffMutation(request, { path: '/v1/finance/tax-handoff/recipients', operation: 'recipient' });
    if (parts[0] === 'evidence-policies') return forwardTaxHandoffMutation(request, { path: '/v1/finance/tax-handoff/evidence-policies', operation: 'policy' });
    if (parts[0] === 'evidence-links') return forwardTaxHandoffMutation(request, { path: '/v1/finance/tax-handoff/evidence-links', operation: 'link' });
    if (parts[0] === 'packets') return forwardTaxHandoffMutation(request, { path: '/v1/finance/tax-handoff/packets', operation: 'prepare' });
    if (parts[0] === 'upload') return forwardTaxHandoffMutation(request, { path: '/v1/finance/tax-handoff/originals', operation: 'upload' });
  }
  if (parts.length === 3 && isUuid(parts[1])) {
    if (parts[0] === 'originals' && parts[2] === 'retry') return forwardTaxHandoffMutation(request, { path: `/v1/finance/tax-handoff/originals/${parts[1]}/retry`, operation: 'original-retry' });
    if (parts[0] === 'evidence-links' && parts[2] === 'changes') return forwardTaxHandoffMutation(request, { path: `/v1/finance/tax-handoff/evidence-links/${parts[1]}/changes`, operation: 'link-change' });
    if (parts[0] === 'recipients' && parts[2] === 'revoke') return forwardTaxHandoffMutation(request, { path: `/v1/finance/tax-handoff/recipients/${parts[1]}/revoke`, operation: 'revoke' });
    if (parts[0] === 'packets' && parts[2] === 'approvals') return forwardTaxHandoffMutation(request, { path: `/v1/finance/tax-handoff/packets/${parts[1]}/approvals`, operation: 'approve' });
    if (parts[0] === 'packets' && parts[2] === 'owner-handover-reports') return forwardTaxHandoffMutation(request, { path: `/v1/finance/tax-handoff/packets/${parts[1]}/owner-handover-reports`, operation: 'report' });
  }
  return NextResponse.json({ detail: 'not_found' }, { status: 404 });
}
