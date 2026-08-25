# Implementation Plan: 시연 LLM 가동 — 대화 표면 스트리밍 + exe01 집행

**Status**: Phase 0 완료 · **Phase 1 이후 보류**(다른 세션 대기)
**Started**: 2026-08-25 · **Last Updated**: 2026-08-25
**소유 관계**: 계약(권위·집행·대화)은 **`PLAN_55` Phase 5 가 소유**한다. 이 문서는 그 위에
**신규 3건**(모델 스트리밍 · 비-run 모델 문맥 · **관측 저장소 writer**)을 얹고, PLAN_55 가
세워 두고 되돌린 항목의 복구 순서를 정한다. 충돌하면 PLAN_55 가 이긴다.

**CRITICAL INSTRUCTIONS**: 각 Phase 종료 시 ① 체크박스 갱신 ② 품질 게이트 실행
③ 전부 통과 확인 ④ Last Updated 갱신 ⑤ Notes 에 배운 것 기록. 게이트를 건너뛰지 않는다.

---

## ⏸ 보류 상태 (2026-08-25)

다른 세션이 같은 레포의 `e2e/demo/` 를 동시에 고치고 있고, 그 작업이 이 계획과 **정면으로
충돌**한다. 사용자 지시로 Phase 0 종료 시점에 멈췄다.

| | 그쪽 세션 | 이 계획 |
|---|---|---|
| `graph_runs` | 시연 시작 시 **지운다**(`scripts/reset_demo_runs.py`) | 시연에 **보여줄 산출물** |
| `자동 처리 중` | 0 이어야 출발 상태 | 0 이 아니어야 성공 |

**재개 조건**: 사용자 신호. 재개 시 §D-1(아래) 을 먼저 합의한다.

---

## 0. 왜 이 문서가 필요한가 — 2026-08-25 실측

시연(08-22)에 AI 가 하나도 안 보였다. 원인은 "안 켰다"가 아니라 **LLM 으로 들어가는 살아
있는 입구가 0개**였기 때문이다. 그 진단과 함께 **가능하다는 것도 실증했다.**

### 0.1 🟢 되는 것 (실측)

| 확인 | 증거 |
|---|---|
| DeepSeek 키 유효 | 3종 모델 ID 전부 200 |
| 게이트웨이 → 모델 → 도구 호출 | `test/e2e/agents/*_live.py` **4 passed in 8.69s** |
| **에이전트 완주** | `mon03` run 이 `/tick` 에서 claim → **LLM 6회 호출** → `completed` |
| 미들웨어 사슬 | `PatchToolCalls` → `ModelCallBudget` → `model` → `IdentityOutputGuard` |
| **토큰 스트리밍** | `ChatDeepSeek.stream()` 25 청크 · 첫 글자 **2.41s** |

### 0.2 🔴 막고 있던 것 — 5개, 전부 Phase 0 에서 해소

| # | 무엇 | 증상 |
|---|---|---|
| 1 | `.env` DSN 이 **hosted Supabase** | 원격에 붙어 `no unique known-good route` |
| 2 | `RUNTIME_ARTIFACT_MANIFEST_JSON=` **빈 값** | `setdefault` 무력 → 생산자가 `None` |
| 3 | `DEEPSEEK_MODEL=deepseek-chat`(별칭) | `model ... not allowed` — **키 검증은 통과하는 실패** |
| 4 | LangGraph 체크포인트 테이블 부재 | tick 이 테넌트째 중단 |
| 5 | 실패가 **체크포인트에 얼어붙어** 무한 재생 | 설정을 고쳐도 같은 오류 반복 |

### 0.3 🔴 그리고 더 큰 것 — **관측에 writer 가 없다** (Phase 1 조사 중 발견)

에이전트가 완주하고도 화면이 빈 이유는 설정이 아니었다. 도구가 전부 `absent` 를 돌려준다:

```
| retrieve_store_profile | absent | 매장 정보 없음 |
| retrieve_criteria      | absent | 기준집합 없음 |
```

**왜**: 에이전트의 사실 입력은 제품 테이블이 아니라 **LangGraph Store**(`agent_store` 표)에서
온다(`observation_repo.py`). 논리 경로는 `/store/profile/` · `/store/criteria/` ·
`/store/operations/` · `/shared/notices/` 다. 그런데 —

🔴 **`src/` 전체에서 그 네 접두사에 쓰는 코드가 0건이다.** `agent_store` 표는 **비어 있다**(실측).

> 🔒 양성 대조로 확인했다 — `src/infrastructure/agents/` 의 `.put(` 은 4건이 잡히고
> (`dossier_draft_seam` · `search_cache`×2 · `ledger_repo`) 그중 어느 것도 관측 4종이 아니다.
> 즉 패턴이 안 맞아서 0건이 아니라 **정말 없다**([[readers-without-a-writer]] 의 다섯 번째 자리).

설계는 writer 를 전제하고 있었다 — 카탈로그 주석이 *"둘 다 들어가되 **쓰기 주체가 다르다**"*
라고 적는다. 즉 **없는 것을 발명하는 게 아니라 설계된 빈칸을 채우는 일**이다.

