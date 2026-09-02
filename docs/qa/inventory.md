# QA 인벤토리 — Store OS (내 가게 매니저)

작성 2026-08-24 · Phase 0 · 브랜치 `qa/agent-qa-round1`
근거: 레포 read-only 조사만. **서버·테스트·마이그레이션을 단 하나도 실행하지 않았다**(§0 안전 확인 미통과 — 아래 참조).

---

## 0. 안전 확인 결과 — ❌ **미통과. 실행 전 사람 판단이 필요하다**

`docs/qa/rules.md` §0 / PROMPT §2 의 항목별 판정이다.

| 항목 | 판정 | 근거 |
|---|---|---|
| baseURL 이 로컬인가 | ✅ | `playwright.config.ts` → `http://localhost:3000` |
| 백엔드 엔드포인트가 로컬인가 | ⚠️ 조건부 | `playwright.{live,demo}.config.ts` 는 `127.0.0.1:{8100,8200}` 로 **고정**. 그러나 루트 `.env` 는 hosted 를 가리킨다(아래) |
| **DB 가 로컬인가** | ❌ **아니다** | 루트 `.env` 의 `DATABASE_URL` → `aws-1-ap-northeast-1.pooler.supabase.com:5432` (**hosted Supabase**) |
| **벡터 DB 가 로컬인가** | ⚠️ 미설정 | `.env.example` 의 `KP_DATABASE_URL`·`KP_APP_DATABASE_URL` 이 빈 값. 실제 kp-db 대상 불명 |
| **LLM 키가 테스트 키인가** | ❌ **구분 없음** | `.env` 에 `DEEPSEEK_API_KEY`(len 105)·`OPENAI_API_KEY`(len 230)·`TAVILY_API_KEY`(len 126) 가 **단일 키로만** 존재. test/prod 구분 변수 없음 |
| 새 브랜치 | ✅ | `qa/agent-qa-round1` 생성. push 안 함 |

### 0.1 추가로 발견한 것 — 실행과 무관하게 위험한 상태

**① 루트 `.env` 는 hosted 운영 자원을 가리킨다.**

```
SUPABASE_URL       -> ipndzawhwnqiefdcdbhh.supabase.co
SUPABASE_JWKS_URL  -> mjevzgtrmamcwiksjvib.supabase.co   ← 서로 다른 프로젝트다
DATABASE_URL       -> aws-1-ap-northeast-1.pooler.supabase.com:5432
```

`SUPABASE_URL` 과 `SUPABASE_JWKS_URL` 의 **프로젝트 ref 가 다르다**. 둘 중 하나는 잘못됐거나,
의도된 분리라면 그 의도가 어디에도 적혀 있지 않다. QA 와 무관하게 확인이 필요하다.

**② 실 외부 연동 키가 전부 살아 있다.** 이 키들이 붙은 채로 에이전트 루프를 돌리면
**외부 정부·결제 API 에 실제 요청이 나간다**:
`DATA_GO_KR_API_KEY` · `BIZINFO_CRTFC_KEY` · `NTS_SERVICE_KEY` · `TOSSPLACE_ACCESS_TOKEN` · `CODEF_ACCESS_TOKEN`

**③ `.env.bak.20260815` 이 여전히 git 추적 대상이다.**

```
$ git ls-files | grep '^\.env'
.env.bak.20260815     ← 추적 중
.env.example
```

`.gitignore` 는 `.env.*` 를 포괄로 막고 있으나 **gitignore 는 이미 추적 중인 파일을 되돌리지 않는다.**
`AGENTS.md` 와 `docs/operations/HANDOFF_20260819_GCP배포.md` 가 이미 차단 항목으로 등재한 건이고,
센서(`test/security/test_no_secret_files_tracked.py`)도 있다. **QA 가 만든 문제가 아니라 기존 상태**이지만,
이 브랜치에서 무언가 커밋하기 전에 알고 있어야 한다.

### 0.2 그래도 로컬 경로는 **이미 존재한다**

이 레포에는 완전 로컬 하네스가 이미 두 벌 있다. QA 하네스는 이것을 본뜨면 된다.

| | DSN | 웹 | API |
|---|---|---|---|
| `playwright.live.config.ts` | `postgresql://…@127.0.0.1:5433/storeos_live` | 3100 | 8100 |
| `playwright.demo.config.ts` | `postgresql://…@127.0.0.1:5433/storeos_dev` | 3200 | 8200 |

