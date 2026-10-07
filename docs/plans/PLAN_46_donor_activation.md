# Implementation Plan: 도너 활성화 (Donor Activation)

**Status**: In Progress
**Started**: 2026-08-15
**Last Updated**: 2026-08-15
**선행**: `PLAN_45_donor_transplant.md` (~96%)

**착수 순서 결정 (2026-08-15)**: **P0 안전결함 먼저** — Phase 1→2→3. PLAN_45는 96%에서
잠시 멈춘다. 근거: 지금 도는 MON-03가 근거 검증 없이 판정하고, 낸 알림은 stdout으로
사라진다. 파일럿 전에 닫아야 할 구멍이지 이식 완료 선언보다 뒤에 둘 것이 아니다.

**CRITICAL INSTRUCTIONS**: 각 Phase 완료 후 ①체크박스 갱신 ②품질게이트 명령 실행
③전 항목 통과 확인 ④"Last Updated" 갱신 ⑤Notes에 학습 기록 ⑥그 다음 Phase 진행.
게이트를 건너뛰거나 실패를 안고 진행하지 않는다.

---

## Overview

### 왜 이 PLAN이 필요한가

PLAN_45가 도너 엔진 94파일을 골격 위에 착지시켰다. 그런데 **착지 ≠ 활성화**다.
2026-08-15 전수 조사 결과:

- 도너 모듈 **107개 중 53개(50%)가 production에서 도달 불가**
- 그중 **두 개는 안전 속성을 꺼놓은 채로 도달 가능**하다 — 근거 대조(환각 게이트)와
  알림 발신이 도너 **dev 스텁**으로 돌고 있다

이 PLAN은 (1) 꺼져 있는 안전 속성을 켜고, (2) 재발을 코드로 막고, (3) 죽은 자산을
처분하고, (4) 그 과정에서 드러난 계약 충돌 두 건을 정리한다.

### 조사 방법 (재현 가능)

`composition.py`가 도너 트리로 들어가는 **유일한 문**이다(import 8개). 그 8개를
진입점으로 AST 전이 폐포를 계산해 도달/미도달을 갈랐다. 스크립트는 Phase 1에서
`test/harness/`의 상시 센서로 승격한다 — 일회성 조사로 끝내면 다시 썩는다.

### Success Criteria

- [x] ✅ production 조립이 도너 dev 스텁으로 떨어지면 **테스트가 실패**한다
      (`test/harness/test_agent_container_wiring.py` — 회귀가드로 상시 GREEN)
- [x] ✅ MON-03 판정이 근거 대조를 실제로 통과해야 알림이 된다
      (`AlwaysGrounded` 제거 + 실 review 슬롯 배선. 실측은 아래 참조)
- [x] ✅ 알림이 stdout이 아니라 인앱 직접전달 또는 outbox로 간다 (`ConsoleNotifier` 제거)
- [x] ✅ 도너 미도달 모듈이 **의도된 목록**과 일치한다
      (`test/harness/test_donor_reachability.py` — 양방향 대조)
- [x] ✅ `PLAN_45` Phase 3.5b·C2 최종 게이트 통과 — C2는 2026-08-15 실 DeepSeek로 실증
      (`test/e2e/agents/test_gateway_tool_calls_live.py`)
  - ⚠️ 다만 C2가 덮는 칸은 **한 턴**이다. 두 번째 턴은 F-13(Phase 9)이 따로 닫았다 —
        게이트를 세울 때 그 게이트가 덮지 **않는** 칸도 함께 적어야 한다는 교훈

---

## 조사 결과 (Findings)

### 🔴 P0 — production에서 안전 속성이 꺼져 있다

#### F-1. 근거 대조(환각 게이트)가 무력화돼 있다

```
composition.py:1921  build_container(store=store)          ← grounding= 미주입
container.py:128     grounding if ... else AlwaysGrounded() ← 스텁으로 낙하
grounding.py:26      def is_grounded(...): return True      ← 무조건 통과
dispose_judgment.py:101  if not self._grounding.is_grounded(...)  ← 여기서 쓴다
```

`AlwaysGrounded`의 docstring이 스스로 말한다: *"이것이 켜져 있는 동안 근거 축은
'evidence가 비었는가'만 본다. claim이 원문에서 따라오는지는 검사되지 않는다."*

MON-03 지시문은 *"근거는 조회한 공고에서 인용하고, 지어내지 마십시오"* 라고 말하지만,
**지어냈는지 검사하는 축이 production에 없다.** 실 구현 `ModelGrounding`과 빌더
`build_model_grounding`은 존재한다. 꽂히지 않았을 뿐이다.

⚠️ **그런데 그대로 꽂으면 안 된다** — 두 가지 장애물이 있다:

1. `build_model_grounding`은 도너 `resolve_chat_model`(= `init_chat_model` 직행)을 쓴다.
   그대로 쓰면 **ModelGateway를 우회**한다(privacy·예산·감사 없음).
   → `GatewayBoundModelFactory`로 꽂아야 한다.
2. **정책이 모델을 하나만 허용한다.** `static_policy_provider.py:104`가
   `allowed_models=(model,)`이고, `gateway.py:1117`이 `model_route=="identity"`일 때
   `selected_model != identity_model`을 BLOCK한다. 반면 도너 설계는 review ≠ analyst를
   요구하고 `Settings._reviewer_must_be_independent`가 그것을 강제한다.
   → **골격의 "run 하나 = 모델 하나" 불변식과 도너의 "검토자는 달라야 한다" 불변식이
   충돌한다.** 둘 다 옳고, 독립적으로 설계됐을 뿐이다.

   ✅ **선례가 있다**: `model_route: Literal["identity", "embedding"]`
   (`model_gateway.py:91`). `embedding`은 이미 **별도 frozen 슬롯**으로
   `policy.embedding_model`/`embedding_provider`를 쓴다(`gateway.py:1119-1125`).
   세 번째 라우트 `"review"`를 같은 모양으로 추가하면 된다 — 발명이 아니라 선례 확장.

#### F-2. 알림이 outbox가 아니라 stdout으로 나간다

```
composition.py:1921  build_container(store=store)          ← notifier= 미주입
container.py:129     notifier if ... else ConsoleNotifier() ← 스텁으로 낙하
notifier.py:41       print(line, file=stream)               ← 표준출력
```

Phase 2에서 만든 `notifier_seam.ChannelBoundNotifier`(인앱 직접전달 / 그 외 outbox)는
**production 참조 0**이다. 테스트에만 있다.

그리고 `instructions.py:43`의 주석이 **사실과 다르다**:

> "`emit_signal`은 도너 `ReviewGate`가 게이트하고 골격 `notifier_seam`이 인앱 외 채널을
> outbox로 돌린다. 즉 이 지시로 에이전트가 알림을 '낸다'고 해도 바로 발송되지 않고
> **검토함에 쌓인다** — 제품 표면의 실행승인 fail-closed 방침 그대로다."

검토함에 쌓이지 않는다. stdout으로 나가고 사라진다. **주석이 존재하지 않는 안전
속성을 주장하고 있다** — 코드보다 주석이 위험하다.

⚠️ **더 깊다 — 인앱 채널 자체가 조립된 적이 없다.** `InAppNotifyDriver`
(`drivers/notify.py:49`)는 골격 자산인데 `src/` 전체에서 **생성 지점 0**이다(실측).
즉 F-2는 "도너를 접합부에 연결" 문제가 아니라, **알림 발신 경로 전체가 production에
존재하지 않는다**는 문제다. 도너 스텁이 그 부재를 가리고 있었다 — `print()`가
아무 에러도 내지 않으므로.

#### F-3. 뿌리는 하나다 — 컨테이너 기본값 낙하

`build_container`는 포트 **10개가 전부 optional**이고 기본값이 도너 dev 구현이다.
production은 `store` **하나만** 넘긴다.

| 포트 | 미주입 시 | production 영향 |
|---|---|---|
| `store` | `InMemoryStore()` | ✅ **이미 시정됨**(PLAN_45 Phase 5) |
| `grounding` | `AlwaysGrounded()` | 🔴 **F-1** |
| `notifier` | `ConsoleNotifier()` | 🔴 **F-2** |
| `ledger`·`profiles`·`similarity`·`budget` | `Store*(store)` | store가 실 PG라 OK |
| `clock`·`case_ids`·`settings` | 실 구현 | OK |

`InMemoryStore` 결함이 **세 번째 사례**였다. 개별 시정으로는 네 번째가 온다.
**부류를 코드로 막아야 한다.**

---

### 🔴 P0-B — 모델 경계에서 도구 호출·구조화 출력이 **끊겨 있다** (2026-08-15 조사)

> 계기: "structural output parser가 langgraph에 있으니 관련 문제가 있는지 보라"는 지시.
> 확인해 보니 **있다.** 그리고 앞선 P0들보다 무겁다 — 안전 속성이 꺼진 게 아니라
> **ReAct 루프 자체가 성립하지 않는다.**

#### F-11. 실 provider는 도구 호출을 **돌려줄 수 없다** — 채널이 없다

`ModelResult.tool_calls`(PLAN_45 Phase 3.1에서 연 채널)를 **production 코드 중 아무도 채우지 않는다.**

```
grep -rn "ModelToolCall(" src/  →  0건
grep -rn "ModelToolCall(" test/ →  7건 (전부 fake)
```

경로를 끝까지 따라가면 네 지점에서 끊긴다:

| # | 지점 | 실측 |
|---|---|---|
| 1 | `model_seam.py:_messages_payload` | 도구를 **이름만** 싣는다 — `[t.name for t in tools]`. 스키마(파라미터)가 사라진다 |
| 2 | `openai_provider.py:_to_messages` | payload에서 `{role, content}`만 뽑는다. `tools` 키는 **읽히지도 않는다** |
| 3 | `deepseek_provider.py:provider` | `client.invoke(messages, **options)` — `bind_tools`도 `tools=`도 없다 |
| 4 | 같은 함수 반환 | `tuple[str, ModelUsage]` — 2-튜플. 게이트웨이가 받는 3-튜플 형태를 **쓰지 않는다** |

`_text(response)`가 `response.content`만 꺼내므로, 설령 모델이 도구 호출을 냈어도 버려진다.

**결과**: 실 DeepSeek 경로에서 `tool_calls`는 **항상 `()`**다.
`GatewayBoundModel._generate`는 `AIMessage(content=..., tool_calls=[])`를 만들고,
ReAct 루프는 "도구를 안 부르겠다"로 읽는다. **온라인 에이전트의 툴이 한 번도 발화하지 않는다.**

`model_seam.py`의 `bind_tools` docstring은 "바인딩은 payload에 도구 스키마를 싣기만 하고"라고
적혀 있는데 — **싣는 건 이름뿐이다.** 주석이 코드보다 앞서 있었다.

#### F-12. `response_format`은 payload에 **실리지 않는다** — 재현 완료

`analyst.py:98`·`searcher.py:76`이 `"response_format": <JSON Schema>`를 선언한다.
deepagents 0.7.5 → langchain 1.3.15 `create_agent`는 이것을 `AutoStrategy`로 감싸고,
모델 `profile`에 native structured output이 없으면 **`ToolStrategy`로 내려간다**
(`langchain/agents/factory.py:579-582`, `:1353-1363`).

`GatewayBoundModel`에는 `profile`이 없다(`BaseChatModel`에 그런 속성 자체가 없다 — 실측).
그래서 **항상 `ToolStrategy`** = 스키마를 합성 툴로 바꿔 **도구 호출로 받는 방식**.
그런데 도구 호출 채널이 F-11로 끊겨 있다.

**재현**(fake 게이트웨이 + 실 `create_agent`, 스크래치패드 `repro_structured.py`):

```
[gateway] payload keys: ['messages', 'tools']
[gateway] tools in payload: ['response_format_19f8']   ← 이름만. 스키마 없음
[gateway] response_format in payload: False            ← 스키마가 아예 안 실림
[gateway] output_schema_ref: None
... (동일 호출 반복) ...
langgraph.errors.GraphRecursionError: Recursion limit of 9999 reached
                                       without hitting a stop condition
structured_response present: False
```

모델이 "완벽한 정답 JSON"을 **텍스트로** 돌려줘도 마찬가지다 — `ToolStrategy`는 텍스트를
읽지 않고 합성 툴의 호출을 기다린다. 그래서 **수렴하지 않고 같은 호출을 반복한다.**

> ⚠️ 위 9999는 `create_agent` 맨몸 기본값이다. **production은 60**
> (`tick_driver.py:_RECURSION_LIMIT`)이고 `ModelCallBudget`이 **24**에서 먼저 끊는다
> (`apps.py:DEFAULT_MAX_MODEL_CALLS`). 즉 폭주는 아니다 —
> **한 run이 24회 헛돌고 실패로 끝난다.** 상한이 있는 것과 동작하는 것은 다르다.

#### F-13. 왜 테스트가 안 잡았나 — 접합부 양쪽 규칙의 세 번째 재발

`test/unit/agents/test_model_seam.py`·`test/unit/model/test_model_tool_calls.py`는
`ModelToolCall`을 **직접 만들어** 게이트웨이에 주입한다. 그 채널의 **하류**(seam → ReAct)는
검증되지만 **상류**(실 provider → 채널)는 아무도 검증하지 않는다.

`[[seam-verification-both-sides]]`가 말하던 바로 그 형태다 —
**fake로 통과한 접합은 접합이 아니다.** 이번이 세 번째다(PLAN_45에서 두 번).

#### F-14. 활성 폭발 반경 — 지금 어디가 죽어 있나

| 소비자 | 도달성 | 상태 |
|---|---|---|
| **`build_patrol_agent`** — `composition.py:2055`가 부르는 실 경로. `tools=patrol_tools(container)` = `online_tools` + `draft` | ✅ **도달** | 🔴 **툴이 발화하지 않는다** |
| `build_concierge_agent` (execute + HITL) | ❌ 미도달 | 🟠 컷오버 대기(PLAN_45 3.5). 켜면 같은 결함을 물려받는다 |
| `analyst` / `searcher` subagent (`response_format`) | ❌ 미도달 | 🟠 **잠복** — Phase 6.1이 배선하는 순간 터진다 |

`analyst.py`·`searcher.py`는 도달성 센서에서 `_SEARCH_AXIS`(Phase 6.1, 5.3 종속)로 잡혀 있다.
**즉 F-12는 지금 터지지 않았고, 우리가 밟으려는 바로 그 길 위에 있다.**
Phase 6.1(살리기로 승인됨) 전에 F-11이 해결돼야 한다 — 순서가 강제된다.

---

### 🟡 P1 — 배선 미완 (PLAN_45 기지의 잔여)

| # | 항목 | 상태 |
|---|---|---|
| F-4 | `PostgresResearchReadyCases` | 구현·테스트 완료, **미커밋** |
| F-5 | 착수 계기 → 생산자 호출부 | tick에 없음 |
| F-6 | `run_draft` → 도너 그래프 | 미연결 |
| F-7 | C2 관측 18 | PLAN_45 최종 게이트 |

✅ **F06 처분은 해결됐다** — PLAN_45 §7 미결의 "도너가 동형 행 생산 vs 스키마 개정"에서
`DossierResearchProducer`가 **①(동형 행 생산)**으로 답했다. 미결에서 내린다.

---

### 🟠 P2 — 도너 자산 50%가 죽어 있다 (53/107)