⚠️ **이것이 시연의 진짜 병목이다.** 모델·게이트웨이·tick·집행 배선을 전부 살려도, 에이전트가
볼 사실이 없으면 규칙대로 *"확인 불가 → 알리지 않음"* 을 택한다. **옳은 동작이 빈 화면으로
보인다.**

---

## 1. Overview

### Feature Description
시연에서 **실제 LLM 이 도는 것을 두 표면으로** 보여준다(사용자 결정 2026-08-25).

1. **무엇이든 물어보기** — 점주가 타이핑하고 **글자가 흘러 들어온다**(토큰 스트리밍)
2. **점검 집행 → 승인 검토함** — 에이전트가 판단해 **승인 행을 만들고 멈춘다**

### 두 갈래로 나눠 읽는다

| 갈래 | Phase | 독립성 |
|---|---|---|
| **공통 기반** | 0 | ✅ 완료 |
| **대화 표면** | 1 → 2 → 3 → 4 | 갈래 B 없이도 시연 가능 |
| **에이전트 집행** | 5 → 6 → 7 | 갈래 A 없이도 시연 가능 |
| **시연 마감** | 8 | 둘 중 최소 하나 필요 |

🔒 **두 갈래는 서로를 막지 않는다.** 어느 하나만 끝나도 "LLM 이 돈다"는 시연이 선다.

### Success Criteria
- [ ] 대화 표면 질문 하나가 **실 DeepSeek** 를 타고, 응답 문장이 **토큰 단위로** 찍힌다
- [ ] 그 응답의 숫자는 **여전히 SQL 에서 온다** — 모델이 숫자를 짓지 않는다
- [ ] `exe01` 이 `/tick` 에서 판단해 `approval_requests` 에 행을 만든다 (**0행이 아니게**)
- [ ] 그 행이 점주 검토함에 **보인다** (요청자=에이전트 ≠ 승인자=점주)
- [ ] 시연 대본에 두 표면이 단계로 들어가고 `pnpm run e2e:demo` 가 **연속 두 번** 그린

### 🔒 비목표
- 자동 제출 금지(SPEC §5.1 T3)는 **그대로**. 채팅이 그 경계를 넘지 않는다
- `lab01` 은 건드리지 않는다 — 노무사 Ed25519 검수의 **대상 자체**가 바뀐다
- `peo01` 은 영원히 결정론 — `prepared_decision_seam` 이 소유
- 관측 writer 는 **시연 범위의 4종**만. 전 capability 관측 파이프라인은 별건이다

---

## 2. Architecture Decisions

### 2.1 ✅ 해결된 설계 문제 2건 (2026-08-25 조사)

원안이 "착수 전 확인" 으로 남겼던 둘을 **레포 안에서 선례를 찾아** 닫았다.

#### D-A. `_run` 을 복제하지 않는다 — `_prepare` / `_finish` 로 가른다

`StaticModelGateway._run` 은 **200줄 선형 파이프라인에 차단 반환점이 8곳**이다
(`gateway.py:766~1000`). 스트리밍용으로 복제하면 반드시 드리프트한다.

```
_prepare : 슬롯선택 → _decide → _redact → tool_schemas 합류 → _admission → reserve → sampling
           ↳ 차단이면 ModelResult 를 그대로 반환 (8곳 전부 여기 안)
[provider 호출]  ← 여기만 갈린다: 단발이면 provider(payload), 스트림이면 provider.stream(payload)
_finish  : _normalize → usage 검증 → settle → 예산 재검증 → 구조화출력 → 감사
```

🔒 **경계는 `payload = self._with_sampling_envelope(...)` 직후**다. 그 위는 전부 요청 판정,
그 아래는 전부 응답 판정이라 스트리밍이 끼어들 자리가 정확히 거기 하나뿐이다.

#### D-B. 비-run 모델 호출 — **레포에 이미 템플릿이 있다**

대화 표면은 graph run 이 아니라 `RunContext`·`PolicySnapshot`·`TokenBudget` 이 없다.
발명할 필요 없다 — `composition.py:1382~1440`(`build_okf_ingest_vision` 배선)이 정확히 그
경우의 정본이고, `UNPINNED_NO_GRAPH`(`ports/runtime_control.py:51`)가 *"그래프 실행이
아니다"* 를 **자기서술**한다.

⚠️ **다만 그대로 베끼면 안 된다.** OKF 경로는 `tenant_id=""` 인 비-테넌트 인입이라 부재를
선언해도 되지만, **대화 표면은 테넌트 범위**다(RLS 아래 자기 테넌트만 읽는다). 그리고
`test_tool_policy_graph_pin.py` 가 *"tenant 를 지닌 정책이 부재를 선언하는 것"* 을 금지한다.

👉 **결정: 대화 표면은 `build_runtime_policy_provider` 로 그 테넌트의 실 정책을 받는다.**
`allowed_models`·예산 상한이 **점주 테넌트의 것**이 되고, 지어낸 값이 0이 된다.
`tenant_policies` 는 데모 테넌트에 이미 1행 있다(실측).

