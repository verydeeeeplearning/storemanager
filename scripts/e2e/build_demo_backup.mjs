/**
 * 시연 백업 자료 생성 — 노트북이 안 켜져도 미팅이 진행되게 한다.
 *
 * 고객사 미팅 기록의 `09_구현_SPEC_데모.md` §10 은 이 항목을 **자르지 말라**고 적어 뒀다.
 * 고객사 미팅 기록은 2026-09-15 에 삭제했고, 원문은 커밋 `4a171237` 의 `docs/biz/` 에 있다. 해당 문장은 다음과 같다:
 *
 * > 데모가 현장에서 죽는다 → 화면 5개 스크린샷을 미리 찍어 둔다.
 * >   노트북이 안 켜져도 미팅이 진행된다.
 *
 * 🔴 **그런데 그 스크린샷이 그 노트북 안에만 있었다.** `playwright.demo.config.ts` 의
 *    `screenshot: 'on'` 이 남기는 `test-results-demo/` 는 `.gitignore` 의 `/test-results-*/` 대상이라
 *    레포에도, 다른 기기에도 없다. 노트북이 안 켜지면 백업도 같이 안 켜진다 —
 *    **백업이 백업의 조건을 만족하지 못하는 상태**였다.
 *
 * 이 스크립트는 그 산출물을 골라 `--out` 디렉터리로 옮기고 PDF 한 장으로 묶는다.
 * 고객사 미팅 기록 폴더(예: `docs/biz/<고객사_미팅>/백업화면`)를 주고 커밋하면 레포를 통해
 * 어느 기기에서도 열린다. `--out` 을 주지 않으면 추적되지 않는 `test-results-demo-backup/` 에 쓴다.
 *
 * ## 🔒 골라내되, 조용히 빠뜨리지 않는다
 *
 * 아래 `MANIFEST` 는 시연 6단계에 각각 어떤 화면을 쓸지 지정한다. 원본을 못 찾거나
 * **둘 이상 걸리면 즉시 죽는다.** 빠진 채로 만들어진 PDF 는 현장에서야 그 사실을
 * 알려 주는데, 그때는 고칠 수 없다.
 *
 * ## ⚠️ 이 자료의 한계를 자료 안에 적는다
 *
 * 원본은 테스트가 단언을 마친 시점의 **1280×720 뷰포트 crop** 이다(전체 페이지가 아니다).
 * S1·S4 는 아래쪽이 잘려 있다. 표지에 그렇게 적어 둔다 — 잘린 것을 잘리지 않은 척하면
 * 현장에서 "이게 다인가요?" 라는 질문에 답할 수 없다.
 *
 * ## 실행
 *
 *     node scripts/e2e/build_demo_backup.mjs [--out <디렉터리>] [--customer <고객사>] [--meeting <미팅>] [--scenario <문서>]
 *
 * `--out` 의 상대 경로는 레포 루트를 기준으로 해석한다. `--customer` 는 표지 제목에 들어간다.
 * `--meeting` 과 `--scenario` 는 표지의 해당 행에 들어가며, 생략하면 그 행이 빠진다.
 *
 * 선행: `pnpm run e2e:demo` 를 한 번 돌려 `test-results-demo/` 가 있어야 한다.
 * 시연 직전에 화면이 바뀌었으면 e2e:demo 를 다시 돌린 뒤 이 스크립트를 다시 돌린다.
 */

import { readdirSync, readFileSync, mkdirSync, copyFileSync, writeFileSync, statSync } from 'node:fs';
import { join, dirname, resolve } from 'node:path';
import { tmpdir } from 'node:os';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';

import { chromium } from '@playwright/test';

// 🔴 이 파일은 `scripts/e2e/` 에 있다. 커밋 `258cd250` 이 `scripts/` 에서 이곳으로 옮기면서 `..` 를
//    한 단계 더 올리지 않았고, 그 뒤로 `ROOT` 는 레포 루트가 아니라 `scripts/` 를 가리켰다(2026-09-15 실측).
const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const SOURCE_DIR = join(ROOT, 'test-results-demo');
const { values: args } = parseArgs({
  options: {
    out: { type: 'string', default: 'test-results-demo-backup' },
    customer: { type: 'string' },
    meeting: { type: 'string' },
    scenario: { type: 'string' },
  },
});
// 🔒 고객사 이름은 인자로만 받는다. 스크립트에 이름을 적으면 다음 고객사 시연의 표지에
//    옛 고객사 이름이 남는다.
const OUT_DIR = resolve(ROOT, args.out);
const TITLE = args.customer ? `${args.customer} 시연 백업 화면` : '시연 백업 화면';

/**
 * 시연 순서 → 어떤 테스트의 화면을 쓸지.
 *
 * `match` 는 `test-results-demo/` 하위 디렉터리명의 **부분 문자열**이다. 정확한 이름을
 * 쓰지 않는 이유: Playwright 가 긴 제목을 해시로 줄이는 경우가 있어(`--444dc-` 형태)
 * 이름을 그대로 박으면 다음 실행에서 조용히 안 맞는다.
 *
 * `say` 는 발표자가 이 PDF 하나로 말할 수 있게 하려는 것이다. 출처는 **세 종류**다:
 *   - `S1`~`S5` + `③` 6건 — `11_시연_시나리오.md` §1 대사의 축약·정규화(구어체→문어체).
 *     ⚠️ `③` 만 S 번호가 없다. 2026-08-21 에 시나리오를 **업무 흐름**으로 다시 쓰면서
 *        생긴 단계라, 화면 목록에는 자리가 없고 흐름에만 있다.
 *   - `S0` 1건. 2026-09-15 에 새로 썼다. 고객사 브랜드로 칠한 화면을 설명하던 대사였는데,
 *     제품 기본 디자인으로 되돌리면서 고객사 이름을 뺐다.
 *   - `보조` 2건 — §1 **밖**이다. 그 두 화면은 "물어보시면 여는" 비-스크립트 화면이라
 *     §1 이 다루지 않는다. 여기서 새로 쓴 요약문이고, 내용(두 화면이 같은 과금 대상 수를
 *     말한다)은 `06-no-contradiction` 이 테스트로 고정한다.
 *
 * ⚠️ 예전 이 주석은 8건 **전부**를 §1 인용이라 적었다(2026-08-21 검증에서 발견).
 *    틀린 일반화라 §1 에서 찾다가 없어서 헤매게 된다.
 */
const MANIFEST = [
  {
    step: 'S0',
    title: '로그인',
    match: '05-no-jargon-login',
    say: '가게 운영의 다음 행동을 한곳에서 관리하는 제품입니다. 시연 계정으로 들어갑니다.',
  },
  {
    step: 'S1',
    title: '오늘 — 이 데모의 핵심',
    match: '01-briefing-S1-③',
    say: '가맹 12곳 중 오늘 보실 건 3곳입니다. 나머지 9곳은 정상이라 접어 뒀습니다. 저희가 파는 건 알림을 늘리는 게 아니라 줄이는 것입니다.',
  },
  {
    step: 'S2',
    title: '케이스 상세 — 판단 근거가 남는다',
    match: '02-case-detail-S2-②',
    say: '눌러 들어가면 판단 과정이 남아 있습니다. 목표가 뭐였고 어떤 사실을 근거로 지금 상태를 말하는지. 오른쪽에서 사람이 개입할 수 있습니다.',
  },
  {
    // 🆕 시연 ③단계 — 케이스 상세에서 "자세히 보기" 로 도달한다(`11` §1 ③).
    //    S 번호가 없는 이유: 이 자리는 화면 목록이 아니라 **업무 흐름**에서 새로 생겼다.
    step: '③',
    title: '마진 분석 — 케이스의 주장을 숫자로 확인',
    match: '05-no-jargon-margin',
    say: '표준이 67.3%인데 칠곡점은 63.1%입니다. 카드가 말한 4.2%p가 이거예요. 그리고 뺀 비용을 화면이 먼저 말합니다 — 인건비·임대료가 빠진 값이라고요.',
  },
  {
    step: 'S3',
    title: '승인 검토함 — 차별점 1',
    match: '03-approvals-S3-②',
    say: '에이전트는 제안만 하고 실행하지 않습니다. 버튼에 그렇게 적혀 있습니다 — 실행 없음. 발주도 고객 발송도 사람 승인 없이는 나가지 않습니다.',
  },
  {
    step: 'S4',
    title: '자동 처리 권한 — 차별점 2',
    match: '04-policies-S4-③',
    say: '본사가 기능별로 자동화 수준을 정합니다. 매장이 바꿀 수 없습니다. 정책은 덮어쓰지 않고 쌓입니다 — 가맹 분쟁 났을 때 필요한 게 이겁니다.',
  },
  {
    step: 'S5',
    title: '매장 등록 (여유 있을 때만)',
    match: '05-no-jargon-onboarding',
    say: '신규 가맹점은 여기서 10분이면 붙습니다.',
  },
  {
    step: '보조',
    title: '업장 관리 — 12곳',
    match: '06-no-contradiction',
    matchAlso: '지도-확인-전',
    say: '물어보시면 여는 화면입니다. 12곳 전부 지도 확정·운영 중이고, 과금 대상 수와 목록이 같은 값을 말합니다.',
  },
  {
    step: '보조',
    title: '결제 · 구독',
    match: '05-no-jargon-billing',
    say: '과금 대상 매장 수가 업장 관리 화면과 일치합니다.',
  },
];

function findSource(entry) {
  const dirs = readdirSync(SOURCE_DIR).filter((name) => {
    if (!name.includes(entry.match)) return false;
    if (entry.matchAlso && !name.includes(entry.matchAlso)) return false;
    return statSync(join(SOURCE_DIR, name)).isDirectory();
  });

  // 🔒 조용히 빠뜨리지 않는다 — 없는 것도 여러 개인 것도 즉시 죽는다.
  if (dirs.length === 0) {
    throw new Error(
      `[${entry.step}] "${entry.match}" 에 맞는 스크린샷이 없다.\n` +
        `  → pnpm run e2e:demo 를 먼저 돌렸는가? 테스트 제목이 바뀌었다면 MANIFEST 의 match 를 고쳐라.`,
    );
  }
  if (dirs.length > 1) {
    throw new Error(
      `[${entry.step}] "${entry.match}" 가 ${dirs.length}곳에 걸린다 — 어느 화면인지 정해지지 않는다:\n` +
        dirs.map((d) => `    ${d}`).join('\n'),
    );
  }

  const png = join(SOURCE_DIR, dirs[0], 'test-finished-1.png');
  readFileSync(png); // 없으면 여기서 던진다
  return png;
}

function escapeHtml(text) {
  return text.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
}

const capturedAt = statSync(join(SOURCE_DIR, '.last-run.json')).mtime;
const stamp = `${capturedAt.getFullYear()}-${String(capturedAt.getMonth() + 1).padStart(2, '0')}-${String(
  capturedAt.getDate(),
).padStart(2, '0')} ${String(capturedAt.getHours()).padStart(2, '0')}:${String(capturedAt.getMinutes()).padStart(2, '0')}`;

mkdirSync(OUT_DIR, { recursive: true });

const pages = [];
MANIFEST.forEach((entry, index) => {
  const source = findSource(entry);
  const name = `${String(index + 1).padStart(2, '0')}_${entry.step}_${entry.title.split(' —')[0].replace(/[ ()·]/g, '')}.png`;
  copyFileSync(source, join(OUT_DIR, name));
  pages.push({ ...entry, name, base64: readFileSync(source).toString('base64') });
  console.log(`  ${entry.step.padEnd(4)} ${name}`);
});

const html = `<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><title>${escapeHtml(TITLE)}</title>
<style>
  @page { size: A4 landscape; margin: 10mm; }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: "Malgun Gothic", "맑은 고딕", system-ui, sans-serif; color: #1a1a1a; }
  .sheet { page-break-after: always; height: 190mm; display: flex; flex-direction: column; }
  .sheet:last-child { page-break-after: auto; }
  .cover { justify-content: center; padding: 0 18mm; }
  .cover h1 { font-size: 30pt; margin: 0 0 4mm; letter-spacing: -0.5pt; }
  .cover .sub { font-size: 12pt; color: #555; margin-bottom: 10mm; }
  .cover dl { display: grid; grid-template-columns: 34mm 1fr; gap: 3mm 6mm; font-size: 10.5pt; margin: 0; }
  .cover dt { color: #777; }
  .cover dd { margin: 0; }
  .warn { margin-top: 10mm; padding: 5mm 6mm; background: #fdf3e7; border-left: 3mm solid #d9761f;
          font-size: 10pt; line-height: 1.65; }
  .head { display: flex; align-items: baseline; gap: 4mm; margin-bottom: 2mm; }
  .step { font-size: 11pt; font-weight: 700; color: #d9761f; }
  .title { font-size: 15pt; font-weight: 700; }
  .say { font-size: 10.5pt; line-height: 1.6; color: #333; margin-bottom: 3mm;
         padding-left: 3mm; border-left: 1mm solid #ddd; }
  .shot { flex: 1; min-height: 0; display: flex; align-items: flex-start; justify-content: center; }
  .shot img { max-width: 100%; max-height: 100%; object-fit: contain;
              border: 0.4mm solid #ddd; border-radius: 1.5mm; }
</style></head><body>

<section class="sheet cover">
  <h1>${escapeHtml(TITLE)}</h1>
  <div class="sub">노트북이 안 켜져도 이 문서로 진행한다</div>
  <dl>
${args.meeting ? `    <dt>미팅</dt><dd>${escapeHtml(args.meeting)}</dd>` : ''}
    <dt>촬영 시점</dt><dd>${stamp} · <code>pnpm run e2e:demo</code> 실 Postgres 관통 실행</dd>
${args.scenario ? `    <dt>시나리오</dt><dd>${escapeHtml(args.scenario)}</dd>` : ''}
    <dt>담은 화면</dt><dd>시연 7단계 + 물으면 여는 보조 2장</dd>
  </dl>
  <div class="warn">
    <b>이 자료의 한계 — 미리 알고 들어간다.</b><br>
    ① 원본이 <b>1280×720 뷰포트</b> 캡처라 S1·S4 는 아래쪽이 잘려 있다. 화면 전체가 아니다.<br>
    ② 브리핑 헤더의 <b>“오래된 자료 · 실행 전 재확인”</b> 은 결함이 아니라 설계대로 동작하는 것이다
       (자료가 15분 지나면 전체를 stale 로 표시). 물으면 그대로 답한다 —
       <i>“15분 지난 자료를 최신인 척 안 합니다.”</i><br>
    ③ 실물이 뜨면 실물을 쓴다. 이건 대비책이지 대체물이 아니다.
  </div>
</section>

${pages
  .map(
    (page) => `<section class="sheet">
  <div class="head"><span class="step">${escapeHtml(page.step)}</span><span class="title">${escapeHtml(
      page.title,
    )}</span></div>
  <div class="say">${escapeHtml(page.say)}</div>
  <div class="shot"><img src="data:image/png;base64,${page.base64}" alt="${escapeHtml(page.title)}"></div>
</section>`,
  )
  .join('\n')}

</body></html>`;

// 🔒 HTML 은 레포에 남기지 않는다 — 이미지를 base64 로 품어 780KB 가 되는데, 그건
//    PDF 와 같은 내용의 **두 번째 사본**이다. 커밋되는 산출물은 PNG 9장(`MANIFEST` 항목 수) + PDF 뿐이다.
const htmlPath = join(tmpdir(), 'demo-backup.html');
writeFileSync(htmlPath, html, 'utf8');

const browser = await chromium.launch();
const page = await browser.newPage();
await page.goto(`file://${htmlPath.replaceAll('\\', '/')}`, { waitUntil: 'load' });
await page.pdf({
  path: join(OUT_DIR, '백업화면.pdf'),
  format: 'A4',
  landscape: true,
  printBackground: true,
  margin: { top: '10mm', bottom: '10mm', left: '10mm', right: '10mm' },
});
await browser.close();

const pdfSize = statSync(join(OUT_DIR, '백업화면.pdf')).size;
console.log(`\n백업화면.pdf — ${pages.length + 1}쪽 · ${(pdfSize / 1024 / 1024).toFixed(1)}MB`);
console.log(`촬영 시점 ${stamp}`);
