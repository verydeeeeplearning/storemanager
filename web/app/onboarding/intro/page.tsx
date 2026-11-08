import type { Metadata } from 'next';
import { AppShell } from '@/components/AppShell';
import { BackLink } from '@/components/BackLink';
import { FirstRunGuide } from '@/components/FirstRunGuide';
import { guideStart } from '@/lib/first-run-guide';
import { loadEntitlements, loadIndustryOptions, loadOnboardingStatus } from '@/lib/onboarding-server';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * 가입 직후 첫 화면 (PLAN_49 M1.3 · PLAN_74 · `31` §1.1 [C3-a·C3-b] · §1.2 [C4] · `42` §4).
 *
 * 2026-10-29 정적 소개를 단계형 안내(`FirstRunGuide`)로 바꿨다. 매니저가 질문을 1개씩 보여 주고
 * 가게 등록 → 위치 확인 → 등록 확정까지 남은 일을 같은 화면에서 진행한다.
 *
 * 🔒 **disclaimer 를 실제로 고지한다** [C3-a]. *"임시 워크스페이스는 법적 명의·관리권을
 *    부여하지 않는다"* 는 지금까지 설계 문서 **내부 원칙**이었고, rev3 가 그것을 **UI 노출
 *    의무로 승격**시켰다. 문서에만 있으면 사용자는 모른다. 안내의 어느 단계에서도 접지 않는다.
 *
 * 🔒 **여기서 인증을 말하지 않는다** [D10]. PASS·사업체 인증·국세청 진위확인은 전부
 *    사라졌다. D-day 게이트는 **결제**다 [D1].
 *
 * 🔒 **오른쪽 매니저 대화 패널을 끈다.** 안내 안에 매니저가 이미 있으므로 화면에 매니저가 둘이
 *    되고, 매장 등록 전 사용자가 실제 모델 대화를 시작하게 된다.
 *
 * 🔒 **마스코트는 여기까지다.** `_설계브리프` §2 규칙 1 — 결정·데이터·승인 화면에는
 *    마스코트를 넣지 않는다. 이 화면은 브랜드가 처음 말을 거는 자리라 허용된다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '시작하기' };

export default async function OnboardingIntroPage() {
  const [identity, status, industries] = await Promise.all([
    loadShellIdentity(),
    loadOnboardingStatus(),
    loadIndustryOptions(),
  ]);
  // 기능 상태는 안내 중인 매장이 있을 때만 읽는다 — 매장이 없으면 물을 대상이 없다.
  const { store } = guideStart(status);
  const entitlements = store ? await loadEntitlements(store.id) : null;

  return (
    // 휴대폰에서는 하단 탭 바를 숨긴다(`focus`). 나가는 길은 '← 등록 진행'과 안내의 '나중에 할게요'다.
    <AppShell active="onboarding" title="시작하기" identity={identity} disableManagerPanel focus>
      <BackLink href="/onboarding" label="등록 진행" />
      <div className="frg-page">
        <div className="frg-column">
          <FirstRunGuide status={status} industries={industries} entitlements={entitlements} />
          {/* [C3-a] 법적 고지 — 눈에 띄는 자리에, 접힘 없이. [C3-b] 결제 후 열리는 기능도 함께 적는다.
              🔒 안내 바로 아래에 둔다. 위에 두면 휴대폰에서 첫 질문이 첫 화면 밖으로 밀려난다. */}
          <section className="intro-disclaimer" aria-labelledby="intro-disclaimer-title">
            <h2 id="intro-disclaimer-title">먼저 알려드릴 것</h2>
            {/* 권한이 없다는 문장은 따로 한 줄로 둔다 — 앞 문장 끝에 이어 두면 줄 중간에서 갈려
                가장 중요한 고지가 두 덩어리로 읽힌다. 문장의 사실은 그대로다. */}
            <p>
              지금 만들어진 워크스페이스는 <b>체험용 임시 공간</b>입니다. 여기에 기록하는 내용은
              그대로 보관됩니다.
            </p>
            <p>
              <b>다만 이 공간 자체가 매장에 대한 법적 명의나 관리 권한을 부여하지는 않습니다.</b>
            </p>
            <p>
              매장 등록은 결제를 등록한 뒤 확정할 수 있습니다. 등록을 확정하면 마진 분석, 재고·발주,
              지원사업, 고객 문의 같은 기능이 열립니다.
            </p>
          </section>
        </div>
      </div>
    </AppShell>
  );
}