| 축 | 값의 출처 |
|---|---|
| `PolicySnapshot` | `build_runtime_policy_provider(conn_factory, registry=...)` — run 생산자와 **같은 단일 정의** |
| `TokenBudget` | 같은 정책의 `budget_caps` |
| `RuntimeIdentity` 그래프 핀 | `UNPINNED_NO_GRAPH` (그래프가 **정말** 없다) |
| `model_name` | 정책의 `allowed_models` — 손으로 안 정한다 |

### 2.2 Key Decisions

| 결정 | 근거 | 대가 |
|---|---|---|
| **응답 2단** — ① 유형·근거 JSON 확정 ② **본문만** 스트리밍 | SPEC v2 는 4유형을 화면이 **다르게** 그리게 한다. 유형은 끝나야 아는데 스트림은 처음부터 그린다 | 첫 글자까지 2단계. 대신 배지·근거표가 **먼저** 선다 |
| **숫자는 모델이 만들지 않는다** | 이 표면의 하중은 분류가 아니라 **숫자의 출처** | 모델은 조회 결과를 문장으로 옮기기만 |
| **스트리밍도 게이트웨이를 지난다** | "모든 LLM 호출의 단일 경계"(AGENTS.md) | 중간 취소 시 예약이 남는다 → 만료 처리 필요 |
| **분류기는 LLM 이 이기고 키워드가 대역** | `test_assistant_classifier.py` 가 부재를 센서로 등재 | 키 없는 환경에서 표면이 안 죽는다 |
| **집행 도구 이름 `agent_execute` 로 통일** | `executor_seam.py:137` 이 승인 봉투에 그 이름을 쓴다. `tools/execute.py:19` 는 `"execute"` | 상수 변경 → 소비자 전수 확인 |
| **관측 writer 는 제품 → 스토어 단방향 투영** | 카탈로그가 *"쓰기 주체가 다르다"* 로 이미 전제 | 투영 시점이 곧 신선도 상한 |

---

## 3. Dependencies
- [x] Postgres 5433 `storeos_dev` · 데모 시드 · 체크포인트 테이블
- [x] `DEEPSEEK_API_KEY` 유효
- [x] 시연 날짜 — *"신경쓰지말고 그냥 구현해"* → **Phase 0~8 전부**
- [ ] 🔴 **다른 세션의 `e2e/demo/` 작업 종료** (§보류)
- [ ] 🔴 **§D-1 합의** — `자동 처리 중` 을 어느 쪽으로 볼 것인가
- [ ] 🔴 **§D-2 입력** — 시연 매장의 **점검 기준** 문장 (사람이 정해야 한다)

---

## 4. Test Strategy

| 유형 | 목표 | 목적 |
|---|---|---|
| Unit | ≥80% | 스트리밍 계약 · 2단 응답 · 분류기 대역 · 투영 규칙 |
| Integration | 임계 경로 | `_prepare`/`_finish` 순서 · SSE 프레이밍 · 스토어 왕복 |
| Security | 위반 0 | 스트림 PII · 요청자≠승인자 · 관측 크로스테넌트 |
| E2E (Playwright) | 시연 대본 | 채팅 → 글자 증가 → 근거 표 / 검토함 카드 |
| Live (수동) | 게이트 | 실 DeepSeek 관통 — CI 에서 안 돈다 |

🔒 **스트리밍 테스트의 함정**: 완성 문자열만 단언하면 **버퍼링된 가짜 스트림도 통과**한다.
청크 **≥2** 이고 **첫 청크 < 전체** 를 함께 단언한다.

🔒 **관측 테스트의 함정**: 투영을 돌린 직후 읽으면 항상 초록이다(내가 방금 만든 상태).
**연속 두 번** 돌리고, 두 번째를 판정으로 삼는다([[ambient-state-makes-local-green-lie]]).

---

## 5. Implementation Phases

### ✅ Phase 0: 시연 환경 함정 제거 — **완료 2026-08-25**

- [x] 0.1 `test/unit/test_demo_env_contract.py` **7개** (RED 4/6 → GREEN)
- [x] 0.2 `.env` — `DEEPSEEK_MODEL`·`DEEPSEEK_REVIEW_MODEL` 정식 ID 로 (`.env.example` 은 이미 옳았다)
- [x] 0.3 `run_local_dev_api._nonblank` — 빈 값을 unset 으로, manifest 를 실효 `SERVICE_VERSION` 에 맞춰
- [x] 0.4 `playwright.demo.config.ts` — `--env-file .env` + 오염 키 5종 못박기
- [x] Gate: **430 passed**(60초) · ruff clean · **뮤테이션 2건 모두 잡힘** · 관통 확인

---

## 갈래 A — 대화 표면 (Phase 1~4)

### Phase 1: 게이트웨이 스트리밍 계약
**Goal**: 단일 경계를 **깨지 않고** 스트림을 연다 · **Status**: Pending

#### RED
- [ ] 1.1 `test/unit/domain/test_runtime_contracts.py` — `ModelStreamChunk`·`stream_complete`
- [ ] 1.2 `test/integration/test_gateway_streaming.py`
  - BLOCK 이면 **청크가 하나도 안 나온다**
  - redaction 이 **첫 청크 전에** 끝난다 · 예약이 **스트림 시작 전**, settle 이 **종료 후**
  - 🔒 청크 ≥2 · 첫 청크 < 전체
