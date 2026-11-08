# E2E 컨트롤 (계층 2 · 필요할 때만 연다)

> **이 파일은 자동으로 적재되지 않는다.** `AGENTS.md` 는 라우팅만 하고, 실측 상세는 여기 있다.
> 테스트를 실제로 돌리기 전에 해당 절만 읽는다.
>
> 🔒 **절 번호(§A~§E)는 이전 위치와 동일하다.** 소스 주석 여러 곳이 `AGENTS.md §C`, `AGENTS.md §E`
> 처럼 이 문자를 인용하고 있으므로 번호를 바꾸지 않는다. 새 절을 추가할 때도 기존 문자를
> 재사용하지 않고 다음 문자를 쓴다.

## 이 파일에서 필요한 절만 읽는 방법

파일 전체는 약 31KB 이므로 한 번에 읽지 않아도 된다. 아래 표에서 지금 하려는 일을 고른 뒤,
해당 제목을 `grep -n` 으로 찾아 그 범위만 `sed -n` 으로 읽는다.

| 지금 하려는 일 | 읽을 절 | 제목 검색어 |
|---|---|---|
| 웹 E2E(`pnpm run e2e:test`)를 돌린다 | §A | `### A. 웹 E2E` |
| 백엔드 `pytest` 를 돌린다, 또는 `web/` 을 고쳤다 | §B | `### B. 백엔드 Agent Kernel` |
| BFF 프록시·업스트림 배선을 확인한다 | §C | `### C. 프론트 ↔ 백엔드` |
| 로컬에서 실제 DB 데이터로 화면을 띄운다 | §D | `### D. 로컬에서` |
| 매장 등록 flow 를 실 백엔드까지 관통시킨다(`e2e:live`) | §E | `### E. **매장 등록 flow` |
| 시연(`e2e:demo`)·리허설·QA(`e2e:qa`) 선행 조건 | §B | `### B. 백엔드 Agent Kernel` |

⚠️ **증상이 원인을 닮지 않는 사례가 이 파일의 대부분이다.** 테스트가 대량으로 실패하면
개별 실패를 읽기 전에 먼저 해당 절의 환경 조건을 확인한다.

### A. 웹 E2E (Playwright) — 사용자 critical flow
**결정론적 트리거 (누구나/CI):**
- `pnpm run e2e:test` — 전체 웹 E2E(센서) · `pnpm run e2e:test:burn` — burn-in · `pnpm run e2e:selftest` — 앱 없이 킷 스모크 · `pnpm run e2e:install` — 브라우저 설치

**🔒 실행에 필요한 env — 외부 시크릿이 아니다(2026-08-16 정정).** `E2E_TEST_SECRET` 은
`/api/test/session` 이 **자기 env 와 대조하는 대칭 로컬 값**이고 `E2E_USER_EMAIL` 은 임의
문자열이다(`body.email ?? 'e2e-user'`). 발급받을 곳이 없으므로 그냥 정하면 된다 —
이걸 "시크릿이라 못 만든다"로 오해해 spec 을 작성해 두고 한 번도 돌리지 않은 적이 있다.
```bash
E2E_MOCK=1 E2E_TEST_SECRET=local-only E2E_USER_EMAIL=e2e@local.test npx playwright test --project=setup --project=chromium
```
게이트는 `NODE_ENV !== production` + `E2E_MOCK=1` 이라 prod 에서는 404 다.

🔴 **`web/.env.local` 이 이 스위트를 죽이던 것을 막아 뒀다**(2026-08-20 실측). §C·§D 를
따라 그 파일에 `STOREOS_API_URL` 을 넣으면 `shouldServeFixture` 규칙상 fixture 가 꺼져
**65건이 실패**했고, 그 실패는 제품 결함처럼 생겼다(파일을 치우면 90 passed — A/B 확인).
gitignore 대상이라 CI 에는 없으니 **같은 커밋이 기계에 따라 초록도 빨강도** 됐다.
`playwright.config.ts` 의 `webServer.env` 가 그 값을 빈 문자열로 덮어 의존을 끊는다 —
`test/unit/test_live_e2e_harness_contract.py` 가 그 한 줄을 고정한다. 실 백엔드를 타는
스위트는 §E 로 따로 있다.

⚠️ **그 방어는 Playwright 가 *직접 띄운* 서버에만 걸린다**(2026-08-23 실측). 로컬은
`reuseExistingServer: !CI` 라 :3000 에 떠 있는 것이 **무엇이든 채택**하고, 재사용 경로는
`webServer.env` 줄을 통째로 건너뛴다. §D 로 `pnpm dev` 를 띄워 확인한 뒤 그 서버를 남기면
그것이 `.env.local` 을 들고 있으므로 **89건 중 72건이 제품 결함처럼 실패**한다.
셸을 죽여도 Next 자식은 안 죽으니 포트로 확인해라 — 있으면 PID 로 종료한다.

**포인터가 `<nextjs-portal>`에 가로막히는 경우:** 2026-10-14 PLAN71의 320px 직원 메뉴 회귀 검사에서 Next 개발 표시기가 실제 누름 영역을 덮었습니다. `web/next.config.ts`에 이미 있는 캡처용 설정 `STOREOS_HIDE_DEV_INDICATOR=1`을 시험 서버 환경에 넣어 같은 소스로 다시 확인합니다. 제품 요소를 숨기거나 시험의 `elementFromPoint`·trial click 검사를 제거하지 않습니다. 첫 환경 실패와 재검사 결과는 별도로 남깁니다. 일반 개발 서버에서는 이 설정을 기본으로 켜지 않습니다.

```bash
netstat -ano | grep ":3000.*LISTENING"
```

🥇 **판별은 실패 비율로 한다.** 좁은 변경이 무관한 spec 을 80% 넘게 죽이면 그것은 코드가
아니라 환경이다. 개별 실패를 읽기 전에 이것부터 물어라.

🔴 **`next build` 와 `pnpm dev` 를 번갈아 돌리면 Turbopack 캐시가 깨진다** (2026-08-25 실측).
같은 `web/` 안에서 빌드와 dev 서버(그리고 데모용 :3200 dev 서버)를 섞어 돌리자
`.next/dev` 의 turbo-tasks 백엔드가 **패닉**했다:

```
thread 'tokio-runtime-worker' panicked at turbopack/.../operation/mod.rs:966:13:
Every task must have a task type TaskGuard { ... }
```

⚠️ **증상이 원인을 안 닮는다.** 테스트 쪽에는 `POST /api/test/seed` 의 `read ECONNRESET`
으로만 보이고, **매번 다른 테스트**에서 하나씩 터진다 — 딱 "플래키" 처럼 생겼다. 더 진행하면
dev 서버가 아예 못 뜨고 `Timed out waiting 120000ms from config.webServer` 로 끝난다.