세 묶음으로 갈린다. **성격이 달라 처분도 달라야 한다.**

#### (a) 의도된 대기 — 처분 불필요

| 모듈 | 왜 미도달인가 |
|---|---|
| `executor_seam` · `tools/execute` | patrol에 execute 툴이 **없다**(설계상 정상, `apps.py`). concierge 전용 |
| `mcp_seam` · `mcp/{server,handlers}` · `mcp_client` | PLAN_45 Phase 5 소유 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| `dossier_*` · `deep_agent_jobs` | Phase 3.5b 진행 중(본 PLAN Phase 5) |

#### (b) 검색·subagent 축 — **판정 필요**

`search_seam` · `external/{tavily_searcher,search_cache}` (`search_cache` 는 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) · `tools/search` ·
`middleware/{query_masking,search_budget,source_tier}` · `subagents/{analyst,searcher}` ·
`domain/agents/interfaces/search` · `value_objects/{search_budget,search_result,source_tier}`

patrol에 검색 툴이 없고 subagent도 넘기지 않아 전부 dead.
✅ 좋은 소식: **게이트 밖 외부 검색이 production에 없다.**
⚠️ 이 축을 켜는 것은 PLAN_45 5.3(인가 모델) 판정에 종속된다 — 켜는 순간
`ToolPolicyGateway` 밖의 외부 호출이 생긴다.

#### (c) 소스 헬스·변화감지 축 — **판정 필요. 소견: 살려야 한다**

