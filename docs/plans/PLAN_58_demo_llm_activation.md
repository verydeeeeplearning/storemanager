# Implementation Plan: 시연 LLM 가동 — 대화 표면 LLM·스트리밍 + exe01 집행

**Status**: Phase 0 완료 · **재개 (2026-08-26)** — 선행 세션(PLAN_55·56·57) 종료 확인
**Started**: 2026-08-25 · **Last Updated**: 2026-08-26
**소유 관계**: 계약(권위·집행·대화)은 **`PLAN_55` Phase 5 가 소유**한다. 이 문서는 그 위에
**신규 3건**(모델 스트리밍 · 비-run 모델 문맥 · **관측 저장소 writer**)을 얹고, PLAN_55 가
세워 두고 되돌린 항목의 복구 순서를 정한다. 충돌하면 PLAN_55 가 이긴다.

**CRITICAL INSTRUCTIONS**: 각 Phase 종료 시 ① 체크박스 갱신 ② 품질 게이트 실행
③ 전부 통과 확인 ④ Last Updated 갱신 ⑤ Notes 에 배운 것 기록. 게이트를 건너뛰지 않는다.

---

## 🔄 재개 시 재측정 (2026-08-26) — 전제 넷이 바뀌었다

보류 중 선행 세션이 `ace30bc` 로 **304 파일 · +37,194 줄**을 착지시켰다(PLAN_55 UI/UX
재설계 + 대화 표면, PLAN_56 화면 정보밀도, PLAN_57 점검 현황 쓰는 쪽). 이 계획의 전제
넷이 바뀌었으므로 **읽기 전에 아래를 먼저 반영한다.**

### R-1 🔵 문서 번호가 충돌해 **PLAN_56 → PLAN_58 로 옮겼다**

`PLAN_00_index.md:119` 가 `PLAN_56` 을 **화면 정보밀도**(`PLAN_56_screen_depth.md`)로 이미
등재했다. 같은 번호를 둘이 쓰면 인덱스가 한쪽만 가리키고 나머지는 조용히 사라진다.
코드·문서의 기존 `PLAN_56` 인용 **19건은 전부 그쪽 것**이므로 건드리지 않았다.

### R-2 🔴 갈래 B 의 명시적 차단 사유가 **해소됐다**

`instructions.py:177` 이 집행 개시의 선행으로 적어 둔 문장:

> ⚠️ 그리고 **시킬 일이 없다**: `manual_checks` 0행 · `attendance_records` 0행 · `staff` 0행

PLAN_57 이 정확히 그 셋을 채웠다. 재측정(`storeos_dev`, 2026-08-26):

| 표 | 08-25 | 08-26 | 누가 |
|---|---:|---:|---|
| `manual_checks` | 0 | **5** | PLAN_57 Phase 6 (제품 경로) |
| `manual_check_judgments` | — | **5** | PLAN_57 Phase 2 (신설) |
| `staff` | 0 | **6** | PLAN_57 |
| `attendance_records` | 0 | **7** | PLAN_57 |
| `staff_tasks` | — | **5** | PLAN_57 Phase 5 (자동배정) |

🔒 **그 주석은 이제 사실이 아니다.** Phase 6 에서 함께 고친다 — 낡은 차단 사유를 남겨
두면 다음 사람이 그것을 읽고 또 멈춘다.

### R-3 🔵 갈래 A 가 `agent_store` 의존에서 **풀렸다** — Phase 5 는 갈래 B 전용이 됐다

선행 세션이 §0.3 과 **같은 공백을 독립적으로 발견**하고 다른 답을 냈다
(`ports/assistant.py` 머리말):

> 🔴 **기존 조회 툴 5종(`retrieve_*`)을 쓰지 않는다.** … **그것이 0행**이고 채우는
> production 코드가 없다. … 그래서 대화 표면은 **제품 read model 위의 자기 도구 세트**를 갖는다.

옳은 판단이다. 결과로 **갈래 A 는 Phase 5 를 기다리지 않는다** — 원래 계획의
"Phase 5 가 최대 병목" 은 갈래 B 에 대해서만 참이다.

### R-4 🔴 대화 표면이 **지어져 있다 — 그런데 LLM 이 한 줄도 안 돈다**

`AssistantPanel` · `assistant-transport` · `POST /v1/assistant/conversations` ·
`AnswerStoreQueryUseCase` 가 전부 착지했다. **그러나:**

| 자리 | 지금 | 필요한 것 |
|---|---|---|
| 분류기 | `KeywordIntentClassifier` — 문자열 매칭 | 모델 분류기 |
| 문장 | 유스케이스의 f-string 템플릿 | 모델 생성 |
| 조립 | `build_assistant_service()` 에 **게이트웨이 인자 없음** | `ModelGatewayPort` 주입 |
| 스트리밍 | `text/event-stream` **레포 전체 0건**(재측정) | SSE |

🥇 **선행 세션이 이 공백을 센서로 등재해 뒀다** — `test_assistant_classifier.py:105` 가
*"모델 분류기를 만들면 이 테스트가 빨개진다"* 로 갱신 절차까지 적어 놨다
([[register-gaps-as-sensors]]). Phase 3 의 RED 가 **이미 서 있다.**

### R-5 ❌ **틀린 진단이었다** — 그 자리를 파다 진짜 결함이 나왔다

**처음 적은 것**: *"`menu_costs` 가 12곳 중 2곳뿐이라 `MARGIN_RANKING` 이 **'매장 2곳 중'**
을 말한다."*

**틀린 이유**: 내 질의가 `LEFT JOIN menu_costs mc ON mc.store_id = s.id` 였는데, 시드는
원가를 **`store_id IS NULL` 테넌트 기본 한 벌**로 심는다(`seed:909` 가 그렇게 적어 두고
있었다). 조인이 그 7행을 통째로 떨어뜨렸다 — **질의의 모양이 결론을 만들었다**
([[grep-shaped-conclusions]]).

**어떻게 알았나**: 읽지 않고 **실제로 물어봤다**(살아 있는 API, 2026-08-26):

> 매장 **12곳** 중 수성점이 62.5% 로 가장 낮고, 가장 높은 해운대점(67.3%)과 4.8%p 차이입니다.

🥇 그 한 번의 호출이 진단을 뒤집었고, **동시에 진짜 결함을 보여줬다.**

### R-5b 🔴 진짜 결함 — 캡처 spec 이 시연 순위를 **뒤집어** 놓았다

위 응답에서 가장 낮은 매장은 **수성점(62.5%)** 이다. 그런데 시연 시나리오는 칠곡점을
*"제일 걸리는 것"* 으로 지목하고(`11_시연_시나리오:114`), 수성점은 **표준 67.3%** 로
비교 대상에 쓴다(`:154`). **이야기와 데이터가 어긋나 있었다.**

원인: `e2e/demo/capture/screens.spec.ts:376` 이 수성점에 `DEMO-LATTE`(원가 5,200 ·
판매가 4,500 — **팔수록 손해**)를 심고 아무도 치우지 않는다. `menu_costs` **26행**이
쌓여 있었다(08-25 에 21행, 08-26 에 5행 — 캡처를 돌릴 때마다 는다).

🔴 **치우는 장치는 이미 있었다.** `reset_rehearsal_menus()` 가 `REHEARSAL-%` 를 지운다 —
2026-08-25 에 **똑같은 병**을 릴레이 spec 에서 한 번 고쳤다. 캡처 spec 은 그 접두사를
안 써서 빠졌고, 목록은 **자기가 몇 개를 세야 하는지 몰랐다**
([[sync-list-cannot-count-itself]]).

**닫은 방법** (Phase A0):
- `SPEC_MENU_PREFIXES` 로 넓히고 리셋이 둘 다 쓸도록
- 🥇 **목록을 검사하지 않고 생산자에서 역추적하는 센서** — `test/unit/test_demo_menu_cleanup.py`
  가 `e2e/` 에서 마진 폼의 `메뉴 코드` 칸을 채우는 곳을 전부 찾아 접두사 적용을 묻는다.
  세 번째 spec 이 생기면 그때 빨개진다
- 가는 길에 **세 번째 생산자**(`e2e/live/.../04-margin-completion.spec.ts` 의 `live-loss`)를
  찾았다. 다른 DB(`storeos_live`)라 이 센서의 대상이 아니고, 그쪽 리셋은 반대 결정을
  **의도적으로** 내려 뒀다(`reset_live_e2e:109`). 제외를 **이름으로** 적었다
- 뮤테이션 2건 CAUGHT (`DEMO-LATTE` 제거 · 접두사 dead weight)

**검증** — 리셋 후 다시 물었다:

> 매장 12곳 중 **칠곡점**이 **63.1%** 로 가장 낮고, 가장 높은 해운대점(**67.3%**)과 4.2%p 차이입니다.

시나리오 대사(*"표준이 67.3% 인데 칠곡점은 63.1%"*)와 **정확히 일치**한다. 수성점도
67.3% 로 복귀했다.

⚠️ **Phase A0 는 원래 계획과 다른 일을 했다** — 시드를 늘린 게 아니라 **오염을 걷었다**.
자료는 처음부터 12곳에 다 있었다.

