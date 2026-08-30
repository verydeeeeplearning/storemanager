import { proxyFeaturePost } from '@/lib/manager-feature-route';

/**
 * 대화 표면 — 점주의 질문 하나 (PLAN_55 Phase 5.B · SPEC_에이전트_대화표면_v2 §15).
 *
 * 🔒 **읽기 전용인 POST 다.** 질문을 본문으로 받기 위한 메서드일 뿐 아무것도 바꾸지
 *    않는다 — 상류가 닿는 포트에는 쓰기 메서드가 하나도 없다.
 *
 * 🔒 **매장 범위를 본문으로 받지 않는다.** 상류가 멤버십에서 범위를 만든다. 브라우저가
 *    범위를 실어 보낼 수 있으면 그것은 인가가 아니라 제안이 된다.
 */
export async function POST(request: Request) {
  return proxyFeaturePost(request, '/v1/assistant/conversations', 'assistant-question');
}
