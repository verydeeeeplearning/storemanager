import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';
import { isE2EMockEnabled } from '@/lib/e2e-mock';

export async function GET() {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });
  if (isE2EMockEnabled()) {
    return NextResponse.json({
      status: 'ok',
      overview: {
        redacted: true,
        recent_runs: [
          {
            run_id: 'run:demo-001',
            store_id: '11111111-1111-1111-1111-111111111111',
            capability: 'MON-03',
            status: 'completed',
            termination_reason_recorded: true,
            created_at: '2026-07-13T01:30:00Z',
            updated_at: '2026-07-13T01:31:12Z',
          },
          {
            run_id: 'run:demo-002',
            store_id: '11111111-1111-1111-1111-111111111111',
            capability: 'GRO-03',
            status: 'interrupted',
            termination_reason_recorded: false,
            created_at: '2026-07-13T01:25:00Z',
            updated_at: '2026-07-13T01:26:00Z',
          },
        ],
        pending_approvals: {
          runtime: 1,
          proposals: 2,
          by_risk: { R0: 0, R1: 0, R2: 1, R3: 2, R4: 0 },
        },
        outbox_state_counts: {
          pending: 1,
          leased: 0,
          dispatched: 4,
          failed: 0,
          dead_letter: 0,
        },
        eval_canary: {
          latest_evals: [
            {
              capability: 'MON-03',
              candidate_version: 'candidate:private-v18',
              passed: 19,
              total: 20,
              lower_bound: 0.91,
              verdict: 'pass',
              created_at: '2026-07-13T01:20:00Z',
            },
          ],
          model_states: [
            {
              capability: 'MON-03',
              version: 'model:private-v18',
              status: 'canary',
              traffic_percent: 10,
              created_at: '2026-07-13T01:22:00Z',
            },
          ],
          pending_promotion_count: 1,
        },
        pending_automation: { total: 1 },
      },
    });
  }
  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl || !identity.accessToken) {
    return NextResponse.json(
      { detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' },
      { status: 503 },
    );
  }
  const upstream = await fetch(`${apiUrl.replace(/\/$/, '')}/v1/dashboard/overview`, {
    headers: { authorization: `Bearer ${identity.accessToken}` },
    cache: 'no-store',
  });
  return new NextResponse(await upstream.text(), {
    status: upstream.status,
    headers: { 'content-type': upstream.headers.get('content-type') ?? 'application/json' },
  });
}