### 🔴 지금 열려 있는 유일한 빨간 게이트 — **시연 문서 캡처 30장이 낡았다**

`test/unit/test_demo_capture_freshness.py` 가 빨갛다. **센서가 옳게 발화한 것**이다 —
Phase A1 이 셸(`globals.css`·`AppShell.tsx`)을 고쳤으므로, 문서의 그림 30장은 이제
**지금 제품이 아니다**(대화 입구가 아직 우측 상단에 있는 화면들이다).

```bash
uv run python scripts/seed/seed_cheongsolro9_demo.py && pnpm run e2e:demo:capture
```

⚠️ **지금은 돌릴 수 없다.** 캡처 spec 의 시간대 가드가 막는다 — 서울 **02시**에는
`확인이 필요한 것`·`기한이 지난 업무` 가 **정말로 비어** 있어서(시드의 가장 이른 미완
업무가 09:00 기한) 찍힌 그림이 **제품을 실제보다 못하게** 보여준다.

🔒 **`DEMO_CAPTURE_ANY_HOUR=1` 로 넘기지 않았다.** 우회는 존재하지만, 그것을 쓰면 회의
자료가 조용히 약해진다 — 빈 구획은 오류처럼 보이지 않으므로 아무도 말해 주지 않는다.
**9~23시 사이에 한 번 돌리면 닫힌다.**

---

### R-6 🔵 사용자 추가 요구 (2026-08-26) — 대화 표면 **위치·디자인**

> *"채팅창이 우측 하단부에 있으면 어때? 지금 우측 상단에 있어. 그리고 디자인도 좀
> 변경해줘 너무 아마추어가 만든 것 같아"*

실측: 입구는 `.pos-head` 안 `x=1081, y=2`(우측 **상단**), 패널은 `top:0; right:0; bottom:0`
전체 높이 드로어. → **Phase A1** 신설. 설계 긴장은 §2.3 에 적었다.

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
> (`dossier_draft_seam` · `search_cache`×2 (`search_cache` 는 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) · `ledger_repo`) 그중 어느 것도 관측 4종이 아니다.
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

### 2.3 🔴 설계 긴장 — 우하단 배치는 선행 세션의 명시적 반대를 **덮어쓴다**

`AssistantPanel.tsx:8` 이 우하단 배치를 **이름을 대어 거부**한다:

> ② 우하단 원형 버블은 상담 위젯의 형태다 — 점주는 그것을 다른 탭에 띄워 놓고 있다

사용자 요구(§R-6)가 이것과 정면으로 만난다. **사용자 결정이 이긴다** — 다만 그 문장이
지목한 위험은 *위치*가 아니라 **형태 셋**이므로, 위치만 옮기고 형태는 지킨다:

| 그 문장이 경계한 것 | 이번 변경 | 왜 |
|---|---|---|
| ② **원형 버블** | ❌ 안 만든다 — **라벨 달린 pill** 로 옮긴다 | 버블이 상담 위젯인 이유는 위치가 아니라 *"무엇을 물을 수 있는지 안 알려 준다"* 는 것이다. 라벨(`오늘 뭐부터 봐야 해요?`)이 그대로 따라가면 그 성질이 안 생긴다 |
| ① **6턴째에 못 읽는다** | ❌ 안 바꾼다 — 최신 1건 전체 + 나머지 접기 유지 | 정보구조는 위치와 독립이다 |
| ③ **말풍선·무한 로그** | ❌ 안 들인다 | 위와 같다 |

🔒 **그러니 이것은 "채팅 UI 로 되돌리기" 가 아니다.** 바뀌는 것은 **앵커와 표면 형태**
(전체높이 드로어 → 떠 있는 카드)뿐이고, *결과 하나를 온전히* 라는 정보구조는 그대로다.

⚠️ 그리고 **좁은 폭에서는 이미 우하단이었다** — `globals.css:1482` 의 `@media` 가
`top:auto` 로 바닥 시트를 만든다. 데스크톱만 전체높이 드로어라 **두 폭의 형태가 서로
달랐다.** 이번 변경은 그 둘을 **한 형태로 모으는** 일이기도 하다.

---

## 3. Dependencies
- [x] Postgres 5433 `storeos_dev` · 데모 시드 · 체크포인트 테이블
- [x] `DEEPSEEK_API_KEY` 유효
- [x] 시연 날짜 — *"신경쓰지말고 그냥 구현해"* → **Phase 0~8 전부**
- [ ] 🔴 **다른 세션의 `e2e/demo/` 작업 종료** (§보류)
- [x] ~~§D-1 앞절~~ — `자동 처리 중` 은 **실측 0**(§9.4b). 제품이 승인 대기 run 을 브리핑에서 빼고 검토함에만 둔다 — 판단할 것이 아니라 **동작**이었다
- [ ] 🔴 **§D-1 뒷절** — 시드 케이스를 걷어내고 에이전트 산출로 대체할지(§9.3-3)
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

## 갈래 A — 대화 표면 (Phase A0 · A1 · 1~4)

> 🔵 **R-3 로 갈래 A 가 Phase 5 에서 풀렸다.** 대화 표면은 `agent_store` 가 아니라
> 제품 read model 을 읽는다 — 갈래 B 를 기다리지 않는다.

---

### ✅ Phase A0: 시연 마진 순위 오염 제거 — **완료 2026-08-26**

**Goal(개정)**: 마진 순위의 **가장 낮은 매장이 칠곡점**이다 — 시나리오가 지목하는 매장.
**Status**: ✅ Complete · 배경은 §R-5 / §R-5b

> ⚠️ 이 Phase 는 **착수 근거가 틀린 채 시작됐다**. 원래 목표는 *"`menu_costs` 를 12곳으로
> 늘린다"* 였는데, 실측해 보니 자료는 처음부터 12곳에 있었고(테넌트 기본 한 벌) 진짜
> 문제는 **캡처 spec 의 오염 누적**이었다. 목표를 고쳐 적고 진행했다.

- [x] A0.1 살아 있는 API 로 두 질문을 직접 태워 **"매장 12곳 중"** 을 확인 → 원 진단 폐기
- [x] A0.2 순위 1위가 수성점(62.5%)인 것을 발견 — 시나리오는 칠곡점을 지목한다
- [x] A0.3 생산자 역추적으로 `capture/screens.spec.ts` 의 `DEMO-LATTE` 26행 특정
- [x] A0.4 `SPEC_MENU_PREFIXES` 로 리셋 확장 (`scripts/e2e/reset_live_e2e.py`)
- [x] A0.5 🥇 생산자 역추적 센서 신설 — `test/unit/test_demo_menu_cleanup.py` (4건)
  - 양성 대조 · 접두사 dead-weight 역방향 검사 · `e2e/live/` 제외를 **이름으로**
- [x] A0.6 뮤테이션 2건 CAUGHT

#### Quality Gate
- [x] 리셋 실행 후 실 API 재질의 → *"칠곡점 63.1% 가 가장 낮고 해운대점 67.3%"*
      — 시나리오 대사(`11_시연_시나리오:150`)와 일치
- [x] `pytest test/unit/test_demo_menu_cleanup.py` 4 passed
- [ ] ⚠️ **잔여**: `e2e:demo` 를 리셋 후 연속 2회 — Phase 8 묶음 종료 때 함께

---

### ✅ Phase A1: 대화 표면 **우하단 이전 + 시각 재설계** — **완료 2026-08-26**

**Goal**: 입구가 우하단 앵커의 라벨 pill 이 되고, 패널이 떠 있는 카드가 된다.
**Status**: ✅ Complete · 설계 근거 §2.3

**가는 길에 잡은 결함 2건** — 둘 다 위 기존 5개 단언을 **전부 통과하는 상태**에서 어겼다:

| # | 무엇 | 왜 안 잡혔나 |
|---|---|---|
| 1 | 입구가 표 마지막 줄(`TD.tbl`)을 **덮고 있었다** | `fixed` 라 `boundingBox` 비교로는 안 잡히고, 클릭도 입구가 먹어서 조용하다. **본문을 끝까지 내려야** 재현된다 |
| 2 | 375px 에서 패널이 **레일을 덮었다** | 구 주석이 *"모바일은 하단 탭"* 이라 적었는데 **실측 레일이 72px 로 살아 있었다.** 기존 단언은 1024 만 잰다 |

🥇 둘 다 센서로 등재하고 뮤테이션 2건 CAUGHT(각각 정확히 1건만 발화 — 도구 정상).

#### RED
- [x] A1.1 기하 단언을 **목표 상태로 재작성**한다 — `e2e/tests/assistant-panel.spec.ts`
  - 🔒 기존 5건은 **그대로 통과해야 한다**(레일 비침범·헤더 비침범·입력 잔류·클립 0·
    375px 입구 생존). 우하단 카드는 이 다섯을 **더 세게** 만족한다 — 약화가 아니다
  - 신규: 입구·패널이 뷰포트 **우하단 사분면**에 앵커된다
  - 신규: 패널이 입구를 가리지 않는다 (열어도 닫을 곳이 보인다)
