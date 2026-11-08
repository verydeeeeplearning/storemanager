/**
 * 전역 유예·잠금 배너 (PLAN_49 M1.3 · `31` §1·[C3-c] · [D1]·[P3]).
 *
 * 🔒 **체험 구간은 차단 경고가 아니라 Benefit 톤이다** [C3-c]. rev3 원문이 요구한 것은
 *    *"Phase 2 단계를 거쳤을 때 얻을 수 있는 Benefit"* 이고, [D10] 으로 제공하는 것이
 *    "회사의 정보"에서 **"매장 정보 + 결제"** 로 바뀌었다.
 *
 * 🔒 **삭제를 암시하지 않는다** [P3]. D-day 미결제 처리는 *"잠금/격리·보존"* 이 확정
 *    방침이고 자동 삭제·이전은 금지다. "지금 결제하지 않으면 데이터가 사라진다"는
 *    문구는 사실이 아닐뿐더러, 사실이 아닌 압박이다.
 *
 * 🔒 **인증을 말하지 않는다.** 데모 배너는 *"명의 인증을 마치면"* 이라고 적혀 있는데
 *    그건 [D10] **이전** 문구다(§0.1). D-day 게이트는 이제 **결제**다 [D1].
 */

import { BLOCKED } from '@/lib/hint-glyph';
import Link from 'next/link';
import { formatDday, graceState, type OnboardingStatus } from '@/lib/onboarding-status';

const BILLING_ALERTS: Record<string, string> = {
  CANCELLED: '구독이 해지됐습니다.',
  PAYMENT_DECLINED: '카드 결제가 거절됐습니다.',
  PAST_DUE: '결제가 연체됐습니다.',
};

/**
 * `startCta` 는 체험 배너의 '매장 등록 시작' 버튼만 끈다. 등록 진행과 업장 상세는 이미 등록
 * 화면이라, 같은 곳으로 가는 버튼이 그 화면의 주요 버튼과 겨루지 않게 한다. 잠금·결제 배너의
 * 버튼은 해결 방법이라 그대로 둔다.
 */
export function GraceBanner({
  status,
  startCta = true,
}: {
  status: OnboardingStatus | null;
  startCta?: boolean;
}) {
  if (!status) return null;
  const billingAlert = BILLING_ALERTS[status.billingState];
  if (billingAlert) {
    return (
      <div className="grace-banner grace-banner--locked" role="status" aria-label="체험·결제 상태">
        <span aria-hidden="true">{BLOCKED}</span>
        <p>
          <b>{billingAlert}</b>
          <span> 기록은 그대로 보관됩니다. 결제·구독에서 현재 상태와 복구 방법을 확인해 주세요.</span>
        </p>
        <Link className="grace-banner-cta" href="/settings/billing">결제 상태 확인</Link>
      </div>
    );
  }
  const state = graceState(status);
  if (state === 'ACTIVE') return null;

  if (state === 'PAYMENT_REQUIRED') {
    return (
      <div className="grace-banner grace-banner--locked" role="status" aria-label="체험·결제 상태">
        <span aria-hidden="true">{BLOCKED}</span>
        <p>
          <b>체험 기간이 끝나 마진·재고·지원사업 기능이 잠겼어요.</b>
          {/* 🔒 [P3] — 보존을 명시한다. 잠금이지 삭제가 아니다. */}
          <span> 지금까지 기록한 내용은 그대로 보관돼 있고, 결제를 등록하면 다시 열립니다.</span>
        </p>
        <Link className="grace-banner-cta" href="/onboarding">
          결제 등록하기
        </Link>
      </div>
    );
  }

  return (
    <div className="grace-banner grace-banner--trial" role="status" aria-label="체험·결제 상태">
      <span aria-hidden="true">🎁</span>
      <p>
        <b>매장을 등록하고 결제를 시작하면 마진·재고·지원사업 기능이 열려요.</b>
        {/* 서버가 준 값만 쓴다 — 남은 일수도 D-day 도 여기서 세지 않는다.
            체험 기간은 한 묶음이라 날짜가 줄 중간에서 갈리지 않게 둔다. */}{' '}
        <span className="grace-banner-term">
          체험 D-{status.daysRemaining} · {formatDday(status.ddayAt)}까지
        </span>
      </p>
      {startCta ? (
        <Link className="grace-banner-cta" href="/onboarding">
          매장 등록 시작
        </Link>
      ) : null}
    </div>
  );
}