🔒 **그 `ECONNRESET` 을 재시도로 삼키지 마라.** 한 번 그렇게 고치려다 되돌렸다 — 그것은
전송 잡음이 아니라 **dev 서버가 죽어 가고 있다는 신호**였고, 재시도는 그 신호를 정확히
지웠을 것이다([[red-gate-hides-defects]]).

⚠️ **증상 얼굴이 하나 더 있다: 테스트 표면이 404 를 준다** (2026-08-26 실측).
`pnpm --dir web build` 뒤에 dev 스위트를 돌리자 `POST /api/test/session` 이 **404**,
`POST /api/test/seed` 는 **매번 다른 테스트에서** `ECONNRESET` 였고 dev 서버 쪽에
`⨯ uncaughtException: Error: aborted` 가 찍혔다. 404 는 게이트(`E2E_MOCK`)가 닫힌 것처럼
읽혀서 **env 를 의심하게 만든다** — 실제로 `.env.local` 과 `webServer.env` 둘 다 `1` 이었다.
범인은 `web/.next` 안에 프로덕션 산출물(`BUILD_ID`·`export-marker.json`)과 `dev/` 가 섞인 것이다.
🥇 `web/.next` 를 지우면 낫는다(실측: 174/175 → **175/175**). **빌드는 항상 맨 마지막에** 돌린다.

🥇 **스위트는 하나씩, 사이에 빌드를 끼우지 말고 돌린다.** 그렇게 하면 깨끗하다(실측:
같은 커밋이 섞어 돌릴 때 2/6 실패, 단독으로 돌릴 때 131 전부 통과). 이미 깨졌으면
`web/.next` 를 지우고 다시 만든다.

**에이전트 트리거 (슬래시 커맨드/프롬프트):**
- `/e2e-plan <flow|설명>` — 계획서 생성 · `/e2e-gen <spec>` — spec 생성 · `/e2e-heal [test|PR|run-url]` — 실패 수정

### B. 백엔드 Agent Kernel 테스트 (pytest) — PLAN_01·06 + 각 capability Phase 5
**결정론적 트리거 (repo 루트에서):**
- `pytest` — 전체 커널 테스트(센서) · `pytest -m "not awaiting_impl"` — 지금 도는 것만(하네스 self-check) · `pytest -m security` — 침투/회귀 · `pytest -m readiness` — 출시 게이트(SPEC §18)

**무엇을 테스트하나(플랜 정렬):** 도메인 불변식·write-path 상태머신(PLAN_01 P1) · RLS 격리·복합FK(P2) · 권한상승 차단(P3) · kernel/HITL resume(P4) · RBAC 매트릭스·승인모델(P5) · outbox 멱등(P6) · OKF adapter(P7) · PII/trace redaction·prompt injection·autonomy guardrails·eval→promotion·cost·readiness(PLAN_06) · capability 루프(EXE-01·MON-03·PEO-01·MON-02 각 `test/e2e/test_*_loop.py`). 상세 매핑: `TESTING.md`.

**계층 분담(중요):**
- `e2e/` (Playwright) = **웹 UI 표면** 센서. PLAN_23 대시보드(Phase 2) 정렬.
- `test/` (pytest) = LangGraph active runtime **커널 불변식 + capability 루프**, bounded inner agent·soft memory·MON-03 Deep Agents·reviewed MCP·remote sandbox의 authority/RLS/lifecycle E2E. 플랜의 "E2E"는 여기 `test/e2e/`의 Python 전체-루프 테스트다(Playwright 아님).
- 권한 강제·cross-tenant 격리·자율성 게이트·룰엔진 결정성은 **프롬프트가 아니라 `test/`가 강제**한다(SPEC §5.1).
- Hermes Agent는 내부 팀 운영(production 분리)이라 두 하네스의 대상이 아니다.

**자가개선 루프:** 코드 변경 → `e2e:test`/`pytest` → 실패 시 `/e2e-heal`(웹) 또는 trace/로그 진단(백엔드) → 수정 → 재실행 → green. CI도 동일 트리거로 검증.

🔒 **`toBeVisible()` 은 대비를 보지 않는다** (2026-08-23 실측). 밝은 배경 위의 밝은 글자는
요소도 있고 텍스트도 있고 Playwright 가 클릭까지 하지만 **사람 눈에만 안 보인다** —
근태 화면의 면책 문구가 **1.34:1** 이었는데 타입체크·유닛 911·E2E 89 가 전부 초록이었다.
어두운 프로토타입 셸에서 밝은 제품 셸로 옮겨 오며 색이 따라온 것이 원인이다.
`e2e/tests/readable-surfaces.spec.ts` 가 표면 20장을 열어 **대비비로** 잰다(약 17초). 이 수치는 2026-08-23 당시 값이다. 2026-10-07 PLAN_70 Phase 2 GS에서 구 `[surface]` 16장을 뺀 뒤 `SURFACES` 목록은 39장이므로, 장수는 그 목록으로 센다.
⚠️ **새 표면을 만들면 그 목록에 한 줄 더한다** — 없는 화면은 검사되지 않는다.

🔴 **`web/` 를 만졌으면 웹 스위트를 돌려라 — 백엔드 pytest 는 그것을 대신하지 않는다**(2026-08-18 실측).
BFF 를 강화한 커밋 하나가 웹 가드와 픽스처를 동시에 무효화했는데, 백엔드만 돌리며 **6번의 push**
동안 몰랐다. 게다가 CI 의 `e2e` 잡은 가드 스텝이 앞에서 죽으면 **Playwright 를 아예 실행하지
않아서**, 잡이 빨간 것이 *"E2E 가 깨졌다"* 인지 *"E2E 가 안 돌았다"* 인지 구별되지 않았다.
가드는 `web-quality` 로 옮겼고 `test/unit/deploy/test_e2e_workflow_shape.py` 가 그 자리를 고정한다.

```bash
pnpm typecheck && pnpm --dir web test:unit && node --test web/lib/e2e-mock.test.mjs
```
⚠️ 마지막 것은 **`node --test` 전용 `.mjs`** 라 vitest 가 안 집는다 — 따로 부르지 않으면 안 돈다.

🔴 **공용 UI 를 바꾸면 스위트가 **셋** 다 낡는다 — 하나만 돌리면 나머지 둘이 조용하다**
(2026-08-25 실측). 카드 목록을 표로 바꾼 묶음에서 `pnpm run e2e:test` 를 초록으로 만들고
끝냈는데, 같은 DOM 을 이름으로 붙잡는 스위트가 둘 더 있었다:

| 스위트 | 무엇을 지키나 | 그때 상태 |
|---|---|---|
| `pnpm run e2e:workflow-studio` (`playwright.workflow-studio.config.ts`) | 업무 흐름의 빈 GUI 생성·드래그 연결·조건·배치·대화 버전 동기화·320/375px 화면 | 2026-10-25 브라우저 3건 통과. 기존 로컬 서버를 사용하고 업무·대화 HTTP 응답은 시험 자료로 대체합니다. 실제 Agent 검증과 구분하며, 결과는 `output/playwright/workflow-studio/`에 있습니다. 주소는 `E2E_WORKFLOW_BASE_URL`로 지정합니다. |
| `pnpm run e2e:hq-document` (`playwright.hq-document.config.ts`) | 실제 업로드·인입 worker·원문 개정·영향 항목 검토·새 기준 발행·두 매장 수행·본사 마감 | 2026-09-11 사설 State/Storage에서 고객 1 + reset/auth 2 통과. 외부 텍스트 색인만 명시적 로컬 대체. `.omx/plan66/local-continuation-20260911/document-final.xml` |
| `pnpm run e2e:data-return` (`playwright.data-return.config.ts`) | 실제 반환 요청·승인·이용 종료·파일 준비/다운로드·SHA 검증·반환 확인·재접속 | 2026-09-11 사설 State에서 고객 1 + reset/auth 2 통과. `.omx/plan66/local-continuation-20260911/data-return-final.xml`. 합성 매장 정보만 사용 |
| `pnpm run e2e:test` | fixture 기반 제품 flow | 초록으로 만들었다 |
| `pnpm run e2e:native-read-model` (`playwright.native-read-model.config.ts`) | 지정한 소유 합성 Case의 실제 API/RLS·DB→BFF→모바일 표시·재방문 | 2026-10-19 L45에서 인증 1개·고객 1개가 26.7초에 통과했습니다. 인증/onboarding bootstrap은 대역이고 지정 Case의 GET만 허용합니다. worker·모델·업무 생성은 없습니다. `tmp/native-read-model-browser-v2.log`, `output/playwright/native-read-model/`. 정리한 L45 예약은 재사용하지 않으며 재실행 조건은 아래 같은 절과 `e2e/SSOT.md`를 따릅니다. |
| `pnpm run e2e:r4-scope` (`playwright.r4-scope.config.ts`) | 필요 인원·근무 주기·결원 개정과 세무 증빙 철회·복원·새 준비본·원본 부재·권한 회수 | 2026-10-18 실제 앱·로컬 합성 API에서 인증 1개와 고객 흐름 4개가 재시도 없이 19.6초에 통과했습니다. 375px 가로 넘침이 없으며 세무 흐름의 캡처 2개를 직접 확인했습니다. 실제 PG·Agent·외부 효과 인수는 아닙니다. `tmp/evidence-browser-v2.log`, `output/playwright/evidence-browser-v2/`. 이전 3개 통과는 `r4-scope-browser-v1.log` 이력입니다. |
| `pnpm run e2e:demo` | **시연 대본** — 실 DB 읽기 전용 | **19건 빨강** (아무도 안 돌렸다) |
| `pnpm run e2e:rehearsal` | 시연 릴레이 쓰기 flow | 미실행 |
| `pnpm run e2e:live` | **실 백엔드 관통** — 등록·마진·초대·근무표·지원사업 | 미실행 |
| `pnpm run e2e:manager` (`playwright.manager.config.ts`) | PLAN68 M1 매니저 셸 열림·텍스트 전송·재방문·Enter 줄바꿈·초안 검토(접수하지 않음 복원, 맡기기)·320px. 실 API·실 DB, 모델만 고정 응답(`ManagerDemoGateway`), tick 은 spec 이 하위 프로세스로 실행 | 2026-10-04 55468 서버 `storeos_dev`에서 seed 1 + 고객 흐름 5 통과, 재시도 0, 서버 Traceback 0. tick 을 프로세스마다 새로 띄우면 lease owner 가 달라 진행하지 않으므로 한 프로세스에서 반복한다(`e2e/manager/harness.ts`) |
| `pnpm run e2e:hq` | HQ01 실 UI 초안 작성→검토→첫 v1 발행→두 매장 적용·새로고침 복구 | 2026-09-10 독립 초기화 5회 통과. 매회 고객 흐름 1건 + reset/auth 2건; 근거 `.omx/plan66/hq-browser-burn/results.json` |
| `pnpm run e2e:hq-revision` (`playwright.hq-revision.config.ts`) | HQ03 실제 UI 개정·매장 예외·미래 head·과거 원본 복원, 기존 세션/증빙 keep | 전용 `storeos_live`에서 계정·매장만 준비. 2026-09-11 통합 사본의 reset 1 + 고객 흐름 1 통과. 근거 `.omx/plan66/hq-s2-import-20260911/repaired-browsers.json` |
| `pnpm run e2e:hq-switch` (`playwright.hq-switch.config.ts`) | HQ03 두 매장 진행 기록의 검토된 전환과 새 담당자 수행 | 2026-09-11 통합 사본의 독립 초기화 2회 통과, 매회 reset 1 + 고객 흐름 1. 응답 유실 재전송·구/신 관계·이전 증빙·명시 매장 선택을 대조. 근거 위 `repaired-browsers.json` |
| `pnpm run e2e:hq02` | HQ02 실 UI 발행→직원·별도 매니저 수신 확인→본사 1매장/2기록 집계·타 매장/권한 철회 거부·375px 가독성 | 이전 2026-09-10 독립 초기화 5회와 별도로, 2026-09-11 통합 사본에서 고객 1 + reset/auth 2 통과. 근거 `.omx/plan66/hq-current-browsers-20260911/results.json`. 문서 개정 재검토 연결 완료로 해석하지 않음 |
| `pnpm run e2e:hq03` | HQ03 실 UI 작성·발행→두 매장 직원 수신→점검 생성·시작→직원 목록 진입·수행→관리자 마감·DB 대조·375px 가독성 | 2026-09-11 통합 사본에서 독립 초기화 5회 통과. 매회 고객 1 + reset/auth 2, 재시도 0. 근거 위 `results.json`. HQ03/04의 완료 의존성과 출시 판정은 PLAN66 대장을 따름 |
| `pnpm run e2e:qa` | QA 라운드(api·frontend 46장·**a11y axe**) — 2026-08-30 에 스크립트를 붙였다 | 그때까지 **한 번도 안 돌았다** |

⚠️ `e2e:demo`·`e2e:live` 는 CI 에 없고 실 Postgres 를 전제하므로 **손으로 부르지 않으면
영원히 조용하다.**

🔴 **`e2e:demo` 의 선행 조건은 §D 두 명령이 아니다** (2026-08-30 실측). 네 개의 벽을
차례로 넘었고 **넷 다 증상이 원인을 안 닮았다** — 아래 순서를 그대로 따르면 넘어간다.