- [x] A1.2 대비 센서에 표면 등재 — `e2e/tests/readable-surfaces.spec.ts`
  - ⚠️ `toBeVisible()` 은 대비를 보지 않는다. 떠 있는 카드는 **배경이 페이지 위**라
    구 드로어(`--panel` 단색 위)와 대비 조건이 다르다

#### GREEN
- [x] A1.3 `AssistantPanel.tsx` — 입구를 `.pos-head` 에서 떼어 셸 우하단 앵커로
- [x] A1.4 `globals.css` — `.asst-entry`/`.asst-panel` 재설계
  - 🔴 **원시 px 금지.** `design-tokens.test.ts` 래칫이 상한을 못박고 있다
    (`font-size 64` · `radius 11` · `spacing 161`) — **올리지 않는다**
  - 🔒 `--brand` 위에 흰 글자 금지(4.01:1). 면+글자는 `--brand-dark`
  - 🔒 `--touch-min`(48px) 유지 — 장갑 낀 손
- [x] A1.5 `?` 문자·`▸`/`▾` 문자를 **아이콘 스프라이트**로
  - ⚠️ `IconSprite.tsx` 는 **생성물**이다 — 원본 SVG 를 고치고 `build-icon-sprite.mjs`
  - ⚠️ 스프라이트 `<title>` 은 사용자 표면이다([[svg-title-is-an-invisible-user-surface]])
- [x] A1.6 제안 칩이 **답변 뒤에도 남는다** — 지금은 `turns.length === 0` 일 때만 뜬다.
      한 번 물으면 영영 사라져 두 번째 질문의 진입점이 없다

#### Quality Gate
- [x] `pnpm --dir web test:unit` — **1,898 passed**
- [x] `pnpm run e2e:test` **140 passed**(+6) · `pnpm run e2e:demo` **133 passed** ([[redesign-goes-stale-in-three-suites]])
- [x] 래칫·no-jargon·아이콘 센서 전부 통과 — ⚠️ `brand-tokens.test.ts` 가 **내 주석 속 hex 리터럴**을 잡았다(설명은 대상 안에 산다)
- [x] `pnpm --dir web build` ([[import-pulls-the-whole-file]])
- [x] 1280 · 1024 · 375 세 폭 캡처를 **눈으로** 확인 (Playwright 로 촬영)

---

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

### ✅ Phase 2: 비-run 모델 호출 문맥 — **완료 2026-08-26**
**Goal**: 대화 표면이 **그 테넌트의 실 정책**으로 모델을 부른다 · **Status**: ✅ Complete

🔵 **§D-B 를 개정했다.** 계획서는 OKF vision 템플릿(테넌트 없는 정책)을 가리켰는데,
대화는 **테넌트가 진짜다**(점주가 자기 매장을 묻는다). 그 둘을 동시에 만족시키는 자리가
`platform_snapshot_for(purpose=...)` 였다 — 2026-08-19 사용자 결정으로 이미 만들어져
있던 진입점이다. 새로 지을 필요가 없었다.

- [x] 2.2 `composition.build_assistant_model_context()` — `platform_snapshot_for`
- [x] 2.3 `TokenBudget` 을 정책 `budget_caps` 에서 + **호출당 상한으로 조임**

**실측 결과** (실 DB · 실 테넌트):

```
tenant=1111…1111  models=('deepseek-v4-flash',)  tools=0
budget=TokenBudget(max_input_tokens=8000, max_output_tokens=512, max_cost_krw=50)
```

🔒 **`tools=0` 이 이 Phase 의 핵심 산출물이다** — 이 표면이 아무것도 실행하지 못하는 것이
프롬프트가 아니라 **정책**으로 보장된다(`policy_hook` 이 목록에 없는 도구를 거부).

#### 🔴 가는 길에 잡은 것 — 벽이 **넷**이었다

문을 열어 보기 전에는 하나도 안 보였다. 전부 **fail-closed 라 조용했고**, 대역이 받아
규칙으로 답했으므로 **화면은 멀쩡했다**:

| # | 무엇 | 왜 안 보였나 |
|---|---|---|
| 1 | `AttributeError: 'NoDelegationDeclaration' … 'forbidden_actions'` | 🔴 **선행 결함.** PLAN_54 C3 이 스냅샷 해시에 두 줄을 더했는데 그건 다른 위임 모양에만 있는 필드였다. `platform_snapshot_for` 의 유일한 production 호출자(OKF 인입)가 **아직 안 돌아서** 아무도 몰랐다 — 대화가 그 문을 **처음 지나갔다** |
| 2 | `PrivacyDecision missing` | 게이트웨이가 privacy 결정 없는 호출을 막는다. 옳은 동작 |
| 3 | `unsupported redaction profile` | `"assistant"` 라는 이름을 새로 지었는데 허용 목록에 없다 → `"default"` 로. **완화한 게 없으므로 새 이름을 지으면 안 됐다** |
| 4 | `run claim mismatch` | durable 원장이 `graph_runs` 의 살아 있는 리스를 요구한다. 대화는 run 이 아니다 |

**1 은 이 계획 밖의 결함이고 OKF 인입도 같은 자리에서 죽는다.** 고치고
`test/unit/test_delegation_shapes_are_interchangeable.py` 로 등재했다 — 스냅샷이 읽는
이름을 **AST 로 뽑아** 두 위임 모양 모두에 있는지 묻는다(세 번째 필드가 추가되면 그때 발화).

**4 는 닫지 않고 등재했다** — 당시 `test_assistant_budget_accounting_gap.py`.
질문마다 `graph_runs` 를 만들면 조건은 충족되지만 브리핑의 *"자동 처리 중"* 이 질문 수만큼
올라간다. 회계를 얻으려고 제품 화면을 거짓말하게 만드는 교환이라 하지 않았다.
대신 호출당 상한을 좁게 조이고(입력 8,000 · 출력 512 · **50원**), 그 상한이 실제로
`TokenBudget` 에 닿는지까지 AST 로 단언했다.

> ✅ **그 공백은 2026-08-29 에 닫혔다** (PLAN_60 P5.3, 다른 세션). 이 문단이 적어 둔 함정을
> 그대로 피해 갔다 — `graph_runs` 를 만들지 **않고** run 없는 호출 전용 원장
> `model_spend_events`(migration 0096)를 두고, 운영 대시보드가 두 원천을 합쳐 이번 달
> 사용액을 답하고 `/agent-ops` 가 그것을 그린다(응답 필드는 그전까지 **하드코딩된
> `None`** 이었고 그 블록을 읽는 화면도 없었다).
> 🔴 그리고 실측 결과 공백은 여기 적힌 것보다 넓었다 — **run 경로도 안 쌓이고 있었다.**
> 파일은 `test/unit/test_assistant_call_ceiling.py` 로 이름이 바뀌었고(공백이 닫혀 이름이
> 사실과 어긋났다), 월 회계의 정본은 `test/unit/test_monthly_budget_accounting.py` 다.
> ⚠️ **회계이지 집행이 아니다** — 월 지출을 넘겨도 막는 자리는 여전히 없다.
> 🔴 **그 과정에서 결함 1건**: `build_model_gateway` 가 `budget_ledger=` 를
> `if conn_factory is not None:` 안에서만 처리해, 이 경로의 주입이 **조용히 버려졌다**
> (호출부는 옳았고 소스 센서도 초록이었다). 고쳤고 런타임 동일성 센서를 달았다 —
> 이 자리를 다시 만질 때 두 `if` 를 하나로 합치지 마라.

#### Quality Gate
- [x] 실 DB·실 테넌트로 조립 확인 (`tools=0`, 예산이 정책에서)
- [x] 선행 결함 1건 수정 + 센서 등재 · 공백 1건 등재
- [ ] ⚠️ **잔여**: `pytest -m security -k assistant` 전용 케이스 — 아래 Phase 3 잔여와 함께

---

### ✅ Phase 3: 대화 표면에 실 LLM — **분류기·문장 생성 모두 완료**
**Goal**: 분류·문장 생성이 모델을 탄다 — **숫자는 여전히 SQL** · **Status**: 3a ✅ / 3b ✅ (2026-08-29)

#### ✅ 3a. 모델 분류기 (2026-08-26)

- [x] 3.1 `test/unit/infrastructure/test_assistant_model_classifier.py` — **12건**
  - 모델 실패 **다섯 갈래**(없는 intent · 비-JSON · 빈 출력 · BLOCK · 예외)가 전부 규칙으로
  - 지어낸 uuid·이름이 조회 범위가 되지 않는다
  - 목적을 빌리지 않는다(`assistant_query`) · 도구 스키마 0 · `temperature=0`
- [x] 3.4 `ModelIntentClassifier`
- [x] 3.6 `build_assistant_service()` 가 문맥 **빌더**를 받는다(요청마다 테넌트가 다르다)
- [x] 🔒 구 부재 센서를 **합의 테스트로 교체** — 그 파일이 지시한 3단계를 그대로 따랐다

🔴 **그 부재 센서는 이 변화를 못 잡았을 것이다.** `dir(assistant)` 를 보는데 그것은
`__init__.py` 가 import 한 것만 비춘다 — 서브모듈에 새 분류기를 두면 **초록인 채로**
남는다(실측: 만들고 나서도 통과했다). 교체본은 모듈 표면이 아니라 **동작**을 잰다.

