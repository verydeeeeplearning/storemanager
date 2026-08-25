import { proxyFeaturePost } from '@/lib/manager-feature-route';

/**
 * 점검 사진 제출 (PLAN_57 Phase 3).
 *
 * 🔴 **이 문이 없어서 `manual_checks` 는 읽는 쪽만 있었다.** 업로드 드라이버
 *    (`drivers/web_upload.py`)와 수신 use case(`receive_manual_photo`)는 완성돼 있었고
 *    호출자가 **0건**이었다 — 화면의 `체크 판정` 이 영구 공백이던 이유가 이것이다.
 *
 * 🔒 **직원이 주 사용자다**(백엔드 `MANUAL_CHECK_SUBMIT_ROLES`). 감사자는 못 낸다.
 * 🔒 제출자와 촬영 시각은 **본문으로 받지 않는다** — 세션과 서버 시각이 정한다.
 */
export async function POST(request: Request) {
  return proxyFeaturePost(request, '/v1/operations/manual-checks', 'manual-check-submit');
}