`application/agents/use_cases/{detect_changes,check_source_health,refresh_criteria,review_metrics}` (이 중 `refresh_criteria`, `review_metrics` 는 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
· `domain/agents/interfaces/{watcher,criteria,audit}` (이 중 `criteria`, `audit` 는 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
· `value_objects/{detection,source_health,criteria_feedback,metrics}` (이 중 `criteria_feedback`, `metrics` 는 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
· `persistence/audit_repo` (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)

⚠️ **`infrastructure/agents/batch/`는 `__init__.py`만 있고 비어 있다** — 러너가
착지하지 않았다. 도메인·유스케이스만 있고 구동체가 없다.

**왜 중요한가.** `detect_changes` docstring:
> *"성공할 때마다 소스별 성공 시각을 남긴다. 이것이 '3주 멈춤'과 '공고 없음'을 가른다"*

MON-03 지시문은 *"결과가 비어도 '없다'고 단정하지 마십시오 — best_effort 검색이라
없음을 증명하지 못합니다"* 라고 말한다. **그 문장을 코드로 뒷받침하는 유일한 축이
이것이다.** 지금은 지시문(프롬프트)에만 있다 —
AGENTS.md의 *"권한·격리·룰엔진은 프롬프트가 아니라 코드/테스트로 강제"* 원칙에 어긋난다.

---

### 🔵 P3 — 출처·설정

| # | 항목 | 실측 |
|---|---|---|
| F-8 | **도너 출처·라이선스 표기 0** | `src/{domain,application,infrastructure}/agents/` 94파일에 LICENSE·NOTICE·출처 기록 없음 |
| F-9 | **`Settings`가 두 번째 설정 출처** | `env_file=".env"`, `STORE_OS_*`. 모델 문자열이 여기서 온다. 골격은 `PolicySnapshot.allowed_models`/`model_policy_version`으로 모델을 통제 — **두 출처가 어긋날 수 있다**. DSN은 의도적으로 착지 안 시켰는데 모델 문자열은 남았다 |
| F-10 | zip 동봉 `.env` | ✅ 레포에 없음(`git ls-files` 0건, 작업트리 부재). 원본 zip 측 회수 판단만 남음 |

---

## Architecture Decisions

### Layer Mapping

| Layer | 컴포넌트 | 책임 |
|---|---|---|
| Domain | `model_gateway.py` `model_route` 리터럴 확장 | 모델 라우트 계약 |
| Domain | `PolicySnapshot.review_model`/`review_provider` | frozen review 슬롯 |
| Application | (변경 없음) | — |
| Infrastructure | `composition.py` 컨테이너 조립, `gateway.py` 라우트 분기, 정책 provider 2종 | 배선·집행 |
| Test/harness | 도달성 센서, 컨테이너 기본값 센서 | 재발 방지 |

### Key Decisions

| 결정 | 근거 | 트레이드오프 |
|---|---|---|
| review 모델을 **세 번째 `model_route`**로 | `embedding`이 이미 같은 모양의 별도 frozen 슬롯. 발명이 아니라 선례 확장 | `PolicySnapshot`에 필드 2개 추가 — 계약 변경이라 §5 단일 PR 동기화 |
| 컨테이너 기본값을 **introspection 센서**로 막음 | 알려진 스텁 이름 목록은 새 스텁을 못 잡는다. 파라미터 집합 대조는 잡는다 | 도너가 포트를 추가하면 센서가 빨개짐 — **의도한 바** |
| 도달성 스크립트를 **상시 센서로 승격** | 일회성 조사는 다시 썩는다. 미러 센서와 같은 사상 | 의도된 미도달 목록을 유지보수해야 함 |
| grounding/notifier를 **run별로** 조립 | 둘 다 `ctx`(frozen identity)를 요구. 컨테이너는 이미 `driver()` 안에서 run마다 만들어진다 | 없음 — 현 구조 그대로 |

---

## Test Strategy

**TDD**: 센서를 **먼저** 쓴다. Phase 1의 센서는 Phase 2·3이 끝나야 GREEN이 된다 —
그것이 RED의 정의다.

| 유형 | 대상 | 목표 |
|---|---|---|
| harness 센서 | 도달성·컨테이너 기본값 | 상시 GREEN(마커 없음) |
| unit | review 라우트 분기, render 매퍼 | ≥90% |
| integration (실 PG) | 알림 outbox 적재, 근거 대조 차단 | 핵심 경로 |
| security | 근거 미달 claim이 알림이 되지 않음 · 알림이 tenant를 넘지 않음 | 위반 0 |
| e2e | MON-03 전 루프(C2 관측 18) | PLAN_45 최종 게이트 |

**뮤테이션 검증 필수** — 각 Phase에서 재작성 → GREEN → 뮤테이션 검출 실증 → 커밋.
뮤테이션이 **통과하면 테스트를 의심한다**(코드가 아니라).

---

## Implementation Phases

### Phase 1: 결함 센서 (RED)
**Goal**: 지금 틀린 것이 테스트로 드러난다
**Status**: ✅ **Complete (2026-08-15)** — `a156e23`

#### RED
- [x] 1.1 도달성 센서 — `test/harness/test_donor_reachability.py` (상시 GREEN, 4건)
  - `composition.py`의 도너 import를 진입점으로 AST 전이 폐포 계산
  - 미도달 집합 == 의도 목록을 **양방향** 대조(새 dead code · 배선 완료 둘 다 실패)
  - 53개를 (a)컷오버·(b)검색축·(c)소스헬스축·(d)패키지 표식·(e)🔴P0로 분류하고
    각 항목에 소유 PLAN 기록. 사유 없는 등록을 별도 테스트가 차단
  - 문이 늘어나는 것도 차단(조립은 composition root의 몫)
- [x] 1.2 컨테이너 배선 센서 — `test/harness/test_agent_container_wiring.py` (**RED 2건**)
  - `inspect.signature(build_container)`의 optional 파라미터 ⊆ production 명시 주입 키(AST)
  - 실측 미주입 **8개**, 그중 dev 스텁 2개(`grounding`·`notifier`)
  - `settings` 면제 — 사유·소유(F-9/Phase 6.5) 기록. 면제 목록 노후화도 테스트가 차단

#### Quality Gate
- [x] 센서가 현 결함을 정확히 지목하며 실패한다(다른 이유가 아니다)
- [x] `ruff check` · `ruff format --check` 통과
- [x] harness 33건 = 31 passed + 2 skipped(`awaiting_impl`)
- [x] `TESTING.md`·`AGENTS.md`의 "활성 RED 0개" → 2개 갱신

> **결정**: harness 센서는 상시 GREEN이 관례라(HARNESS_PROTOCOL §2) RED 2건에
> `awaiting_impl` 마커를 달았다. **결함이 숨지는 않는다** — 도달성 센서가 둘을 🔴로
> 등록하고 그 표시를 지우지 못하게 하는 테스트가 상시 GREEN이다. 배선 대신 재분류로
> 넘어가는 길을 막는다.

---

### Phase 2: 알림 접합부 실배선 (GREEN 일부)
**Goal**: 알림이 stdout이 아니라 인앱/outbox로 간다
**Status**: ✅ **Complete (2026-08-15)** — `eb76016`

> **실측으로 드러난 추가 사실**: 골격 `InAppNotifyDriver`도 `src/` 생성 지점이 0이었다.
> 도너 접합부를 연결하는 문제가 아니라 **발신 경로 자체가 production에 없었다.**
>
> **뮤테이션 6종**: delivered 판정 완화·store_id 권위 사용·모델이 제목 작성 = 검출.
> 접합부 채널 분기 제거 = 빠져나감(**방어심도** — 드라이버 allowlist가 막는다).
> 드라이버 allowlist 제거 = 처음 빠져나갔으나 **뮤테이션 범위가 좁았던 것**이었다 —
> 불변식 소유자(`test_manual_notify`·`test/security`)까지 넓히니 검출.
> 📌 **자기 파일만 돌리면 "다른 곳이 덮고 있음"을 공백으로 오독한다.**
> `ref` 값 변경 = 두 호출이 같은 키를 받으므로 행동보존(공백 아님).

#### RED
- [x] 2.1 `test/integration/test_agent_notify_wiring_pg.py` (6건)
  - 인앱 채널 → 직접 전달, 그 외 → **실 outbox 행** 적재
  - tenant를 넘지 않음(`@pytest.mark.security`)
  - 도너가 넘긴 `store_id`가 **무시되고** frozen identity가 쓰임

#### GREEN
- [x] 2.2 `render_judgment_candidate` 구현 — **제목은 서버 소유**(고정 문구), 모델 문장은 본문만 — 도너 `JudgmentCandidate` → (title, body)
- [x] 2.2b ⚠️ **`InAppNotifyDriver`를 조립한다** — `drivers/notify.py:49`에 있으나 `src/`
      생성 지점이 **0**이다(실측). 도너 배선 이전에 **골격 인앱 채널을 처음 꽂는 일**이다
- [x] 2.2c `OutboxService` 인스턴스 확보 — 현재 `build_tick_runtime`의 `runner()` 안에서만
      만들어지고 `_build_default_agent_driver` 시점엔 없다(실측). 별도 인스턴스 생성 vs
      조립 순서 변경 중 택일 (`trace_hook`·`aggregate_worker` 필요 여부 판정 포함)
- [x] 2.3 `_default_agent_container`에 `notifier=ChannelBoundNotifier(...)` 주입
  - `ctx`·`scope`·`outbox`·`inapp`이 필요 → 컨테이너 팩토리 시그니처 확장
- [x] 2.4 `instructions.py:43` 주석을 **사실에 맞춘다**(배선 후에는 참이 된다)

#### REFACTOR
- [x] 2.5 뮤테이션 검증 6종 — 채널 분기·store_id 무시·경계값

#### Quality Gate
- [x] 1.2 센서의 notifier 항목 GREEN 전환(RED는 grounding만 남음)
- [x] security·e2e·unit/agents·harness 전량 GREEN · ruff/mypy clean

---

### Phase 3: review 라우트 + 근거 대조 실배선 (GREEN 완성)
**Goal**: 환각 게이트가 실제로 작동한다
**Status**: ✅ **Complete (2026-08-15)** — `936fb79`

> **강제 위치를 옮겼다**: 도너는 `Settings` validator로 config 시점에만 검토자 독립성을
> 막았다. 설정 출처가 둘이면(F-9) 우회 가능하므로 **런타임 게이트웨이**로 올렸다.
>
> **도너 빌더는 쓰지 않았다**: `build_model_grounding`이 `init_chat_model`을 직접 부른다.
> 같은 `ModelGrounding`을 쓰되 모델만 `GatewayBoundModelFactory(model_route="review")`로
> 꽂았고, `external/models`를 도달성 센서의 `_DELIBERATELY_UNUSED`로 등록해 다시 도달
> 가능해지면 "게이트웨이 우회 발생"으로 실패한다. (PLAN_70 Phase 2 B6c 에서 우회 경로인 이
> 모듈과 그 센서 시험을 지웠다. 필요하면 git 이력에서 복원)
>
> **사각 하나를 추가로 막았다**: AST 배선 센서는 *키워드가 있는지*만 본다 —
> `grounding=None`은 센서를 통과하고 스텁으로 떨어진다. 값 자체를 컨테이너에서 막았다.
>
> **뮤테이션 4종 전부 검출.** 단, review 슬롯 부재 차단 제거는 처음 빠져나갔다 —
> 하류 provider 비교가 대신 막아 BLOCK이 유지됐고 테스트가 사유를 느슨하게 봤다.
> 📌 **"BLOCK이면 통과"는 의도한 실패 모드와 우연한 차단을 구분하지 못한다.**
> 사유를 정확히 고정하니 검출됐다.

#### RED
- [x] 3.1 계약 sentinel 동기화 — `model_route` 리터럴 + `PolicySnapshot` 필드 2종
- [x] 3.2 `test/unit/model/test_model_review_route.py`(6건) + 조립 센서 4건
  - 근거 미달 claim이 **알림이 되지 않는다**(`@pytest.mark.security`)
  - review 모델 호출이 **ModelGateway를 지난다**(우회 0)
  - review 슬롯 ≠ analyst 슬롯 (같으면 조립 거부)

#### GREEN
- [x] 3.3 계약 — **§5 단일 PR 동기화**
  - `model_gateway.py:91` `Literal["identity","embedding","review"]`
  - `PolicySnapshot`에 `review_model`·`review_provider`
  - `gateway.py:1117` 분기에 `review` 추가(`embedding`과 같은 모양)
  - 정책 provider 2종(static·postgres) · `test_runtime_contracts.py` · `TESTING.md`
- [x] 3.4 `ModelGrounding`을 `GatewayBoundModelFactory`(purpose=review)로 조립해 주입
- [x] 3.5 뮤테이션 검증 4종 — 라우트 분기·모델 동일성 거부

#### Quality Gate
- [x] 1.2 센서 **완전 GREEN** — `awaiting_impl` 마커 제거, RED 인벤토리 0 복귀
- [x] 전체 스위트 **3221 collected 전량 GREEN**(기준선 3188 대비 +33) · security 437→**459** ·
      readiness 36 · e2e_loop 19 무감소 · ruff/mypy clean
- [x] ✅ **행동 변화 측정 완료 (2026-08-15, 실 키 3회 반복)**

      알림 발생률을 그대로 재려면 실 매장 표본이 필요한데 W0.6-a가 막고 있다. 그래서
      **떨어지는 이유**를 쟀다 — 알림이 줄어드는 경로는 근거대조 하나뿐이므로:

      | 질문 | 실측 (3회 반복, 총 24판정) |
      |---|---|
      | 근거 **있는** 주장을 막는가 (= 과차단) | **0/12** — 과차단 0건 |
      | 근거 **없는** 주장을 막는가 (= 효용) | **12/12** — 전부 차단 |

      **판정: 임계를 손댈 이유가 없다.** 과차단이 0이고 차단 효용이 100%다.
      플랜의 "과차단이면 프롬프트가 아니라 게이트 임계를 본다"는 조건이 성립하지 않는다.

      코퍼스는 `test/data/golden/03_grant_notice.json` 형태 — MON-03이 실제로 다루는 공고다.
      센서: `test/e2e/agents/test_grounding_strictness_live.py`(`capability`, 비차단).
  - 📌 확률적 시스템이라 한 번의 오판이 아니라 **비율 변화**가 신호다. 그래서 차단
        게이트가 아니라 `capability`로 둔다 — 차단으로 쓰면 CI가 무작위로 빨개진다
- [x] ✅ **비용 측정 완료 (2026-08-15, 실 키 3회 호출)** — H-3

      실 `deepseek-reasoner`로 근거대조 프롬프트를 돌려 측정했다:

      | 항목 | 값 |
      |---|---|
      | 입력 토큰 | 306 (3회 평균, 편차 1) |
      | 출력 토큰 | 80 (60~114) |
      | 지연 | 1,433 ms (1,224~1,603) |
      | 비용 | **0.486 KRW/호출** |

      후보 규모별(운영 자원예산 기준):

      | 후보/일 | 실제 | 원장 기록 |
      |---|---|---|
      | 50 | 24 KRW/일 | 50 KRW/일 |
      | 200 | 97 KRW/일 | 200 KRW/일 |
      | 1,000 | 486 KRW/일 (≈15,000 KRW/월) | 1,000 KRW/일 |

      **판정: 비용은 차단 요인이 아니다.** 1,000건/일에서도 월 1.5만원 수준이다.
      리스크표의 "reasoner 슬롯 비용 급증"은 이 실측으로 내려간다.

  - 📌 **원장이 ~2.1배 과대계상한다**: `estimate_cost_krw`가 `max(1, round(...))`라
        0.486 KRW 호출이 1 KRW로 기록된다. 방향은 **안전한 쪽**이다(예산 회로차단기가
        실제보다 일찍 걸린다). 다만 소액 호출이 많은 워크로드에서는 예산이 실제 지출의
        2배 속도로 소진되므로, 상한을 정할 때 이 배수를 알고 정해야 한다.
  - 📌 이 숫자는 **운영 자원예산 등가**이지 hosted 인보이스 가격이 아니다
        (`model_pricing.py` 주석 — 저가 provider가 회로차단기를 무력화하지 않도록 한 설계)

---

### Phase 3B: 모델 경계 복구 — 도구 호출 + 구조화 출력 (P0-B)
**Goal**: 게이트웨이를 지나면서도 ReAct 루프가 **성립한다**
**Status**: ✅ **Complete (2026-08-15)** — 뮤테이션 6/6 DETECTED

> **실측 교훈 2건**(둘 다 이번 Phase에서 실제로 겪었다):
>
> 1. **fake가 버그를 인코딩하고 있었다.** `test_model_seam.py`의 도구 fake는
>    `type("T", (), {"name": ...})()` — `.name`만 가진 맨 객체였다. production은
>    `create_agent`에서 진짜 `BaseTool`이 오는데, 이름만 검사하는 fake가 "스키마가
>    사라진다"는 사실을 통과시켰다. 실 도구로 바꾸자 즉시 빨개졌다.
> 2. **"BLOCK이면 통과"에 또 걸렸다.** 예산 테스트가 `decision is BLOCK`만 봤더니
>    뮤테이션 2건(M17·M18)이 빠져나갔다 — provider가 던진 예외를 게이트웨이가 실패
>    결과로 바꿔주기 때문이다. 사유를 정확히 고정(`"input token budget admission failed"`)
>    하자 둘 다 DETECTED. **그리고 고정하는 순간 원래 테스트가 예산이 아니라
>    모델 allowlist 때문에 초록이었다는 것도 드러났다.**

> **왜 먼저인가.** Phase 5의 C2 관측 18은 온라인 에이전트 전 루프를 도는 e2e다.
> F-11이 살아 있으면 그 루프의 툴이 한 번도 발화하지 않는다 — 게이트를 통과시킬 수 없다.
> Phase 6.1(검색축 살리기)은 `response_format`을 쓰는 subagent를 켜므로 F-12를 깨운다.
> **두 Phase 모두 이 Phase에 종속된다.**

#### RED — 접합부의 **상류**를 처음으로 검증한다

F-13이 말하는 공백을 메운다. 기존 테스트는 `ModelToolCall`을 손으로 만들어 넣었다 —
이번에는 **실 provider가 그것을 만들어내는지**를 본다.

- [x] 3B.1 `test/unit/model/test_provider_tool_channel.py` (5건 GREEN) — 실 `make_deepseek_provider`에
      스텁 `ChatDeepSeek` client(`client=` 주입 지점이 이미 있다)를 꽂고,
      client가 `tool_calls` 있는 `AIMessage`를 돌려줄 때 provider 반환이 **3-튜플**인지
  - 🔒 `bind_tools`가 실제로 호출됐는지 — 이름만이 아니라 **스키마**를 받았는지
  - 도구 스키마가 없으면 provider가 조용히 텍스트로 떨어지지 않는지(fail-closed)
- [x] 3B.2 `test/unit/agents/test_agent_tool_roundtrip.py` — fake가 아닌 **실 조립**
      (2건 GREEN. DB 불필요라 unit에 두었다 — 중요한 건 위치가 아니라 *조립이 실물*이라는 점)
  - 체인: `build_container` → `build_patrol_agent` → seam → 실 게이트웨이 → 실 provider
    → stub `ChatDeepSeek`. 멈추는 지점은 **HTTP 하나**뿐이다
  - 🔬 **이 파일 단독으로** seam·gateway·provider 세 층의 뮤테이션을 전부 잡는다
    (M16·M17·M19 각각 DETECTED) — 진짜 end-to-end 센서라는 증거
  - ⚠️ 이것이 F-13 재발 방지의 본체다. seam 단위 테스트를 아무리 늘려도 못 잡는다
- [x] 3B.3 `test/unit/agents/test_structured_output_channel.py` (7건 GREEN) —
      `response_format`을 건 `create_agent`가 `structured_response`를 **실제로** 낸다
  - 재현 스크립트의 `GraphRecursionError`가 **테스트로** 고정된다(수정 전 RED)
- [x] 3B.3b 🔴 **예산이 스키마를 센다** — 같은 messages에 도구 스키마만 추가했을 때
      `_admission`의 예상 입력 토큰이 **증가**한다. 안 증가하면 과소 계상이다
  - 이 단언이 없으면 "동작은 하는데 예산만 조용히 새는" 상태로 통과한다
- [x] 3B.3c 🔒 **스키마 순수성** — `tool_schemas`에 실린 값이 `messages`(사용자 데이터)에서
      유래하지 않는다. 런타임 데이터가 이 채널로 들어가면 PII 스캐너 우회로가 된다
- [x] 3B.3d 🔒 **BLOCK이면 스키마도 안 나간다** — 차단 시 provider 미호출을 실증

#### GREEN — 두 갈래 중 택일 (설계 판정 H-8)

| 안 | 방법 | 장점 | 대가 |
|---|---|---|---|
| **A. payload 확장** | `_messages_payload`가 도구 **스키마 전문**을 싣고, provider가 `bind_tools`로 복원 | 게이트웨이가 도구 스키마까지 검사·감사할 수 있다 | payload가 커지고 PII 스캐너 형상 계약이 넓어진다 |
| **B. 구조화 채널 분리** | `ModelRequest`에 `tool_schemas`·`response_schema` 필드를 신설(=`model_route`와 같은 계약 확장) | 스캐너 형상(`messages`)을 건드리지 않는다. 도구/스키마가 **1급 계약**이 된다 | `ModelRequest` 필드 추가 — §5 단일 PR 동기화 |

**결정: B — 단, 게이트웨이 안에서 payload로 합류시킨다(B+).**

순수 B(끝까지 별도 채널)는 **불가능하다.** 실측 두 가지가 설계를 확정한다:

1. `Provider` 계약이 **payload 하나만** 받는다 — `Callable[[Mapping], ...]`(`gateway.py:37`).
   별도 필드로 두면 provider 호출 지점에서 어차피 합쳐야 한다.
2. 🔴 **예산이 어긋난다.** `estimate_input_tokens`는 payload **전체를 JSON 직렬화해
   UTF-8 바이트로** 센다(`model_token_estimator.py`). 스키마를 payload 밖에 두면
   `_admission`이 그만큼 **과소 계상**한다. `JUDGMENT_SCHEMA`만 ~2KB이고 ReAct는 매 턴
   도구를 재바인딩하므로, **모든 호출에서 체계적으로** 예산을 덜 잡게 된다.

그래서 **계약 표면은 1급 필드(B), 게이트웨이 내부에서 payload 합류(A의 실행)**로 간다.

**`_run` 안의 순서가 의미를 가진다** — 이 순서여야 세 성질이 동시에 성립한다:

```
_decide(...)            ← PII 스캐너는 messages만 본다 (스키마는 코드 산출물이라 대상 아님)
  ↓ BLOCK이면 여기서 반환 — 스키마도 함께 안 나간다 (fail-closed 자동 성립)
_redact(raw_payload)    ← 사용자 데이터만 마스킹. 스키마가 여기 있으면 망가진다
  ↓
payload["tools"] = request.tool_schemas   ← redaction 뒤, admission 앞
  ↓
_admission(payload)     ← 스키마 포함해서 센다 → 예산 정확
  ↓
provider(payload)       ← 3-튜플 반환
```

🔒 **불변식**: `tool_schemas`는 **코드에서 파생된 값만** 담는다(도구 정의·도메인 스키마).
런타임 데이터가 여기 실리면 스캐너를 우회하는 구멍이 된다 — 테스트로 고정한다.

- [x] 3B.4 `ModelRequest.tool_schemas: tuple[Mapping[str, Any], ...] = ()`
      (§5 단일 PR: ports + `test_runtime_contracts.py` + `TESTING.md`)
  - `response_schema`는 **두지 않는다** — `ToolStrategy`가 구조화 스키마를 합성 툴로 바꿔
    `bind_tools`로 넘기므로, 도구 스키마 채널 하나면 둘 다 흐른다(3B.7). 필드를 늘리지 않는다
- [x] 3B.5 `model_seam` → 이름 대신 스키마. 변환은 **생태계 것**을 쓴다:
      `langchain_core.utils.function_calling.convert_to_openai_tool` (손으로 짜지 않는다)
- [x] 3B.6 `gateway._run` → 위 순서대로 합류. `_redact`가 `tools` 키를 건드리지 않도록 확인
- [x] 3B.7b `make_deepseek_provider` → `payload["tools"]`가 있으면
      `client.bind_tools(schemas).invoke(...)`, 응답의 `tool_calls`를 3-튜플로 반환
  - 🔒 `ModelToolCall`로 정규화·검증하는 지점은 **하나**(gateway `_normalize`)로 유지
  - `_to_messages`는 그대로 둔다 — `messages`만 읽으므로 `tools` 키가 섞여 들어가지 않는다
- [x] 3B.7 **결정(사용자, 2026-08-15): `ToolStrategy` — LangChain 쪽 파싱.**
      모델(DeepSeek)이 제공하는 native structured output(`ProviderStrategy`)을 쓰지 않는다

  **이 결정이 왜 일을 줄이는가.** `AutoStrategy`는 `model.profile`이 native structured
  output을 광고할 때만 `ProviderStrategy`를 고른다(`factory.py:579-582`). 인스턴스 실측:

  | 대상 | `.profile` | 판정 |
  |---|---|---|
  | **`GatewayBoundModel`** — `create_agent`가 실제로 보는 모델 | `None` | `is not None` 실패 → **ToolStrategy** |
  | `ChatDeepSeek` — 게이트웨이 **뒤**라 `create_agent`가 보지 않는다 | dict이나 `structured_output` 키 없음 | 참고용. 있어도 falsy → ToolStrategy |

  즉 **지금도 `ToolStrategy`로 떨어진다.** 결정과 현 동작이 이미 일치하므로
  `profile`을 조작하거나 `with_structured_output`을 오버라이드할 일이 없다.
  (⚠️ `factory.py`는 `model.profile`을 **기본값 없이** 직접 읽는다 — `BaseChatModel`이
  이 속성을 없애면 `AttributeError`로 깨진다. 그래서 센서로 고정한다.)

  **따라서 F-12는 별도 수정이 없다 — F-11을 고치면 함께 풀린다.**
  `ToolStrategy`는 스키마를 합성 툴로 바꿔 도구 호출로 받는데, 도구 호출 채널만 흐르면
  구조화 출력은 프레임워크가 알아서 파싱한다(`OutputToolBinding.parse`).

  ✅ `ChatDeepSeek.bind_tools` 존재 확인(실측 — `BaseChatOpenAI` 상속). 3B.6의 전제가 성립한다.

  📌 근거: **AGENTS.md §LangChain Ecosystem 우선.** 파서를 손으로 짜지 않고,
  provider별 방언에 의존하지도 않는다. provider를 바꿔도 파싱 계약이 그대로여야 한다 —
  DeepSeek 전환(PLAN_44)을 겪은 레포에서 이건 이론이 아니라 경험이다.

#### Quality Gate
- [x] 3B.1~3B.3 GREEN, 뮤테이션 검출 실증(특히 "이름만 실어도 통과"하는 변이)
- [x] `pytest -m security` 무감소 — 도구 스키마가 늘어도 인가 경계는 그대로 (505 GREEN)
- [x] 🔒 BLOCK 시 `tool_calls`·`response_schema` 둘 다 비어 있음(fail-closed 유지)
- [x] ✅ **실 키로 DeepSeek 툴 호출 1회 실측 (2026-08-15)** — F-11이 실증적으로 닫혔다.
      `test/e2e/agents/test_gateway_tool_calls_live.py` PASS. 기존 live 3종 중 이것을 재는
      테스트가 **하나도 없어서** 새로 썼다 — "고쳤다"의 근거가 fake뿐이었다
  - [ ] ⚠️ H-3 **비용 측정은 별개이며 여전히 미완**. 툴이 발화하는 것과 얼마를 쓰는지는 다른 질문이다

---

### Phase 4: 컨테이너 계약 고정 (REFACTOR)
**Goal**: 네 번째 사례가 오지 않는다
**Status**: ✅ **Complete** (2026-08-15)

- [x] 4.1 `build_container`의 포트 기본값 정책 문서화 — 도너 스텁은 **테스트 전용**임을
      docstring에 명시. 낙하 3종(`grounding`·`notifier`·`store`)을 표로 적고,
      **강제 지점**이 `test_agent_container_wiring.py`임을 docstring에서 지목했다.
      새 포트가 추가되면 그 센서가 빨개진다 — "production은 무엇을 꽂을 것인가"를
      묻게 만드는 것이 목적이다
- [x] 4.2 도달성 센서의 의도 목록에 (a)/(b)/(c) 분류와 **각 항목의 소유 PLAN** 기록
  - 분류를 코드 이름에 1:1 대응시켰다: (a)`_AWAITING_CUTOVER` · (b)`_SEARCH_AXIS` ·
    (c)`_SOURCE_HEALTH_AXIS`. 플랜 본문의 판정이 어느 묶음을 가리키는지 이름으로 찾는다
  - 🔑 소유 PLAN을 **prose가 아니라 센서로** 강제했다 —
    `test_every_unreachable_module_names_the_plan_that_will_decide_it`.
    사유에 `PLAN_`이 없으면 실패한다(`_PACKAGE_MARKERS`만 예외 — 빈 `__init__.py`는
    판정할 결정이 없는 문법적 미도달이다). 소유자 없는 항목은 목록에서 영원히 산다
- [x] 4.3 `PLAN_45` §7 미결 정리 — **3건 종료**
  - **F06 처분** ✅ ① 도너가 동형 job 행 생산. F06 스키마 무개정. 잔여는 처분이 아니라
    **배선**이고 본 PLAN Phase 5가 소유
  - **capability별 지시** ✅ `mon03`만 도너 쪽, 나머지 fail-closed 유지
  - **도너 라이선스·출처** ✅ 팀 자체 산출물 — 서드파티 NOTICE 비대상. Phase 6.4는
    **출처·이식 경위 기록**으로 축소
  - 잔여 1건(zip 동봉 `.env` 회수 판단)은 사람 몫으로 남긴다 — 열지 않는다

#### Quality Gate
- [x] `pytest` 전량 GREEN (exit 0) · ruff·format·mypy clean · 뮤테이션 **M20 DETECTED**
      (미도달 항목 사유에서 `PLAN_` 제거 → 센서가 잡는다)

---

### Phase 5: 3.5b 배선 완결 + C2 (PLAN_45 잔여)
**Goal**: MON-03 dossier 루프가 끝까지 돈다
**Status**: In Progress — 5.1·5.2 완료, 5.3 seam 완료(진입점은 PLAN_34), 5.4 잔여

- [x] 5.1 `PostgresResearchReadyCases` 커밋 (`8346528`)
- [x] 5.2 tick에서 선택자 → `DossierResearchProducer` 호출 (결정론 코드 경로, **patrol 툴 아님**)
  - `research_for`를 `build_agent_tick_driver`의 **필수 주입**으로 뒀다. 기본값을
    "조사 안 함"으로 두면 조사가 조용히 멈춘 채 tick은 정상으로 보이고, 점주 화면의
    케이스는 영원히 `matched_candidate`에 머문다
  - 🚨 **링크 권한 불일치를 찾았다**: `GrantDossierService.link_dossier_job`은
    "Outer-runtime hook; never exposed as a product route"라고 적혀 있지만 실제 가드는
    제품 사용자를 전제한다 — `_require_write`가 `owner`/`hq_admin`/`store_manager`를
    요구하고 `_case_row`가 `_require_membership`으로 `tenant_memberships` 행을 본다.
    tick은 `actor_role="platform_service_account"`라 **둘 다 통과 못 한다**
    (`run_factory.py:228` 실측). 호출자·테스트는 전 트리에서 **0건**이었다
  - ✅ **판정(사람, 2026-08-15): 아웃터 런타임 전용 어댑터** — `PostgresDossierJobLink`.
    근거: 0060의 **UPDATE 트리거에는 제품 역할 게이트가 없다**. 버전 CAS·전이 합법성·
    연결된 MON-03 job만 요구하고, 그 job은 tick만 만들 수 있다. 즉 스키마는 애초에
    아웃터 런타임이 이 전이를 하도록 설계돼 있었고, 막던 것은 응용 계층뿐이었다.
    불변식을 응용 계층에 한 벌 더 쓰지 않는다 — 두 벌이 어긋나면 어느 쪽이 진짜인지
    알 수 없다
  - 🔑 **도달성 센서가 제 역할을 했다**: 배선 직후 `deep_agent_jobs`·`dossier_producer`가
    도달 가능해지며 센서가 빨개져 목록 삭제를 강제했다 — 목록에서 내려가는 것이 곧 진척
- [x] 5.3 `run_draft` → 도너 그래프 연결 (`GraphDossierDraft`)
  - 🔒 본문은 `StoragePort`로 나가고 `storage:` 참조·digest만 돌아온다(0033 계약)
  - 🔒 **얼어붙은 projection이 정본**이다 — 실행 시점에 사실을 다시 읽지 않는다.
    다시 읽으면 "무엇을 보고 이렇게 썼나"의 재구성이 깨진다
  - 🔒 산출이 없으면 **실패**다 — 빈 초안을 completed로 위장하지 않는다
  - 구조화 출력이 정본(`ToolStrategy` 경로 — 생태계 규약 1). 메시지를 손으로 긁지 않는다
  - ⚠️ **그래프 조립은 주입받는다.** 러너는 tick **밖**에서 돈다(timeout 최대 24h >
    run lease 최대 1h). job row의 얼어붙은 핀으로 다시 세워야 하고, 그 진입점은
    PLAN_34 Cloud Run Job의 몫이다 — 여기서는 계약만 고정했다
- [x] 5.4 **C2 관측** — 에이전트 경로가 trajectory 봉투를 낸다 (뮤테이션 M31)
  - 🚨 **갭의 실체**: 에이전트 경로는 `graph_checkpoints`는 쓰면서 **trajectory 봉투를
    내지 않았다**. `ActiveRuntimeTracer.record()`가 있는데 driver가 부르지 않았고,
    `agent.run`/`agent.step`/`trace.persist`를 내는 곳은 평가 **그림자** 경로뿐이었다.
    `ACTIVE_TRACE_BASELINE`은 이미 그 셋을 요구하고 있었다 — 요구는 있는데 내는 쪽이 없었다
  - 🔒 **checkpoint는 trace가 아니다** — 다른 테이블·다른 소비자다. 하나가 있다고
    다른 하나가 있는 것이 아니다
  - `trace.persist`는 **끝났을 때만** 남긴다. 아직 도는 run에 종결 이벤트를 찍으면
    커버리지가 채워져 미완결 run이 완결로 보인다
  - ⚠️ **잔여는 코드가 아니라 증거다**: 실 DeepSeek 키로 루프 1회를 돌려
    `validate_terminal` 커버리지가 실제로 채워지는 것을 확인해야 C2가 닫힌다

#### Quality Gate
- [ ] capability별 e2e_loop GREEN · security/readiness 무감소
- [ ] `PLAN_45` Phase 3 100%

---

### Phase 6: 죽은 자산 처분
**Goal**: 우발적 dead code 0
**Status**: ✅ **완료 (2026-08-15)** — 6.1~6.5 전부 종료

- [x] 6.1 ✅ (b) 검색축 배선 (H-2 = 살린다) — `f484597`·`01f3c92`·`640c991`·`f55fa37`.
      live Tavily 실검색 2건 PASS(2026-08-15)
  - 🚨 **티어 표기 정정 (2026-08-15)**: H-2 요약의 "R2 티어"를 그대로 적용하면 **설계가
    깨진다.** `web_search`는 이미 `driver`/**R1**로 등록돼 있고(C5 완료), `seal_subagent`의
    위임 상한이 **R1**이다. R2로 올리면 `searcher` subagent가 검색 툴을 받지 못해
    "탐색은 컨텍스트를 크게 먹으므로 subagent로 격리한다"는 설계(§5) 자체가 성립하지 않는다.
  - **R1을 유지한다.** 외부 검색의 위험 통제는 R-tier가 아니라 **미들웨어 3종**이 한다:
    `query_masking`(식별정보 유출) · `search_budget`(비용 폭발) · `source_tier`(약한 출처).
    `PolicyBoundSearch`가 그 위에서 인가 없는 호출을 차단한다.
  - **남은 조립**(한 Phase 규모): `ToolCallEnvelope` 빌더 · in-process 실행기 ·
    `TavilySearcher` 어댑터 · 미들웨어 3종 · `build_analyst`/`build_searcher` ·
    `build_patrol_agent(subagents=…)` 배선
  - ⚠️ live 검증은 **Tavily 키** 필요
- [x] 6.2 ✅ (c) 소스헬스축 **배선 (2026-08-15)** — `batch/`가 비어 있으므로 러너를
      신규 작성한다. 도메인·유스케이스 4종은 이미 착지해 있다. PLAN_34 Cloud Run Job으로 배포
  - [x] 6.2a ✅ `detect_changes` 러너 — 소스별 성공 시각 기록 (`570eef2`, M32~M35)
    - 🚨 **부품만 검증돼 있었다 (2026-08-15 종료 후 자기점검에서 발견).** M32~M35는
      `detect_all`·저장소·변환에 걸렸고, 그것들을 묶는 `composition.run_source_watch`는
      호출자·테스트가 **둘 다 0건**이었다. 부품 커버리지가 높을수록 조립의 공백이 덜 보인다.
    - 조립을 **두 축에서** 받친다:
      - `test/integration/agents/test_source_watch_assembly.py` — **상시 실행**.
        네트워크 드라이버 하나만 대역이고 유스케이스·저장소·실 PG·RLS·읽는 쪽은 전부 실물.
        ① 성공 주기가 **읽는 축의 정지 판정을 뒤집는다**(다른 어떤 테스트도 두 축을 잇지
        않는다) ② 신규 0건이어도 신선하다 ③ 드라이버 실패는 신선하게 만들지 **않는다**
        ④ 🔒 조립에 app role 팩토리를 주면 DB가 거절한다(docstring 주장을 **조립 경로로** 증명)
      - `test/integration/test_source_watch_live.py` — 실 키가 있을 때만.
        상류 실 데이터의 `apply_end` = `YYYYMMDD` 가정을 증명한다(대역으로는 불가능)
    - 주기 실행(Cloud Run Job)은 여전히 **PLAN_34 A.12** 소유다. 자매 진입점
      `ingest_bizinfo_grants`·`ingest_law`와 같은 상태이며 그 자체는 결함이 아니다
  - [x] 6.2b ✅ `check_source_health` 러너 — SLO 위반 소스 판정 (`570eef2`)
  - [x] 6.2c ✅ "3주 멈춤"과 "공고 없음"을 가르는 신호를 MON-03 관측 경로에 노출 (`4204ac3`, M36)
  - [x] 6.2d ✅ `refresh_criteria`·`review_metrics` 처분 (`570eef2`) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- [x] 6.3 ✅ 판정 결과를 도달성 센서 의도 목록에 반영 (`f55fa37`) — 21개 모듈이
      `INTENDED_UNREACHABLE`에서 내려갔다. `subagent_authority`·`schemas`는 **오분류**였다
- [x] 6.4 ✅ F-8 도너 출처 기록 → `docs/PROVENANCE.md` (`86cf700`).
      팀 자체 산출물이라 서드파티 NOTICE 의무는 없다 — 남길 것은 출처·제외 결정이다
- [x] 6.5 ✅ F-9 모델 문자열 이중 출처 (`86cf700`, M31). production은 이미 frozen 정책에서만
      읽고 있었다 — 암묵적 사실을 센서로 고정했다

---

### Phase 6.2e: 실 키가 들어오자 드러난 것 (2026-08-16)

사용자가 공공 API 키 4종(`BIZINFO_CRTFC_KEY`·`LAW_OC`·`DATA_GO_KR_API_KEY`·`NTS_SERVICE_KEY`)을
채웠다. 그 즉시 **skip으로 가려져 있던 결함 두 개**가 드러났다. 둘 다 대역으로는 영원히
잡히지 않는 종류다.

- [x] **결함 1 — 기업마당 egress가 조립에서 통째로 막혀 있었다.**
  `BaseDriver`는 `policy is None`이면 **전 egress를 차단**한다(fail-closed, 감사 F-I).
  그런데 `ingest_bizinfo_grants`·`run_source_watch` 어느 쪽도 `fetch_all(policy=)`를
  넘기지 않았다. 즉 실 키만 있으면 되는 상태가 아니라 **애초에 나갈 수 없는 상태**였다.
  - 법령 쪽에는 `build_law_egress_policy`가 **있었는데 src 호출자가 0건**이었다 —
    이 세션이 반복해서 잡은 "만들어 두고 안 꽂음"의 세 번째 사례다
  - → `build_bizinfo_egress_policy` 신설 + `_single_host_egress_policy`로 공통화,
    `ingest_bizinfo_grants`·`run_source_watch`·`ingest_law` 모두 명시 주입
  - 📌 이건 "optional 기본값" 안티패턴이 **아니다**. 그 안티패턴은 *조용히 허용적인*
    기본값이 문제였고, 여기 만드는 값은 **가능한 가장 좁은 정책**(자기 호스트 하나,
    런타임 권위 0)이다. 조립 root가 DI를 하는 것이지 편의 기본값이 아니다
  - `BIZINFO_HOST`를 공개 상수로 승격(`LAW_HOST`와 같은 결) — private이면 조립이
    호스트 문자열을 다시 적게 되고 그 순간 드라이버와 정책이 갈라진다
- [x] **결함 2 — 마감일 형식 가정이 틀렸다.** `_DEADLINE_FORMAT = "%Y%m%d"`였는데
  상류는 `2026-08-01 ~ 2026-08-28`처럼 **하이픈**을 쓴다. MON-03 감시축이 실 공고마다
  `DriverError`로 죽는다.
  - 🚨 **틀린 가정이 테스트에 박혀 있었다.** `test_bizinfo_watch_source.py`가
    `"2026-07-30"`을 "해석 불가" 예시로 들고 있었다 — 대역만 쓰는 한 영원히 초록이다.
    지우지 않고 정상 케이스로 **옮겼다**. 어느 쪽이 참인지가 기록으로 남아야 한다
  - `_DEADLINE_FORMATS` 복수형으로 넓히되 **모르는 형식은 여전히 예외**다.
    관대해지는 것과 삼키는 것은 다르다
  - `_split_period` docstring도 옛 형식만 예시로 들고 있었다(파싱하는 쪽이 그걸 믿었다)
- 📌 **`test/integration/test_source_watch_live.py`가 첫 실행에서 제 값을 했다.**
  Phase 6.2a에 이 파일을 추가하며 "`apply_end` 형식 가정은 대역으로 증명 불가"라고
  적었는데, 실제로 그 가정이 틀렸고 이 테스트가 그것을 잡았다

- [x] **결함 3 — 빈 env 값이 import를 깨뜨렸다.** 키를 채운 뒤 `--env-file .env`로
  통합 스위트를 돌리자 **수집 단계에서 중단**됐다:

      src/infrastructure/drivers/web_upload.py:34
        _MAX_UPLOAD_BYTES = int(os.environ.get("UPLOAD_MAX_BYTES", str(10 * 1024 * 1024)))
      → ValueError: invalid literal for int() with base 10: ''

  `os.environ.get(name, default)`의 default는 키가 **없을 때만** 쓰인다. `.env`는
  "아직 안 채운 항목"을 `KEY=`로 적으므로 프로세스에는 **설정된 빈 값**으로 도착한다.
  모듈 수준이라 import가 통째로 깨졌다.
  - 전수 조사: 같은 형태가 `src/`에 **15곳**(env 읽기 기준), 그중 **2곳이 모듈 수준**
    (`web_upload.UPLOAD_MAX_BYTES`·`tick_driver.AGENT_RECURSION_LIMIT`)
  - 🚨 **공용 헬퍼 `_bounded_int_env`(29곳 사용)도 같은 버그**를 갖고 있었다.
    빈 값을 "형식 오류"로 읽어 `RuntimeError`를 던졌다 — 아직 안 채운 항목이 기동을 막는다
  - → 하나의 오해가 반복된 것이라 **방어도 한 곳**에 둔다: `app_env.env_text`/`env_int`/
    `env_float`(빈 값·공백 = 미설정 → default). ⚠️ 빈 값에 관대한 것과 **잘못된 값**에
    관대한 것은 다르다 — `KEY=abc`는 여전히 fail-fast다
  - 재발 방지 센서: `test_env_key_parity.test_numeric_env_reads_go_through_the_empty_safe_helper`
    (M53 DETECTED). ⚠️ dict `.get(k, default)`는 대상이 아니다 —
    `control_plane`·`growth`·`dossier_runner`의 5건은 env가 아니라 요청/DB dict다
  - 🚨 **센서를 고치다 센서의 커버리지를 깰 뻔했다.** `_bounded_int_env`가 `env_text`를
    부르게 되자 파리티 센서의 래퍼 자동발견이 그것을 env 읽기로 못 봤고,
    `DEEP_AGENT_JOB_TIMEOUT_SECONDS`를 비롯한 29곳이 **문서 대조 사각지대**로 떨어졌다.
    기존 테스트가 그것을 잡았다 — `_HELPER_GETTERS`로 헬퍼를 센서에 1급 등록했다.
    *간접층을 하나 넣을 때마다 그 층을 보는 센서도 함께 넓혀야 한다.*
  - 🔒 **"빈 값 = 미설정"을 `APP_ENV`에 적용하면 안 된다 — 안전한 방향이 반대다.**
    새 규칙을 일관성 있게 `app_env`에도 얹었다가 기존 회귀 가드가 잡았다.
    `test_app_env_canonical.py`가 **의도적으로** `APP_ENV=""`를 에러로 고정하고 있었다.

    | 대상 | 빈 값을 default로 읽으면 |
    |---|---|
    | `UPLOAD_MAX_BYTES` 같은 튜닝 노브 | 안전한 기본값으로 기동 — **맞다** |
    | **`APP_ENV`** | 조용히 `dev` → **prod 가드가 꺼진다** — **틀렸다** |

    두 규칙을 통일하지 않는다. `TestEmptyMeansUnsetOnlyForTuningKnobs`가 그 비대칭을
    코드로 고정한다(M54 DETECTED — 합치려 들면 빨개진다).
    **"일관성"이 항상 옳은 것은 아니다. 무엇이 안전한 방향인지가 먼저다.**

**여전히 열리지 않는 것**(키 문제가 아니다):

| 대상 | 막는 것 |
|---|---|
| `test_law_ingest_live.py` | **PLAN_32 A10 인입 워커.** `_build_okf_adapter`는 `run_context`/`state_conn_factory`가 없으면 조용히 `None`을 돌려준다(임베딩이 ModelGateway 예산 회계를 지나야 하므로). `LAW_OC`를 채워도 A10 전까지 안 열린다 — 실패 메시지가 "env 확인"이라 엉뚱한 곳을 가리키고 있어 정정했다 |
| `NTS_SERVICE_KEY` | **테스트가 아예 없다.** `build_nts_business_driver`는 앞서 전수 조사에서 나온 "검증 0" 진입점 3개 중 하나이며 PLAN_02/37 Phase 2 범위다 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |

---

### Phase 7: 인가 신원 3축 분할 (분리 가능)
**Goal**: MCP·도너 도구가 거짓 권위 없이 게이트를 지난다
**Status**: ✅ **Complete** (2026-08-15) — 뮤테이션 **M20~M27 전건 DETECTED**

착수 순서는 계획(7.1→7.4)과 다르게 **7.4 → 7.1 → 7.2 → 7.3**으로 갔다. 티어가 있어야
7.2의 "티어별 요구"와 7.3의 "R2+ 지연"이 성립하기 때문이다.

- [x] **7.4** 도달 가능한 도너 도구 7종을 `TOOL_SPECS`에 등재 (H-13 배정표)
  - retrieval 5 = **R0** · draft = **R1** · emit_signal = **R2**
  - 🔑 **동작이 실제로 바뀌었다**: `seal_subagent`는 spec이 없으면 **조용히 통과**했다
    (`_assert_tool_is_delegable`의 `if spec is None: return`). 즉 "subagent 상한 R1"이
    도너 도구에 대해 아무 의미가 없었고 방어선은 이름 기반 하나뿐이었다. 이제 둘이다
  - 🔒 **스키마는 비어 있다** — 조회 툴 시그니처의 `store_id`는 모델 인자가 아니라
    **주입된 권위**다(`TenantScopeMiddleware._with_scope`가 무조건 덮어쓴다 — 실측 확인).
    `_RESERVED_AUTHORITY_ARGUMENTS`가 지키는 경계라, 스키마에 실으면 "모델이 준 매장이
    유효하다"고 선언하는 셈이 된다
  - `execute`는 미도달이라 제외(PLAN_45 Phase 3.5 컷오버 소유)
- [x] **7.1** `CallerIdentity`+`ExecutionPin`+`InvocationRef` — 이름 유지, **뷰**로 분할
  - 저장 형태는 **평평한 채로** 둔다. 중첩으로 바꿨다면 `run_state_store`의
    `RuntimeIdentity(**raw)` 복원이 깨져 저장된 run이 전부 복원 불가가 된다
  - 🚨 **거짓 권위를 실물로 찾았다**: `composition._ingest_identity`가
    `graph_version="g1"`·`prompt_version="p1"`·`agent_version="a1"`을 **지어내고** 있었다.
    OKF 인입 워커는 그래프 실행이 아닌데 20개 필드가 전부 필수라 7개를 발명한 것이다.
    `UNPINNED_NO_GRAPH`가 "그래프 실행이 아니다"라고 **자기 서술**한다
  - 🔒 `executable_digest`에는 쓸 수 없다 — `current_executable_digest()`로 언제나 얻어지는
    "없을 수 없는 값"이고, 어떤 코드가 돌았는지에 대한 유일한 기계 검증 수단이다
- [x] **7.2** `_binding_error` 티어 인지 — R0/R1은 graph 핀 불요, **R2+는 필수**
  - 🚨 **두 번째 발견 — 공허한 일치**: `build_okf_openai_vision`이 정책을
    `policy_version="pv1"`·`model_policy_version="mp1"`로 만들고 있었다. 지어낸 신원과
    지어낸 정책이 **서로 일치**해서 게이트웨이 버전 검사가 통과했다 — 두 발명품의
    합의는 아무것도 증명하지 않는다. 양쪽을 부재 선언으로 바꾸고,
    **tenant를 지닌 정책은 부재를 선언할 수 없다**를 센서로 못박았다
  - 반쪽 핀은 핀이 아니다(셋 중 하나만 부재여도 그래프를 특정할 수 없다)
- [x] **7.3** R2+ MCP 호출은 직접 실행하지 않고 job 발행 후 handle 반환
  - 🚨 **세 번째 발견**: `build_signal_spec`의 주석은 "MCP에 있어도 `ReviewGate`가
    `case_id`를 주입하므로 게이트 보증이 유지된다"고 말한다. **호출자가 우리 에이전트일
    때만** 참이다. MCP 서버는 URL·인증만 있으면 누구나 부르고 `ReviewGate`는 에이전트 쪽
    미들웨어라 그 경로에 없다 — 핸들러는 게이트가 돈 **증거**가 아니라 돌았다는 **주장**을
    검사하고 있었다
  - **게이트는 훅이 아니라 필수다.** `register_tools`가 `tier_gated`를 무조건 적용한다.
    선택적 훅이면 조립 경로 하나가 빼먹는 순간 R2가 열린다
  - 발행기 미주입·미등록 도구는 **fail-closed**

**실측 비용**(착수 전 추정): `RuntimeIdentity` 생성 지점 12개(src 9 + test 3), 그중 3개는
역직렬화기. → **실제로는 생성 지점을 하나도 고치지 않았다.** 필드를 그대로 두고 뷰를
얹었기 때문이다. 고친 곳은 거짓 핀을 심던 `composition.py` 두 곳뿐이다.

---

### C2 게이트 ✅ 통과 — 실 DeepSeek가 도구 호출을 만든다 (2026-08-15 실측)

`STORE_OS_LIVE_TESTS=1`로 실 크레덴셜을 물려 측정했다.

| 실행 | 결과 |
|---|---|
| **C2** `test_gateway_tool_calls_live.py` (신규) | ✅ **PASS** — 스키마를 걸면 실 DeepSeek가 `tool_calls`를 돌려준다 |
| 6.1 `test_tavily_searcher.py` | ✅ PASS ×2 — 실 웹 검색 |
| 근거대조 `test_grounding_live.py` | ✅ PASS ×2 — GROUNDED/UNGROUNDED 양쪽 |
| F-12 `test_analyst_structured_output_live.py` | ⏱ **300s 초과, 수렴 안 함** |

**F-11이 실증적으로 닫혔다.** Phase 3B의 `ModelRequest.tool_schemas` → `bind_tools`
배선이 실 provider에서 동작한다. 그전까지는 fake로 "채널이 열렸다"까지만 검증돼 있었다.

- [x] **C2 측정용 테스트를 새로 썼다.** 기존 live 3종 중 C2를 재는 것이 **하나도 없었다**:
      grounding=도구 없음, tavily=모델 경로 아님, analyst=**게이트웨이 우회**.
      "착지 ≠ 활성화"가 여기서도 그대로였다 — 고쳤다고 믿을 근거가 fake뿐이었다

#### F-12 재해석 — 프로덕션 경로의 문제가 아니다

리스크표는 F-12를 "잠복 중이며 Phase 6.1이 깨운다"고 적었다. **측정 결과는 반대다.**

instance의 `.profile`을 재보면 두 경로가 `AutoStrategy`에 **다른 입력**을 준다:

| 모델 객체 | `.profile` (instance) | 쓰는 곳 |
|---|---|---|
| `ChatDeepSeek(...)` 직접 | **dict** (모델명으로 채워진다) | live analyst 테스트 |
| `GatewayBoundModel` | **None** | **프로덕션 전부** |

live analyst 테스트는 `create_deep_agent(model=문자열)`로 raw `ChatDeepSeek`를 만든다 —
프로덕션이 절대 만들지 않는 객체다. 프로덕션은 항상 게이트웨이 wrapper를 거치고,
`profile=None`이라 `AutoStrategy`가 `ToolStrategy`로 떨어진다(AGENTS.md 기록과 일치).
그리고 **`ToolStrategy` 경로는 방금 C2로 동작이 확인됐다.**

⚠️ 단, `profile=dict`일 때 `AutoStrategy`가 실제로 `ProviderStrategy`를 고르는지는
**아직 재지 않았다** — 잰 것은 입력의 차이와 "raw는 안 돌고 게이트웨이는 돈다"는 결과다.
결론: F-12는 **테스트가 프로덕션과 다른 객체를 조립해서** 생긴 것으로 보인다.
테스트를 게이트웨이 경로로 옮기는 것이 옳으나, 그건 별도 작업으로 남긴다.

---

### Phase 8-pre: `.env`가 모델 층에 닿지 않고 있었다 (2026-08-15 실측 결함)

라이브 증거 실행(C2·6.1)을 돌리려다 발견했다. **`.env`를 `os.environ`으로 올리는 코드가
레포 전체에 한 줄도 없었다**(grep 0). 그런데 설정을 읽는 경로는 둘이다:

| 경로 | `.env`를 보나 |
|---|---|
| `Settings`(pydantic-settings, `env_file=".env"`) | **본다** |
| `composition.deepseek_api_key()` = `os.environ.get(...)` | **못 본다** |
| `init_chat_model()` (LangChain 내부) | **못 본다** |

실측:

```
Settings.use_tavily : True      ← Tavily는 켜졌다
os.environ DEEPSEEK : EMPTY     ← 같은 .env에 있는데
composition.deepseek_api_key(): None
```

**에러가 나지 않는 것이 핵심이다.** `model_configured=False`로 흘러갈 뿐이라 키를 넣은
사람은 넣었다고 믿는다. 프로덕션은 Cloud Run이 실 env를 주입하므로 안 터진다 —
**로컬에서만 조용히 다른 동작**을 하니 더 늦게 발견된다. 이 세션의 반복 결함
(**조용한 낙하**)과 같은 형태다.

- [x] `composition.load_local_env()` — 진입점에서만 호출, 기존 env 미덮어씀,
      `APP_ENV=prod`면 미실행, 이름만 반환(값 미노출), 10 tests GREEN
  - 🔒 `APP_ENV` 판정은 **손으로 하지 않는다**. 직접 `== "prod"` 비교를 쓰려다 멈췄다 —
        감사 #11이 이미 잡은 결함이고(`APP_ENV=production`이면 가드가 조용히 풀린다)
        `app_env.is_prod()`가 정본이다. 회귀 가드도 이미 있다
  - 🚨 **전량 로딩은 실제로 깨졌다**: 처음엔 `.env` 전체를 올렸더니 **42개 테스트 수집이
        통째로** 실패했다. 실제 `.env`가 `.env.example`에서 파생돼 값 자리에 설명이 남아
        있다 — `RUNTIME_ARTIFACT_MANIFEST_JSON=# prod: schema v2 compact <=30 KiB ...`.
        그래서 **provider 크레덴셜 allowlist만** 통과시킨다. `.env`는 설정 파일이 아니라
        **기입 양식**에 가깝다
  - ⚠️ `pytest_collection_modifyitems`로는 **늦다**(실측). live 테스트의 `skipif`는
        모듈 import(=수집) 시점에 평가되므로 `pytest_configure`에서 올려야 한다
  - 🚨 **`main.py` 모듈 수준 로딩은 넣었다가 되돌렸다.** uvicorn 진입점이지만 동시에
        테스트가 `create_app`을 쓰려고 import하는 모듈이다 — import 부수효과가 테스트
        프로세스 env를 오염시켜 `test_prod_probe_...`가 model_gateway를 "설정됨"으로
        봤다(단독 통과, `test_product_api.py` 뒤에서 실패 — 전체 스위트에서만 드러났다).
        로컬 서버는 실행 쪽에서 준다: `uv run --env-file .env uvicorn ...`.
        **부수효과를 피하겠다고 써놓고 그대로 저질렀다** — 전체 스위트가 잡았다
- [x] `python-dotenv`를 명시 의존으로 승격 — `src/`가 직접 import하므로 전이 의존에
      기대면 부모가 뗄 때 조용히 깨진다
- [x] 🚨 **후속 결함 (2026-08-15 자기점검) — allowlist는 문제를 옮겼을 뿐이었다.**
      위에서 "값 자리에 설명이 남아 있다"를 보고 대응한 것이 **allowlist 축소**였다.
      그런데 좁힌 6개 중 **5개**가 커밋된 `.env.example`에서 바로 그 형태였다
      (`DEEPSEEK_API_KEY`·`OPENAI_API_KEY`·`TAVILY_API_KEY`·`LANGFUSE_PUBLIC_KEY`·
      `LANGFUSE_SECRET_KEY`). 내 `.env`에서 그 5개가 채워져 있어 보이지 않았을 뿐이다 —
      **내 파일과 내 allowlist가 같은 손에서 나와 일치했다**(공허한 일치).

      실측한 파서 분기 — 갈리는 형태는 정확히 **하나**다:

      | `.env` 줄 | `python-dotenv`·`pydantic-settings` | `uv run --env-file` |
      |---|---|---|
      | `KEY=  # 설명` | **`'# 설명'`** ← 비었는데 truthy | `''` |
      | `KEY=` | `''` | `''` |
      | `KEY=real # 설명` | `'real'` | `'real'` |
      | `KEY="v" # 설명` | `'v'` | `'v'` |

      즉 `cp .env.example .env`만으로 `Settings.use_tavily == True`가 되고
      `os.environ["DEEPSEEK_API_KEY"]`가 설명 문구가 된다. 크레덴셜 부재가
      fail-closed가 아니라 **먼 곳의 인증 실패**로 늦게 드러나는 형태다.
  - **소비자마다 방어하지 않았다 — 뿌리를 고쳤다.** `.env.example`의 47줄을
    주석-윗줄 표기로 통일(키 148개 불변, 실값 변경 0). 이러면 `Settings`·
    `load_local_env`·앞으로 생길 소비자가 **한 번에** 닫힌다
  - `load_local_env._is_filled`는 **기존 개발자 `.env`용 방어**로 남긴다(그들은 템플릿을
    다시 복사하지 않는다). M48 DETECTED
  - 재발 방지는 `test_env_key_parity.py`가 소유한다 — 템플릿에 이 형태가 다시 들어오면
    RED. M49 DETECTED
  - 📌 이 건이 **원래 이 테스트가 skip으로 조용히 넘어가서** 드러났다. 새 live 테스트가
    `BIZINFO_CRTFC_KEY`를 못 보고 skip했고, 그 원인을 캐다 파서 분기에 닿았다.
    **skip은 통과가 아니다 — 왜 skip인지 확인하지 않으면 초록은 증거가 아니다.**

---

### Phase 8: 평가 파이프라인 — Langfuse 채택 (신규, 2026-08-15 결정)
**Goal**: eval이 문서가 아니라 **돌아가는 파이프라인**이 된다
**Status**: Pending — 설계 판정 H-9 선행

> **결정**(사용자, 2026-08-15): 평가 파이프라인은 **Langfuse**를 쓴다.
> 현재 레포에 Langfuse는 **0건**이다(연구 문서 1줄 언급뿐) — 완전 신규 도입이다.

#### 무엇을 새로 만들지 않는가 (중요)

`src/domain/interfaces/ports/eval_automation.py`에 평가 계약이 **이미 있다** —
`HoldoutDatasetRef`·`EvalBacktestRun`·`JudgeVerdict`·`PromotionProposal`·
`EvaluationContract`·`EvalRubricRegistry`. PLAN_11이 승격 게이트를 소유한다. (`EvaluationContract`·`EvalRubricRegistry` 는 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)

**Langfuse는 이 포트 뒤의 어댑터다.** 새 평가 개념을 만들면 승격 게이트가 두 벌이 되고,
어느 쪽이 출시를 막는지 모르게 된다. 도너 이식에서 배운 것과 같은 규칙 —
**계약을 넓히거나 어댑터를 꽂되, 개념을 복제하지 않는다.**

| Langfuse 개념 | 대응하는 기존 계약 |
|---|---|
| `dataset.run_experiment(...)` | `EvalBacktestRun` |
| dataset item | `HoldoutDatasetRef` |
| evaluator / score | `JudgeVerdict`·`EvalRubricRegistry` (`EvalRubricRegistry` 는 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| run_evaluator (집계 게이트) | `PromotionProposal`·PLAN_11 승격 게이트 |

#### 라이선스 사실관계 (context7 실확인, 2026-08-15)

| 항목 | 사실 |
|---|---|
| 라이선스 | **MIT** — self-host 시 코어 전 기능이 production 무제한 |
| MIT 코어에 포함 | tracing · observability · prompt management · **evaluations** · dashboards |
| EE 라이선스 필요 | SCIM · 확장 audit log · **데이터 보존(retention) 정책** · 프로젝트 단위 RBAC · 관리 API |
| EE 활성 조건 | `LANGFUSE_EE_LICENSE_KEY` 미설정 시 **EE 코드 경로가 실행되지 않는다** |

**우리가 필요한 것(eval·dataset·experiment·score)은 전부 MIT 코어다.**
LangSmith가 self-host에 enterprise 계약을 요구하는 것과 대비된다.

#### 실제 판정 지점 — 라이선스가 아니라 **배포 선택**

라이선스는 데이터가 어디로 가는지를 정하지 않는다. **배포가 정한다.**

- **Langfuse Cloud**(관리형) → 외부 사업자로 나간다. 이때만 국외이전 논점이 성립한다
- **self-host** → Supabase Seoul 옆에 두면 논점 자체가 없다. 그리고 MIT라 비용·기능 제약도 없다

이 레포의 기존 제약(W0.6 Supabase=Seoul · at-rest pgcrypto · 국외이전 동의서 1줄 ·
`docs/specs/data-classification.md`)을 보면 **self-host가 기본값**이다.

- [x] 8.0 **H-9 판정 — self-host 기본**: eval은 self-hosted Langfuse.
      트레이스 정본은 PLAN_29(LangSmith) 유지, 필요 시 8.2에서 단일화 재검토
  - ⚠️ **Langfuse Cloud를 쓰게 되면** 그때는 국외이전 검토가 필요하다(동의서·DPA).
    self-host인 한 이 항목은 닫혀 있다
- [x] 8.0a ✅ **판정(2026-08-15): 보존을 우리 쪽에서 통제한다 — EE 안 쓴다.**
      ⚠️ **근거 정정(설치본 실측, langfuse 4.14.4)**: 처음엔 "참조만 나가니 보존할
      것이 없다"고 적었으나 **틀렸다**. 실 시그니처는
      `run_experiment(*, name, run_name, description, data, task, evaluators, metadata, ...)`
      이고 **`data`가 실제 아이템을 싣는다** — 실험을 돌리려면 데이터가 있어야 한다.

      정정된 근거: 보존 통제는 **아이템이 데이터셋에 들어갈 때**의 redaction이다.
      `FeedbackFlywheelEntry`가 이미 3단계 게이트(`sme_approved`·`redaction_applied`·
      `assertion_eval_passed`)를 계약으로 갖고 있고, 래퍼는 그것을 우회하지 않는다
      (`DatasetLoader`의 계약 = redaction 통과분만 반환).

      전송 계층에서 지키는 것은 **자유 텍스트 자리를 열지 않는 것**이다 —
      `description`·`metadata`를 아예 전달하지 않는다(M38 검출).
      → `LANGFUSE_EE_LICENSE_KEY` 불필요, MIT 코어만 쓴다는 결론은 유지된다.
- [ ] ~~8.0a 원문~~ ⚠️ **EE 경계 확인**: **retention 정책이 EE**다. 우리 계약에는 이미
      `retention_class`가 있고 PLAN_06이 보존 요건을 갖는다 — Langfuse **안**의 데이터에
      보존정책을 강제해야 한다면 EE가 필요하다. 대안: 보존을 **우리 쪽에서** 통제하고
      (샘플링·기간 제한 적재) Langfuse는 짧은 창만 보게 한다. **이 선택을 먼저 한다**
  - RBAC은 비차단 — W0.6에서 **전원 Admin**으로 이미 결정됨
- [x] 8.0b ✅ **self-host 토폴로지 기동 검증 완료 (2026-08-15)**
  - [x] `deploy/local/langfuse/compose.yaml` 작성(web·worker·pg·clickhouse·redis·minio, 포트 3001)
  - [x] `docker compose config` 통과 · 이미지 6종 pull 완료
  - [x] ✅ **실제로 떴다** — health `{"status":"OK","version":"3.225.2"}`,
        headless init 키(`pk-lf-local-dev-0000`)로 프로젝트 `storeos-eval` 조회 성공
  - 🚨 **세 번 죽고 나서 떴다. 셋 다 fake로는 절대 안 잡히는 것들이다:**
    1. **ClickHouse `ON CLUSTER`** — Postgres 마이그레이션을 **다 통과한 뒤** CH에서
       code 139(`There is no Zookeeper configuration`)로 죽는다. 단일 노드에는
       `CLICKHOUSE_CLUSTER_ENABLED=false`가 필수(migration 쪽 기본값이 true).
       앞부분이 성공 로그로 가득해 끝까지 봐야 보인다
    2. **`ENCRYPTION_KEY`의 YAML 타입 강제** — 값이 전부 숫자(`0000…`)면 YAML이 정수로
       파싱해 `"0"` 한 글자가 되고 worker가 too_small(64자 필요)로 죽는다.
       **따옴표가 보안 설정이 되는 자리다**
    3. **minio 버킷 부재** — 공식 compose는 entrypoint에서 버킷을 먼저 만든다.
       없으면 기동은 되고 **나중에** 이벤트 업로드에서 실패한다(더 나쁜 부류)
  - [x] headless init 도입(공식 계약, context7 확인) — 없으면 첫 로그인·프로젝트·API 키를
        웹 UI에서 손으로 만들어야 해서 로컬 스택이 재현 불가능해진다

#### 착수 (H-9 이후)

- [x] 8.1 ✅ `LangfuseEvalRunner` — `eval_automation` 포트 뒤 어댑터 (2026-08-15).
      `EvalBacktestRun`·`JudgeVerdict`로만 옮긴다 — 새 평가 개념 0건. 클라이언트 미주입·
      빈 evaluator_version·미지 verdict는 fail-closed. 10 tests GREEN, M38 DETECTED.
      잔여: `langfuse` 의존 추가 + 로컬 docker compose 기동 + 실 클라이언트 결선
      (`src/infrastructure/evaluation/`, 기존 `shadow_runtime.py` 옆)
- [x] 8.2 ✅ 트레이스는 **ModelGateway 경계에서** 발행 — 도너 그래프에 콜백을 직접 달지 않는다
      (`test/harness/test_langfuse_boundary.py` 3 센서: 에이전트 트리에 `langfuse`/
      `CallbackHandler` 0건 · import 표면은 `src/infrastructure/evaluation` 하나 · 역방향도 차단)
  - 🔒 콜백을 그래프에 달면 redaction 이전 원문이 나간다. `trace_policy`
    (`metrics_only`/`redacted_trace`/`debug_trace`/`eval_trace`)가 이미 계약에 있다
- [x] 8.2a ✅ **트레이스 싱크 단일화 — hosted LangSmith를 접었다 (2026-08-15, 사용자 판정)**
  - **왜**: "관측=LangSmith(hosted), 평가=Langfuse" 분리는 AGENTS.md가 **스스로 경고한
    상태**를 만든다 — *싱크가 둘이면 국외이전 표면이 두 배다.* Langfuse를 self-host로
    고른 이유가 정확히 그것을 피하려는 것이었다. 게다가 실측상 LangSmith는 **애초에 안
    돌고 있었다**(`LANGSMITH_API_KEY` 비어 있음), `OTEL_EXPORTER_OTLP_ENDPOINT`도 비어
    있어 `OtelTraceExporter`가 no-op이었다 — **트레이스가 아무 데도 안 나가고 있었다**
  - **메커니즘은 안 바꿨다.** PLAN_29의 자산은 LangSmith가 아니라 OTel 경로다
    (`OtelTraceExporter` + `prepare_trace_export`의 fail-closed redaction). 목적지만
    `/api/public/otel/v1/traces`로 돌렸다
- [x] 8.2b ✅ **LangSmith 배선 제거 (2026-08-15, 사용자 지시)** — 처음엔 "비활성 존치"로
      뒀으나 사용자가 *"더이상 사용하지 않아 제거해줘"* 로 정리했다. 제거 범위:
  - 코드: `observability/langsmith_tracer.py`(삭제) · `composition.build_langsmith_tracer`(삭제) ·
    `build_active_runtime_tracer(langsmith_tracer=)` 파라미터 · `_trace_sink_configured`의
    LangSmith 갈래 · `RuntimeTracePublisher`의 fan-out 다리(이제 **단일 싱크 export**)
  - 테스트: `test_langsmith_tracer.py`·`test_langsmith_live.py`(삭제), publisher/composition/
    outbox-recon/deploy 계약 테스트 갱신
  - 설정: `LANGSMITH_*` env 4종(`.env`·`.env.example`), `pyproject` 직접 의존,
    CI 시크릿·workflow env, GCP bootstrap 시크릿 키(`LANGSMITH_API_KEY`→`LANGFUSE_SECRET_KEY`)
  - 비용 모델: `release_gates.monthly_cost_model(langsmith=)` → `observability=`
  - ⚠️ **`langsmith` 패키지 자체는 못 지운다** — LangChain의 전이 의존이다
    (`langchain_core/tracers/langchain.py`). 지운 것은 **우리 배선**이고, 직접 의존
    목록(`test_langchain_ecosystem._ECOSYSTEM`)에서만 내려갔다. "제거했다"를
    "패키지가 사라졌다"로 읽으면 틀린다
  - ⚠️ **운영 readiness가 fail-closed로 바뀐다**: prod trace sink 조건이 이제
    `OTEL_EXPORTER_OTLP_ENDPOINT` 하나뿐이라, 운영 Langfuse 인스턴스(**PLAN_34** 소유)가
    뜨기 전까지 그 게이트는 닫혀 있다. 이건 결함이 아니라 의도다 — 예전엔 LangSmith
    3종 env로 통과했지만 **실제로는 아무 트레이스도 안 나가고 있었다**
  - 🚨 **"보내진다"와 "쓸 수 있다"는 다르다.** 첫 관통에서 span은 도착했는데
    `sessionId: null`이었다 — 속성이 `langsmith.*` 이름이라 Langfuse가 generic metadata로만
    저장했다. 공식 매핑(context7 확인)은 `langfuse.session.id`/`session.id`다.
    도착을 확인하고 멈췄으면 **세션 묶기가 죽은 채로** 초록이었을 것이다
  - 🔒 **싱크 교체가 정보를 넓히는 구실이 되면 안 된다.** 이름만 바꾸고
    (`langsmith.*`→`storeos.*` + 매핑 필드 하나) 필드 집합은 동일하게 뒀다. Langfuse가
    `langfuse.user.id`를 읽지만 **주지 않는다** — `actor_id`·`actor_role`은 이전에도
    지금도 미노출이다. `test_trace_schema.py`가 회귀가드로 고정한다
  - 🔒 **OTLP 인증은 `LANGFUSE_*`에서 파생**한다(`_otlp_auth_headers`, M51 DETECTED).
    `OTEL_EXPORTER_OTLP_HEADERS`에 손으로 넣으면 같은 키가 두 출처가 되고, 갱신 때 한쪽만
    바뀌면 트레이스가 **조용히 401**로 죽는다 — exporter는 배치라 호출부에 예외를 던지지
    않는다. 명시 env가 있으면 그것이 이긴다(다른 collector 경로를 막지 않는다)
  - **실측 관통**(프로덕션 조립 그대로, 헤더 env 없이):
    `export(): True` · `sessionId: session-otlp-derived-auth` · `userId: None` ·
    속성 접두사 `['langfuse','payload','storeos']`
  - 벤더 이름을 우리 필드 접두사로 쓴 것이 애초의 실수였다 — 싱크를 바꾸는 순간 이름이
    거짓말이 된다. 우리 필드는 `storeos.*`로 낸다
- [~] 8.3 골든 데이터셋 → Langfuse dataset 동기화 (**단방향**: repo가 정본)
  - [x] **아이템 형태를 닫았다**(`langfuse_dataset.require_ref_only`, M41 DETECTED).
        `DatasetLoader`의 원래 계약은 `Sequence[Any]`였고 "redaction 통과분만"은
        docstring에만 있었다 — 이 세션의 반복 결함(`AlwaysGrounded`·`ConsoleNotifier`·
        `InMemoryStore`)과 같은 형태다. 닫힌 키 집합(`case_key`·`input_ref`·
        `expected_output_ref`·`required_events`) + 참조 형태 + `REQUIRED_SPAN_NAMES` 어휘.
        **자유 텍스트를 담을 자리가 없으면 원문이 실릴 수 없다.**
  - [x] 검증기가 **배선돼 있다**(M40 DETECTED — 배선만 끊어도 빨개진다)
  - [x] ✅ **실 인스턴스로 관통 검증 완료 (2026-08-15)** —
        `test/e2e/evaluation/test_langfuse_experiment_live.py` 5 PASS
  - 🚨 **fake가 가리고 있던 것이 또 나왔다**: SDK의 `LocalExperimentItem`은 키가
        `input`·`expected_output`·`metadata`로 **고정**이다. 우리 ref-only 형태를 그대로
        넣으면 서버가 **예외 없이 건너뛴다**:
        `Item 0 failed: Experiment Item is missing input. Skipping item.` → `item_results: 0`.
        실험이 "성공"으로 끝나고 점수가 0건이면 상류에서 **"실패가 없다"로 읽힌다.**
    - `to_experiment_items`가 참조-only를 유지한 채 SDK 형태로 옮긴다(M45 DETECTED)
    - `_require_every_item_ran`이 보낸 개수 ≠ 돌아온 개수를 **거절**한다(M44 DETECTED).
      `check_source_health`에 적용한 것과 같은 규칙 — 빈 결과와 '위반 없음'은 다르다
  - 📌 **방향이 곧 보안 경계다**: DB `eval_golden_cases`는 테넌트 데이터(RLS·store_id·
        attestation)라 밖으로 나가면 안 되고, repo 골든은 git이 소유해 리뷰를 거친다.
        Langfuse가 정본이면 UI에서 고친 데이터셋이 **코드 리뷰 없이** 승격 기준을 바꾼다
- [x] 8.4 ✅ `run_evaluators` → PLAN_11 승격 게이트 결선. 게이트 판정은 **우리 코드**가 소유
      (`test/security/test_promotion_gate_single_owner.py` 6 tests, M42·M43 DETECTED)
  - 🚨 **실측 발견 — `server_generated`는 증거가 아니라 주장이다.**
    `0043_eval_trust_boundary.sql`의 트리거는 `BEFORE UPDATE OR DELETE`라 **이미 들어간
    행을 불변으로** 만들 뿐, 누가 `true`로 INSERT하는지는 막지 않는다. CHECK도
    `evidence_ref`가 참조 모양인지만 본다. 즉 프로세스 안에 새 eval 러너가 생기면
    (= Phase 8이 하려는 일이 정확히 그것이다) 승격 자격이 있는 증거를 **스스로 만들 수 있다**.
    Phase 7.3에서 만난 결함과 같은 형태 — *게이트가 돈 증거가 아니라 돌았다는 주장을 검사한다.*
    같은 `app` 롤로 들어가므로 DB로는 못 막는다 → **증거를 쓰는 모듈이 하나임을 센서가 고정**한다
  - `run_evaluators`·`composite_evaluator`는 래퍼가 **넘기지 않고 필드도 없다** — 자리를
    만들지 않는다. 어댑터 공개 표면은 `run_backtest`·`judge` 둘뿐이다
  - ⚠️ `lab01_calc_accuracy`·`lab01_eligibility_exposure`는 노무사 Ed25519 서명 대상이다.
    **Langfuse 점수가 그 사인오프를 대체하지 않는다**
- [x] 8.5 ✅ env·시크릿(`LANGFUSE_*`) `.env.example` 등재 + `test_env_key_parity` 통과
- [x] 8.6 ✅ `pyproject.toml` `langfuse>=4.14.4,<5` + 하한 근거 주석(시그니처를 실측한 버전)

#### ⚠️ Phase 8이 **자기 자신에게** 같은 병을 냈다 (2026-08-15 자기점검)

이 플랜의 주제는 **착지 ≠ 활성화**다. 그 기준으로 Phase 8을 다시 재보니:

    grep "LangfuseEvalRunner("      src/  → 0건
    grep "LangfuseExperimentClient(" src/ → 0건   (테스트만 만든다)

**어댑터는 실 서버 상대로 동작이 검증됐지만(8.3 live 5 PASS), production에서 조립되지
않는다.** PLAN_45가 도너에 한 것과 정확히 같은 상태다 — 그리고 도너 트리를 지키는
`test_donor_reachability.py`는 `src/infrastructure/evaluation/`을 **보지 않아서**
이 공백이 어떤 센서에도 걸리지 않았다.

##### 그래서 지금 배선하지 않는 이유

- 승격 경로는 `PostgresGoldenEvalRunner`(서버 궤적 러너)를 쓴다. **8.4가 승격 판정의
  단일 소유자를 PLAN_11로 고정**했으므로 Langfuse를 그 경로에 꽂으면 게이트가 두 벌이 된다
- Langfuse 어댑터가 담당하는 것은 **실험/백테스트**인데 그것을 **주기적으로 돌리는 소비자가
  아직 없다**(스케줄러 배선은 PLAN_34 rollout 소유)

지금 composition에 조립하면 호출자 없는 조립이 되어 **공허함이 한 층 내려갈 뿐**이다.

##### 대신 한 것 — 공백을 코드로 등재

`test/harness/test_langfuse_boundary.py`에 도달성 항목을 추가했다(M46 DETECTED).
누군가 배선하면 이 센서가 **빨개지고**, 그때 등재를 내리면서 아래 잔여도 함께 닫히도록
강제한다 — `INTENDED_UNREACHABLE`이 도너 트리에 대해 하는 일과 같은 규칙이다.
실패 메시지에 "승격 경로에 꽂은 것이 아닌지 확인하라"는 경고도 함께 넣었다.

- [ ] **8.7 실험 스케줄러가 생길 때 Langfuse 어댑터를 배선한다** (PLAN_34 rollout 이후)

#### Quality Gate
- [x] H-9 판정 기록됨, 판정 전 어댑터 비활성(fail-closed)
- [x] eval 경로에서 PII 원문 유출 0 — `pytest -m security` 신규 케이스 포함
      (`test_eval_dataset_ref_only.py` 17 tests, `test_promotion_gate_single_owner.py` 6 tests)
- [x] 승격 판정의 **단일 소유자**가 PLAN_11임이 테스트로 고정
- [x] ✅ **실 인스턴스 검증 완료 (2026-08-15)** — compose 기동 → headless init →
      어댑터 전 체인(`LangfuseEvalRunner` → `LangfuseExperimentClient` → 실 SDK → 실 서버)
      관통. 5 live tests PASS. 착지 ≠ 활성화의 마지막 한 칸이 채워졌다

---

### Phase 9: 도구 대화 왕복 (F-13, 신규 — 2026-08-15 실측)
**Goal**: 툴을 부른 뒤 **두 번째 모델 호출**이 살아남는다
**Status**: ✅ **완료 (2026-08-15)** — 왕복 복구 + 스캐너 확장. RED 2건 해소

#### 무엇이 깨져 있나

프로덕션 조립으로 analyst live 테스트를 다시 쓰다가 실 DeepSeek 호출에서 터졌다:

```
KeyError: 'tool_call_id'
langchain_core/messages/tool.py:130 → tool_call_id = values["tool_call_id"]
```

체인:

1. 에이전트가 툴을 부르고 히스토리에 `ToolMessage(tool_call_id="call_00_…")`가 쌓인다
2. `_messages_payload`가 **모든** 메시지를 `{"role","content"}`로 납작하게 만든다
   → `tool_call_id`도, AIMessage의 `tool_calls`도 **사라진다**
3. `deepseek_provider._to_messages`가 그 dict를 `ChatDeepSeek.invoke()`에 넘긴다
4. LangChain이 `role="tool"` dict를 ToolMessage로 되돌리려는데 id가 없다 → KeyError

**API 없이 재현된다**(`test/unit/agents/test_message_roundtrip.py`):
`tool_call_id 보존: False` · `tool_calls 보존: False` · `round-trip: KeyError`

#### 왜 지금까지 안 잡혔나

**C2는 한 턴만 잰다.** 사용자 메시지를 보내고 `tool_calls`가 돌아오는 것까지다 —
ToolMessage를 **되돌려 보내는** 두 번째 턴이 없다. 그래서 "툴이 발화한다"가 참인 채로
"루프가 돈다"가 거짓일 수 있었다. F-11을 고쳤더니 그 **다음 칸**이 비어 있었다.

📌 이것이 F-12의 진짜 정체일 가능성이 높다. 이전 analyst 테스트가 300초를 넘긴 것은
구조화 출력 미지원이 아니라 **루프가 두 번째 턴에서 계속 깨졌기** 때문일 수 있다.

#### 왜 급히 때우지 않나 — 보안 경계 변경이다

- `tool_call_id`는 provider가 만든 **불투명 id**라 PII가 없다. 그냥 실으면 된다
- 그러나 AIMessage의 `tool_calls`는 **인자(args)** 를 싣고, 인자는 **런타임 데이터**다.
  Phase 3B가 `tool_schemas`를 별도 필드로 뺄 때 명시한 규칙이 걸린다:
  *"여기 실리는 값은 코드에서 파생된 것뿐이다. 런타임 데이터가 들어오면
  PII 스캐너(= `messages`만 본다)를 우회하는 구멍이 된다."*

즉 `tool_calls`를 그냥 실으면 **인자가 스캔을 우회한다.** 스캐너·redaction이 인자까지
보도록 넓히는 것이 함께 가야 한다. 잘못 때우면 크래시가 **조용한 유출**로 바뀐다 —
지금은 fail-closed(크래시)라 그쪽이 낫다.

- [x] 9.1 ✅ `tool_call_id` 왕복 — 손실 지점이 **둘**이었다(`_messages_payload`·`_to_messages`)
- [x] 9.2 ✅ `tool_calls` 왕복 + 스캐너가 도구 인자를 보도록 확장
  - 🚨 **첫 시도가 정상 호출을 전부 차단했다.** content 밖 필드를 통째로 재귀 검사했더니
    OpenAI 형상의 `function.name` 키가 person-name 탐지기를 때렸다 — 값이 아니라
    **키 이름 충돌**이다. 인자만 겨냥하도록 좁혔다
  - 🚨 **두 번째로 기존 가드에 걸렸다.** `_contains_unredactable_person_identity`가
    `alias in {"name","full_name","이름","성명"}`으로 키를 본다. OpenAI의 `function.name`이
    그대로 걸린다 → **payload는 우리 형상**(`{"id","tool","arguments"}`)으로 두고
    OpenAI 변환은 **전송 경계**(`openai_provider._to_messages`)에서 한다.
    계층도 그쪽이 맞다 — 게이트웨이가 검사하는 것은 우리 형상이고 wire format은 provider의 일이다
- [x] 9.3 ✅ 프로덕션 조립 live 루프 — `test_analyst_structured_output_live.py` 재작성

#### F-12 실측 — "풀렸다"가 아니라 "대체로 된다"

F-13을 고치자 analyst가 실제로 구조화 출력을 냈다. 이전 판의 300초 초과는 F-13이었다.
다만 **완전히 사라지지는 않았다**:

| recursion_limit | 결과 |
|---|---|
| 12 | 상한 초과 — 조회 툴 5개를 한 턴에 부르니 빠듯했다(결함 신호 아님) |
| 30 | **5 pass / 1 fail** — 나오지만 **항상은 아니다** |

`ToolStrategy` + DeepSeek이 간헐적으로 구조화 출력에 도달하지 못한다. 그래서 그 테스트는
차단 게이트가 아니라 **`capability`(능력 측정, 비차단)** 로 둔다 — 한 번 실패가 아니라
**비율 하락**이 신호다. 차단 게이트로 쓰면 CI가 무작위로 빨개진다.

#### 왜 C2가 이것을 못 봤나 — 되짚어 기록한다

C2는 **한 턴**만 잰다. "툴이 발화한다"가 참인 채로 "루프가 돈다"가 거짓일 수 있었다.
F-11을 닫고 나서야 그 다음 칸이 비어 있다는 것이 보였다. 게이트를 세울 때
**그 게이트가 덮는 칸의 경계**를 함께 적어야 한다는 교훈.

---

## Risk Assessment

| 리스크 | 확률 | 영향 | 완화 |
|---|---|---|---|
| ~~grounding ON으로 알림이 **과차단**~~ | — | — | ✅ **해소(실측 2026-08-15)**: 과차단 0/12, 차단 효용 12/12. 임계 조정 불요 |
| ~~reasoner 슬롯 **비용 급증**~~ | — | — | ✅ **해소(실측 2026-08-15)**: 0.486 KRW/호출. 1,000건/일에서도 월 ≈1.5만원 — 차단 요인 아님 |
| ~~`PolicySnapshot` 필드 추가가 frozen 스냅샷 해시를 깬다~~ | — | — | ✅ **해소(실측)**: `snapshot_hash`는 `f"static:{tenant}:hitl-{ms}:{digest}"` 포맷 문자열이라 **필드 집합을 덮지 않는다**. `embedding_provider`/`embedding_model`도 같은 성질 — 선례 일치. 필드 추가가 해시를 깨지 않는다 |
| `InAppNotifyDriver`가 **어디에도 조립돼 있지 않다** | — | 높음 | ⚠️ **확정(실측)**: `drivers/notify.py:49`에 존재하나 `src/` 생성 지점 **0**. Phase 2는 도너 배선만이 아니라 **골격 인앱 채널 자체를 처음 꽂는 일**이다 — 2.3보다 앞에 2.2b로 분리 |
| (c) 소스헬스 러너 신규 작성이 **PLAN_34 배포와 얽힘** | 중 | 중 | Phase 6에서 판정만 하고 착수는 별도 |
| 도너 라이선스가 **제약을 가질 가능성** | 낮 | 높음 | Phase 6.4 전 사람 확인. 팀 자체 산출물이면 형식 기록만 |
| **온라인 에이전트의 툴이 발화하지 않는다**(F-11) | — | 높음 | ⚠️ **확정(재현)**: 실 provider가 `tool_calls`를 만들지 못한다. Phase 3B. **Phase 5 C2 게이트가 이것에 막힌다** |
| `response_format` subagent가 **수렴하지 않는다**(F-12) | — | 높음 | ⚠️ **확정(재현)**: `ToolStrategy` 합성 툴 호출을 기다리다 recursion limit. 잠복 중이며 Phase 6.1이 깨운다 |
| payload에 도구 스키마를 실으면 **PII 스캐너 형상 계약이 흔들린다** | 중 | 중 | Phase 3B 설계 B안(별도 필드)이 이 위험 자체를 회피한다 — 그래서 B를 권한다 |
| Langfuse 도입으로 **트레이스 싱크가 둘** | 높 | 높음 | Phase 8.0 H-9 판정 전 어댑터 비활성. self-host면 국외이전 논점 소멸 |
| LangChain 생태계 **버전 이동**으로 seam 계약이 조용히 어긋남 | 중 | 높음 | `test/harness/test_langchain_ecosystem.py` 상시 센서 — 설치본 API 표면을 실제로 만져 확인 |

---

## Rollback Strategy

| Phase | 되돌리기 |
|---|---|
| 1 | 센서 파일 2개 삭제 — production 무영향 |
| 2 | `notifier=` 주입 제거 → `ConsoleNotifier` 복귀(단, 1.2 센서가 RED로 돌아감) |
| 3 | `model_route` 리터럴·정책 필드 되돌림. **마이그레이션이 붙으면 down 스크립트 필요** |
| 4 | 문서만 — 무영향 |
| 5 | `PLAN_45` Phase 3.5b 롤백 전략 승계 |
| 6 | 판정 단계라 코드 변경 전 되돌림 자유 |
| 7 | 독립 PLAN 분리 — 착수 전 취소 가능 |

---

## 사람 결정 필요

### ✅ 결정됨 (2026-08-15)

| # | 항목 | 결정 |
|---|---|---|
| H-1 | **(c) 소스헬스축** | **살린다** — `batch/` 러너 신규 작성 + PLAN_34 Cloud Run Job 배포. MON-03의 "없음을 증명하지 못한다"가 프롬프트가 아니라 코드로 강제된다 |
| — | **착수 순서** | **P0 먼저** (Phase 1→2→3). PLAN_45 잔여는 Phase 5로 |
| H-10 | **평가 파이프라인 = Langfuse** | 채택. 기존 `eval_automation` 포트 **뒤의 어댑터**로 들어간다(개념 복제 금지). Phase 8 |
| H-11 | **LangChain 생태계 우선** | 규약으로 승격 — `AGENTS.md`에 명문화 + `test/harness/test_langchain_ecosystem.py`가 코드로 강제. 출력 파서·구조화 출력·에이전트 루프를 **손으로 짜지 않는다** |

### ✅ 결정됨 (2026-08-15, 2차 — **사람 판정 전량 종료**)

| # | 항목 | 결정 | 여는 것 |
|---|---|---|---|
| **H-5** | PLAN_45 5.3 인가 모델 | **D — 신원 3축 분할**. `CallerIdentity`+`ExecutionPin`+`InvocationRef`, 게이트가 티어별로 필요한 축만 요구 | Phase 7 · 6.1 |
| **H-12** | 도달 가능 도구 7종 | **ToolRegistry에 등재**. R-tier·quota·`tool_audit_sink`를 받는다 | Phase 7.4 |
| **H-13** | R-tier 배정표 | **retrieval 5 = R0** · **draft = R1** · **emit_signal = R2**(ReviewGate가 이미 게이트하므로 이중 승인은 걸지 않는다) | Phase 7.4 |
| **H-2** | (b) 검색축 | **살린다 — R2 티어.** `PolicyBoundSearch`·`TavilySearcher`·`analyst`·`searcher` 배선. ⚠️ **Phase 3B 선행 필수**(subagent가 `response_format`을 쓴다) · Tavily 키 필요 | Phase 6.1 |
| **H-3** | review 슬롯 모델 | **`deepseek-reasoner` 확정.** 비용은 실 키로 별도 실측 | Phase 3 종결 |
| **H-8** | Phase 3B 설계 | **B+ — 계약 표면은 1급 필드, 합류는 게이트웨이 안에서.** 실측이 순수 B를 배제했다(Provider가 payload만 받고, 예산 추정이 payload 전체를 센다) | Phase 3B |
| **H-9** | 트레이스 싱크 | **self-host 기본.** Langfuse가 MIT이고 평가가 코어에 포함되므로 Seoul 리전 self-host면 국외이전 논점이 없다 | Phase 8 |
| **H-10** | Langfuse EE retention | **일단 MIT로 시작, 필요해지면 재판정.** 실 데이터량·보존 요구를 본 뒤 결정 | Phase 8 |
| **H-4** | 도너 라이선스·출처 | **팀 자체 산출물**(zip = 사용자 제작). 외부 라이선스 의무 없음 → NOTICE에 **출처·이식 경위만 형식 기록** | Phase 6.4 |
| **H-7** | capability 지시 매핑 | **mon03만 유지.** 나머지는 fail-closed가 안전한 기본값이고, mon03가 실제로 도는 걸 본 뒤 확장 | 범위 확정 |

### ⏳ 미결 — **판정이 아니라 외부 입력·자원 대기**

| # | 항목 | 무엇이 필요한가 |
|---|---|---|
| H-6 | E2E 시크릿 | `E2E_USER_EMAIL`·`E2E_TEST_SECRET` **값**. 커밋 금지 자산이라 사람이 환경에 넣어야 한다 |
| — | 실 키 실측 | DeepSeek(툴 호출·reasoner 비용) · Tavily(검색축) |
| — | LAB-01 검수 | 독립 노무 전문가 Ed25519 서명. **에이전트가 대신할 수 없다** |

---

## Progress Tracking

- Phase 1 (결함 센서): ✅ 100%
- Phase 2 (알림 배선): ✅ 100%
- Phase 3 (근거 대조): ✅ 100%
- **Phase 3B (모델 경계 복구)**: ✅ 100% — 뮤테이션 6/6 DETECTED. Phase 4·5·6.1 잠금 해제
- **Phase 4 (계약 고정)**: ✅ 100% — 뮤테이션 M20 DETECTED. PLAN_45 §7 미결 3건 종료
- **Phase 5 (3.5b·C2)**: ✅ 100% (코드) — 5.1~5.4. 잔여는 코드가 아니라 **증거**(실 키 루프 1회)
- **Phase 6 (자산 처분)**: ✅ 100% — 6.1~6.5. 6.3에서 21개 모듈이 `INTENDED_UNREACHABLE`에서 내려갔다
- **Phase 7 (신원 분할)**: ✅ 100% — 뮤테이션 M20~M27. 거짓 권위 **3건 실물 적발**
- **Phase 8 (Langfuse eval)**: ✅ 100% — 8.0~8.6. 실 인스턴스 관통 5 PASS.
  8.7(스케줄러 배선)은 **PLAN_34 rollout 소유**로 이관 — 지금 조립하면 호출자 없는 조립이 된다
- **Phase 9 (도구 대화 왕복)**: ✅ 100% — F-13 해소. 루프가 두 번째 턴에서 살아남는다

**총 9 Phase · 완료 9 · 잔여 0.** 코드 잔여는 없고, 남은 차단은 전부 *외부 입력*
(노무사 Ed25519 서명 · hosted rollout 자원)이다. 이 표의 정본은 `PLAN_00 §1.1` L57이다.

> ⚠️ **이 절은 2026-08-15에 본문과 어긋난 채로 남아 있었다** — Phase 본문과 레지스터는
> 전 Phase 완료를 말하는데 여기만 "완료 7 · 잔여 2 · Overall 35%"였다. 이 플랜이 세 번
> 지적한 *"주석이 코드보다 위험할 수 있다"* 가 자기 문서에서 재발한 것이다. 진척률은
> 본문을 고칠 때 **같은 커밋에서** 갱신한다 — 나중에 맞추면 그 사이 읽는 사람이 틀린다.

### 종료 후 자기점검에서 나온 것 (2026-08-15)

composition root 진입점 **71개**를 전수로 재서, 호출자·테스트가 **둘 다 0건**인 것을 찾았다:

| 진입점 | 소유 | 판정 |
|---|---|---|
| `build_nts_business_driver` | PLAN_02/37 Phase 2 | 범위 밖 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| `build_knowledge_ingestion` | PLAN_32 A10 | 이미 등재된 잔여 |
| **`run_source_watch`** | **PLAN_46 6.2a** | 🔴 소유 PLAN이 **완료라고 표시한 유일한 항목** |

6.2a는 부품(`detect_all`·저장소·변환)을 M32~M35로 전부 검증했지만 **그것들을 묶는 조립을
한 번도 실행하지 않은 채** 완료로 표시했다. `[[seam-verification-both-sides]]`의 네 번째
재발이다. → `test/integration/test_source_watch_live.py`로 닫았다(자매 진입점
`ingest_bizinfo_grants`·`ingest_law`가 이미 쓰는 관례를 그대로 따른다).

**첫 진단은 틀렸다.** 처음엔 "`run_source_watch`에 production 호출자가 0건"을 결함으로
등재하려 했으나, 자매 진입점도 전부 0건이고 그것이 배치 진입점의 **정상 상태**다
(스케줄러는 PLAN_34 A.12 소유). 게다가 도달성 등재의 정본은 `test_donor_reachability.py`의
`_SOURCE_HEALTH_AXIS`에 **이미 있었다** — 다른 파일에 두 번째 원장을 만들면서 첫 원장과
반대되는 주장을 할 뻔했다. **등재하기 전에 기존 원장을 먼저 찾는다.**

**기준선(2026-08-15)**: `pytest --collect-only` = **3235 tests**
(Phase 1~3 + 생태계 센서 반영. 커밋 `2cf10dd`, security 459)

---

## Notes & Learnings

- (2026-08-15) **착지 ≠ 활성화.** PLAN_45는 94파일을 착지시키고 614 테스트를 GREEN으로
  만들었지만, 그 절반이 production에서 도달 불가였고 두 개의 안전 속성이 꺼져 있었다.
  테스트 통과는 배선을 증명하지 않는다 — 세 번째 사례다
  (`InMemoryStore` → `notifier_seam` → `AlwaysGrounded`).
- (2026-08-15) **optional 파라미터 + dev 기본값은 배선 결함의 온상이다.** 도너가
  테스트 편의로 둔 기본값이 production 조립에서 조용히 채택된다. 예외를 던지는 필수
  파라미터였다면 셋 다 첫날 잡혔다.
- (2026-08-15) **주석이 코드보다 위험할 수 있다.** `instructions.py:43`은 존재하지 않는
  안전 속성("검토함에 쌓인다")을 서술하고 있었다. 읽는 사람은 그것을 믿는다.
- (2026-08-15) 계약 충돌 두 건(**모델 슬롯**·**신원 축**)은 같은 모양이다: 도너 개념이
  골격 계약에 안 맞을 때, 정직한 해법은 **필드를 지어내는 것이 아니라 계약을 넓히는
  것**이다. 그리고 둘 다 골격 안에 이미 선례가 있었다(`embedding` 라우트, `ProductIdentity`).
- (2026-08-15) **"채널을 열었다"와 "채널이 흐른다"는 다르다.** PLAN_45 Phase 3.1이
  `ModelResult.tool_calls`를 추가하며 "도구 호출 채널을 열었다"고 기록했다. 사실이다 —
  포트에 필드가 생겼다. 그런데 **그 필드를 채우는 production 코드를 아무도 쓰지 않았다**
  (`grep "ModelToolCall(" src/` = 0). 계약을 넓히는 것은 절반이고, 나머지 절반은
  **양쪽 끝을 잇는 일**이다. 다음부터 계약을 넓히면 `src/`에 생산자와 소비자가
  **각각 최소 1개** 있는지 같은 PR에서 확인한다.
- (2026-08-15) **접합부 양쪽 규칙의 세 번째 재발**(F-13). 이번 형태는 특히 교활했다 —
  하류(seam→ReAct)를 검증하는 테스트가 13건 있었고 전부 GREEN이었다. 그 테스트들이
  `ModelToolCall`을 **직접 만들어 넣었기 때문**이다. 테스트가 상류의 부재를 가려줬다.
  **fake를 만드는 손이 곧 검증되지 않은 가정이다.**
- (2026-08-15, 종료 후 자기점검) **접합부 양쪽 규칙의 네 번째 재발**(6.2a `run_source_watch`).
  이번엔 부품을 전부 검증하고 **조립만** 빼먹었다. 부품 커버리지가 높을수록 조립의 공백이
  덜 보인다 — 뮤테이션이 M32~M35까지 잡히고 있으니 "덮였다"고 읽힌다. 진단법은 커버리지가
  아니라 **호출 그래프**다: 진입점을 전수로 세고 호출자·테스트가 둘 다 0인 것을 찾는다.
- (2026-08-15, 종료 후 자기점검) **등재하기 전에 기존 원장을 찾는다.** 같은 사실에 대한
  두 번째 원장을 다른 파일에 만들 뻔했고, 그 둘은 **서로 반대되는 주장**을 하고 있었다
  (`test_donor_reachability._SOURCE_HEALTH_AXIS`는 "배선 완료", 새 센서는 "미배선").
  그리고 새 카테고리를 발명하기 전에, 자매 진입점이 이미 쓰는 관례
  (`test/integration/test_*_live.py`)가 답이었다. **관례가 있으면 관례가 정답이다.**
- (2026-08-15) **프레임워크가 이미 푼 문제를 우리가 다시 풀지 않는다.** F-12의 정답은
  JSON 파서를 짜는 게 아니라 LangChain `ToolStrategy`/`ProviderStrategy`가 요구하는
  계약(`bind_tools`가 스키마를 받고, 응답이 `tool_calls`를 싣는다)을 **만족시키는** 것이다.
  이 원칙을 `AGENTS.md`에 규약으로 올리고 `test/harness/test_langchain_ecosystem.py`로
  강제한다 — 규약은 문서에만 있으면 다음 사람이 모른다.
- (2026-08-15, Phase 7) **필수 필드는 거짓말을 만든다.** `RuntimeIdentity`가 20개 필드를
  전부 요구하자, 그래프가 없는 호출자(OKF 인입 워커)는 통과를 위해 `"g1"`·`"p1"`·`"a1"`을
  **발명했다**. 필드를 필수로 두면 값이 채워지는 것은 맞지만 **참이 되지는 않는다** —
  그리고 게이트는 채워진 값을 진짜로 읽는다. 없을 수 있는 것은 없다고 **말할 수 있어야**
  한다. 빈 문자열은 답이 아니다("빠뜨렸다"와 구분되지 않는다). 자기 서술하는 값이 답이다.
- (2026-08-15, Phase 7) **두 발명품의 합의는 증거가 아니다.** OKF vision 경로는 신원과
  정책 **양쪽**에 `"pv1"`/`"mp1"`을 심었고, 게이트웨이의 버전 일치 검사는 그래서 통과했다.
  검사가 도는 것과 검사가 무언가를 증명하는 것은 다르다. 이 부류를 찾는 방법: **비교의
  양변이 같은 손에서 나왔는지** 본다. 같은 손이면 그 검사는 장식이다.
- (2026-08-15, Phase 7) **주석이 서술하는 보증의 유효 범위를 의심한다.** `build_signal_spec`은
  "MCP에 있어도 `ReviewGate`가 게이트한다"고 적혀 있었다. 참이지만 **호출자가 우리
  에이전트일 때만** 참이다. 보증을 읽을 때는 "누가 부를 때 참인가"를 함께 물어야 한다 —
  이 PLAN에서 세 번째로 주석이 코드보다 위험했던 사례다.
- (2026-08-15, Phase 7) **`spec is None → return`은 조용한 면제다.** `seal_subagent`가
  레지스트리에 없는 도구를 통과시키고 있었고, 도너 도구 전부가 레지스트리 밖이었다 —
  즉 "subagent 상한 R1"은 도너에 대해 **한 번도 적용된 적이 없었다**. 모르면 통과가
  아니라 모르면 거부여야 한다. 같은 판단을 `tier_gated`의 미등록 도구 처리에 적용했다.
