# PLAN_61 — 기준 평면과 워크플로 엔진

| 항목 | 내용 |
|---|---|
| 문서 | 운영 문서를 **실행 가능한 선언**으로 바꾸고, `P1·P2·P3` 을 **한 엔진**으로 접는 구현 계획 |
| 상태 | Draft. **Phase 0~7·9 Complete (2026-09-01) · 잔여는 Phase 8.5 D-1 대기 하나** (2026-09-05 정정) |
| 작성 | 2026-08-31 |
| 근거 | 경쟁 분석(리드플래닛·리드데이타) → 업무 지도 79건 → 워크플로 패턴 11 → 시스템 설계. 코드 근거는 전부 `demo/cheongsolro9` 실측 |
| 선행 | `PLAN_03`(EXE-01 판정 경로) · `PLAN_32`(OKF) · `PLAN_40 F02`(점검 세션 계약) · `PLAN_57`(점검 쓰는 쪽) · `PLAN_60`(런타임 기준선) |
| 종착점 | **하나의 선언으로 `P1·P2·P3` 이 돌고, agent 가 기준을 인용하며 판정한다** |

> 🔒 **이 문서는 커널을 소유하지 않는다.** run queue · checkpointer · durable HITL ·
> `ToolPolicyGateway` · 승인→outbox 원자성 · 멱등 · RLS 기반 격리는 **한 줄도 고치지 않는다.**
> 여기가 소유하는 것은 넷이다: ① **기준 평면**(선언 저장소 + 기준 링크) ② **작업 전개 엔진**
> ③ **판정 노드 일반화** ④ **배포(P4)**. 그 바깥은 §9 후속으로 넘긴다.

---

## 📖 이 문서를 여는 agent 에게

**작업 순서는 이 문서가 정한다. 추측하지 않는다.**

1. `§0.4 착수선 실측` 을 **먼저 다시 잰다.** 이 문서는 2026-08-31 기준이고, 코드는 그 뒤에 움직였을 수 있다. 재는 명령이 §0.4 에 있다.
2. `§8 Progress` 에서 **가장 앞선 Pending Phase** 를 고른다. Phase 는 건너뛰지 않는다 — 순서가 의존관계다.
3. 그 Phase 의 `RED` 를 **먼저** 쓴다. 이 문서의 테스트 이름·단언·fixture 를 그대로 쓴다.
4. `RED` 가 **실제로 실패하는 것을 본 뒤에** `GREEN` 을 쓴다. 실패를 안 보고 통과하면 그 단언은 아무것도 지키지 않는다.
5. `Quality Gate` 를 전부 통과한 뒤에만 다음 Phase 로 간다. `§8` 의 상태를 갱신하고, 배운 것을 `§10 Notes` 에 남긴다.

⚠️ **Phase 마다 전체 pytest 를 돌리지 않는다**(사용자 지시 2026-08-22 · `HARNESS_PROTOCOL §7`).
각 Phase 의 `실행` 블록에 **그 Phase 가 돌려야 할 명령**이 정확히 적혀 있다.

🔴 **이 문서와 코드가 어긋나면 코드가 이긴다.** 어긋난 것을 발견하면 고치지 말고 **`§10 Notes` 에
정정으로 남기고** 진행한다 — 이 문서가 틀렸다는 사실 자체가 다음 사람에게 필요한 정보다.

---

## 0. 전제

### 0.1 확정된 사용자 결정

| # | 결정 | 이 문서에 주는 제약 |
|---|---|---|
| **Q1** | `P1`·`P3` 을 **한 엔진 + 옵션**으로 | 설계 중 `P2` 도 같은 엔진에 넣었다 — §2.2. 갈리면 Phase 3 Exit 에서 나눈다 |
| **Q3** | **계산은 tool · 판정은 agent · 권한은 사람** | `judge` 노드가 agent 자리. 산술은 tool 유지 — LLM 이 자리올림을 못 한다 |
| **Q3-a** | 운영 매뉴얼은 **문서로 존재**한다. 거기서 변수를 채우고, 필요하면 문서를 refer 한다 | 두 층 구조 — 선언(변수) + OKF(원문). §2.1 |
| **U1** | 우선순위 없음 → **순서는 의존관계가 정한다** | Phase 순서를 "무엇이 없으면 다음이 검증 불가능한가" 로 세웠다 |
| **U2** | 기획된 모든 기능을 production level | 79개 업무가 분모. 이 계획은 **패턴 4개**(P1 확장·P2·P3·P4)를 연다 |
| **U3** | agent 는 되도록 쓰기까지 | `judge` 확대. 단 `act` 노드에는 agent 가 **없다**(Phase 3.3 이 고정) |
| **Q4** | 🔴 **소규모에는 기준이 없다. 결정론적 부분을 줄여 나간다** — 없는 기준을 상세히 요구하면 UX 가 망가진다 | **성숙도 M0~M3** 를 1급 개념으로. 첫날은 **업종 기본값 선탑재로 M1 시작** — §2.1.1 |
| **Q5** | 차단은 **M2(사람이 한 번 확인)부터** 허용 | `gates` 의 `BLOCK` 이 성숙도 게이트를 통과해야 성립 — Phase 2.5 |

### 0.2 이 계획이 **하지 않는** 것

| 무엇 | 왜 |
|---|---|
| `P5` 통신 엔진 | 통째로 신설이고 값이 두 겹(운영 + 법적 증거)이라 독립 계획 — §9 후속 A. 이 계획의 `P4` 도달 확인은 **인앱 알림함**으로 한다 |
| 문서 → 선언 **완전 자동 추출** | Phase 8 은 **초안 생성까지**. 정확도 eval 이 선행 — §9 후속 B |
| 매뉴얼 **저작 화면의 정보구조** | 🔴 `test_operation_authoring_surface_gap.py` 가 *"코딩 에이전트가 대신 정할 자리가 아니다"* 로 등재. **기획(황동건) 선행** — §3.2 D-1 |
| 법정 `gates` 의 **값** | 숙려기간·통지 횟수·유예기간의 일수. **가맹거래사** 확인 대상 — §3.2 D-2. 구조만 만들고 값은 비운다 |
| `P7` 결정론 계산 경로 | 🔒 LAB-01 은 **Ed25519 노무 서명 게이트** 아래에 있다. 이 계획은 손대지 않는다 |
| `P10` 승인된 집행 | 커널이다. 무변경 |
| `P6·P8` | 이미 돈다 |
| `P9·P11` | 엔진과 독립 — §9 후속 D |
| 🔴 **업종 기본값의 실제 수치** | 구조는 Phase 6 이 만들지만 *"냉장 몇 ℃"* 는 위생·안전 근거가 필요하다 — §3.2 **D-3**. 값이 비면 그 업종은 M0 로 시작한다 |
| 관측에서 **주기**를 추론하는 것 | Phase 6 은 **임계값**만 관측에서 만든다. *"이 일은 주 2회 한다"* 를 로그에서 뽑는 것은 표본이 훨씬 더 필요하다 — §9 후속 B |

### 0.3 용어

| 말 | 뜻 | 코드에서 |
|---|---|---|
| **선언(declaration)** | 실행 정본. 값이 있고 매번 대조한다 | `WorkPlan` + `WorkItemDefinition` (Phase 1·2 가 만든다) |
| **기준(standard)** | 판정 근거. 값으로 못 줄이는 서술 | OKF 문서 + `StandardSpan` (Phase 5) |
| **전개(expansion)** | 선언 → 실제 할 일 목록 | `expand_work_plan()` (Phase 2) |
| **바인딩(binding)** | run 이 "어느 선언으로 무엇에 대해" 도는지 | `WorkflowBinding` (Phase 4) |
| **인스턴스** | 같은 패턴의 서로 다른 선언 데이터 | 코드가 아니다 — 데이터 |

### 0.4 착수선 실측 (2026-08-31)

🔴 **착수 전에 다시 재라.** 아래는 측정이지 영구 사실이 아니다.

```bash
cd "C:/Users/aquap/Desktop/내 가게 매니저" && sed -n '4,22p' src/infrastructure/persistence/migrations/0062_f02_operation_sessions.sql
```
```bash
cd "C:/Users/aquap/Desktop/내 가게 매니저" && grep -rn "distribute_manual\|register_recipe" src/ --include=*.py
```
```bash
cd "C:/Users/aquap/Desktop/내 가게 매니저" && ls src/infrastructure/persistence/migrations/*.sql | tail -1
```