```bash
STOREOS_LOCAL_MIGRATIONS=1 STOREOS_MIGRATION_DSN=postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev uv run python scripts/db/migrate_storeos.py
```
```bash
STOREOS_LOCAL_MIGRATIONS=1 STOREOS_MIGRATION_DSN=postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev uv run python scripts/db/setup_storeos_checkpointer.py
```
```bash
uv run python scripts/seed/seed_local_dev.py
```
그다음 §D 의 dev API 를 **8080 에** 띄운 채로:
```bash
DATABASE_URL=postgresql://app:app@127.0.0.1:5433/storeos_dev STOREOS_APP_DSN=postgresql://app:app@127.0.0.1:5433/storeos_dev STOREOS_SERVICE_DSN=postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev STOREOS_PHONE_HASH_PEPPER=local-dev-pepper-at-least-16-chars uv run --env-file .env python scripts/seed/seed_franchise_demo.py
```
🔒 **2026-09-15에 고객 전용 시드를 범용 프랜차이즈 시드로 바꿨습니다.** 현재 파일은 `seed_franchise_demo.py`입니다. 그 전에
시드한 `storeos_dev` 는 시드와 시연 리셋(`reset_demo_runs.py`)이 거부하므로, 아래 **`storeos_dev` 재생성**
절차를 따른 뒤 시드해야 한다. 또한 지도 후보에 보이는 브랜드 이름은 `DEMO_BRAND_NAME` 으로 바꾼다.

| 벽 | 화면·로그가 말한 것 | 진짜 원인 |
|---|---|---|
| ① `storeos_dev` 미마이그레이션 | — | **아무도 안 한다**(pytest 의 `storeos` 만 자동이다) |
| ② 체크포인터 미설치 | `/tick 500` · 브리핑 *"자동 처리 중 0"* | `relation "checkpoints" does not exist` — §D 에 이 명령이 **없었다** |
| ③ `--env-file .env` 만 붙임 | `PermissionDenied: platform service identity is unavailable` | `.env` 의 **hosted DSN** 이 시드의 `os.environ.setdefault` 를 이긴다. 진짜 원인은 `except Exception` 이 지운다 |
| ④ 실패한 run 이 남음 | `살아 있는 run 이 이미 있다 — 새로 만들지 않는다` | 재시드가 막힌다 → `reset_demo_runs.py` (`STOREOS_SERVICE_DSN`·`DATABASE_URL` 필수) |

🔒 ③ 이 특히 위험하다 — **DSN 을 명시하면 `--env-file` 을 이긴다**(실측). 모델 키는
`.env` 에서 받아야 하므로 둘을 함께 준다. `.env` 만 주면 시드가 **hosted 를 향한다.**

🥇 **시드는 `EXIT=0` 을 요구하라.** 부분 성공이 `EXIT=1` 로 끝나는데 화면 대부분은 이미
채워져 있어서, 그대로 스위트를 돌리면 *"에이전트가 한 일이 없다"* 로 보인다.

#### `storeos_dev` 재생성

시드 모양이 바뀌었거나 데이터가 섞였으면 DB 를 새로 만든다. 행만 지우고 다시 넣는 방법은 없다.
감사 테이블(`incidents`·`manager_case_events`·`customer_case_interactions` 등)이 append-only 라
트리거가 `DELETE` 를 거부하기 때문이다. 이 거부는 결함이 아니라 지켜지고 있는 불변식이므로,
트리거를 내려서 우회하지 않는다.

```bash
docker exec "$(docker ps --filter publish=5433 --format '{{.Names}}' | head -1)" psql -U postgres -d storeos_dev -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public; GRANT ALL ON SCHEMA public TO postgres, app, public; DROP SCHEMA IF EXISTS storeos_meta CASCADE;"
```

🔴 **`storeos_meta` 도 함께 지운다.** 마이그레이션 원장이 `storeos_meta` 에 있다. 따라서 `public` 만
지우면 다음 마이그레이션이 `applied=0` 으로 전부 건너뛰고, 테이블이 0개인 채 성공한 것처럼
끝난다(2026-08-21 실측). 그다음 §B 앞부분의 네 명령(마이그레이션, 체크포인터, `seed_local_dev.py`,
`seed_franchise_demo.py`)을 순서대로 실행한다. 마이그레이션 출력의 `applied` 는 0 보다 커야 하고,
마지막 시드 명령 전에는 §D 의 dev API 가 8080 에서 실행 중이어야 한다. 원래 절차는 삭제한 고객사
미팅 기록의 테스트 가이드 §2 에 있었다(원문은 커밋 `4a171237`).

🔴 **`e2e:qa` 는 자기 DB(`storeos_qa`)를 쓰고, 그 DB 는 아무도 만들어 주지 않는다**
(2026-08-30 실측 — 그래서 이 스위트가 한 번도 돌지 못했다). 한 번만 하면 된다:

```bash
docker exec "$(docker ps --filter publish=5433 --format '{{.Names}}' | head -1)" psql -U postgres -tAc "CREATE DATABASE storeos_qa"
```
⚠️ 컨테이너 **이름을 박지 마라** — 이 기계에서 5433 을 서비스하는 것은 `storeos-test-pg`
지만 다른 기계에서는 `storeos-db` 다. 이름을 박았다가 `e2e:rehearsal` 이
*"container … is not running"* 으로 죽고 **뒤 7건이 실행조차 되지 않은** 적이 있다.
```bash
STOREOS_LOCAL_MIGRATIONS=1 STOREOS_MIGRATION_DSN=postgresql://postgres:postgres@127.0.0.1:5433/storeos_qa uv run python scripts/db/migrate_storeos.py && STOREOS_LOCAL_MIGRATIONS=1 STOREOS_MIGRATION_DSN=postgresql://postgres:postgres@127.0.0.1:5433/storeos_qa uv run python scripts/db/setup_storeos_checkpointer.py
```
```bash
uv run python scripts/seed/seed_local_dev.py postgresql://postgres:postgres@127.0.0.1:5433/storeos_qa && uv run python scripts/seed/seed_qa_foreign_tenant.py
```
그다음 **8300 에 dev API 를 띄운 채로** 동적 라우트 ID 를 심는다(이것만 API 를 탄다):
```bash
LOCAL_DEV_API_PORT=8300 DATABASE_URL=postgresql://app:app@127.0.0.1:5433/storeos_qa STOREOS_SERVICE_DSN=postgresql://postgres:postgres@127.0.0.1:5433/storeos_qa STOREOS_PHONE_HASH_PEPPER=qa-only-pepper-at-least-16-chars uv run --env-file .env python scripts/dev/run_local_dev_api.py
```
```bash
uv run python scripts/seed/seed_qa_screens.py
```
⚠️ 심고 나면 그 API 를 **내려라** — 설정이 `reuseExistingServer: false` 로 자기 것을 띄운다.