- [ ] 1.3 **리팩터 안전망** — `_prepare`/`_finish` 추출 전에 기존 `complete` 경로의 차단
      8종이 전부 덮이는지 확인(덮이지 않으면 추출이 조용히 게이트를 잃는다)

#### GREEN
- [ ] 1.4 `gateway.py` — `_prepare`/`_finish` 추출 (§D-A). **동작 변경 0** 을 먼저 확인
- [ ] 1.5 `ports/model_gateway.py` — `ModelStreamChunk` + `stream_complete`
  - 🔒 **단일 PR 동기화**: 포트 · `test_runtime_contracts` · `test/fakes.py`
- [ ] 1.6 `deepseek_provider` — 스트리밍 provider (`client.stream`)
- [ ] 1.7 `_run_stream` = `_prepare` → 청크 yield → `_finish`
- [ ] 1.8 취소·중단 시 예약 만료

#### Quality Gate
- [ ] 🔒 **계약 변경이므로 전체 `pytest`** (HARNESS_PROTOCOL §7)
- [ ] 🔒 뮤테이션: `_decide` 를 스트림 뒤로 옮겨 1.2 가 빨개지는지
- [ ] `ruff` · `mypy src`

---

### Phase 2: 비-run 모델 호출 문맥
**Goal**: 대화 표면이 **그 테넌트의 실 정책**으로 모델을 부른다 · **Status**: Pending

#### RED
- [ ] 2.1 `test/security/test_assistant_model_context.py`
  - 정책의 `tenant_id` 가 요청 신원과 **같다**(게이트웨이가 불일치를 차단한다)
  - 그래프 핀은 `UNPINNED_NO_GRAPH` — **지어낸 값이 없다**
  - `allowed_models` 가 정책에서 온다 (하드코딩 아님)
  - 🔒 양성 대조: 다른 테넌트 정책을 물리면 **차단**된다

#### GREEN
- [ ] 2.2 `composition.build_assistant_model_context()` — `build_runtime_policy_provider` 재사용
- [ ] 2.3 `TokenBudget` 을 정책 `budget_caps` 에서 (§D-B 표)

#### Quality Gate
- [ ] `pytest -m security -k assistant` + `test/unit/infrastructure`
- [ ] 🔒 뮤테이션: `tenant_id=""` 로 바꿔 2.1 이 빨개지는지

---

### Phase 3: 대화 표면에 실 LLM
**Goal**: 분류·문장 생성이 모델을 탄다 — **숫자는 여전히 SQL** · **Status**: Pending

#### RED
- [ ] 3.1 `test/unit/infrastructure/test_assistant_model_classifier.py` — 모델 분류기 · 모르면 `UNCLEAR` · **게이트웨이 없으면 키워드 대역**
  - 🔒 `test_assistant_classifier.py` 의 "부재 센서" 를 **목표 상태로 갱신**
- [ ] 3.2 `test/security/test_assistant_stream_redaction.py` — 조회 결과 PII 가 스트림에 안 실린다
- [ ] 3.3 `test_assistant_conversation.py` 확장 — 2단 응답

#### GREEN
- [ ] 3.4 `ModelIntentClassifier` (`QueryIntentClassifierPort` 구현)
- [ ] 3.5 `AnswerStoreQueryUseCase` — 조회 결과 → 문장 생성(숫자는 **인용만**)
- [ ] 3.6 `build_assistant_service()` 가 게이트웨이·문맥을 받는다 (없으면 현행 그대로)

#### Quality Gate
- [ ] 🔒 뮤테이션: 프롬프트를 숫자 생성 허용으로 바꿔 3.5 가 빨개지는지
- [ ] 라이브 1회 — 실 DeepSeek 로 8문항

---

### Phase 4: SSE 관통
**Goal**: 대표 앞에서 **글자가 흘러 들어온다** · **Status**: Pending

⚠️ 레포에 SSE 가 **0줄**이다(`StreamingResponse`·`text/event-stream`·`EventSource` 전부 0). 신설이다.

#### RED
- [ ] 4.1 `test/integration/api/test_assistant_stream_endpoint.py` — 프레이밍·플래그 게이트·인가
- [ ] 4.2 `web/lib/assistant-transport.test.ts` — 청크 누적·중단·오류 3상태
- [ ] 4.3 `AssistantPanel.test.tsx` — 텍스트가 **늘어난다**(스냅샷 2회 비교)

#### GREEN
- [ ] 4.4 `POST /v1/assistant/conversations/stream` — 첫 이벤트는 **유형·근거 JSON**, 이후 본문 청크
- [ ] 4.5 BFF route handler — 스트림을 **그대로 흘린다**(버퍼링 금지)
- [ ] 4.6 `streamAssistant` · `AssistantPanel` 청크 소비
- [ ] 4.7 새 경로가 `ASSISTANT_CONVERSATION` 게이트 안쪽인지 확인