**실측 — 실 DeepSeek, 실 12매장** (HTTP 200 · `usage_provenance: measured`):

| 질문 | 규칙 | 모델 |
|---|---|---|
| *"칠곡점 남는 게 얼마나 되나요"* | `unclear` ❌ | **`store_margin`** ✅ |
| *"어느 지점이 제일 안 남아요?"* | `store_list` ❌ | **`margin_ranking`** ✅ |
| *"우리 매장들 중에 뭐가 문제야?"* | — | **`open_cases`** ✅ |
| *"오늘 날씨 어때요?"* | `unclear` | `unclear` ✅ |

⚠️ 두 번째 줄은 **규칙이 틀린 답을 확신하던 자리**다(`지점` → `_STORES`). 틀린 답이
아니라 *"다른 질문에 대한 맞는 답"* 이라 점주가 알아채기 가장 어려운 종류다.

🔴 **v1 프롬프트가 *"안 남아요"* 를 놓쳤다** — 점주는 마진을 *"남는다"* 로 말한다.
어휘를 넣고 `PROMPT_REF` 를 **v2 로 올렸다**(문구를 고치면 반드시 올린다 — 감사에서
어떤 지시로 분류했는지 되짚는 유일한 앵커다).

🔴 **`request_id` 가 호출마다 갈라져야 한다** — 예약 원장이 그것으로 중복을 판정하므로
같은 신원으로 두 번 부르면 두 번째가 `model budget request already reserved` 로 막힌다
(실측: 한 스코프로 네 질문을 물어 3건이 막혔다). 질문 해시를 섞어 **재시도는 멱등**이면서
다른 질문은 갈리게 했다 — 난수를 쓰면 재시도가 두 번째 예약이 된다.

#### ✅ 3b. 문장 생성 (2026-08-29 · PLAN_60 P5.1 로 실행)

- [x] 3.5 조회 결과 → 문장 생성 (숫자는 **인용만**)
  - **넓혔고 우회하지 않았다.** `ports/assistant.py` 의 봉인 문구는 *"숫자와 문장"* 을
    함께 못박고 있었는데, 지금은 **숫자만** 못박는다. 문장은 `AnswerPhrasingPort` 가
    **계산이 끝난 뒤** 다시 쓴다.
  - 🔒 **보장은 프롬프트로 옮겨 가지 않았다.** 프롬프트의 *"숫자를 지어내지 마라"* 는
    부탁이지 강제가 아니다. 강제는 `src/domain/services/numeric_citation.py` 가 한다 —
    다시 쓴 문장에 **계산하지 않은 숫자가 하나라도** 있으면 그 문장을 버리고 결정론적
    문장이 나간다. ⚠️ 반올림도 인용이 아니다(`23.4%` → `23%` 는 화면과 갈린다).
  - 🔒 **막는 자리는 유스케이스다.** 어댑터도 같은 검사를 하지만 그것은 **로그용**이고,
    검사하지 않는 어댑터를 꽂아도 보장이 유지되는지를 유닛이 확인한다.
  - ⚠️ **거절·UNKNOWN 은 넘기지 않는다** — 권한·부재에 대한 진술이라 말투를 부드럽게
    하면 뜻이 바뀐다(*"권한이 없어요"* → *"곧 보여드릴게요"*).
  - 🔴 **`request_id` 가 분류기와 달라야 한다**(`asst:phrase:…`). 같으면 예약 원장이
    중복으로 막아 **문장 생성이 전부 조용히 죽는다** — 3a 의 실측 교훈이 그대로 적용됐다.
  - ⚠️ 온도가 `0.4` 다(분류는 `0.0`). 매번 똑같으면 템플릿과 구별되지 않는다 —
    숫자는 검증기가 잠그고 있으므로 흔들리는 것은 말투뿐이다.

  | 자산 | 무엇 |
  |---|---|
  | `src/domain/services/numeric_citation.py` | 인용 검증기(순수 도메인) |
  | `src/domain/interfaces/ports/assistant.py` | `AnswerPhrasingPort` + 봉인 문구 개정 |
  | `src/application/use_cases/answer_store_query.py` | `_phrase` — **막는 자리** |
  | `src/infrastructure/assistant/model_phrasing.py` | `ModelAnswerPhraser` |
  | `test/unit/domain/test_numeric_citation.py` | 9 tests |
  | `test/unit/infrastructure/test_assistant_model_phrasing.py` | 13 tests |
  | `test/unit/infrastructure/test_assistant_service_ports.py` | 6 tests — **조립이 실제로 넘기는가** |
  | `test/harness/test_answer_numbers_stay_computed.py` | 5 tests — 구 봉인 센서를 개정 |

  - 🔒 **뮤테이션 4회 전부 잡혔다**(복원 확인): ① 인용 검사 제거 → 2 failed
    ② 거절도 다시 쓰기 → 3 failed ③ 검증기 무력화 → 8 failed
    ④ 작성기를 유스케이스에 안 넘김 → 1 failed
- [~] 3.2 `test/security/test_assistant_stream_redaction.py` — **스트림은 Phase 4 다.**
  비스트리밍 경로의 등가 단언은 `test_assistant_model_phrasing.py` 가 갖는다
  (privacy decision 필수 · uuid 미유출 · 표준 redaction 프로파일)
- [~] 3.3 `test_assistant_conversation.py` 확장 — **2단 응답은 SSE(Phase 4)의 모양**이다.
  지금 경로는 한 번에 답하고, 그 두 단계(분류·문장)의 갈래는 위 두 파일이 각각 지킨다

#### Quality Gate
- [x] `pytest test/unit/infrastructure` · 새 분류기 12건
- [x] **라이브** — 실 DeepSeek 로 5문항 + HTTP 관통 3문항
- [x] 3b — 33 tests(도메인 9 · 어댑터 13 · 조립 6 · 봉인 센서 5) + 뮤테이션 4회
- [x] **라이브 확인 완료** (2026-08-29, 실 DeepSeek `deepseek-v4-flash` · 2회 실행)
  — `test/e2e/agents/test_assistant_phrasing_live.py`

  ```
  [통과] 어느 지점이 제일 안 남아요?
         세 매장 중 칠곡점의 공헌이익률이 28.2%로 가장 낮고,
         가장 높은 남천점(36.3%)과는 8.1%p 차이가 납니다.
  인용 준수: 2/3
  ```

  🥇 **모델이 지어낸 숫자는 0건이었다.** 통과한 문장은 전부 계산된 값만 인용했고,
  결정론적 원문과 다른 자연스러운 문장이었다(= 템플릿이 아니다 · P5 Exit ①).

  🔴 **그런데 거절 1건의 사유가 인용 위반이 아니었다.** 처음 로그는
  *"was not executed: classification requires redaction"* 한 줄이라 **정책이 막은 것처럼
  읽혔다.** 결정과 본문 유무를 갈라 찍게 고치자 진짜 모양이 나왔다:

  ```
  decision=REDACT_AND_EXECUTE output=empty reason=classification requires redaction
  ```

  = 정책은 통과했고 **본문이 비어서** 돌아왔다.

  🔴 **처음엔 그것을 *"provider 가 간헐적으로 빈 응답을 준다"* 로 적었다. 틀렸다.**
  provider 를 직접 6회 불러 보니 빈 응답이 **0/6** 이었다. 범인은 우리 쪽이다:

  | 조건 | 빈 응답 | 잘린 호출의 `output_tokens` |
  |---|---|---|
  | `max_tokens` 없이 | **0/6** | 186 · 231 · 252 · 267 · 335 · 432 · 434 · 513 · 586 · **1,059** |
  | `max_tokens=512`(운영값) | **2/6** | 전부 **정확히 512** |

  🥇 **`max_tokens` 는 답변 길이가 아니라 추론 토큰까지 합친 상한이다.** v4-flash 는 이
  프롬프트에서 추론에 최대 1,059 토큰을 썼다 — 512 로 자르면 모델이 **본문을 한 글자도
  내기 전에** 잘리고, 결과는 오류가 아니라 **빈 문자열**이다.

  ⚠️ 그 상한(`ASSISTANT_MAX_OUTPUT_TOKENS = 512`)의 근거는 **분류**(한 줄 JSON)를 보고
  쓰였는데, 같은 상수가 **문장 생성**에도 걸려 있었다. 하나의 숫자가 성격이 다른 두 호출을
  덮고 있던 것이 진짜 결함이다.

  ✅ **512 → 2,048 로 넓히고 라이브 재측정: 3/3 통과·거절 0.** 🔒 돈의 벽은 그대로다 —
  입력 509·출력 2,048 은 **4원**이고 호출당 상한은 여전히 50원이다. 답변 길이는 토큰이
  아니라 `_MAX_CHARS`(400자)가 잡는다.

  🔒 **라이브 프로브가 상한을 손으로 적고 있었다**(`max_output_tokens=512`). 그것은 운영이
  아니라 그 숫자의 세계를 재는 것이라, 고친 뒤에도 계속 옛 세계를 쟀을 것이다. 이제 상수를
  참조하고 `test_assistant_call_ceiling.py` 가 그것을 고정한다.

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