🔒 `seed_local_dev.py` 는 `storeos_qa` 를 **허용한다**(`LOCAL_DEV_DATABASES` 는 셋이다).
한때 docstring 만 *"`storeos_dev` 로 끝나지 않으면 거부"* 라고 적어 두어 **불가능해
보였다** — 산문이 가드보다 좁아도 결과는 같다: 사람이 못 하는 일이라고 믿는다.

🔴 **그 표에 `e2e:live` 가 없어서 같은 일이 한 번 더 일어났다** (2026-08-29 실측).
디자인 리뷰 리메디에이션(`4836764`)이 접근성 개선으로 외부 링크의 접근 이름을
`{제목} — 공고 원문 보기 (새 창)` 로 바꿨는데(A-25), 그 이름이 제목을 **포함**하는 바람에
`e2e/live/tests/11-grants.spec.ts` 의 `getByRole('link', { name: 제목 })` 이 **두 개**를
잡아 strict mode 위반이 됐다. 제품은 옳고 spec 이 낡은 것인데, 그 커밋을 넣을 때
`e2e:live` 를 아무도 부르지 않아 **엿새 동안 몰랐다.**
⚠️ 증상이 원인을 안 닮는다 — 실패 메시지는 *"element not found"* 가 아니라
*"resolved to 2 elements"* 였고, 그 뒤 단계 전부는 **실행된 적이 없었다**
([[red-gate-hides-defects]]). 고친 뒤 그 사슬(동의→준비 시작→준비실→중단)이 처음
관통했다 — **40 passed**.
🔒 `test/harness/test_e2e_suite_registry.py` 가 이제 이 표를 지킨다: 루트의
`playwright*.config.ts` 는 **전부 이 표에 이름이 있어야 한다.** 새 스위트를 만들면
표가 함께 자라거나 빨개진다.
그리고 그 19건 중 10건이 60초 타임아웃이었다 — 뒤 단계는 *"실패"* 가 아니라 **실행된 적이
없었고**, 셀렉터를 고치자 그 뒤에서 새 실패 4건이 드러났다(`red-gate-hides-defects`).

🔒 **데모·리허설은 이제 스스로 출발 상태를 만든다** (2026-08-25). 두 설정 모두
`reset` 프로젝트가 `auth` **앞**에 서고, `scripts/e2e/reset_demo_runs.py` 가 ① 버려진 run 취소
② **실행 아티팩트 핀 갱신** ③ 스위트가 만든 케이스·마진 관찰·근무표 정리를 한다.
시드가 만든 3건은 `source_ref` 접두사로 갈라 **건드리지 않는다**.

🔴 **그전에는 리허설을 두 번 돌릴 수 없었고, 막힌 자리 넷이 전부 제품 결함처럼 생겼다:**

| 화면이 말한 것 | 진짜 원인 |
|---|---|
| `고를 수 있는 주가 없습니다` | 주기는 주 단위로 유일 — 지난 실행이 이미 만들었다 |
| `이미 8월 25일 14:28 에 기록한 근거입니다` | 오늘 근거는 하루 한 번 |
| `집행 연결이 열리지 않았습니다 — 실행 연결 없음` | **소스를 한 줄 고치면** `model_versions` 의 `executable_digest` 핀이 낡는다 |
| 브리핑에 `자동 처리 중 1` | 지난 실행이 남긴 `graph_runs` 한 줄 |

🔒 그 셋째가 특히 위험하다 — `storeos_dev` 에는 핀을 갱신하는 것이 **하나도 없었다**
(라이브 리셋에만 있었다). 백엔드를 만진 다음 리허설이 빨개지면 **먼저 핀을 의심하라.**
`test/unit/test_live_e2e_harness_contract.py` 가 두 리셋의 책임 목록을 고정한다.

⚠️ **`ECONNRESET` 는 "캐시가 찬 첫 실행" 에서 나온다** (2026-08-25 실측 2회).
워커 11개가 두드리는 동안 dev 서버가 `/api/test/seed` 를 **처음 컴파일**하느라 한 요청이
끊긴다 — 그래서 **매번 다른 테스트**에서 하나씩 터져 플레이크처럼 보인다.

조건은 두 가지다. 둘 다 실측했다:
1. `web/.next` 를 지운 직후
2. **직전 실행이 다른 설정이었을 때** — `e2e:demo`(env·포트가 다르다) 다음에 `e2e:test`

🔒 두 번 다 **곧바로 다시 돌리자 134/134** 였다. 그래도 재시도로 삼키지 마라 —
그것은 전송 잡음이 아니라 *"서버가 아직 준비되지 않았다"* 는 신호이고, 같은 신호가
[[red-gate-hides-defects]] 에서 dev 서버가 죽어 가는 것을 알려 준 적이 있다.

🥇 **표 선택자는 `e2e/fixtures/table.ts` 하나가 소유한다** (`rows()` · `nameCell()` · `actionCell()`).
같은 표현을 spec 마다 손으로 적으면 다음 재설계 때 **절반만 고쳐지고 둘 다 맞아 보인다.**
`e2e/specs/*.md` 계획서도 함께 고친다 — 거기서 spec 을 생성하면 낡은 선택자가 되살아난다.

🔒 **SVG 스프라이트의 `<title>` 은 사용자 표면이다.** 스크린리더가 읽고 툴팁으로 뜨는데
**눈으로는 안 보여서** 화면을 아무리 봐도 낡은 이름을 못 찾는다 — `ic-shield` 가 은퇴한 화면
이름 `정책 · 위임` 을 계속 말하고 있었다. 게다가 스프라이트는 셸에 먼저 주입되므로
`getByText(...).first()` 가 **항상 그 hidden `<title>` 을 집는다**(원인이 증상을 안 닮는다).
`web/lib/no-jargon.test.ts` 가 이제 그것을 센서로 잡고, 선택자 쪽은
`.filter({ visible: true })` 로 피한다. 🔴 `IconSprite.tsx` 는 **생성물**이다 —
원본 `archive/prototypes/데모웹앱/아이콘/*.svg` 를 고치고 `node scripts/build-icon-sprite.mjs` 로 다시 만든다.

### C. 프론트 ↔ 백엔드 관통 스모크 — **A·B 둘 다 그린이어도 미검증인 구간**

