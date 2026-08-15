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

- [ ] production 조립이 도너 dev 스텁으로 떨어지면 **테스트가 실패**한다
- [ ] MON-03 판정이 근거 대조를 실제로 통과해야 알림이 된다
- [ ] 알림이 stdout이 아니라 인앱 직접전달 또는 outbox로 간다
- [ ] 도너 미도달 모듈이 **의도된 목록**과 일치한다(우발적 dead code 0)
- [ ] `PLAN_45` Phase 3.5b·C2 최종 게이트 통과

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
| `mcp_seam` · `mcp/{server,handlers}` · `mcp_client` | PLAN_45 Phase 5 소유 |
| `dossier_*` · `deep_agent_jobs` | Phase 3.5b 진행 중(본 PLAN Phase 5) |

#### (b) 검색·subagent 축 — **판정 필요**

`search_seam` · `external/{tavily_searcher,search_cache}` · `tools/search` ·
`middleware/{query_masking,search_budget,source_tier}` · `subagents/{analyst,searcher}` ·
`domain/agents/interfaces/search` · `value_objects/{search_budget,search_result,source_tier}`

patrol에 검색 툴이 없고 subagent도 넘기지 않아 전부 dead.
✅ 좋은 소식: **게이트 밖 외부 검색이 production에 없다.**
⚠️ 이 축을 켜는 것은 PLAN_45 5.3(인가 모델) 판정에 종속된다 — 켜는 순간
`ToolPolicyGateway` 밖의 외부 호출이 생긴다.

#### (c) 소스 헬스·변화감지 축 — **판정 필요. 소견: 살려야 한다**

`application/agents/use_cases/{detect_changes,check_source_health,refresh_criteria,review_metrics}`
· `domain/agents/interfaces/{watcher,criteria,audit}`
· `value_objects/{detection,source_health,criteria_feedback,metrics}`
· `persistence/audit_repo`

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
> 가능해지면 "게이트웨이 우회 발생"으로 실패한다.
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
- [ ] ⚠️ **행동 변화 측정 (미완 — 실 키 필요)**: grounding ON으로 MON-03 알림 발생률이
      떨어진다. 떨어지는 것이 정상이나 **얼마나** 떨어지는지 기록한다(과차단이면
      프롬프트가 아니라 게이트 임계를 본다)
- [ ] ⚠️ **비용 측정 (미완 — 실 키 필요)**: reasoner 슬롯이 후보마다 호출된다.
      일 예산 대비 실측 기록. `DEEPSEEK_REVIEW_MODEL`로 슬롯 교체 가능

---

### Phase 4: 컨테이너 계약 고정 (REFACTOR)
**Goal**: 네 번째 사례가 오지 않는다
**Status**: Pending

- [ ] 4.1 `build_container`의 포트 기본값 정책 문서화 — 도너 스텁은 **테스트 전용**임을
      docstring에 명시
- [ ] 4.2 도달성 센서의 의도 목록에 (a)/(b)/(c) 분류와 **각 항목의 소유 PLAN** 기록
- [ ] 4.3 `PLAN_45` §7 미결에서 **F06 처분 삭제**(해결됨), 본 PLAN 참조 추가

#### Quality Gate
- [ ] `pytest -m "not awaiting_impl"` 전량 GREEN (기준선 3188 대비 무감소)

---

### Phase 5: 3.5b 배선 완결 + C2 (PLAN_45 잔여)
**Goal**: MON-03 dossier 루프가 끝까지 돈다
**Status**: Pending

- [ ] 5.1 `PostgresResearchReadyCases` 커밋 (뮤테이션 M1′ 재확인 후)
- [ ] 5.2 tick에서 선택자 → `DossierResearchProducer` 호출 (결정론 코드 경로, **patrol 툴 아님**)
- [ ] 5.3 `run_draft` → 도너 그래프 연결
- [ ] 5.4 **C2 관측 18** — PLAN_45 최종 게이트

#### Quality Gate
- [ ] capability별 e2e_loop GREEN · security/readiness 무감소
- [ ] `PLAN_45` Phase 3 100%

---

### Phase 6: 죽은 자산 처분
**Goal**: 우발적 dead code 0
**Status**: Pending — **판정 선행 필요**

- [ ] 6.1 (b) 검색축 판정 → 배선 or 보존(문서화) or 삭제
      ⚠️ PLAN_45 5.3 인가 모델 판정에 종속
- [ ] 6.2 (c) 소스헬스축 **배선 (✅ 2026-08-15 결정)** — `batch/`가 비어 있으므로 러너를
      신규 작성한다. 도메인·유스케이스 4종은 이미 착지해 있다. PLAN_34 Cloud Run Job으로 배포
  - [ ] 6.2a `detect_changes` 러너 — 소스별 성공 시각 기록
  - [ ] 6.2b `check_source_health` 러너 — SLO 위반 소스 판정
  - [ ] 6.2c "3주 멈춤"과 "공고 없음"을 가르는 신호를 MON-03 관측 경로에 노출
  - [ ] 6.2d `refresh_criteria`·`review_metrics` 처분 (배선 or 의도된 미도달)