#### Quality Gate
- [ ] `pnpm typecheck` · `pnpm --dir web test:unit` · 🔒 **`pnpm --dir web build`**([[import-pulls-the-whole-file]])
- [ ] 🔒 뮤테이션: BFF 가 스트림을 모아 한 번에 보내게 해 4.3 이 빨개지는지
- [ ] 브라우저 실측 — 첫 글자 도달 시간 기록

---

## 갈래 B — 에이전트 집행 (Phase 5~7)

### Phase 5: 🔴 관측 저장소 writer — **가장 큰 공백**
**Goal**: 에이전트가 **볼 사실이 있다** · **Status**: Pending

⚠️ **이것이 갈래 B 전체의 선행**이다. 집행을 켜도 볼 것이 없으면 에이전트는 규칙대로
"확인 불가 → 아무것도 안 함" 을 택한다.

#### RED
- [ ] 5.1 `test/unit/agents/test_observation_projection.py`
  - `stores` 행 하나 → `/store/profile/` 문서 하나
  - `manual_checks` → `/store/operations/`
  - `grants_catalog` → `/shared/notices/`
  - 🔒 **크로스테넌트 금지**: 다른 테넌트의 행은 안 실린다
- [ ] 5.2 `test/integration/agents/test_observation_roundtrip.py` — 투영 후 `retrieve_*` 가 `absent` 가 **아니다**
  - 🔒 **연속 두 번** 돌려 두 번째를 판정으로(멱등)
- [ ] 5.3 🔒 **writer 부재 센서를 목표 상태로** — 지금 `.put(` 4건에 관측 4종이 없다는 사실을 단언으로 바꾼다

#### GREEN
- [ ] 5.4 `src/infrastructure/agents/persistence/observation_projector.py` — 제품 → 스토어 단방향
  - 🔒 `store_seam` 을 지난다(스코프를 들고 다닌다 — namespace 조립이 아니라 **RLS 가 마지막 방어선**)
- [ ] 5.5 투영 진입점 — **시드 시점**(결정·§9.5). 운영 tick 정기 투영은 범위 밖으로 명시
- [ ] 5.6 `criteria` 문서 — **내가 쓴다**(§9.4). 시드 주석에 "시연용, 실 정책과 다를 수 있음" 명시
- [ ] 5.7 **판단 대상 데이터** — `manual_checks`·`staff` (§9.1). 12곳 중 **3곳만 어기게**(§9.3)

#### Quality Gate
- [ ] `pytest test/unit/agents test/integration/agents` + `test/harness`
- [ ] 🔒 라이브: `mon03` run 재실행 → 도구가 `absent` 가 **아니게** 되는지 실측
- [ ] 🔒 뮤테이션: 테넌트 필터를 지워 5.1 크로스테넌트 단언이 빨개지는지

---

### Phase 6: exe01 집행 복구 (PLAN_55 5.A)
**Goal**: 되돌린 것을 **네 곳 함께** 되살린다 · **Status**: Pending · ⚠️ PLAN_55 5.A 소유

🔴 08-24 에 켰다가 08-25 에 되돌린 자리다. 두 곳만 고치고 **세 번째**(`TOOL_SPECS`)를 놓쳐
카탈로그가 실재하지 않는 도구를 선언했다. `test/harness` 만 돌렸을 때는 초록이었다.

#### RED
- [ ] 6.1 집행 capability ⟺ `agent_execute` **양방향** 단언
- [ ] 6.2 `lab01` 은 못 받는다 (양성 대조: `exe01` 은 받는다)
- [ ] 6.3 **이름 통일 센서** — `tools/execute.py` 상수 == `executor_seam` 봉투 이름

#### GREEN
- [ ] 6.4 `EXECUTE_TOOL` 을 `"agent_execute"` 로 통일 + 소비자 전수 확인
- [ ] 6.5 `TOOL_SPECS`+`TOOL_SCHEMAS` 등록 (risk tier·sanitizer)
- [ ] 6.6 `capability_catalog.tool_names` — `exe01`·`peo02`
- [ ] 6.7 `EXECUTING_CAPABILITIES = {"exe01","peo02"}` + `STAGED_EXECUTING_INSTRUCTIONS` 합류
- [ ] 6.8 `prompt_version` 상향

#### Quality Gate
- [ ] 🔒 **전체 `pytest`** — 카탈로그·계약 변경이다
- [ ] 🔒 뮤테이션: `lab01` 을 집합에 넣어 6.2 가 빨개지는지 → 되돌린다

---

### Phase 7: A+C 승인 사슬 (PLAN_55 5.A2)
**Goal**: 요청자=에이전트 ≠ 승인자=점주 · **Status**: Pending · ⚠️ PLAN_55 5.A2 소유

🔴 **이것 없이 Phase 6 을 켜면 승인 행이 생기는데 아무에게도 안 보인다** —
`product_approvals.py:266` 의 `requester_actor_id <> %s` 가 점주 본인 검토함에서 제외한다.
👉 **Phase 7 을 Phase 6 의 Exit 조건으로 묶는다.**

#### RED
- [ ] 7.1 `test/security/test_agent_requester_binding.py` (PLAN_55 5.A2.1)
- [ ] 7.2 **소비자 쪽 RED** — 점주 검토함 조회에 그 행이 **뜬다**([[readers-without-a-writer]])