🔒 **A(E2E)도 B(pytest)도 BFF 의 업스트림 호출을 실행하지 않는다.** E2E 는 `E2E_MOCK=1` 이라
mock 분기로 단락하거나(핸들러 9개 + lib 4개) `STOREOS_API_URL` 미설정으로 503 에 걸려
**저하 경로**만 본다. 웹 유닛은 `fetch` 를 스텁한다. 즉 `proxyManagerGet`/`proxyUpstream` 은
**프로덕션 첫 요청이 곧 첫 실행**이 된다 — 2026-08-16 실측으로 확인했고, 그때 401 안내 문구
결함이 이 스모크에서만 드러났다.

⚠️ **Next 는 레포 루트 `.env` 를 읽지 않는다.** 루트에 `STOREOS_API_URL` 이 있어도 웹은 못
본다 — `web/.env.local`(gitignore 대상)이 필요하다. 이 사실이 오래 가려져 있었다.

```bash
uv run --env-file <smoke.env> uvicorn src.infrastructure.api.main:app --host 127.0.0.1 --port 8080
```
`smoke.env` = `SUPABASE_URL`·`SUPABASE_PUBLISHABLE_KEY`(publishable 만) + **DSN 은 로컬 테스트
DB 로 강제**(`postgresql://app:app@127.0.0.1:5433/storeos`). 🔒 루트 `.env` 의 DSN 은 hosted 를
가리키므로 그대로 쓰면 안 된다. 게이트를 넘겨 보려면 플래그명을 그대로 `=1` 로 준다
(`MANAGER_CASES_READ=1` 등).

`web/.env.local` = `STOREOS_API_URL=http://127.0.0.1:8080` + `E2E_MOCK=1` +
`E2E_TEST_SECRET=local-only`(세션 쿠키 발급용). 세션은 `POST /api/test/session` 으로 받는다.

**기대 결과** — 이 3단이 다 나와야 배선이 산 것이다:

| 단계 | 응답 |
|---|---|
| 플래그 off | 백엔드 `503 {"detail":"feature_disabled","featureFlag":…}` → BFF `manager_upstream_feature_disabled` · `retryable:false` |
| 플래그 on + 위조 토큰 | 백엔드 `401 unauthorized`(실 JWT 검증) → BFF `manager_upstream_401` · 재로그인 안내 |
| 연결 실패 | `502` — 위 둘과 **다른** 신호다. 502 가 보이면 도달 자체를 못 한 것이다 |

🔒 **DSN 은 `storeos_dev` 로 두고 돌려도 된다 — 오히려 그래야 한다**(2026-08-18).
위 예시의 `storeos` 는 pytest 공유 DB 라, 스위트가 도는 중이면 스모크와 서로를 깨뜨린다
(다른 세션의 `pg_migrated` 가 `DROP SCHEMA public CASCADE`). 스모크는 스키마만 있으면 되므로
`postgresql://app:app@127.0.0.1:5433/storeos_dev` 로 띄우면 **스위트와 병행**할 수 있다.

⚠️ **엔드포인트 목록은 `app.routes` 가 아니라 `GET /openapi.json` 으로 본다**(실측 176개).
그리고 **메서드·파라미터 위치까지** 확인하라 — `preview` 는 `GET ?token=`, `accept` 는
`POST ?token=` + JSON body 다. 손으로 짐작해 찌르면 405/422 가 나오고, 그것을 **배선 결함으로
오독하기 쉽다**(2026-08-18 실제로 한 번 그랬다 — 코드는 옳았고 probe 가 틀렸다).

⚠️ **`422`(필수 query 누락)가 `401` 보다 먼저 나오는 것은 이 앱 전체의 FastAPI 기본 동작**이다
(`/v1/attendance`·`/v1/staff-tasks` 등 기존 라우트도 동일). 새 라우트에서 그것을 보고 인가
결함으로 세지 마라 — 파라미터를 채워 넣고 다시 찔러 `401` 을 확인하는 것이 옳은 검사다.

### D. 로컬에서 **실 DB 데이터로** 제품 띄우기 (2026-08-17)

C 는 "배선이 도는가"만 본다. 화면에 **실제 데이터**를 띄우려면 두 가지를 더 넘어야 한다.

🔒 **`E2E_MOCK=1` 은 fixture 스위치가 아니다.** 그것은 테스트 표면(`/api/test/*`)을 여는
스위치이고, fixture 를 내보낼지는 **`storeos_e2e_branch` 갈래 쿠키**가 정한다. 갈래를 안
심으면 실 백엔드가 이긴다. (2026-08-17 이전에는 라우트 핸들러 9개가 `E2E_MOCK` 하나로
fixture 를 내보내, 실 백엔드를 붙여도 하드코딩 매장이 **조용히 이겼다.**)
⚠️ 갈래 쿠키는 `httpOnly` 라 콘솔에서 못 지운다 — 해제는 `POST /api/test/seed` 에
`{"branch": null}`.

```bash
STOREOS_LOCAL_MIGRATIONS=1 STOREOS_MIGRATION_DSN=postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev uv run python scripts/db/migrate_storeos.py && uv run python scripts/seed/seed_local_dev.py
```
```bash
DATABASE_URL=postgresql://app:app@127.0.0.1:5433/storeos_dev STOREOS_SERVICE_DSN=postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev STOREOS_PHONE_HASH_PEPPER=local-dev-pepper-at-least-16-chars uv run python scripts/dev/run_local_dev_api.py
```

⚠️ **pytest 공유 DB(`storeos`)를 쓰지 않는다** — 다른 세션의 `pg_migrated` 가
`DROP SCHEMA public CASCADE` 를 실행할 수 있다. `storeos_dev` 를 따로 쓴다.
⚠️ `tenant_memberships` 가 없으면 브리핑은 **빈 화면이 아니라 403** 이다.

🔴 **`graph_runs` 생산자는 이 두 명령이 함께 켠다** (2026-08-22, PLAN_54 C3 Phase 5).
`run_local_dev_api.py` 가 artifact manifest 를 조립해 심고(`enable_local_run_producer`),
`seed_local_dev.py` 가 라우트(`model_versions`)와 예산(`tenant_policies`)을 넣는다.
**셋 중 하나만 빠져도 증상이 다르다** — manifest 가 없으면 `build_product_workflow_gateway()`
가 조용히 `None` 이고, 있는데 라우트가 없으면 **서고 나서 첫 사용에 죽는다.** 둘 다
브리핑에서는 *"자동 처리 중 0"* 한 문장으로 보인다(= "에이전트가 보고 없었다" 가 아니라
**"한 번도 돌지 않았다"**).
⚠️ MCP·샌드박스가 꺼진 로컬에는 없는 도구가 9개 있어 `allowed_tools` 에서 빠진다 —
시드가 그 목록을 출력한다. 카탈로그 이름을 그대로 넣으면 run 생성이 통째로 거부된다
(`tenant policy tool 'mcp_notify' is unknown`).