> 🔵 **R-2 로 명시적 차단이 풀렸다.** `instructions.py:177` 이 선행으로 지목한 세 표
> (`manual_checks`·`attendance_records`·`staff`)를 PLAN_57 이 **제품 경로로** 채웠다.
> 남은 선행은 **관측 투영**(Phase 5)과 **run 생산자**(Phase 6)다.

### ✅ Phase 5: 관측 저장소 writer — **완료 2026-08-26**
**Goal**: 에이전트가 **볼 사실이 있다** · **Status**: Complete

🔴 **실측으로 확정한 출발점: `agent_store` 0행.** 에이전트의 사실 입력은 제품 표가
아니라 이 저장소인데, 네 접두사(`/store/profile/` · `/store/criteria/` ·
`/store/operations/` · `/shared/notices/`)에 쓰는 production 코드가 **한 줄도 없었다**.

그래서 도구마다 `absent` 가 돌아왔고, 지시문은 그때 *"기준을 못 찾으면 요청하지 말고
그대로 두십시오"* 를 택한다. **설계대로 동작한 결과가 빈 화면**이라 예외도, 빈 목록
배지도, 로그 한 줄도 없었다([[readers-without-a-writer]] 다섯 번째 자리).

#### 무엇을 만들었나

| 파일 | 역할 |
|---|---|
| `src/infrastructure/agents/persistence/observation_projection.py` | 사실 → 스토어 **단방향 투영**. 구획마다 문서 하나를 통째로 덮어쓴다 |
| `src/infrastructure/agents/persistence/observation_source.py` | 제품 표(`stores`·`manual_checks`+판정·`grants_catalog`) → 사실 |
| `scripts/seed/seed_cheongsolro9_demo.py::seed_agent_observations` | 진입점. 기준은 **내가 쓴 `DEMO_CRITERIA`** |
| `test/unit/agents/test_observation_projection.py` | 14 tests — 소비자 쪽에서, 모양마다 하나씩 |
| `test/unit/agents/test_criteria_have_no_product_writer.py` | 기준에 제품 writer 가 없다는 **공백 등재** |

#### 🔒 판정에 영향을 준 설계 결정 넷

1. **구획마다 문서 하나** — 사실 하나에 문서 하나를 만들면 제품에서 지운 것이 스토어에
   남아 **폐기된 기준으로 판정**한다. 통째로 덮어써야 삭제가 따라온다.
2. **`received_at` 으로 판정, `captured_at` 은 인용만** — 촬영 시각은 클라이언트가 말한
   값이다(제품 코드가 이미 그 이유를 적어 뒀다). ⚠️ 시연 시드는 둘이 다르므로
   (촬영 09:00 / 수신 00:48) 인용문에 **둘 다** 싣는다 — 하나만 실으면 화면과 에이전트가
   서로 다른 시간을 말하면서 둘 다 옳게 된다.
3. **판정은 `manual_check_judgments` 에서 온다** — `manual_checks.status` 만 읽으면
   원본이 `received` 로 남아 **미이행·재확인이 통째로 사라진다.** 그리고 그것이 정확히
   에이전트가 재제출을 요청해야 할 대상이다.
4. **기준은 12곳이 아니라 1곳에만 준다** — 나머지 11곳은 `manual_checks` 가 0행이고
   카탈로그가 `EXHAUSTIVE` 라, 기준까지 주면 *"데이터 없음"* 이 *"전부 미제출"* 로 바뀐다.
   기준을 안 주면 지시문의 fail-closed 갈래로 떨어진다 — 그 경로가 여기서 실제로 발화한다.

#### 🔴 만들다가 찾은 결함 — RLS 는 **조용히 0행**을 준다

첫 판본은 `conn_factory` 만 받고 `tenant_id` 를 WHERE 절에만 썼다. `app` 롤로 열면 RLS 가
전부 걸러 **매장 0 · 점검 0 · 공고 0** 이 돌아온다. 예외가 아니라 빈 결과라서 시드는
조용히 성공하고, 에이전트는 여전히 아무 말도 하지 않는다 — **원인이 증상을 안 닮는다.**

고친 형태: 읽기와 쓰기가 **같은 `GucTenantScope` 객체**를 쓰고, 시드는 매장 0곳이면
`SystemExit` 로 죽는다(방금 12곳을 심었으므로 0은 스코프 결함이다).

#### 실측 결과 (2026-08-26, `storeos_dev`)

```
프로필 12 · 기준 3 · 운영기록 5 · 공고 3      → agent_store 37행 (12×3 + 공용 1)
두 번째 실행 후에도 37행                        → 멱등
```

에이전트 **자신의 조회기**로 되읽은 결과:

| 카탈로그 키 | 결과 |
|---|---|
| `store_profile` | `active=True` · 카페 · 수성점/대구/4명 |
| `criteria` | 3건 (오픈 점검 · 마감 점검 · 미이행·재확인 재제출) |
| `owner_operations` | 5건 — 통과 3 · **재확인 필요 1** · **미이행 1** |
| `case_history` | 0건 (아직 처분 없음 — 옳다) |
| `external_notice` | 3건 |
| 해운대점 `criteria` | **0건** — 설계된 fail-closed 가 실제로 발화 |

🥇 **대조군이 있다.** 오픈 점검 두 항목은 실제로 제출돼 통과다. 위반만 넣으면
에이전트가 *"전부 위반"* 이라고 말해도 옳은지 알 수 없다.

#### ✅ Quality Gate

- [x] `test/unit/agents` 14+3 · `test/harness` 393 · 데모 시드 센서 62
- [x] 🔒 뮤테이션 **7종 전부 발화** — UTC 렌더 · 삭제 미반영 · 미지 매장 통과 ·
      키 접두사 어긋남 · 기준 매장필터 · 점검 매장필터 · 공고 네임스페이스
- [x] 🔴 **뮤테이션이 테스트 공백을 하나 찾았다** — 픽스처에 매장이 하나뿐이라
      매장별 필터를 `if True` 로 죽여도 통과했다. 두 매장 동시 투영 테스트를 추가했다
- [x] 🔒 실 Postgres 왕복 — app 롤 + RLS 경로로 확인(superuser 면 RLS 를 우회해 무의미)
- [ ] 🔵 라이브 `exe01` run 재실행은 **Phase 6 이후** — 지금은 집행 도구가 꺼져 있다

#### 🔵 등재한 공백 둘

1. **주기 투영 Job 이 없다** — 유일한 호출자가 시연 시드다. `test_donor_reachability`
   의 `_AWAITING_CUTOVER` 에 `dossier_runner` 와 같은 근거로 등재했다(진입점 = PLAN_34).
   ⚠️ 투영은 tick **안**에서 돌 일이 아니다 — run 이 자기 사실을 만들어 자기가 읽으면
   그것은 관측이 아니라 자기충족이다.
2. **기준에 제품 writer 가 없다** — 설정 화면이 아직 없어 시드가 정본이다.
   `test_criteria_have_no_product_writer.py` 가 등재하고, 화면이 생기면 빨개진다.

---

### ✅ Phase 6: exe01 집행 복구 — **완료 2026-08-26**
**Goal**: 되돌린 것을 **네 곳 함께** 되살린다 · **Status**: Complete

08-24 에 켰다가 08-25 에 되돌린 자리다. 그때는 두 곳만 고치고 **세 번째**(`TOOL_SPECS`)를
놓쳐 카탈로그가 실재하지 않는 도구를 선언했다. 이번에는 넷이 함께 움직였다.

#### 무엇을 바꿨나

| # | 자리 | 내용 |
|---|---|---|
| 1 | `TOOL_SCHEMAS` + `TOOL_SPECS` | `agent_execute` 등재 — **R3** · `sanitize:notify` · `capabilities=("exe01",)` |
| 2 | `capability_catalog` | `tool_names` 에 `agent_execute`, `max_risk_tier` R2→**R3** |
| 3 | `EXECUTING_CAPABILITIES` + `_INSTRUCTIONS` | `exe01` 합류 (`peo02` 는 대기 — 아래) |
| 4 | A+C 승인 사슬 | **Phase 7 이 해결** — 자율 run 을 서비스 주체가 소유하게 했다 |
| + | `decision_modes` | `bounded_inner_agent` 추가 — 카탈로그가 **사실과 달랐다**(아래) |

#### 🔴 이름을 통일하다 보안 결함을 하나 찾았다

`EXECUTE_TOOL` 은 `"execute"` 였고 승인 봉투는 `"agent_execute"` 를 기록했다. 봉투 쪽
이름을 택했다(이미 DB 에 쓰여 있어 소급 불가). 그런데 그 순간:

> `subagent_authority.EFFECT_BEARING_TOOLS` 에 `"execute"` **리터럴**이 박혀 있었다.

그 집합은 자식 에이전트에게 내려가면 안 되는 도구를 **이름으로** 막는다. 그리고 그
모듈 자신의 docstring 이 *"`execute` 는 여전히 레지스트리 밖이다 … 이름 기반 차단은
계속 유효하다"* 라고 적어 둔, **유일한 방어선**이었다(미등록 도구는 tier 를 몰라
`spec is None` 가지로 **fail-open** 한다). 개명이 그것을 조용히 빗나가게 했다.

