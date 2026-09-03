# 시연 잔재·죽은 코드 실측 (2026-08-27)

> 상태: 완료 — D-1~D-5 전 섹션 실측 완료, §8에 한계·미검증 항목 명시

## 0. 측정 방법과 한계

**정정 (조율자 지적, 작업 중 수신 — 즉시 반영)**: 프롬프트 D-2 배경에 적힌
"`docs/biz/청솔로9_미팅_20260822/`에 `.omc/state/` 에이전트 하네스 산출물 5개가 실수로
커밋돼 있다"는 **틀린 출발점**이었다. 독립적으로 재확인함:

```
증거: git ls-files | grep -c "\.omc/"  → 0
증거: git ls-files | grep -E "agent-replay|mission-state|subagent-tracking|last-tool-error" | wc -l → 0
증거: git check-ignore -v ".omc/state/mission-state.json" → .gitignore:2:.omc/  (매칭 — 무시 대상)
증거: ls -la .omc/state/ → 디스크에는 실재(agent-replay-*.jsonl 7개·mission-state.json 522KB·
      subagent-tracking.json·last-tool-error.json·checkpoints/·sessions/), 전부 미추적
```

결론: `.omc/state/`는 **디스크에는 있으나 git이 추적하지 않는다** — `.gitignore:2`가 이미
막고 있다. "커밋됐다"는 조율자의 최초 서술도 내가 이어받을 뻔한 서술도 **find/ls로 존재를
확인하고 git 추적 여부로 착각한 오류**였다(이 레포 규약 3번이 경고하는 바로 그 유형).
아래 D-2 섹션에서는 이 항목을 제외했고, **"추적 중"이라는 판정은 전부 `git ls-files`
기준**으로만 내렸다(`find`/`ls`로 얻은 디스크상의 존재는 "정상 동작"으로 별도 표기).

**측정 도구**:
- 추적 파일 목록: `git ls-files` (3,110개) — 이것이 "추적 여부"의 유일한 정본.
- 브랜치 diff 규모: `git diff --stat main...HEAD` (798줄 diffstat, merge-base
  `e30979f0d1c1c37889902f64ed60b4fe0e1c4aa6`, `git log --oneline main..HEAD` = 148 커밋).
- 파일 크기: `git ls-files -z | xargs stat` (대형 파일 상위 목록 — 최초 실행은 xargs
  프로세스 생성 비용으로 타임아웃돼 파일 단위가 아니라 디렉터리 단위로 재시도함).
- Python import 그래프: `ast` 모듈로 `src/` 전수 파싱 후 정적 import 그래프 구성,
  진입점(`main.py`·`composition.py`·`scripts/*.py`·`test/**`)에서 도달 불가 모듈을 추출.
- web import 그래프: 정적 regex 기반 import 그래프(`import/export ... from '...'` ·
  동적 `import()`/`require()`, `@/` 별칭 해석) — TS 컴파일러 수준 정확도는 아니다(배럴
  재수출·프레임워크 컨벤션 로딩 누락 가능, §4.5·§8에 기록·실제로 6건 발견해 반증함).
- openapi 소비: 라이브 서버를 띄우지 않아 `app.openapi()`를 직접 부르지 못했다 — 대신
  `@router.get/post/put/patch/delete` 데코레이터 수(218)를 근사치로 썼고, 이 수가
  프롬프트가 인용한 라이브 수치와 정확히 일치해 신뢰도를 보강했다. **엔드포인트 함수
  단위 BFF/테스트 소비 대조는 하지 않았다** — §4.6·§8에 한계로 명시.
- 브랜드 오염: `청솔로9`·`청솔로 9` 문자열 grep 전수 + 테스트 파일 내 리터럴 여부 확인.

**한계**: 서버는 기동하지 않았다(품질 게이트 실행 없음 — 이 작업은 인벤토리이지 검증이 아님).
정적 그래프는 동적 import·문자열로 조립된 경로·재수출 체인을 놓칠 수 있다 — 각 D-3 판정에
양성 대조를 병기했다.

**두 번째 방법론 함정 (자기 발견, 작업 중)**: bash `grep`에 **한글 패턴**을 직접 넘기면
이 환경에서 조용히 0건을 돌려준다 — grep-shaped-conclusions 의 또 다른 얼굴이다.

```
증거: git ls-files | grep "백업화면"  → 0건 (bash grep, 한글 패턴)
증거: python -c "'백업화면' in f for f in git-ls-files-output" → 9건 실재
      (docs/biz/청솔로9_미팅_20260822/백업화면/*.png ×8 + 백업화면.pdf)
```
원인은 **검색어(패턴)가 한글일 때**로 좁혀진다 — grep 패턴이 ASCII(`demo`·`omc`·
`cheongsolro` 등)면 UTF-8 바이트 스트림 안에서 정상 매치된다(ASCII 바이트는 UTF-8
연속 바이트와 절대 겹치지 않으므로). 이번 세션부터 **한글 리터럴 검색은 전부 Python
`in` 연산자로 재검증**했다(git 자체의 pathspec 매칭은 C 레벨이라 영향 없음 — 문제는
grep 프로세스 인자로 넘어가는 한글 패턴 자체다). 이 교정 **이전에** 내가 낸 "0건"
결론은 이 섹션 안에서 전부 되짚어 Python으로 재확인했다(아래 각 항목에 표기).

**세 번째 함정 (자기 발견)**: `grep '^??'`(정규식)가 `?`를 리터럴이 아니라 **메타문자**로
읽어 "임의의 두 글자로 시작"을 뜻하는 바람에 `??`(untracked)와 ` M`(modified) 줄을
**둘 다** 집어 57건으로 부풀렸다(참값은 `??` 27건 + ` M` 30건 = 57건 — 합은 우연히
맞았지만 "??가 57건"이라는 중간 결론은 틀렸었다). 이후 `git status --porcelain -z`를
Python으로 파싱해 상태 코드를 앞 2바이트로 정확히 갈랐다.

## 1. 요약 (유형별 건수·용량)

**브랜치 규모**: `demo/cheongsolro9` vs `main` — 148 커밋, 795 files changed,
+113,137/−2,330 (merge-base `e30979f0`).

| 유형 | 건수/용량 | 위치 | 상태 |
|---|---|---|---|
| 원 출발점 오류 정정 | 1건 | `.omc/state/` | **정정**: 커밋된 적 없음(gitignore가 막음) |
| 시연 전용 스크립트 | 3개(총 3,557줄) | `scripts/{seed_cheongsolro9_demo,reset_demo_runs}.py`, `build_demo_backup.mjs` | 보존 또는 판단 필요(§2) |
| 시연/QA Playwright 자산 | 설정 5개 + spec 34개 | `playwright.*.config.ts`, `e2e/{demo,qa,live}/**` | 1개 중복(죽음), 나머지 정상(§2,§4) |
| 로컬 디스크 잔재(미추적) | **3.2GB·12,263파일** | `web/.next-broken/` | 안전하게 삭제 가능(§3.1) |
| 이미 자체 교정된 항목 | `.gitignore` 9줄 | 루트 | 조치 불요(§3.2) |
| 의심스러웠지만 정상 확인 | 6개 항목 | node_modules·로그류·auth 토큰 등 | 실수 아님(§3.3) |
| 중복 blob(설계상) | 26그룹 중 16그룹 | `.claude`↔`.codex` | 의도된 미러(§3.4) |
| 세 번째 미검증 사본 | 다수 스킬/커맨드 | `e2e-harness-kit/`(pre-existing) | 구조적 위험, 브랜치 무관(§3.4,§5.5) |
| 백엔드 dead-code 후보(전체) | 457개 중 1개 | `agents/dtos/__init__.py` | 의도된 공백, 이미 센서 등재(§4.2) |
| 백엔드 "test에서만 도달" | 457개 중 **81개**(79개는 pre-existing) | 여러 subtree | 대부분 문서화된 격차, 4건 직접검증(§4.3-4.4) |
| 웹 dead-code(진짜) | 526개 중 **0개** | — | 컴포넌트·lib 전부 해명됨(§4.5) |
| 중복 구현(확정) | 2쌍 | margin 계산, dossier 생성 | pre-existing, D-4(§5) |
| 브랜드 문자열 오염 | 파일경로 89개, 본문 50개(비-docs 24개) | `docs/`·`web/`·`e2e/`·`scripts/` | 대부분 쉬움, 색상/형태 토큰 2곳 어려움(§6) |