둘 다 `reuseExistingServer: false` 이고 `STOREOS_API_URL` 을 자기 포트로 고정한다.
**즉 "로컬만 가리키는 실행"은 구조적으로 가능하다.** 막힌 것은 루트 `.env` 를 그대로 쓰는 경로뿐이다.

---

## 1. 프로젝트 설정값 (PROMPT §0 표를 레포 조사로 채운 것)

| 항목 | 값 | 출처 |
|---|---|---|
| 모노레포 구조 | `web/`(Next) · `src/`(FastAPI) · `e2e/`(Playwright) · `test/`(pytest) · `mobile/`(Expo, **동결**) | 레포 트리 |
| 프론트 실행 / baseURL | `pnpm dev` (= `pnpm --dir web dev`) / `http://localhost:3000` | `package.json`, `playwright.config.ts` |
| 백엔드 실행 / API base | `uv run python scripts/dev/run_local_dev_api.py` / `http://127.0.0.1:8080` (라이브 하네스는 8100) | `AGENTS.md` §D |
| 프론트 스택 | Next.js 16 App Router · React · TypeScript · vitest | `web/package.json` |
| 백엔드 스택 | FastAPI + LangGraph outer runtime · Python 3.13 · uv | `pyproject.toml`, `src/infrastructure/api/main.py` |
| API 스펙 | 파일 없음. **`web/lib/api/generated.ts`(커밋됨)** 가 OpenAPI 파생 정본. 재생성 `pnpm api:generate`, 검증 `pnpm api:check` | `scripts/tools/generate_openapi_types.py` |
| DB 접근 (테스트용) | 로컬 PG `127.0.0.1:5433` — app 롤 `app:app`, admin 롤 `postgres:postgres`. DB 는 `storeos`(pytest 공유) / `storeos_dev` / `storeos_live` | `playwright.{live,demo}.config.ts` |
| 벡터 DB / 인덱스 | 별도 kp-db (PG16 + **Apache AGE 1.5.0** + **pgvector 0.8.3**). `KP_DATABASE_URL`·`KP_APP_DATABASE_URL`. 어댑터 `src/infrastructure/okf/age_adapter.py` | `AGENTS.md`, `src/infrastructure/okf/` |
| LLM 프로바이더/모델 | **텍스트 = DeepSeek `deepseek-v4-flash`**(review 슬롯 `deepseek-v4-pro`) · **임베딩/비전 = OpenAI** | `src/infrastructure/model/deepseek_provider.py:33` |
| **LLM 호출 주체** | **백엔드 전용.** 브라우저는 프로바이더를 직접 부르지 않는다 | 아래 §4 |
| **L1 주입 지점** | ✅ **존재한다** — `DEEPSEEK_API_BASE` (텍스트) · `OPENAI_BASE_URL` (임베딩/비전) | 아래 §4.1 |
| 루브릭 판정자 모델 | **OpenAI 계열 권장** — 피시험(DeepSeek)과 다른 프로바이더. 키가 이미 있다 | §4 |
| 기존 테스트 | 프론트 E2E `e2e/tests`(17 spec) + `e2e/live`(9) + `e2e/demo`(8) · 웹 유닛 120 파일 · 백엔드 pytest **686 파일** | find |
| 테스트 계정 env | `E2E_USER_EMAIL` · `E2E_TEST_SECRET` · `E2E_SESSION_ENDPOINT` · `E2E_SEED_ENDPOINT` (전부 **로컬 대칭값**, 외부 발급 아님) | `AGENTS.md` §A |
| 시드 초기화 | `scripts/seed/seed_local_dev.py` · `scripts/e2e/reset_live_e2e.py` · `scripts/db/migrate_storeos.py` | `scripts/` |
| 절대 실행 금지 | **미기입 → 기본 금지 적용** + 이 레포 고유: 실 Supabase(hosted) 접속, data.go.kr·비즈인포·NTS·토스플레이스·CODEF 실호출, 카카오 알림톡 발송, OKF 운영 인덱스 파기 | §0.1 |
| 시간 예산 | **미기입 → 질문 필요** | — |
| agent-replay 예산 | **미기입 → 질문 필요** | — |
| 호출 수 상한 (L3+RECORD) | **미기입 → 질문 필요** | — |
| 비용 상한 (L3+RECORD) | **미기입 → 질문 필요** | — |
| 무인 진행 | 예 (단 §0·L3·RECORD·골든셋·라벨은 멈추고 질문) | PROMPT §0 |