⚠️ **기존 테스트는 이것을 못 잡는다.** `test_subagent_authority` 가
`@parametrize(sorted(EFFECT_BEARING_TOOLS))` 로 **그 목록을 따라** 돌기 때문에, 목록이
틀리면 테스트도 같이 틀린 것을 검사하며 초록이다([[sync-list-cannot-count-itself]]).

고친 형태: 집합이 `EXECUTE_TOOL` 상수를 참조하고, `TOOL_SPECS` 등재로 **두 번째
방어선**(R3 > subagent 상한 R1)이 생겼다. 목록 **밖에서** 묻는 센서를 따로 뒀다.

#### 🔴 카탈로그가 사실과 달랐다

`test_mapped_capability_declares_a_deep_agent_contract` 가 잡았다. `exe01` 은
`outer_graph`·`typed_model` 만 선언했는데, 지시문을 매핑하면 run 은 도너 deep agent
그래프 — **자유 텍스트 ReAct** — 로 조립된다. 실 run 이 이미 그렇게 돌았으므로
(모델 6턴 → `agent_execute` 호출) 선언이 틀린 것이었다. `bounded_inner_agent` 를 더했다.

#### 6.8 prompt_version — **측정으로 해소**(올리지 않았다)

`instructions.py` 머리말이 *"문구를 바꾸면 prompt 버전을 올려야 한다 — 같은 버전으로
다른 지시를 보내면 eval·replay 가 두 run 을 구별하지 못한다"* 라고 적고 있었다.
**그 이유가 사실이 아니다:**

- `EXECUTABLE_BUNDLE_TREES = ("src",)` — digest 는 `instructions.py` 를 **포함해** 걷는다
- 실측: 이 Phase 의 편집만으로 `sha256:02ca7…` → `sha256:01d4a7…` 로 바뀌었다
- digest 는 `_BUNDLE_FIELDS` 의 원소라 run 에 함께 고정된다