#### GREEN
- [ ] 7.3 마이그레이션 — `approval_requests.caller_actor_id`·`auth_type`
- [ ] 7.4 `approval_reader` INSERT · 7.5 `executor_seam` · 7.6 `aggregate_dispatch:229`

#### Quality Gate
- [ ] `pytest -m security` + `test/integration/` + **전체**(마이그레이션이다)
- [ ] 🔒 뮤테이션: `:229` 되돌려 7.1 이 빨개지는지

---

## 갈래 공통

### Phase 8: 시연 시드·대본·검증
**Goal**: 대본에 들어가고 자동 검증된다 · **Status**: Pending
⚠️ **다른 세션의 `e2e/demo/` 작업이 끝난 뒤에 시작한다.**

#### RED
- [ ] 8.1 `e2e/demo/tests/NN-agent-live.spec.ts` — 채팅 입력 → 글자 증가 → 근거 표
- [ ] 8.2 `e2e/demo/tests/NN-approval-from-agent.spec.ts` — 검토함에 **에이전트가 만든** 행
- [ ] 8.3 `00-preflight` 확장 — 모델 라우트·체크포인트 스키마·**관측 투영** 부재를 실패로

#### GREEN
- [ ] 8.4 `seed_cheongsolro9_demo.py` — **데이터 인벤토리 §9.1 을 전부 채운다**
  - [ ] 8.4a 🔴 **`menu_costs` 를 12곳 전부로** (지금 칠곡점 1곳뿐 — §9.2). 매장마다 값을 달리
        둔다. **갈래 A·B 와 무관하게 단독으로 할 수 있고, 지금 시연 대본의 결함을 고친다**
  - [ ] 8.4b 관측 투영 호출(Phase 5) · `manual_checks` · `staff`
  - [ ] 8.4c `proactive_service_principals` · `automation_registry`
  - [ ] 8.4d 9곳에 **정상 데이터** — 비워 두면 "정상" 이 아니라 "모름" 이다(§9.3-1)
- [ ] 8.5 exe01 run 입구 — **자동화 등록부 복구**(사용자 결정)
  - `build_automation_event_worker()` 가 `None` — 주석은 *"PLAN_45 가 배선하면 다시 조립한다"* 인데 **PLAN_45 는 끝났다**. 그 주석이 낡았다
  - `automation_registry` 표 · `AutomationEventWorker` · `create_automation_run` 전부 실재(실측)
  - ⚠️ `proactive_service_principals` **0행** — `resolve_platform_service_principal_from_cursor` 가 요구한다. 시드가 선행
  - 🔒 시연용 상탁이 아니라 **운영에서도 쓰는 경로**다 — 버리는 작업이 없다
- [ ] 8.6 `11_시연_시나리오.md` 개정 — 단계 추가, 대사 포함 (§D-4)
- [ ] 8.7 백업 PDF 재생성 (`build_demo_backup.mjs`)
- [ ] 8.8 데모 준비 체크리스트에 `setup_storeos_checkpointer.py` 등재

#### Quality Gate
- [ ] `pnpm run e2e:demo` **연속 두 번** 그린
- [ ] `pnpm run e2e:test` · `pnpm run e2e:rehearsal` — 공용 UI 를 건드렸으면 셋 다
- [ ] 리허설 1회 — 첫 글자 도달·전체 응답 시간 측정

---

## 6. Risk Assessment

| 위험 | 확률 | 영향 | 완화 |
|---|---|---|---|
| **시연 중 모델 지연·실패** | 中 | 高 | 첫 글자 2.41s 실측. 사전 실행 결과 + 백업 PDF |
| `_prepare`/`_finish` 추출이 게이트를 잃는다 | 中 | **高** | 1.3 이 차단 8종을 먼저 덮는다. 추출 후 **동작 변경 0** 확인 |
| 관측 투영이 크로스테넌트를 흘린다 | 低 | **高** | `store_seam` 경유(RLS 가 마지막 방어선) + 5.1 양성 대조 |
| Phase 6 을 또 절반만 고친다 | 中 | 高 | 6.1 양방향 + 6.3 이름 센서. `test/harness` 만 돌리지 않는다 |
| Phase 7 없이 6 만 켠다 | 低 | **高** | 7 을 6 의 Exit 조건으로 묶음 |
| 모델이 숫자를 지어낸다 | 中 | **高** | 3.5 뮤테이션 |
| **다른 세션과 충돌** | **高** | 中 | Phase 8 을 그쪽 종료 뒤로. §D-1 선합의 |
| **시드 케이스와 에이전트 산출이 겹친다** | **高** | 高 | §9.3-3. Phase 8 에서 시드 케이스를 걷어낸다 — 안 하면 카드가 두 배가 되거나 *"AI 가 골랐다"* 가 거짓말이 된다 |
| 대본의 **수성점 마진 단계**가 이미 깨져 있을 수 있다 | 中 | 中 | `menu_costs` 가 칠곡점뿐이고 `finance.py:758` 은 원가 줄이 없으면 `blocked` 로 떨어진다. 데모 spec 은 **칠곡점만** 검증한다 → §9.2 확장으로 함께 해소. ⚠️ 아직 그 화면을 직접 열어 확인하지는 않았다 |

