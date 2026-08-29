import { NextResponse } from 'next/server';

import { getVerifiedIdentity } from '@/lib/auth';
import { oneOf } from '@/lib/bff-input';
import { proxyUpstream } from '@/lib/upstream';

/**
 * `E5e` 알림 수신 설정 BFF.
 *
 * 🔒 **`subjectId`·`userId` 를 받지 않는다.** 업스트림이 `identity.actor_id` 로 정한다 —
 *    브라우저가 정할 수 있으면 남의 수신 설정을 끌 수 있다. 경로에 `me` 가 있는 이유다.
 */

const TOPICS = [
  'schedule_published',
  'shift_reminder',
  'attendance_decision',
  'incident_opened',
  'task_assigned',
] as const;
// 🔴 **`kakao` 를 내렸다 — 결정 U6(2026-08-27)** (PLAN_60 P0.9.4).
//
// 이 상수는 **쓰기 경로에서만** 쓴다(`oneOf(body?.channel, CHANNELS)`). 읽기는 상류가
// 돌려주는 것을 그대로 보여 주므로, 과거에 저장된 카카오 행이 있어도 화면은 깨지지 않는다.
//
// ⚠️ 화면에서 선택지를 내리는 것만으로는 부족하다 — 낡은 클라이언트나 직접 호출이
// 카카오 수신 설정을 **저장**할 수 있고, 그 행은 영원히 이행되지 않는다(백엔드
// `KAKAO_PILOT_TOPICS` 가 비어 있다). 지킬 수 없는 약속을 받아 두지 않는다.
const CHANNELS = ['inapp'] as const;

function upstream(): string | null {
  const apiUrl = process.env.STOREOS_API_URL;
  return apiUrl ? apiUrl.replace(/\/$/, '') : null;
}

export async function GET() {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });

  const base = upstream();
  if (!base || !identity.accessToken) {
    return NextResponse.json(
      { detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' },
      { status: 503 },
    );
  }
  return proxyUpstream(`${base}/v1/me/notification-preferences`, {
    headers: { authorization: `Bearer ${identity.accessToken}` },
  });
}

export async function PUT(request: Request) {
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });

  const body = (await request.json().catch(() => null)) as Record<string, unknown> | null;
  const topic = oneOf(body?.topic, TOPICS);
  const channel = oneOf(body?.channel, CHANNELS);
  // 🔒 `optedOut` 은 **명시적 boolean** 이어야 한다. 누락을 `false` 로 접으면 "끄려던
  //    요청"이 "켜기"로 조용히 뒤집힌다 — 사용자는 껐다고 믿는다.
  const optedOut = typeof body?.optedOut === 'boolean' ? body.optedOut : null;
  if (!topic || !channel || optedOut === null) {
    return NextResponse.json({ detail: '알림 설정 요청이 올바르지 않습니다.' }, { status: 422 });
  }
  const base = upstream();
  if (!base || !identity.accessToken) {
    return NextResponse.json(
      { detail: '운영 API 또는 인증 토큰이 구성되지 않았습니다.' },
      { status: 503 },
    );
  }
  return proxyUpstream(`${base}/v1/me/notification-preferences`, {
    method: 'PUT',
    headers: {
      authorization: `Bearer ${identity.accessToken}`,
      'content-type': 'application/json',
    },
    body: JSON.stringify({ topic, channel, optedOut }),
  });
}