🔒 `scripts/dev/run_local_dev_api.py` 는 **인증을 우회한다.** 배포 이미지에 실리지 않고
(Dockerfile 이 `scripts/` 를 파일 단위로만 복사), `APP_ENV=prod` 면 **조립 시점에** 죽고,
지정 토큰 하나만 통과한다. `test/unit/test_local_dev_api_guard.py` 가 셋을 고정한다 —
이 파일을 손볼 때 그 테스트를 먼저 읽어라.

### E. **매장 등록 flow 실 백엔드 E2E** (Playwright, 2026-08-20)

A 는 fixture 를 검증하고 C·D 는 배선이 도는지를 본다. 이 스위트는 **제품 흐름 하나를
브라우저에서 실 Postgres 까지 완주**시킨다 — 등록 flow 가 자동 검증되는 유일한 자리다.

🔴 **그전까지 `/onboarding` 은 한 번도 자동 검증된 적이 없었다.** 시드 스크립트가
`INSERT INTO stores` 로 매장을 심고 모든 스위트가 *이미 등록된 상태*에서 시작했기 때문이다.

```bash
pnpm run e2e:live
```

**선행 조건** — **`storeos_live`** 가 마이그레이션·시드된 상태(§D 의 두 명령을 그 DB 로).
🔴 `storeos_dev` 가 아니다(2026-08-22 개정, PLAN_54 C4 Phase 2). 이 스위트의 리셋은
구독과 F05 근거를 **테넌트 단위로** 지우므로 같은 DB 에 데모 시드가 있으면 파괴한다 —
실제로 두 번 파괴했고, `reset_live_e2e.guard_foreign_stores` 가 이제 그것을 막는다.
정본은 `playwright.live.config.ts` 의 두 DSN 상수다. 그리고
🔴 **떠 있는 `pnpm dev` 를 먼저 멈춰야 한다** — Next 16 은 같은 디렉터리에 dev 서버 두
개를 거부한다(포트가 달라도). 하네스는 **자기 서버 3개를 직접 띄운다**(Next 3100 · API 8100 · worker 8101). worker 는 `/tick` 을 받는
서버다(`scripts/dev/run_local_dev_worker.py`, 고정 토큰 `LIVE_TICK_TOKEN`). `/tick` 은 api 앱에 없다.

| 검증 | 파일 |
|---|---|
| 하네스 자체(실 백엔드 확인 · 하이드레이션) | `e2e/live/tests/00-harness.spec.ts` |
| 거절 분기(유사 매장 · 미결제 · 결제 거절) | `01-registration-guards.spec.ts` |
| 완주(폼 → 지도 → 결제 → commit → `STORE_ACTIVE`) | `02-registration-completion.spec.ts` |
| 결제 후에야 도달하는 분기(`map_not_confirmed` · 과금 대상 증가) | `03-paid-tenant-guards.spec.ts` |
| 마진 직접입력 → 실 Postgres → 계산 결과 | `04-margin-completion.spec.ts` |
| 초대 발급 → **다른 사람**이 수락 → 세 행 + 점주 명부에 등장 | `05-invitation-completion.spec.ts` |
| 등록 여정이 이력으로 남는가 · 점주가 `/work` 를 열면 [M5 Exit ③] | `06-registration-history.spec.ts` |
| 점검 목록 → 상세 → 증빙 · 업무 지시 · **다점포 격리** | `07-operations-and-tasks.spec.ts` |
| 근무 주기 → 직원 입력 → 확정 승인 요청 → 급여 | `08-schedule-and-payroll.spec.ts` |
| 점검·재고 · 캠페인 · 지원사업 | `09-checklist-and-inventory` · `10-campaigns` · `11-grants` |
| **브리핑**(제품의 정문) — 저하 문구가 뜨지 않는가 | `12-briefing.spec.ts` |
| **B등급 화면 전수** 21장 — 제목 + 그 화면 **자신의** 저하 문구 0건 | `13-screen-sweep.spec.ts` |
| 문의 등록 → 목록 → 상세 · 직원 사고 접수 → 점주 목록 → 상세 | `14-cases-and-incidents.spec.ts` |

🔒 **파일명의 숫자가 상태 설계다.** `workers: 1` 직렬이고 결제는 **테넌트 단위 sticky** 라,
`01`(미결제 전제)이 `02`(결제를 켠다)보다 먼저 돌아야 한다. `03` 은 그 반대를 전제한다.

🔒 **판정은 화면이 아니라 컬럼으로 한다.** `scripts/e2e/live_e2e_probe.py` 가 `stores` ·
`billing_subscriptions` 를 되읽는다. 화면의 "등록 완료" 와 `onboarding_state` 가 어긋나는
것이 바로 잡으려는 결함이므로 둘을 각각 확인한다.

🔒 **출발 상태는 시작 시 리셋한다**(`scripts/e2e/reset_live_e2e.py`, teardown 아님). 크래시한
실행은 뒤처리를 하지 않으므로, 뒤에서 치우면 다음 실행의 초록이 **운에 대한 진술**이 된다.

🔴 **마이그레이션을 만들었으면 `storeos_live` 를 다시 migrate 한다** (2026-08-29 실측).
`storeos`(pytest)는 `pg_migrated` 가 알아서 하지만 **`storeos_live`·`storeos_dev` 는
아무도 안 한다.** 새 컬럼을 쓰는 코드로 이 스위트를 돌리자 서버가
`psycopg.errors.UndefinedColumn` 을 **296번** 냈는데 결과는 **40 passed** 였다.

```bash
STOREOS_LOCAL_MIGRATIONS=1 STOREOS_MIGRATION_DSN=postgresql://postgres:postgres@127.0.0.1:5433/storeos_live uv run python scripts/db/migrate_storeos.py
```

🔴 **체크포인터는 마이그레이션이 아니다 — 따로 설치한다** (2026-08-30 실측).
`storeos_live` 는 96개 마이그레이션이 전부 적용된 상태였는데 `checkpoints` 테이블이
**없었다**(`storeos_dev` 도 같았다). 그러면 `/tick` 이 500 이고 브리핑은
*"자동 처리 중 0"* 한 문장만 말한다 — *"에이전트가 볼 것이 없었다"* 로 읽히지만 실제는
**한 번도 돌지 못한 것**이다([[zero-firings-looks-like-idle]]).

```bash
STOREOS_LOCAL_MIGRATIONS=1 STOREOS_MIGRATION_DSN=postgresql://postgres:postgres@127.0.0.1:5433/storeos_live uv run python scripts/db/setup_storeos_checkpointer.py
```