---

## 2. 프론트 인벤토리

`web/app` 기준 **정적 page.tsx 47개** + 동적 `[surface]` 레지스트리.
라우트 파일 목록과 네비게이션 크롤링 대조는 **앱을 띄워야 가능하므로 미실시**(§0 차단).

### 2.1 점주(Owner) 표면

`/` · `/today` · `/login` · `/onboarding`(+`/intro` `/dday` `/stores/[storeId]`) · `/consent-terms` ·
`/invite/[token]` · `/notifications`(+`/approvals`) · `/cases/[caseId]` · `/support`

`/store` 계열: `/store` `/campaigns` `/grants` `/grants/[opportunityId]` `/grants/dossiers/[caseId]`
`/incidents` `/incidents/[incidentId]` `/inquiries` `/inquiries/[caseId]` `/inventory` `/margin` `/orders/[proposalId]`

`/ops` 계열: `/ops` `/attendance` `/checklist-status` `/schedule` `/sessions/[sessionId]` `/tasks`

`/settings` 계열: `/settings` `/account` `/billing` `/consents` `/members` `/notifications` `/policy` `/stores`

### 2.2 직원(Staff) 표면 — `/work`

`/work` `/account` `/attendance` `/incident` `/more` `/schedule` `/support`

⚠️ `AGENTS.md` 는 직원 웹 화면의 **설계 정본이 아직 없다**고 명시한다. 구현은 있으나 설계 근거가 없는 구간이다.

### 2.3 BFF 라우트

`web/app/**/route.ts` **81개**. 대부분 `proxyManagerGet`/`proxyUpstream` 으로 FastAPI 에 중계한다.

🔴 `AGENTS.md` §C 가 못박은 사실: **이 프록시 코드는 기존 어떤 스위트에서도 실행되지 않는다.**
E2E 는 `E2E_MOCK=1` 로 fixture 분기를 타고, 웹 유닛은 `fetch` 를 스텁한다.
→ QA 기획에서 **관통 경로가 최우선 공백**이다.

---

## 3. 백엔드 인벤토리

`web/lib/api/generated.ts` 기준 **경로 189개**. 라우터 모듈 30여 개(`src/infrastructure/api/`).

주요 군: `/v1/attendance/*`(11) · `/v1/customer-cases/*` · `/v1/control/*`(9) · `/v1/billing/*`(4) ·
`/v1/approvals` + `/v1/approvals/{id}/decision` · `/v1/actions` · `/v1/automations/*` · `/healthz` `/readyz` `/tick`

- **데이터 변경 엔드포인트**: `POST/PUT/PATCH/DELETE` 전수 분류는 Phase 1 에서 `generated.ts` 파싱으로 기계 생성한다(사람 열거 금지 — `grep-shaped-conclusions`).
- **인가**: `src/infrastructure/api/authz.py` + RLS(GUC tenant scope). 테넌트 격리는 DB 층이 최종 방어선.
- **`422` 가 `401` 보다 먼저 나오는 것은 이 앱 전체의 FastAPI 기본 동작**이다(`AGENTS.md` §C). 인가 결함으로 세지 않는다.

---

## 4. 에이전트 인벤토리

### 4.0 🔴 이 앱은 채팅 에이전트가 아니다 — 프롬프트의 전제와 어긋난다

| 프롬프트가 가정하는 것 | Store OS 의 실제 |
|---|---|
| 브라우저 채팅 UI | **없다** |
| SSE 스트리밍 응답 | **없다** |
| 사용자가 프롬프트를 보냄 | **없다.** 사용자는 *결과물*(브리핑·제안·승인함)만 본다 |
| 대화 세션 | 없음. 단위는 `graph_runs` |

**측정 근거** (양성 대조 포함 — 열거 도구가 죽어 있어서 0 이 나온 것이 아님을 확인했다):

```
web  : EventSource | text/event-stream | ReadableStream | streamText  →  0
src  : StreamingResponse | text/event-stream                          →  0
양성 : JSONResponse in src/infrastructure/api  → 11   fetch in web/lib → 11
```