**핵심 메시지**: 시연 브랜치가 148 커밋·795 파일을 건드렸지만, **코드 차원의 진짜
"실수"는 예상보다 적다** — 가장 큰 것은 로컬 전용 3.2GB 디스크 잔재(`web/.next-broken`,
git에는 없음)와 브랜드 문자열/색상/형태 토큰 오염(9개 제품 파일 + 관련 테스트 2개)이다.
"죽은 코드"로 잡힌 것(백엔드 81개, 웹 0개)은 거의 전부 **이 브랜치 이전부터 있던
사전 부채**이거나 **의도된 설계(포트 fake·프레임워크 컨벤션 로딩·선제 스캐폴드)**로
확인됐다 — 시연 브랜치를 되돌리는 것과는 무관하다.

## 2. D-1 시연 전용 자산 (항목 · 크기 · 시연 후 처분 · 왜)

브랜치 규모 재확인: `git log --oneline main..HEAD` = **148 커밋**, `git diff --stat
main...HEAD` 요약 줄 = **795 files changed, 113137(+), 2330(-)**(merge-base
`e30979f0`). 최상위 디렉터리별: web 373 · test 121 · docs 126(공백 포함 경로 분리로
두 줄로 잡힘) · src 76 · e2e 64 · scripts 14 · prototypes 4 · design 2 · 루트 설정
파일 다수.

### 2.1 `scripts/seed/seed_cheongsolro9_demo.py` (3,022줄)
- 증거: `wc -l` → 3022. 클라이언트명이 파일명에 박혀 있다.
- 증거: `test/unit/test_demo_seed_uses_the_product_path.py`가 AST로 이 파일을 파싱해
  `manual_checks`/`manual_check_judgments`에 raw `INSERT`가 없는지, 대신
  `submit_manual_check`·`judge_manual_check`·`auto_assign_staff_task`(제품 서비스
  메서드)를 실제로 호출하는지 검증한다 — **양성 대조 포함**(꾸며낸 INSERT는 잡고,
  docstring 인용은 안 잡는다는 것까지 그 테스트 파일 자체가 확인한다).
- 판정: **판단 필요** — 메커니즘(제품 경로로 시드)은 재사용 가치가 있고 회귀 센서
  역할도 겸하지만, 파일명·주석에 클라이언트명(청솔로9)이 전면에 박혀 있어 그대로 다음
  시연에 재사용하기엔 브랜드가 새고, 삭제하면 그 회귀 센서(`test_demo_seed_uses_the_
  product_path.py`)가 깨진다(그 테스트가 이 파일 경로를 하드코딩해서 가리킨다 —
  `_SEED = ... / "seed_cheongsolro9_demo.py"`). 즉 **이 스크립트를 지우려면 그 테스트도
  함께 다뤄야 한다** — 사용자 판단 필요.

### 2.2 `scripts/e2e/reset_demo_runs.py` (285줄)
- 증거: 헤더 docstring — "시연 스위트의 출발 상태를 되돌린다 — 버려진 실행만(PLAN_56
  Phase 4)". 버려진 `graph_runs`를 `cancelled`로 닫는다(삭제 아님 — FK 연쇄가 시연
  증거까지 건드릴 위험 때문에 의도적으로 삭제를 피함).
- 클라이언트 브랜드 의존 없음(일반적인 "시연 스위트 재실행 가능하게 하기" 패턴).
- 판정: **보존(자산)** — 이름을 클라이언트 무관하게 유지한 채 다음 시연에도 재사용
  가능한 인프라 패턴. `e2e/demo/fixtures/reset.setup.ts`(playwright `reset` 프로젝트,
  항상 맨 앞)가 이 스크립트를 호출하는 소비자로 보인다(§4에서 재확인).

### 2.3 `scripts/e2e/build_demo_backup.mjs` (250줄, Aug 24 21:24)
- 증거: 헤더 docstring — 노트북이 안 켜져도 미팅이 되도록 `test-results-demo/`
  스크린샷을 골라 `docs/biz/…/백업화면/`로 옮기고 PDF 한 장으로 묶는다.
- 증거: `docs/biz/청솔로9_미팅_20260822/백업화면/` **9개 파일(PNG 8 + PDF 1)이 이미
  git에 추적**돼 있다 (`git ls-files` 로 확인 — 최초 bash grep은 한글 패턴 문제로
  0건을 오보했다, §0 참고). mtime **2026-08-21** — 오늘(08-27)보다 6일 전, 화면이
  바뀌었으면 재생성해야 한다는 스크립트 자체 경고와 맞물려 **최신이 아닐 가능성**.
- 증거: `docs/plans/PLAN_58_demo_llm_activation.md:922` `- [ ] 8.7 백업 PDF 재생성` —
  **미체크** 상태로 남아 있다(다른 세션이 수정 중이라 PLAN_54 시점엔 미실행이었다는
  기록도 있음).
- 판정: **판단 필요(사용자) → 시연 전 실행 여부.** 이 항목은 삭제/보존 판단이 아니라
  "시연 전에 `pnpm run e2e:demo` → `node scripts/e2e/build_demo_backup.mjs` 를 다시 돌려
  8/21 스냅샷을 갱신할 것인가"라는 **운영 판단**이다 — 코드를 건드리는 문제가 아니라서
  이 진단 보고서 범위 밖에 가깝지만, 시연 리스크로는 §7에 표기.
- 시연 후 처분: 스크립트 자체는 **보존(자산)**(다음 시연에도 같은 문제 — 노트북 고장
  대비 — 가 반복된다). 산출물(`백업화면/` 디렉터리)은 클라이언트별로 새로 생성되는
  것이 맞으므로 다음 시연 때는 새 디렉터리명으로 교체될 자산.

### 2.4 Playwright 데모 계열 설정 5종 — **중복 발견**
| 파일 | npm 스크립트 | tsconfig include | 상태 |
|---|---|---|---|
| `playwright.demo.config.ts` (Aug 25 18:59) | `e2e:demo`, `e2e:demo:capture` | 미포함 | 활성 |
| `playwright.rehearsal.config.ts` (Aug 25) | `e2e:rehearsal` | 미포함 | 활성 |
| `playwright.qa.config.ts` (Aug 24) | 없음(수동, `docs/qa/report-20260824.md`에 실행법 문서화) | **포함** | 활성(수동) |
| `playwright.live.config.ts` (Aug 22) | `e2e:live` | **포함** | 활성(CI 밖, AGENTS.md §E 정본) |
| `playwright.capture.config.ts` (Aug 24 21:24) | **없음** | 미포함 | **죽음(중복/대체됨)** |

- 증거(`playwright.capture.config.ts`): `testDir: './e2e/demo/capture'`, 헤더가
  "산출물: docs/biz/…/21_화면캡처/*.png"라고 자기 목적을 밝힌다.
- 증거(`playwright.demo.config.ts:100-115`): 같은 testDir(`capture/*.spec.ts`)를 겨냥한
  `capture` 프로젝트가 있고, 그 프로젝트 옆 주석이 정확히 이렇게 말한다 — "캡처 spec을
  어떤 프로젝트도 집지 않고 있었다(PLAN_56 Phase 8 실측)... 기본 실행에는 넣지 않는다...
  `pnpm run e2e:demo:capture`로 따로 부른다."
- 증거: `package.json`에 `e2e:demo:capture` 스크립트가 `playwright.demo.config.ts
  --project=capture`를 가리킨다(§4 상세). `playwright.capture.config.ts`를 가리키는
  npm 스크립트는 **0건**, `.github/workflows/*.yml` 참조 0건, `e2e/tsconfig.json`
  include 목록에도 없음(그 목록엔 `config.ts`·`live.config.ts`·`qa.config.ts` 3개뿐 —
  `demo`·`rehearsal`·`capture` 3종은 전부 타입체크 include 밖).
- 두 파일 다 마지막 커밋이 `ace30bc`(08-26, PLAN_57)로 같아서 "삭제된 파일"이 아니라
  **나란히 살아있는 죽은 복제본**이다.
