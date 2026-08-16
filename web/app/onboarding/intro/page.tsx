import type { Metadata } from 'next';
import Link from 'next/link';
import { BrandMark } from '@/components/BrandMark';

/**
 * 가입 직후 첫 화면 (PLAN_49 M1.3 · `31` §1.1 [C3-a·C3-b] · §1.2 [C4] · `42` §4).
 *
 * 🔒 **disclaimer 를 실제로 고지한다** [C3-a]. *"임시 워크스페이스는 법적 명의·관리권을
 *    부여하지 않는다"* 는 지금까지 설계 문서 **내부 원칙**이었고, rev3 가 그것을 **UI 노출
 *    의무로 승격**시켰다. 문서에만 있으면 사용자는 모른다.
 *
 * 🔒 **여기서 인증을 말하지 않는다** [D10]. PASS·사업체 인증·국세청 진위확인은 전부
 *    사라졌다. D-day 게이트는 **결제**다 [D1].
 *
 * 🔒 **마스코트는 여기까지다.** `_설계브리프` §2 규칙 1 — 결정·데이터·승인 화면에는
 *    마스코트를 넣지 않는다. 이 화면은 브랜드가 처음 말을 거는 자리라 허용된다.
 */

export const metadata: Metadata = { title: '시작하기' };

/** Phase 2 에서 열리는 기능 [C3-b] — 목록 정본은 `42` §1.1 탭3. */
const PHASE_TWO = [
  { name: '마진 분석', why: '메뉴별·기간별로 남는 돈을 봅니다' },
  { name: '재고·발주', why: '부족한 재료와 발주안을 먼저 알려줍니다' },
  { name: '지원사업', why: '우리 가게에 맞는 공고를 찾아 서류 초안까지' },
  { name: '고객 문의', why: '답변 초안을 만들고 점주가 확인 후 게시합니다' },
  { name: '캠페인', why: '준비 중입니다' },
];

export default function OnboardingIntroPage() {
  return (
    <main className="intro">
      <header className="intro-head">
        <BrandMark symbol="wave" label="마이파이소가 인사합니다" />
        <h1>가게 운영, 여기서부터 같이 봐요</h1>
        <p>지금 바로 쓸 수 있는 기능부터 시작하고, 매장을 등록하면 나머지가 열립니다.</p>
      </header>

      {/* [C3-a] 법적 고지 — 눈에 띄는 자리에, 접힘 없이. */}
      <section className="intro-disclaimer" aria-labelledby="intro-disclaimer-title">
        <h2 id="intro-disclaimer-title">먼저 알려드릴 것</h2>
        <p>
          지금 만들어진 워크스페이스는 <b>체험용 임시 공간</b>입니다. 여기에 기록하는 내용은
          그대로 보관되지만, 이 공간 자체가 <b>매장에 대한 법적 명의나 관리 권한을 부여하지는
          않습니다.</b>
        </p>
      </section>

      <section className="intro-phase2" aria-labelledby="intro-phase2-title">
        <h2 id="intro-phase2-title">매장을 등록하고 결제를 시작하면 열리는 기능</h2>
        <ul>
          {PHASE_TWO.map((item) => (
            <li key={item.name}>
              <b>{item.name}</b>
              <span>{item.why}</span>
            </li>
          ))}
        </ul>
      </section>

      {/* [C4] 메인 진입 분기 — 최초 1회만 노출되는 온보딩 CTA다. */}
      <nav className="intro-branch" aria-label="시작 방법 선택">
        <Link className="intro-cta intro-cta--primary" href="/today">
          기능 둘러보기
        </Link>
        <Link className="intro-cta" href="/settings">
          직원 초대하기
        </Link>
      </nav>
    </main>
  );
}