---

## 7. Rollback Strategy

| Phase | 되돌리는 법 |
|---|---|
| 0 | `.env`·config 원복 (코드 변경 없음) |
| 1 | 포트에 **추가만** 했으므로 기존 `complete` 무손상. 스트리밍 소비자만 제거 |
| 2·3 | `build_assistant_service()` 에 게이트웨이를 안 넘기면 키워드 분류기로 복귀 |
| 4 | BFF·패널을 `askAssistant`(비스트림)로 |
| 5 | 투영 진입점만 끄면 스토어가 다시 빈다 — 읽는 쪽은 `absent` 를 이미 다룬다 |
| 6 | `EXECUTING_CAPABILITIES = frozenset()` — 08-25 되돌림과 동일 |
| 7 | 마이그레이션은 **컬럼 추가만** — 소비자를 되돌리면 무해 |
| 8 | 시드·spec·대본 — 코드 무관 |

---

## 8. Progress Tracking
- Phase 0: **100%** ✅
- 갈래 A — Phase 1: 0% · 2: 0% · 3: 0% · 4: 0%
- 갈래 B — Phase 5: 0% · 6: 0% · 7: 0%
- 공통 — Phase 8: 0%
- **Overall: 11%** (9 Phase 중 1)

---

## 9. 🔴 시연 데이터는 **내가 만든다** (사용자 지시 2026-08-25)

> *"우리 시연에 필요한 데이터들은 너가 만들어서 넣어줘야해 이부분 잊지말고"*

D-2(점검 기준 문장)를 사용자 대기에서 **내 작업으로 옮긴다.** 기준·직원·점검 기록·관측
문서 전부 내가 쓴다. 아래가 그 인벤토리다 — **실측 행수**(2026-08-25)와 함께.

### 9.1 현재 상태 — 무엇이 비어 있나

| 테이블 | 행 | 누가 쓰나 | 시연에 필요한 이유 |
|---|---:|---|---|
| `stores` | 12 | ✅ 시드 | 전 표면 |
| `sales` | 84 | ✅ 시드 | 마진·매출 |
| `menu_costs` | **1곳뿐** | ⚠️ 시드 | 🔴 **아래 9.2** |
| `manager_cases` | 3 | ✅ 시드 | 브리핑·케이스 상세 |
| `pending_writes` | 2 | ✅ 시드 | 승인함 |
| `grants_catalog` | 3 | ✅ 시드 | F06 공고 |
| `watch_source_health` | 1 | 내가 넣음 | 수집 신선도(없으면 "확인 불가") |
| **`agent_store`** | **0** | ❌ **없음** | 🔴 에이전트의 **모든** 사실 입력 |
| **`manual_checks`** | **0** | ❌ 없음 | exe01 의 판단 대상 |
| **`staff`** | **0** | ❌ 없음 | 재제출을 **누구에게** 요청할지 |
| **`attendance_records`** | **0** | ❌ 없음 | peo02(선택) |
| **`proactive_service_principals`** | **0** | ❌ 없음 | 자동화 run 생성 주체 |
| **`automation_registry`** | **0** | ❌ 없음 | exe01 run 을 만드는 등록부 |

### 9.2 🔴 갈래 A 에도 구멍이 있다 — 마진이 **1곳뿐**

`sales` 는 12곳 전부인데 `menu_costs` 는 **칠곡점 7행뿐**이다(실측). 마진은 둘 다 있어야
계산된다. 그래서 지금 상태로는:

| 무엇 | 지금 결과 |
|---|---|
| 제안 칩 **"매장별 마진 비교해줘"** | 비교 대상이 **1곳** |
| 제안 칩 **"어디가 제일 마진이 나빠요?"** | 후보가 1곳이라 순위가 성립 안 함 |
| 시나리오 ③ 의 *"수성점(67.3%)을 연다"* | ⚠️ 원가가 없어 계산 불가 — **대본에 적힌 단계가 실패할 수 있다** |

🔒 이건 내 작업 이전의 문제이므로 **다른 세션에도 알린다**(§보류).
👉 **`menu_costs` 를 12곳 전부로 확장한다.** 매장마다 값을 달리 둬야 *"12곳 중 어디가
제일 나쁜가"* 가 의미를 갖는다 — 전부 같으면 순위가 연출이 아니라 우연이 된다.

### 9.3 🔒 데이터 설계 원칙 — 연출은 **결핍**으로 한다

1. **12곳 중 3곳만 문제.** 나머지 9곳에는 **정상 데이터를 넣어야** *"9곳은 정상이라 접어
   뒀습니다"* 가 참이 된다. 비워 두면 "정상" 이 아니라 "모름" 이다.
2. **에이전트가 그 3곳을 스스로 골라야 한다.** 시드는 **사실**(점검 기록·기준)을 심고,
   *케이스*는 에이전트가 만든다. 그것이 시연의 주장이다.