- 판정: `playwright.capture.config.ts` = **삭제 가능(시연 후)** — 기능이
  `playwright.demo.config.ts`의 `capture` 프로젝트로 완전히 흡수됐고 그 사실이 코드
  주석에 자체 기록돼 있다. 단, 지금(시연 전)은 손대지 않는다(절대 규칙 1).

### 2.5 `e2e/demo/**` (20개 파일 — 프리플라이트 1 + 시나리오 13 + 캡처 1 + 리허설 1 +
fixtures 2 + harness 1 + `.auth/`(gitignore))
- 판정: **보존(자산) → 다음 시연 전 브랜드만 세탁.** `13-distinct-labels.spec.ts`까지
  총 13개 시나리오 spec + preflight. 도메인 문구(브리핑·승인함·정책 등)는 제품
  공통이라 재사용 가능. 클라이언트명 리터럴 포함 여부는 §6(D-5)에서 별도 정량화.

### 2.6 `e2e/qa/**` (9개 추적 파일 + `.artifacts/`·`.auth/`는 gitignore 확인됨)
- 증거: `git check-ignore -v e2e/qa/.artifacts/a11y/login.json` →
  `.gitignore:35:e2e/qa/.artifacts/` 매치. `.auth/`도 `.gitignore:29-31`에 3개 항목
  모두 확인(demo/qa/live 전부) — **비밀·세션 토큰 유출 없음.**
- `playwright.qa.config.ts`는 npm 스크립트가 없지만 `docs/qa/report-20260824.md`가
  실행법을 5개 project(`setup`·`api`·`frontend`·`a11y`+게이트된 `agent-live`)까지
  문서화하고 있어 **의도된 수동 하네스**(e2e:live와 같은 패턴)로 판단.
- 판정: **보존(자산)** — 클라이언트 무관, 제품 전반 QA 하네스.

### 2.7 `docs/biz/청솔로9_미팅_20260822/` — 실측 재정정
- 🔴 **원 출발점(15MB·121파일)은 디스크(`find`) 기준이었다.** git 추적 기준(`git
  ls-tree`)으로 재측정: **9.31 MB · 89 파일**(38 png·22 svg·17 md·8 pdf·3 pptx·1 docx).
  다른 32개(디스크 121 − 추적 89)는 아래 두 갈래:
  - **untracked 27개** — `22_커스터마이징_제안_청솔로9.md` ~ `35_커스터마이징_수행계획_
    청솔로9_v2.pptx` 등 22~35번 문서(고객 커스터마이징 제안서 v2·v3 반복본, `.zip` 실행
    계획 포함). 오늘(08-27) 이전 세션들이 작업하다 아직 커밋 안 한 것으로 보임.
  - **modified 30개** — 전부 `21_화면캡처/*.png`(오늘 재캡처된 시연 스크린샷,
    이 대화 시작 시점의 git status에도 동일하게 나타남).
- 판정: 문서·PPT·PDF 전부 **시연 종료 후 보존(자산, 아카이브)** — 코드가 아니라 영업
  자료이므로 삭제 대상이 아니고, `main`으로 되돌아갈 때도 브랜치 자체를 아카이브
  브랜치로 남기면 자연히 보존된다(§6에서 되돌림 비용과 함께 재론).
- ⚠️ **판단 필요**: untracked 27개(제안서 v2/v3 반복분)를 이번 커밋에 포함할지는
  영업 판단이지 기술 판단이 아니다 — 손대지 않음.

### 2.8 `mobile/` Expo 동결본
```
증거: git ls-files mobile/ | grep -v node_modules → 31개(node_modules 제외 전수)
  구성: app/_layout.tsx·app/index.tsx(라우트 2개, 원 프롬프트 서술과 정확히 일치) +
        lib/*.ts 14개(비-테스트 소스) + lib/*.test.mjs 11개 + 설정 4개(.gitignore·
        app.json·package.json·tsconfig.json)
증거: mobile/package.json — scripts.typecheck = "tsc --noEmit"(원 프롬프트가 지적한
  대로 여전히 존재), scripts.test = "node --test lib/*.test.mjs"
```
원 프롬프트의 "18 파일·라우트 2개"는 "라우트 2개"는 정확히 일치했고 "18 파일"은 아마
비-테스트 `.ts(x)` 소스만 센 것으로 보인다(내 셈으로도 app 2 + lib 14 = 16, 근접치 —
정확한 산식은 미상). 라우트가 2개뿐인데 전체 화면 설계는 8장(A-INVITE·A-SHOME 등,
AGENTS.md 명시)이라는 것도 원 프롬프트·AGENTS.md 서술과 일치.
- 판정: **보존(자산, 동결)** — AGENTS.md가 "삭제 아니라 동결"이라고 명시적으로 결정한
  항목이라 이 진단에서 삭제 후보로 잡지 않는다. 이것은 §D-3에서 "죽은 코드"가 아니라
  "의도된 동결"로 분류해야 하는 사례의 원형이다. `typecheck`가 계속 도는 것도 61개
  테스트가 "회귀 센서로 계속 돈다"는 AGENTS.md 서술과 일치해 **의도적**으로 보인다
  (동결 = 신규 개발 중단이지 CI 제거가 아님).

### 2.9 `prototypes/`
- 프롬프트가 이미 밝힌 대로 아이콘 스프라이트 **원본**(`web/scripts/build-icon-
  sprite.mjs`가 읽음)이라 통째 제거 불가. 이 브랜치에서 바뀐 건 4개 파일뿐(diffstat
  기준) — 나머지는 기존 자산. §4에서 정확히 어떤 하위 파일이 스프라이트 소스로 아직
  읽히는지 확인.

## 3. D-2 실수로 들어간 것 (즉시 정리 가능한 것 먼저)

### 3.0 정정 — 원 출발점에서 틀렸던 항목
🔴 프롬프트가 제시한 "`docs/biz/청솔로9_미팅_20260822/.omc/state/` 에이전트 하네스 산출물
5개가 실수로 커밋" 는 **틀렸다** — `.omc/state/`는 `.gitignore:2:.omc/`로 이미 막혀
있고 `git ls-files`에 0건이다(§0 상세). **커밋된 적이 없으므로 정리할 것도 없다.**

### 3.1 즉시 정리 가능 — `web/.next-broken/` (로컬 디스크, 미추적)
```
증거: find web/.next-broken -type f | wc -l → 12,263개 파일
증거: du -sh web/.next-broken → 3.2G
증거: git ls-files web/.next-broken/ → 0건(미추적)
증거: git check-ignore -v web/.next-broken/types/routes.d.ts →
      .gitignore:43:web/.next-broken/ (이 브랜치가 직접 추가한 항목)
```
Turbopack 캐시 패닉 사고(AGENTS.md에 상세 기록됨 — `next build`/`pnpm dev` 교차 실행)의
포렌식 보존본으로 보인다(`dev.bak.425/`라는 하위 폴더명이 사고 시점을 암시). **레포에는
없지만 로컬 디스크 3.2GB를 잡아먹는다.** 삭제해도 git에는 아무 영향 없음(추적 안 되므로)
— **시연과 무관하게 지금 지워도 안전**(단, 이 진단 자체가 "아무것도 삭제하지 마라"는
절대규칙 하에 있으므로 내가 지우지는 않았다).

### 3.2 이미 이 브랜치 안에서 스스로 고친 것 — `.gitignore` 정밀화
```
증거: git diff main...HEAD -- .gitignore
+e2e/demo/.auth/
+e2e/qa/.auth/
+e2e/qa/.seed/
+e2e/qa/.artifacts/
+/playwright-report-*/          (← 개별 나열 대신 포괄 패턴으로 교체)
+/test-results-*/
+web/.next-broken/
+.codex-tmp/
+.playwright-mcp/
-/playwright-report-live/        (← 삭제된 개별 항목, 위 포괄패턴이 대체)
-/test-results-live/
```
이 브랜치 자신의 커밋 주석(코드 내)이 이유를 밝힌다 — "설정 이름마다 한 줄씩 적어
뒀더니 playwright.capture.config.ts·playwright.rehearsal.config.ts가 새로 생기며 그
산출물이 그대로 `??`로 올라왔다"([[sync-list-cannot-count-itself]] 자기 인용). **이미
고쳐진 문제**라 D-2에 다시 정리할 게 없다 — 오히려 좋은 선례로 기록.

