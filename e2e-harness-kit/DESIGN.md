# 코드베이스 무관 E2E 하네스 부트스트랩 킷 — 기획서

> **한 줄 정의.** 이 zip은 "완성된 하네스"가 아니라 "하네스를 생성하는 부트스트랩 엔진"이다. 임의의 코드베이스에 던져지면, 스스로 탐색(profile)하고 사람에게 불가역 입력만 받아내고(elicit) 템플릿을 구체화(materialize)하여 *그 코드베이스 전용 하네스*를 만든 뒤, Playwright E2E 테스트 작성 → CI 검증 → healer 자가수정으로 이어지는 자가개선 루프까지 배선한다.

---

## 1. 문제 재정의

### 1.1 왜 "하네스 zip"이 성립하지 않는가
하네스는 본질적으로 코드베이스 특정적이다. critical user flow, 인증 메커니즘, 외부 의존성 mock 경계, 테스트 컨벤션, base URL 전략 — 이 중 어느 것도 코드베이스를 모르고는 채울 수 없다. 발표의 핵심 전제도 동일하다: 에이전트는 코드베이스의 테스트 전략·도메인 지식·프로젝트 구조에 대한 맥락이 기본적으로 없으며, 사람이 직접 인코딩해 줘야 한다.

따라서 코드베이스 무관 zip을 "그대로 쓰는 하네스"로 설계하면 반드시 실패한다. 모든 코드베이스에 맞는 단일 하네스는 존재할 수 없기 때문이다.

### 1.2 해결 관점: zip은 specialization 과정을 운반한다
- **zip은 agnostic, 산출물은 specific.** zip 자체는 어떤 코드베이스에도 의존하지 않는다. 대신 코드베이스를 받아 *전용 하네스로 특수화하는 절차*를 담는다.
- **agnostic ≠ context-free.** 맥락이 필요 없다는 뜻이 아니라, 맥락을 *런타임에 획득*한다는 뜻이다. 자동으로 감지 가능한 것은 감지하고, 감지 불가능한 것은 사람에게 *강제로* 물어 인코딩한다. 발표가 말한 "사람이 인코딩해야 한다"를 회피하지 않고, 그 인코딩을 구조화·자동화한다.

### 1.3 두 축의 이식성
이 킷은 동시에 두 종류의 이식성을 만족해야 한다.

| 축 | 의미 | 처리 주체 |
|---|---|---|
| **Axis A — 코딩 에이전트 간** | Claude Code ↔ Codex 어느 쪽이 던지든 동작 | 어댑터(`/adapters`) + 단일 SSOT |
| **Axis B — 코드베이스 간** | Next.js / Vite SPA / Remix 등 무엇에 던지든 동작 | 부트스트랩 엔진(profile→elicit→materialize) |

---

## 2. 가변/불변 경계 (무엇을 담고, 무엇을 산출하는가)

설계의 본질은 "어디까지가 zip에 박제되고(불변), 어디부터가 런타임에 채워지는가(가변)"를 명확히 가르는 것이다.

### 2.1 불변 — zip에 그대로 들어가는 도구 무관 정적 자산
| 자산 | 역할 | 비고 |
|---|---|---|
| `playwright-cli` 스킬 | 스냅샷 기반(e1/e15 ref) 토큰 효율 브라우저 조작·trace 탐색 | 에이전트 무관(Claude/Codex/Copilot 공통 사용) |
| `trace-debug` 스킬 | trace.zip 열기 → 콘솔/네트워크/DOM 스냅샷 분석 | healer의 디버깅 기반 |
| `e2e-debug` 스킬 | CI 실패 PR/Actions 링크 → trace 다운로드 → 분석 일괄 | 원격 실패를 로컬 디버깅으로 연결 |
| `flaky-prevention` 규칙 | 조건 기반 대기, semantic selector, burn-in(repeat) 원칙 | 작성 단계에서 플래키 차단 |
| planner/generator/healer 정의(소스) | 3-에이전트 역할 정의(코드베이스 무관 본문) | 어댑터가 도구별 포맷으로 변환 |
| 템플릿 일습 | config / fixtures / CI / SSOT / AGENTS.md 의 placeholder 버전 | materialize 단계 입력 |
| 레시피 카탈로그 | auth·framework·mock 의 검증된 패턴 모음 | 감지 결과에 따라 선택 적용 |
| 부트스트랩 절차 | profile→elicit→materialize→seed→wire→handoff | 킷의 "두뇌" |