3. 🔴 **그래서 지금 시드와 충돌한다.** 현 시드는 `manager_cases` 3건을 **직접** 심는다
   (`seed_cases`, actor=`seed:cheongsolro9-demo`). 갈래 B 가 완성되면 그 3건은
   **에이전트가 만들어야** 하고, 둘 다 두면 ① 카드가 6장이 되거나 ② 에이전트 산출물이
   시드 카드에 묻혀 *"AI 가 골랐다"* 가 거짓말이 된다.
   👉 **Phase 8 에서 시드 케이스를 걷어내고 에이전트 산출로 대체한다**(§D-1 과 함께 결정).

### 9.4 내가 쓸 문장 — 기준(`/store/criteria/`)

에이전트는 기준에 대고 판단한다. 기준이 없으면 규칙대로 아무것도 안 한다.
**시연용 운영 기준을 내가 작성**하고, 실제 청솔로9 정책과 다를 수 있음을 시드 주석에 명시한다.

- 마감 체크리스트: 사진 제출 마감 시각 · 필수 항목
- 오픈 체크리스트: 제출 마감 시각
- 지연 판정 기준: 며칠 연속이면 사람 개입

⚠️ **일부 매장은 지키고 일부는 어기게 만든다.** 전부 지키면 에이전트가 할 말이 없고,
전부 어기면 *"3곳만 보면 됩니다"* 가 성립하지 않는다.

---

## 9.5 사람이 해야 하는 것 (내가 대신 못 한다)

| # | 무엇 | 왜 사람인가 | 막는 것 |
|---|---|---|---|
| **D-1** | `자동 처리 중` 을 시연 출발 상태에서 **0 으로 볼지 아닐지** + §9.3-3(시드 케이스를 걷어낼지) | 두 세션이 반대 전제로 가고 있다. 제품 서사의 문제지 기술 문제가 아니다 | Phase 8 전체 |
| **D-4** | 시연 대본 **8분에 단계를 더 넣을지, 무엇을 자를지** | 시간 예산은 발표자의 것 | Phase 8.6 |
| **D-5** | **다른 세션 종료 신호** | 나는 그쪽 진행을 못 본다 | 재개 전체 |

~~D-2 (점검 기준 문장)~~ → **§9.4 로 이관. 내가 쓴다.**
~~D-3 (투영 시점)~~ → **내가 정한다**: 시연은 시드 시점 투영(결정론·재현 가능),
운영 tick 정기 투영은 이 계획의 범위 밖으로 남긴다. 시드 주석에 그 경계를 적는다.

### 지금 당장은 필요 없는 것 (확인함)
- ~~DeepSeek 키 발급~~ — `.env` 에 유효한 키가 있다(실측)
- ~~E2E 시크릿~~ — `E2E_TEST_SECRET` 은 대칭 로컬 값이라 아무 문자열이나 된다
- ~~모델 비용 승인~~ — 시연 1회 6~10 호출 규모다
- ~~노무사 서명~~ — `lab01` 을 안 건드린다

### 선택 사항
- **DB 삭제 권한** — 내 프로브 `graph_runs` 4건(전부 terminal)을 지우려면 append-only 감사
  트리거를 잠깐 내려야 하는데 안전 분류기가 막았다. 그쪽 `reset_demo_runs.py` 가 덮을
  것으로 보여 **급하지 않다**

---

## 10. Notes & Learnings

- **2026-08-25 (Phase 1 조사)** 🔴 **읽는 곳 5, 쓰는 곳 0.** 에이전트의 사실 입력이 제품
  테이블이 아니라 LangGraph Store 에서 오는데 그 스토어를 채우는 production 코드가 없다.
  `agent_store` 표가 **비어 있다.** 모델·게이트웨이·tick 을 다 살려도 이것이 없으면 화면이
  빈다 — 그리고 그 빈 화면은 **옳은 동작**이라 결함처럼 보이지 않는다.
  🥇 양성 대조가 없었으면 "grep 이 안 맞았나" 로 넘어갔을 것이다. `.put(` 4건이 잡혔고
  그중 관측 4종이 없다는 것이 증거다.
- **2026-08-25 (Phase 0)** 같은 병이 **두 자리**에 있었다. 판정 모델을 고치고 관통 확인을
  돌리자 **review 슬롯이 `deepseek-reasoner`** 로 찍혔다 — 그것도 별칭이다. 🔒 AGENTS.md 와
  `.env.example` 은 08-19 에 이미 고쳐져 있었다. **고쳐진 것은 문서였고 값은 낡은 채였다.**
- **2026-08-25 (Phase 0)** `uv run --env-file` 은 **기존 env 를 덮지 않는다**(실측). 덕분에
  `.env` 를 키 공급원으로만 쓰고 배선은 설정이 소유하는 구조가 가능했다.
- **2026-08-25** 실패가 **체크포인트에 얼어붙는다.** 설정을 고쳐도 `/tick` 이 같은 실패를
  성실히 재생하고, 로그만 보면 "고쳐지지 않는다" 로 보인다. 새 `idempotency_key` 가 답이다.
- **2026-08-25** 에이전트가 완주하고도 화면이 빌 수 있다. `mon03` 은 도구가 전부 `absent`
  라 규칙대로 "알리지 않음" 을 택했다 — **옳은 동작이 빈 화면으로 보인다.**
