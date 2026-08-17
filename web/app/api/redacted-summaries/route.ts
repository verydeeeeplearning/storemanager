import { proxyFeaturePost } from '@/lib/manager-feature-route';

/**
 * 정제 요약 저장 (`PLAN_50` Phase 3 · `F4` 접수의 첫 단계).
 *
 * 🔒 **본문 텍스트가 지나가는 유일한 BFF 자리다.** PII 판정은 여기가 아니라 **서버
 *    도메인**이 한다(`redacted_summary.summary_rejection`). 브라우저 규칙을 정본으로 두면
 *    그것을 우회한 요청이 그대로 통과한다 — `featureMutation` 은 길이·모양만 본다.
 *
 * 🔒 **거부(422)를 실패로 접지 않는다.** 거부는 "이 문장에 개인정보가 있으니 빼 주세요"
 *    라는 **사용자에게 할 말**이다. 화면이 그때 **입력을 지우면 안 된다** — 급한 사고를
 *    적던 사람이 처음부터 다시 쓰게 된다.
 */
export async function POST(request: Request) {
  return proxyFeaturePost(request, '/v1/redacted-summaries', 'redacted-summary');
}