### 2.2 가변 — 부트스트랩이 런타임에 채우는 코드베이스 특정 값
| 값 | 획득 방식 |
|---|---|
| 프레임워크 / 패키지매니저 / 테스트러너 | **자동 감지** (profile) |
| route 인벤토리, 기존 테스트 컨벤션 | **자동 감지** |
| 인증 흔적(쿠키/토큰/세션 단서) | **자동 감지** → 레시피 후보 제시 |
| **critical user flow 목록** | **사람 입력**(불가역) |
| **인증 레시피 확정 + test account** | **사람 입력** |
| **외부 의존성 / mock 경계** | **사람 입력** |
| base URL / 환경변수 전략 | 감지 + 사람 확인 |

> 경계의 핵심 원칙: *자동 감지로 최대한 줄이고, 남는 불가역 결정만 사람에게 묻는다.* 이게 발표의 "사고는 위임, 이해는 위임 불가"(카파시)를 운영 가능한 형태로 옮긴 것이다.

---

## 3. 부트스트랩 파이프라인 — zip을 던졌을 때 일어나는 일

```
[zip 투입]
   │
 P0 Unzip & 진입        BOOTSTRAP.md 읽기 · 호스트 에이전트(Claude/Codex) 감지 · 기존 하네스 유무 확인
   │
 P1 Profile (자동)      framework/pkg/test-runner 감지 · route 인벤토리 · 기존 컨벤션 · 인증 흔적 스캔
   │
 P2 Elicit (사람)       critical flow · auth 레시피 · test account · mock 경계 · env  → e2e/SSOT.md 로 영속화
   │
 P3 Materialize         템플릿 → 구체 하네스 생성 (config/fixtures/SSOT/AGENTS.md+CLAUDE.md/MCP/CI)
   │
 P4 Seed                planner → generator 로 1~3개 critical flow 시드 테스트 작성 + 라이브 검증
   │
 P5 Wire                CI 차단 규칙 · trace 아티팩트 업로드 · healer + e2e-debug 배선
   │
 P6 Handoff             자가개선 루프 가동. 이후 작성/수정/개선은 루프 안에서 자율 진행
```

### 단계별 상세
- **P0 진입.** `BOOTSTRAP.md`가 단일 진입점. 호스트 에이전트를 감지해 이후 어댑터 분기를 결정한다. 기존 하네스가 있으면 *덮어쓰지 않고 업그레이드 모드*로 전환(§6 재실행 참조).
- **P1 Profile.** package.json / lock 파일 / config 파일로 프레임워크·패키지매니저·기존 테스트러너를 감지. 라우트 디렉토리 구조로 route 인벤토리 작성. 기존 spec이 있으면 컨벤션을 학습해 산출물에 반영. 인증 관련 코드 흔적(쿠키명, 토큰 핸들러, 미들웨어)을 스캔해 auth 레시피 후보를 좁힌다.
- **P2 Elicit.** *불가역 입력만* 받는다. 자동 감지로 못 채운 빈칸에 대해서만 질문. 답변은 `e2e/SSOT.md`에 영속화하여 (a) 재실행 시 재질문 방지, (b) 다른 코딩 에이전트와 공유. 이 문서가 발표의 "E2E 단일 출처 문서"에 해당한다.
- **P3 Materialize.** placeholder 템플릿에 P1/P2 결과를 주입해 대상 repo에 구체 하네스를 생성한다. 산출 파일은 §4.2 참조.
- **P4 Seed.** critical flow 중 1~3개로 첫 테스트를 생성하고 라이브 앱에서 검증. (planner는 실행 중인 인스턴스가 필요하므로, 부트스트랩이 dev 서버 기동 또는 base URL을 확인한다.)
- **P5 Wire.** CI에 E2E 실행·머지 차단·trace 아티팩트 업로드를 건다. healer가 CI 실패 링크에서 trace를 받아 고치는 경로(e2e-debug)를 연결한다.
- **P6 Handoff.** 이제 루프가 돈다. 가이드(SSOT/스킬) + 센서(테스트/린트/타입)로 에이전트가 스스로 작성·실패·수정을 반복한다.

---

## 4. 킷 내부 구조