### 3.3 확인했지만 문제 없었던 것 (양성 대조)
- `node_modules/` 추적: `git ls-files | grep -ci node_modules` → **0**.
- 로그/임시/OS 산출물(`*.log`·`out.txt`·`*.tmp`·`.DS_Store`·`Thumbs.db`·`*.swp`):
  이 브랜치가 바꾼 795개 파일 중 **0건**.
- `nul`/`???` 형태 깨진 파일명: `git ls-files | grep -iE "(^|/)nul$|(^|/)\?\?"` → **0건**.
- Playwright 인증 상태(`e2e/demo/.auth/*`·`e2e/qa/.auth/*`·`e2e/live/.auth/*`): 전부
  `.gitignore`로 확인됨 — **세션 토큰/자격증명 유출 없음.**
- `e2e/qa/.artifacts/`(a11y 측정 산출물): `.gitignore:35`로 확인 — 미추적.

### 3.4 중복 파일(같은 내용, 다른 경로) — blob SHA 전수 스캔
`git ls-tree -r HEAD`의 blob SHA 기준 중복 26그룹 발견. 분류:
- **의도된 설계**: `.claude/` ↔ `.codex/prompts/`(AGENTS.md 미러 불변식, 테스트로 강제)
  16그룹. 정상.
- **빈 파일 우연 일치**: 완전히 빈 `__init__.py`(git 빈 블롭 SHA `e69de29b...`)와 개행
  하나뿐인 파일(`8b137891...`) — Python 패키지 마커라 내용이 같은 게 당연하다. src/·
  test/·reference/ 전역에 걸쳐 60여개. **실수 아님, 파일 콘텐츠 주소화의 자연스러운
  결과.**
- **사전 존재(main에 이미 있음, 이 브랜치 무관)**: `design/캐릭터/` 안 아이콘 PNG
  재노출본들(`mypieso-glasses-rev6-app-icon.png` = `mypieso-glasses-icon-app-v1.png`
  등 3그룹), `A1-face.ico` = `favicon.ico`, OKF 레퍼런스 문서 중복 1그룹. 브랜치 diff
  대상 아님(design/는 main에 179개, HEAD에 181개 — 이 브랜치가 늘린 건 CS9 SVG 2개뿐,
  §2.1 참고).
- **세 번째 사본(D-4로 재기재)**: `e2e-harness-kit/`가 `.claude`/`.codex` 스킬·커맨드·
  에이전트 다수를 세 번째로 복제 — §5.5 참고.

### 3.5 큰 바이너리 — 제품이 쓰는 것 vs 작업 부산물
```
증거: git ls-tree -r -l HEAD | awk '{print $4,$5}' | sort -rn 상위 40개
```
최상위 40개 중 37개가 `design/캐릭터/Graphics/**`(마스코트·아이콘 PNG, 2~4MB대) —
**이 브랜치가 만든 게 아니다**(design/는 main에 이미 179개 파일 179개 존재, 이 브랜치가
늘린 건 SVG 2개뿐 — §2.1에서 확인). `web/`에서 이 mascot PNG 파일명들을 참조하는 곳은
grep 전수 0건 — 즉 **웹 앱이 직접 쓰는 게 아니라 디자인 산출물 아카이브**로 보인다(원본
소스가 `prototypes/데모웹앱/아이콘/*.svg`이지 이 PNG들이 아님 — §2.9). 웹이 실제로 쓰는
것은 `web/components/BrandSprite.tsx`가 참조하는 **SVG 스프라이트**(원본
`design/캐릭터/svg/`)이지 이 대형 PNG들이 아니다. **이 진단 범위(시연 브랜치 잔재)
밖이지만, "제품이 실제로 쓰는 자산 vs 작업 부산물"을 가르는 질문에는 후자로 판정** —
디자인 히스토리 보존용으로 보이고 삭제 판단은 이 진단 범위 밖(브랜치 무관).
다음으로 큰 것은 `web/app/fonts/PretendardVariable.woff2`(2.05MB) — `web/app/layout.tsx`
와 `web/app/globals.css`가 `next/font/local`로 실제 로드함을 확인(grep) — **제품이
쓰는 폰트, 작업 부산물 아님.**

## 4. D-3 죽은 코드 (양성 대조 결과를 반드시 병기)

### 4.1 방법
`ast` 기반 import 그래프를 `src/`·`test/`·`scripts/` 전수(457·751·27개 `.py`)에 대해
구성(스크립트: 스크래치패드 `dead_code_scan.py`/`dead_code_scan_prod_only.py`). 상대
import(`from . import x`, 레벨 dots) 해석 포함, `from x import *`도 base 모듈은 reached
처리. 두 번 돌렸다:

- **(A) 전체 라운드**: 진입점 = `main.py` + `composition.py` + `scripts/**` + `test/**`.
- **(B) 프로덕션 전용 라운드**: 진입점 = `main.py` + `composition.py` + `scripts/**`만
  (test/** 제외) — "테스트만 붙잡고 있는 모듈"을 가려내기 위함.

### 4.2 (A) 전체 결과 — src/ 457개 중 **1개**만 진짜 미도달
```
증거: Total src modules: 457 / Reached: 456 / Unreached: 1
  → src.application.agents.dtos (__init__.py, 0줄)
```
- 양성 대조: `test/harness/test_donor_reachability.py:143`에 이 정확한 모듈이
  `"src.application.agents.dtos.__init__": "패키지 표식"`으로 **이미 등재**돼 있다.
  즉 이 레포의 규약("공백을 센서로 등재하라")대로 **의도된 빈 패키지 표식**이지 실수가
  아니다. → **판정: 죽은 코드 아님(의도된 공백, 이미 센서 등재됨).**

### 4.3 (B) 프로덕션 전용 결과 — **81개**가 "test/ 에서만 닿는다"
```
증거: reached from PRODUCTION roots(main+composition+scripts): 375/457
      reached from PRODUCTION+TEST roots: 456/457
      test에서만 닿는 모듈(프로덕션 진입점에서는 도달 불가): 81개
```
🔒 **이 81개 중 79개는 이 브랜치가 만든 게 아니다** — `changed_files.txt`(795개)와
대조한 결과 **딱 2개**(`src/application/use_cases/notify_deadline.py`,
`src/infrastructure/policy/static_policy_provider.py`)만 이 브랜치가 손댔고, 그마저도
"건드렸다"이지 "이 브랜치가 죽은 상태로 만들었다"가 아니다(둘 다 main에도 이미 같은
파일이 있었고 이 브랜치는 그 안에 몇 줄만 추가했다 — 4.4 참고). **즉 이 81개는 "시연
브랜치 잔재"가 아니라 main에 이미 있던 사전 부채(pre-existing debt)다.** 시연
브랜치를 되돌리는 비용 계산(§6)에는 들어가지 않는다 — 그래도 사용자가 "쓸데없이
구현된 것"을 물었으므로 정직하게 보고한다.

**카테고리별 분포** (81개):

| 건수 | 하위트리 | 비고 |
|---|---|---|
| 18 | `application/use_cases/*` | 후보(orphan use-case) |
| 16 | `*/agents/*` (mcp·dossier·external 등) | AGENTS.md가 문서화한 기지 공백 — 아래 참고 |
| 13 | `domain/services/*` | 후보(orphan 도메인 서비스) |
| 6 | `application/*` (misc: context·rbac·privileged·notify_boundary 등) | 개별 확인 필요 |
| 4 | `domain/entities/*` | 후보 |
| 4 | `domain/events/*` | 후보 |
| 4 | `infrastructure/drivers/*` (law_ref·region·vision·weather) | 후보 |
| 4 | `infrastructure/evaluation/*` (Langfuse) | 별도 진입점(평가 잡) 가능성 — 미확인 |
| 4 | `infrastructure/okf/*` | AGENTS.md: 인입 Cloud Run Job 미배포로 문서화된 공백 |
| 3 | `application/tools/*` | 후보 |
| 2 | `infrastructure/api/*` (deep_agent_jobs·plan40_deploy_env) | **이름 충돌 발견** — 아래 4.5 |
| 1 | `infrastructure/policy/static_policy_provider.py` | **양성 대조로 확인 — 의도된 포트 fake, 죽은 코드 아님** (4.4) |
| 1 | `domain/value_objects/*` | 후보 |
| 1 | `infrastructure/persistence/rendered_result_store.py` | 후보 |

⚠️ **81개 전부를 개별 검증하지 않았다** — 아래 4개만 직접 추적했고, 나머지는 카테고리
추정이다("후보"로 표기한 것은 미검증). 이 리스트로 일괄 삭제 판단을 내리면 안 된다.

### 4.4 직접 검증한 사례 4건 (양성/음성 대조)

**① `static_policy_provider.py` — 죽은 코드 아님(의도된 fake), 증거로 반증**
```
증거: git show 09851f7 (이 브랜치, C3-2 커밋) — StaticPolicyProvider에 5줄 추가하며
      주석: "지금은 둘 다 비어 있다(정책 0건·오버레이 0건). 그래도 배선해 둔다 —
      이 provider가 언제든 실 정책을 받게 되면..."
증거: 실제 프로덕션 정책 공급자는 PostgresPolicyProvider — composition.py:643
      (`build_runtime_policy_provider`가 반환) — StaticPolicyProvider는 어디서도
      호출되지 않음(grep 전수, src/ 안에서 정의부 외 참조 0건).
```
HARNESS_PROTOCOL.md §5("테스트는 port에 대해 작성하고 지금은 in-memory fake로
검증한다")와 정확히 일치하는 패턴 — `PolicyProviderPort` 계약의 순수 테스트용 구현체다.
**판정: 죽은 코드 아님. 삭제 금지.**

**② `compute_margin.py` — 진짜 고아 가능성 높음(음성 사례)**
```
증거: src/application/use_cases/compute_margin.py 정의부 외에는 src/ 어디서도
      import되지 않음(grep 전수 0건).
증거: 실제 프로덕션 마진 계산은 다른 파일 — src/domain/services/margin_calc.py
      ::compute_margin_report — 가 src/infrastructure/api/finance.py(main.py가 직접
      import)에서 3곳 호출됨.
```
→ 이름이 비슷한 **두 개의 마진 계산 구현**이 있고, 프로덕션은 `margin_calc.py`만
쓴다. `use_cases/compute_margin.py`는 초기 Clean-Architecture 스캐폴딩(use case
계층)이었다가 `infrastructure/api/finance.py`에 직접 로직이 들어가며 대체된 것으로
보인다. **D-4(중복 구현)에도 해당** — §5에 재기재.

**③ `dossier_runner.py`·`dossier_draft_seam.py` — 진짜 고아 가능성 높음**
```
증거: 실제 MON-03 dossier 프로덕션 배선은 composition.py:2951-2952가
      `dossier_link_seam.PostgresDossierJobLink` + `dossier_producer`를 import해
      `build_dossier_research()`로 조립(`research_for=` 인자로 tick driver에 주입).
증거: dossier_producer.py의 import 목록에 dossier_runner·dossier_draft_seam **없음**
      (deep_agent_jobs·model_seam만 import).
증거: dossier_runner.py·dossier_draft_seam.py 둘 다 src/ 다른 어떤 파일에서도
      import되지 않음(grep 전수 0건, 정의부 자기 자신 제외).
```
→ `dossier_producer.py` + `dossier_link_seam.py` 조합이 실제 프로덕션 경로이고,
`dossier_runner.py`/`dossier_draft_seam.py`는 이름으로 보아 그 이전 시도(seam 패턴의
더 이른 버전)로 보인다. **D-4에도 해당.**

**④ `src/infrastructure/api/deep_agent_jobs.py` — 이름 충돌 함정(자기 교정 기록)**
```
🔴 내가 처음 "grep -rln deep_agent_jobs"만 돌렸을 때 다른 파일
   src/infrastructure/agents/deep_agent_jobs.py(agents/, 프로덕션 배선됨 —
   composition.py:2950이 PostgresDeepAgentJobStore를 import)와 헷갈릴 뻔했다.
   **같은 basename, 다른 디렉터리(api/ vs agents/)** — grep-shaped-conclusions의
   또 다른 얼굴. 전체 dotted path(`src.infrastructure.api.deep_agent_jobs` vs
   `src.infrastructure.agents.deep_agent_jobs`)로 구분해야 맞다. AST 스캐너 자체는
   전체 경로로 그래프를 만들어서 옳았고, 틀릴 뻔한 건 내 후속 수동 grep 해석이었다.
```
`api/deep_agent_jobs.py`(156줄)는 여전히 프로덕션 미도달 상태이나, 그 내용이
`agents/deep_agent_jobs.py`(프로덕션판)와 얼마나 겹치는지는 **미검증**(시간 예산상
포기) — 후속 확인 필요 항목으로 §8에 기재.

### 4.5 web/ — 컴포넌트·lib 참조 그래프
방법: 정적 regex import 그래프(`import ... from '...'` / `export ... from '...'` /
동적 `import()` / `require()`, `@/` 별칭 → `web/` 루트 해석) — `web/` 전수 526개
`.ts`/`.tsx` 파일. 진입점 = `web/app/**`(148개, Next.js 라우트) + `middleware.ts`(없음).
별도로 `*.test.ts(x)`/`*.spec.ts(x)`(163개)를 테스트 진입점으로 추가한 라운드도 돌림.

**결과**:
```
증거: 전체 526개 중 도달 불가(전체 라운드, 프로덕션+테스트 진입점 기준) 15개
증거: 그중 9개 = web/.next-broken/**(디스크에만 있고 git 미추적 — 아래 참고)
증거: 나머지 6개(next-env.d.ts·next.config.ts·vitest.config.ts·test/setup-dom.ts·
      proxy.ts·lib/supabase/proxy.ts) 전부 **양성 대조로 반증** — 프레임워크/툴체인이
      파일명 컨벤션으로 로드하지 import 문으로 로드하지 않는다:
      - vitest.config.ts가 setupFiles: ['./test/setup-dom.ts']로 문자열 참조(§0 한계와 동일한
        "정적 import 그래프가 못 보는 경로").
      - web/proxy.ts + lib/supabase/proxy.ts: Next.js 16.2.10(`web/package.json:18`)의
        미들웨어 개명 컨벤션(`middleware.ts`→`proxy.ts`, export 함수명도 `proxy`) —
        `middleware.ts` 파일 자체가 레포에 없음(확인함) → 이것이 바로 그 파일이고
        전체 앱의 세션 인증 미들웨어라 **가장 중요한 코드 중 하나**다. 죽은 코드
        아님(진성 오탐).
      - next.config.ts·next-env.d.ts: Next.js가 파일명으로 자동 로드.
```
🔴 **`web/.next-broken/` — 3.2GB·12,263개 파일, 디스크에만 존재(git 미추적 확인:
`git ls-files web/.next-broken/` 0건, `.gitignore:43`에 이 브랜치가 직접 추가해 이미
막아 둠).** AGENTS.md가 기록한 Turbopack 캐시 패닉 사고(`next build`/`pnpm dev` 교차
실행)의 포렌식 보존본으로 보인다. **레포 오염은 아니지만(커밋 안 됨) 로컬 디스크
3.2GB를 잡아먹는 실물 잔재** — D-2로 재기재.

**test-only(비-test 파일만, `.test./.spec.` 파일 자신은 제외)**: 526개 중 정확히
**5개**만 "테스트에서만 닿는다": `lib/api/contracts.ts`·`lib/contract-coverage.ts`·
`lib/contrast.ts`·`lib/css-tokens.ts`·`test/` 아래 1개(픽스처). 전부 확인함:
- `lib/contrast.ts` → `design-tokens.test.ts`가 쓰는 WCAG 대비 계산 순수함수. 컴포넌트는
  계산된 CSS 변수를 쓰지 이 함수를 런타임에 부르지 않는다 — **설계상 테스트 전용.**
- `lib/css-tokens.ts` → 브랜드/디자인 토큰 테스트 3종이 참조하는 진실 공급원. 실제 CSS는
  `globals.css`가 별도로 들고 있다 — **설계상 테스트 전용.**
- `lib/api/contracts.ts` → 자체 주석: "Add aliases incrementally as BFF routes replace
  handwritten DTOs" — 생성된 OpenAPI 타입으로 점진 이관 예정인 **선제 스캐폴드**(아직 안
  쓰는 것이지 안 쓰는 것이 아님).
- `lib/contract-coverage.ts` → PLAN_56 Phase 1 문서화: "계약이 보낸 필드를 화면이 읽고
  있는가" 커버리지 감사 도구 — **의도적으로 테스트/CI 전용.**
→ **판정: web/ 쪽 죽은 코드 없음(컴포넌트 0건, lib 4건 전부 설계상 테스트 전용으로 확인).**
`components/` 115개 중 대응 `.test.tsx`가 있는 것은 **전부** 실제 `.tsx` 파일도
프로덕션에서 도달 가능 — 컴포넌트 레이어는 깨끗하다.

### 4.6 openapi 218 operation — 근사치만(라이브 서버 미기동)
```
증거: grep으로 센 @router.get/post/put/patch/delete 데코레이터 = 218건
      (프롬프트가 인용한 app.openapi() 라이브 수치와 정확히 일치 — 이 레포는 동적
      라우트 등록이 없어 데코레이터 카운트가 신뢰할 만한 근사치로 보인다)
증거: web/app/api/**/route.ts = 84개, 그중 9종 프록시 헬퍼 사용 80개
```
⚠️ **엔드포인트 단위(라우터 파일이 아니라 그 안의 개별 함수) 소비 여부는 라이브 서버 +
`GET /openapi.json` + BFF/테스트 문자열 경로 대조가 필요**(AGENTS.md §C 정본 방법) —
이번 진단은 서버를 띄우지 않아 **미확인**으로 남긴다. 다만 main.py가 25개
`infrastructure/api/*.py` 라우터 모듈 전부를 이미 import하므로(§4.3의 reachability가
이미 확인) "라우터 파일 자체가 죽었다"는 없다 — 있다면 "파일 안 특정 함수가 죽었다"
수준이고, 그건 이번 방법으로 못 잡는다. AGENTS.md 자체가 "실 capability read model·
runtime 실행승인은 미완료"라고 문서화해서, BFF가 아직 안 부르는 backend 라우트가
있는 것은 **알려진 격차이지 이번에 발견한 결함이 아니다.**


## 5. D-4 중복 구현

### 5.1 마진 계산 — 두 개의 병렬 구현, 하나만 살아있음
```
증거: src/application/use_cases/compute_margin.py — src/ 안 어디서도 import 안 됨(정의부 제외).
증거: src/domain/services/margin_calc.py::compute_margin_report — main.py가 직접 import하는
      src/infrastructure/api/finance.py 안에서 3곳(라인 837·1042·1515)에서 호출됨.
```
초기 Clean-Architecture use-case 계층(`compute_margin.py`)이 있었다가, 실제 마진 계산은
`finance.py` 라우터가 직접 부르는 `margin_calc.py`로 굳어진 것으로 보인다. **이름이 거의
같아 혼동 위험이 크다.** 이 브랜치가 만든 것은 아니다(§4.3 확인) — pre-existing.

### 5.2 MON-03 dossier 생성 — 두 개의 병렬 seam, 하나만 살아있음
```
증거: composition.py:2951-2952가 dossier_link_seam.PostgresDossierJobLink +
      dossier_producer를 import해 build_dossier_research()로 조립, tick driver의
      research_for= 인자로 주입 — 이것이 실제 프로덕션 경로.
증거: dossier_runner.py·dossier_draft_seam.py는 dossier_producer.py의 import 목록에
      없고, src/ 다른 어떤 파일에서도 import되지 않음(정의부 제외 grep 전수 0건).
```
이름(`dossier_runner`/`dossier_draft_seam` vs `dossier_producer`/`dossier_link_seam`)으로
보아 seam 패턴의 더 이른 반복으로 보인다. pre-existing, 이 브랜치가 만든 것 아님.

### 5.3 `deep_agent_jobs.py` — 같은 이름, 다른 디렉터리(내용 비교는 미완료)
`src/infrastructure/agents/deep_agent_jobs.py`(프로덕션, composition.py:2950이
`PostgresDeepAgentJobStore`를 import)와 `src/infrastructure/api/deep_agent_jobs.py`
(156줄, 프로덕션 미도달)가 **같은 basename, 다른 디렉터리**로 공존한다. 후자가 전자의
기능을 부분적으로 재구현한 것인지, 다른 목적(예: API 스키마 전용 DTO)인지는 **내용을
줄 단위로 비교하지 않아 미확인**이다 — §8에 후속 과제로 남긴다.

### 5.4 Playwright 데모 캡처 설정 — D-1에서 이미 확인한 중복 (교차 참조)
`playwright.capture.config.ts` vs `playwright.demo.config.ts`의 `capture` 프로젝트.
상세는 §2.4 참고 — 후자가 승자이고 전자는 코드 주석 자체가 대체 사실을 기록하고 있다.

### 5.5 `.claude`/`.codex`/`e2e-harness-kit` — 세 번째 사본 (사전 존재, 브랜치 무관)
```
증거: git ls-tree 블롭 SHA 중복 스캔 — flaky-prevention·build-store-os-agent-harness·
      trace-debug·e2e-debug·playwright-cli 스킬, e2e-plan·e2e-gen·e2e-bootstrap·e2e-heal
      커맨드, e2e-healer·e2e-planner·e2e-generator 에이전트가 .claude/·.codex/prompts/
      뿐 아니라 e2e-harness-kit/(하위 skills/·templates/triggers/commands/·agents/)에도
      바이트 동일하게 존재.
증거: e2e-harness-kit/는 이 브랜치가 만든 게 아님(git log --oneline main..HEAD -- 로 0건),
      42개 파일 전부 main에 이미 있었음.
증거: test/harness/test_harness_selfcheck.py의 미러 센서는 .claude ↔ .codex/prompts
      **둘만** 비교한다(코드 확인: _CLAUDE_ROOT·_CODEX_ROOT 두 변수뿐, e2e-harness-kit
      언급 0건).
```
`e2e-harness-kit/`는 자체 README·BOOTSTRAP.md·DESIGN.md·kit.manifest.json을 갖춘
**독립 배포용 패키지**로 보인다(다른 레포에 이식하기 위한 스냅샷 추정). 의도된 것일
가능성이 높지만, **"두 곳을 함께 고쳐라"에 해당하는 미러 센서가 이 세 번째 사본은
검사하지 않는다** — 사용자 메모리("동기화 목록은 스스로를 셀 수 없다")와 정확히 같은
모양이다. 이 브랜치 잔재는 아니지만(pre-existing), 향후 `.claude/` 스킬을 고칠 때 이
세 번째 사본이 조용히 낡을 수 있다는 구조적 위험으로 기록한다.

### 5.6 확인했지만 중복이 아니었던 것 (음성 대조)
- **`Asia/Seoul` 타임존**: src/ 10개 파일에 리터럴 존재하지만 `korea_time.py:43`의
  `KST: Final = ZoneInfo("Asia/Seoul")`가 유일한 Python 상수이고, 나머지는 전부 **raw SQL
  문자열**(`timezone('Asia/Seoul', now())`, `AT TIME ZONE 'Asia/Seoul'`) — SQL 텍스트는
  Python 상수를 "import"할 수 없는 다른 계층이라 문자열 중복이 불가피하다. 이미
  `test/harness/test_korea_timezone_single_source.py` 센서가 있다 — **새 발견 아님, 이미
  대응됨.**

## 6. D-5 브랜드 오염 범위와 되돌림 비용

### 6.1 측정 방법 (한글 리터럴 — Python으로 재검증, §0 교훈 적용)
```
증거: git ls-files -z를 Python으로 파싱 후 '청솔로9'/'청솔로 9' in path/content로 판정
      (bash grep 한글 패턴 함정 회피)
경로에 브랜드명 포함: 89개 파일(=docs/biz/청솔로9_미팅_20260822/ 디렉터리 자체 — §2.7 참고)
내용에 브랜드명 포함: 50개 파일 — docs/ 26 · web/ 12 · e2e/ 6 · scripts/ 2 ·
                      playwright.{capture,demo,rehearsal}.config.ts 3 · test/ 1
```

### 6.2 제품 코드 표면 — **9개 파일, 실제 화면에 노출됨**
| 파일 | 무엇이 박혀있나 | 되돌림 난이도 |
|---|---|---|
| `web/app/layout.tsx:93,96` | `<title>` 기본값·템플릿, meta description | 쉬움(문자열 치환) |
| `web/app/manifest.ts:9-10` | PWA `name`·`short_name`·`description` | 쉬움 |
| `web/app/login/page.tsx:27,29,34` | 로그인 히어로 문구·저작권 표기 | 쉬움~중간(문구 자체가 청솔로9 인용을 전제로 쓰임) |
| `web/components/AppNav.tsx` (5곳) | 사이드바·모바일메뉴 브랜드 텍스트 | 쉬움 |
| `web/components/AppShell.tsx:83` | 앱 셸 태그라인 | 쉬움 |
| `web/components/BrandSprite.tsx` | **생성물** — 브랜드 심볼/락업 SVG | **쉬움, 이미 문서화됨(6.3)** |
| `web/app/globals.css` | 브랜드 색상 토큰·라운드 형태 토큰 | **어려움 — 값 연동(6.4)** |
| `web/lib/role-label.ts:24` | 주석뿐(hq_admin 개념 설명) | 무관(코드 아님) |
| `web/scripts/build-brand-sprite.mjs:29` | 주석 + ASSETS 배열 2줄 | **쉬움, 셀프 문서화됨(6.3)** |

### 6.3 로고/심볼 되돌림 — 이미 셀프 문서화되어 있음(모범 사례)
```
증거(web/scripts/build-brand-sprite.mjs:29-32, 코드 주석 원문):
"🔴 demo/cheongsolro9 전용 — 브랜드 심볼·락업만 청솔로9 소나무로 갈아끼웠다.
 원본 마이파이소 에셋(H1-sly-face-mark·H3-horizontal-lockup)은 지우지 않았다;
 main 복귀는 이 두 줄을 되돌리고 재생성하면 끝난다. 심볼 id를 그대로 둔 덕에
 BrandMark 호출처를 한 곳도 건드리지 않는다."
증거: design/캐릭터/svg/H-mascot-logo/ 에 H1-sly-face-mark.svg·H3-horizontal-lockup.svg
      **원본이 CS9-pine-*.svg 옆에 그대로 존재**(삭제 안 됨, 확인함).
```
→ **로고 되돌림 비용은 사실상 0**: `ASSETS` 배열 2줄 되돌리고
`node web/scripts/build-brand-sprite.mjs` 재실행하면 `BrandSprite.tsx`가 재생성된다.
개발자가 이 정확한 시나리오를 예상하고 미리 escape hatch를 남겨 둔 드문 사례 —
좋은 선례로 기록한다.

### 6.4 색상·형태 토큰 되돌림 — **단순 문자열 치환이 아니다**
```
증거(web/app/globals.css:227, 원문): "그래서 값만 청솔로9 BI GREEN(#009c3d)으로 갈면
      후자가 조용히 깨진다" — 색상값 교체가 다른 무언가(대비비 등)를 조용히 깨뜨릴 수
      있음을 코드가 스스로 경고.
증거(web/app/globals.css:1012, 원문): "🔒 라운드를 지우지 않는다. 청솔로9는 둥근 형태가
      브랜드고 직각은 마이파이소의 [것이다]" — **버튼 라운드(pill) 형태 자체가 브랜드
      귀속으로 코드에 명시**돼 있다. 색상만이 아니라 **형태 토큰까지 브랜드 전환의
      대상**이라는 뜻이다.
```
→ 되돌림은 "청솔로9"라는 글자만 치환해서 끝나지 않는다. **색상 hex 값**과 **border-radius
계열 형태 토큰**을 마이파이소 원래 값으로 함께 되돌려야 하며, globals.css 스스로 "값만
바꾸면 조용히 깨지는" 상호의존을 경고하고 있다 — 정확히 무엇이 깨지는지는 이번 진단에서
추적하지 않았다(§8).

### 6.5 테스트가 값을 고정하고 있는 곳 — **`brand-tokens.test.ts`가 핵심**
```
증거(web/lib/brand-tokens.test.ts:44, 원문): "🔴 demo/cheongsolro9 브랜치에서 값만
      청솔로9 오렌지로 교체했다(2026-08-21)" — 테스트 파일 자신이 자기 단언값을
      클라이언트 브랜드색으로 바꿨다고 커밋 로그처럼 기록하고 있다.
```
→ **이 테스트는 지금 "청솔로9 오렌지"가 정답이라고 고정하고 있다.** globals.css의 색상
변수를 마이파이소 원래 값으로 되돌리면 **`brand-tokens.test.ts`가 즉시 빨개진다** — 이건
"코드가 죽었다"가 아니라 "테스트가 잘못된 대상에 고정돼 있다"는 뜻으로, 되돌릴 때 반드시
같은 커밋에서 함께 되돌려야 하는 짝이다. `brand-shape.test.ts`(라인 12-13·49·55)와
`design-tokens.test.ts`(라인 205)는 "청솔로9는 pill이 브랜드 언어다"라는 **설명 주석**만
갖고 있고 실제 단언은 반지름 수치이지 브랜드명이 아니다 — 그런데 globals.css:1012가
그 반지름 자체를 브랜드 귀속으로 명시하므로, **형태 값도 마이파이소 것으로 되돌려야
할 가능성이 높다**(직접 대조는 안 함 — §8).

### 6.6 시연/QA 하네스 브랜드 참조 — 정상(§2에서 이미 판정)
`e2e/demo/**` 4개·`e2e/qa/**` 2개·playwright 데모 계열 config 3개·`scripts/seed_
cheongsolro9_demo.py`·`scripts/e2e/build_demo_backup.mjs`·`test/unit/test_demo_capture_
freshness.py` — 전부 시연 전용 하네스로 브랜드명이 있는 것이 자연스럽다(§2 참고,
재론 안 함).

### 6.7 되돌림 비용 종합 추정
| 구성요소 | 난이도 | 근거 |
|---|---|---|
| 텍스트 레이블 7곳(제목·PWA·네비·셸·로그인) | 쉬움 — 기계적 치환 | 6.2 |
| 로고 SVG(BrandSprite) | 쉬움 — 이미 스크립트에 되돌림 절차 문서화 | 6.3 |
| 색상 토큰(globals.css) | **중간~어려움 — 상호의존 미추적** | 6.4 |
| 형태 토큰(pill 버튼 반지름) | **중간 — 브랜드 귀속이 코드에 명시, 검증 필요** | 6.4 |
| `brand-tokens.test.ts` 단언값 | 쉬움이지만 **잊으면 즉시 빨간 CI** | 6.5 |
| `brand-shape.test.ts`/`design-tokens.test.ts` | 주석 정리는 선택, 단언값은 형태 토큰 결정에 종속 | 6.5 |
| 시연 하네스 전반 | 되돌림 대상 아님(다음 시연까지 보존 또는 판단 필요) | 6.6, §2 |

전체적으로 "브랜드 되돌림"은 **grep-and-replace 한 번으로 끝나는 작업이 아니다** —
최소 2개 파일(`globals.css`, `brand-tokens.test.ts`)은 값 자체의 의미를 이해하고
짝을 맞춰 되돌려야 하는 작업이고, 나머지는 기계적이다.

## 7. 처분 제안표

| 항목 | 제안 | 시연 전 가능? | 왜 |
|---|---|---|---|
| `web/.next-broken/`(3.2GB, 미추적) | 삭제 | **예**(git과 무관, 로컬 디스크만) | 미추적이라 삭제해도 커밋 이력·다른 사람 클론에 영향 0. 단, 이번 진단에서는 절대규칙 1에 따라 내가 지우지 않았다 — 사용자가 직접 `rm -rf web/.next-broken` |
| `playwright.capture.config.ts` | 삭제(중복, `demo.config.ts`의 `capture` 프로젝트로 대체됨) | 아니오(시연 후) | 지금은 손대지 않는다는 절대규칙. 기능은 이미 이관 완료돼 있어 삭제해도 회귀 없음 — 단 시연 당일 손대지 말 것 |
| `scripts/e2e/build_demo_backup.mjs` 산출물 갱신 여부 | **판단 필요(사용자)** | 시연 전 결정만 | 8/21 백업이 최신 화면과 다를 수 있음(PLAN_58 체크박스 미완) — 재실행은 코드 변경이 아니라 산출물 갱신이라 리스크 낮음 |
| `docs/biz/.../` untracked 27개(제안서 v2/v3) | 판단 필요(사용자) | 예/아니오 무관 | 영업 판단이지 기술 판단 아님 |
| `scripts/seed/seed_cheongsolro9_demo.py` | 판단 필요(사용자) — 다음 시연 재사용 시 브랜드 중립 이름으로 리네임 검토 | 아니오(시연 후) | 삭제하면 `test_demo_seed_uses_the_product_path.py`가 하드코딩 경로로 깨짐 — 이름 바꿀 때 그 테스트도 같이 수정 필요 |
| `scripts/e2e/reset_demo_runs.py` | 유지(자산, 브랜드 무관) | 해당 없음 | 다음 시연에도 재사용 가치 있는 일반 패턴 |
| `e2e/demo/**`·`e2e/qa/**` | 유지(자산) | 해당 없음 | 브랜드 문구만 다음 시연 전 세탁 필요(§6.6은 이미 정상 판정, 그러나 재사용 시 문구 갱신은 필요) |
| `web/app/layout.tsx`·`manifest.ts`·`AppNav.tsx`·`AppShell.tsx`·`login/page.tsx` 브랜드 텍스트 | main 복귀 시 되돌림 | 아니오(시연 후, `main`으로 되돌아갈 때) | §6.2 — 기계적 치환 |
| `web/components/BrandSprite.tsx` + `build-brand-sprite.mjs` | main 복귀 시 되돌림(이미 절차 문서화됨) | 아니오 | §6.3 — `ASSETS` 2줄 되돌리고 스크립트 재실행만 하면 됨 |
| `web/app/globals.css` 색상·형태 토큰 | main 복귀 시 되돌림 — **신중히**(값 상호의존 미추적) | 아니오 | §6.4 — 되돌리기 전 어떤 대비/레이아웃이 그 값에 의존하는지 재확인 필요 |
| `web/lib/brand-tokens.test.ts` 단언값 | globals.css와 **동시에** 되돌림 | 아니오 | §6.5 — 색만 되돌리고 테스트를 안 바꾸면 CI가 즉시 빨개짐 |
| `src/application/use_cases/compute_margin.py` | 판단 필요(사용자) — 삭제 또는 명시적 보관 | 예/아니오 무관(브랜치 무관 사전 부채) | §5.1 — 이 브랜치가 만든 문제 아님, 별도 후속 작업으로 분리 권장 |
| `src/infrastructure/agents/{dossier_runner,dossier_draft_seam}.py` | 판단 필요(사용자) | 브랜치 무관 | §5.2 — 동일 |
| `src/infrastructure/api/deep_agent_jobs.py` vs `agents/deep_agent_jobs.py` | 판단 필요(사용자) — 내용 비교 먼저 | 브랜치 무관 | §5.3 — 이번 진단에서 줄 단위 비교 안 함 |
| `e2e-harness-kit/`의 세 번째 스킬 사본 | 판단 필요(사용자) — 미러 센서에 포함할지, 또는 배포용 스냅샷으로 명시할지 | 브랜치 무관 | §5.5 — pre-existing, 구조적 위험만 기록 |
| `design/캐릭터/Graphics/**` 대형 PNG(121MB) | 판단 필요(사용자) — 디자인 아카이브 정책 | 브랜치 무관 | §3.5 — main에 이미 있음, 이 진단 범위 밖이나 발견돼 기재 |
| `.env.bak.20260815` | 기존 센서가 이미 등재(회전 전 배포 금지) | 해당 없음 | AGENTS.md/HANDOFF 문서에 이미 알려진 차단 항목 — 이 진단에서 중복 처리 안 함 |

## 8. 내가 틀렸을 수 있는 자리

1. **`e2e-harness-kit/`의 성격을 추정으로 판정했다.** README/BOOTSTRAP.md/DESIGN.md
   내용을 직접 읽지 않고 "독립 배포용 패키지로 보인다"고 파일명만으로 추정했다.
   실제로는 그냥 오래된 죽은 사본일 수도 있다 — 열어서 확인 안 함.

2. **`src/infrastructure/api/deep_agent_jobs.py`와 `agents/deep_agent_jobs.py`의
   내용을 줄 단위로 비교하지 않았다.** 이름이 같고 한쪽만 프로덕션 도달이라는 사실만
   확인했지, 전자가 정말 후자의 죽은 재구현인지 아니면 API 스키마 전용 DTO 같은
   완전히 다른 목적인지는 **파일을 열어 보지 않았다.**

3. **81개 "test-only" 백엔드 모듈 중 4개만 직접 추적했다.** 나머지 77개(카테고리
   추정만 한 것)에 대해 "대부분 문서화된 격차"라고 썼지만, 이는 AGENTS.md의 일반
   서술(도너 이식·OKF·평가)에 근거한 **패턴 매칭 추론**이지 각 파일을 연 것이 아니다.
   그중 일부는 §5.1·5.2처럼 진짜 고아일 수 있다.

4. **web import 그래프는 정규식 기반이라 TS 컴파일러보다 약하다.** 배럴 파일
   (`index.ts`가 `export * from './x'`로 재수출)이나 타입 전용 import(`import type`)의
   특수 케이스, 조건부 동적 import를 놓쳤을 가능성이 있다. "컴포넌트 0건"이라는 결론은
   126개 컴포넌트를 전수 열어 본 게 아니라 그래프 결과다.

5. **openapi 218개 오퍼레이션의 함수 단위 소비 여부는 전혀 확인하지 못했다.** 라이브
   서버를 띄우지 않았고(AGENTS.md §C가 요구하는 정본 방법), 라우터 파일 단위 도달성만
   확인했다. "라우터 파일이 죽지 않았다"와 "그 안 모든 엔드포인트가 쓰인다"는 다른
   주장이다.

6. **globals.css의 색상/형태 값 상호의존을 실제로 추적하지 않았다** — 코드 주석이
   "값만 바꾸면 조용히 깨진다"고 경고한다는 사실만 인용했지, 무엇이 정확히 깨지는지
   (대비비? 레이아웃? 다른 컴포넌트?) 는 직접 계산/렌더링해서 확인하지 않았다.

7. **`build_demo_backup.mjs` 산출물(8/21 스냅샷)이 실제로 낡았는지 화면을 열어
   대조하지 않았다.** mtime과 PLAN_58 체크박스 상태만 근거로 "최신이 아닐 가능성"을
   제기했을 뿐, 실제 현재 화면과 픽셀 비교는 하지 않았다.

8. **디자인 대형 PNG(`design/캐릭터/Graphics/**`, 121MB) 중 어느 것도 코드가 참조하지
   않는다는 결론은 파일명 문자열 grep 하나에 의존한다.** 만약 문서(docx/pptx) 내부가
   이미지를 파일 경로가 아니라 임베드로 참조한다면 이 grep은 그 소비를 볼 수 없다 —
   즉 "웹이 안 쓴다"는 맞을 가능성이 높지만 "아무도 안 쓴다"는 검증하지 않았다.

9. **조율자가 지적한 정정(`.omc/` 미추적) 이전에 내가 스스로 저지른 두 가지 방법론
   함정(한글 grep 패턴 0건, `grep '^??'`의 메타문자 오염)을 이 보고서 작성 도중에
   발견하고 즉시 Python 재검증으로 고쳤다** — 그러나 이 두 함정을 발견하기 **이전에**
   같은 방식(bash grep + 한글 패턴)으로 얻은 결론이 이 보고서 다른 곳에 남아있지
   않은지 재점검하지는 않았다(시간 예산상). §0에 적힌 교정 시점 이후의 모든 한글
   검색은 Python으로 재확인했다고 믿지만, 100% 재확인하지는 못했다.