`docs/plans/` 전수 검색에서도 사용자 대면 스트리밍/채팅 표면을 정의한 계획서가 **없다**
(유일한 `스트리밍` 언급은 `PLAN_27:1373` 의 내부 IO hang 감지 주석이다).

**실행 모델**: `POST /tick` ← Cloud Scheduler 주기 호출 → LangGraph outer runtime → 도너 ReAct 루프 →
제안/초안 생성 → **승인 outbox** → 점주가 웹에서 승인/거부.

⇒ **S축(스트리밍 UI)과 Z-S(스트리밍 엔드포인트 인증)는 검증할 제품 표면이 존재하지 않는다.**
둘 다 프롬프트 §5 의 "항상 P0" 목록에 있으므로 **내가 임의로 뺄 수 없다.** §7 질문 Q3 으로 올린다.

### 4.1 L1 주입 지점 — ✅ 존재한다 (좋은 소식)

백엔드가 프로바이더를 부르는 구조이므로 `page.route` 는 쓸 수 없다(프롬프트 §3 위반).
프로바이더 base URL 교체 경로를 확인했다:

| 경로 | 환경변수 | 근거 |
|---|---|---|
| 텍스트 (DeepSeek) | **`DEEPSEEK_API_BASE`** | `langchain_deepseek/chat_models.py:193` — `default_factory=from_env("DEEPSEEK_API_BASE", default=DEFAULT_API_BASE)` |
| 임베딩·비전 (OpenAI) | **`OPENAI_BASE_URL`** | `openai/_client.py:252` — `os.environ.get("OPENAI_BASE_URL")` |

🥇 **부수 효과 하나가 특히 유용하다.** `ChatDeepSeek.validate_environment` 는
`api_base == DEFAULT_API_BASE` **일 때만** API 키를 요구한다(`chat_models.py:230`).
즉 `DEEPSEEK_API_BASE` 를 로컬 스텁으로 돌리면 **실 키 없이** L1 을 돌릴 수 있다.
→ L1 은 키 유출·비용 위험이 구조적으로 0 이다.

⚠️ 단, 우리 코드가 이 값을 **명시적으로 넘기지 않는다**(`deepseek_provider.py:207` 의 `ChatDeepSeek(...)`
호출에 `base_url` 인자 없음). 라이브러리 기본값 동작에 의존하는 셈이라, 라이브러리 업그레이드가
조용히 이 경로를 끊을 수 있다. **센서로 고정할 대상**이다(`register-gaps-as-sensors`).

### 4.2 도구 카탈로그 — 18종

`src/domain/services/capability_catalog.py` 의 `tool_names` 합집합.

| 도구 | 부작용 | 비고 |
|---|---|---|
| `state_query` `okf_search` `okf_view` `mcp_search` `grant_api_fetch` | 읽기 | `grant_api_fetch` 는 **외부 정부 API 실호출** |
| `draft_grant_match` `propose_x` `propose_manual` `propose_schedule` `schedule_validate` `review_labor_calculation` `check_manual_submission` | 제안 생성 | propose-only. 실행 아님 |
| **`mcp_notify` `notify_attendance` `notify_in_app` `notify_send_staff`** | **발송** | 승인·outbox 경계 필요 |
| **`schedule_confirm`** | **상태 확정** | 승인 게이트 대상 |
| **`sandbox_execute`** | **원격 코드 실행** | approved-outbox remote sandbox |

capability 12종: `exe01` `exe02` `gro01` `gro03` `inc01` `int01` `int02` `lab01` `mon02` `mon03` `peo01` `peo02`

⚠️ **지시 매핑은 `mon03` 하나뿐이다**(`src/infrastructure/agents/instructions.py`). 나머지는 fail-closed.
⇒ L2/L3 로 실제 루프를 돌릴 수 있는 capability 는 현재 **`mon03` 뿐**이다.

### 4.3 승인 게이트 · 사용량

- 승인: `GET /v1/approvals` + `POST /v1/approvals/{approval_id}/decision`, `src/infrastructure/kernel/approval_reader.py`
- 도구 영수증 HMAC: `TOOL_RECEIPT_HMAC_KEY` (prod 필수, 32바이트 하한)
- 예산/사용량: `src/infrastructure/model/budget_ledger.py` (reservation → settlement), `GET /v1/control/quota-status`, 마이그레이션 `0023_tenant_daily_run_quota.sql`
- 트레이스: self-host Langfuse OTLP 단일 싱크