### 4.1 zip 레이아웃
```
e2e-harness-kit/
├─ BOOTSTRAP.md                 # 단일 진입점(절차의 두뇌). "여기부터 읽어라"
├─ kit.manifest.json            # 킷 버전, 호환 Playwright 버전, 자산 목록
├─ bootstrap/
│  ├─ 00-profile.md             # 자동 감지 절차/휴리스틱
│  ├─ 01-elicit.md             # 불가역 입력 질문 세트 + SSOT 기록 규칙
│  ├─ 02-materialize.md         # 템플릿 주입 규칙
│  ├─ 03-seed.md               # 첫 테스트 시드 절차
│  └─ 04-wire.md               # CI/루프 배선 절차
├─ skills/                      # 도구 무관 스킬 (그대로 설치)
│  ├─ playwright-cli/SKILL.md
│  ├─ trace-debug/SKILL.md
│  ├─ e2e-debug/SKILL.md
│  └─ flaky-prevention/SKILL.md
├─ agents/                      # planner/generator/healer 소스 정의 (도구 무관 본문)
│  ├─ planner.md
│  ├─ generator.md
│  └─ healer.md
├─ templates/                   # placeholder 템플릿
│  ├─ playwright.config.ts.tpl
│  ├─ fixtures/{auth,seed-state,mocks}.ts.tpl
│  ├─ SSOT.md.tpl
│  ├─ AGENTS.md.tpl
│  └─ ci/e2e.yml.tpl
├─ recipes/                     # 감지 결과에 따라 선택 적용되는 검증된 패턴
│  ├─ auth/{ui-login,api-token,cookie-inject}.md
│  ├─ framework/{nextjs,vite-spa,remix}.md
│  └─ mock/{browser-route,server-env}.md
└─ adapters/                    # Axis A 변환 규칙
   ├─ claude/                   # .claude/agents, .mcp.json, CLAUDE.md symlink
   └─ codex/                    # AGENTS.md, config.toml MCP, .codex/prompts
```

### 4.2 산출물 (대상 repo에 생성되는 구체 하네스)
```
target-repo/
├─ AGENTS.md                    # SSOT(코드베이스 전반). Codex가 직접 읽음
├─ CLAUDE.md                    # → AGENTS.md 심볼릭 링크 (Claude Code 호환)
├─ e2e/
│  ├─ SSOT.md                   # E2E 운영 규칙 + elicit 답변 영속화
│  ├─ specs/*.md                # planner 산출 계획서
│  ├─ tests/*.spec.ts           # generator 산출 (결정론적 코어)
│  ├─ fixtures/{auth,seed-state,mocks}.ts
│  └─ helpers/
├─ playwright.config.ts
├─ .claude/agents/ + .mcp.json  # 호스트가 Claude일 때
├─ .codex/prompts/ (+ config.toml MCP 안내)  # 호스트가 Codex일 때
└─ .github/workflows/e2e.yml
```

---

## 5. 가장 어려운 이식성 문제 3개

코드베이스 무관 설계에서 깨지기 쉬운 지점은 사실상 이 셋이다. 각각 "메커니즘은 zip이, 값은 런타임이"로 가른다.

### 5.1 인증(Auth) — 가장 어려움
- **문제.** 코드베이스마다 인증이 전부 다르다(세션 쿠키, JWT, OAuth, 자체 토큰). zip은 이를 알 수 없다.
- **해결.** 공통 *타깃*을 `storageState`로 고정한다(어떤 방식이든 결국 storageState 픽스처로 수렴). zip은 3개 레시피를 번들: `ui-login`(UI로 로그인 후 상태 저장), `api-token`(API로 토큰 받아 주입), `cookie-inject`(쿠키 직접 주입). P1에서 흔적으로 후보를 좁히고 P2에서 사람이 확정 + test account 제공. 발표의 "getAuthState / code 90=만료 시 setup 재실행" 같은 규칙은 SSOT에 인코딩.

### 5.2 상태 시딩(State Seeding) — 테스트 독립성
- **문제.** 발표처럼 "갈래 시작점을 테스트용 API로 미리 세팅"하려면 그 API가 있어야 한다. 없는 코드베이스도 많다.
- **해결.** P2에서 "테스트용 상태 세팅 API 존재 여부"를 묻고 분기.
  - 있으면: 각 테스트가 갈래 시작점에서 출발하도록 API seeding (권장, 독립성·속도 확보).
  - 없으면: UI 주도 setup으로 fallback하되 *속도/독립성 저하를 SSOT에 경고로 명시*하고, "테스트 API 신설"을 개선 백로그로 기록.

### 5.3 외부 의존성 Mock 경계
- **문제.** 외부 의존성 종류와 호출 위치가 코드베이스마다 다르다.
- **해결.** 호출 위치별 메커니즘을 레시피로 고정: 브라우저 호출은 Playwright `route`로 응답, 서버(SSR/BFF) 호출은 E2E 전용 환경변수로 고정 응답 반환. 의존성 *목록*은 P2 elicit으로 받는다. 원칙은 "통제 가능한 것만 테스트".

