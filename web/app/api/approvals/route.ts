import { NextResponse } from 'next/server';
import { cookies } from 'next/headers';
import { getVerifiedIdentity } from '@/lib/auth';
import { e2eBranch } from '@/lib/e2e-branch';
import { shouldServeFixture } from '@/lib/e2e-mock';
import { allPresent, boundedText, oneOf } from '@/lib/bff-input';
import { proxyUpstream } from '@/lib/upstream';

export async function GET() {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });
  if (shouldServeFixture(await e2eBranch())) {
    const branch = (await cookies()).get('storeos_e2e_branch')?.value;
    if (branch === 'approvals-empty') return NextResponse.json({ status: 'ok', items: [] });
    // 🔒 `pending_writes.preview_hash` 는 NULL 허용인데 목록 질의가 걸러내지 않는다
    //    (`product_approvals.py` `list_pending`). 그런 항목은 결정 POST 가 64-hex 를
    //    요구하므로 **누르면 반드시 422** 다. 새 셸이 그 버튼을 잠그는지 고정하는 갈래다.
    if (branch === 'approvals-unhashed') return NextResponse.json({ status: 'ok', items: [
      { id: 'proposal:cccccccc-cccc-cccc-cccc-cccccccccccc', kind: 'proposal', source: 'product_proposal', store_id: '11111111-1111-1111-1111-111111111111', store_name: '성수점', target_kind: '발주', target_id: 'cccccccc-cccc-cccc-cccc-cccccccccccc', action_risk_tier: 'R2', action_preview: '소모품 발주 초안', preview_hash: null },
    ] });
    if (branch === 'runtime-approval') return NextResponse.json({ status: 'ok', items: [
      { id: 'approval:bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb', kind: 'run', source: 'runtime_approval', store_id: '11111111-1111-1111-1111-111111111111', store_name: '성수점', target_kind: '카카오 캠페인 발송', target_id: 'run:bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb', action_risk_tier: 'R3', action_preview: '카카오 캠페인 발송', preview_hash: 'b'.repeat(64), preview_ref: 'preview:runtime-campaign' },
    ] });
    return NextResponse.json({ status: 'ok', items: [
      { id: 'proposal:aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa', kind: 'proposal', source: 'product_proposal', store_id: '11111111-1111-1111-1111-111111111111', store_name: '성수점', target_kind: '근무표', target_id: 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa', action_risk_tier: 'R2', action_preview: '다음 주 근무표 확정', preview_hash: 'a'.repeat(64) },
    ] });
  }
  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl || !identity.accessToken) return NextResponse.json({ detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' }, { status: 503 });
  return proxyUpstream(`${apiUrl.replace(/\/$/, '')}/v1/approvals`, { headers: { authorization: `Bearer ${identity.accessToken}` } });
}

export async function POST(request: Request) {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });
  const body = await request.json().catch(() => null) as { approvalId?: string; decision?: 'approve' | 'reject'; expectedPreviewHash?: string } | null;
  // 🔒 `approvalId` 는 존재만 보고 있었다. 경로 주입은 `encodeURIComponent` 가 이미
  //    막지만, 형태·길이를 보지 않으면 임의 문자열이 업스트림 질의로 그대로 간다.
  //    허용 문자는 `kind:uuid` 형태를 덮는 최소 집합이다(슬래시·점 없음).
  const approvalId = boundedText(body?.approvalId, 200);
  const decision = oneOf(body?.decision, ['approve', 'reject'] as const);
  const previewHash = typeof body?.expectedPreviewHash === 'string' && /^[0-9a-f]{64}$/.test(body.expectedPreviewHash)
    ? body.expectedPreviewHash
    : null;
  const fields = allPresent({ approvalId, decision, previewHash });
  if (!fields || !/^[A-Za-z0-9_:-]+$/.test(fields.approvalId)) {
    return NextResponse.json({ detail: '제안 결정 요청 형식이 올바르지 않습니다.' }, { status: 422 });
  }
  if (shouldServeFixture(await e2eBranch())) {
    if (/^proposal:[0-9a-f-]{36}$/.test(fields.approvalId)) {
      return NextResponse.json({ status: fields.decision === 'approve' ? 'proposal_approved' : 'proposal_rejected', kind: 'proposal', execution_performed: false, execution_authorized: false, detail: `제안이 ${fields.decision === 'approve' ? '채택' : '반려'}되었습니다. 실행은 수행되지 않았습니다.` });
    }
    if (/^approval:[0-9a-f-]{36}$/.test(fields.approvalId)) {
      const approved = fields.decision === 'approve';
      return NextResponse.json({ status: approved ? 'runtime_approval_approved' : 'runtime_approval_rejected', kind: 'run', execution_performed: false, execution_authorized: approved, detail: approved ? '승인이 기록되었습니다. 재개된 실행이 완료되기 전에는 외부 작업이 전송되지 않습니다.' : '승인 요청이 거절되어 실행이 종료되었습니다.' });
    }
    return NextResponse.json({ detail: '검토 항목을 찾을 수 없습니다.' }, { status: 404 });
  }
  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl || !identity.accessToken) return NextResponse.json({ detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' }, { status: 503 });
  return proxyUpstream(`${apiUrl.replace(/\/$/, '')}/v1/approvals/${encodeURIComponent(fields.approvalId)}/decision`, {
    method: 'POST',
    headers: { authorization: `Bearer ${identity.accessToken}`, 'content-type': 'application/json' },
    body: JSON.stringify({ decision: fields.decision, expectedPreviewHash: fields.previewHash }),
  });
}