---

## 5. 기존 테스트 자산

| 스위트 | 규모 | 실행 | 실제 통과 여부 |
|---|---|---|---|
| 웹 E2E (fixture) | 17 spec / ~90 test | `pnpm run e2e:test` | **미확인**(§0 차단) |
| 웹 E2E (실 백엔드) | 9 spec | `pnpm run e2e:live` | **미확인** |
| 데모 E2E | 8 spec | `pnpm run e2e:demo` | **미확인** |
| 웹 유닛 | 120 파일 | `pnpm --dir web test:unit` | **미확인** |
| 백엔드 pytest | 686 파일 | `pytest` | **미확인** |

⚠️ 어느 것도 돌리지 않았다. 위 숫자는 **파일 열거**이지 통과 진술이 아니다.

### 5.1 이미 알려진 하네스 함정 (AGENTS.md 등재분 — QA 하네스 설계에 반영해야 한다)

1. `web/.env.local` 의 `STOREOS_API_URL` 이 있으면 fixture 가 꺼져 **65건이 제품 결함처럼 실패**한다.
2. `reuseExistingServer: !CI` 라 떠 있는 `pnpm dev` 를 채택하면 **72/89 실패**한다. 스위트 전 `netstat :3000` 확인 필수.
3. pytest 세션 2개 동시 실행 금지 — `pg_migrated` 의 `DROP SCHEMA public CASCADE` 가 서로를 지운다.
4. `-q` 를 명령줄에 더하면 `-qq` 가 되어 **`N passed` 카운트가 사라진다**(테스트 삭제를 못 알아챈다).
5. `pytest | tail` 은 **tail 의 종료코드**를 돌려준다. 파일로 받고 `PYTEST_EXIT=$?` 를 따로 찍는다.

---

## 6. 프롬프트 요구사항 대비 구조적 공백

| 프롬프트 요구 | Store OS 현실 | 처리 |
|---|---|---|
| L1 주입 지점 | ✅ `DEEPSEEK_API_BASE` / `OPENAI_BASE_URL` | 스텁 서버 구현 (Phase 3) |
| L2 카세트 | 프로바이더 응답 ID·usage 필요. DeepSeek 은 OpenAI 호환 응답이라 `id`·`usage` 존재 | 녹화 인터셉터 구현 (Phase 3) |
| L3 Live | 가능하나 **비용/호출 상한 미기입** | Q4 |
| S축 스트리밍 UI | **표면 없음** | Q3 |
| Z-S 스트리밍 인증 | **표면 없음** | Q3 |
| N축 RAG 인용 | OKF 있음. 단 사용자 대면 인용 UI 유무 미확인 | Phase 1 에서 확인 |
| 골든셋 후보 20~30건 | **지어내지 않는다.** 실제 로그·문의 출처 필요 | Q5 |
| 루브릭 판정자 사람 라벨 | **에이전트가 만들 수 없다** | Q5 |
| 클린 체크아웃 `npm ci` | 이 레포는 **pnpm + uv** 다. `npm ci` 는 성립하지 않는다 | 명령을 레포에 맞게 치환 |

---

## 7. 막힌 값 — 사람에게 묻는다 (한 번에 모아서)

§0 미통과 항목과 표의 빈칸이다. 상세와 선택지는 대화의 질문으로 올린다.

- **Q1** 로컬 전용 실행 환경을 어떻게 구성할까 (루트 `.env` 가 hosted 를 가리킨다)
- **Q2** LLM 키 — 테스트 전용 키를 줄 것인가, L1/L2 만으로 갈 것인가
- **Q3** S축·Z-S — 제품 표면이 없다. 제외할 것인가, `/tick` 경로로 재해석할 것인가
- **Q4** 시간·호출·비용 상한 4개 값
- **Q5** 골든셋 후보 출처와 루브릭 판정자 검증용 사람 라벨 세트

---

## 8. 다음 단계 (Q1~Q5 회신 후)

1. Phase 1 — 매트릭스 3종. 엔드포인트 축은 `generated.ts` 파싱으로 **기계 생성**한다.
2. Phase 2 — 기획서 + 루브릭 초안.
3. Phase 3 — 기반 정비: project 7종, L1 스텁 서버, L2 카세트 인터셉터, 로컬 전용 env 계약.