- [ ] 6.3 판정 결과를 도달성 센서 의도 목록에 반영
- [ ] 6.4 F-8 도너 출처·라이선스 NOTICE 기록
- [ ] 6.5 F-9 `Settings` 모델 문자열 이중 출처 해소 — `PolicySnapshot`으로 단일화

---

### Phase 7: 인가 신원 3축 분할 (분리 가능)
**Goal**: MCP·도너 도구가 거짓 권위 없이 게이트를 지난다
**Status**: Pending — **사람 판정 선행(PLAN_45 5.3 A/B/C/D)**

> 이 Phase는 독립 PLAN으로 분리해도 된다. 앞의 6개 Phase와 종속이 없다.

- [ ] 7.1 `RuntimeIdentity`를 `CallerIdentity`+`ExecutionPin`+`InvocationRef` 합성으로 분할
      (이름은 유지 — 세 조각을 따로 들고 다니는 새 실수 모드를 만들지 않는다)
- [ ] 7.2 `_binding_error`를 티어 인지로 — R0/R1은 graph 필드 불요
- [ ] 7.3 R2+ MCP 호출은 직접 실행하지 않고 run/job 발행 후 handle 반환
- [ ] 7.4 도달 가능한 도너 도구 7종을 `ToolRegistry`에 등재
      ⚠️ R-tier·quota가 붙으면 **동작이 바뀐다** — 티어 배정표는 사람 확인

**실측 비용**: `RuntimeIdentity` 생성 지점 12개(src 9 + test 3), 그중 3개는
역직렬화기(`automation.py:102`·`eval_promotion.py:160`·`run_state_store.py:195`).
실제 신규 발급은 `run_factory.py` 2곳 + `composition.py` + `curation.py`.
리졸버가 중앙화돼 있어 분할 표면이 좁다.

---

## Risk Assessment

| 리스크 | 확률 | 영향 | 완화 |
|---|---|---|---|
| grounding ON으로 알림이 **과차단** | 중 | 중 | Phase 3 게이트에서 발생률 실측. 프롬프트가 아니라 게이트 임계를 본다 |
| reasoner 슬롯 **비용 급증** | 중 | 중 | 후보마다 호출된다. Phase 3에서 일 예산 대비 실측·기록 |
| ~~`PolicySnapshot` 필드 추가가 frozen 스냅샷 해시를 깬다~~ | — | — | ✅ **해소(실측)**: `snapshot_hash`는 `f"static:{tenant}:hitl-{ms}:{digest}"` 포맷 문자열이라 **필드 집합을 덮지 않는다**. `embedding_provider`/`embedding_model`도 같은 성질 — 선례 일치. 필드 추가가 해시를 깨지 않는다 |
| `InAppNotifyDriver`가 **어디에도 조립돼 있지 않다** | — | 높음 | ⚠️ **확정(실측)**: `drivers/notify.py:49`에 존재하나 `src/` 생성 지점 **0**. Phase 2는 도너 배선만이 아니라 **골격 인앱 채널 자체를 처음 꽂는 일**이다 — 2.3보다 앞에 2.2b로 분리 |
| (c) 소스헬스 러너 신규 작성이 **PLAN_34 배포와 얽힘** | 중 | 중 | Phase 6에서 판정만 하고 착수는 별도 |
| 도너 라이선스가 **제약을 가질 가능성** | 낮 | 높음 | Phase 6.4 전 사람 확인. 팀 자체 산출물이면 형식 기록만 |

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

### ⏳ 미결

| # | 항목 | 왜 사람인가 |
|---|---|---|
| H-2 | **(b) 검색축 처분** | 5.3 인가 모델에 종속. 켜면 게이트 밖 외부 호출 발생 |
| H-3 | **review 슬롯 모델 확정** | `deepseek-reasoner` 기본값. 비용·지연이 붙는다 |
| H-4 | **도너 라이선스·출처** | 레포 밖 사실 |
| H-5 | PLAN_45 5.3 A/B/C/**D** | Phase 7 착수 게이트 |
| H-6 | E2E 시크릿 | PLAN_45 Phase 6 잔여 |
| H-7 | capability 지시 매핑 확대 | `decision_modes` 계약 변경. lab01은 노무사 재검수 |

---

## Progress Tracking

- Phase 1 (결함 센서): ✅ 100%
- Phase 2 (알림 배선): ✅ 100%
- Phase 3 (근거 대조): ✅ 100%
- Phase 4 (계약 고정): 0%
- Phase 5 (3.5b·C2): 0%
- Phase 6 (자산 처분): 0%
- Phase 7 (신원 분할): 0%

**Overall**: 약 45% — **P0 전량 종료**(Phase 1·2·3). 잔여 = Phase 4~7

**기준선(2026-08-15)**: `pytest --collect-only` = **3188 tests**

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