`prompt_version` 은 의도적으로 거친 라벨이다(허용 목록 이름이
`_COMPILED_IMPLEMENTATION_VERSIONS`, 위반 메시지가 *"has no implementation compiled into
this image"*). 올리면 배포 허용 목록·`model_versions` 재핀·운영 manifest 를 함께
움직여야 하는데 **얻는 구별은 digest 가 이미 준다.** 머리말을 측정과 함께 고쳐 적었다.

#### 🔵 `peo02` 는 켜지 않았다 — 문구가 아니라 **관측이 없어서**

지시문이 *"근무 예정과 실제 출퇴근 기록을 대조합니다"* 로 시작하는데 Phase 5 투영은
`/store/operations/` 에 **점검 기록만** 싣는다. 실측: `schedule_assignments` 표가 아예
없고 `attendance_records` 7행 · `schedule_cycles` 1행.

⚠️ 그 상태로 켜면 근태 조회가 점검 기록을 받고, `EXHAUSTIVE` 라 *"출퇴근 기록 없음"*
으로 읽혀 **멀쩡히 출근한 직원에게 확인 요청이 나간다.** 관측 없이 집행 권한을 켜면
fail-closed 가 아니라 **fail-loud-and-wrong** 이다.

👉 선행: 근무 예정·출퇴근을 `/store/operations/` 로 투영(Phase 5 확장). 이유는
`STAGED_EXECUTING_INSTRUCTIONS` docstring 과 `test_approval_queue_producer` 에 등재했다.

---

### ✅ Phase 7: 승인 사슬 — **완료 2026-08-26** (진단이 계획과 달랐다)
**Goal**: 승인 행이 점주에게 **보인다** · **Status**: Complete

계획은 *"`caller_actor_id` 를 저장한다"* 였다. 실제 원인은 **둘**이었고 둘 다 달랐다.

#### 원인 ① 요청자가 점주였다 → 서비스 주체로

`PostgresProductWorkflowGateway` 는 run 에 `actor_id=identity.actor_id`(= **점주**)를
싣는다. 그 run 의 에이전트가 집행하면 `requester_actor_id=점주` 인 승인 행이 만들어지고,
검토함 질의가 `approval.requester_actor_id <> 조회자` 로 **그 행을 제외한다.**

🔒 그 제외는 결함이 아니라 **직무분리**다 — 자기가 낸 요청을 자기가 승인할 수 없다.
그러니 고칠 자리는 질의가 아니라 **요청자**다. 사용자 결정(*"자동화 등록부 복구, 정석"*)이
정확히 그 경로였다:

- `build_automation_event_worker()` 가 `None` 을 돌려주고 있었다. 주석은 *"PLAN_45 가
  배선하면 다시 조립한다"* — **PLAN_45 는 끝났다**(08-14). 낡은 주석이 미구현을 정책처럼
  보이게 하고 있었다([[red-gate-hides-defects]]). 조립했다.
- 시드가 `proactive_service_principals` 1행 + `automation_registry` 1행을 심는다.
- 실측: run 의 `actor_id` = 서비스 주체 · `actor_role` = `platform_service_account`.

#### 원인 ② 🔴 승인 행이 **아예 만들어지지 않았다**

이건 계획에 없던 것이다. 설계 의도는 *"인터럽트가 정지가 아니라 승인 대기다 —
검토함이 비동기로 사람을 데려온다"* 인데:

> 검토함 행을 만드는 **유일한 생산자**는 `ApprovalBoundExecutor.stage()` 이고,
> 그것은 **도구 안**에 있다. HITL 은 도구가 **실행되기 전에** 멈춘다.

실측(첫 실 run): `graph_runs.status='waiting_approval'` · `approval_requests` **0행**.

⚠️ **양쪽 다 조용하다.** run 은 "승인 대기" 라 말하고 검토함은 "승인할 것이 없다" 고
말하는데 둘 다 자기 관점에서 참이다. 화면만 봐서는 진단할 수 없다.

🔒 이 결함은 지금까지 **도달 불가**였다 — `EXECUTING_CAPABILITIES` 가 비어 concierge 가
한 번도 조립되지 않았다. 즉 "켜기" 와 "이 다리" 는 같은 작업이다.

고친 형태: `AgentGraphDriver.stage_for` — 인터럽트 스냅샷에서 `(action, detail)` 을 읽어
`ApprovalBoundExecutor.stage()` 를 부른다. 멱등은 executor 가 이미 진다(내용 해시).
🔒 다리를 **인터럽트 쪽**에 놓았다 — HITL 을 끄면 승인 전에 도구가 도는 것이라 경계
자체가 사라진다.

#### ✅ 실측 — 실 DeepSeek · 실 Postgres 관통

`POST /tick` 한 번으로:

```
advanced/outer_driven: [bf04cc55…]     approval_requests: 0행 → 1행
target_kind : agent_execute            status: pending   required_role: store_mgr
requester   : 89260c5d…(서비스 주체) ≠ 점주 00000000…a1
```

`GET /v1/approvals` (점주 세션) — **검토함에 뜬다**:

```
kind: run | source: runtime_approval | store: 수성점
내용: 오늘(8/26) 마감 점검 항목 미제출분 제출 및 미이행·재확인 항목 재제출 요청 —
      점검 담당자에게, 같은 영업일(8/26) 안에 ① 마감 체크리스트 항목인 '마감 시재
      확인'과 '마감 문단속'을 사진으로 제출하고, ② 점주 판정이 '재확인 필요'인 …
```

🥇 **이것이 시드가 아니다.** 에이전트가 Phase 5 가 투영한 사실을 읽고, 내가 쓴 기준을
인용해, 세 가지 위반을 **스스로 찾아** 문장으로 썼다. 오픈 점검(제출됨)은 건드리지
않았다 — 대조군이 실제로 작동했다.

#### ✅ Quality Gate

- [x] `test/unit/agents` 656 · `test/harness` 393+
- [x] 전체 `pytest` (계약 변경이므로 필수)
- [x] 🔒 실 관통: run 생성 → tick → 승인 행 → 점주 검토함 노출까지 **API 로 확인**
- [x] 🔒 다리 센서 `test_interrupt_becomes_an_approval_row.py` — 인터럽트 모양은 **실측**
      (실 run 체크포인트를 디코드해 옮겼다), 어긋난 모양 6종 + 로그 경고 + 실패 격리
- [x] 🔒 이름 센서 `test_execute_tool_name_is_one_name.py` — 도구 상수 · 봉투 · 위임 차단
- [x] 🔴 **조립 센서** `test_tick_driver_composition.py` — 아래 §7.1 참조

#### 7.1 🔴 전체 스위트가 **무검증 이음매**를 하나 더 꺼냈다

Phase 7 을 끝내고 전체 `pytest` 를 돌리자 7건이 빨개졌다. 그 중 하나가
`test_c3_delegation_chain_pg` 의 **부재 등재**였다 — *"이 사슬은 손이 executor 를 부를
때만 흐른다"*. 실패 메시지가 처방까지 적고 있었다: *"위 테스트를 `/tick` 관통으로
넓혀라"*([[register-gaps-as-sensors]] 가 의도한 그대로 동작했다).

넓히려고 소비자 쪽에서 역추적하다 이것을 봤다:

> `stage_for` 를 재는 테스트가 셋 있었는데 **전부 driver 를 손으로 만들어** 다리를
> 직접 넘겼다. `build_agent_tick_driver` 가 다리를 **안** 넘겨도 전부 초록이다.

기본값이 `None`(조용히 건너뜀)이므로, 그 상태의 증상은 정확히 Phase 7 이 고친 것이다 —
run 은 `waiting_approval`, 검토함은 0행, 양쪽 다 참([[hard-fail-default-needs-a-supplier]]).
즉 **고친 결함이 재발해도 스위트는 아무 말도 안 하는 상태**였다.

| 자리 | 무엇을 |
|---|---|
| `test_tick_driver_composition.py` | 조립이 실제로 다리를 넘기는가 + 집행 안 하는 run 은 **안 넘기는가**(양성 대조) |
| `test_c3_delegation_chain_pg.py` ④ | 손조립 → **driver 진입**. 인터럽트 → 승인 행 → 검토함 문장까지 실 PG 로 |
| `test/support/interrupts.py` | 실측 인터럽트 모양을 **한 곳**에 — 두 파일이 사본을 들면 LangGraph 가 모양을 바꿀 때 한쪽만 고쳐진다 |

🔒 **뮤테이션으로 확인했다**(둘 다 try/finally 로 복원):
`composition` 의 `if executor is None` → `if True` 로 다리를 끊자 조립 센서가 발화하고
양성 대조는 통과했다. `tick_driver._stage_pending` 을 즉시 return 시키자 c3 사슬이
`승인 행이 0개다` 로 죽었다 — c3 가 executor 가 아니라 **다리**에 매달려 있다는 뜻이다.

⚠️ 나머지 빨간 것 넷은 이번 변경의 **당연한 그림자**였다: 시드 검사 이름을 바꾸면서
면제 목록(`_ABSENCE_CHECKS`)이 낡았고, 시드에 새 단계(`trigger_agent_run`)가 생기면서
유닛 테스트의 스텁 접두사 목록이 낡았다. 후자는 그 파일이 **이미 예고해 둔 실패**였다
(`purge_*` 때 같은 일을 겪고 적어 뒀다) — 스텁이 낡으면 유닛 테스트가 실 API 를 찔러
**시연 DB 를 건드린다.**

📋 **최종 clean full run**: `5226 passed · 1 failed · 23 skipped` (17:41). 남은 하나는
캡처 신선도(`test_demo_capture_freshness`)로, 셸을 만졌으니 그림 30장을 다시 찍으라는
뜻이다 — 코드 결함이 아니라 **문서 재생성 지시**다.

#### 7.2 🔴 리셋이 **자기가 살린 승인을 고아로 만들고 있었다**

시연 DB 를 확인하다 `pending` 승인이 **2행**인데 살아 있는 run 은 1건인 것을 봤다.
`cancel_abandoned_runs` 의 두 문장이 서로를 무효로 만들고 있었다:

| 순서 | 문장 | 결과 |
|---|---|---|
| ① | `waiting_approval` run 의 승인은 **닫지 않는다** | 승인 행이 산다 |
| ② | 열린 상태의 run 을 **전부 취소**한다(`waiting_approval` 포함) | 그 run 이 죽는다 |

⚠️ 남은 승인은 **화면에 안 보인다** — 검토함 조인이 `run.status='waiting_approval'` 이라
취소된 run 의 승인은 조용히 사라진다. 그래서 이 누수는 화면을 아무리 봐도 발견되지
않고 표에서만 자란다.

🔒 고친 형태: **살릴 조건을 행동으로 적는다** — *지금 사람이 누를 수 있는가*(= 대기
중인 승인이 달려 있는가). 시드가 만든 것인지로 가르지 않는다(그러면 리셋이 시드의
내부 사정을 알아야 하고, 키가 바뀌면 조용히 낡는다). 승인 행이 **없는**
`waiting_approval` 은 계속 취소한다 — 그것이야말로 리셋이 잡으려던 잔여물이다.

✅ 실측(시연 DB): 고치기 전 `버려진 실행 1건 취소`(= 시연의 에이전트 요청이 사라진다),
고친 뒤 `버려진 실행 0건 · 딸린 승인 요청 1건 닫았다`. 뮤테이션으로 양방향 확인.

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
  - [x] 8.4b 관측 투영 호출(Phase 5) — `seed_agent_observations` 가 main() 맨 끝에서 돈다
  - [ ] 8.4b-2 ⚠️ `manual_checks` 는 **수성점 5행뿐**이다(실측). 나머지 11곳은 0행이라
        기준을 주지 않았다 — 그 매장들도 판정 대상으로 만들려면 **직원 멤버십부터** 필요하다
        (`_require_store_access` · `_membership_role`). 지금 멤버십은 수성점에만 7건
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
- 갈래 B — Phase 5: **100%** · 6: **100%** · 7: **100%**
- 공통 — Phase 8: 0%
- **Overall: 11%** (9 Phase 중 1)

---

## 9. 🔴 시연 데이터는 **내가 만든다** (사용자 지시 2026-08-25)

> *"우리 시연에 필요한 데이터들은 너가 만들어서 넣어줘야해 이부분 잊지말고"*

D-2(점검 기준 문장)를 사용자 대기에서 **내 작업으로 옮긴다.** 기준·직원·점검 기록·관측
문서 전부 내가 쓴다. 아래가 그 인벤토리다 — **실측 행수**(2026-08-25)와 함께.

### 9.1 현재 상태 — 무엇이 비어 있나

**재측정 2026-08-26** (`storeos_dev`). 08-25 대비 바뀐 칸을 함께 적는다 — 선행 세션이
여섯 줄을 닫았고, **남은 것은 넷**이다.

| 테이블 | 08-25 | **08-26** | 누가 쓰나 | 시연에 필요한 이유 |
|---|---:|---:|---|---|
| `stores` | 12 | 12 | ✅ 시드 | 전 표면 |
| `sales` | 84 | **590** | ✅ 시드 | 마진·매출 |
| `menu_costs` | 1곳 | **2곳**(40행) | ⚠️ 시드 | 🔴 **아래 9.2 · Phase A0** |
| `manager_cases` | 3 | 3 | ✅ 시드 | 브리핑·케이스 상세 |
| `pending_writes` | 2 | 2 | ✅ 시드 | 승인함 |
| `grants_catalog` | 3 | 3 | ✅ 시드 | F06 공고 |
| `watch_source_health` | 1 | 1 | 내가 넣음 | 수집 신선도(없으면 "확인 불가") |
| `tenant_memberships` | 1 | **7** | ✅ PLAN_57 | 매장 범위 인가 |
| `manual_checks` | 0 | ✅ **5** | ✅ PLAN_57 (제품 경로) | exe01 의 판단 대상 |
| `manual_check_judgments` | — | ✅ **5** | ✅ PLAN_57 | 점주 판정 이력 |
| `staff` | 0 | ✅ **6** | ✅ PLAN_57 | 재제출을 **누구에게** |
| `attendance_records` | 0 | ✅ **7** | ✅ PLAN_57 | peo02(선택) |
| `staff_tasks` | — | ✅ **5** | ✅ PLAN_57 (자동배정) | 업무 지시 |
| `graph_runs` | 0 | **29** | ✅ 로컬 생산자 | peo01 25 취소 · **mon03 3 완주** |
| **`agent_store`** | **0** | **0** | ❌ **없음** | 🔴 갈래 B 의 사실 입력 (갈래 A 는 §R-3 로 무관) |
| **`proactive_service_principals`** | **0** | **0** | ❌ 없음 | 자동화 run 생성 주체 |
| **`automation_registry`** | **0** | **0** | ❌ 없음 | exe01 run 을 만드는 등록부 |
| `shifts` | — | **0** | ❌ 없음 | 근무표(선택 — 시연 대본 밖) |

🔒 **`menu_costs` 40행은 "채워졌다"가 아니다.** 수성점 26 · 칠곡점 7 이고 **나머지 10곳이
0** 이다. 행수 총계만 보면 늘어난 것처럼 읽히는 자리다 — 그래서 §9.1 은 총계가 아니라
**매장 커버리지**로 센다.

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

## 9.4b ✅ 시연 출발 상태는 **바뀌지 않았다** — 예측을 실측이 뒤집었다 (2026-08-26)

> 🔴 이 절은 처음에 *"`자동 처리 중` 이 이제 1 이다 · 대본 판단이 필요하다"* 로 적혀
> 있었다. **틀렸다.** 갈래 B 를 끝낸 뒤 브리핑을 실제로 불러 보니 그대로 `0` 이다.
> 예측을 적어 두고 재지 않았던 것이라, 아래를 측정으로 갈아 끼운다.

**실측** (`GET /v1/manager/briefings/today`, 시연 DB, run 이 승인 대기 중인 상태):

```
in_progress_items : 0        decision_items : 3
source_freshness  : fresh    store_count    : 12
```

대본(`11_시연_시나리오` §S1)이 정한 **`지금 볼 일 3 · 자동 처리 중 0 · 관리 매장 12`**
와 정확히 같다. **대본을 고칠 이유가 없다.**

#### 왜 0 인가 — 우연이 아니라 설계다

브리핑의 run 질의가 승인 대기 중인 run 을 **명시적으로 제외**한다:

```sql
AND NOT EXISTS (SELECT 1 FROM approval_requests pending
                WHERE pending.run_id = run.run_id AND pending.status = 'pending')
```

`waiting_approval` 은 `_ACTIVE_RUN_STATES` 에 **들어 있다**. 그러니 제외 절이 없으면
`자동 처리 중 1` 이 맞다. 뜻은 이렇다 — **같은 일이 두 곳에 동시에 뜨지 않는다.**
사람을 기다리는 일은 *"자동으로 처리 중"* 이 아니라 **검토함**에 있다.

🥇 그래서 이것은 Phase 7 의 **결과**이기도 하다. 다리가 없던 동안에는 승인 행이 0행이라
그 run 이 제외 절을 통과해 `자동 처리 중 1` 로 떴을 것이다 — 화면이 *"에이전트가 알아서
하고 있습니다"* 라고 말하는데 실제로는 **아무도 오지 않는 대기**였다. 승인 행을 만드는
일이 곧 화면을 정직하게 만드는 일이었다.

#### 연쇄로 낡는 것 — **한 줄뿐이다**

| spec | 지금 단언 | 상태 |
|---|---|---|
| `01-briefing.spec.ts` `S1-⑤` | *"지금 처리 중인 일은 없습니다."* | ✅ **여전히 참** |
| `03-approvals.spec.ts` `S3-②` | 채택 버튼 수 == 제안 수 | ✅ **여전히 참** — 아래 |

✅ **`pnpm run e2e:demo` 실측: 133 passed, 0 failed.** 낡은 spec 은 **하나도 없었다.**
S3-② 가 위험해 보였던 이유는 검토함이 3줄이 되기 때문인데, 그 셋째 줄은 제안이 아니라
run 이라 *"제안 채택 (실행 없음)"* 버튼을 **달지 않는다** — 선택자가 이미 종류로
갈라져 있었다.

⚠️ 나는 이 표를 **재기 전에** 위험으로 적었다. 두 줄 다 예측이 빗나갔다 — 스위트를
돌리는 것이 예측보다 싸다.

실측 검토함:

```
proposal | product_proposal | 수성점 | 우유 발주 단가 조정 제안 …
proposal | product_proposal | 수성점 | 재방문 쿠폰 발송 제안 …
run      | runtime_approval | 수성점 | 오늘(8/26) 점검 항목 중 마감 점검 미제출분 …
```

🔒 세 번째 줄은 **잔여물이 아니라 제품 동작**이다. `reset_demo_runs.py` 로 지울 것이
아니라 spec 이 그것을 세는 방법을 바꿔야 한다(제안만 세거나, 셋을 다 세거나).
`e2e:demo` 는 CI 에 없어 **손으로 부르지 않으면 조용하다** —
[[redesign-goes-stale-in-three-suites]].

#### 출발 상태를 만드는 순서 (그대로 둔다)

시드가 run 생성 + tick 까지 한다. 시연 시작 시 검토함에 에이전트 요청이 **이미** 있고,
브리핑 첫 화면은 대본 그대로다. 라이브로 돌리고 싶으면 시드 호출 순서만 바꾸면 된다
(`trigger_agent_run` 의 tick 단계를 빼면 run 이 `created` 로 남는다) — 다만 그때는
승인 행이 없어 위 제외 절이 풀리고 **`자동 처리 중 1` 이 된다.** 즉 출발 상태를
`0` 으로 두려면 **tick 까지 하는 지금 순서가 맞다.**

## 9.4d 🔴 캡처를 **눈으로 열자** 은어 둘과 **공허한 검사 셋**이 나왔다 (2026-08-26)

전 스위트가 초록인 상태에서 시연 캡처 `25_승인_검토함.png` 을 열어 봤다. 에이전트가
만든 행이 `대상` 칸에 **`agent_execute`**, `결정 권한` 칸에 **`store_mgr`** 을 그대로
찍고 있었다 — 시연에서 가장 중요한 한 줄이다.

#### 왜 새는가 — 한 칸에 **두 어휘**가 들어온다

| 칸 | 번역기가 아는 어휘 | 실행 승인이 보내는 값 |
|---|---|---|
| `대상` | 제안의 표면 키(`orders`) | **도구 이름**(`agent_execute`) |
| `결정 권한` | 제품 역할(`store_manager`) | **커널 RBAC**(`store_mgr`) |

🔒 둘째가 특히 고약하다 — 맵에 `store_manager` 가 **있어서** 코드를 봐도 *"번역은 되고
있다"* 로 읽힌다. 있는데 한 번도 맞지 않는 열쇠였다([[existence-check-is-not-correctness]]).
이 레포의 관용인 fail-open(`map[value] ?? value`)은 새 백엔드 값을 **언제나 원문으로
한 번** 흘린다.

#### 🔴 그리고 뮤테이션이 진짜 결함을 꺼냈다

고친 뒤 되돌려 놓고 스위트를 돌렸는데 **초록이었다.** NO SIGNAL 은 "못 잡았다" 가 아니라
"안 돌았다" 다([[mutation-instrument-lies]]). 파고들자 렌더 증거 문구가 셋이나
**자기가 증명해야 할 것에 먹혀 있었다**:

| 화면 | 증거 문구였던 것 | 왜 공허했나 | 바꾼 것 |
|---|---|---|---|
| `approvals` | `검토 대기` | 로딩 문구가 *"**검토 대기** 항목을 불러오는 중입니다"* | `결정 권한` |
| `store` | `매장` | 그 화면의 **`AppShell title`** 이자 네비 이름 | `사용 가능` |
| `notifications` | `알림함` | 같은 형태 — 셸 제목 | `상태 근거` |

⚠️ **그 뒤의 은어·가독성 검사는 전부 스켈레톤을 쟀다.** 빈 화면에는 결함이 없으므로
세 화면은 사실상 검사 밖이었다. 다른 항목들에는 *"셸 제목이 아니라 본문을 고른다"* 는
주석이 셋이나 붙어 있었는데, 규칙이 **주석으로만** 있어서 세 줄이 조용히 빠져나갔다
([[prose-rule-is-not-a-guard]]).

#### 고친 형태 — 규칙을 집행기로

| 센서 | 무엇을 막나 |
|---|---|
| `05-no-jargon` 의 `SNAKE_IDENTIFIER` | 영문 스네이크가 화면에 뜨는 첫 순간(양성 대조는 **캡처에서 실제로 본 두 값**) |
| `00-preflight` 로딩 그림자 센서 | 증거 문구 ⊂ 로딩 문구 |
| `00-preflight` 셸 제목 센서 | 증거 문구 == 그 화면의 `AppShell title` |

✅ 실측: 두 그림자 검사 모두 **0건**, 세 화면 모두 자료가 실린 상태에서 은어 0건
(`/notifications` 카드 3 · `/notifications/approvals` 행 3 · `/store` 10줄).

## 9.4c 🔵 곁에서 찾은 것 — `/tick` 은 **항상 500** 이다 (내 결함 아님)

골든 평가가 매 tick 예외를 던진다. 하드코딩된 한 줄이다:

```python
raise RuntimeError("golden runtime requires an injected runtime factory")
# PLAN_44 Phase 3: … PLAN_45 배선 전까지 주입된 factory만 지원한다.
```

**PLAN_45 는 2026-08-14 에 끝났다.** 이번 세션에서 만난 **세 번째** "PLAN_45 잔여" 다
(`build_automation_event_worker` · 집행 매핑 · 이것). 낡은 주석이 미구현을 정책처럼
보이게 한다([[red-gate-hides-defects]]).

⚠️ 게다가 응답은 `golden_eval_configured: true` 라고 보고한다 — 조립이 불가능한데
**구성됐다고 말한다.** `golden_configured` 계산이 factory 유무를 조건에 넣지 않는다
(`composition.py`: `artifacts is not None and (drive is None or factory is not None)`).

🔒 **임의로 고치지 않았다.** 평가·승격 게이트는 PLAN_11 이 소유하고, "평가를 건너뛰게
만드는 변경" 은 출시 게이트의 의미를 바꾼다. 대신 시드가 **HTTP 상태가 아니라 결과로**
판정하도록 갈랐다(`_tick_once` · `_non_golden_tick_errors`) — 골든 평가 외의 오류는
여전히 시드를 빨갛게 만든다.

👉 **판단 필요**: ① factory 를 배선한다(진짜 수정) ② `golden_configured` 를 정직하게
만들어 건너뛴다(작지만 평가가 안 도는 것을 공식화한다) ③ 그대로 둔다.

## 9.5 사람이 해야 하는 것 (내가 대신 못 한다)

| # | 무엇 | 왜 사람인가 | 막는 것 |
|---|---|---|---|
| **D-1** | ~~`자동 처리 중` 을 0 으로 볼지~~ → **실측으로 해소**(§9.4b: 0 이다) · 남은 것은 §9.3-3 **시드 케이스를 걷어낼지** | 어느 것을 에이전트가 찾은 것으로 보여 줄지는 제품 서사의 문제다 | Phase 8 전체 |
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