---

## 6. 두 코딩 에이전트 어댑테이션 (Axis A)

부트스트랩이 호스트 에이전트를 감지해 어댑터를 적용한다. **SSOT(AGENTS.md, e2e/SSOT.md)는 한 벌만 유지**하고, 도구별로 다른 것은 진입 경로뿐이다.

| 항목 | Claude Code | Codex |
|---|---|---|
| 컨텍스트 파일 | `CLAUDE.md` (→ AGENTS.md 심링크) | `AGENTS.md` 직접 |
| 에이전트 정의 | `init-agents --loop=claude` 산출 `.claude/agents/` 재사용 | `agents/*.md`를 `.codex/prompts/`로 변환 |
| MCP 설정 | `.mcp.json` (Playwright MCP) | `~/.codex/config.toml` MCP 등록 |
| 실행 형태 | 대화형 + MCP 라이브 검증 | `codex exec --full-auto -i spec.md "..."` |
| planner 적합도 | 라이브 탐색 강함(MCP) | 라이브 탐색 약함 → 로컬+MCP 한정, 또는 spec만 공유 |

> 핵심: planner(라이브 탐색)는 Claude/MCP에 유리하고, generator("맡기고 PR 검토")는 Codex가 강하다. 부트스트랩은 둘 다 깔되, **입출력 계약(계획서.md → spec.ts → trace 기반 수정)을 고정**해 단계 분업이 가능하게 만든다.

### 재실행 / 진화 (idempotency)
- 킷은 버전을 가지며(`kit.manifest.json`), 기존 하네스를 감지하면 **업그레이드 모드**로 동작(덮어쓰기 금지, diff 제안).
- Playwright 갱신 시 에이전트 정의를 재생성해야 하므로 "refresh" 경로를 제공한다.
- 모델이 좋아지면 사람이 보강하던 자리가 줄지만 더 어려운 결정이 새로 생기므로, SSOT는 *살아있는 문서*로 계속 갱신된다(발표의 "하네스는 모양을 바꾸며 함께 자란다").

---

## 7. 수용 기준 (이 킷이 "됐다"의 정의)
서로 다른 최소 2종 샘플 레포(예: Next.js 앱 + Vite SPA)에 zip을 던졌을 때:
1. 사람 입력은 **불가역 항목(critical flow·auth·mock 경계·test account)으로만 한정**될 것.
2. 30분 내 첫 critical-flow 테스트가 **green**으로 통과할 것.
3. CI에서 동일 spec이 실행되고 실패 시 머지가 차단되며 trace가 아티팩트로 남을 것.
4. 의도적으로 깨뜨린 테스트를 **healer가 trace 기반으로 1회 자가수정**해 다시 통과시킬 것.
5. 같은 산출 하네스를 Claude Code와 Codex **양쪽에서 동일하게** 구동할 수 있을 것.

---

## 8. 빌드 배치 전 결정 필요 사항 (사용자 확인 요)
실제 zip을 만들기 전에 아래를 확정해야 범위가 고정된다.

1. **타깃 에이전트 범위** — 1차부터 Claude Code + Codex 동시 지원인가, Claude 먼저 후 Codex 어댑터 추가인가?
2. **번들 auth 레시피 우선순위** — ui-login / api-token / cookie-inject 중 무엇을 1차로?
3. **번들 프레임워크 우선순위** — Next.js는 필수로 보임. 그 외 Vite SPA / Remix / SvelteKit 중 어디까지?
4. **Elicit 방식** — 에이전트가 사람에게 대화형으로 질문 vs 사람이 `harness.config`(또는 SSOT 초안)를 먼저 채우는 선언형. (혼합도 가능)
5. **배포 형태** — 순수 zip인가, 장기적으로 `npx create-e2e-harness` 형태를 지향하는가?
6. **문서/스텝 언어** — SSOT·계획서·테스트 step명을 한글로(발표 사례) vs 영문으로?
7. **첫 검증 대상 레포** — 수용 기준 §7 데모에 쓸 샘플 레포를 직접 지정할지, 공개 데모 앱(예: TodoMVC류)으로 대체할지?

---

*다음 배치 = 위 결정 반영 후 실제 zip 빌드 (BOOTSTRAP.md, 스킬 4종, 에이전트 정의 3종, 템플릿·레시피·어댑터 일습).*
