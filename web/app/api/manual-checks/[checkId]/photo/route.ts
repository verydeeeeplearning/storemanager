import { NextResponse } from 'next/server';

import { getVerifiedIdentity } from '@/lib/auth';
import { managerApiBase, managerCaseId, managerError } from '@/lib/manager-bff';

/**
 * 점검 사진 원본 열람 (P71-F016).
 *
 * 백엔드의 `GET /v1/operations/manual-checks/{id}/photo` 바이트를 그대로 전달한다.
 * 일반 BFF 프록시(`proxyManager`)는 JSON만 받으므로 이 경로만 이미지 전용으로 둔다.
 *
 * 🔒 **경로 조각을 그대로 상류에 잇지 않는다.** UUID 로 검증한 값만 쓴다. 안 그러면 이
 *    라우트가 인증을 붙여 백엔드 아무 데나 부르는 프록시가 된다.
 * 🔒 **이미지 세 종류만 통과한다.** 성공 응답이어도 `image/jpeg`·`image/png`·`image/webp`
 *    가 아니면 502 로 거부한다. 같은 출처에서 SVG·HTML 이 열리면 저장형 XSS 가 된다.
 * 🔒 상류 오류 본문은 버린다. 상태 코드만 안전한 어휘로 번역한다.
 * 🔒 권한(역할·매장 범위·직원 본인 제출)은 백엔드가 판단한다. 이 라우트는 로그인 여부만
 *    확인하고 판단을 복제하지 않는다.
 */
type Context = { params: Promise<{ checkId: string }> };

const ALLOWED_TYPES = new Set(['image/jpeg', 'image/png', 'image/webp']);
const MAX_PHOTO_BYTES = 12 * 1024 * 1024;
const TIMEOUT_MS = 10_000;
const PASS_THROUGH_STATUS = new Set([403, 404, 503]);

export async function GET(request: Request, { params }: Context) {
  const checkId = managerCaseId((await params).checkId);
  if (!checkId) {
    return managerError(
      404,
      'manual_check_not_found',
      '점검 기록을 찾을 수 없습니다.',
      false,
      '목록에서 다시 선택해 주세요.',
    );
  }
  const identity = await getVerifiedIdentity();
  if (!identity) {
    return managerError(401, 'unauthorized', '로그인이 필요합니다.', false, '다시 로그인해 주세요.');
  }
  const base = managerApiBase(process.env.STOREOS_API_URL ?? '');
  if (!base || !identity.accessToken) {
    return managerError(
      503,
      'manager_upstream_not_configured',
      '운영 API 연결이 준비되지 않았습니다.',
      true,
      '잠시 후 다시 시도해 주세요.',
    );
  }

  let upstream: Response;
  try {
    upstream = await fetch(`${base}/v1/operations/manual-checks/${checkId}/photo`, {
      headers: { authorization: `Bearer ${identity.accessToken}` },
      cache: 'no-store',
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(TIMEOUT_MS)]),
    });
  } catch (error) {
    const timedOut = error instanceof DOMException && error.name === 'TimeoutError';
    return managerError(
      timedOut ? 504 : 502,
      timedOut ? 'manager_upstream_timeout' : 'manager_upstream_unavailable',
      timedOut ? '응답 시간이 초과되었습니다.' : '운영 API에 연결할 수 없습니다.',
      true,
      '잠시 후 다시 시도해 주세요.',
    );
  }

  if (!upstream.ok) {
    const status = PASS_THROUGH_STATUS.has(upstream.status) ? upstream.status : 502;
    return managerError(
      status,
      `manual_check_photo_${status}`,
      '사진을 열 수 없습니다.',
      status === 503,
      status === 403 ? '현재 계정에 이 사진을 볼 권한이 없습니다.' : '잠시 후 다시 시도해 주세요.',
    );
  }

  const contentType = (upstream.headers.get('content-type') ?? '').split(';')[0].trim().toLowerCase();
  if (!ALLOWED_TYPES.has(contentType)) {
    return managerError(
      502,
      'manual_check_photo_invalid_type',
      '사진 형식이 올바르지 않습니다.',
      false,
      '점주에게 문의해 주세요.',
    );
  }
  const bytes = await upstream.arrayBuffer();
  if (bytes.byteLength > MAX_PHOTO_BYTES) {
    return managerError(
      502,
      'manual_check_photo_too_large',
      '사진이 허용 크기를 넘었습니다.',
      false,
      '점주에게 문의해 주세요.',
    );
  }
  return new NextResponse(bytes, {
    status: 200,
    headers: {
      'content-type': contentType,
      'cache-control': 'private, no-store',
      'x-content-type-options': 'nosniff',
      'content-disposition': 'inline',
    },
  });
}