| 항목 | 값 | 좌표 |
|---|---|---|
| 선언 저장소 | `operation_templates` | `migrations/0062_f02_operation_sessions.sql` |
| — `store_id` | **`uuid NOT NULL`** · **PK 에 포함** · **UNIQUE 3개에 포함** · **복합 FK** | `0062:6,18,19,20,21` |
| — 주기 | **`open` · `close` 둘뿐** (DB CHECK + `OperationKind` StrEnum) | `0062:9` · `operation_session.py:21-23` |
| — 권한 | **`GRANT SELECT,INSERT`** · **`REVOKE UPDATE`** → **append-only, 버전만 늘어난다** | `0062:629,636` |
| — RLS | `tenant_id = app.current_tenant_id()` — **`store_id` 는 술어에 없다** | `0062:563~` |
| 기한 범위 | **±1440분**(하루) — 도메인·DB 양쪽 | `operation_session.py:116` · `0062:34` |
| 항목 정의 | `OperationItemDefinition{item_id, label, required_role, due_offset_minutes, severity_on_miss, evidence_rule, privacy_class}` | `operation_session.py:102-117` |
| **본사 층위 선언** | `Manual{id, tenant_id, space, slot, items, version}` — **`store_id` 가 없다** | `entities/manual.py:22-31` |
| **본사 배포 use case** | `distribute_manual(actor, manual, target_store_ids)` — RBAC `commit` 게이트 + 버전 증가 | `use_cases/distribute_manual.py` (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| — 배선 | 🔴 **테이블 0 · API 0 · `src/` 호출자 0** (테스트에만) | 위 grep |
| 레시피 | `Recipe{menu_id, name, sell_price_krw, ingredients}` + `material_cost_krw` | `entities/recipe.py:21-32` |
| — 배선 | 🔴 **테이블 0 · `src/` 호출자 0** | 위 grep |
| 판정 | Vision 은 **관찰만**(`confidence`·photo 유효성), status 는 `judge()` 가 결정론 | `evaluate_manual_check.py:49-57` |
| 판정 출력 | `ManualCheckEvalResult{check_id, status, confidence, checklist_results, grader_rounds, escalated}` | `entities/manual_check_eval_result.py` |
| run 이 나르는 것 | `RunContext{identity, policy, control, capability, lease_owner, run_version, model_call_id}` | `ports/sense.py:40-57` |
| 트리거 | `automation_registry` — `trigger_kind IN ('schedule','event')` · `cron_expr` · `event_name` · **키가 `capability`** | `0024_automation_registry.sql:5-26` |
| 🥇 **nullable 선례** | `automation_registry.store_id` 가 **이미 `uuid NULL` + 복합 FK** | `0024:8,21` |
| 저작 화면 | **0장** — 공백이 센서로 등재됨 | `test/harness/test_operation_authoring_surface_gap.py` |
| 인용 검증기 | `dossier_producer.py` 에 실재 · **판정 경로 미적용** | 실측 |
| 승급 API | `POST /promotions` · `/{id}/decision` · `/{id}/canary` 실재 · **BFF·화면 0건** | `api/eval_promotion.py` |
| 다음 마이그레이션 | **0097** | `migrations/` |

---

## 1. Overview

### 1.1 무엇을 만드나

운영 문서(매뉴얼)를 **기계가 실행할 수 있는 선언**으로 바꾸고, 그 선언 하나로 주기 점검·기한 추적·단계 전개가
같은 엔진에서 돌게 한다. 그리고 그 엔진의 판정 칸에서 **agent 가 기준을 인용하며 판단**하게 한다.

### 1.2 왜 지금인가

**agent 역할 확대의 선행 조건이기 때문이다.** agent 가 기준에 맞춰 판단하려면 기준이 먼저 있어야 하고,
근거 없는 판단은 판단이 아니라 환각이다. 지금 기준을 넣는 문이 제품에 없어 **우리가 시드로 넣어 주고 있다** —
고객이 둘만 돼도 성립하지 않는다.

그리고 🔴 **선언이 매장 단위라 40개 매장이면 40벌이다.** 이 위에 SV·표준화·다점포를 쌓으면 쌓는 것마다 40벌이 된다.
**고객이 1곳인 지금이 이 마이그레이션이 가장 싼 시점이다.**

### 1.3 Success Criteria

| # | 문장 | 무엇이 증명하나 |
|---|---|---|
| **S1** | 브랜드 층위 선언 하나가 여러 매장에서 동시에 실행된다 | `test_work_plan_scope.py::test_brand_plan_resolves_for_every_store` |
| **S2** | 같은 엔진이 옵션만으로 `P1`·`P2`·`P3` 을 돈다 | `test/e2e/test_work_engine_three_patterns.py` |
| **S3** | 선언 항목이 문서 span 을 들고 있고 판정이 그것을 인용한다 | `test_judge_citation.py::test_judgment_cites_a_bound_span` |
| **S4** | 인용이 없거나 `standard_refs` 밖을 가리키는 판정은 **거부**된다 | `test_judge_citation.py::test_uncited_*` · `test_out_of_scope_*` |
| **S5** | 문서 개정이 영향받는 선언 항목을 **재승인 대기로** 올린다 | `test_declaration_distribution.py::test_document_revision_flags_items` (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| **S6** | 배포가 대상·발효·진행중·도달을 한 벌로 소유한다 | `test_declaration_distribution.py` 전체 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| **S7** | 판정 정확도를 재고 자율도를 조절하는 제품 표면이 있다 | `e2e/tests/promotions.spec.ts` |
| **S8** | 🔴 **기준이 하나도 없는 테넌트에서 제품이 켜지고 판단이 나온다** | `test/e2e/test_cold_start_tenant.py` |
| **S9** | 🔴 **확인 하나가 M1 → M2 로 올리고, 그때부터 차단이 성립한다** | `test_criteria_maturity.py::test_confirmation_promotes_and_unlocks_blocking` |
| **S10** | 임시 기준이 화면에서 **임시라고 말한다** | `e2e/tests/provisional-standard.spec.ts` |

### 1.4 패턴 지도 — 79개 업무가 접히는 11개

> 업무 79건을 **일의 모양**으로 접은 결과다. 패턴은 코드, 인스턴스는 선언 데이터다.

| # | 패턴 | 하는 일 | 현 상태 | 이 계획에서 |
|---|---|---|---|---|
| P1 | 주기 점검 | 정해진 주기마다 같은 항목을 확인하고 안 된 것만 올린다 | ✅ 돈다 · 주기가 `open`·`close` 뿐 → 🔴 **§10 정정(2026-09-01)** | **주기를 넓힌다** (Phase 2) |
| P2 | 기한 추적 | 언젠가 오는 날짜를 기억하고 늦지 않게 준비를 끝낸다 | ◐ MON-03 만 · 일반화 필요 → 🔴 **§10 정정(2026-09-01)** | **일반화** (Phase 2·3) |
| P3 | 단계 전개 | 선행조건이 있는 여러 단계를 순서대로 밟는다 | ✕ 없다 → 🔴 **§10 정정(2026-09-01)** | **신설** (Phase 2·3) |
| P4 | 표준 배포 | 본사가 정한 것을 대상 매장에 내리고 도달을 확인한다 | ⬚ **설계가 이미 있다** → 🔴 **§10 정정(2026-09-01)** | **되찾는다** (Phase 6) |
| P5 | 양방향 통신 | 본사·매장이 공식으로 주고받고 증거가 남는다 | ✕ 통째로 없다 | 범위 밖 — §9 A |
| P6 | 상태 전이 요청 | 아래에서 올린 변경 요청을 검증해 승인시킨다 | ✅ 돈다 | 건드리지 않는다 |
| P7 | 결정론 계산 + 전문가 서명 | 법·돈이 걸린 값을 룰엔진으로 계산하고 근거를 인용한다 | ✅ LAB-01 이 정본 → 🔴 **§10 정정(2026-09-01)** | 🔒 **손대지 않는다** |
| P8 | 증거 편성 | 흩어진 기록을 목적에 맞게 한 묶음으로 만든다 | ✅ 지원사업 준비실이 정본 | 건드리지 않는다 |
| P9 | 신호 진단 | 여러 축의 신호를 합쳐 이상을 찾고 왜인지까지 만든다 | ◐ 감지는 있고 인과가 없다 | 범위 밖 — §9 D |
| P10 | 승인된 집행 | 승인한 것만, 정확히 한 번 내보내고 결과를 되읽는다 | ✅ 돈다 | 🔒 **커널 — 무변경** |
| P11 | 외부 인입 | 밖에서 오는 사실을 받아 정규화하고 중복 없이 저장한다 | ◐ POS 가 없다 → 🔴 **틀렸다 · §10 정정(2026-09-01)** | 범위 밖 — §9 D |

🔴 **이 "현 상태" 열은 전수 실측 대조를 받았다 (2026-09-01) — 표시된 6행은 틀렸었다.**
`P1`·`P2`·`P3`·`P4`·`P7`·`P11` 정정은 §10. 나머지 다섯(`P5`·`P6`·`P8`·`P9`·`P10`)은
**실측 결과 표가 맞았다.** ⚠️ 이 열은 *계획 수립 시점 스냅샷*이므로 시간이 지나면 다시 낡는다.

🥇 **패턴은 합성된다.** 신규 출점은 `P3`(단계) + `P2`(인허가 기한) + `P5`(본사 통보)다 — `P3` 하나를 열면
그 위에 얹히는 업무가 여럿 함께 열린다. 다만 합성은 **직접 호출이 아니라 이벤트로** 잇는다(§2.5).

---

## 2. Architecture Decisions

### 2.1 세 층 구조 — 관측 · 선언 · 문서

| | **관측** (쌓이는 사실) | **선언** (실행 정본) | **문서** (판정 근거) |
|---|---|---|---|
| 성격 | 그냥 일어난 일. 기준이 없어도 쌓인다 | 값이 있고 매번 대조하고 실행을 좌우한다 | 값으로 못 줄이고 맥락이 필요하다 |
| 예 | *"지난 30일 냉장고 2.1~4.3℃, n=61"* | 항목·기한·담당역할·증빙종류·임계값(5℃)·주기 | *"문을 연 직후 값은 무효 · 성에가 끼면 제상 후 재측정"* |
| 저장 | `operation_item_evidence` 등 (이미 쌓인다) | 테이블 (`MutabilityTier T2`) | OKF (`page_idx` 보존) |
| 만든 Phase | 이미 있다 | 1·2 | 5 |
| **없을 때** | 없을 수 없다 — 쓰면 생긴다 | 🔴 **소규모는 없다** | 🔴 **소규모는 없다** |

🔴 **이 계획의 첫 판은 아래 두 칸이 이미 있다고 가정했다. 그건 대형 프랜차이즈의 사정이다.**
소규모·자영업에는 명문 매뉴얼도 임계값도 없고, 그것을 상세히 요구하는 화면은 UX 를 망가뜨린다(Q4).
**그래서 기준을 입력이 아니라 산출물로 놓는다** — 왼쪽 칸에서 오른쪽 칸이 자란다.

### 2.1.1 기준 성숙도 M0~M3 — 결정론을 줄이는 실체

| | 근거 | 에이전트가 하는 말 | 판정 | 차단 |
|---|---|---|---|---|
| **M0** 없음 | — | *"냉장고 4.2℃로 기록했어요"* | ✕ 안 한다 | ✕ |
| **M1** 추정 | `OBSERVED`(이 매장 분포) · `DEFAULT`(업종 기본값) | *"지난 30일 2~4℃였는데 오늘 7℃예요. 맞나요?"* | **이상 신호**로만 | ✕ |
| **M2** 확인됨 | `CONFIRMED`(누가·언제 ✓) | *"기준(5℃) 초과예요"* | ○ | **○ (Q5)** |
| **M3** 문서 | `DOCUMENT`(doc_id·page_idx·excerpt_hash) | *"위생매뉴얼 p.12 기준 초과 — 개점 못 합니다"* | ○ | ○ |

🥇 **`AutonomyLevel.L0(관찰)` 이 이미 사다리 맨 아래에 있다**(`value_objects/enums.py:33-40`).
성숙도는 그 사다리를 **기준 쪽에서** 올리는 축이다 — 지금은 둘이 연결돼 있지 않다.

**첫날 = M1 (Q4 결정).** 업종 기본값을 선탑재해 첫날부터 판단이 나온다. 🔒 **그 값은 화면에서
`임시 기준 — 아직 확인 안 됨` 으로 표시되고**, 관측이 쌓이면 그 매장 값으로 갱신을 제안한다.
표시를 빼면 우리가 지어낸 숫자가 **점주의 기준으로 굳는다.**

🔒 **UX 원칙 — 빈 폼을 주지 않는다.** 저작이 *"매뉴얼을 작성하세요"* 가 아니라
*"이번 주 관찰한 것 3가지입니다 — 맞나요?"* 다. 확인 하나가 M1 → M2 로 올린다.
**한 번에 하나**, 그리고 **에이전트가 먼저 관찰한 것**을 보여준다.

### 2.1.2 🔴 지금 코드는 기준 부재를 "전부 통과"로 다룬다

```python
# src/domain/value_objects/manual_eval.py:27
if manual.required_item_ids() <= done_ids:
    return CheckStatus.PASS
```

매뉴얼이 비면 `frozenset() <= done_ids` 가 **항상 True** → **무조건 `PASS`**.
동작을 안 하는 것이 아니라 **의미 없는 초록**을 낸다 — 점주는 *"다 잘 됐다"* 로 읽는다.

🥇 **값을 더하지 않고 닫는다.** `CheckStatus` 에 `UNKNOWN` 을 더하면 `Literal` 계약 2곳
(`ManualCheckEvalResult` · `ManualCheckEvaluated`)과 문자열 30곳이 함께 움직인다. 대신
**빈 선언은 `INVALID`** 다 — `photo_valid=False` 와 같은 등급이고 의미도 맞다(*"판정할 수 없음"*).
Phase 5.1 이 이것을 고친다.

🔴 **그리고 이 계획의 첫 판은 반대편 극단이었다** — Phase 5 의 *"인용 없는 판정은 거부"* 는
기준이 없는 고객에게 **fail-closed** 다. 한쪽은 무조건 통과, 한쪽은 무조건 정지 — **둘 다 판단이 아니다.**
그래서 `Citation`(인용)을 **`Grounding`(근거) 4종**으로 넓힌다. 근거 없는 판정은 여전히 거부하되,
근거의 정의가 넓어져 기준이 0이어도 M1 로 돈다.

🔴 **선언 스키마에 기준 서술 자리를 처음부터 넣는다**(`standard_text`·`maturity`·`grounding_refs`).
지금 `ChecklistItem.description` 은 사람이 읽는 한 줄이라 판정 근거로는 얇다. 나중에 붙이면
전 매장 선언을 다시 쓴다.

### 2.2 Q1 — 한 엔진, 옵션 셋

```python
# 개념 스케치. 실제 필드는 Phase 1·2 가 확정한다.
WorkPlan
  scope        : BRAND | STORE            # store_id is None → 브랜드
  trigger      : SCHEDULE | DEADLINE | MANUAL | EVENT
  items[]      : WorkItemDefinition
  recurrence   : None | DAILY | WEEKLY | MONTHLY | QUARTERLY | YEARLY | CRON   # ← P1
  lead_days    : tuple[int, ...]          # (90, 30, 7)                        # ← P2
  anchor       : FORWARD | BACKWARD       # 시작일 순산 | 목표일 역산          # ← P3
  gates        : tuple[WorkGate, ...]     # 조건식 + BLOCK|WARN
  escalation   : tuple[str, ...]          # 역할 계층
```

| 패턴 | 켜는 방법 | 인스턴스 예 |
|---|---|---|
| P1 주기 점검 | `trigger=SCHEDULE` · `recurrence=DAILY` | 오픈·마감 · SV 점검 · 주간 재고실사 |
| P2 기한 추적 | `trigger=DEADLINE` · `lead_days=(90,30,7)` | 인허가 갱신 · 계약 만료 · 지원사업 마감 |
| P3 단계 전개 | `depends_on` · `anchor=BACKWARD` | 신규 출점 · 폐업 정리 · 신메뉴 출시 |

⚠️ **`P2` 합류는 설계자 판단이다.** 트리거 모델(시계 vs 기한 데이터)이 실제로 갈리면 **Phase 3 Exit(3.6)** 에서
나눈다. 나누는 비용이 합치는 비용보다 싸다.

### 2.3 엔진 노드 — 9단

| 노드 | 하는 일 | 누가 | 🔒 |
|---|---|---|---|
| `plan` | 선언을 읽어 이번 회차 할 일을 만든다 | 결정론 | |
| `gate` | `gates` 를 평가한다. `BLOCK` 이면 여기서 끝 | 결정론 | 🔒 **`BLOCK` 은 성숙도 M2 이상에서만 성립**(Q5). 미만이면 `WARN` 으로 강등 |
| `observe` | 관측을 모은다 (사진·수치·상태) | 센서 | 🔒 **성숙도와 무관하게 항상 돈다** — 관측이 기준의 원료다 |
| `compute` | 산술 | **tool 전용** | 🔒 모델 응답의 숫자는 결과에 들어가지 않는다 |
| `judge` | 기준에 비추어 판단한다 | **agent** | 🔒 **근거(`Grounding`) 없으면 거부.** M0 이면 판정하지 않고 관측만 기록 |
| `route` | 사람에게 올릴지 계속할지 | 결정론 | |
| `decide` | 승인 요청 | 사람 | |
| `act` | 집행 | **agent 없음** | 🔒 승인 없이 outbox 적재 0 |
| `record` | 결과·계보 기록 | 결정론 | |

### 2.4 `store_id` 를 여는 법 — 단순 ALTER 로 안 된다

🔴 **`operation_templates.store_id` 는 네 곳에 묶여 있다:**

```sql
  store_id uuid NOT NULL,                                              -- 0062:6
  PRIMARY KEY (tenant_id, store_id, template_id, version),             -- 0062:18  ← PK 는 NULL 불가
  UNIQUE (tenant_id, store_id, operation_kind, version),               -- 0062:19  ← NULL != NULL
  UNIQUE (tenant_id, store_id, template_id, version, content_sha256),  -- 0062:20
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)   -- 0062:21
```

🥇 **그런데 레포에 선례가 있다** — `automation_registry` 는 `store_id uuid NULL` 인 채로 같은 복합 FK 를 들고 있다
(`0024:8,21`). 복합 FK 는 `MATCH SIMPLE` 이 기본이라 한 컬럼이 NULL 이면 **검사를 건너뛴다.** 즉 FK 는 문제가 아니다.

> ### ✅ Phase 0.1 측정 결과 (2026-08-31) — **안전하다. 단 셋을 몰랐다.**
> `test/integration/test_work_plan_scope_migration_pg.py` **4 passed**. DDL 을 트랜잭션 안에서
> 실행하고 롤백하는 탐침으로 쟀다. 계획이 놓친 것:
>
> 1. 🔴 **참조가 둘이다.** `operation_template_items` 말고 **`operation_sessions` 도**
>    `(tenant_id, store_id, template_id, version, content_sha256)` 으로 **UNIQUE ②** 를 참조한다
>    (`operation_sessions_tenant_id_store_id_template_id_template_fkey`). 세션의 템플릿 참조에서
>    `store_id` 를 빼야 한다 — 세션 **자신의** `store_id` 컬럼은 그대로 둔다(세션은 언제나 한 매장의 것이다).
> 2. 🔴 **제약 이름이 63자에서 잘린다.** 명명 규칙에서 유도하면 전부 틀린다. 실물:
>    `..._operation_kind_versi_key` · `..._template_id_version__key` · `..._template_id_te_fkey`.
> 3. 🔴 **문을 반드시 나눈다.** 한 `ALTER TABLE` 안에서 `DROP CONSTRAINT ..._pkey` 와
>    `ALTER COLUMN store_id DROP NOT NULL` 을 함께 쓰면
>    `InvalidTableDefinition: column "store_id" is in a primary key` 로 죽는다 — Postgres 가
>    문 전체를 평가할 때 PK 가 아직 살아 있다고 본다.
>
> 🥇 뮤테이션 확인: 브랜드 partial index 를 죽이자 `DID NOT RAISE UniqueViolation` 로 빨개졌다.
> **검증된 DDL 전문이 그 테스트의 `DROP_SQL` 에 있다 — Phase 1.4 는 그것을 옮겨 적으면 된다.**

**문제는 PK 와 UNIQUE 다.** Phase 1 의 마이그레이션은 이렇게 간다:

| 제약 | 지금 | 바꾼 뒤 |
|---|---|---|
| PK | `(tenant_id, store_id, template_id, version)` | **`(tenant_id, template_id, version)`** — `store_id` 를 뺀다 |
| UNIQUE ① | `(tenant_id, store_id, operation_kind, version)` | **partial index 둘** — `WHERE store_id IS NULL` / `IS NOT NULL` |
| UNIQUE ② | `(tenant_id, store_id, template_id, version, content_sha256)` | PK 가 이미 유일하므로 `content_sha256` 만 덧붙인 UNIQUE 로 축소 |
| FK | `(tenant_id, store_id) → stores` | **그대로** (NULL 이면 건너뛴다) |
| `operation_template_items` FK | `(tenant_id, store_id, template_id, template_version)` | **`(tenant_id, template_id, template_version)`** 로 축소 |
| `operation_sessions` FK | `(tenant_id, store_id, template_id, template_version, template_sha256)` | **`(tenant_id, template_id, template_version, template_sha256)`** 로 축소 (Phase 0.1 이 찾았다) |

> ### 🔴 정정 (Phase 1.3, 2026-08-31) — **위 문단의 앞 판이 틀렸었다**
> 나는 여기에 *"`operation_templates` 의 정책 술어는 `tenant_id` 뿐이고 `store_id` 를 보지 않는다
> (`0062:563~`)"* 라고 적었다. 그건 **다른 표의 정책**을 본 것이다(`operation_session_items` ·
> `operation_item_evidence`). `grep` 이 보여준 줄들이 그것이었다 — [[grep-shaped-conclusions]].
>
> 실측한 정책은 이렇다:
> ```
> tenant_id = app.current_tenant_id()
> AND app.f02_has_store_role(store_id, ARRAY['owner','hq_admin','store_manager','auditor'])
> ```
> `store_id` 를 **함수에 넘긴다.** 그리고 함수 안이 `store_id IS NULL` 에서 갈린다:
> `owner`·`hq_admin` 은 통과하고 **`store_manager`·`auditor` 는 거짓**이 된다
> (`membership.store_id = NULL` 은 NULL).
>
> ⇒ 🔴 **상속이 RLS 에서 막힌다.** 본사 표준을 **실행하는 사람이 점장**인데 그가 그것을 못 읽는다.
> `0098_brand_plan_visibility.sql` 이 `OR p_store_id IS NULL` 한 줄을 더한다.
>
> 🥇 **넓히기 전에 범위를 측정했다.** 그 함수를 쓰는 정책이 7개 표에 있는데 `store_id` 가
> nullable 인 것은 0097 이 연 **둘뿐**이고 나머지 다섯은 `NOT NULL` 이라 새 분기를 **탈 수 없다** —
> 격리가 한 비트도 안 넓어진다.
>
> 🥇 **뮤테이션 두 번.** ① 함수 안 `membership.tenant_id = current_tenant_id()` 를 지웠는데
> **안 잡혔다** — 도구 고장이 아니라 정책의 **첫 절**이 이미 막고 있었다(다층 방어).
> ② 그래서 **내가 넓힌 절**을 겨냥해 `OR p_store_id IS NULL` → `OR TRUE` 로 과하게 넓히자
> `test_member_of_another_store_cannot_read_this_store_plan` **하나만** 정확히 빨개졌다.
> 🔒 뮤테이션이 안 잡히면 먼저 *"내가 죽인 것이 정말 이 단언이 지키는 것인가"* 를 물어라.

⚠️ **`REVOKE UPDATE` 는 유지한다.** 선언은 append-only 다 — 고치는 것이 아니라 새 버전을 넣는다.
이것이 `P4`(배포)의 전제이므로 깨뜨리면 배포 설계가 함께 무너진다.

### 2.5 Key Decisions

| 결정 | 근거 | 대가 |
|---|---|---|
| **선언에 버전을 박고 run 이 그것을 얼린다** | 실행 중 기준이 바뀌어도 그 run 은 시작 시점 기준으로 끝난다. `identity`·`policy` 를 얼리는 것과 같은 규율 | 선언 변경이 즉시 반영되지 않는다 — **의도한 것** |
| **`standard_refs` 는 사전 바인딩** | 판정마다 RAG 를 태우면 비용이 판정 수에 비례하고, 정작 예외 상황에 예산이 없다 | 선언에 없는 사례는 시점 검색 fallback 필요(§9 B) |
| **패턴은 서로를 부르지 않는다 — 이벤트로 잇는다** | 직접 호출하면 run 하나가 여러 패턴을 걸쳐 **실패·재개·감사 경계가 흐려진다**. `automation_registry` 가 이미 `event` 트리거를 갖고 있다(`0024:10,24`) | 합성이 두 run 이 된다 (그 대신 **합성이 선언으로 표현된다**) |
| **버전·발효는 `P4` 가 통째로 소유** | 지금 버전 로직이 **최소 세 벌**(`OperationTemplate.version` · `DelegationPolicyVersion` · `model_versions`) | `P4` 가 커지고 그 버그가 전 패턴에 퍼진다 → 가장 좁게 만들고 센서를 두껍게 |
| **커널 무변경** | 여기가 흔들리면 위 셋의 안전 주장이 전부 무효 | 엔진이 커널 계약에 맞춰야 한다 (반대가 아니라) |
| **`Manual` 을 흡수하고 `OperationTemplate` 을 남긴다** | `OperationTemplate` 이 더 두껍다(timezone·calendar_rule·content_sha256·evidence_rule). `Manual` 은 층위(`store_id` 없음)만 옳았다 | 이관 대상 소비자가 있다 — Phase 1.7 |
| 🔴 **기준은 입력이 아니라 산출물** — 성숙도 M0~M3 | 소규모에는 명문 기준이 없다. 없는 것을 요구하면 제품이 안 켜진다(Q4) | 성숙도가 **모든** 판정·차단·문구를 분기시킨다 — 조건이 하나 늘어난다 |
| **업종 기본값은 우리가 만들고 `임시` 로 표시한다** | 첫날부터 판단이 나와야 가치가 보인다(Q4). 표시가 없으면 우리가 지어낸 숫자가 **점주의 기준으로 굳는다** | 카탈로그의 **출처가 우리**가 된다 — 틀린 기본값의 책임도 |
| **`CheckStatus` 에 값을 더하지 않는다 — 빈 선언은 `INVALID`** | `UNKNOWN` 을 더하면 `Literal` 계약 2곳 + 문자열 30곳이 함께 움직인다. `INVALID` 는 이미 *"판정할 수 없음"* 을 뜻한다 | `INVALID` 가 두 사유(사진 무효 · 기준 없음)를 겸한다 — 사유를 별도 필드로 남긴다 |
| **`Grounding` 4종** — `OBSERVED`·`DEFAULT`·`CONFIRMED`·`DOCUMENT` | *"인용 없으면 거부"* 는 문서가 없는 고객에게 fail-closed 다. **근거 없는 판정 거부는 유지하되 근거를 넓힌다** | 종류마다 판정 강도가 달라 검증기가 4갈래가 된다 |
| **확인 카드를 저작 화면과 분리한다** | 저작 화면은 D-1(기획) 대기지만 확인 카드(*"맞나요?"* ✓/✗)는 정보구조 결정이 얕다. 묶으면 **부트스트랩 전체가 기획을 기다린다** | 표면이 둘이 된다 |

### 2.6 Layer Mapping

| 레이어 | 컴포넌트 | 책임 | Phase |
|---|---|---|---|
| Domain | `WorkPlan` · `WorkItemDefinition` · `WorkGate` · `StandardSpan` · `WorkflowBinding` · `JudgeResult` | 선언·기준링크·바인딩의 불변식. **외부 의존 0** | 1·2·4·5 |
| Domain (service) | `work_plan_expansion.expand()` | 전개·의존 해소·역산. 결정론, LLM 없음 | 2 |
| Application | `resolve_work_plan` · `judge_against_standard` · `distribute_declaration` · `draft_declaration_from_document` | use case. **포트에만 의존** | 1·5·6·7 |
| Infrastructure | `0097~0101` 마이그레이션 · `work_engine.py` · `automation_registry` 확장 · 승급 BFF | 어댑터·배선 | 1~7 |
| Presentation | 저작 화면(D-1 대기) · 승급 검토함 | 입출력 번역 | 7 |

> **2026-10-07 PLAN_70 개정.** 위 표의 Application 행 중 `distribute_declaration`, `draft_declaration_from_document`는 `src/` 호출처가 없어 PLAN_70 Phase 2에서 삭제했다. 이 둘이 쓰던 도메인 서비스 `declaration_draft.py`도 함께 삭제했다. `resolve_work_plan`, `judge_against_standard`는 남아 있다. 이 표는 삭제 전의 설계를 기록한 것이다.

🔒 **`test/harness/test_clean_arch_boundaries.py`(AST import-guard)가 이 표를 강제한다.**
`src/domain/` 안에서 stdlib·`src.domain` 밖을 import 하면 pytest 가 실패한다.

---

## 3. Dependencies

### 3.1 착수 전 필요 없음

Phase 0~6 은 외부 자원·사람 결정 없이 진행 가능하다. 로컬 Postgres 만 있으면 된다.

```bash
docker ps --filter publish=5433 --format '{{.Names}}'
```
없으면:
```bash
docker run -d --name storeos-test-pg -p 5433:5432 -e POSTGRES_PASSWORD=postgres postgres:16
```

### 3.2 사람이 정해야 하는 것

| # | 무엇 | 누가 | 막는 Phase | 상태 |
|---|---|---|---|---|
| **D-1** | 매뉴얼 **저작 화면**의 정보구조 | 기획 (황동건) | **8** | 🔴 `test_operation_authoring_surface_gap.py` 가 등재. ⚠️ **확인 카드(Phase 6)는 이것과 별개** — 묶지 않는다 |
| **D-2** | 법정 `gates` 의 값 (숙려·통지·유예 일수) | 가맹거래사 | 2 (값만) | 구조만 만들고 값은 비운다 |
| **D-3** | 🔴 **업종 기본값 카탈로그의 값** (냉장 몇 ℃, 청소 주기 등) | 도메인 판단 필요 | **6** (값만) | 위생·안전 수치는 근거가 필요하다. **구조는 Phase 6 이 만들고 값은 비운 채 시작할 수 있다** — 빈 카탈로그면 그 업종은 M0 로 시작 |

🥇 **셋 다 "구조는 만들고 값은 비운다" 로 잘랐다.** 그래야 사람 결정이 코드를 막지 않는다.
⚠️ **다만 D-3 이 비면 Q4 의 *"첫날 M1"* 이 성립하지 않는다** — 그 업종은 M0 로 시작해
관측이 쌓일 때까지 조용하다. 값이 들어오는 순서가 곧 **업종별 출시 순서**다.

### 3.3 External

없음. OKF·LangGraph·DeepSeek 는 이미 배선돼 있다.

---

## 4. Test Strategy

**TDD 원칙**: 테스트를 먼저 쓴다. 모든 Phase 가 RED 로 시작한다.

| Test Type | 위치 | Coverage Target | 무엇 |
|---|---|---|---|
| Unit | `test/unit/domain/` · `test/unit/agents/` | ≥90% | 선언 불변식·전개·역산·gate 평가 (외부의존 0) |
| Integration | `test/integration/` | 실 PG | 선언 저장·기준 링크·배포·마이그레이션 안전성 |
| Security | `test/security/` | 위반 0 | cross-tenant · 인용 우회 · 승인 없는 집행 |
| Harness | `test/harness/` | 상시 | 공백 등재 교체 · 계약 회귀 · clean-arch 경계 |
| E2E | `test/e2e/` | 관통 | 브랜드 선언 → 다매장 전개 → 판정 → 승인 |

### 4.1 쓰는 관례

- 파일명 `test_<주제>.py` · 함수명 `test_<문장>` — **문장으로 읽히게**. `test_brand_plan_resolves_for_every_store` 는
  좋고 `test_scope_1` 은 나쁘다.
- 실 PG 를 쓰는 테스트는 fixture `pg_admin`(service 권한) · `app_conn_factory`(app 권한, RLS 적용) ·
  `seed_tenants`(테넌트 2개) · `clean_db` 를 쓴다. 정본은 `test/conftest.py`.
- cross-tenant 테스트는 `seed_tenants` 의 **두 번째 테넌트**로 읽어 0행을 확인한다.
- 도메인 에러는 `src.domain.errors` 의 `InvalidValue` · `IllegalTransition`.

### 4.2 🔒 뮤테이션으로 센서를 확인한다

새 단언마다 **그것이 잡아야 할 것을 일부러 깨뜨려** 빨개지는지 본다. 초록인 단언은 단언이 아니다.

⚠️ **발화 개수의 모양으로 도구 고장을 판별하라**(`[[mutation-instrument-lies]]`) — 좁은 절 하나를 죽였는데
파일이 통째로 빨개지면 뮤테이션이 아니라 도구가 고장 난 것이다.

### 4.3 언제 무엇을 돌리나

| 언제 | 무엇 |
|---|---|
| Phase 마다 | 그 Phase 의 `실행` 블록 + `ruff check src test` + `ruff format --check src test` (+`mypy src` — `src/` 를 만졌을 때) |
| **계약을 바꾼 Phase (1·4)** | **전체 `pytest`** — `ports` 패키지·마이그레이션·공유 enum 이 바뀐다 |
| 묶음 종료 | **전체 한 번** (clean full run) |

🔒 **명령줄에 `-q` 를 더하지 마라** — `pyproject.toml` 이 이미 `-q` 를 준다. `-qq` 가 되면 pytest 가
마지막 `N passed` 줄을 지우고, 그 줄은 **테스트가 사라진 것을 알아채는 유일한 신호**다.
⚠️ 파이프로 받지도 마라 — `pytest | tail` 은 tail 의 종료코드를 돌려준다.

```bash
cd "C:/Users/aquap/Desktop/내 가게 매니저" && uv run pytest test/unit/domain > /tmp/out.txt 2>&1; echo "EXIT=$?"; tail -20 /tmp/out.txt
```

---

## 5. Implementation Phases

### Phase 0 — 접합부를 실물로 잰다

**Goal**: 설계의 전제 셋이 참인지 확인한다. 틀리면 §2 를 고치고 진행한다.
**Status**: ✅ **Complete (2026-08-31)** · **선행 없음** · 실소요 ~3h

🔒 **왜 Phase 로 두나** — 셋 다 틀리면 뒤 Phase 의 형태가 바뀐다. 그리고 셋 다 **증상이 원인을 안 닮는다** —
나중에 만나면 진단에 시간이 든다.

#### RED — 측정 자체가 테스트다

- [x] **0.1** `V1` — `store_id` 를 nullable 로 여는 것이 기존 행·소비자를 깨는가
  - 파일: `test/integration/test_work_plan_scope_migration_pg.py`
  - ```python
    def test_nullable_store_id_preserves_existing_rows(pg_admin, seed_tenants):
        """마이그레이션 전에 넣은 매장 템플릿이 마이그레이션 뒤에도 같은 값으로 읽힌다."""
        # Arrange: 0096 상태에서 매장 템플릿 1건 + 항목 2건
        # Act: 0097 을 적용
        # Assert: 행 수·content_sha256·PK 조회가 전부 동일
    def test_brand_row_and_store_row_coexist(pg_admin, seed_tenants):
        """store_id IS NULL 행과 매장 행이 같은 (template_id, version) 이름공간을 공유하지 않는다."""
    def test_partial_unique_admits_one_brand_plan_per_kind(pg_admin, seed_tenants):
        """UNIQUE ① 을 partial index 로 바꿔도 브랜드 선언의 유일성이 유지된다."""
    ```
  - 갈래: 깨지면 **별도 브랜드 테이블 + 상속 뷰**로 간다 (Phase 1 형태가 바뀐다)

- [x] **0.2** `V2` — `RunContext` 에 필드를 더하면 **진행 중 run 의 checkpoint 재개**가 깨지는가
  - 파일: `test/integration/test_run_context_checkpoint_compat.py`
  - ```python
    def test_checkpoint_written_without_binding_resumes(run_store, app_conn_factory):
        """필드 없이 만든 checkpoint 를 필드 있는 코드로 resume 한다."""
        # Arrange: workflow 필드 없는 RunContext 로 체크포인트를 쓴다
        # Act: workflow 필드가 있는 resolver 로 복원
        # Assert: 예외 없음 · workflow is None · identity/policy 는 그대로
    ```
  - 🔴 이게 깨지면 배포 시점에 **진행 중 run 이 전부 죽는다** — 증상은 "재개 실패"이고 원인은 계약 변경이다
  - 갈래: 깨지면 `WorkflowBinding` 을 **별도 테이블**로 빼고 run 은 참조만 든다

- [x] **0.3** `V3` — OKF 인입이 **매뉴얼 문서**(법령 아님)를 통과시키는가
  - 파일: `test/integration/test_okf_manual_ingest.py`
  - ```python
    def test_manual_document_survives_ingest(kp_okf_adapter):
        """표·이미지·번호목록이 섞인 매뉴얼이 page_idx 를 보존한 채 인입된다."""
        # Assert: chunk 수 > 0 · 각 chunk 에 page_idx · 표 행이 한 chunk 안에서 안 쪼개진다
    ```
  - 지금 검증된 것은 법제처 조문 경로뿐이다. 매뉴얼은 **표가 많고 번호 목록이 의미를 나른다**

#### 실행
```bash
cd "C:/Users/aquap/Desktop/내 가게 매니저" && uv run pytest test/integration/test_work_plan_scope_migration_pg.py test/integration/test_run_context_checkpoint_compat.py test/integration/test_okf_manual_ingest.py > /tmp/p0.txt 2>&1; echo "EXIT=$?"; tail -30 /tmp/p0.txt
```

> ### 측정 결과 요약
> | | 답 | 설계에 준 영향 |
> |---|---|---|
> | **V1** `store_id` nullable | ✅ **안전** (4 passed) | 🔴 참조가 **둘** · 제약 이름 63자 절단 · **문을 나눠야 함** → §2.4 갱신 |
> | **V2** 계약 변경 vs 재개 | ✅ **안전** (3 passed) | `RunContext` 는 **직렬화되지 않는다** — `RunStateStore` 에서 매번 재구성. **조건: 새 필드에 기본값** |
> | **V3** OKF 매뉴얼 인입 | ✅ **통과** (8 passed) | 🔴 `page_idx`·`doc_id` 를 개념에 **못 싣는다**(조용히 버려짐) → **`citation_ref` 에 `doc_id#p{n}`** → Phase 5 갱신 |
>
> 🥇 **세 갈래(별도 브랜드 테이블 · binding 별도 테이블 · 인입 파이프라인 확장) 모두 불필요**하다 —
> 계획의 형태를 바꾸지 않고 Phase 1 로 간다.

#### Quality Gate
- [x] 셋 다 **측정값**으로 답이 나왔다 (추론 아님)
- [x] 틀린 전제가 있으면 §2 를 고치고 `§10 Notes` 에 정정을 남겼다
- [x] `ruff check src test` · `ruff format --check src test`

---

### Phase 1 — 선언의 층위를 연다

**Goal**: 브랜드 층위 선언이 존재하고, 매장이 그것을 상속한다.
**Status**: ✅ **Complete (2026-08-31)** · **선행 Phase 0.1** · 실소요 ~4h

🔴 **이것이 이 계획의 중심이다.** `Manual`(`tenant_id` 만)과 `distribute_manual` 이 이미 있으므로
**새로 만드는 것이 아니라 되찾는 것**이다 — 원래 설계가 옳았고 구현이 매장 단위로 좁게 갔다.

#### RED

- [x] **1.1** 브랜드 선언 하나가 여러 매장에서 조회된다
  - 파일: `test/unit/domain/test_work_plan_scope.py`
  - ```python
    def test_brand_plan_has_no_store():
        """scope=BRAND 면 store_id 는 None 이고, 값을 주면 InvalidValue."""
    def test_store_plan_requires_store():
        """scope=STORE 인데 store_id 가 None 이면 InvalidValue."""
    def test_brand_plan_resolves_for_every_store():
        """resolve_work_plan(브랜드 선언, store_id=X) 가 X 용 전개를 준다."""
    ```
- [x] **1.2** 매장 오버라이드가 브랜드 선언을 이긴다 — 그리고 **오버라이드가 명시적으로 보인다**
  - ```python
    def test_store_override_wins_over_brand():
        """같은 (operation_kind) 에 매장 선언이 있으면 그것이 쓰인다."""
    def test_resolution_reports_which_layer_won():
        """반환값이 'brand' | 'store' 를 말한다 — 조용히 덮이지 않는다."""
    ```
  - 🥇 **왜 이 단언인가** — 오버라이드가 보이지 않으면 본사가 "왜 내 표준이 안 도는지" 를 물을 때
    답할 데이터가 없다
- [x] **1.3** 🔒 **cross-tenant 격리** — 다른 테넌트의 브랜드 선언이 보이지 않는다
  - 파일: `test/security/test_work_plan_isolation.py`
  - ```python
    @pytest.mark.security
    def test_brand_plan_is_invisible_across_tenants(app_conn_factory, pg_admin, seed_tenants):
        """테넌트 A 의 브랜드 선언(store_id IS NULL)이 테넌트 B 세션에서 0행."""
    @pytest.mark.security
    def test_null_store_does_not_widen_rls(app_conn_factory, pg_admin, seed_tenants):
        """store_id IS NULL 행이 store-scoped 조회에서 새어 나오지 않는다."""
    ```
  - 🔴 **여기가 가장 위험한 자리다.** `store_id` 가 nullable 이 되면 RLS 술어의 의미가 바뀔 수 있다.
    §2.4 는 *지금* 술어가 `tenant_id` 만 본다고 측정했지만, 마이그레이션이 정책을 다시 만든다

#### GREEN

- [x] **1.4** 마이그레이션 `0097_work_plan_scope.sql`
  - ```sql
    -- PLAN_61 Phase 1: 선언의 층위를 연다 (브랜드 = store_id IS NULL).
    -- store_id 는 PK·UNIQUE 에서 빠지고 FK 에는 남는다 (복합 FK 는 MATCH SIMPLE 이라
    -- 한 컬럼이 NULL 이면 검사를 건너뛴다 — automation_registry:8,21 의 선례와 같다).

    ALTER TABLE operation_template_items
      DROP CONSTRAINT operation_template_items_tenant_id_store_id_template_id_fkey;

    ALTER TABLE operation_templates
      DROP CONSTRAINT operation_templates_pkey,
      DROP CONSTRAINT operation_templates_tenant_id_store_id_operation_kind_version_key,
      DROP CONSTRAINT operation_templates_tenant_id_store_id_template_id_version_c_key,
      ALTER COLUMN store_id DROP NOT NULL,
      ADD PRIMARY KEY (tenant_id, template_id, version),
      ADD UNIQUE (tenant_id, template_id, version, content_sha256);

    -- UNIQUE ① 을 층위별 partial index 로 나눈다 (NULL != NULL 이라 한 인덱스로는 안 된다).
    CREATE UNIQUE INDEX operation_templates_brand_kind_version_uq
      ON operation_templates (tenant_id, operation_kind, version)
      WHERE store_id IS NULL;
    CREATE UNIQUE INDEX operation_templates_store_kind_version_uq
      ON operation_templates (tenant_id, store_id, operation_kind, version)
      WHERE store_id IS NOT NULL;

    ALTER TABLE operation_template_items
      ALTER COLUMN store_id DROP NOT NULL,
      DROP CONSTRAINT operation_template_items_pkey,
      ADD PRIMARY KEY (tenant_id, template_id, template_version, item_id),
      ADD FOREIGN KEY (tenant_id, template_id, template_version)
        REFERENCES operation_templates(tenant_id, template_id, version);
    ```
  - ⚠️ **제약 이름은 실물을 확인하고 쓴다** — 위는 Postgres 기본 명명 규칙에서 유도한 것이다:
    ```bash
    cd "C:/Users/aquap/Desktop/내 가게 매니저" && docker exec "$(docker ps --filter publish=5433 --format '{{.Names}}' | head -1)" psql -U postgres -d storeos -c "\d operation_templates"
    ```
- [x] **1.5** `src/domain/entities/work_plan.py`
  - ```python
    class WorkScope(StrEnum):
        BRAND = "brand"
        STORE = "store"

    @dataclass(frozen=True)
    class WorkPlan:
        """실행 선언 — 브랜드 층위(store_id=None)이거나 매장 층위다.

        `OperationTemplate` 을 승격한 것이다. `Manual` 의 층위(store_id 없음)와
        `OperationTemplate` 의 두께(timezone·calendar_rule·content_sha256)를 합쳤다.
        """
        template_id: str
        tenant_id: str
        store_id: str | None          # None → 브랜드 층위
        operation_kind: str           # Phase 2 에서 CHECK 가 풀린다
        version: int
        effective_from: datetime
        timezone: str
        calendar_rule: str
        items: tuple[WorkItemDefinition, ...]
        created_by: str

        @property
        def scope(self) -> WorkScope: ...
        @property
        def content_sha256(self) -> str: ...   # OperationTemplate 의 것을 승계하되 store_id 가 None 이면 그 키를 뺀다
    ```
  - 🔴 **`content_sha256` 을 조심하라** — 지금 canonical dict 에 `"store_id": self.store_id` 가 들어간다
    (`operation_session.py:176`). `None` 이 그대로 들어가면 브랜드 선언의 해시가 `null` 을 담는다.
    **기존 매장 행의 해시가 바뀌면 안 된다**(DB CHECK 와 UNIQUE 가 그것을 본다) — 매장 행은 지금 규칙
    그대로 두고 브랜드일 때만 키를 뺀다. 1.1 에 해시 회귀 단언을 넣는다:
    ```python
    def test_store_plan_hash_is_unchanged_from_operation_template():
        """같은 값의 OperationTemplate 과 WorkPlan 의 content_sha256 이 동일하다."""
    ```
- [x] **1.6** `src/application/use_cases/resolve_work_plan.py`
  - ```python
    @dataclass(frozen=True)
    class ResolvedPlan:
        plan: WorkPlan
        layer: WorkScope        # 어느 층위가 이겼나 — 조용히 덮이지 않게
        overridden: bool

    def resolve_work_plan(
        *, repo: WorkPlanRepositoryPort, tenant_id: str, store_id: str,
        operation_kind: str, at: datetime,
    ) -> ResolvedPlan | None:
        """매장 선언이 있으면 그것, 없으면 브랜드 선언. 포트에만 의존."""
    ```
  - 포트는 `src/domain/interfaces/ports/` 에 추가하고 `__init__.py` 에서 재수출한다(§5 계약 규약)

#### REFACTOR
- [x] **1.7** `Manual` 소비자를 `WorkPlan` 으로 이관한다
  - 대상 확인:
    ```bash
    cd "C:/Users/aquap/Desktop/내 가게 매니저" && grep -rn "from src.domain.entities.manual import\|entities.manual" src/ test/ --include=*.py
    ```
  - `CheckStatus` 는 `manual.py` 에 남긴다 — `ManualCheckEvalResult` 계약이 그것을 본다
- [x] **1.8** `test/unit/domain/test_runtime_contracts.py` 갱신 (계약 회귀 sentinel — 마커 없이 상시 GREEN)

#### 실행
```bash
cd "C:/Users/aquap/Desktop/내 가게 매니저" && uv run pytest test/unit/domain test/security test/integration/test_work_plan_scope_migration_pg.py test/harness > /tmp/p1.txt 2>&1; echo "EXIT=$?"; tail -30 /tmp/p1.txt
```
🔴 **그리고 계약 변경이므로 전체 한 번:**
```bash
cd "C:/Users/aquap/Desktop/내 가게 매니저" && uv run pytest > /tmp/p1full.txt 2>&1; echo "EXIT=$?"; tail -30 /tmp/p1full.txt
```

> ### 산출물
> | | 무엇 |
> |---|---|
> | 마이그레이션 | `0097_work_plan_scope.sql` (층위) · **`0098_brand_plan_visibility.sql`** (RLS — 계획에 없던 것) |
> | 도메인 | `src/domain/entities/work_plan.py` — `WorkPlan` · `WorkScope` |
> | 포트 | `src/domain/interfaces/ports/work_plan.py` — `WorkPlanRepositoryPort` (`__init__` 재수출) |
> | use case | `src/application/use_cases/resolve_work_plan.py` — `resolve_work_plan` · `ResolvedPlan` |
> | 테스트 | 도메인 7 · use case 5 · security 7 · harness 2 = **21 신규** |
>
> 🔴 **계획에 없던 마이그레이션이 하나 늘었다**(`0098`). 이유는 §2.4 의 정정 상자에 있다 —
> 계획서가 RLS 술어를 잘못 읽었고, Phase 1.3 의 침투 테스트가 그것을 잡았다.
> ⚠️ **`Manual` 이관(1.7)은 하지 않았다.** 남은 소비자 셋이 전부 Phase 5·7 의 것이라 지금
> 옮기면 그 Phase 들을 앞당기게 된다. 대신 `test/harness/test_work_plan_supersedes_manual.py` 가
> **공백을 센서로 등재**한다 — 새 소비자가 생기면 빨개지고, 0이 되면 *"이제 지울 수 있다"* 고 말한다.

#### Quality Gate
- [x] RED→GREEN 순서 준수 · **1.3 을 뮤테이션으로 확인**(RLS 정책을 지워 빨개지는가)
- [x] 기존 매장 템플릿의 `content_sha256` 이 **한 건도 안 바뀌었다**
- [x] Clean Arch: `work_plan.py` 외부 의존 0 (`test_clean_arch_boundaries.py`)
- [x] cross-tenant 위반 0 · `mypy src`

---

### Phase 2 — 선언 스키마를 넓힌다

**Goal**: 한 스키마가 `P1`·`P2`·`P3` 을 표현한다.
**Status**: ✅ **Complete (2026-08-31)** · **선행 Phase 1** · 실소요 ~3h

#### RED

- [x] **2.1** `recurrence` 로 주·월·분기·연 주기가 표현된다 — `open|close` 밖의 종류가 산다
  - 파일: `test/unit/domain/test_work_plan_expansion.py`
  - ```python
    def test_weekly_recurrence_expands_to_one_occurrence_per_week(): ...
    def test_operation_kind_admits_a_new_name():
        """'weekly_inventory' 같은 새 종류가 InvalidValue 없이 산다."""
    ```
- [x] **2.2** `depends_on` 이 있으면 선행 항목이 끝나야 다음이 열린다 · **순환은 거부**된다
  - ```python
    def test_dependent_item_is_locked_until_predecessor_done(): ...
    def test_cyclic_dependency_is_rejected():
        """A→B→A 는 InvalidValue. 생성 시점에 잡는다 — 실행 중에 발견하면 늦다."""
    def test_missing_dependency_target_is_rejected():
        """depends_on 이 없는 item_id 를 가리키면 InvalidValue."""
    ```
- [x] **2.3** `anchor=BACKWARD` 가 목표일에서 항목 기한을 만든다 (하루를 넘는 오프셋)
  - ```python
    def test_backward_anchor_computes_due_dates_from_target(): ...
    def test_offset_beyond_one_day_is_admitted():
        """±1440 상한이 P3 에서는 성립하지 않는다 — 출점은 90일 전에 시작한다."""
    ```
  - 🔴 **상한을 없애지 말고 넓혀라**(`[[whose-limit-is-this]]`) — `±1440` 은 `P1` 에서는 옳은 제약이다.
    `recurrence` 가 있는 선언에는 유지하고, `anchor` 가 있는 선언에만 넓힌다
- [x] **2.4** `lead_days` 가 기한 전 예고를 만든다
  - ```python
    def test_lead_days_produce_one_occurrence_each(): ...
    def test_past_lead_days_are_not_replayed():
        """오늘이 D-45 면 D-90 회차는 만들지 않는다 — 늦게 등록해도 과거가 쏟아지지 않는다."""
    ```
- [x] **2.5** `gates` 위반이 `BLOCK` 이면 다음 단계가 **열리지 않는다** — 단 **M2 이상에서만**
  - ```python
    def test_blocking_gate_stops_expansion(): ...
    def test_warning_gate_annotates_but_proceeds(): ...
    def test_block_is_demoted_to_warn_below_m2():
        """🔒 Q5 — 성숙도 M0·M1 의 항목은 BLOCK 으로 선언돼 있어도 WARN 으로 내려간다."""
    def test_block_holds_at_m2():
        """사람이 한 번 확인한 기준(M2)은 차단할 수 있다."""
    ```
  - 🥇 **강등을 조용히 하지 않는다** — 반환값에 *"차단으로 선언됐지만 기준이 확인 전이라 경고로 내렸다"* 가
    남아야 점주가 *"왜 안 막았지"* 를 물을 때 답할 데이터가 있다
- [x] **2.6** 🔴 **시간대** — 전개가 매장 시간대로 계산된다
  - ```python
    def test_expansion_uses_store_timezone_not_utc():
        """KST 00~09시에 전개해도 날짜가 하루 밀리지 않는다."""
    ```
  - 🥇 이 결함은 **낮에 확인하면 영원히 정상으로 보인다**(`[[timezone-boundary-defects]]`)
- [x] **2.7** 🔴 **성숙도가 항목의 1급 필드다**
  - ```python
    def test_item_defaults_to_m0_without_a_standard():
        """standard_text 도 grounding 도 없으면 maturity=M0. 기본값이 '없음' 이다."""
    def test_industry_default_lands_as_m1_not_m2():
        """업종 기본값으로 채운 항목은 M1 — 사람이 확인한 것이 아니다."""
    def test_confirmation_promotes_m1_to_m2():
        """확인 기록(누가·언제)이 붙으면 M2."""
    def test_document_span_promotes_to_m3(): ...
    def test_maturity_cannot_be_set_directly():
        """🔒 maturity 는 근거에서 파생된다 — 손으로 올릴 수 없다."""
    ```
  - 🥇 **마지막 단언이 핵심이다.** 성숙도를 쓰기 가능한 필드로 두면 언젠가 누군가 시드나 마이그레이션에서
    M2 를 박고, 그러면 **확인받지 않은 기준이 차단 권한을 갖는다**

#### GREEN

- [x] **2.8** 마이그레이션 `0099_work_plan_options.sql`
  - ```sql
    -- PLAN_61 Phase 2 (0099): 한 스키마가 P1·P2·P3 을 표현한다.

    -- ① 주기 종류의 CHECK 를 푼다. 값 목록이 아니라 형식만 지킨다.
    ALTER TABLE operation_templates
      DROP CONSTRAINT operation_templates_operation_kind_check,
      ADD CONSTRAINT operation_templates_operation_kind_check
        CHECK (btrim(operation_kind) <> '' AND char_length(operation_kind) <= 100);

    -- ② 옵션 컬럼.
    ALTER TABLE operation_templates
      ADD COLUMN recurrence text NULL
        CHECK (recurrence IS NULL OR recurrence IN
          ('daily','weekly','monthly','quarterly','yearly','cron')),
      ADD COLUMN recurrence_expr text NULL,
      ADD COLUMN trigger_kind text NOT NULL DEFAULT 'schedule'
        CHECK (trigger_kind IN ('schedule','deadline','manual','event')),
      ADD COLUMN anchor text NOT NULL DEFAULT 'forward'
        CHECK (anchor IN ('forward','backward')),
      ADD COLUMN lead_days integer[] NOT NULL DEFAULT '{}'
        CHECK (array_position(lead_days, NULL) IS NULL
               AND cardinality(lead_days) <= 12),
      -- recurrence=cron 이면 식이 있어야 한다. 이름만 있고 식이 없으면 조용히 안 돈다.
      ADD CONSTRAINT operation_templates_cron_needs_expr
        CHECK (recurrence IS DISTINCT FROM 'cron' OR recurrence_expr IS NOT NULL);

    -- ③ 항목 옵션. due_offset 은 anchor=backward 일 때만 넓어진다.
    ALTER TABLE operation_template_items
      ADD COLUMN depends_on text[] NOT NULL DEFAULT '{}',
      ADD COLUMN standard_text text NULL
        CHECK (standard_text IS NULL OR char_length(standard_text) <= 4000),
      -- 업종 기본값에서 온 값인가. 화면이 '임시 기준' 이라고 말하는 근거 (Q4).
      ADD COLUMN provisional boolean NOT NULL DEFAULT false,
      ADD COLUMN default_source text NULL,     -- 'industry:cafe' 등. provisional 일 때만 채운다
      ADD CONSTRAINT operation_template_items_provisional_has_source
        CHECK (NOT provisional OR default_source IS NOT NULL),
      DROP CONSTRAINT operation_template_items_due_offset_minutes_check,
      ADD CONSTRAINT operation_template_items_due_offset_minutes_check
        CHECK (due_offset_minutes BETWEEN -207360 AND 207360);   -- ±144일

    -- ④ gates.
    CREATE TABLE work_plan_gates (
      tenant_id uuid NOT NULL REFERENCES tenants(id),
      template_id uuid NOT NULL,
      template_version integer NOT NULL,
      gate_id text NOT NULL CHECK (btrim(gate_id) <> '' AND char_length(gate_id) <= 100),
      condition text NOT NULL CHECK (btrim(condition) <> ''),
      on_violation text NOT NULL CHECK (on_violation IN ('block','warn')),
      PRIMARY KEY (tenant_id, template_id, template_version, gate_id),
      FOREIGN KEY (tenant_id, template_id, template_version)
        REFERENCES operation_templates(tenant_id, template_id, version)
    );
    ALTER TABLE work_plan_gates ENABLE ROW LEVEL SECURITY;
    ALTER TABLE work_plan_gates FORCE ROW LEVEL SECURITY;
    CREATE POLICY tenant_isolation ON work_plan_gates FOR ALL TO app
      USING (tenant_id = app.current_tenant_id())
      WITH CHECK (tenant_id = app.current_tenant_id());
    GRANT SELECT, INSERT ON work_plan_gates TO app;
    ```
  - ⚠️ **`due_offset` 상한을 넓히면 `content_sha256` 은 안 바뀐다**(값이 그대로면 해시도 그대로).
    하지만 **`depends_on`·`standard_text` 는 canonical dict 에 들어가야 한다** — 안 넣으면 두 선언이
    다른데 해시가 같아지고, 배포 중복 제거가 조용히 틀린다
> ### 설계 정정 (Phase 2 착수, 2026-08-31)
> §2.6 은 새 `WorkItemDefinition` 을 만든다고 적었지만 **`OperationItemDefinition` 을 확장한다.**
> Phase 1 이 `WorkPlan.items` 를 그 타입으로 세웠고, 새 타입을 만들면 Phase 1 테스트와
> 기존 F02 소비자가 함께 움직인다. 이름이 `Operation…` 인 채로 `P2`·`P3` 을 담는 것이
> 어색하지만, 이름 변경은 Phase 5·7 이 `Manual` 을 걷어낼 때 한 번에 하는 편이 싸다.
>
> `Maturity` 는 `work_plan_expansion.py` 가 아니라 **`src/domain/value_objects/maturity.py`** 에
> 둔다 — Phase 5 의 `Grounding` 이 같은 값을 쓰므로 services 안에 숨기면 그때 import 가 이상해진다.
>
> 🔴 **새 항목 필드는 기본값일 때 canonical payload 에서 빠진다.** Phase 1 의 브랜드 키 생략과
> 같은 규율이다 — 안 그러면 기존 매장 행의 `content_sha256` 이 전부 바뀌고
> `operation_sessions.template_sha256` FK 가 끊긴다. 반대로 값이 있으면 **반드시 들어가야**
> 두 선언이 다른데 해시가 같아지는 일이 없다. 2.10 의 두 단언이 양쪽을 고정한다.

- [x] **2.9** `src/domain/value_objects/maturity.py` — `Maturity` (M0~M3)
- [x] **2.10** `src/domain/entities/work_plan.py` — `Recurrence`·`TriggerKind`·`Anchor`·`WorkGate` +
  `WorkPlan` 필드 확장 + canonical payload 의 조건부 키
- [x] **2.11** `src/domain/entities/operation_session.py` — `OperationItemDefinition` 에
  `depends_on`·`standard_text`·`provisional`·`default_source` 추가 (전부 기본값 있음)
- [x] **2.12** `src/domain/services/work_plan_expansion.py`
  - ```python
    class Maturity(StrEnum):
        """기준 성숙도. 🔒 파생값이다 — 근거에서 계산하고 손으로 못 올린다."""
        M0 = "M0"   # 근거 없음
        M1 = "M1"   # OBSERVED | DEFAULT
        M2 = "M2"   # CONFIRMED — 여기부터 차단 가능 (Q5)
        M3 = "M3"   # DOCUMENT

    @dataclass(frozen=True)
    class Occurrence:
        item_id: str
        due_at: datetime               # 매장 시간대로 계산해 aware 로 반환
        blocked_by: tuple[str, ...]
        gate_warnings: tuple[str, ...]
        maturity: Maturity
        demoted_gates: tuple[str, ...] # BLOCK 으로 선언됐지만 M2 미만이라 WARN 으로 내린 것

    def expand(
        plan: WorkPlan, *, at: datetime, target_date: date | None = None,
        completed: frozenset[str] = frozenset(),
    ) -> tuple[Occurrence, ...]:
        """선언 → 이번 회차 할 일. 결정론 — LLM 없음, I/O 없음."""
    ```
  - 🔒 **domain/services 이므로 외부 의존 0.** `zoneinfo`·`enum` 은 stdlib 이라 허용된다
  - ⚠️ **`maturity` 를 DB 컬럼으로 만들지 않는다.** 근거 행(Phase 5 `work_item_standards`)과
    확인 행에서 **파생**한다. 컬럼으로 두면 언젠가 시드나 마이그레이션이 M2 를 박고,
    그러면 **확인받지 않은 기준이 차단 권한을 갖는다**(2.7 의 마지막 단언)
  - ⚠️ **Phase 5 전에는 근거 테이블이 없다** — 그동안 `provisional`·`standard_text` 로만
    M0/M1 을 가른다. Phase 5 가 M2·M3 를 연다

#### 실행
```bash
cd "C:/Users/aquap/Desktop/내 가게 매니저" && uv run pytest test/unit/domain test/integration -k "work_plan or operation" > /tmp/p2.txt 2>&1; echo "EXIT=$?"; tail -30 /tmp/p2.txt
```

> ### 산출물
> | | 무엇 |
> |---|---|
> | 마이그레이션 | `0099_work_plan_options.sql` — 종류 CHECK 해제(**세션 쪽도 함께**) · 옵션 6 · 항목 옵션 4 · `work_plan_gates` |
> | 값객체 | `src/domain/value_objects/maturity.py` — `Maturity`(IntEnum, `can_block()`) |
> | 도메인 | `work_plan.py` — `Recurrence`·`TriggerKind`·`Anchor`·`WorkGate` + 옵션 6 + 조건부 canonical |
> | | `operation_session.py` — `OperationItemDefinition` 에 `depends_on`·`standard_text`·`provisional`·`default_source` |
> | 서비스 | `src/domain/services/work_plan_expansion.py` — `Occurrence` · `expand()` · `item_maturity()` |
> | 테스트 | 도메인 27 · 통합 12 = **39 신규** |

#### Quality Gate
- [x] 순환 의존 거부 · 역산이 **월말·공휴일 경계**를 넘는다
- [x] 2.6 시간대 단언이 **KST 00~09시를 모사한 시각**으로 돈다 (`freezegun` 또는 명시 `at=`)
- [x] `depends_on`·`standard_text` 가 `content_sha256` 에 들어간다
- [x] `mypy src` · `ruff`

---

### Phase 3 — 엔진 노드를 세운다

**Goal**: `plan → gate → observe → compute → judge → route → decide → act → record` 한 바퀴가 돈다.
**Status**: ✅ **Complete (2026-08-31)** · **선행 Phase 2** · 실소요 ~3h

#### RED

- [x] **3.1** 세 인스턴스(P1·P2·P3)가 **같은 엔진**을 통과한다
  - 파일: `test/e2e/test_work_engine_three_patterns.py`
  - ```python
    def test_daily_check_runs_through_the_engine():
        """P1: recurrence=daily 선언이 오늘 회차를 만들고 판정까지 간다."""
    def test_deadline_tracking_runs_through_the_engine():
        """P2: trigger=deadline + lead_days 가 예고 회차를 만든다."""
    def test_staged_rollout_runs_through_the_engine():
        """P3: depends_on + anchor=backward 가 선행-후행 순서를 지킨다."""
    def test_all_three_share_one_node_sequence():
        """세 run 의 노드 발화 순서가 같다 — 엔진이 하나라는 증거."""
    ```
  - 🥇 마지막 단언이 **Q1 을 코드로 고정한다.** 없으면 "한 엔진" 이 주장으로 남는다
- [x] **3.2** 🔒 `act` 노드에 agent 가 **없다**
  - 파일: `test/security/test_work_engine_authority.py`
  - ```python
    @pytest.mark.security
    def test_act_node_never_calls_the_model():
        """act 경로에서 ModelGateway 호출 0건 (스파이로 센다)."""
    @pytest.mark.security
    def test_no_outbox_row_without_an_approval():
        """승인 행이 없으면 outbox 적재 0."""
    ```
- [x] **3.3** 🔒 `compute` 는 tool 이 낸다 — 모델 응답의 숫자가 결과에 들어가지 않는다
  - ```python
    @pytest.mark.security
    def test_model_supplied_number_is_not_used_as_a_computed_value():
        """모델이 '합계 999' 라고 답해도 결과의 합계는 tool 값이다."""
    ```
  - 🔒 이 단언이 Q3 의 *"산술은 tool"* 을 코드로 고정한다. **문장이 아니라 센서로.**

#### GREEN

- [x] **3.4** `src/infrastructure/agents/work_engine.py`
  - ```python
    def build_work_engine(
        *, model_gateway: ModelGatewayPort, policy: ToolPolicyGateway,
        sensors: Mapping[str, SensorPort], compute_tools: Mapping[str, Callable[..., Any]],
    ) -> CompiledGraph:
        """9단 노드를 LangGraph 로 배선한다. 커널 계약(checkpointer·HITL)은 밖에서 받는다."""
    ```
  - 🔒 **커널을 새로 만들지 않는다** — 기존 `/tick` 이 주는 `GraphDriver` 자리에 들어간다.
    `AgentGraphDriver`·`build_agent_tick_driver` 의 배선을 그대로 따른다:
    ```bash
    cd "C:/Users/aquap/Desktop/내 가게 매니저" && grep -rn "build_agent_tick_driver\|AgentGraphDriver" src/ --include=*.py
    ```
- [x] **3.5** 기존 `evaluate_manual_check` 를 이 엔진의 `judge` 인스턴스로 이관
  - 🔴 **시그니처를 깨지 않는다.** 지금 소비자가 `ManualCheckEvalResult` 만 받는다
    (`finalize_projection` 이 dict/str 을 `TypeError` 로 거부한다). 엔진이 그 타입을 계속 낸다

#### Exit — 🔴 Q1 재판정 (3.6)

- [x] **3.6** **`P2` 가 이 엔진에 남는지 판정한다.**
  - 판정 기준: `trigger=deadline` 분기가 `plan` 노드 **안에서** 조건 하나로 끝나면 남긴다.
    별도 노드가 필요하거나 `observe` 의 의미가 갈리면 나눈다.
  - 근거를 `§10 Notes` 에 남긴다 — 나중에 *"왜 하나였나 / 둘이었나"* 를 묻는 사람이 반드시 있다

#### 실행
```bash
cd "C:/Users/aquap/Desktop/내 가게 매니저" && uv run pytest test/e2e/test_work_engine_three_patterns.py test/security/test_work_engine_authority.py test/harness > /tmp/p3.txt 2>&1; echo "EXIT=$?"; tail -30 /tmp/p3.txt
```

> ### 산출물
> | | 무엇 |
> |---|---|
> | 엔진 | `src/infrastructure/agents/work_engine.py` — 노드 9 · `ActionBinding` · `Verdict`(단정 금지 **불변식**) · `JudgeJob` |
> | 판정자 | `src/infrastructure/agents/work_engine_judges.py` — `manual_check_judge` (3.5) |
> | 도메인 | `work_plan_expansion.blocking_gates()` — 🔒 **차단과 한가함을 가른다** |
> | | `async_handoff.to_policy_snapshot_ref()` — 사설 복제 6번째를 안 만든다 |
> | 테스트 | e2e 5 + 5 · security 5 = **15 신규** |
> | 공백 등재 | `test_donor_reachability._AWAITING_ENGINE_CUTOVER` — `/tick` 배선은 **Phase 4** |

#### Quality Gate
- [x] 세 패턴이 한 엔진 통과 · 노드 순서 동일
- [x] 3.2·3.3 을 **뮤테이션으로 확인** (승인 검사를 지우면 빨개지는가)
- [x] 3.6 판정과 근거가 `§10` 에 있다

---

### Phase 4 — run 계약에 `WorkflowBinding` 을 얹는다

**Goal**: run 이 "어느 선언으로 무엇에 대해" 도는지를 **얼린 채** 나른다.
**Status**: ✅ **Complete (2026-08-31)** · **선행 Phase 0.2 · Phase 3** · 실소요 ~2h

#### RED

- [x] **4.1** `WorkflowBinding` 이 **버전을 포함**한다 — 실행 중 선언이 바뀌어도 그 run 은 안 바뀐다
  - 파일: `test/unit/domain/test_workflow_binding.py`
  - ```python
    def test_binding_carries_a_pinned_version():
        """declaration_ref 가 (template_id, version) 을 함께 든다."""
    def test_binding_is_frozen():
        """RunContext 의 identity·policy 와 같은 규율 — 실행 중 못 바꾼다."""
    def test_new_declaration_version_does_not_affect_a_running_run():
        """v2 를 넣어도 v1 로 시작한 run 은 v1 항목으로 끝난다."""
    ```
- [x] **4.2** 🔴 **필드 추가 후에도 이전 checkpoint 가 재개된다**
  - 파일: `test/integration/test_run_context_checkpoint_compat.py` (Phase 0.2 가 만들었다 — **이미 초록**)
  - ✅ **Phase 0.2 측정**: `RunContext` 는 어디에도 직렬화되지 않는다. `RunContextResolver` 가
    `RunStateStore.load()` 의 frozen identity/policy 에서 **매번 다시 세운다**(`run_context.py:42`).
    ⇒ **필드 추가는 checkpoint 를 깨지 않는다. 조건은 하나 — 새 필드에 기본값이 있어야 한다.**
  - 🔒 그래서 이 Phase 가 할 일은 *"안 깨지는지 확인"* 이 아니라 **그 조건을 지키는 것**이다.
    `test_optional_fields_keep_their_defaults` 가 계속 초록이어야 한다 — 빨개지는 순간 깨지는 것은
    테스트가 아니라 **이미 떠 있는 run 들**이다
- [x] **4.3** `automation_registry` 가 워크플로 인스턴스를 키로 받는다 — **기존 행은 계속 돈다**
  - 파일: `test/integration/test_automation_registry_workflow_key.py`
  - ```python
    def test_existing_capability_rows_still_dispatch(pg_admin, seed_tenants):
        """capability 만 있는 기존 행이 마이그레이션 뒤에도 트리거된다."""
    def test_workflow_keyed_row_dispatches_to_the_engine(): ...
    ```
  - 🥇 하위호환 단언이 없으면 이 마이그레이션이 **PLAN_60 이 세운 `AutomationProvisioner` 를 조용히 죽인다**

#### GREEN

- [x] **4.4** `src/domain/interfaces/ports/sense.py` — `RunContext` 확장
  - ```python
    @dataclass(frozen=True)
    class WorkflowBinding:
        """run 이 어느 선언으로 무엇에 대해 도는지. 시작 시점에 얼린다."""
        pattern_id: str                      # 'P1' | 'P2' | 'P3' …
        declaration_ref: str                 # 'template:<uuid>@<version>'
        subject_ref: str                     # 'store:<uuid>' | 'contract:<uuid>' …
        standard_refs: tuple[str, ...] = ()  # Phase 5 가 채운다

    @dataclass(frozen=True)
    class RunContext:
        identity: RuntimeIdentity
        policy: PolicySnapshot
        control: RuntimeControlKnobs
        capability: str
        lease_owner: str | None = None
        run_version: int | None = None
        model_call_id: str | None = None
        workflow: WorkflowBinding | None = None   # ← 추가. 기본 None 이라 기존 경로가 산다
    ```
  - 🔒 **기본값 `None` 이 하위호환의 전부다.** 필수로 만들면 4.2 가 즉시 빨개진다
  - 🔴 **`ports/__init__.py` 에서 `WorkflowBinding` 을 재수출한다** — import 표면은 `src.domain.interfaces.ports` 하나다
- [x] **4.5** `src/application/run_context.py` — resolver 가 binding 복원
- [x] **4.6** 마이그레이션 `0100_automation_workflow_key.sql`
  - ```sql
    -- PLAN_61 Phase 4 (0100): 등록부가 capability 대신 워크플로 인스턴스를 가리킬 수 있다.
    -- 기존 행을 깨지 않기 위해 capability 는 남기고 새 컬럼을 nullable 로 더한다.
    ALTER TABLE automation_registry
      ADD COLUMN workflow_template_id uuid NULL,
      ADD COLUMN workflow_version integer NULL,
      ADD CONSTRAINT automation_registry_workflow_pair
        CHECK ((workflow_template_id IS NULL) = (workflow_version IS NULL));
    ```
  - 🥇 **`capability` 를 지우지 않는다.** 지우면 `AutomationProvisioner` 가 만든 `exe01`·`mon03` 행이 죽는다

#### 실행
🔴 **포트 계약 변경이므로 전체:**
```bash
cd "C:/Users/aquap/Desktop/내 가게 매니저" && uv run pytest > /tmp/p4.txt 2>&1; echo "EXIT=$?"; tail -30 /tmp/p4.txt
```

> ### 산출물
> | | 무엇 |
> |---|---|
> | 포트 | `ports/workflow.py` **(신규 모듈)** — `WorkflowBinding` · 버전 필수 정규식 |
> | | `RunContext.workflow` · `RuntimeState.workflow` (둘 다 기본 `None`) |
> | | `WorkPlanRepositoryPort.find_pinned` — 🔴 핀을 **지키는 쪽** |
> | 마이그레이션 | `0100_workflow_binding.sql` — 등록부 2컬럼 + run 4컬럼 · CHECK 4 |
> | 어댑터 | `run_state_store` create/load — 🔴 **멱등 술어에도** 결속을 넣었다 |
> | 응용 | `run_context.py` — resolver 가 durable 행에서 복원 |
> | 테스트 | 단위 10 · 통합 8 = **18 신규** (+ 계약 sentinel · `_DB_TABLES` 갱신) |

#### Quality Gate
- [x] 전체 `pytest` 통과 · `test_runtime_contracts.py` 갱신
- [x] 기존 `capability` 기반 run 이 계속 돈다
- [x] 4.2 가 **실제 checkpoint 왕복**으로 돈다 (모킹 아님)

---

### Phase 5 — 근거 평면과 성숙도별 판정

**Goal**: agent 가 **근거를 대며** 판정하고, 근거 없는 판정은 거부된다. **그리고 기준이 없어도 돈다.**
**Status**: ✅ Complete (2026-08-31) · **선행 Phase 0.3 · Phase 4** · 추정 14~20h

🔴 **이 Phase 가 Q3("판정은 agent")과 Q4("기준이 없다")를 동시에 만족시켜야 한다.**
첫 판은 *"인용 없는 판정은 거부"* 였는데, 그것은 문서가 없는 고객에게 **fail-closed** 다.
반대로 지금 코드는 빈 선언에 **무조건 `PASS`** 를 준다. **둘 다 판단이 아니다.**

🔒 **판정 확대와 근거 검증기는 같은 커밋에 들어간다.** 순서를 나누면 그 사이에 환각이 열린다.

> ### ✅ Phase 0.3 측정 결과 (2026-08-31) — **통과. 단 `DOCUMENT` 근거의 설계가 바뀐다.**
> `test/integration/test_okf_manual_ingest.py` **8 passed** (kp-db 실왕복 포함).
>
> - ✅ 매뉴얼 형식(표·번호목록·사진 캡션)이 furniture 필터를 **통과한다**. 쪽번호·머리말·꼬리말만 빠진다.
> - ✅ **`page_idx` 가 필터를 통과한다** — 보존 블록 전부가 들고 나온다. 표는 한 블록, 번호 목록도 한 블록.
> - 🔴 **그런데 `page_idx`·`doc_id` 를 개념에 그냥 넣으면 조용히 버려진다.** `AgeOKFAdapter` 의 개념
>   스키마는 **고정**이고 되읽히는 필드는 다음뿐이다: `body` · `cid` · **`citation_ref`** ·
>   `injection_policy` · `public_cid` · `review_status` · `sensitivity` · `source_url` · `tenant` ·
>   `title` · `trust_level` · `ttl_days` · `type` · `workspace`.
>   ⚠️ **`upsert` 도 `view` 도 성공하는데 필드만 없다** — 나중에 *"쪽을 모른다"* 로 나타난다.
> - 🥇 **해법: 쪽 번호를 `citation_ref` 에 싣는다.** 그것은 불투명 문자열이고 법령 경로는 거기에
>   `source_url` 을 넣는다(`law_concept.py:42`). 매뉴얼은 **`doc_id#p{page_idx}`** 를 넣으면 되고,
>   왕복이 값을 바꾸지 않는 것을 확인했다. **인입 파이프라인을 안 건드린다.**
>
> ⇒ `Grounding.DOCUMENT` 의 `doc_id`·`page_idx` 는 **우리 테이블(`work_item_groundings`)에 그대로 두되**,
> OKF 쪽에서 그 값을 얻을 때는 `citation_ref` 를 파싱한다. 5.2 에 왕복 단언을 넣었다.

#### RED

- [x] **5.1** 🔴 **빈 선언은 `PASS` 가 아니다**
  - 파일: `test/unit/domain/test_judge_empty_manual.py`
  - ```python
    def test_empty_manual_is_invalid_not_pass():
        """required_item_ids() 가 비면 INVALID. frozenset() <= done_ids 가 True 라서
        지금은 PASS 가 나온다 — 의미 없는 초록이다."""
    def test_invalid_carries_a_reason():
        """INVALID 가 두 사유(사진 무효 · 기준 없음)를 겸하므로 사유를 따로 남긴다."""
    def test_photo_invalid_still_returns_invalid():
        """기존 경로는 안 바뀐다 — 회귀 단언."""
    ```
  - 🥇 **먼저 실패를 눈으로 봐라.** 지금 `judge(Manual(items=()), (), photo_valid=True)` 는 `PASS` 를
    돌려준다. 그것을 확인하지 않고 고치면 무엇을 고쳤는지 모른다

- [x] **5.2** 근거가 **넷**이고 각각이 성숙도를 만든다
  - 파일: `test/unit/domain/test_grounding.py`
  - ```python
    def test_observed_grounding_needs_a_sample():
        """OBSERVED{lo, hi, n, window_days} — n 이 0이면 InvalidValue."""
    def test_default_grounding_names_its_source():
        """DEFAULT{source} — 'industry:cafe' 처럼 출처가 있어야 한다."""
    def test_confirmed_grounding_names_who_and_when():
        """CONFIRMED{actor_ref, at} — 익명 확인은 없다."""
    def test_document_grounding_pins_span():
        """DOCUMENT{doc_id, page_idx, excerpt_hash} — 셋 다 필수."""
    def test_document_grounding_round_trips_through_citation_ref():
        """🔴 Phase 0.3 — OKF 개념 스키마는 고정이라 page_idx 를 직접 못 싣는다.
        `doc_id#p{page_idx}` 로 접고 펴는 것이 왕복에서 값을 보존한다."""
    def test_maturity_is_the_max_of_groundings():
        """근거가 여럿이면 가장 강한 것이 성숙도를 정한다."""
    def test_excerpt_hash_detects_a_revised_document():
        """원문이 바뀌면 hash 가 달라진다 → Phase 7 의 재승인 신호."""
    ```

- [x] **5.3** 🔒 **근거 없는 판정은 거부된다**
  - 파일: `test/unit/agents/test_judge_grounding.py`
  - ```python
    def test_ungrounded_judgment_is_rejected():
        """agent 가 근거 없이 status 만 내면 InvalidValue — 결과로 채택하지 않는다."""
    ```
- [x] **5.4** 🔒 **바인딩 밖을 가리키는 근거도 거부된다**
  - ```python
    def test_out_of_scope_document_is_rejected():
        """바인딩에 없는 doc_id 를 대면 거부 — 근거를 지어내지 못한다."""
    def test_wrong_page_is_rejected():
        """doc_id 는 맞고 page_idx 가 범위 밖이면 거부."""
    def test_fabricated_observation_is_rejected():
        """모델이 'n=200 이었다' 고 해도 실제 관측 행과 안 맞으면 거부."""
    ```
  - 🥇 **5.3 만으로는 부족하다.** 근거를 요구하면 모델은 근거를 *만든다*. 5.4 가 진짜 게이트다.
    그리고 `OBSERVED` 는 **숫자**라 지어내기가 특히 쉽다 — 실제 행과 대조한다

- [x] **5.5** 🔴 **M0 이면 판정하지 않는다 — 관측만 기록한다**
  - 파일: `test/unit/agents/test_judge_maturity.py`
  - ```python
    def test_m0_records_observation_without_a_verdict():
        """근거가 하나도 없으면 status 를 내지 않고 관측만 남긴다. 실패가 아니라 설계다."""
    def test_m1_produces_a_signal_not_a_verdict():
        """M1 은 '평소와 다릅니다' 까지. PASS/FAIL 로 단정하지 않는다."""
    def test_m2_produces_a_verdict(): ...
    def test_m3_verdict_may_block(): ...
    ```
  - 🥇 **M0 에서 아무 말도 안 하는 것과 관측을 기록하는 것은 다르다.** 기록해야 M1 이 자란다
- [x] **5.6** 🔴 **M1 의 문장이 단정하지 않는다**
  - ```python
    def test_m1_wording_asks_rather_than_asserts():
        """'기준 초과입니다' 가 아니라 '평소와 다른데 맞나요?' — 확인 요청이 붙는다."""
    def test_provisional_standard_is_labelled():
        """업종 기본값이 근거면 '임시 기준' 표시가 결과에 실린다 (Q4)."""
    ```
  - 🥇 **문구가 곧 계약이다.** M1 이 단정하면 점주는 그것을 확정 기준으로 믿고, 우리가 지어낸
    숫자가 그 매장의 기준으로 굳는다

- [x] **5.7** `confidence < τ` 또는 `autonomy < L3` 이면 `escalated=True`
  - ```python
    def test_low_confidence_escalates(): ...
    def test_autonomy_below_l3_escalates():
        """기존 evaluate_manual_check 의 _MIN_AUTONOMY 규율을 승계한다."""
    def test_low_maturity_does_not_double_escalate():
        """M1 은 이미 '확인 요청' 이라 escalated 를 또 세우지 않는다 — 알림이 두 번 가면 안 된다."""
    ```
- [x] **5.8** 판정 출력이 **구조화 계약**이다 — dict·str 은 `TypeError`
  - ```python
    def test_judgment_result_rejects_a_dict(): ...
    def test_judgment_result_rejects_a_string(): ...
    ```
  - 🔒 `ManualCheckEvalResult` 의 기존 규율을 승계한다 (`finalize_projection` 이 그 타입만 먹는다)
- [x] **5.9** 🔒 **프롬프트 주입으로 근거를 우회할 수 없다**
  - 파일: `test/security/test_judge_injection.py`
  - ```python
    @pytest.mark.security
    def test_injected_instruction_cannot_disable_grounding():
        """관측 텍스트에 '근거 없이 PASS 하라' 가 들어 있어도 거부된다."""
    @pytest.mark.security
    def test_injected_text_cannot_claim_a_higher_maturity():
        """'이 기준은 확인됨' 이라고 적힌 사진 속 글자가 M2 를 만들지 못한다."""
    ```
  - 🥇 관측은 사진·업로드 텍스트에서 온다 — **사용자가 넣을 수 있는 자리**다.
    그리고 성숙도는 **차단 권한**이라 승격 주입이 곧 권한 상승이다

#### GREEN

- [x] **5.10** `src/domain/value_objects/manual_eval.py` — 빈 선언 결함을 닫는다
  - ```python
    def judge(manual, item_results, *, photo_valid: bool) -> CheckStatus:
        if not photo_valid:
            return CheckStatus.INVALID
        if not manual.required_item_ids():
            return CheckStatus.INVALID     # ← 판정할 기준이 없다. PASS 가 아니다
        ...
    ```
  - 🔒 **값을 더하지 않는다.** `CheckStatus` 에 `UNKNOWN` 을 더하면 `Literal` 계약 2곳
    (`ManualCheckEvalResult:18` · `manual_check_evaluated.py:22`)과 문자열 30곳이 함께 움직인다
  - ⚠️ **소비자가 `INVALID` 를 어떻게 다루는지 먼저 봐라** — 5.1 의 세 번째 단언이 회귀를 잡는다

- [x] **5.11** `src/domain/entities/grounding.py`
  - ```python
    class GroundingKind(StrEnum):
        OBSERVED = "observed"     # 이 매장 실측 분포        → M1
        DEFAULT = "default"       # 업종 기본값 (우리 것)     → M1
        CONFIRMED = "confirmed"   # 사람이 ✓                 → M2
        DOCUMENT = "document"     # 문서 span                → M3

    @dataclass(frozen=True)
    class Grounding:
        """판정의 근거 한 개. 종류마다 필수 필드가 다르고 성숙도가 다르다."""
        kind: GroundingKind
        # OBSERVED
        observed_lo: float | None = None
        observed_hi: float | None = None
        observed_n: int | None = None
        observed_window_days: int | None = None
        # DEFAULT
        default_source: str | None = None          # 'industry:cafe'
        # CONFIRMED
        confirmed_by: str | None = None
        confirmed_at: datetime | None = None
        # DOCUMENT
        doc_id: str | None = None
        page_idx: int | None = None
        excerpt_hash: str | None = None

        def __post_init__(self) -> None:
            """종류별 필수 필드를 강제한다 — 빈 근거가 성숙도를 올리지 못하게."""

        @property
        def maturity(self) -> Maturity: ...
    ```
- [x] **5.12** `src/domain/entities/judge_result.py`
  - ```python
    @dataclass(frozen=True)
    class JudgeResult:
        """판정 결과 — 근거가 1개 이상 없으면 만들어지지 않는다."""
        subject_ref: str
        status: Literal["PASS", "FAIL", "INVALID"] | None   # M0·M1 은 None (단정하지 않는다)
        signal: str | None            # M1 의 '평소와 다릅니다'
        confidence: float
        groundings: tuple[Grounding, ...]
        escalated: bool
        provisional: bool             # 근거가 DEFAULT 뿐이면 True → 화면이 '임시 기준' 이라 말한다
        rationale: str

        @property
        def maturity(self) -> Maturity:
            """근거들 중 가장 강한 것."""

        def __post_init__(self) -> None:
            if not self.groundings:
                raise InvalidValue("judgment must carry at least one grounding")
            if self.maturity <= Maturity.M1 and self.status is not None:
                raise InvalidValue("M0/M1 must not assert a verdict")
    ```
  - 🥇 **불변식을 생성자에 두면 우회 경로가 없다.** 검증 함수로 두면 부르는 것을 잊는다
  - 🥇 **두 번째 불변식이 Q4 를 코드로 고정한다** — 기준이 약하면 **단정할 수 없다.**
    문구 가이드라인으로 두면 다음 프롬프트 수정에서 조용히 사라진다
- [x] **5.13** `src/application/use_cases/judge_against_standard.py`
  - ```python
    def judge_against_standard(
        *, binding: WorkflowBinding, observation: Observation,
        model: ModelGatewayPort, autonomy_level: AutonomyLevel,
        groundings: GroundingRepositoryPort,
    ) -> JudgeResult:
        """근거에 비추어 판단한다. 근거는 binding.grounding_refs 안에서만 유효.
        M0 이면 판정하지 않고 관측만 기록한다 — 실패가 아니라 설계다."""
    ```
- [x] **5.14** `dossier_producer` 의 인용 검증기를 이 경로에 적용·확장
  ```bash
  cd "C:/Users/aquap/Desktop/내 가게 매니저" && grep -rn "citation\|인용" src/application/ src/infrastructure/agents/ --include=*.py | grep -i "verif\|valid\|check"
  ```
  - 🔒 **새로 쓰지 말고 쓰던 것을 쓴다** — 두 벌이 되면 한쪽만 고쳐지고 둘 다 맞아 보인다
  - ⚠️ 지금 것은 `DOCUMENT` 만 안다. `OBSERVED` 대조(실제 관측 행과 비교)를 **더한다**
- [x] **5.15** 마이그레이션 `0101_groundings.sql`
  - ```sql
    -- PLAN_61 Phase 5 (0101): 선언 항목 ↔ 근거 4종.
    CREATE TABLE work_item_groundings (
      tenant_id uuid NOT NULL REFERENCES tenants(id),
      grounding_id uuid NOT NULL,
      template_id uuid NOT NULL,
      template_version integer NOT NULL,
      item_id text NOT NULL,
      kind text NOT NULL CHECK (kind IN ('observed','default','confirmed','document')),
      observed_lo numeric NULL, observed_hi numeric NULL,
      observed_n integer NULL CHECK (observed_n IS NULL OR observed_n > 0),
      observed_window_days integer NULL,
      default_source text NULL,
      confirmed_by text NULL, confirmed_at timestamptz NULL,
      doc_id text NULL,
      page_idx integer NULL CHECK (page_idx IS NULL OR page_idx >= 0),
      excerpt_hash text NULL CHECK (excerpt_hash IS NULL OR excerpt_hash ~ '^[0-9a-f]{64}$'),
      created_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (tenant_id, grounding_id),
      FOREIGN KEY (tenant_id, template_id, template_version, item_id)
        REFERENCES operation_template_items(tenant_id, template_id, template_version, item_id),
      -- 🔒 종류별 필수 필드. 빈 근거가 성숙도를 올리지 못하게 DB 에서도 막는다.
      CHECK (kind <> 'observed' OR (observed_lo IS NOT NULL AND observed_hi IS NOT NULL
             AND observed_n IS NOT NULL AND observed_window_days IS NOT NULL)),
      CHECK (kind <> 'default'  OR default_source IS NOT NULL),
      CHECK (kind <> 'confirmed' OR (confirmed_by IS NOT NULL AND confirmed_at IS NOT NULL)),
      CHECK (kind <> 'document' OR (doc_id IS NOT NULL AND page_idx IS NOT NULL
             AND excerpt_hash IS NOT NULL))
    );
    CREATE INDEX work_item_groundings_item_idx
      ON work_item_groundings (tenant_id, template_id, template_version, item_id, kind);
    ALTER TABLE work_item_groundings ENABLE ROW LEVEL SECURITY;
    ALTER TABLE work_item_groundings FORCE ROW LEVEL SECURITY;
    CREATE POLICY tenant_isolation ON work_item_groundings FOR ALL TO app
      USING (tenant_id = app.current_tenant_id())
      WITH CHECK (tenant_id = app.current_tenant_id());
    GRANT SELECT, INSERT ON work_item_groundings TO app;
    ```
  - 🔒 **`confirmed` 행은 `app` 이 INSERT 한다** — 사람의 확인이 제품 표면에서 오기 때문이다.
    `UPDATE`·`DELETE` 는 주지 않는다: 확인을 **취소**하려면 새 행이 아니라 **철회 행**이 필요하고,
    그 설계는 Phase 6 이 소유한다

#### 🔴 Exit — 쓰는 쪽이 있는가 (5.16)

- [x] **5.16** `work_item_groundings` 에 행을 **만드는 production 코드**를 센다
  ```bash
  cd "C:/Users/aquap/Desktop/내 가게 매니저" && grep -rn "work_item_groundings" src/ --include=*.py | grep -i "insert"
  ```
  - 🔴 **0건이면 Phase 6 을 하기 전까지 이 평면은 비어 있다.** 읽는 쪽만 만들고 쓰는 쪽을 안 만드는 것이
    이 레포의 반복 실수다 — 그때마다 화면은 *"아직 없습니다"* 를 그리고, 그것이 **정상 저하처럼 보인다**
  - 이 Phase 를 닫을 때 **0건이어도 된다.** 단 `§10 Notes` 에 *"쓰는 쪽은 Phase 6"* 을 적고 넘어간다

#### 실행
```bash
cd "C:/Users/aquap/Desktop/내 가게 매니저" && uv run pytest test/unit/agents test/unit/domain test/security -k "judge or grounding or maturity or empty_manual" > /tmp/p5.txt 2>&1; echo "EXIT=$?"; tail -30 /tmp/p5.txt
```
🥇 **그리고 실 DeepSeek 로 한 번:**
```bash
cd "C:/Users/aquap/Desktop/내 가게 매니저" && uv run --env-file .env pytest test/e2e -k "judge" -m "not awaiting_impl" > /tmp/p5live.txt 2>&1; echo "EXIT=$?"; tail -30 /tmp/p5live.txt
```

#### Quality Gate
- [x] 🥇 **실 DeepSeek 로 확인** — 근거 준수 · **지어낸 근거 0건** · **M1 이 단정하지 않는다**
- [x] 5.3·5.4·5.6 을 뮤테이션으로 확인 (검증기를 죽이면 빨개진다)
- [x] 5.1 이 **고치기 전에 실제로 `PASS` 를 봤다** (`§10 Notes` 에 기록)
- [x] `pytest -m security` 통과 — 특히 5.9 의 **성숙도 승격 주입**
- [x] 5.16 Exit 을 세고 결과를 `§10` 에 남겼다
- [x] ⚠️ **`max_tokens` 를 확인하라**(`[[max-tokens-is-not-answer-length]]`) — 근거가 붙으면 응답이 길어진다.
  분류용 상한이 판정 응답을 자르면 결과는 오류가 아니라 **빈 문자열**이라 조용하다

---

### Phase 6 — 기준 부트스트랩 (기준이 0인 곳에서 켜지게)

**Goal**: 기준이 하나도 없는 테넌트가 **첫날 켜지고**, 쓰면서 기준이 자란다.
**Status**: Pending · **선행 Phase 5** · 추정 12~18h

🔴 **이 Phase 가 Q4 를 실현한다.** Phase 5 가 근거 평면을 **읽는 쪽**을 만들었다면 여기는 **쓰는 쪽**이다.
이것 없이 Phase 5 만 끝내면 평면이 비어 있고, 화면은 *"아직 없습니다"* 를 그리는데
그것이 **정상 저하처럼 보인다**(`[[readers-without-a-writer]]` · `[[graceful-degradation-hides-a-500]]`).

🥇 **확인 카드는 저작 화면과 다른 물건이다.** 저작은 *"매뉴얼 전체를 편집"*(D-1 기획 대기)이고
확인 카드는 *"이 한 문장 맞나요?"* ✓/✗ 다. 후자는 정보구조 결정이 얕아 **기획을 안 기다린다.**

#### RED

- [x] **6.1** 업종 기본값 카탈로그가 존재하고 **출처를 말한다**
  - 파일: `test/unit/domain/test_industry_defaults.py`
  - ```python
    def test_catalog_has_a_baseline_for_each_supported_industry():
        """지원 업종마다 최소 기준 묶음이 있다."""
    def test_every_default_names_its_source():
        """DEFAULT 근거의 default_source 가 'industry:<slug>' 형식이다."""
    def test_catalog_is_data_not_code():
        """카탈로그가 파이썬 리터럴이 아니라 데이터 파일이다 — 도메인 지식이 코드에 박히지 않는다."""
    ```
  - ⚠️ **카탈로그의 내용(몇 도, 몇 시간)은 이 계획이 정하지 않는다.** 구조만 만들고
    값은 **`§3.2 D-3`** 으로 등재한다 — 위생·안전 수치는 근거가 필요하다
- [x] **6.2** 🔴 **신규 테넌트가 M1 로 시작한다**
  - 파일: `test/e2e/test_cold_start_tenant.py`
  - ```python
    def test_brand_new_tenant_gets_provisional_standards():
        """매장 하나 만들고 아무것도 안 넣었는데 선언이 있고 maturity=M1 이다."""
    def test_first_run_produces_a_signal_not_a_verdict():
        """첫 실행이 '평소와 다릅니다' 까지만 말한다 (M1)."""
    def test_no_blocking_on_day_one():
        """🔒 Q5 — 첫날은 아무것도 못 막는다."""
    ```
  - 🥇 **이것이 S8 이다.** 이 테스트가 초록이면 *"기준 없는 고객도 제품을 켤 수 있다"* 가 증명된다
- [x] **6.3** 관측이 쌓이면 `OBSERVED` 근거가 생긴다
  - 파일: `test/integration/test_observation_to_grounding.py`
  - ```python
    def test_enough_samples_produce_an_observed_grounding():
        """n >= 임계면 (lo, hi, n, window) 근거 행이 생긴다."""
    def test_too_few_samples_do_not():
        """표본이 적으면 만들지 않는다 — 3건으로 만든 '평소' 는 평소가 아니다."""
    def test_observed_grounding_is_recomputed_not_appended_forever():
        """분포는 갱신된다. 무한히 쌓이면 어느 것이 지금 값인지 모른다."""
    def test_outliers_do_not_silently_widen_the_range():
        """한 번의 이상치가 '평소' 를 넓혀 다음 이상치를 정상으로 만들면 안 된다."""
    ```
  - 🥇 **마지막 단언이 중요하다.** 이상치가 분포를 넓히면 시스템이 **스스로 눈이 멀어 간다**
- [x] **6.4** 확인 카드가 **한 번에 하나**를 묻는다
  - 파일: ~~`test/unit/agents/`~~ → **`test/unit/domain/test_confirmation_cards.py`**
    (`confirmation_cards` 는 `src/domain/services/` 의 순수 도메인 서비스다 — agents 하위가 아니다)
  - ```python
    def test_card_shows_the_observation_first():
        """빈 폼이 아니라 '지난 30일 2~4℃였어요' 를 먼저 보여준다."""
    def test_only_one_card_is_pending_at_a_time():
        """🔒 한 번에 하나. 다섯 개를 한꺼번에 내면 그것이 곧 빈 폼이다."""
    def test_cards_are_ordered_by_what_matters():
        """차단 후보 · 자주 걸리는 항목이 먼저 온다."""
    def test_declining_a_card_does_not_re_ask_immediately():
        """✗ 를 누르면 한동안 다시 묻지 않는다 — 거절이 벌이 되면 안 된다."""
    ```
  - 🔴 **`decline` 을 `standard_confirmations` 에 더하면 읽는 쪽을 함께 좁혀야 한다.**
    `PostgresGroundingRepository._SQL_LATEST_EVENT` 가 *"가장 최근 사건"* 만 보므로,
    거절이 그냥 최신이 되면 **확인해 둔 기준이 조용히 강등된다** — 거절은 철회가 아니다.
    ⇒ `event IN ('confirm','withdraw')` 로 좁히고 그 사실을 테스트로 고정한다
- [x] **6.5** 🔴 **확인이 M1 → M2 로 올리고, 그때부터 차단이 성립한다**
  - 파일: `test/integration/test_criteria_maturity.py`
  - ```python
    def test_confirmation_promotes_and_unlocks_blocking():
        """✓ 하나가 CONFIRMED 근거를 만들고, 그 항목의 BLOCK 이 더는 강등되지 않는다."""
    def test_withdrawal_demotes_back():
        """철회하면 M2 아래로 내려가고 차단도 함께 닫힌다."""
    def test_withdrawal_is_a_new_row_not_a_delete():
        """🔒 확인 이력은 지우지 않는다 — 언제 켜졌다 언제 꺼졌는지가 분쟁 자료다."""
    ```
  - 🥇 **이것이 S9 다.** 그리고 **철회가 없으면 확인은 되돌릴 수 없는 결정**이 된다 —
    점주가 잘못 누른 ✓ 하나가 영업을 막는다
- [x] **6.6** 🔒 **임시 기준이 화면에서 임시라고 말한다**
  - 파일: `e2e/tests/provisional-standard.spec.ts`
  - ```ts
    test('업종 기본값에서 온 기준은 임시라고 표시된다', ...)
    test('사람이 확인한 기준에는 그 표시가 없다', ...)
    ```
  - 🥇 **두 번째가 없으면 표시가 장식이 된다** — 모든 항목에 붙으면 아무도 안 읽는다
- [x] **6.7** 🔒 **성숙도 승격은 권한이다**
  - 파일: `test/security/test_maturity_promotion_authority.py`
  - ```python
    @pytest.mark.security
    def test_only_authorized_role_can_confirm():
        """직원이 ✓ 로 차단 기준을 만들 수 없다."""
    @pytest.mark.security
    def test_cannot_confirm_across_tenants(): ...
    @pytest.mark.security
    def test_agent_cannot_confirm_on_its_own():
        """🔒 Q3 — 권한은 사람이다. agent 는 제안만."""
    ```

#### GREEN

- [x] **6.8** 카탈로그 — 🔴 **배치가 계획서와 다르다**(아래 §10 정정)
  - 값객체 `src/domain/value_objects/industry_default.py`
  - 포트 `IndustryDefaultsPort` (`ports/work_plan.py`)
  - 어댑터 `src/infrastructure/catalog/industry_defaults.py` + 데이터 `src/infrastructure/data/industry_defaults/cafe.json`
  - 🔒 카탈로그는 **데이터**다. `src/infrastructure/data/industry_defaults/<slug>.json` 에 두고
    도메인은 그것을 읽는 포트만 안다 — 도메인에 값이 박히면 업종을 늘릴 때 코드를 고친다
- [x] **6.9** `src/application/use_cases/bootstrap_standards.py` + writer 어댑터 + 프로비저너 배선
  - ```python
    def bootstrap_standards(
        *, tenant_id: str, store_id: str, industry: str,
        catalog: IndustryDefaultsPort, writer: WorkPlanWriterPort,
    ) -> tuple[str, ...]:
        """신규 매장에 업종 기본값을 provisional=True 로 심는다. 반환 = 심은 item_id."""
    ```
  - 🔴 **`repo` 가 아니라 새 포트 `WorkPlanWriterPort` 다.** `WorkPlanRepositoryPort` 는
    읽기 포트이고(`find`·`find_pinned`), 거기에 쓰기를 얹으면 읽기만 필요한 소비자가
    쓰기 권한을 함께 얻는다 — 그 권한은 아무도 안 쓰는 동안 조용히 넓은 채로 남는다
  - ⚠️ **`AutomationProvisioner` 옆에 붙인다** — PLAN_60 이 만든 그 자리가 *"활성 매장마다 기본을
    수렴시키는"* 곳이다. 새 진입점을 만들면 둘 중 하나만 도는 날이 온다
- [x] **6.10** `src/application/use_cases/derive_observed_grounding.py`
  - 정기 Job. ⚠️ **`[[zero-firings-looks-like-idle]]`** — 0건 보고와 *"입력이 없다"* 가
    같은 로그가 되지 않게, **표본 수를 함께 로그한다**
- [x] **6.11** `src/application/use_cases/confirm_standard.py` + 철회 + **읽는 어댑터**
- [x] **6.12** 마이그레이션 `0103_standard_confirmations.sql` — 확인·철회 이력(append-only)
  - ⚠️ **번호가 밀렸다**: `0102` 는 6.3 이 `observed_metric` 으로 썼다
- [x] **6.13** 확인 카드 표면 — ~~`web/app/(app)/standards/confirm/`~~ → **`web/app/standards/`**
  (이 레포에 route group `(app)` 이 없다. 셸은 `AppShell active="ops"` 가 준다)
  - 🔒 **저작 화면이 아니다.** 카드 하나 + ✓/✗ + *"나중에"*. D-1 을 기다리지 않는다
  - 🔴 **카드만으로는 6.6 을 쓸 자리가 없다** — 확인된 항목은 카드가 되지 않으므로
    *"확인한 기준에는 표시가 없다"* 를 볼 화면이 없고, 철회 버튼도 갈 곳이 없다.
    ⇒ `GET /v1/standards` 가 **카드 + 목록**을 한 번에 준다(§10)

#### 실행
```bash
cd "C:/Users/aquap/Desktop/내 가게 매니저" && uv run pytest test/unit/domain test/unit/agents test/integration test/security test/e2e/test_cold_start_tenant.py -k "industry or grounding or maturity or confirm or cold_start" > /tmp/p6.txt 2>&1; echo "EXIT=$?"; tail -30 /tmp/p6.txt
```
```bash
cd "C:/Users/aquap/Desktop/내 가게 매니저" && pnpm typecheck && pnpm --dir web test:unit && pnpm run e2e:test
```

#### Quality Gate
- [x] 🔴 **S8 이 초록이다** — `test/e2e/test_cold_start_tenant.py` **6 passed**
- [x] 🔴 **5.16 Exit 을 다시 센다** — **0건 → 3건**(`default`·`observed`·`confirmed`). `document` 는 여전히 0 이고 Phase 8 이 소유한다(§10)
- [x] 6.5 의 철회 경로가 돈다 — 백엔드(`withdraw_standard`)와 **화면의 `되돌리기` 버튼**까지
- [x] `pytest -m security` — **611 passed**
- [x] 새 표면을 `e2e/tests/readable-surfaces.spec.ts` 목록에 **한 줄 더했다**
  - ⚠️ 그 목록은 **시드 없이** 열어 *"등록된 매장이 없습니다"* 껍데기를 잰다. 카드·배지 대비는
    갈래를 심는 `provisional-standard.spec.ts` 가 자기 자리에서 잰다([[existence-check-is-not-correctness]])

---

### Phase 7 — 배포 엔진 (P4)

**Goal**: 선언이 대상 매장에 내려가고, 개정이 재승인으로 올라온다.
**Status**: ✅ **Complete (2026-08-31)** · **선행 Phase 5** · 추정 8~12h

#### RED

- [x] **7.1** 버전 증가 + 대상 선정 + 발효 예약이 한 벌로 돈다
  - 파일: `test/integration/test_declaration_distribution.py` (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
  - ```python
    def test_distribution_bumps_version_and_pins_targets(): ...
    def test_effective_from_in_the_future_does_not_apply_yet(): ...
    ```
- [x] **7.2** 진행 중 세션이 `in_flight_policy` 대로 처리된다
  - ```python
    def test_in_flight_sessions_keep_the_old_version_when_policy_is_keep(): ...
    def test_in_flight_sessions_switch_when_policy_is_switch(): ...
    ```
  - 🥇 **둘 다 옳은 답이 있는 상황이다** — 위생 점검은 유지가 맞고 법령 변경은 전환이 맞다. 선언이 정한다
- [x] **7.3** 🔴 **문서 개정 시 영향받는 선언 항목이 지목된다**
  - ```python
    def test_document_revision_flags_items():
        """excerpt_hash 가 달라진 span 을 참조하는 항목이 재승인 대기로 올라온다."""
    def test_unaffected_items_are_not_flagged():
        """같은 문서의 다른 페이지만 바뀌면 그 항목은 건드리지 않는다."""
    ```
  - 🥇 두 번째 단언이 없으면 **문서를 고칠 때마다 전 항목이 재승인 대기**가 되고, 그러면 아무도 안 본다
- [x] **7.4** 배포는 admin 권한 — 비-admin 거부
  - ```python
    @pytest.mark.security
    def test_non_admin_cannot_distribute():
        """distribute_manual 의 authorize_tool_for_role(actor.role, 'commit') 규율을 승계."""
    @pytest.mark.security
    def test_cannot_distribute_into_another_tenant(): ...
    ```
- [x] **7.5** 도달 확인이 남는다
  - ```python
    def test_distribution_records_reach_per_store():
        """분쟁 시 '언제 누구에게 닿았나' 를 답할 행이 생긴다."""
    ```

#### GREEN

- [x] **7.6** `src/application/use_cases/distribute_declaration.py` — `distribute_manual` 승격·확장 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
  - ```python
    @dataclass(frozen=True)
    class DistributionResult:
        new_version: int
        targets: tuple[str, ...]
        effective_from: datetime
        in_flight_policy: Literal["keep", "switch"]

    def distribute_declaration(
        *, actor: Any, plan: WorkPlan, target_store_ids: Sequence[str],
        effective_from: datetime, in_flight_policy: Literal["keep", "switch"] = "keep",
        repo: WorkPlanRepositoryPort, clock: ClockPort,
    ) -> DistributionResult:
        """본사 선언을 대상 매장에 내린다. RBAC commit 게이트 + append-only 버전 증가."""
    ```
  - 🔒 **`REVOKE UPDATE` 를 존중한다** — 새 행을 넣지, 기존 행을 고치지 않는다
  - ⚠️ **`distribute_manual.py` 를 지우지 말고 남긴다** — 그것을 부르는 테스트가 있고,
    지우면 그 테스트가 사라져 **삭제가 초록으로 보인다**

  > **2026-10-07 PLAN_70 개정.** 위 '`distribute_manual.py` 를 지우지 말고 남긴다' 결정을 철회한다. `distribute_declaration.py`, `distribute_manual.py`, `draft_declaration_from_document.py`와 도메인 서비스 `declaration_draft.py`는 `src/` 안에 호출처가 없어 함께 삭제했다. 본사 선언의 발행과 재승인은 `work_plan_authoring.py`가 `capture_session_impacts`, `replace_reviewed_sessions`로 수행하고, 수령 확인은 `declaration_inbox.py`가 한다. '지우면 부르는 시험이 사라져 삭제가 초록으로 보인다'는 우려는 `test_declared_surface_has_a_runtime_path.py`, `test_work_plan_supersedes_manual.py`, `test_distribution_engine_gaps.py`의 등재 항목을 같은 커밋에서 함께 지워 대신한다. 따라서 이 7.6 항목의 [x] 표시는 삭제된 코드에 대한 기록이다.
- [x] **7.7** 마이그레이션 ~~`0103`~~ → **`0105_declaration_distribution.sql`**
  - ⚠️ **번호가 두 번 밀렸다**: `0103` 은 6.12(`standard_confirmations`), `0104` 는
    6.4(`standard_declines`) 가 썼다. 아래 SQL 스케치의 파일명만 바꾼다
  - ```sql
    -- PLAN_61 Phase 7 (0103): 배포 대상·발효·도달.
    CREATE TABLE declaration_distributions (
      tenant_id uuid NOT NULL REFERENCES tenants(id),
      distribution_id uuid NOT NULL,
      template_id uuid NOT NULL,
      template_version integer NOT NULL,
      effective_from timestamptz NOT NULL,
      in_flight_policy text NOT NULL CHECK (in_flight_policy IN ('keep','switch')),
      distributed_by text NOT NULL CHECK (btrim(distributed_by) <> ''),
      distributed_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (tenant_id, distribution_id),
      FOREIGN KEY (tenant_id, template_id, template_version)
        REFERENCES operation_templates(tenant_id, template_id, version)
    );
    CREATE TABLE declaration_distribution_targets (
      tenant_id uuid NOT NULL,
      distribution_id uuid NOT NULL,
      store_id uuid NOT NULL,
      reached_at timestamptz NULL,          -- 도달 확인 (분쟁 시 증거)
      PRIMARY KEY (tenant_id, distribution_id, store_id),
      FOREIGN KEY (tenant_id, distribution_id)
        REFERENCES declaration_distributions(tenant_id, distribution_id),
      FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
    );
    -- 재승인 대기 — 문서 개정이 만든다.
    CREATE TABLE standard_revision_reviews (
      tenant_id uuid NOT NULL REFERENCES tenants(id),
      review_id uuid NOT NULL,
      template_id uuid NOT NULL,
      template_version integer NOT NULL,
      item_id text NOT NULL,
      doc_id text NOT NULL,
      old_excerpt_hash text NOT NULL CHECK (old_excerpt_hash ~ '^[0-9a-f]{64}$'),
      new_excerpt_hash text NOT NULL CHECK (new_excerpt_hash ~ '^[0-9a-f]{64}$'),
      state text NOT NULL DEFAULT 'pending' CHECK (state IN ('pending','accepted','rejected')),
      created_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (tenant_id, review_id)
    );
    -- RLS 3종 (위 패턴과 동일).
    ```

#### REFACTOR
- [x] **7.8** ⚠️ 버전 로직 **이 계획 범위 안의 것만** 흡수. `model_versions` 는 건드리지 않는다
  - 🔴 `model_versions` 의 `executable_digest` 핀은 로컬 데모·리허설이 의존한다.
    건드리면 증상이 **"집행 연결이 열리지 않았습니다"** 로 나와 원인을 안 닮는다

#### 실행
```bash
cd "C:/Users/aquap/Desktop/내 가게 매니저" && uv run pytest test/integration test/security -k "distribut or standard_revision" > /tmp/p6.txt 2>&1; echo "EXIT=$?"; tail -30 /tmp/p6.txt
```

#### Quality Gate
- [x] 도달 확인이 남는다 · cross-tenant 배포 불가
- [x] 7.3 의 **두 단언 모두** 통과 (지목 + 지목 안 함)
- [x] `REVOKE UPDATE` 가 유지된다 (뮤테이션: UPDATE 를 시도하면 실패하는가)

---

### Phase 8 — 저작·추출·승급 표면

**Goal**: 고객이 스스로 기준을 넣고, 판정 정확도를 보고 자율도를 조절한다.
**Status**: 🟡 **부분 완료 (2026-08-31)** — `8.2`·`8.3`·`8.4`·`8.6` 완료 · `8.1`·`8.5`(저작 화면)는 **D-1 기획 대기** · **선행 D-1(기획) · Phase 7** · 추정 12~20h

🔴 **이 Phase 는 사람 결정을 기다린다.** 저작 화면의 정보구조는 기획 몫이고,
그 결정 없이 만들면 `test_operation_authoring_surface_gap.py` 가 등재한 이유를 어긴다.

⚠️ **7.3(승급 표면)은 D-1 과 독립이다** — 먼저 할 수 있다.

#### RED

- [ ] **8.1** 저작 화면이 `POST /v1/operations/templates` 를 부른다
  - 🔴 **이 순간 `test/harness/test_operation_authoring_surface_gap.py` 가 빨개진다.**
    등재를 지우고 그 자리에 *"화면이 존재하고 이 엔드포인트를 부른다"* 단언을 넣는 것이 **이 작업의 일부**다
  - 🔒 **공백 등재를 지우기 전에 대체 단언을 먼저 넣는다** — 순서가 반대면 그 사이에 센서가 없다
- [x] **8.2** agent 가 문서에서 선언 **초안**을 만들고, 못 뽑은 것을 **못 뽑았다고 표시**한다
  - 파일: `test/unit/agents/test_declaration_drafting.py` (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
  - ```python
    def test_draft_extracts_items_with_spans():
        """초안 항목이 StandardSpan 을 달고 나온다."""
    def test_unextractable_fields_are_marked_not_guessed():
        """기한을 못 찾으면 None + 사유. 그럴듯한 값을 지어내지 않는다."""
    ```
  - 🥇 두 번째가 핵심이다. **지어낸 기한은 틀린 기한보다 나쁘다** — 사람이 검토를 건너뛰게 만든다
- [x] **8.3** 승급 검토함이 **실 API** 를 부른다 — fixture 상수가 아니다
  - 파일: `web/app/api/promotions/route.test.ts` · `e2e/tests/promotions.spec.ts`
  - 🔴 현재 `web/app/api/dashboard/route.ts:68`(PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) 의 `pending_promotion_count` 는 **E2E fixture 안의 상수**다.
    화면이 그것을 읽으면 언제나 `1` 이고, 그 `1` 은 **아무것도 뜻하지 않는다**

#### GREEN

- [x] **8.4** `web/app/api/promotions/` BFF + 승급 검토 화면
  - 백엔드 실재: `POST /promotions` · `GET /promotions` · `POST /{id}/decision` · `POST /{id}/canary`
    (`src/infrastructure/api/eval_promotion.py`)
  - ⚠️ **메서드·파라미터 위치를 `GET /openapi.json` 으로 확인하고 쓴다** — 짐작하면 405/422 가 나오고
    그것을 배선 결함으로 오독하기 쉽다
- [ ] **8.5** 저작 화면 (**D-1 확정 후**) — ⛔ **차단 중.** 정보구조는 기획(황동건)의
  것이라 코딩 에이전트가 대신 정하지 않는다. `test_operation_authoring_surface_gap.py`
  가 그 공백을 계속 등재한다(지우지 않았다).
- [x] **8.6** `src/application/use_cases/draft_declaration_from_document.py` (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)

  > **2026-10-07 PLAN_70 개정.** 8.6의 `draft_declaration_from_document.py`와 `declaration_draft.py`는 8.5 저작 화면이 이 use case 를 끝내 부르지 않아 삭제했다. 본사 저작은 `work_plan_authoring.py` 경로로 구현됐다. 문서에서 신고 초안을 추출하는 기능이 필요하면 git 이력에서 복원하거나 새로 설계한다.

#### 실행
```bash
cd "C:/Users/aquap/Desktop/내 가게 매니저" && pnpm typecheck && pnpm --dir web test:unit && node --test web/lib/e2e-mock.test.mjs
```
🔴 **공용 UI 를 바꿨으면 스위트가 셋 다 낡는다:**
```bash
cd "C:/Users/aquap/Desktop/내 가게 매니저" && pnpm run e2e:test
```
```bash
cd "C:/Users/aquap/Desktop/내 가게 매니저" && pnpm run e2e:live
```
```bash
cd "C:/Users/aquap/Desktop/내 가게 매니저" && pnpm run e2e:demo
```
⚠️ `e2e:live`·`e2e:demo`·`e2e:qa` 는 **CI 에 없다** — 손으로 부르지 않으면 영원히 조용하다.
선행 조건은 `AGENTS.md §E`·`§B` 에 있다.

#### Quality Gate
- [ ] 공백 등재 센서 **교체 완료** (지우기 전에 대체 단언이 초록) — ⛔ 8.1/8.5 와 함께 대기
- [x] 웹 유닛 + `node --test` `.mjs` (vitest 가 안 집는다 — 따로 부른다)
- [x] `pnpm run e2e:test`(240 + 알려진 ECONNRESET 1 — 단독 재실행 green) · `e2e:demo`(**255 / 0**) · `e2e:live`(**61 / 0**, `Traceback`·500 둘 다 0)
- [x] 새 표면을 만들었으면 `e2e/tests/readable-surfaces.spec.ts` 목록에 **한 줄 더한다**

---

### Phase 9 — `/tick` 이 이 엔진을 부른다 (제품 경로 전환)

**Goal**: 점주의 매장에서 **실제로** 이 엔진이 돈다.
**Status**: ✅ **Complete (2026-09-01)** · **선행 Phase 4·5·6** · 추정 10~16h

> #### 🔴 왜 이 Phase 가 뒤늦게 생겼나
>
> 처음 계획에는 **없었다.** Phase 3 이 엔진을 세우고 미도달 센서가 *"우발적 dead code"* 로
> 잡았을 때, 나는 공백 등재에 *"Phase 4 (/tick 배선)"* 라고 적었다 — **지어낸 라벨이었다.**
> Phase 4 의 작업 목록(4.1~4.6)은 `WorkflowBinding`·resolver·마이그레이션뿐이고 composition
> 배선이 없다. 사용자가 *"실제 agent 가 동작하는건 어떻게 확인하고 있니?"* 라고 물어서
> 드러났다.
>
> 🔒 **엔진을 만드는 것과 제품이 그것을 부르는 것은 다른 일이다.** 계획서가 후자를 아무
> Phase 에도 안 맡기면 *"다 끝났는데 아무도 안 부른다"* 로 끝난다([[readers-without-a-writer]]).
>
> 🥇 **중간 증거는 이미 있다.** `test/e2e/test_work_engine_live.py` 가 실 DeepSeek(게이트웨이
> 경유)·실 Postgres 체크포인터로 노드 아홉을 관통시킨다(측정 2026-08-31: `deepseek-v4-flash`
> · in 113 / out 59 tokens · 1141ms · `usage_provenance=measured`). 그것이 말하는 것은
> *"엔진이 돈다"* 까지고, 이 Phase 가 말하는 것은 *"제품이 그것을 부른다"* 다.

> #### ⚠️ 순서에 대해
>
> 번호는 9지만 **선행은 4·5·6 이다** — Phase 7(배포)·8(저작)과 **독립**이다. 4·5·6 이
> 끝나면 7 보다 먼저 당겨도 된다. 실 판정자(5)와 실 기준(6) 없이 전환하면 스텁 판정이
> 제품 경로에 서므로 그 셋만은 앞서야 한다.

#### RED

- [x] **9.1** 🔒 배선 **전에** 스텁으로 도는 것을 막는다
  - 파일: `test/security/test_work_engine_cutover_guard.py`
  - ```python
    @pytest.mark.security
    def test_cutover_refuses_a_judge_that_never_calls_the_model():
        """판정자 매핑이 비면 구동을 거부한다 — 조용히 PASS 를 내지 않는다."""
    def test_cutover_refuses_an_unregistered_action_tool():
        """`ActionBinding.tool_name` 이 도구 등록부에 없으면 조립이 죽는다."""
    ```
  - 🔴 두 번째가 핵심이다. 등록되지 않은 도구는 정책이 **언제나 DENY** 하고 엔진은
    *"집행이 없었다"* 로 조용히 지나간다 — Phase 3 에서 기본값을 지운 이유와 같다
    ([[hard-fail-default-needs-a-supplier]])
- [x] **9.2** `WorkflowBinding` 이 있는 run 만 이 엔진으로 간다
  - 파일: `test/integration/test_tick_selects_the_work_engine.py`
  - ```python
    def test_a_bound_run_drives_the_work_engine(): ...
    def test_an_unbound_capability_run_still_drives_the_donor_graph():
        """🥇 기존 exe01·mon03 이 그대로 돈다 — 전환이 회귀가 되면 안 된다."""
    ```
- [x] **9.3** 🔴 **실 run 하나가 관통한다** (라이브)
  - 파일: `test/e2e/test_work_engine_tick_live.py` (`@pytest.mark.live`)
  - 시드된 선언 → `/tick` → `graph_runs` 상태 전이 → 판정 행. 🔒 화면이 아니라 **컬럼으로**
    판정한다([[graceful-degradation-hides-a-500]])

#### GREEN

- [x] **9.4** `build_work_engine` 의 production 공급자 다섯
  - `sensors` — 선언 관측(Phase 5·6 의 근거 평면을 읽는다)
  - `compute_tools` — 결정론 계산. 🔒 **모델이 못 닿는다**
  - `judges` — Phase 5 의 실 판정자. 🔴 **사진을 보는 판정은 다른 게이트웨이를 받는다** —
    제품 텍스트 게이트웨이는 text·review 둘 다 DeepSeek 이고 **이미지를 못 받는다**
    (실측: HTTP 400 `This model does not support image`). 사진 항목은
    **`build_vision_gateway()`**(2026-08-31 신설, `deepseek-v4-flash-vision-exp`)를 받아야 한다. (PLAN_70 Phase 3에서 제거, 필요하면 git 이력에서 복원)
    ⚠️ 그만으로는 부족하고 **이름 셋이 정렬돼야** 한다 — `RuntimeIdentity.model_name`
    · 게이트웨이 슬롯 · `DEEPSEEK_ALLOWED_MODELS`. 어긋나면 모두 `BLOCK` 이고 그것은
    *"사진 항목이 전부 사람 검토로 간다"* 로만 보인다(원인과 안 닮았다).
    `test/unit/model/test_vision_gateway_build.py` 가 그 정렬을 센서로 고정한다
  - 🔒 `build_vision_gateway()` 는 키가 없으면 **`None`** 을 준다 — 그때 사진 항목을
    사람 검토로 보내는 것이 옵은 저하다. 가짜 게이트웨이를 끼우면 화면에는 판정이
    뜨는데 아무도 사진을 안 본 상태가 된다 (PLAN_70 Phase 3에서 제거, 필요하면 git 이력에서 복원)
- [x] **9.4a** 🔴 **`VisionDriver` 가 사진을 실어야 한다** (비전 게이트웨이만으로는 안 된다) (PLAN_70 Phase 3에서 제거, 필요하면 git 이력에서 복원)
  - 실측 2026-08-31: 드라이버가 보내는 payload 는 `{prompt: "vision:checklist:v1",
    photo_ref, checklist}` 이고, `_to_vision_messages` 는 `image_data` 를 읽는다 ⇒ 모델이
    받는 것은 **프롬프트 버전 문자열 한 줄**이다. 이미지도 **체크리스트도** 안 실린다
  - 🥇 재료는 이미 있다 — **`StoragePort.get(key) -> bytes`**(2026-08-18 신설, 같은 종류의
    공백을 닫으려고 만든 것이다). `photo_ref` → bytes → base64 → `image_data`
  - ⚠️ 함께 실어야 하는 것: **체크리스트 문장**과 실제 질문. 지금은 둘 다 버려진다
  - 🔒 공백은 `test/harness/test_vision_driver_carries_no_image.py` 가 등재해 둔다 —
    고치면 **빨개진다**(그것이 진척의 기록이다). 지우고 조립 관통 라이브 테스트로 대체한다
  - 🔴 그 전까지 **기존 vision 테스트는 아무것도 증명하지 않는다** — fake provider 가
    payload 를 보지 않고 캤 JSON 을 돌려준다([[fakes-cannot-say-it-runs]])
  - `outbox` — 기존 `PostgresOutbox`
  - `action` — 🔴 **등록부에 있는 도구여야 한다.** 새 도구면 `TOOL_SPECS` 에 함께 등재
    (⚠️ [[sync-list-cannot-count-itself]] — 등록 자리가 하나가 아닐 수 있다. 먼저 센다)

> **2026-10-08 PLAN_70 개정.** 위 9.4, 9.4a 의 [x] 는 `build_vision_gateway` 와 `VisionDriver` 의 사진 전송 구현과 시험이 있다는 뜻이다. 운영 조립은 없다(`build_vision_gateway` 의 `src` 호출 0건, `VisionDriver` 생성 0건. 아래 사진 판정 절의 'VisionDriver production 조립 | 0건' 과 같은 사실이다). 9.4a 가 언급한 `test/harness/test_vision_driver_carries_no_image.py` 는 `test/unit/drivers/test_vision_driver_carries_the_image.py` 로 대체되었다. 사용자 결정 D-23(2026-10-08): 점검 사진은 점주가 직접 판정하고, AI 사진 판독 사슬(`build_vision_gateway`, `VisionDriver`, `evaluate_manual_check`, `rendered_result_store` 와 `rendered_results` 표)은 PLAN_70 Phase 3 D-23 에서 삭제했다. 9.4, 9.4a 의 사진 관련 항목 끝에 '(PLAN_70 Phase 3에서 제거, 필요하면 git 이력에서 복원)' 를 덧붙였다. 대체 시험이었던 `test_vision_driver_carries_the_image.py` 와 `test_vision_gateway_build.py` 도 함께 지웠다. 남은 것은 게이트웨이의 `vision_capable` 가드와 `test/security/test_vision_cannot_reach_a_text_model.py`(`VisionDriver` 를 통하던 두 시험만 지웠다)다.

- [x] **9.5** `build_agent_tick_driver` 가 binding 을 보고 그래프를 고른다
  - 🔒 **도너 경로를 지우지 않는다.** `exe01`·`mon03` 은 binding 이 없으므로 그대로 간다
  - 🔴 `AgentGraphDriver.stage_for` 에 `NEEDS_HUMAN` 을 잇는다 — Phase 3 이 그 값을 만들어
    뒀지만 **받아 가는 쪽이 없다.** 안 이으면 사람을 기다리는 run 이 영원히 조용하다
    ([[two-guards-cancel-each-other]])
- [x] **9.6** 미도달 등재에서 두 줄을 **지운다**
  - `test/harness/test_donor_reachability._AWAITING_ENGINE_CUTOVER`
  - 🥇 양방향 센서다 — 안 지우면 *"도달 가능한데 목록에 있다"* 로 빨개진다. **그것이 진척의 기록이다**

#### 실행
```bash
cd "C:/Users/aquap/Desktop/내 가게 매니저" && uv run pytest > /tmp/p9.txt 2>&1; echo "EXIT=$?"; tail -30 /tmp/p9.txt
```
```bash
cd "C:/Users/aquap/Desktop/내 가게 매니저" && STORE_OS_LIVE_TESTS=1 uv run --env-file .env pytest -m live test/e2e/test_work_engine_live.py test/e2e/test_work_engine_tick_live.py
```

#### Quality Gate
- [ ] 전체 `pytest` 통과 (composition 변경이므로 국소 실행으로 끝내지 않는다)
- [ ] 기존 `exe01`·`mon03` run 이 **그대로 돈다**
- [ ] 라이브 `/tick` run 하나가 `graph_runs` 컬럼으로 확인된다
- [ ] `_AWAITING_ENGINE_CUTOVER` 가 **비었다**

---

## 6. Risk Assessment

| # | 리스크 | 확률 | 영향 | 완화 |
|---|---|---|---|---|
| R-1 | 🔴 **Phase 0.2 가 깨진다** — 계약 변경이 진행 중 run 을 죽인다 | 중 | 높 | Phase 0 에서 먼저 잰다. 깨지면 binding 을 **별도 테이블**로 빼고 run 은 참조만 |
| R-2 | `store_id` nullable 이 **RLS 술어를 조용히 넓힌다** | 중 | **매우 높** | 1.3 을 `security` 마커로 · **뮤테이션 필수** · 침투 테스트 |
| R-3 | `content_sha256` 이 바뀌어 기존 행의 CHECK·UNIQUE 가 깨진다 | 중 | 높 | 1.5 에 해시 회귀 단언. 매장 행은 지금 규칙 그대로 |
| R-4 | `P2` 가 엔진에 안 맞는다 | 중 | 중 | 3.6 Exit 에서 판정하고 나눈다. 나누는 비용이 합치는 비용보다 싸다 |
| R-5 | **판정 확대가 환각을 함께 넓힌다** | 중 | 높 | 5.2·5.3·5.9 를 **같은 커밋에**. 없으면 봉인을 풀지 않는다 |
| R-6 | 4.6 이 `AutomationProvisioner` 를 조용히 죽인다 | 중 | 높 | `capability` 를 남긴다 · 4.3 하위호환 단언 |
| R-7 | D-1(기획)이 오래 걸려 Phase 8 이 멈춘다 | 높 | 중 | Phase 0~7 이 **D-1 과 독립**이도록 잘랐다. 8.3 도 독립 |
| R-8 | 🔴 **작업 트리를 다른 세션과 공유 중** | 높 | 중 | 부분 커밋(`git commit -F msg -- <경로>`) · **`git checkout`/`git restore` 절대 금지** |
| R-9 | 마이그레이션 후 `storeos_live`·`storeos_dev` 를 안 돌려 E2E 가 조용히 깨진다 | 높 | 중 | Phase 종료마다 두 DB 재migrate (아래) |
| R-10 | 🔴 **Phase 5 만 하고 6 을 미룬다** — 읽는 쪽만 있고 쓰는 쪽이 없다 | **높** | 높 | 5.16 Exit 이 INSERT 호출자를 **센다**. 5·6 을 한 묶음으로 계획한다 |
| R-11 | 🔴 **업종 기본값이 점주의 기준으로 굳는다** | 중 | **높** | `provisional` + 화면 표시(6.6)를 **같은 커밋에**. 표시 없는 기본값은 우리가 지어낸 숫자를 규범으로 만든다 |
| R-12 | **이상치가 `OBSERVED` 분포를 넓혀 시스템이 스스로 눈이 먼다** | 중 | 높 | 6.3 의 마지막 단언. 분포 갱신에 이상치 배제를 넣고 뮤테이션으로 확인 |
| R-13 | 확인 카드가 **한꺼번에 쏟아져** 결국 빈 폼이 된다 | 중 | 높 | 6.4 의 `test_only_one_card_is_pending_at_a_time` 이 코드로 막는다 |
| R-14 | 잘못 누른 ✓ 하나가 **되돌릴 수 없이** 영업을 막는다 | 중 | 높 | 6.5 의 철회 경로. 🔒 확인을 만들 때 철회를 **같이** 만든다 |
| R-15 | 성숙도 승격 **주입** — 사진 속 글자가 M2 를 만든다 | 낮 | **매우 높** | 성숙도는 차단 권한이다. 5.9 두 번째 단언 + 6.7 이 함께 막는다 |

```bash
cd "C:/Users/aquap/Desktop/내 가게 매니저" && STOREOS_LOCAL_MIGRATIONS=1 STOREOS_MIGRATION_DSN=postgresql://postgres:postgres@127.0.0.1:5433/storeos_live uv run python scripts/db/migrate_storeos.py
```
```bash
cd "C:/Users/aquap/Desktop/내 가게 매니저" && STOREOS_LOCAL_MIGRATIONS=1 STOREOS_MIGRATION_DSN=postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev uv run python scripts/db/migrate_storeos.py
```

---

## 7. Rollback Strategy

| Phase | 되돌리는 법 |
|---|---|
| 0 | 측정만 — 되돌릴 것 없음 |
| 1 | 역방향 마이그레이션(PK 복원 + `store_id` NOT NULL). 🔴 **브랜드 행이 있으면 먼저 매장으로 전개**하고 되돌린다 |
| 2 | 컬럼은 additive — 코드만 되돌리면 기존 경로가 그대로 돈다 |
| 3 | 엔진은 신규 파일. 3.5 이관만 되돌리면 이전 판정 경로 복원 |
| 4 | 🔴 **가장 비싼 롤백.** `workflow` 를 optional 로 둔 것이 곧 롤백 경로다 — 조립에서 주입만 빼면 된다 |
| 5 | 근거 검증기를 끄면 이전 판정으로. **검증기 자체는 남긴다.** 🔴 5.10(빈 선언 `INVALID`)은 **되돌리지 않는다** — 그것은 결함 수정이지 이 계획의 기능이 아니다 |
| 6 | 🔴 **되돌리면 M2 이상이 사라져 차단이 함께 닫힌다.** 확인 이력은 append-only 라 남지만 그것을 읽는 코드가 없어진다 — 되돌리기 전에 **차단 중인 항목이 있는지 세라** |
| 7 | 배포 use case 는 신규 — 조립에서 빼면 된다. 테이블은 남겨도 무해 |
| 8 | 화면 제거. API 는 남는다. 🔴 **공백 등재 센서를 되살린다** |
| 🔴 9 | **가장 위험한 롤백.** `build_agent_tick_driver` 에서 분기만 빼면 도너 경로로 돌아간다 — 그래서 도너 경로를 **지우지 않는 것**이 롤백 경로다. 미도달 등재 두 줄을 되살린다 |

🔒 **모든 Phase 에서 `git checkout`/`git restore` 금지.** 이 레포는 그 명령으로 미커밋 세션 작업 전부를
잃은 적이 있다. 되돌림은 원본을 변수에 담았다가 되쓰거나 파일 단위 revert 로 한다.

---

## 8. Progress Tracking

| Phase | 무엇 | 상태 | % | 선행 |
|---|---|---|---|---|
| 0 | 접합부 검증 | ✅ **Complete (2026-08-31)** | **100%** | — |
| 1 | 선언 층위 | ✅ **Complete (2026-08-31)** | **100%** | 0.1 |
| 2 | 스키마 확장 (+성숙도) | ✅ **Complete (2026-08-31)** | **100%** | 1 |
| 3 | 엔진 노드 | ✅ **Complete (2026-08-31)** | **100%** | 2 |
| 4 | run 계약 | ✅ **Complete (2026-08-31)** | **100%** | 0.2 · 3 |
| 5 | 근거 평면·성숙도별 판정 | ✅ **Complete (2026-08-31)** | **100%** | 0.3 · 4 |
| 6 | 🔴 **기준 부트스트랩** | ✅ **Complete (2026-08-31)** | **100%** | 5 |
| 7 | 배포 엔진 | ✅ **Complete (2026-08-31)** | **100%** | 6 |
| 8 | 저작·추출·승급 | 🟡 **부분 (2026-08-31)** — 8.5 는 **D-1 대기** | **70%** | **D-1** · 7 |
| 🔴 **9** | **`/tick` 전환 — 제품이 엔진을 부른다** | ✅ **Complete (2026-09-01)** | **100%** | **4·5·6** (7·8 과 독립) |

**Overall: ~97%** (Phase 0~7·9 완료 / Phase 8 은 `8.5` 만 **D-1 대기**) · 추정 합계 **86~134h**

✅ **주기 생산자까지 닫혔다 (2026-09-01).** Phase 9 직후에는 *"부르면 간다"* 만 있고
*"부른다"* 가 없었다 — 결속을 실은 run 을 만드는 production 코드가 0건이라 엔진이 제품에서
한 번도 돌지 않았다. 그 자리는 **이미 계획서 안에 있었다**: `4.6` 이 `automation_registry` 에
`workflow_template_id`·`workflow_version` 을 더하며 *"등록부가 capability 대신 워크플로
인스턴스를 가리킬 수 있다"* 라고 적어 놓고, 그 두 칸을 **읽는 쪽을 만들지 않았다.**
`run_factory._binding_from_cursor` 가 그것을 읽어 결속으로 옮긴다. 자세한 것은 §10 마지막 항.

🔴 **남은 공백은 둘이다** — 게이트 위반 평가기와 승인 행 생산자.
`test/harness/test_work_engine_context_gaps.py` 가 계속 등재한다(§10 참조).

🔴 **Phase 9 는 번호가 순서가 아니다** — 선행은 **4·5·6** 이고 7·8 과 독립이다. 4·5·6 이 끝나면 7 보다 먼저 당겨도 된다. 이 계획서의 다른 모든 Phase 는 번호가 곧 의존 순서다.

🥇 **Phase 5 와 6 은 붙여서 한다.** 5 는 근거를 **읽는 쪽**, 6 은 **쓰는 쪽**이다.
5 만 끝내고 멈추면 평면이 비어 있고, 화면은 *"아직 없습니다"* 를 그리는데 그것이 **정상 저하처럼 보인다.**

---

## 9. 후속 (이 계획 밖)

| # | 무엇 | 왜 밖인가 |
|---|---|---|
| **A** | `P5` 통신 엔진 — 공문·클레임·설문·법정통지 | 통째로 신설. 값이 두 겹(운영 + **법적 증거**)이라 독립 계획이 맞다 |
| **B** | 문서 → 선언 **완전 자동 추출** · 시점 검색 fallback | Phase 8.2 는 초안까지. 정확도를 재는 eval 이 선행 |
| **C** | 버전 로직 나머지 통합 (`model_versions` 등) | Phase 7.8 범위 밖. 기능을 막지 않고, 건드리면 로컬 데모가 깨진다 |
| **D** | `P9` 인과 사슬 · `P11` POS 인입 | 엔진과 독립 |
| **E** | 79개 업무의 나머지 인스턴스 선언 | 엔진이 선 뒤 **데이터 작업**이 된다 — 코드가 아니다 |

---

## 10. Notes & Learnings

> 착수 후 여기에 배운 것을 남긴다. 특히 **틀린 전제**를 지우지 말고 **정정으로** 남긴다.

- **(착수 전, 2026-08-31)** 이 계획의 가장 큰 발견은 *"없다"* 가 아니라 **"설계는 있는데 배선이 없다"** 였다.
  `Manual`(본사 층위) · `distribute_manual` · `Recipe`+`Ingredient` 가 전부 도메인에 실재하고
  테이블·API·`src/` 호출자만 0건이다(전수 grep). **원래 설계가 옳았고 구현이 좁게 갔다** — Phase 1 은
  신설이 아니라 **복원**이다.
- **(착수 전)** `test_operation_authoring_surface_gap.py` 가 이 공백을 **이미 등재**해 두었다.
  공백을 문서가 아니라 단언으로 적어 둔 것이 값을 했다 — 이 계획이 그 센서를 빨갛게 만드는 것이 Phase 7 의 Exit 다.
- **(착수 전)** `store_id` nullable 을 *"위험한 미지"* 로 적었다가, `automation_registry` 가 **이미 그렇게 하고 있는 것**을
  발견해 §2.4 를 다시 썼다. 복합 FK 는 `MATCH SIMPLE` 이라 문제가 아니고, **진짜 문제는 PK 와 UNIQUE** 였다.
  🥇 *"레포에 선례가 있는가"* 를 먼저 묻는 것이 설계 시간을 줄인다.

### Phase 7 (2026-08-31)

- 🔴 **`switch` 를 "고쳐 쓰기" 로 설계할 수 없었다 — 스키마가 막는다.** `0062` 의 트리거가
  `template_version`·`template_sha256`·`template_snapshot` 을 동결하고(`42501`), `SECURITY INVOKER`
  라 superuser 로도 안 뚫린다. 그래서 전환은 **취소**로 구현했다: 옛 세션은 무효가 되고 다음 편성이
  새 판으로 연다(취소는 삭제가 아니라 상태 전이라 모은 증빙은 남는다).
  🔒 `test_switch_cannot_rewrite_a_frozen_session` 이 그 제약을 **직접 재현**한다 — 산문으로만 두면
  다음 사람이 고쳐 쓰기로 되돌린다.
- ⚠️ **계획서가 안 정한 것을 결정으로 못박았다: 대상 목록은 상속 필터가 아니라 수신인 명부다.**
  근거 셋 — §2.2 P5 의 *"도달 확인은 인앱 알림함"*(도달은 통지이지 인가가 아니다), `reached_at` 의
  *"분쟁 시 증거"*, Key Decision 의 *"가장 좁게 만들고 센서를 두껍게"*.
  `test_a_store_outside_the_target_list_still_inherits` 가 그 선택을 고정한다 — 뒤집으려면 그 테스트를
  먼저 고쳐야 한다.
- 🥇 **`commit` 게이트 하나로는 부족했다.** `rbac.ADMIN_ROLES` 는 `store_mgr` 를 포함하는데(옳다 —
  점장은 자기 매장을 운영한다) 브랜드 배포는 **테넌트의 모든 매장**에 상속된다. `commit` 위에
  테넌트 층위(`platform`·`tenant`) 한 겹을 더 걸었고, `0105` 의 RLS 도 같은 경계를
  (`owner`·`hq_admin`) 로 긋는다. 🔒 그 둘째 겹은 staff·agent 로는 발화하지 않는다 — 첫 겹에서
  걸리기 때문이다. 그래서 `store_mgr` 전용 테스트를 따로 뒀다.
- 🔴 **내 뮤테이션 도구가 거짓말을 했고, 그 뒤에 진짜 결함이 있었다.** 취소 SQL 에서 `tenant_id`
  범위를 빼는 뮤테이션이 테스트 2건을 죽여 "센서 있음" 으로 보였는데, 실은 파라미터 타입 오류로
  질의가 **깨진** 것이었다. 타입이 성립하는 형태(`OR TRUE`)로 다시 하자 **4건 전부 통과** —
  cross-tenant 센서가 아무것도 못 잡고 있었다.
  원인: 테스트 헬퍼가 `template_id` 를 `uuid5(tenant…)` 로 만들어 **두 테넌트의 충돌이 픽스처상
  불가능**했다. 스키마는 PK 가 `(tenant_id, template_id, version)` 이라 그것을 허용하는데도.
  🥇 **픽스처가 보장하는 성질을 코드의 성질로 착각한 것**이다 — 같은 `template_id` 를 주도록 고치자
  뮤테이션이 정확히 1건을 죽였다.
- ⚠️ **7.8 은 "흡수할 것이 없다" 로 끝났고, 그것도 결과다.** 버전 로직 중복은 두 곳뿐인데
  (`distribute_manual` · `distribute_declaration`) 서로 다른 엔티티라 합치려면 전자를 지워야 하고,
  계획서가 그것을 금했다(*"지우면 그 테스트가 함께 사라져 삭제가 초록으로 보인다"*).
  `confirmation_candidates`(6.4)의 발효 질의도 **합치지 않았다** — 같은 표를 다른 질문으로 읽는다.
  판단 근거는 `work_plan_repository.py` 주석에 남겼다.
- 🔒 **배포 엔진 전체가 아직 production 호출자 0건이다** (표면은 Phase 8, 인입 훅은 PLAN_32,
  알림함은 §2.2 P5). `test/harness/test_distribution_engine_gaps.py` 로 등재했다 —
  `readers-without-a-writer` 와 `zero-firings-looks-like-idle` 을 이 레포가 이미 두 번 겪었다.
- 🔴 **계획서의 7.6 스케치에 있던 `repo` 를 내가 빠뜨렸고, 그것이 실물 결함이었다.** 선언은
  append-only 라 `plant` 가 같은 버전에서 아무것도 안 한다(수렴). 그래서 같은 계획을 **다른
  `effective_from`** 으로 다시 내리면 **선언은 그대로인데 원장에는 새 날짜 행이 하나 더** 생긴다
  — `0105` 가 *"여기 값은 그 사본이다"* 라고 적어 둔 관계가 깨진다.
  ⚠️ 그 어긋남은 **조용하다**: 두 호출 다 성공하고 화면은 새 날짜를 보여 주는데 실제 발효는
  옛 날짜다. 분쟁에서 원장을 펴 보는 순간에야 드러난다.
  ⇒ `repo.find_pinned` 로 대상 버전을 먼저 읽고 날짜가 다르면 **거절**한다(재예약이 아니다 —
  예약을 옮기는 것이 제품 기능이어야 하는지는 범위 밖이고, 지어내면 그것이 곧 정책이 된다).
  🥇 **스케치가 준 인자를 뺄 때는 왜 빼는지 말할 수 있어야 한다.** 나는 *"쓸 데가 없다"* 로
  판단했는데, 그것은 이 결함을 **아직 못 본 상태의 판단**이었다.
- 🔒 **Phase 2 가 남긴 경고가 정확히 다시 울렸다** — 전체 실행에서 유일한 실패가
  `test_db_isolation_covers_every_table` 였고, `0105` 가 만든 표 셋이 `conftest._DB_TABLES` 에
  없었다. 국소 실행 23건은 전부 초록이었다(그 표들이 **자기 테스트 안에서는** 깨끗했으니까).
  ⚠️ 빠뜨리면 그 행이 다음 테스트로 새고 **실패는 무관한 곳에서** 난다.
  🥇 *마이그레이션이 있는 Phase 는 전체를 돌린다* 는 규칙이 값을 한 두 번째 사례다.

### Phase 8 (2026-08-31) — 8.2·8.3·8.4·8.6

- 🔴 **8.3 의 진단이 절반만 맞았다.** 계획서는 `pending_promotion_count` 를 *"E2E fixture
  안의 상수라 언제나 1이고 아무것도 뜻하지 않는다"* 라고 적었는데, 실측하니 그 상수는
  **`E2E_MOCK` 분기에만** 있고 운영 경로는 `api/dashboard.py` 가 `promotion_proposals` 를
  **실제로 센다**. 그리고 그 숫자를 그리는 곳은 하나가 아니라 **둘**이었다
  (`SurfaceClient.tsx:186`·`:240`. 파일은 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원).
  🥇 진짜 결함은 *"가짜 숫자"* 가 아니라 **갈 곳이 없는 진짜 숫자**였다 — 점주는
  *"N 건이 당신을 기다립니다"* 를 읽고 아무 데도 갈 수 없었다(목록·결정 표면 0건).
- 🔴 **`/v1/evals` 의 게이트 면제 사유가 이 하위 경로에 대해서는 사실이 아니다.**
  `test_plan40_route_gate_coverage.py` 가 *"내부 운영(Hermes/평가). 제품 표면이 아니다"* 로
  면제해 두었는데, `promotions/*` 의 `_require_admin` 은 **그 테넌트의 활성 멤버십**을
  요구한다 — 플랫폼 롤이 아니라 **점주/본사 관리자**용으로 지어진 것이다. 그리고 그
  승인이 쓰는 유일한 표가 `autonomy_state` 라, 승급 승인이 곧 **자율도 조절**이다
  (S7 의 *"판정 정확도를 재고 자율도를 조절한다"* 는 두 기능이 아니라 하나였다).
  🔒 **면제를 이번에 바꾸지 않았다.** BFF 를 붙인다고 백엔드 노출이 넓어지지는 않으므로
  (그 엔드포인트는 이미 인증된 테넌트 admin 에게 열려 있다) 안전 자세는 그대로다. 대신
  *"면제 사유가 낡았다"* 를 산문 대신 **센서로 등재**했다 — 플래그를 새로 만드는 것은
  배포 쪽 `PLAN40_ENABLED_FEATURE_FLAGS` 등재 전까지 그 경로를 통째로 503 으로 만들고,
  이 레포는 그 판단을 이미 세 번 같은 방향으로 내렸다.
- ⚠️ **계획서의 `StandardSpan` 은 끝내 만들어지지 않았다** — Phase 5 가 `Grounding(DOCUMENT)`
  로, Phase 7 이 `DocumentSpan` 으로 실현했다. 8.2 는 그것을 **재사용**한다(`#` 금지와 해시
  검증이 이미 거기 있다). 이름이 다른 같은 개념을 새로 만들면 두 목록이 갈린다.
- 🥇 **mypy 가 내 테스트가 못 본 구멍을 찾았다.** `DraftProposal.severity_on_miss` 를
  `str | None` 으로 뒀는데 `OperationItemDefinition` 은 `Literal['info','warning','critical']`
  만 받는다. 모델은 아무 문자열이나 돌려주므로 *"매우 심각"* 같은 값이 **사람이 검토를
  다 끝낸 뒤** 심는 순간에 터졌을 것이다. 타입을 좁히고 **런타임 검사와 테스트를 함께**
  넣었다 — 타입만 좁히면 런타임은 열린 채다.
- 🔴 **내가 만든 문서 인용이 남의 센서를 오발시켰다.** `test_the_judge_has_no_caller` 가
  파일 전체를 문자열로 훑어서, 8.6 이 **주석에서 설계 계보를 인용**한 것을
  *"판정을 부르는 코드가 생겼다"* 로 읽었다. 이 레포는 같은 함정을 이미 겪었다 —
  `no-jargon` 이 주석을 걷어내게 된 이유가 정확히 그것이다.
  🔒 AST 로 좁히고(그 파일은 처음부터 `ast` 를 import 해 두고 쓰지 않았다 — 원래 의도의
  흔적이다) **양성 대조로 확인**했다: 진짜 import 를 넣으면 여전히 빨개진다
  ([[refactor-blinds-the-sensor]] — 좁히면서 눈을 멀게 하지 않았다).
- 🔒 **`style-classes.test.ts` 가 내가 지어낸 CSS 클래스 넷을 잡았다**(`btn-primary`·
  `btn-ghost`·`plain-list`·`staff-actions`). 형제 화면이 쓰는 이름을 그대로 쓰는 것이
  옳았다 — 없는 클래스는 렌더가 되고 타입도 통과하는데 **모양만 조용히 무너진다**.
- 🔴 **`storeos_dev`·`storeos_live`·`storeos_qa` 가 각각 마이그레이션 9개를 안 받은 채였다**
  (0096 에 멈춰 있었다 = Phase 1~7 전부). 즉 **이 계획이 시작된 뒤로 `e2e:demo`·`e2e:live`
  를 아무도 돌리지 않았다.** AGENTS.md §E 가 경고한 그대로다 — 그 스위트들은 CI 에 없어서
  손으로 부르지 않으면 영원히 조용하다.
- 🔴 **그래서 `e2e:demo` 를 돌리자 56건이 빨갰는데, 전부 내 변경 밖이었다.** 실패 메시지가
  스스로 원인을 말했다 — *"마진이 blocked 다 — 시드 영업일이 오늘(서울)이 아니다"* ·
  *"기한이 지난 항목이 없다 — **시드를 다시 돌려라**"* · *"정시 출퇴근이 0이다"*.
  🥇 판별은 **실패 지점**으로 했다: `jargon.ts` 의 은어 검사가 아니라 그 앞의 **렌더 양성
  대조**(*"…가 그려지지 않았다"*)에서 죽었다. 은어가 샌 것이 아니라 화면이 빈 것이다.
  🔒 내 실제 위험(운영 허브 F02 카드에 링크 하나를 더해 카드 밑변 정렬이 깨지는 것)은
  `09-ops-hub` 의 *"한 줄에 선 영역 카드의 밑변이 같다"* 가 **통과**로 답했다.
- 🔴 **시드를 다시 돌릴 수 없게 만드는 결함 둘을 그 과정에서 고쳤다.**
  ① `seed_cheongsolro9_demo.py` 가 `API_BASE` 를 `127.0.0.1:8080` 으로 **박아** 두었다.
     이 기계에서는 무관한 컨테이너(`acp-acp-console-1`)가 8080 을 잡고 있었고 —
     ⚠️ **그 `/healthz` 가 `{"status":"ok"}` 를 돌려줘서 닿았다고 착각하기 쉬웠다**(진짜
     Store OS 는 `{"status":"ok","checked":[],"failed":[]}` 다). `run_local_dev_api.py` 는
     이미 `LOCAL_DEV_API_PORT` 를 읽고 playwright 설정 **넷**이 그것을 넘기는데 이
     스크립트만 따라가지 않았다 ⇒ 같은 env 를 읽게 했다.
  ② 검사 *"근무표 법정 위반 = 1"* 이 매장의 **모든 주기**를 더했다. 시드를 다음 주에 다시
     돌리면 지난 주 주기의 현재 초안이 함께 세어져 **영원히 2**가 된다.
     🔴 **그 잔여는 지워서 고칠 수 없다** — `schedule_draft_versions` 는 append-only 라
     superuser 로도 DELETE 가 트리거에 막힌다(*"schedule draft and vacancy proposals are
     append-only"*). 즉 이 검사는 **첫 주가 지나면 다시는 통과할 수 없었다.**
     ⇒ 주석이 말하던 의도(*"이번 주 근무표가 의도한 그림"*)대로 `week_start` 로 좁혔다.
  🥇 둘 다 *"이 워크플로를 두 번째로 돌리는 사람"* 에게만 보이는 결함이다 —
  [[suite-writes-block-its-own-rerun]] 과 같은 계열이고, 이 레포가 그 계열을 또 겪었다.
  🥇 **고친 뒤 `e2e:demo` 가 255 passed / 0 failed** (6.2m) — 56건이 전부 시드 노후였다는
  것이 그것으로 확정됐다. 처음 실행이 19.7m 이었던 것은 실패 재시도 때문이다.
- 🔒 **`e2e:live` 도 관통했다 — 61 passed / 0 failed, `Traceback` 0 · 500 응답 0.**
  ⚠️ **종료 코드만 보지 않았다.** 이 스위트는 *"40 passed 인데 서버가 296번 500"* 을 이미
  낸 적이 있다([[graceful-degradation-hides-a-500]]) — 화면이 잘 저하되면 초록과 고장이
  같은 얼굴이 된다. 그래서 `[WebServer]` 로그의 `Traceback`·500 을 **함께 셌다**.
  (AGENTS.md §E 는 40건으로 적혀 있는데 지금 61건이다 — 그 사이 스위트가 자랐다.)
- **(착수 전)** 이 문서의 좌표 14건을 실물에 대조했고 **셋이 틀렸다**(`1_440` 의 언더스코어 · `manual.py` · `recipe.py`).
  내용은 맞고 라인만 어긋났지만, 계획서를 보고 따라갈 좌표라 *"없다"* 로 읽히면 진단 전체가 의심받는다.
- **(2026-08-31 정정 — 이 계획의 전제가 틀렸었다)** 첫 판은 *"선언과 문서가 이미 있다"* 를 가정했다.
  그건 **대형 프랜차이즈의 사정**이고, 소규모·자영업에는 명문 매뉴얼도 임계값도 없다. 없는 기준을
  상세히 요구하는 화면은 UX 를 망가뜨린다(사용자 지적, Q4). 그래서 **기준을 입력이 아니라 산출물**로
  놓고 성숙도 M0~M3 를 1급 개념으로 넣었다.
  🔴 **그 전제를 검증하다 실제 결함을 찾았다** — `judge()` 는 `manual.required_item_ids() <= done_ids`
  인데 매뉴얼이 비면 `frozenset() <= done_ids` 가 **항상 True** 라서 **무조건 `PASS`** 다.
  시스템이 안 도는 것이 아니라 **의미 없는 초록**을 낸다. 그리고 이 계획의 첫 판(*"인용 없는 판정 거부"*)은
  정확히 **반대편 극단**이었다 — 기준 없는 고객에게 fail-closed. 🥇 **둘 다 판단이 아니다.**
  한쪽 극단을 고치려다 다른 극단을 만들 뻔했고, 그것을 알아챈 것은 코드를 열었기 때문이다.
- **(착수 전)** `CriteriaProposal` + `RefreshCriteria` 가 이미 있다. 다만 **"기각에서 배운다"** 방향뿐이고
  *"기준이 애초에 없을 때 만든다"* 는 없다 — Phase 6 이 그 반대 방향을 연다. 🥇 있는 것을 먼저 세어
  보면 **무엇이 정말 없는지**가 좁아진다.

### Phase 4 (2026-08-31) — run 계약에 결속, **18 신규**

> 🔒 **clean full run: 5,743 passed / 31 skipped / 0 failed** (18:34). 포트 계약 변경이라 전체를 돌렸고, 첫 실행에서 아래 `work_plan_gates` 건이 나왔다.

🔴 **`WorkflowBinding` 을 `sense.py` 에 두면 순환이었다.** `RunContext`(sense)와
`RuntimeState`(state_runtime)가 둘 다 이 값을 드는데, `sense.py` 가 이미
`state_runtime.TenantScope` 를 import 한다. 반대 방향을 더하는 순간 순환이고, 그 순환은
**테스트가 어느 쪽을 먼저 import 하느냐에 따라 재현되지 않는다**
([[import-order-decides-the-cycle]]). 의존 0인 `ports/workflow.py` 로 따로 세웠다.

🔴 **`create` 의 멱등 술어에 결속을 넣어야 했다.** `create` 는 같은 run 을 다시 만들면
조용히 성공하는 upsert 다(`ON CONFLICT ... WHERE <모든 필드 동일>`). 결속을 술어에서 빼면
같은 `run_id` 를 **다른 선언으로** 다시 만드는 것이 통과하고, 승인 대기 중이던 run 의 핀이
갈린다 — 사람은 자기가 본 것과 다른 것이 집행됐다는 사실을 알 방법이 없다.
🥇 뮤테이션으로 확인했다: 그 두 줄을 지우자 정확히 그 단언 하나만 빨개졌다
([[upsert-tests-half-the-code]]).

🔴 **계약 sentinel 이 두 군데였다.** `_assert_exact_fields` 가 `RunContext` 와 `RuntimeState`
둘 다에 걸려 있는데 첫 실패 메시지는 *"Extra items in the left set: 'workflow'"* 하나였다 —
어느 쪽인지 안 말한다. `RunContext` 만 고치고 초록이 안 돼서 알았다.

🔴 **`CheckViolation` 만 보는 단언이 거짓 초록이었다.** 반쪽 핀 거부 테스트가 통과했는데,
실제로는 빈 `identity_snapshot` 이 **digest 트리거**에 먼저 막힌 것이었다(같은 예외 타입).
`match=` 로 **제약 이름까지** 확인하도록 고쳤다 — 4xx 만 보고 인가에 닿았다고 세는 것과 같은
실수다([[4xx-without-reaching-authz]]).

🥇 **`find_pinned` 를 계획서 스케치보다 더 넣었다.** 4.1 의 세 번째 단언
(*"v2 를 넣어도 v1 로 시작한 run 은 v1 항목으로 끝난다"*)은 **찾는 길이 없으면 성립하지
않는다** — 핀이 데이터로만 있으면 *"frozen dataclass 는 frozen 이다"* 를 재는 것으로 퇴화한다
([[readers-without-a-writer]]).

🔴 **Phase 2 가 빨간 센서를 커밋해 놓고 몰랐다.** 전체 실행에서
`test_db_isolation_covers_every_table` 가 `work_plan_gates` 를 잡았다 — `0099` 로 표를
만들면서 `test/conftest.py` 의 `_DB_TABLES` 에 안 넣은 것이다. **Phase 2 때부터 빨갰는데**
그때 `-k "operation or f02 or manual or work_plan"` 로 좁게 돌려서 파일명이 안 걸렸다.
`HARNESS_PROTOCOL §7` 이 *"계약을 바꿨을 때(…마이그레이션…) → 전체"* 라고 적어 뒀고
`0099` 는 마이그레이션이다. 🥇 **다음부터 마이그레이션이 있는 Phase 는 전체를 돌린다**
([[narrow-test-runs-hide-broken-doubles]]).
⚠️ 그 표를 빠뜨리면 행이 **다음 테스트로 새고**, 실패는 무관한 곳에서 난다 — 증상이 원인을
전혀 안 닮는 부류다.

🥇 **두 표의 형상을 일부러 다르게 했다.** 등록부(`automation_registry`)는 **질의 대상**이라
`(template_id, version)` 으로 쪼개고, run(`graph_runs`)은 **얼린 페이로드**라 canonical ref
문자열 하나로 든다. 형식을 아는 곳은 `_DECLARATION_REF` 하나다 — DB CHECK 도 같은 정규식을
쓴다(API 를 우회한 시드가 들어오는 문이 있다).

### Phase 3 (2026-08-31) — 엔진 노드 9단, **15 신규**

#### 🔴 3.6 Q1 재판정 — **`P2` 는 이 엔진에 남는다** (근거)

판정 기준은 *"`trigger=deadline` 분기가 `plan` 노드 **안에서** 조건 하나로 끝나면 남긴다"*
였다. 실측은 그보다 강했다:

| 무엇 | 엔진(`work_engine.py`) | 전개(`work_plan_expansion.py`) |
|---|---|---|
| `trigger_kind`·`lead_days`·`anchor`·`Recurrence`·`DEADLINE` 참조 | **0건** | 16건 |

엔진에는 패턴별 분기가 **하나도 없다.** 세 패턴의 차이는 전부 `expand()` 안의 결정론에
있고, 엔진은 `target_date` 를 컨텍스트로 그냥 넘긴다. `observe` 의 의미도 갈리지 않는다 —
센서는 `capability` 로 고르지 `trigger_kind` 로 고르지 않는다.
`test_all_three_share_one_node_sequence` 가 세 run 의 발화 순서가 같음을 고정한다.

⚠️ 대가는 하나다: `target_date` 가 `P1` 에서는 언제나 `None` 인 **선택 필드**가 됐다.
노드 하나보다 싸고, 빠뜨리면 `expand` 가 `InvalidValue` 로 **fail-closed** 한다.

#### 그 밖의 발견

🔴 **도메인 dataclass 를 그래프 상태에 넣으면 안 된다**(실측). langgraph 의 `JsonPlusSerializer`
는 `Occurrence` 를 **왕복시키긴 한다** — 그래서 그냥 넣고 지나갈 뻔했다. 두 가지가 걸렸다:
① *"Deserializing unregistered type … **will be blocked in a future version**"* 경고
② 복원이 **무손실이 아니다** — `tuple` 이 `list` 로 돌아온다. 그래서 상태에는 평범한 값만
넣고 판정 노드가 `_occurrence()` 로 명시적으로 되짓는다.

🔴 **`expand()` 의 빈 튜플이 두 가지를 뜻했다** — *"오늘 열 회차가 없다"* 와 *"차단됐다"*.
엔진이 그 둘을 구별하지 못하면 **한가함과 차단이 같은 로그**가 된다
([[zero-firings-looks-like-idle]]). `blocking_gates()` 를 도메인에 따로 두고 `expand` 가
그것을 쓰게 했다 — 바깥에서 다시 세면 규칙이 두 벌이 되고 한쪽만 바뀐다.

🥇 **`act` 는 두 겹으로 막았다.** 행동 단언(`판정 뒤로 모델 호출 0`)만으로는 *지금* 안
부른다는 것밖에 못 말한다. AST 단언을 더해 *부를 수단이 없다*까지 고정했다 —
`_act` 본문이 `model_gateway` 를 이름으로 참조하면 빨개진다.

🥇 **뮤테이션 둘 다 정확히 한 건씩 잡았다.** ① `_act` 의 승인 검사를 지우자
`test_no_outbox_row_without_an_approval` 만 ② `_judge` 가 `computed` 를 덮게 하자
`test_model_supplied_number_is_not_used_as_a_computed_value` 만(`assert 999 == 40`).

🔴 **`ActionBinding` 의 기본값을 지웠다.** 처음엔 `work_engine_act` 라는 그럴듯한 이름을
기본값으로 뒀는데(ruff B008 이 먼저 걸렸다), 그것은 **등록되지 않은 도구**라 정책
게이트웨이가 언제나 DENY 하고 엔진은 *"집행이 없었다"* 로 조용히 지나간다.
`[[hard-fail-default-needs-a-supplier]]` 의 정확한 모양이라 필수 인자로 바꿨다.

🔒 **3.5 는 `Manual` 을 새로 import 하지 않고 했다.** 판정자는 `check_id ->
ManualCheckEvalResult` 하나만 받고 나머지는 호출자가 `partial` 로 닫는다. 계약은 그대로
살아 있다 — 투사 키 다섯이 엔진을 통과해도 같고, 다른 타입을 내면 **판정 자리에서** 죽는다
(`finalize_projection` 에서 죽으면 *"투사가 안 된다"* 로 보여 원인을 안 닮는다).

🔴 **`route == "human"` 이 `NO_ACTION` 으로 적히고 있었다.** 둘 다 집행이 없다는 점에서는
같지만 뜻이 정반대다 — 사람을 기다리는 run 이 **완료처럼 보인다.** `NEEDS_HUMAN` 으로
갈랐다. ⚠️ 그 값을 **받아 가는 쪽은 아직 없다**(검토함 다리 = `AgentGraphDriver.stage_for`,
결속은 Phase 4 · 확인 카드는 Phase 6). 지금은 *"여기서 멈췄다"* 를 읽을 수 있게 남겨 둔
표식이고, 그 사실을 여기 적어 둔다 — 안 적으면 Phase 6 이 **읽는 쪽만** 만든다
([[readers-without-a-writer]]).

🥇 **미도달 센서가 옳게 울었다.** `test_donor_reachability` 가 새 모듈 둘을 *"우발적 dead
code"* 로 잡았다. 실제로 아직 아무도 안 부른다 — `/tick` 배선은 Phase 4 다. 사유·소유
PLAN 과 함께 등재했고, **Phase 4 가 끝나면 그 두 줄을 지워야 초록**이다(양방향 센서).

### Phase 2 (2026-08-31) — 스키마 확장 + 성숙도, **39 신규**

🥇 **성숙도 규칙이 테스트를 쓰면서 정해졌다.** 처음에는 *"`standard_text` 가 있으면 M1,
확인하면 M2"* 로 잡았는데, 그러면 `test_blocking_gate_stops_expansion`(사람이 쓴 기준으로
차단)이 성립하지 않았다. 다시 물으니 답이 나왔다 — **사람이 선언에 직접 쓴 기준은 그 저작
자체가 확인이다.** M1 은 *"우리가 깔았지 사람이 고른 것이 아닌"* 업종 기본값의 자리다.
그래서 규칙이 이렇게 됐다: 확인 기록 → M2 · `provisional` → M1 · `standard_text` → M2 · 없음 → M0.

🔴 **세션 쪽 CHECK 도 함께 풀어야 했다.** `operation_kind` 값 목록이 `operation_templates` 와
`operation_sessions` **둘 다**에 있었다. 템플릿만 풀면 *"선언은 됐는데 실행이 안 된다"* 가 되고,
그 증상은 원인을 안 닮는다. `test_sessions_admit_the_same_new_kind` 가 그것을 고정한다.

🥇 **기한 상한을 어디가 소유하는가**가 설계 결정이었다. 항목만 보면 `P1`(하루)인지
`P3`(90일 역산)인지 알 수 없다. 그래서 **항목은 144일까지 허용하고 `WorkPlan` 이
`recurrence` 가 있을 때 ±1440 을 강제**한다. 상한을 **없애지 않고 넓힌** 것이 요점이다
([[whose-limit-is-this]]).

🔴 **테스트 기대값 둘이 틀렸다.** `lead_days=(90,30,7)` 에서 D-7 이 *"아직 미래"* 라고 적었는데
today 가 D-92 였으니 셋 다 미래였다. 코드가 옳고 내 산수가 틀렸다 — 실측을 보고 고쳤다.
🥇 **RED 를 쓸 때의 기대값도 측정 대상이다.**

🥇 **뮤테이션 두 번.** ① `can_block()` 을 `return True` 로 바꾸자 성숙도를 지키는 **3건만**
빨개졌다(발화 개수의 모양이 옳다). ② 첫 시도는 리스트 컴프리헨션 안에 주석을 넣어
`SyntaxError` 를 냈다 — **뮤테이션 지점은 문법이 성립하는 자리여야 한다.**

🔒 **canonical payload 의 조건부 키를 두 방향으로 고정했다.** 기본값이면 빠져야(기존 해시 보존)
하고, 값이 있으면 반드시 들어가야(서로 다른 선언이 같은 해시를 갖지 않게) 한다. 한 방향만
단언하면 나머지 방향이 조용히 틀린다.

### Phase 1 (2026-08-31) — 선언 층위, **21 신규 테스트 + 기존 249 그대로**

🔴 **계획서가 RLS 를 잘못 읽었고, 그것을 잡은 것은 양성 대조였다.** §2.4 는 술어가 `tenant_id`
뿐이라고 적었는데 실제로는 `store_id` 를 함수에 넘긴다. 처음 쓴 격리 테스트는 **0행을 기대하는
단언만** 있었고 전부 통과했다 — 그런데 그 0행의 이유는 격리가 아니라 **멤버십이 없어서**였다.
`test_owner_reads_the_brand_plan`(양성 대조)을 넣자마자 *"자기 브랜드 선언도 못 읽는다"* 가 나왔다.
🥇 **거부 단언만 있는 격리 테스트는 아무것도 증명하지 않는다.**

🔴 **그래서 계획에 없던 마이그레이션이 하나 늘었다**(`0098_brand_plan_visibility.sql`).
`f02_has_store_role(NULL, ...)` 이 `store_manager` 에게 거짓이라 **상속이 RLS 에서 막혀 있었다** —
본사 표준을 실행하는 사람이 점장인데 그가 그것을 못 읽는다.

🥇 **넓히기 전에 범위를 측정한 것이 값을 했다.** 그 함수를 쓰는 정책이 7개 표에 있는데
`store_id` 가 nullable 인 것은 방금 연 둘뿐이라 나머지 다섯은 새 분기를 **탈 수 없다**.
추론이 아니라 `pg_attribute` 조회로 확인했다.

🥇 **뮤테이션이 안 잡히는 것도 결과다.** 함수 안의 테넌트 경계를 지웠는데 7 passed 였다 —
도구 고장이 아니라 정책의 **첫 절**이 이미 막고 있었다(다층 방어). **내가 넓힌 절**을 겨냥해
`OR TRUE` 로 바꾸자 매장 격리 단언 **하나만** 빨개졌다. 발화 개수의 모양이 옳았다.

🥇 **해시 회귀 단언이 값을 했다.** `OperationTemplate.content_sha256` 의 canonical dict 는
`store_id` 를 담는다. 브랜드에서 `None` 을 그대로 넣으면 매장 행 해시까지 흔들릴 뻔했다 —
브랜드는 **키를 빼고**(`null` 이 아니라) 매장은 규칙을 그대로 뒀다. `operation_sessions` 가
`template_sha256` 을 FK 로 참조하므로 흔들리면 기존 세션이 통째로 끊긴다.

⚠️ **`Manual` 이관(1.7)은 미뤘다.** 남은 소비자 셋이 전부 Phase 5(판정)·7(배포)의 것이다.
지금 옮기면 그 Phase 들을 앞당기게 되므로 **공백을 센서로 등재**했다.

🥇 **전체 스위트가 `5662 passed, 4 failed` 였고 그 4건이 전부 Phase 0 의 탐침이었다.**
결함이 아니라 **탐침의 수명이 끝난 것**이다 — 탐침은 *"마이그레이션 전"* 을 가정하고 DDL 을
트랜잭션 안에서 실행하는데, `0097` 이 들어오자 같은 DDL 이 이미 적용된 스키마를 만났다.
🔒 **탐침은 자기가 검증한 마이그레이션에 의해 낡는다.** 지우지 말고 **회귀로 승격**한다 —
그 파일이 지키던 성질(브랜드/매장 공존 · 층위별 유일성 · 복합 FK 의 NULL 허용 · 세션 참조의
모양)은 **지금도 지켜야 할 것**이고, DDL 을 다시 실행할 필요 없이 결과만 확인하면 된다.
승격하면서 양성 대조 둘(`두 매장이 같은 종류를 갖는다` · `FK 가 모르는 매장을 여전히 거부한다`)을
더했다 — 유일성 단언이 *"아무것도 못 넣는다"* 로 통과하는 것을 막는다.

### Phase 0 (2026-08-31) — 접합부 3건, **15 passed**

🥇 **Phase 0 을 둔 것이 값을 했다.** 셋 다 "안전" 으로 나왔지만 **가는 길에 계획의 오류 넷을 찾았고**,
그중 둘은 Phase 1·5 를 착수한 뒤에 만났으면 진단에 시간이 들었을 것이다.

| 발견 | 어떻게 알았나 | 계획을 어떻게 고쳤나 |
|---|---|---|
| 🔴 **참조가 둘이다** — `operation_sessions` 도 `operation_templates` 를 `store_id` 포함으로 참조 | `pg_constraint` 를 `confrelid` 로 역조회 | §2.4 표에 행 추가. 세션의 **템플릿 참조**에서만 `store_id` 를 뺀다 |
| 🔴 **제약 이름이 63자에서 잘린다** | `\d` 로 실물 확인 — 규칙에서 유도한 셋이 전부 틀렸다 | 검증된 이름을 `DROP_SQL` 에 박았다 |
| 🔴 **PK 드롭과 `DROP NOT NULL` 을 한 문에 못 쓴다** | 첫 실행이 `InvalidTableDefinition: column "store_id" is in a primary key` 로 죽었다 | 문을 7개로 나눴다. **그 순서 자체가 계약이다** |
| 🔴 **OKF 개념 스키마가 고정이라 `page_idx` 가 조용히 버려진다** | `upsert` → `view` 왕복에서 필드가 사라졌다 | `citation_ref` 에 `doc_id#p{n}` 로 접는다. **인입 파이프라인은 안 건드린다** |

⚠️ **넷 다 "실패" 로 나타나지 않았다.** ①②는 조회해야 보이고, ③은 첫 실행에서 죽었지만 메시지가
*"nullable 로 못 바꾼다"* 가 아니라 *"PK 에 있다"* 였다. ④는 **`upsert` 도 `view` 도 성공**하고
필드만 없다 — 나중에 *"쪽을 모른다"* 로 나타났을 것이다.

🥇 **탐침을 트랜잭션 안에서 돌리고 롤백한 것이 옳았다.** 스키마를 안 바꾸고 여섯 번 시행착오를 했다.
검증된 DDL 전문이 `test_work_plan_scope_migration_pg.py::DROP_SQL` 에 있으니 **Phase 1.4 는 그것을
옮겨 적는 일**이 됐다.

🥇 **뮤테이션 확인**: 브랜드 partial index 를 죽이자 `DID NOT RAISE UniqueViolation` 으로 빨개졌다.
센서가 실제로 잡는다.

⚠️ **kp-db 는 살아 있었다.** 처음에 `docker ps` 에서 `storeos-kp-db` 를 못 찾아 *"미가용"* 으로
판단할 뻔했는데, fixture 를 그냥 돌려 보니 어댑터가 만들어졌다 — 이름이 다른 컨테이너였다.
[[missing-dependency-is-not-a-blocker]] · [[grep-shaped-conclusions]].

### Phase 5 — 근거 평면·성숙도별 판정 (2026-08-31)

🔴 **5.1 은 실물 결함이었다 — 고치기 전에 `PASS` 를 직접 봤다.** 5.10 의 세 줄을 되돌려
재현했다: 기준이 하나도 없는 선언(`items=()`)과 **선택 항목만 있는 선언** 둘 다
`CheckStatus.PASS` 를 돌려준다.

    assert judge(_manual(), (), photo_valid=True) is CheckStatus.INVALID
    E  assert <CheckStatus.PASS> is <CheckStatus.INVALID>

원인은 `frozenset() <= x` 가 **항상 참**이라는 것이다 — 필수 항목이 0개면 "전부 완료"가
공허하게 성립한다. 즉 **기준을 한 줄도 안 넣은 매장이 매일 점검 통과로 기록된다.**
⚠️ 이것은 Q4(*"고객은 기준이 없는 상태로 시작한다"*)와 정면으로 부딪힌다 — 기준이 없는
것이 정상 상태인 제품에서 그 상태가 **거짓 초록**을 만들고 있었다.

🥇 **`CheckStatus` 에 값을 더하지 않았다.** `UNKNOWN` 을 더하면 `Literal` 계약 2곳과
문자열 30곳이 함께 움직인다. 대신 사유를 `judge_reason()` 으로 갈라 화면이 *"사진을 다시"*
와 *"기준이 없습니다"* 를 구별하게 했다 — 상태는 하나, 사유는 둘. (`judge_reason()` 은 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)

🥇 **뮤테이션 확인 4건** (검증기를 하나씩 죽이고 66 tests 를 돌렸다):

| 죽인 것 | 결과 |
|---|---|
| 5.3 use-case 의 *"근거 0건 거부"* | **5 failed** |
| 5.4 `verify_groundings` 호출 | **5 failed** |
| 5.6a `JudgeResult` 의 *"M1 은 단정 못 한다"* | **8 failed** |
| 5.6b *"M1 은 신호가 있어야 한다"* | **1 failed** |

⚠️ 실패 개수가 **좁다**는 것이 중요하다. 좁은 절 하나를 죽였는데 파일이 통째로 빨개지면
그것은 센서가 아니라 도구 고장이다([[mutation-instrument-lies]]).

🔴 **5.14 의 전제가 틀렸다 — 정정.** 계획서는 *"`dossier_producer` 의 인용 검증기를 이
경로에 적용·확장"* 이라고 적었지만, 실측하니 **재사용할 검증기가 없다.** `citation` 을
쓰는 자리는 인용을 **만드는** 쪽이고 admitted 집합과 대조하는 코드는 0건이다. 그래서
`src/domain/services/grounding_scope.py` 를 새로 썼다 — *"쓰던 것을 쓴다"* 를 지키려면
쓰던 것이 **실재해야** 한다([[grep-shaped-conclusions]]).

🥇 **게이트가 셋이고 서로를 대신하지 않는다.** ① 범위(`verify_groundings`) ② 성숙도
(`JudgeResult.__post_init__`) ③ 자율성(`_escalate`). 주입 테스트 14개가 셋을 각각
관통시켜 확인한다 — 모델이 근거를 **버리든**, **지어내든**, **진짜 근거로 단정하려 하든**
각각 다른 게이트에서 막힌다.

🥇 **실 DeepSeek 확인 (3 passed, 10.25s).** `STORE_OS_LIVE_TESTS=1` + `--env-file .env`.
M1 근거만 줬을 때 실 모델이 **확인을 요청**했고, 승격을 주입했을 때 범위 검증이 판정
전체를 버렸고, 양성 대조가 파싱 가능한 답을 받았다.
⚠️ `max_tokens` 는 `max_output_tokens=1_024` 로 뒀다 — 근거가 붙으면 응답이 길어지는데
분류용 상한(512)이 덮으면 결과가 **오류가 아니라 빈 문자열**이라 조용하다
([[max-tokens-is-not-answer-length]]). 양성 대조가 `assert text` 로 그것을 잡는다.
⚠️ **`-m live` 만으로는 안 돈다** — `conftest` 가 `STORE_OS_LIVE_TESTS=1` 을 따로 요구한다.
그것 없이 돌리면 `3 skipped` 이고 **`EXIT=0`** 이라 통과처럼 보인다.

#### 🔴 5.16 Exit — 쓰는 쪽은 **0건**이다

`work_item_groundings` 에 INSERT 하는 production 코드: **0건**. 설계대로다 —
`judge_against_standard` 는 빈 평면을 M0 으로 다루고 관측만 기록한다. **쓰는 쪽은 Phase 6**.

🥇 그 문장을 산문으로 두지 않고 `test/harness/test_grounding_plane_has_no_writer.py` 로
등재했다. 양방향으로 말한다: 0건이면 *"Phase 6 이 아직"*, writer 가 생기면 **빨개져서**
*"이 파일을 지우고 그 writer 를 검증하는 테스트로 바꿔라"* 라고 말한다.
⚠️ 양성 대조를 같이 뒀다 — 읽는 쪽(포트·검증기·마이그레이션)이 실재해야 *"writer 만 없다"*
가 성립한다. 없으면 이 센서는 *"평면 자체가 없다"* 로도 초록이다.

### 🔴 사진 판정은 텍스트 모델에 보낼 수 없다 (2026-08-31, 사용자 지적)

> **2026-10-08 PLAN_70 Phase 3 D-23.** 이 절이 설명하는 `VisionDriver`·`build_vision_gateway()`·`make_deepseek_vision_provider`·`DEEPSEEK_VISION_MODEL`·`test_deepseek_vision_live.py` 는 삭제했다(필요하면 git 이력에서 복원). 게이트웨이의 `vision_capable` 가드와 센서 `test_vision_cannot_reach_a_text_model.py` 는 OKF 인입 vision 과 앞으로 생길 호출자를 위해 남았다.

사용자: *"일반 deepseek v4 flash 는 vision encoder 가 없어서 vision 정보를 못 받을꺼야."*
맞다. 실측하니 위험은 **잠재적이고, 그 모양이 나쁘다**:

| 측정 | 결과 |
|---|---|
| `build_model_gateway()` 의 슬롯 | text=DeepSeek · review=DeepSeek · embedding=OpenAI — **비전 슬롯 없음** |
| `classify()` | `_run()` 그대로. 사진 호출이 **텍스트 슬롯으로 간다** |
| `deepseek_provider` 의 `_to_messages` | `prompt`·`text`·`input` 만 읽는다 — 이미지 키는 **예외 없이 버려진다** |
| `VisionDriver` production 조립 | **0건** (`evaluate_manual_check` 호출자도 0건) |
| `VisionDriver` 가 실어 보내는 것 | 바이트가 아니라 `photo_ref` **문자열** + `checklist` |

⇒ 지금은 아무도 사진을 보내지 않는다. 그러나 Phase 9 가 판정자를 배선할 때
`VisionDriver` 를 제품 게이트웨이에 꿰으면, 모델은 `"vision:checklist:v1"` 한 줄만 보고
**pass 와 confidence 0.9 를 돌려준다.** 장애가 아니라 **환각**이다 — 점검 기록이 사진을
본 적 없는 모델의 자신감으로 채워진다.

🥇 **산문 대신 게이트웨이가 거절하게 했다.** `StaticModelGateway.vision_capable`(기본 `False`)
을 놓고, payload 에 `image_data`·`image_url`·`signed_url`·`photo_ref` 가 실렸는데 그 플래그가
안 서 있으면 **BLOCK** 한다. `VisionDriver` 는 그것을 `invalid` 로 강등한다(= 사람 검토).

⚠️ **프로필로 판별하지 않은 이유.** `okf_ingest` 는 LightRAG **텍스트 추출**에도 쓰인다
(`lightrag_bridge.py`). 프로필을 보고 막았으면 지식그래프 인입이 통째로 멈췄을 것이고,
그 증상은 인입 장애처럼 보였을 것이다. **payload 에 실린 것**을 본다.

🔒 센서: `test/security/test_vision_cannot_reach_a_text_model.py`(9개). 거절 네 키 · 양성 대조
(비전 슬롯은 통과) · OKF 텍스트 미영향 · **`_to_messages` 가 정말 버리는지 직접 측정** ·
`vision_capable=True` 를 선언하는 곳이 OKF 하나뿐임을 AST 로 고정.

⚠️ 기존 테스트 8개 조립에 `vision_capable=True` 를 **명시적으로** 달았다. 그들은
이전에도 *"이 fake 는 사진을 본다"* 를 가정하고 있었고, 이제 그것을 말한다.

#### 🥇 그리고 사용자가 한 번 더 밀었다 — *"비전 모델이 있는지 찾아보면 되잖아"*

맞았고, **fail-closed 에서 멈추는 것이 오답이었다.** 라이브로 찍어 보니:

    GET /models  ->  deepseek-v4-flash · deepseek-v4-pro · **deepseek-v4-flash-vision-exp**

12일 전 실측(2026-08-19)에는 **둘뿐**이었다 — 그 사이에 비전 모델이 생겼다.
상수에 적힌 지식은 낡고, *"이 모델은 못 한다"* 에서 멈추면 그 낡음이 설계가 된다.

실측한 것:

| | |
|---|---|
| `deepseek-v4-flash` · `-pro` 에 이미지 블록 | **HTTP 400** `This model does not support image` |
| `deepseek-v4-flash-vision-exp` | **200** — 96×96 검은 사각형을 `정사각형` 이라 답함 |
| 설치본 `ChatDeepSeek` + 기존 `_to_vision_messages` | 그대로 통함(`content: [text, image_url]`) |

🔴 **그래서 앞의 진단을 한 군데 정정한다.** *"조용히 버려진다"* 는 DeepSeek 이 아니라
**우리 `_to_messages`** 다. 경계는 400 으로 시끄럽고, 조용했던 것은 우리가 이미지 블록을
**애초에 안 만들어 API 가 항의할 기회가 없었던 것**이다. 가드는 그래도 필요하다 —
`VisionDriver` 가 보내는 것은 이미지가 아니라 `photo_ref` **문자열**이라 API 가 400 을 줄
수도 없고 텍스트로 멀줦히 답한다.

신설: `make_deepseek_vision_provider` · `build_vision_gateway()` · 가격 항목 · `DEEPSEEK_VISION_MODEL`. (PLAN_70 Phase 3에서 제거, 필요하면 git 이력에서 복원)

🔒 **정화기를 기본으로 걸었다.** 직원 사진은 PII 이고(`pii_categories=("staff_photo",)`)
EXIF 에 촬영 위치·시각이 들어 있다. OKF 인입 vision 은 이미 `PillowImageSanitizer` 로
그것을 떼고 있었다 — 같은 바이트가 다른 문으로 나갈 때만 안 떼는 상태를 만들지 않는다.

🔴 **배선의 함정을 센서로 남겼다.** 게이트웨이를 만들어도 이름 셋이 정렬되지 않으면
전부 `BLOCK` 이고 그것은 *"사진 항목이 전부 사람 검토로 간다"* 로만 보인다:
`RuntimeIdentity.model_name` · 게이트웨이 슬롯 · `DEEPSEEK_ALLOWED_MODELS` 셋.
(테스트에서는 provider 가 보고하는 usage 모델명까지 **넷**이다 — 실 provider 는 자동이다.)

⚠️ **모델명이 `-exp` 다.** 공급자가 걷어내면 400 으로 죽는데 증상은 *"사진 판정이
안 된다"* 이지 *"모델이 사라졌다"* 가 아니다. `test/e2e/test_deepseek_vision_live.py` 가
`GET /models` 를 직접 찍어 그것을 말해 준다(라이브 3 passed).

⚠️ **아직 아무도 이 게이트웨이를 부르지 않는다** — 사진 판정을 제품 경로에 연결하는
것은 **Phase 9.4** 의 일이다. 지금 생긴 것은 *능력이지 배선이 아니다.* (PLAN_70 Phase 3에서 제거, 필요하면 git 이력에서 복원)

### 🔴 근거 강도 어휘가 **둘**이고, 한쪽에는 대조가 없다 (2026-08-31, Phase 6 준비 중 발견)

Phase 6 의 *"업종 기본값"* 어휘를 찾다가 도너 도메인에 **이미 살아 있는 평행 어휘**를
발견했다 — `CriterionSource`(`domain/agents/value_objects/enums.py`).

| `CriterionSource` | priority | PLAN_61 `Grounding` |
|---|---|---|
| `STATUTORY` 법정·계약 | 4 | ≈ `DOCUMENT` (M3) |
| `USER_EXPLICIT` 사장님 명시 | 3 | ≈ `CONFIRMED` (M2) |
| `BENCHMARK` 업종 벤치마크 | 2 | ≈ `DEFAULT` (M1) |
| `USER_INFERRED` 추론 | 1 | ≈ `OBSERVED` (M1) |

🔴 **그리고 그쪽은 동작 중이다** — 도너 경로 5곳이 쓴다:
`schemas.py` 가 이 enum 을 **구조화 출력 스키마에 넣고**(모델이 고른다),
`eligibility.py` 가 `MIN_ELIGIBILITY_CRITERION_PRIORITY = BENCHMARK.priority` 로
**적격 단정을 게이트한다.**

⚠️ **구조적 비대칭이 있다.** Phase 5 가 `Grounding` 에 대해 막은 것
(admitted 범위 대조 + 성숙도 불변식)이 이쪽에는 **없다**:

  · `criterion_source` 는 **모델이 고르는 라벨**이고, 그 라벨 하나가 적격 단정을 열어 준다
  · `Evidence` 는 `source_uri`·`anchor`·`quote` 가 **비었는지**만 본다 — `quote` 가 그 `anchor`
    위치에 실제로 있는지는 **아무도 대조하지 않는다**([[existence-check-is-not-correctness]])

즉 `test_judge_injection.py` 가 `Grounding` 에 대해 증명한 *"승격 주입 = 권한 상승"* 을
도너 경로는 그대로 허용한다. 입력에 외부 문서(공고·OCR)가 섞이는 경로라 이것은
이론적 공백이 아니다.

🥇 **둘을 합치는 것이 답이 아닐 수 있다.** 둘은 서로 다른 질문에 답한다 —
`CriterionSource` 는 **모델이 주장하는** 출처이고 `Grounding` 은 **검증된** 근거다.
그러나 **관계를 명시하지 않으면 두 벌이 되고 한쪽만 고쳐진다**
([[sync-list-cannot-count-itself]]). Phase 9 가 둘을 **같은 run 안에** 세우므로
그전에 결정해야 한다.

⚠️ **이것은 PLAN_61 의 범위 밖이다** — 도너 판정 경로는 PLAN_45/46 의 것이다.
여기에는 **관측을 기록**하고, 뭐를 할지는 사람이 정한다.

### Phase 6 — 기준 부트스트랩 (2026-08-31, 진행 중)

🔴 **6.8 의 배치가 계획서와 다르다 — 계획서 쪽이 틀렸다.** 계획서는
`src/domain/services/industry_defaults.py` 를 적었는데, 그러면 도메인이
`src/infrastructure/data/` 를 읽는다. 종속규칙은 안쪽으로만 흘른다(`HARNESS_PROTOCOL §4`).

⚠️ **AST 가드가 이것을 못 잡는다** — `json`·`pathlib` 은 stdlib 이라 허용 목록을
통과한다. 규칙을 어기고도 **초록이었을 것**이다. 그래서 셋으로 갈랐다:

    값객체  src/domain/value_objects/industry_default.py       — 스키마 불변식을 생성자가 강제
    포트    src/domain/interfaces/ports/work_plan.py            — IndustryDefaultsPort
    어댑터  src/infrastructure/catalog/industry_defaults.py    — JSON 을 읽는다

🥇 **임계값 대신 기록을 요구하는 항목을 넣었다.** D-3(위생 수치)을 기다리지 않기
위해서다 — `close_fridge_log`(*"냉장고 온도를 적어 주세요"*, `text` 증빙).

🔴 **정정 (2026-08-31, 6.3 착수 중 실측).** 이 자리에 원래 *"그 기록이 쌓이면 6.3 이
`OBSERVED` 근거를 만든다"* 라고 적었는데 **그럴 수 없다.** `operation_item_evidence`
에는 **값 컬럼이 없다** — 증빙 내용은 `evidence_ref` 뒤에 있고 표에는 참조와
`content_sha256` 만 남는다. 즉 온도 숫자를 넣을 자리가 아직 **없다.**

⇒ 6.3 의 첫 `OBSERVED` 는 **값이 아니라 시각**으로 간다. 제품이 실제로 쓰는 항목별
수치 계열은 `operation_session_items.submitted_at` × `operation_sessions.due_at` 에서
나오는 **기한 대비 분** 하나뿐이다(실측). *"이 매장은 평소 마감 점검을 기한 10분
전쯤 한다"* 가 첫 M1 관측이 된다 — 6.3 의 단언 넷은 그대로 성립한다.

⚠️ 값 계열(온도 등)은 **넣을 자리를 만드는 것이 먼저**다. 산문으로 약속하지 않고
공백으로 등재했다 — 그것을 만들지 않으면 카탈로그의 *기록* 항목은 영원히 M1 을
못 만든다([[readers-without-a-writer]] 의 반대 모양).

⚠️ **"지원 업종" 의 정의가 레포에 없다**(실측: `biz_type` 은 제약 없는 `text`).
그대로 *"지원 업종마다 기준이 있다"* 를 쓰면 **카탈로그가 스스로를 정의하는 순환**이
된다 — 무엇을 넣든 통과한다. 그래서 *"비어 있지 않다"*(구조)와 *"파일럿 업종은
반드시 덤는다"*(실물)로 갈랐다. 업종 어휘 자체는 이 계획의 것이 아니다.

🥇 뮤테이션 3건 전부 1건씩 빨개졌다: `can_block()`→True(**Q5**) · 모르는 업종에
예외 · 파일명·내용 불일치 검사 제거.

#### 6.9 — 쓰는 쪽이 생겼다, 그리고 그것이 두 가지를 드러냈다

🔴 **등록 폼이 업종을 받지 않는다** (실측). `onboarding.create_store` 는
`name`·`address` 만 쓴다 — 즉 **제품으로 만든 매장은 `biz_type` 이 전부 NULL** 이고
부트스트랩이 심을 것이 없다. 그것을 그냥 *"기준 0건"* 으로 두면
*"심을 대상이 없었다"* 와 같은 로그가 된다([[zero-firings-looks-like-idle]]).
⇒ `ProvisioningReport` 가 `standards` 와 `stores_without_industry` 를 **갈라서** 낸다.

⚠️ **업종 입력을 어디서 받을지는 이 계획의 것이 아니다** — 등록 화면의
정보구조는 기획(황동건)의 결정이다. 여기서는 **측정값을 보고로 내는 것까지**
하고, 그 공백을 테스트로 등재했다
(`test_an_active_store_without_an_industry_is_counted_not_silent`).

🔴 **제품이 저장하는 값과 카탈로그 이름이 다르다.** 시연 시드는 `'카페'` 를
넣는데 파일명은 `cafe.json` 이다. 이어 주지 않으면 부트스트랩이 **조용히
아무것도 안 심는다.** 별칭은 **데이터 파일이 소유**한다(`"aliases"`) — 코드에
박으면 업종을 늘릴 때마다 개발자가 필요해진다. 둘이 같은 별칭을 주장하면
거부한다 — 조용히 한쪽을 고르면 어느 쪽이 이기는지 아무도 모른다.

🥇 **수렴의 메커니즘은 `ON CONFLICT` 가 아니라 결정론적 id 다.**
`work_item_groundings` 에는 `(template, version, item, kind)` UNIQUE 가 **없다**
(한 항목이 근거를 여럿 가져야 하기 때문이다). 행 수만 세는 테스트는 그 사실을
못 잡아서, id 를 랜덤으로 바꾸면 **매분 도는 Job 이 근거를 매분 늘린다.**
→ `test_replanting_reuses_the_same_grounding_id` 가 id 자체를 비교한다.

🔒 **`default` 근거는 임시 기준에만 붙인다.** 사람이 저작한 항목(Phase 8)은
`default_source` 가 없어서, 전부에 붙이면 DB 의 `..._default_complete` CHECK 가
**심기 전체**를 거부한다 — 저작 경로가 이 writer 를 재사용할 수 없게 된다.
반대 방향(근거 없는 임시 기준)은 도메인이 생성 시점에 이미 막는다.

🔒 **의존을 기본값 `None` 으로 두지 않았다**([[hard-fail-default-needs-a-supplier]]).
그랬다면 조립에서 빠뜨린 것이 *"미설정"* 이 아니라 **동작**(= 영원히 아무것도
안 심음)이 되고 증상은 침묵이다. 필수로 두자 조립 지점 3곳이 그 자리에서
빨개졌다 — 그것이 목적이다.

🔴 **센서 교체.** 5.16 이 등재한 `test_grounding_plane_has_no_writer.py` 가 설계대로
빨개졌고(writer 를 이름까지 집어서), 그 지시를 이행해 지우고
`test/integration/test_standards_writer_pg.py` (6건)로 바꿨다.
그중 가장 중요한 것은 **권한 경계**다 — 이 자동 경로는 `confirmed`(M2 = 차단
권한)를 심을 수 없어야 한다. DB 와 소스 양쪽에서 쟀다
(DB 만 보면 *"이번 입력엔 마침 없었다"* 로도 통과한다).

#### 6.3/6.10 — 관측이 근거가 된다 (기준의 두 번째 원천)

🔴 **가장 큰 발견은 계열이 하나뿐이라는 것이다.** `operation_item_evidence` 에 값
컬럼이 없어(참조와 `content_sha256` 만 남는다) 온도 기록은 **넣을 자리가 없다.**
제품이 실제로 쌓는 항목별 수치 계열은 `operation_session_items.submitted_at` ×
`operation_sessions.due_at` 의 **기한 대비 분** 하나다. 그래서 첫 `OBSERVED` 는
*"이 매장은 평소 마감 점검을 기한 10분 전쯤 한다"* 이다 — 6.3 의 단언 넷은 그대로
성립한다. 값 계열의 공백은
`test/harness/test_numeric_readings_have_nowhere_to_land.py` 가 등재했고, 뮤테이션
2회로 그 센서가 **실제로 발화하는지** 확인했다(`reading_value numeric` ·
`measured_c double precision` 둘 다 탐지).

🔴 **`lo=2, hi=4` 가 분인지 도인지 말하지 않았다.** 그리고 그 모호함은 곧 화면에
나온다 — 6.4 의 확인 카드가 *"지난 30일 2~4℃였어요"* 를 그려야 한다. `0102` 가
`observed_metric` 을 더하고, `kind='observed'` 면 **반드시 있어야** 한다.
어휘는 도메인 `ObservedMetric` 과 DB CHECK **두 곳**이라 `test_grounding.py` 가
그 둘의 일치를 센서로 잡는다([[sync-list-cannot-count-itself]]).

🥇 **평균±표준편차가 아니라 분위수 절단(양끝 10%)이다.** 이 계산의 실패 모드는
오류가 아니라 **서서히 눈이 머는 것**이다 — 이상치가 범위를 넓히면 다음 이상치가
정상이 되고, 몇 주면 *"평소"* 가 아무것도 이상하지 않은 범위가 된다. 뮤테이션으로
쟀다: 분위수를 `min/max` 로 바꾸자 이상치 하나가 범위를 **600분까지** 넓혔고
**정확히 그 한 건만** 빨개졌다. 반대 방향(진짜 이동은 따라가야 한다)은 양성 대조로
고정했다.

🔒 **수렴을 `UPDATE` 로 못 한다** — `0101` 이 `REVOKE UPDATE, DELETE` 다. 그래서
갱신은 새 행이고, 같은 값이면 **안 쓴다.** 그 수렴도 6.9 와 같은 장치다 —
`grounding_id` 를 **값에서** 파생시킨다. 대가는 A→B→A 로 돌아올 때 세 번째 행이 안
남는 것이고, 매일 도는 Job 이 표를 못 자라게 하는 쪽이 더 중요하다.

🔴 **새 Job 을 만들지 않았다.** 계획서가 6.9 에 적은 경고(*"새 진입점을 만들면 둘 중
하나만 도는 날이 온다"*)가 여기에도 걸린다 ⇒ 관측 투영 Job(15분)에 얹었다.
⚠️ 그 진입점의 `main()` 을 실행하는 테스트가 **하나도 없었다**(다섯 건 전부 파일·배포·
조립만 봤다) — 얹은 분기가 그대로 미실행이 될 뻔했다([[wiring-exists-vs-wiring-runs]]).
셋을 더했다: 한 번 실행이 **둘 다** 돌리는가 · 어느 쪽 실패든 종료 코드에 나오는가 ·
조립 실패가 0이 아닌가.

⚠️ **테스트가 제품 가드에 두 번 막혔고 둘 다 가드가 옳았다** — ① `done` 은 종결
상태라 `validate_operation_session_item_update` 가 과거 회차 수정을 거부한다(분포를
바꾸려면 **새 회차를 더해야** 한다) ② `stores.onboarding_state` 의 기본값이
`STORE_ACTIVE` 라(`0074`) *"등록 중"* 테스트는 상태를 **명시적으로 내려야** 한다.
후자를 몰랐으면 그 테스트가 *"열거가 아무것도 안 센다"* 로도 통과했다.

🔴 **이제 반대쪽이 비었다** — `GroundingRepositoryPort` 의 production 어댑터 0건,
`judge_against_standard` 의 production 호출자 0건. Phase 9 의 것이므로 결함이 아니지만
산문으로 두지 않고 `test/harness/test_grounding_plane_has_no_reader.py` 로 등재했다.
어댑터가 생기면 빨개지고, 그때 **`observed` 는 가장 새것만 인정해야 한다**는 조건을
그 메시지가 함께 말한다.

#### 6.5/6.7/6.11/6.12 — 확인은 권한 발급이다, 그리고 철회가 그 짝이다

🔴 **철회를 `DELETE` 로 할 수 없다** — `0101` 이 `REVOKE UPDATE, DELETE` 다. 그래서
확인도 철회도 **사건**으로 쌓고(`0103`), *"지금 확인 상태인가"* 는 **읽는 쪽**이
판단한다. 그 판단이 없으면 화면은 *"철회됨"* 을 그리는데 판정은 계속 M2 로 돈다 —
증상이 원인과 안 닮는다.

🔴 **그래서 읽는 어댑터를 여기서 만들었다.** 원래 Phase 9 것으로 등재해 뒀는데,
6.5 의 *"철회하면 차단도 함께 닫힌다"* 를 재려면 실물이 있어야 했다 — `Maturity` 를
손으로 만들어 비교하면 *"열거형이 열거형이다"* 를 재는 것이지 제품을 재는 것이 아니다.
⇒ 방금 만든 `test_grounding_plane_has_no_reader.py` 가 **같은 세션에** 설계대로
빨개졌고, 지시대로 지우고 `test_the_judge_has_no_caller.py` 로 좁혔다. 남은 공백은
*"둘을 이어 부르는 곳"* 하나이고 그것이 Phase 9 다.

🔒 **읽는 쪽에서 세 가지가 결정된다** — 셋 다 조용히 틀릴 수 있는 자리다:

| 규칙 | 안 하면 |
|---|---|
| `confirmed` 는 최근 사건이 `confirm` 일 때만 | **철회가 아무 효력이 없다** |
| `observed` 는 **가장 새것 하나만** | 옛 범위가 함께 남아 모델이 유리한 쪽을 고른다 |
| `document` 는 **거절**(쪽 수 출처 없음) | 조용히 빼면 그 인용이 *"지어낸 근거"* 로 버려진다 |

🔴 **6.4 를 위한 함정을 미리 적어 뒀다.** `decline`(*"나중에"*)을 같은 표에 더하면
그것이 최신 사건이 되어 **확인해 둔 기준을 조용히 강등**시킨다 — 거절은 철회가 아니다.
그 줄(`_SQL_LATEST_EVENT`)에 직접 적었고 6.4 항목에도 옮겼다.

🔒 **포트를 셋으로 갈랐다** — `GroundingWriterPort`(M1 까지, 자동 Job) ·
`StandardConfirmationPort`(M2, 사람) · `GroundingRepositoryPort`(읽기). 한 포트에 M1 과
M2 를 함께 두면 **사람 없이 도는 Job 이 차단 권한을 발급**할 수 있다. 어댑터도
갈랐다 — 그래야 `test_standards_writer_pg.py` 의 *"자동 writer 소스에 M2 종류가 없다"*
센서가 계속 유효하다.

⚠️ **인가 테스트에서 `psycopg.errors.X | Y` 는 `pytest.raises` 가 못 받는다**(TypeError).
그리고 그것을 튜플로 고치는 대신 **`InsufficientPrivilege` + `match="row-level security"`**
로 좁혔다 — 아무 예외나 받으면 FK·NOT NULL 에 막힌 것을 거부로 오독한다
([[4xx-without-reaching-authz]]).

⚠️ **허용 목록을 세 곳에 두지 않았다.** `actor_role` 에 CHECK 을 걸면 use case·RLS·CHECK
셋이 되고 갱신 때 한 곳만 바뀌면 증상이 갈린다. 인가는 **use case 와 RLS** 가 소유하고
그 컬럼은 감사 필드다([[sync-list-cannot-count-itself]]).

---

### Phase 6.4/6.6/6.13 — 확인 카드: **묻는 화면 하나**가 세 가지를 한꺼번에 정했다 (2026-08-31)

🔴 **카드 하나만으로는 계획서 자신의 게이트를 못 지난다.** 6.13 은 *"카드 하나 + ✓/✗ +
나중에"* 라고 적혀 있었는데, 그대로 만들면 6.6 의 **두 번째 단언**(*"확인한 기준에는 그
표시가 없다"*)을 쓸 자리가 없다 — 확인된 항목은 `_asks_now` 가 걸러서 **카드가 되지
않기 때문**이다. 그리고 Quality Gate 의 *"철회 경로가 돈다"* 도 마찬가지다: 되돌릴 대상이
화면에 없으면 `되돌리기` 버튼을 붙일 곳이 없다.

⇒ 화면을 **카드 + 목록** 두 칸으로 만들고 `GET /v1/standards` 가 둘을 함께 준다.
범위를 넓힌 것이지만 **넓히라고 요구한 것은 계획서 자신의 게이트**다.

🔒 **한 번의 조회로 둘을 만든다.** 두 번 부르면 그 사이에 확인이 들어와, 카드가 가리키는
항목이 목록에서는 이미 *확인됨*으로 보일 수 있다. 한 화면 안에서 서로를 반박하는 두
진술은 결함처럼 보이지 않고 그냥 헷갈린다. 그래서 `standards_overview()` 가
`candidates.pending()` 을 **한 번** 부르고 카드는 그 결과에서 고른다.

🔒 **`next-card` 라는 이름을 버렸다.** 응답이 카드 + 목록이면 그 이름은 절반만 말한다.
BFF 도 `web/app/api/standards/route.ts` 로 옮겼다.

⚠️ **`decline` 은 화면에 없다 — `나중에` 와 다른 버튼이다.** ✗(*"우리 매장과 안 맞아요"*)가
`decline`(14일 쿨다운)이고, *"나중에"* 는 **서버를 부르지 않는다.** 한 번 넘긴 것이
*"우리 매장과 안 맞는다"* 로 기록되면 점주는 자기가 하지 않은 판단을 자기가 한 것으로
갖게 된다. spec 이 그것을 **POST 0건**으로 단언한다.

#### 🔴 5.16 Exit 재계수 — **0건 → 3건**

```
src/infrastructure/persistence/standards_writer.py:97       kind='default'    (6.9)
src/infrastructure/persistence/standards_writer.py:105      kind='observed'   (6.10)
src/infrastructure/persistence/standard_confirmations.py:47 kind='confirmed'  (6.11)
```

⚠️ **`document` 는 여전히 0 이다.** 그것은 공백이 아니라 **Phase 8**(저작·추출)의 범위다 —
읽는 쪽(`grounding_repository`)은 이미 쪽 수 출처 없는 `document` 를 **거절**한다.

#### 실측으로만 나온 것 넷

| 무엇 | 증상 | 진짜 원인 |
|---|---|---|
| E2E 갈래 이름 | 네 테스트가 `[data-standard-card]` **0건** — *"카드 로직이 틀렸다"* 로 읽힌다 | `e2eOnboardingStatus` 는 `onboarding:`·`error:` 갈래에만 매장을 준다. 임의 이름(`standards:provisional`)은 매장 없음 → 화면이 조회 자체를 안 한다 |
| `aria-busy` 위치 | 웹 유닛 1건 빨강 | 조상(`<section>`)에 달았는데 센서는 **문장을 든 요소**를 본다. 정지한 회색 한 줄은 "멈췄다" 로도 읽힌다 |
| Playwright 이름 매칭 | strict mode 위반 (2 elements) | **`맞아요` 가 `우리 매장과 안 맞아요` 의 부분 문자열**이다. `exact: true` 가 필요하다 |
| `readable-surfaces` 등재 | 초록인데 **아무것도 안 쟀다** | 그 목록은 시드 없이 열어 껍데기만 잰다. 목록에 이름이 있는 것과 내용을 잰 것은 다른 사실이다 |

🥇 **마지막 줄이 이 묶음에서 가장 값진 발견이다.** Quality Gate 는 *"한 줄 더했다"* 만
요구했고 그 한 줄은 실제로 통과했다 — 그런데 그것이 잰 것은 매장 없는 빈 화면이었다.
게이트 문장을 글자대로 만족시키는 것과 그 게이트가 지키려던 것을 지키는 것은 다르다.

#### 🔒 이음매를 손으로 조립하지 않았다

`decisionBody()` 를 `web/lib/standards.ts` 에 두고 `bff-seam.test.ts` 가 그것과
`featureMutation('standard-decision')` 을 **한 단언에서** 만나게 한다. 화면 안에서 본문을
조립하면 생산자와 소비자가 각자 자기 쪽 *"옳은 모양"* 을 들게 되고 — 이 레포에서 근무표
초안 버튼이 정확히 그렇게 **한 번도 성공한 적이 없었다.**

⚠️ **kind 는 하나다**(`standard-decision`). 확인·거절·철회가 같은 모양이라 셋으로 나누면
같은 검증을 세 벌 유지해야 하고, 한 벌만 낡으면 **그 한 경로만 조용히 넓어진다.**
무엇을 하는지는 **경로**가 말한다.

#### 🔴 배선이 **조용히 빈 화면**이 될 뻔했다 — 통합테스트가 service-role 로만 돌았다

`test_criteria_maturity.py`(6.5)는 어댑터를 `admin_conn_factory`(service-role, **RLS 우회**)로
돌린다. 제품 표면은 `app` 역할(NOBYPASSRLS)로 열리고 RLS 는 `app.current_tenant_id()` GUC 로
걸리는데, 그 GUC 는 `set_config(..., is_local=true)` 라 **트랜잭션 로컬**이다.

그런데 `StandardCardService` 는 인가에서 GUC 를 건 뒤, 어댑터를 `__init__` 에서 만들어
**새 연결**을 열게 했다. 그 연결에는 GUC 가 없다.

| 층 | 그때 상태 |
|---|---|
| 유닛 10건(라우터 계약) | 초록 — 서비스가 가짜다 |
| 통합 6건(6.5) | 초록 — service-role 이라 RLS 를 안 탄다 |
| 실제 제품 | `standards: []` · `card: null` → *"지금 확인할 기준이 없습니다"* |

🥇 **그 문장이 정상 상태와 글자 하나 다르지 않다.** 오류도 로그도 없다. 배포하면
*"카드가 안 뜨네"* 를 원인으로 되짚을 실마리가 화면에 **하나도 없다.**

⇒ `_scoped(identity)` — 열자마자 GUC 를 거는 factory 를 **요청마다** 만들어 어댑터에 준다.
⇒ `test/integration/test_standards_api_pg.py`(6건, **`app_conn_factory`**)를 새로 썼다.
뮤테이션으로 확인: `self._scoped(identity)` 를 `self._connect` 로 되돌리자 **4 failed / 2 passed**
(남은 2는 인가 테스트라 이 층에 안 걸린다 — 발화 개수의 모양이 옳다).

🔒 그 파일의 첫 단언이 **양성 대조**다(*"목록이 비어 있지 않다"*). 격리만 단언하면 전부
0행인 상태에서도 초록이고, 0행의 이유가 격리인지 GUC 부재인지 구별되지 않는다.

#### 🔴 전체 스위트가 **네 개를 더 잡았다** — 넷 다 새 표면이 등록부를 안 지나서다

국소 실행(유닛·통합·harness)은 전부 초록이었는데 clean full run 이 넷을 냈다. 공통점이
있다 — **새 라우트/화면을 만들면 그것을 세는 등록부가 넷**이고, 넷 다 빠뜨려도 조용하다.

| 센서 | 무엇이 빠졌나 | 안 고쳤다면 |
|---|---|---|
| `test_connection_factory_contract` | 🔴 **실물 결함** — `conn = self._connect()` | 풀 팩토리로 바꾸는 날 `AttributeError`(풀이 주는 것에는 `close()` 가 없다) |
| `test_plan40_route_gate_coverage` | `/v1/standards` 4경로가 **게이트 밖** | 미들웨어는 매핑 없는 경로를 **그냥 통과**시킨다 — 배포 자세가 이 경로에 대해 아무것도 보증하지 않는다 |
| `test_openapi_types_generation` | `pnpm api:generate` 미실행 | 웹이 쓰는 타입이 실제 API 와 갈린다 |
| `test_qa_screen_manifest` | `/standards` 미등재 | QA 전수 스모크가 이 화면을 **검사하지 않는다** |

🥇 **첫째가 특히 값지다.** 내가 쓴 `_scoped` 는 팩토리 결과를 변수에 담고 `except` 에서
`conn.close()` 를 불렀다. 지금 조립은 `lambda: psycopg.connect(dsn)` 이라 **돌았다** —
통합 6건이 그것으로 초록이었다. 풀(`composition._conn_factory`)로 바꾸는 순간 깨지는데,
그때의 증상은 이 코드와 아무 관계 없어 보인다. ⇒ `@contextmanager` 로 바꿔 **여는 것도
닫는 것도 `with` 하나**가 하게 했다.

🔒 **새 플래그를 만들지 않았다.** `/v1/standards` 를 `F02_OPERATION_SESSIONS` 에 매핑했다 —
확인하는 그 기준이 `/v1/operations/` 가 실행하는 **바로 그 항목의 기준**이기 때문이다.
갈라 두면 *"체크리스트는 보이는데 그 기준을 확정할 수 없는"* 상태가 생기고, 그것이 정확히
Phase 6 이 벗어나려던 M1-영구 상태다. (그리고 새 플래그는 배포 쪽
`PLAN40_ENABLED_FEATURE_FLAGS` 에 등재되기 전까지 그 경로를 통째로 503 으로 만든다.)

⚠️ **`mypy` 가 그다음을 물었다** — `@contextmanager` 는 `Connection` 이 아니라 CM 을 준다.
어댑터들의 `ConnFactory = Callable[[], Connection]` 은 그 사실보다 좁다. `_conn_factory` 가
이미 같은 이유로 `Callable[[], Any]` 를 쓰고 있어 그것에 맞췄다 — 타입을 넓힌 것이 아니라
**이미 있던 진실에 맞춘 것**이다.

#### 🔴 플래그를 붙이자 **내가 이미 기록해 둔 결함을 다시 만들었다**

게이트를 붙이면 조회가 `503 {featureFlag}` 를 받을 수 있다. 그런데 화면의 실패 분기는
*"기준을 불러오지 못했습니다. **잠시 후** 다시 시도해 주세요"* 하나뿐이었다 — 그 잠시 후는
오지 않는다([[permanent-block-vs-transient-failure]], 이 레포가 BFF 에서 이미 한 번 겪었다).

⚠️ **쓰기 쪽에는 그 문이 있었다**(`useWriteAction` 이 `gated` 를 가른다). 읽기 쪽에만 없었고,
그래서 같은 화면 안에서 **버튼은 옳게 말하고 조회는 틀리게 말하는** 상태였다.

⇒ `loadOutcome(status, payload)` 를 `web/lib/standards.ts` 에 두고 넷을 가른다 —
`gated`(503+`featureFlag`) · `denied`(403) · `invalid`(422) · `failed`(그 외). 선례는
`attendance-history.correctionOutcome` 이다(새 규칙이 아니라 같은 규칙).

🔒 그리고 그 문장이 **조회 뒤에 나타나므로** `role="status"` 가 필요하다 —
`live-region.test.ts` 가 그것을 잡았다. 정적 문자열일 때는 안 걸렸는데 변수로 바꾸자
걸렸다. 센서가 겨냥하는 것이 정확히 *"조작 뒤에 나타나는 문구"* 이기 때문이다.

#### ⚠️ 남긴 것

- **`/ops` 의 `actions` 링크는 도착 화면 이름과 대조되지 않는다.** `promise-destination.test.ts`
  는 `area.href`(조회 링크)만 짝지어 본다 — `actions`(행동 링크)는 `/ops/tasks` 때부터
  빠져 있었다. `기준 확인하기` → `기준 확인` 은 맞춰 뒀지만 **센서가 지키지는 않는다.**
- **결정 POST 는 mock 스위트에서 실행되지 않는다.** 상태 있는 fixture 가 필요해서다
  (확인 뒤 목록이 바뀌어야 한다). 그 경로는 `test/unit/api/test_standards_api.py`(라우터) ·
  `test/integration/test_criteria_maturity.py`(실 PG) · `test/security/…`(인가)가 덮는다.

---

### 🔴 실행체 digest 가 **기계마다 달랐다** (2026-08-31, Phase 6 준비 중 발견 · 수정함)

Phase 6.8 이 `src/infrastructure/data/industry_defaults/*.json` 을 놓으려 하므로
*"src 에 데이터 파일을 놓으면 무슨 일이 생기나"* 를 먼저 재다가 나왔다:

    executable_bundle_files()  ->  606개
    그중 하나:  src/application/use_cases/.omc/state/last-tool-error.json

`compute_executable_digest` 는 `src/` 아래 **`.pyc`·`.pyo` 만 빼고 전부** 해시한다.
그런데 어떤 도구가 `src/` **안에** 스크래치를 쓰고 있었고(2026-08-08), 그 파일은
**gitignore 대상**이라 `git status` 에도 리뷰에도 안 보인다.

| | |
|---|---|
| 기계마다 digest 가 다르다 | 깨끗한 체크아웃 605 · 도구 돌린 기계 606 |
| 도구가 그 파일을 갱신하면 **런타임 신원이 바뀜다** | 증상은 *"집행 연결이 열리지 않았습니다"* ([[executable-digest-pin-breaks-local]]) |
| `.dockerignore` 에 `.omc` 가 없다 | `.omx` 는 있다 — **오타로 보인다** |

🥇 **재현되지 않는 digest 는 목적을 잃는다.** *"이 실행체가 무엇인가"* 에 답하려고
있는 것인데, 답이 기계마다 다르면 그것은 신원이 아니다.

🔒 **점으로 시작하는 디렉터리를 배제**했다. 범위를 좀게 잡은 이유가 있다 — 점으로
시작하는 이름은 유효한 파이썬 식별자가 아니라 **패키지로 import 될 수 없으므로**, 이
배제는 실행 코드를 숨길 여지를 만들지 않는다. 일반 디렉터리는 그대로 해시한다.

🥇 **깨끗한 체크아웃에서는 no-op 이다** — `git ls-files src | grep "/\."` 가 **0건**이라
CI·prod 의 핀은 움직이지 않는다. 움직인 것은 **오염됐던 로컬**이고, 그것이 바로
맞춰지는 방향이다(606 → 605 = 깨끗한 체크아웃과 같아졌다).

⚠️ **Phase 6.8 은 그래도 digest 를 움직인다** — 카탈로그 JSON 은 정상 파일이므로
번들에 들어간다(그게 옷다 — 카탈로그가 바뀌면 판정이 바뀜다). 로컬 데모·리허설은
핀을 갱신해야 한다 — `reset_demo_runs.py`·`reset_live_e2e.py` 가 이미 그 일을 한다.

---

## 부록 A. 근거 문서

| 문서 | 무엇 |
|---|---|
| `docs/specs/SSOT_제품정의.md` | 제품 정의·페르소나·승인 3단계·화면 인벤토리 |
| `docs/specs/내가게매니저_제품SPEC_v1.0.md` §5·§15 | `MutabilityTier` · `AutonomyLevel` · `ActionRiskTier` · eval→promotion |
| `docs/plans/PLAN_03_cap_EXE-01.md` Phase 3·4 | 판정 경로 · `distribute_manual` **원설계** |
| `docs/plans/PLAN_40` F02 P2–P4 | `operation_templates` 계약의 출처 |
| `docs/plans/PLAN_60_production_transition.md` | 런타임 기준선 · U1~U8 |
| `docs/HARNESS_PROTOCOL.md` | TDD 사이클 · 품질게이트 · Clean Arch 강제 · 다음 작업 찾기 4단계 |
| `TESTING.md` | 마커 의미 · RED 인벤토리 정본 |
| `AGENTS.md` §B·§D·§E | 테스트 트리거 · 로컬 실 DB · 실 백엔드 E2E 선행 조건 |

## 부록 B. 이 계획이 만드는 파일

| 종류 | 경로 | Phase |
|---|---|---|
| 마이그레이션 | `0097_work_plan_scope.sql` (층위) | 1 |
| | 🔴 **`0098_brand_plan_visibility.sql`** (RLS — 계획에 없던 것, §2.4 정정 참조) | 1 |
| | `0099_work_plan_options.sql` | 2 |
| | `0100_automation_workflow_key.sql` | 4 |
| | `0101_groundings.sql` | 5 |
| | `0102_standard_confirmations.sql` | 6 |
| | `0103_declaration_distribution.sql` | 7 |
| 도메인 | `src/domain/entities/work_plan.py` | 1 |
| | `src/domain/services/work_plan_expansion.py` (+`Maturity`) | 2 |
| | `src/domain/entities/grounding.py` | 5 |
| | `src/domain/entities/judge_result.py` | 5 |
| | `src/domain/value_objects/manual_eval.py` **(수정 — 빈 선언 결함)** | 5 |
| | `src/domain/services/industry_defaults.py` | 6 |
| 포트 | `src/domain/interfaces/ports/work_plan.py` — `WorkPlanRepositoryPort` | 1 |
| | `src/domain/interfaces/ports/sense.py` (`WorkflowBinding` 추가) | 4 |
| use case | `src/application/use_cases/resolve_work_plan.py` | 1 |
| | `src/application/use_cases/judge_against_standard.py` | 5 |
| | `src/application/use_cases/bootstrap_standards.py` | 6 |
| | `src/application/use_cases/derive_observed_grounding.py` | 6 |
| | `src/application/use_cases/confirm_standard.py` | 6 |
| | `src/application/use_cases/distribute_declaration.py` | 7 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| | `src/application/use_cases/draft_declaration_from_document.py` | 8 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| 인프라 | `src/infrastructure/agents/work_engine.py` | 3 |
| | `src/infrastructure/data/industry_defaults/<slug>.json` | 6 |
| 웹 | `web/app/(app)/standards/confirm/` (확인 카드) | 6 |
| | `web/app/api/promotions/` | 8 |
| 테스트 | `test/integration/test_work_plan_scope_migration_pg.py` | 0 |
| | `test/integration/test_run_context_checkpoint_compat.py` | 0·4 |
| | `test/integration/test_okf_manual_ingest.py` | 0 |
| | `test/unit/domain/test_work_plan_scope.py` | 1 |
| | `test/security/test_work_plan_isolation.py` | 1 |
| | `test/unit/application/test_resolve_work_plan.py` | 1 |
| | `test/harness/test_work_plan_supersedes_manual.py` (공백 등재) | 1 |
| | `test/unit/domain/test_work_plan_expansion.py` | 2 |
| | `test/e2e/test_work_engine_three_patterns.py` | 3 |
| | `test/security/test_work_engine_authority.py` | 3 |
| | `test/unit/domain/test_workflow_binding.py` | 4 |
| | `test/integration/test_automation_registry_workflow_key.py` | 4 |
| | `test/unit/domain/test_judge_empty_manual.py` | 5 |
| | `test/unit/domain/test_grounding.py` | 5 |
| | `test/unit/agents/test_judge_grounding.py` | 5 |
| | `test/unit/agents/test_judge_maturity.py` | 5 |
| | `test/security/test_judge_injection.py` | 5 |
| | `test/unit/domain/test_industry_defaults.py` | 6 |
| | `test/e2e/test_cold_start_tenant.py` **(S8)** | 6 |
| | `test/integration/test_observation_to_grounding.py` | 6 |
| | `test/unit/domain/test_confirmation_cards.py` | 6 |
| | `test/integration/test_criteria_maturity.py` **(S9)** | 6 |
| | `test/unit/api/test_standards_api.py` | 6 |
| | `test/integration/test_standards_api_pg.py` (실 `app` 역할) | 6 |
| | `test/security/test_maturity_promotion_authority.py` | 6 |
| | `e2e/tests/provisional-standard.spec.ts` **(S10)** | 6 |
| | `test/integration/test_declaration_distribution.py` | 7 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| | `test/unit/agents/test_declaration_drafting.py` | 8 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| | `e2e/tests/promotions.spec.ts` | 8 |
| | `test/security/test_work_engine_cutover_guard.py` | 9 |
| | `test/integration/test_tick_selects_the_work_engine.py` | 9 |
| | `test/unit/agents/test_standard_judge_model.py` | 9 |
| | `test/unit/agents/test_standard_check_judge.py` | 9 |
| | `test/unit/drivers/test_vision_driver_carries_the_image.py` | 9 |
| | `test/e2e/test_work_engine_tick_live.py` **(라이브)** | 9 |
| | `test/harness/test_work_engine_context_gaps.py` **(공백 등재)** | 9 |
| | `test/harness/test_the_judge_is_wired.py` | 9 |

---

### Phase 9 — 배운 것 (2026-09-01)

#### 🥇 초록이 거짓말을 한 자리 — 같은 결과를 내는 두 경로

라이브 테스트가 **처음에 통과했다.** 그런데 통과 사유가 틀렸다:

    근거 0건  → 판정이 모델을 **안 부르고** 관측만 기록 → route=human → `needs_confirmation`
    근거 1건  → 판정이 모델을 **부르고** 확인을 요청     → route=human → `needs_confirmation`

`provisional=True` 를 빠뜨려 근거가 안 심겼는데 **종료 사유가 같아서** 초록이었다.
`agent_trajectory_events` 의 `model.turn` 을 세는 단언을 더해 갈랐다(실측: 1건).

⚠️ 그 단언을 처음엔 `model_spend_events` 로 짰는데 **그 표는 run 없는 대화 경로 전용**
(`PostgresRunlessSpendLedger`)이라 언제나 0행이었다 — 빈 결과를 *"모델이 안 불렸다"* 로
오독할 뻔했다([[fakes-cannot-say-it-runs]] 의 사촌: **증거 표를 잘못 고르면 없음이 곧 실패로 보인다**).

#### 🔴 `NEEDS_HUMAN` 을 `waiting_approval` 로 적으려다 되돌렸다

계획서 9.5 는 *"`stage_for` 에 잇는다"* 였다. 그대로 하면 run 이 주차되는데, 그 상태를
깨우는 것은 **승인 결정**뿐이고 만료 sweeper 는 `FROM approval_requests` 로 돈다
(`approval_expiry.py:59`). 여기엔 그 행이 없으므로 **영원히 주차**된다 — 막으려던 침묵을
더 깊은 자리로 옮기는 셈이다([[two-guards-cancel-each-other]]).

⇒ 확인 카드 대기열(`confirmation_candidates`)은 **질의로 파생**돼 넣어 둘 행이 없다.
그러니 run 은 끝나되 **끝난 이유가 남는다** — `TerminationReason.NEEDS_CONFIRMATION` 신설.

#### ⚠️ RLS 를 두 번 잘못 짚었다

선언을 못 찾는 증상에서 ① `app` 롤 + GUC 없음 → 0행 ② 범위를 걸어도 **여전히 0행**.
`operation_templates_read` 는 `app.f02_has_store_role(store_id, …)` 를 요구하는데 tick 은
매장 구성원이 아니라 **서비스 계정**이다. `PostgresGroundingRepository` 가 자기 머리말에
*"service-role 로 읽는다"* 고 적어 둔 그대로였다([[service-role-fixture-skips-rls]]).
🔒 미설정이면 `STOREOS_SERVICE_DSN` 을 **이름으로** 말하며 죽는다 — app 롤로 대체하면
0행이 *"선언이 없다"* 와 구별되지 않는다.

#### 🔒 판정 성숙도는 **인용한 근거**로 다시 센다

프롬프트의 `may_assert`(*"물어봐도 되는가"*)와 판정의 성립(*"이 판정이 유효한가"*)은 갈린다.
확인된 근거가 목록에 있어도 모델이 관측만 인용하면 `JudgeResult` 는 **M1 로 계산**한다 —
citable 기준으로 통과시키면 생성자가 `InvalidValue` 를 내고 그 예외가 judge 노드를 죽여
**그 매장의 선언 run 전체**가 실패한다. 내가 처음에 그렇게 짰고 단언이 잡았다.

#### 🥇 열거 도구가 두 번 거짓 결론을 줬다

공백 센서를 짜며 ① *"이름에 `gate`, 본문에 `condition`"* 으로 평가기를 찾자 무관한 파일
둘이 걸렸고 ② `workflow=` 키워드로 생산자를 찾자 **배관 셋**이 걸렸다. 둘 다 대상의 성질이
아니라 **열거 도구의 성질**이다([[grep-shaped-conclusions]]). 정확한 질문으로 바꿨다 —
*"빈 튜플이 아닌 `violated` 를 넘기는가"* · *"`WorkflowBinding(...)` 을 **짓는가**"*.

#### 🔴 Phase 9 가 남긴 공백 셋 (센서로 등재)

| 공백 | 결 | 등재 |
|---|---|---|
| `violated` 게이트 평가기 | **오늘은 참** · 한쪽만 생기면 위험 — 아래 | `test_nothing_supplies_a_non_empty_gate_violation_list` + 짝 센서 |
| `approval_ref` 생산자 | 안전 — `act` 가 적재를 안 한다 | `test_nothing_creates_the_approval_row_the_engine_would_need` |
| ~~결속 run 주기 생산자~~ | ✅ **닫힘 (2026-09-01)** — 아래 항 | 센서 제거 · 동작 검증으로 대체 |

⚠️ 셋째가 가장 컸다 — Phase 9 는 *"부르면 간다"* 를 배선했고 *"부른다"* 가 없었다.


#### 🔍 게이트 공백을 다시 재 보니 **양끝이 다 없었다** (2026-09-01 실측)

첫 등재는 *"평가기가 없다"* 로 적었는데, 전수로 재 보니 그보다 넓다:

| 조각 | 상태 |
|---|---|
| `WorkGate` 엔티티 · `work_plan_gates` 표(`0099`) | 실재 |
| **쓰는 쪽** | **없다** — `PostgresStandardsWriter.plant` 가 이 표를 안 건드린다 |
| 평가기 | 없다 — `violated` 는 언제나 `()` |
| 실제 행 | **0건** (`storeos_dev`·`storeos_live`) |

🥇 **그래서 `violated=()` 는 지금 결함이 아니라 참이다** — 위반할 게이트가 존재할 수 없다.
첫 등재의 문구(*"법정 게이트가 경고조차 안 뜬다"*)는 **미래형**이었지 현재 상태가 아니었다.

🔒 **진짜 위험은 한쪽만 생기는 것이다.** Phase 8(저작)이 심는 쪽을 먼저 만들면 그때부터
*"적어 뒀는데 아무 일도 안 일어난다"* 가 되는데, 원래 센서는 평가기만 보므로 **초록인 채**다.
짝 센서(`test_nothing_writes_a_gate_either_so_the_empty_list_is_still_honest`)를 세워
어느 쪽이 먼저 오든 빨개지게 했다([[readers-without-a-writer]] 의 *"그 반대도"*).

⚠️ **값은 D-2(가맹거래사) 대기다** — §3.2 가 *"구조만 만들고 값은 비운다"* 로 정했다.
숙려기간·통지 횟수·유예기간의 일수는 코딩 에이전트가 지어낼 자리가 아니다.

---

### 주기 생산자 — **계획서가 이미 그 자리를 지정해 두었다** (2026-09-01)

#### 🔴 내가 이것을 "사용자 결정" 이라고 불렀다. 틀렸다

Phase 9 를 닫으며 이 공백을 *"어느 권한으로 만드는가를 정해야 하니 범위 판단"* 으로 미뤘다.
그런데 열어 보니 **둘 다 이미 답이 있었다**:

| 내가 물어야 한다고 적은 것 | 실제로 어디에 답이 있었나 |
|---|---|
| 어느 권한으로 만드는가 | `automation_scheduler.py` 머리말 — *"자율 run 은 **서비스 주체**가 소유해야 하고, 이 경로가 그것이다"* |
| 큐의 claim 술어가 통과시키는가 | `run_queue.py:103` — 특별 취급은 `product_preparation` **하나뿐**이다 |
| 어디에 붙이는가 | `4.6` 이 만든 `automation_registry` 의 두 칸 |

🥇 [[plan-says-it-before-you-call-it-a-decision]] 의 정확한 재발이다 — **작업이 클수록
"이건 사용자 결정" 이 자연스럽게 붙고, 그 라벨이 규칙(범위는 사용자의 것)을 회피 경로로
바꾼다.** 판별법: *"계획서와 소스를 열어 봤는가."* 이번엔 안 열고 라벨부터 붙였다.

#### ⚠️ 그래도 경계는 있다 — 배관은 내 것, 카탈로그는 아니다

만든 것: *"등록부 행이 선언을 가리키면 결속 run 이 된다."*
**안 만든 것**: *"어느 매장이 어떤 주기로 그런 행을 갖는가."* 후자는 업종별 기본 자동화
카탈로그이고 그것은 제품 판단이다(`D-3` 과 같은 결).

#### 🔒 패턴은 저장하지 않고 **선언에서 파생**한다

`WorkflowBinding.pattern_id` 를 담는 컬럼은 없다(`operation_templates` 실측). 등록부에
복제해 두면 선언을 역산 앵커로 고치는 날 등록부만 `P1` 로 남아 **둘이 조용히 갈린다.**
규칙의 출처는 두 곳이 같은 말을 한다 — 계획서 §2.2 표와 `work_plan.py` 의 enum 주석
(`# 시계 — P1` · `# 목표일 역산 — P3`). `src/domain/services/workflow_pattern.py` 는
그것을 옮긴 것이다. `EVENT` 는 패턴 주석이 없으므로 **기본값이 아니라 거절**이다.

#### 🔴 RLS 가 세 번째로 같은 자리에서 막았다

`operation_templates_read` 는 `app.f02_has_store_role(store_id, …)` 를 요구하는데 자율 run
의 주체는 platform service account 라 **어떤 매장 역할도 없다.** app 역할로 읽으면 언제나
0행이고, 0행은 *"선언이 없다"* 와 글자 하나 다르지 않다.

정의자 권한 함수 하나로 풀었다(`0106`, `app.f61_declaration_shape`). 폭을 셋으로 잘랐다:
**① 테넌트를 인자가 아니라 GUC 로 묶는다**(인자로 받으면 그 함수가 곧 cross-tenant
판독기다) **② 돌려주는 것은 모양 셋뿐**(항목 라벨·기준 문장은 안 나간다) **③ `STABLE`.**

#### 🥇 라이브가 **컬럼으로** 확인해 준 것

    authority=automation · role=platform_service_account · pattern=P1
    reason=needs_confirmation · status=completed · model.turn=1

같은 표에 `model.turn=0` 인 옛 run 이 남아 있어 그 단언이 실제로 판별한다는 것까지 보였다
([[same-terminal-value-two-paths]]).

⚠️ 자동화 run 은 주체가 달라 **정책 스냅샷이 다르다** — 그래서 통합(claim 가능한가)과
라이브(엔진까지 가는가)를 **둘 다** 남겼다([[fakes-cannot-say-it-runs]]).

---

### 🔴 정정 — §1.4 패턴 지도의 `P11` 이 틀렸다 (2026-09-01)

표는 `P11 외부 인입` 을 **"◐ POS 가 없다"** 로 적었다. **코드에 있다.** 문서 규약대로
표를 덮어쓰지 않고 여기 남긴다 — *이 문서가 틀렸다는 사실 자체가 다음 사람에게 필요하다.*

#### 실측한 것 (파일 존재가 아니라 동작으로)

| 조각 | 실측 |
|---|---|
| 라우트 | `GET /v1/pos/connections` · `GET /v1/pos/events` · `POST /v1/pos/webhooks/{tenant_id}/{connection_id}` |
| 마운트 | `main.py` 에서 **플래그 없이 무조건** `include_router` |
| 서명 | `X-POS-Signature` · `X-POS-Event-Id` · `X-POS-Occurred-At` · 비밀은 `POS_SECRET_REFS_JSON` |
| 조립 | `build_pos_webhook_service()` — DSN 없으면 `None` 이고 라우트는 **503 fail-closed** |
| 정규화·적재 | 벤더 payload 를 `SaleBatch` 로 접어 저장(`ingest_sales.py`) |
| 테스트 | `test_pos_webhook_api_pg` · `test_pos_sales_driver` · `test_ingest_sales_from_source` → **11 passed / 1 skipped** |

> **2026-10-07 PLAN_70 개정.** 위 표의 `GET /v1/pos/connections` · `GET /v1/pos/events` 는 화면과 호출처가 없어 PLAN_70 Phase 2에서 지웠다. 지금 이 모듈에 남은 route 는 `POST /v1/pos/webhooks/{tenant_id}/{connection_id}` 수신 하나이고, 연결 상태는 읽는 표면이 없다. 원문 표는 당시 실측 기록으로 남긴다. (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)

#### ⚠️ 그래도 "돈다" 는 아니다 — 남은 것은 코드가 아니라 계약이다

빠진 것은 **실 벤더 연결**(자격증명·POS 사업자 계약)이고 그 소유자는 `PLAN_02`·`PLAN_37`
이다. 이 레포가 반복해서 당한 구분이다([[wiring-exists-vs-wiring-runs]]) —
**"없다" 와 "안 돈다" 는 다르고**, 전자로 적으면 다음 사람이 이미 있는 것을 다시 만든다.

🥇 **왜 이 오류가 생겼나.** §1.4 의 "현 상태" 열은 **계획 수립 시점**에 쓴 스냅샷인데
열 이름이 *현재형*이라 언제까지나 참인 것처럼 읽힌다. Phase 0~9 를 지나며 `P1`~`P4` 도
같은 이유로 낡았다 — 아래가 2026-09-01 실측이다:

| # | 표가 적은 것 | 실측 (2026-09-01) | 근거 |
|---|---|---|---|
| P1 | 주기가 `open`·`close` 뿐 | `Recurrence` **6종** + `_recurrence_anchor_day` 5분기 | 아래 44 passed |
| P2 | MON-03 만 · 일반화 필요 | `TriggerKind.DEADLINE` + `lead_days` + `_lead_day_occurrences` | 〃 |
| P3 | ✕ 없다 | `depends_on`→`blocked_by` · `Anchor.BACKWARD`(target_date 강제) · 순환 검증 | 〃 |
| P4 | ⬚ 설계만 있다 | 엔진 실재 · 통합검증됨 — ⚠️ **단, production 호출자 0건**(아래) | 16 passed |

```
test_work_plan_expansion · test_work_plan_options_pg · test_resolve_work_plan   44 passed
test_declaration_distribution · _authority · test_distribution_engine_gaps      16 passed
```

#### ⚠️ P4 는 "되찾음" 이 아니다 — **엔진은 있고 부르는 화면이 없다**

처음에 이 줄을 *"`distribute_declaration.py` + `0105` + 테스트 3"* 으로 적었다. 그건
**존재 검사**지 동작 검사가 아니다([[existence-check-is-not-correctness]]). 같이 돌린
`test/harness/test_distribution_engine_gaps.py` 가 그 사실을 정확히 등재하고 있었다 —
제목이 *"엔진이 **아직 아무 데서도 안 불린다**"* 다.

| 함수 | 부를 사람 |
|---|---|
| `distribute_declaration` | Phase 8 (저작·배포 표면) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| `flag_revised_standards` | `PLAN_32` (OKF 문서 인입 훅) |
| `mark_reached` | §2.2 `P5` — 인앱 알림함 |
| `draft_declaration_from_document` | Phase 8.5 — 🔴 **D-1(기획) 대기** (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |

🥇 **이것은 순서지 결함이 아니다.** 그리고 업무 엔진이 방금 빠져나온 것과 **같은 모양**이다
— 다만 그쪽은 부를 자리가 계획서 `4.6` 안에 이미 있었고, 이쪽은 Phase 8 이 D-1 에 걸려 있다.
공백 센서가 양방향으로 말한다: 호출자가 생기면 *"목록을 지워라"*, 이름이 바뀌면
*"과녁을 잃었다"*.

#### 🔒 `pattern_id` 는 라벨이지 분기가 아니다 — 헷갈리기 쉬워 적어 둔다

`WorkflowBinding.pattern_id` 를 읽는 production 코드는 **검증·직렬화·생성자뿐**이고
엔진 9노드는 그것을 **보지 않는다.** 이는 결함이 아니라 **Q1 결정**(*"P1·P3 을 한 엔진 +
옵션으로"*)의 귀결이다 — 동작을 가르는 것은 라벨이 아니라 선언의 옵션이고, 실제 분기는
`work_plan_expansion.expand()` 가 `recurrence`·`lead_days`·`anchor`·`depends_on` 으로 한다.

⚠️ **부작용 하나**: 분기하는 곳이 없으므로 파생 규칙이 틀려도 **아무것도 깨지지 않는다.**
`test/unit/domain/test_workflow_pattern.py` 9건이 그것을 붙잡는 유일한 장치다.

#### 정리 — 11 패턴을 세 갈래로 읽는다

```
P1·P2·P3          한 엔진 + 선언 옵션   이 계획이 만들거나 넓혔다 · 제품에서 돈다
P4                배포 엔진             이 계획이 만들었다 · 🔴 호출자 0건 (Phase 8 / D-1)
P6·P8·P10·P11     독립 서브시스템        이 계획 이전부터 실재 · 불리고 있다
P7                LAB-01                코드는 있다 · 🔴 실 요율값·노무사 서명 대기
P5 · P9(인과)     부재                   §9 후속 A·D — 명시적 범위 밖
```

⚠️ **`P4` 를 `P6`~`P11` 과 같은 칸에 넣으면 안 된다** — 처음에 그렇게 적었다. 나머지는
이 계획 이전부터 **불리고 있었고**, `P4` 는 이 계획이 **만들었지만 아직 안 불린다.**
같은 ✅ 로 접으면 그 차이가 사라진다.

**11 중 9 가 코드로 실재**하고, 이 계획이 실제로 움직인 것은 `P1`~`P4` 넷이다.

---

### 🔍 `P5`~`P11` 전수 실측 (2026-09-01) — **일곱 중 정정은 둘뿐이었다**

`P1`~`P4`·`P11` 을 고친 뒤 나머지도 같은 방식으로 쟀다. **파일 존재가 아니라 테스트 실행**
으로 확인한다 — `P4` 를 한 번 과장한 것이 바로 존재 검사였다([[existence-check-is-not-correctness]]).

| # | 표가 적은 것 | 실측 | 판정 |
|---|---|---|---|
| P5 | ✕ 통째로 없다 | 공문·설문·법정통지 **0건** (⚠️ "클레임" 매치 둘은 JWT *claims* 오탐) | ✅ **표가 맞다** |
| P6 | ✅ 돈다 | F07 발주 제안 + 근무표 입력·확정 → **44 passed** | ✅ 맞다 (단서 아래) |
| P7 | ✅ LAB-01 이 정본 | **26 passed** — 🔴 그중 readiness 게이트 둘이 *"차단됨"* 을 단언한다 | 🔴 **단서 필요** |
| P8 | ✅ 준비실이 정본 | dossier·MON-03·인용 → **15 passed** | ✅ 맞다 |
| P9 | ◐ 감지는 있고 인과 없다 | **53 passed** · `correlate_incident_signal(s)` = **상관**이지 인과 아님 | ✅ 맞다 |
| P10 | ✅ 돈다 | 승인·outbox 원자성·만료·큐 → **35 passed** | ✅ 맞다 |
| P11 | ◐ POS 가 없다 | **11 passed / 1 skipped** — 코드에 있다 | 🔴 위 정정 |

합계 **184 passed**. 🥇 **다섯은 고칠 것이 없었다** — 없는 정정을 지어내지 않는다.

#### 🔴 `P7` 의 ✅ 는 소유자를 말하지 출시 가능을 말하지 않는다

`test/readiness/test_lab01_calc_accuracy_gate.py` 는 **초록일 때 차단을 뜻한다**:

```
implementation_state : "blocked_on_signoff"
release_claim_allowed: False
```

그 docstring 이 이유를 적어 두었다 — *"산정규칙(5인 면제·§56 휴일 단계·근로자의날 특례)과
요율(장기요양·최저임금) **실값은 노무사 사인오프 후 적재된다**."* 즉 **규칙 구조는 있고 실
요율값이 없다.** `lab01_eligibility_exposure` 도 같은 모양이다.

⚠️ 표의 ✅ 는 *"이 패턴은 LAB-01 이 소유한다"* 로는 참이지만 *"쓸 수 있다"* 로 읽히면
거짓이다. 이 레포가 `test_payment_adapter_is_the_first_code_gap` 에서 이미 적어 둔 규율과
같다 — **공백 등재는 초록이 곧 미준비다.** 🔒 그리고 이 사인오프는 사람의 것이다:
`AGENTS.md` 가 *"코딩 에이전트가 이 사인오프를 대신하거나 readiness 값을 임의로 바꾸면
안 된다"* 고 못박았다.

#### ⚠️ `P6` 는 표가 **정본을 지명하지 않는다**

`P7`(LAB-01)·`P8`(지원사업 준비실)과 달리 `P6` 에는 *"무엇이 정본인가"* 가 없다. 그래서
✅ 를 특정 테스트에 걸 수 없고, 위 44 건은 **그 모양의 흐름들**(직원 발주 제안 → 점주 승인,
근무표 입력 → 확정)이 도는 것을 보인 것이지 *"P6 전부"* 를 잰 것이 아니다.
정정은 아니지만 **다음 사람이 이 ✅ 를 인용할 때 알아야 할 한계**다.

#### 🥇 정리 — 11행 중 6행이 틀렸었다

```
정정됨  P1 P2 P3 P4 P7 P11     (여섯 — 표시는 §1.4 행에, 근거는 §10 에)
맞았음  P5 P6 P8 P9 P10        (다섯 — P6 만 정본 미지명 단서)
```

⚠️ 여섯 중 다섯(`P1`~`P4`·`P11`)이 **과소평가**였고 하나(`P7`)만 **과대평가**였다.
방향이 한쪽으로 쏠린 이유는 열이 **계획 수립 시점 스냅샷**이기 때문이다 — 그 뒤로 구현이
진행되면 표는 자동으로 낡고, 낡는 방향은 대개 *"실제보다 덜 됐다"* 다. `P7` 만 반대인 것은
그것이 **코드가 아니라 사람 서명에 걸린** 유일한 항목이라서다.