🥇 **왜 초록이었나 — 둘이 겹쳤다.** ① `/today`(브리핑)를 여는 spec 이 **0건**이었다:
제품의 정문에 실 백엔드 커버리지가 없었다. ② 화면이 **잘 저하됐다** — `BriefingBoard`
가 *"실시간 운영 브리핑 연결을 기다리고 있어요"* 를 그린다. 옳은 저하지만 그래서
*"기다리는 중"* 과 *"백엔드가 깨졌다"* 가 같은 화면이 된다
([[graceful-degradation-hides-a-500]]).
🔒 `e2e/live/tests/12-briefing.spec.ts` 가 이제 그 저하 문구를 `toHaveCount(0)` 으로
단언한다 — 브리핑 조립이 엮는 표 여섯의 배선을 그 spec 하나가 지킨다.
⚠️ **종료 코드만 보지 마라**: `grep -c "Traceback"` 로 `[WebServer]` 로그를 함께 센다.

⚠️ **이 스위트는 CI 에서 돌지 않는다**(결정 2026-08-20). 대신 상시 도는
`test/unit/test_live_e2e_harness_contract.py` 가 하네스가 의존하는 *사실*을 고정한다 —
웹이 발급하는 토큰과 백엔드가 받는 토큰의 일치, 스크립트 존재, 리셋 가드, `localhost` 접속,
`reuseExistingServer: false`. 그 5가지는 어긋나도 CI 가 조용하고 증상이 원인과 닮지 않는다.

🔴 **`baseURL` 은 `127.0.0.1` 이 아니라 `localhost` 다.** Next 16 dev 는 `/_next/*` 를
교차 출처로 보고 차단하는데, 그 결과는 오류가 아니라 **조용한 미하이드레이션**이다 —
`fill()` 은 성공하고 값도 DOM 에 남는데 `onChange` 가 React 에 닿지 않아 버튼이 영원히
`disabled` 다. 증상("입력이 안 먹는다")이 원인을 전혀 가리키지 않으므로 `00-harness` 가
이것을 **한 줄짜리 실패**로 먼저 터뜨린다.

## 테스트 자산 위치
- 웹: 테스트 `e2e/tests/*.spec.ts`, 계획서 `e2e/specs/*.md`, 픽스처 `e2e/fixtures/*`, 스모크 `e2e/selftest/*`.
- 백엔드: `test/{unit,integration,security,e2e,readiness}/`, 계약(contract-first) `src/domain/interfaces/ports/` 패키지(import 표면 `src.domain.interfaces.ports`), 페이크 `test/fakes.py`, 픽스처 `test/conftest.py`.
- ⚠️ 백엔드 활성 RED 스텁은 **2026-08-30 기준 1개**다 — `test/readiness/test_prod_assembly.py::test_prod_assembly_succeeds_with_reviewed_artifacts`(PLAN_60 P1.4, 결제 벤더 결정 대기).
  🔴 **그 1건이 이 제품의 종착점(T1)이라 특별히 중요하다.** *"`APP_ENV=prod` 로 앱이 조립된다"* 는 문장은 `awaiting_impl` 로 **자동 skip** 되므로 **아직 한 번도 초록이었던 적이 없다.** 지금 활성인 것은 그 반대를 고정하는 `test_payment_adapter_is_the_first_code_gap`(*"조립이 `PAYMENT_GATEWAY_VENDOR` 에서 막힌다"*)이고, 매니페스트가 그 둘을 `release_claim_allowed` 로 갈라 둔다 — 공백 등재는 **초록이 곧 미준비**라 게이트가 자기 반대를 증거로 쓰면 안 되기 때문이다.
  ✅ **2026-09-04 정정** — 결제 벤더가 토스페이먼츠로 정해지며 T1 은 마커를 떼고 **초록**이 됐다. 위 공백 센서는 `test_removing_the_payment_vendor_still_fails_closed`(벤더 env 를 빼면 여전히 막히는가) 로 옮겨 적었다. 이 절의 skip 1건 셈은 그날 이전의 기록이다.
  ⚠️ 2026-08-15~08-29 사이에는 0개였다(PLAN_46 Phase 1의 RED 2건은 Phase 2·3 배선으로 해소). 정본 인벤토리는 `TESTING.md`. 신규/미래 workstream이 `@pytest.mark.awaiting_impl`을 추가하면 `src/` 구현과 동시에 마커를 제거하며 GREEN으로 전환한다(플랜의 RED→GREEN 단계).
- 에이전트 역할: planner / generator / healer (`.claude/agents/`).
- 스킬: playwright-cli, trace-debug, e2e-debug, flaky-prevention (`.claude/skills/`).
- **에이전트 설정 동기화(불변식)**: `.claude/`(agents·commands·skills)와 `.codex/prompts/`는 **동일한 계층 구조와 내용을 미러**해야 Claude Code·Codex 양쪽에서 동일하게 동작한다. 즉 `.codex/prompts/` 트리 = `.claude/` 트리 — 같은 하위 디렉터리(`agents/`·`commands/`·`skills/<name>/SKILL.md`)에 같은 상대경로·같은 내용으로 둔다(flat 금지). 한쪽을 추가/수정/삭제하면 다른 쪽도 **같은 경로로** 반영한다. 단일 출처 지침은 CLAUDE.md(→ `@AGENTS.md`)로 두 에이전트가 공유한다. **이 미러 불변식은 `test/harness/test_harness_selfcheck.py`의 미러 센서가 코드로 강제한다**(트리 parity + 바이트 동일; 발산하면 pytest 가 실패한다. 다만 그 실패가 머지를 막지는 못한다. 근거는 `CONTRIBUTING.md` §5 다).

### PLAN71 native 원장 읽기 전용 HTTP 검사

`pnpm run e2e:native-read-model` / `playwright.native-read-model.config.ts`는 기존 소유 합성 Case를 지정해 실제 API/RLS·DB→BFF→375px Chromium→재방문을 잇습니다. 인증/onboarding bootstrap은 대역이고 서버는 지정 Case의 GET만 허용합니다. 실제 membership 조회의 행 잠금 때문에 DB read-only transaction과는 양립하지 않습니다. worker·모델·시드·업무 쓰기는 없습니다. 자세한 실행 조건·L45 정리 뒤 재실행 조건은 `e2e/SSOT.md`의 같은 절을 따릅니다. 2026-10-19 인증 1개·고객 1개, 26.7초 통과이며 `tmp/native-read-model-browser-v2.log`와 `output/playwright/native-read-model/`를 보존했습니다.

2026-10-19 native 수신거부 보완 후 e2e:r4-scope --grep '알림 근거'는 인증 1개·고객 4개가 35.2초에 통과했습니다. 실제 합성 PG의 공개 DTO를 로컬 API 대역으로 읽으며 질문 유지·재방문·375px와 수신 설정 보류를 확인했습니다. tmp/native-opt-out-browser-v1.log와 output/playwright/r4-scope/를 따릅니다. 실제 모델·worker·공급자 인수는 별도입니다.
