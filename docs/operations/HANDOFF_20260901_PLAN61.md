# 인수인계 — PLAN_61 워크플로 엔진 (2026-09-01)

> 이 문서는 **한 계획서의 진행 상태 기록**이다. 배포 인수인계는
> `HANDOFF_20260819_GCP배포.md` 가 따로 소유한다 — 이 문서는 그것을 대체하지 않는다.
>
> 🔴 **정본 순서**: `PLAN_61 §8 Progress` → `PLAN_00 §1.1` → `PLAN_25 ▶ 현재 포인터`.
> 여기 적힌 것과 어긋나면 **그쪽이 이긴다.** 이 문서는 요약이지 계약이 아니다.

---

## 0. 30초 요약

운영 문서를 **기계가 실행할 수 있는 선언**으로 바꾸는 엔진이 섰고, **제품이 그 엔진을
실제로 켠다.** 등록부(`automation_registry`) 한 줄이 선언을 가리키면 자율 run 이 결속을
얼리고, `/tick` 이 그 run 을 업무 엔진으로 보낸다.

기준 성숙도 **M0~M3** 가 1급 개념이라 **기준이 0인 매장도 M1 로 돈다** — 단정(차단)은 M2
(사람이 한 번 확인)부터다. 그래서 기준 없는 고객에게 fail-closed 하지 않으면서도
근거 없는 판정을 허용하지 않는다.

**남은 것은 전부 사람 대기다.** 코드 쪽 착수 가능한 잔여는 없다.

---

## 1. 지금 어디까지 왔나

### 1.1 Phase 상태 (정본 = `PLAN_61 §8`)

| Phase | 무엇 | 상태 |
|---|---|---|
| 0~7 | 접합부 · 선언 층위 · 스키마 · 엔진 노드 · run 계약 · 근거 평면 · 기준 부트스트랩 · 배포 엔진 | ✅ Complete |
| 8 | 저작·추출·승급 | 🟡 **부분** — `8.5` 만 **D-1 대기** |
| 9 | `/tick` 전환 — 제품이 엔진을 부른다 | ✅ Complete |

⚠️ **Phase 9 는 번호가 순서가 아니다** — 선행은 4·5·6 이고 7·8 과 독립이다.

### 1.2 측정된 사실 (2026-09-01)

```
전체 스위트   6034 passed / 0 failed / 83 skipped (20:46) · PYTEST_EXIT=0
ruff check    통과 (src test)
ruff format   1393 files already formatted
mypy src      514 files, no issues
라이브 /tick  2 passed (test/e2e/test_work_engine_tick_live.py, -m live)
```

🥇 **산술 대조까지 했다**: 직전 6021 → 6034 = 신규 16 − 제거 3, 82 → 83 skipped = `live`
마커 1건. 맞아떨어지므로 **조용히 사라진 테스트가 없다**([[pipe-eats-the-exit-code]] 의
사촌 — `N passed` 줄은 삭제를 알아채는 유일한 신호다).

### 1.3 라이브 `/tick` 을 **컬럼으로** 확인한 값

```
authority=automation · role=platform_service_account · pattern=P1
reason=needs_confirmation · status=completed · model.turn=1
```

같은 표에 `model.turn=0` 인 옛 run 이 남아 있어 **그 단언이 실제로 판별한다**는 것까지
보였다. 브리핑 화면은 잘 저하되므로 *"기다리는 중"* 과 *"백엔드가 깨졌다"* 가 같은
그림이 된다 — 그래서 화면이 아니라 컬럼으로 잰다.

재현:

```bash
DATABASE_URL=postgresql://app:app@127.0.0.1:5433/storeos_dev STOREOS_APP_DSN=postgresql://app:app@127.0.0.1:5433/storeos_dev STOREOS_SERVICE_DSN=postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev OTEL_EXPORTER_OTLP_ENDPOINT= STORE_OS_LIVE_TESTS=1 uv run --env-file .env pytest test/e2e/test_work_engine_tick_live.py -m live
```

### 1.4 마이그레이션

`0106_declaration_shape.sql` 신설. **네 DB 전부에 적용 확인**(`app.f61_declaration_shape`
존재 = 1): `storeos` · `storeos_dev` · `storeos_live` · `storeos_qa`.

⚠️ 보조 DB 는 아무도 자동으로 마이그레이션하지 않는다([[side-db-migrations-go-unapplied]]).
새 마이그레이션을 만들면 셋을 손으로 돌린다.

---

## 2. 🔴 사람 대기 — 코딩 에이전트가 대신하면 안 되는 것

| # | 무엇 | 누구 | 막는 것 |
|---|---|---|---|
| **D-1** | 저작 화면의 **정보구조** | 기획 (황동건) | `PLAN_61` 8.1·8.5 — 유일한 미완 Phase · ⚠️ **배포 엔진(P4)도 여기 묶여 있다**: 엔진은 Phase 7 이 만들었는데 부를 화면이 없어 production 호출자가 **0건**이다(`test_distribution_engine_gaps.py` 가 등재) |
| **D-2** | 법정 게이트의 **값** (숙려기간·통지 횟수·유예기간 일수) | 가맹거래사 | 게이트 평가기 — ⚠️ **현재 비차단**(§3.1) |
| **D-3** | 업종 기본값 카탈로그의 **값** (냉장 몇 ℃ 등) | 도메인 | 구조는 Phase 6 이 만들었다 — 빈 카탈로그면 그 업종은 M0 로 시작 |

🔒 계획서 §3.2 가 D-2 를 *"구조만 만들고 값은 비운다"* 로 정했다. LAB-01 노무사 서명과
같은 결이다 — **readiness 값을 임의로 바꾸거나 숫자를 지어내지 않는다.**

---

## 3. 남은 공백 둘 — 센서로 등재돼 있다

정본 = `test/harness/test_work_engine_context_gaps.py`

### 3.1 게이트 위반 평가기 — **양끝이 다 없다**

첫 등재는 *"평가기가 없다"* 로 적었는데, 전수로 재 보니 그보다 넓었다:

| 조각 | 상태 |
|---|---|
| `WorkGate` 엔티티 · `work_plan_gates` 표(`0099`) | 실재 |
| **쓰는 쪽** | **없다** — `PostgresStandardsWriter.plant` 가 이 표를 안 건드린다 |
| 평가기 | 없다 — `violated` 는 언제나 `()` |
| 실제 행 | **0건** (`storeos_dev`·`storeos_live` 실측) |

🥇 **그래서 `violated=()` 는 지금 결함이 아니라 참이다** — 위반할 게이트가 존재할 수 없다.
첫 등재의 문구(*"법정 게이트가 경고조차 안 뜬다"*)는 **미래형**이었지 현재가 아니었다.

🔒 **진짜 위험은 한쪽만 생기는 것.** Phase 8(저작)이 심는 쪽을 먼저 만들면 그때부터
*"적어 뒀는데 아무 일도 안 일어난다"* 가 되는데 원래 센서는 평가기만 보므로 초록인 채다.
**짝 센서**를 세워 어느 쪽이 먼저 오든 빨개지게 했다.

### 3.2 승인 행 생산자 — **안전한 방향이고, 의도적으로 안 만들었다**

엔진의 `act` 는 승인 행을 **요구만** 한다. 공급자는 읽기 전용(`PostgresRunApprovalRef`)이다.
사람의 결정 없이 승인 행을 만드는 것은 이 레포에서 **가장 굵은 경계**다.

⚠️ 다만 M2 단정이 `FAIL` 을 내는 날 그 집행은 *"승인 대기"* 가 아니라 **아무 일도 안
일어남**으로 보인다([[two-guards-cancel-each-other]]).

### 3.3 안 만든 것 — 배관은 했고 카탈로그는 안 했다

```
만든 것    등록부 행이 선언을 가리키면 결속 run 이 된다        (배관)
안 만든 것 어느 매장이 어떤 주기로 그런 행을 갖는가            (업종별 기본 자동화 카탈로그)
```

후자는 `D-3` 과 같은 결의 **제품 판단**이다.

---

## 4. 이 세션에서 실제로 당한 함정

### 4.1 🔴 "이건 사용자 결정" 이 회피 경로가 됐다 (아홉 번째)

Phase 9 를 닫으며 주기 생산자를 *"어느 권한으로 만들지 정해야 하니 범위 판단"* 으로
미뤘다. 근거로 댄 질문 **둘 다 이미 답이 있었다**:

| 물어야 한다고 적은 것 | 어디에 있었나 |
|---|---|
| 어느 권한으로 만드는가 | `automation_scheduler.py` **머리말** — *"자율 run 은 서비스 주체가 소유해야 하고, 이 경로가 그것이다"* |
| 큐가 통과시키는가 | `run_queue.py` claim 술어 — 특별 취급은 `product_preparation` **하나뿐** |
| 어디에 붙이는가 | 같은 계획서 `4.6` 이 만든 컬럼 둘 (**읽는 쪽만 없었다**) |

⚠️ **앞선 여덟 번과 달리 답이 계획서가 아니라 소스 주석과 SQL 술어에 있었다** —
`grep docs/plans/*.md` 만으로는 안 걸렸을 것이다. 질문이 *"어느 권한/어느 큐/어느 테이블"*
이면 답은 대개 **이미 도는 코드**에 있다.

🥇 판별 질문: *"내가 이 결정을 미루는 이유가 사용자만 아는 사실인가, 아니면 내가 아직
안 읽은 파일인가."*

### 4.2 🔴 RLS 가 세 번째로 같은 자리에서 막았다

`operation_templates_read` 는 `app.f02_has_store_role(store_id, …)` 를 요구하는데 자율
run 의 주체는 platform service account 라 **어떤 매장 역할도 없다.** app 역할로 읽으면
**언제나 0행**이고, 0행은 *"선언이 없다"* 와 글자 하나 다르지 않다.

정의자 권한 함수 하나로 풀되 폭을 셋으로 잘랐다 (`0106`, `app.f61_declaration_shape`):

1. **테넌트를 인자가 아니라 GUC 로 묶는다** — 인자로 받으면 그 함수가 곧 cross-tenant 판독기다
2. **돌려주는 것은 모양 셋뿐** — 항목 라벨·기준 문장은 안 나간다
3. `STABLE` 읽기 전용

### 4.3 4.6 이 만든 칸을 아무도 안 읽고 있었다

마이그레이션 `0100` 이 *"등록부가 capability 대신 워크플로 인스턴스를 가리킬 수 있다"* 고
적어 놓고 **읽는 production 코드가 0건**이었다. 그래서 선언을 가리키도록 등록해도 run 은
도너 그래프로 갔고, 화면상 그것은 정상 실행과 구별되지 않았다.

🥇 **소비자를 만들었으면 생산자를 세라 — 그 반대도.** 양끝을 같은 커밋에서 확인한다.

### 4.4 패턴은 저장하지 않고 파생한다

`WorkflowBinding.pattern_id` 를 담는 컬럼은 **없다**(`operation_templates` 실측).
등록부에 복제하면 선언을 역산 앵커로 고치는 날 등록부만 `P1` 로 남아 **둘이 조용히 갈린다.**

규칙의 출처는 두 곳이 같은 말을 한다 — 계획서 **§2.2 표**와 `work_plan.py` **enum 주석**
(`# 시계 — P1` · `# 목표일 역산 — P3`). `workflow_pattern.py` 는 그것을 옮긴 것이다.
`EVENT` 는 패턴 주석이 없으므로 **기본값이 아니라 거절**이다.

⚠️ **11개 패턴 중 3개만 매핑한다.** 그것이 맞다 — 이 엔진은 P1·P2·P3 을 구현하고
나머지는 `§9 후속` 이 계획 밖으로 뒀다.

🔴 **다만 `§1.4` 패턴 지도의 "현 상태" 열은 낡았다 — `§10` 에 정정을 남겼다(2026-09-01).**
그 열은 **계획 수립 시점 스냅샷**인데 이름이 *현재형*이라 언제까지나 참으로 읽힌다.
가장 위험한 오독은 `P11 외부 인입`을 *"POS 가 없다"* 로 읽는 것이다 — **코드에 있다**
(라우트 3 · 서명 헤더 · 조립 · 테스트 11 passed). 없는 것은 **실 벤더 계약**(`PLAN_02`·
`PLAN_37`)이다. *"없다"* 와 *"안 돈다"* 를 섞으면 다음 사람이 이미 있는 것을 다시 만든다
([[wiring-exists-vs-wiring-runs]]). `P1`~`P4` 도 같은 이유로 낡아 있었다.

### 4.5 라이브 테스트가 **틀린 사유로** 통과한 적이 있다

Phase 9 에서 `provisional=True` 를 빠뜨려 근거가 0건이었는데 테스트는 통과했다 —
*근거 0건(모델 미호출)* 과 *근거 1건(모델 호출)* 이 **같은 종료 사유**(`needs_confirmation`)
를 내기 때문이다. 종료 값에 더해 **일이 실제로 일어난 흔적**(`model.turn` 개수)을 함께
센다. ⚠️ 처음엔 `model_spend_events` 를 봤는데 그 표는 **run 없는 대화 경로 전용**이라
언제나 0행이었다 — 하마터면 반대로 오진할 뻔했다.

같은 이유로 재생 테스트에는 **양성 대조**를 붙였다: 없으면 재겨냥 UPDATE 가 아무 행도
안 바꿔도 *"결속이 얼었다"* 가 참이 된다.

---

## 5. 커밋

| | 무엇 |
|---|---|
| `cdd6f51` | P9 — 제품이 그 엔진을 부른다 (`/tick` 전환) |
| `dc60dfe` | **P4.6 완결** — 등록부가 선언을 가리키면 자율 run 이 결속을 얼린다 |
| `b47c548` | 게이트 공백 짝 센서 |
| `cefd230` | `PLAN_25` 현재 포인터 갱신 |

⚠️ 브랜치는 `demo/cheongsolro9` 다. 작업 트리를 다른 세션과 공유 중일 수 있어
**부분 커밋**(`git commit -F msg -- <경로>`)으로 넣었다.

---

## 6. 어디서부터 읽나

1. `docs/plans/PLAN_61_workflow_engine.md` — **§8 Progress**(상태) → **§10 Notes**(왜 그렇게 했나)
2. `docs/plans/PLAN_25_phase1_wbs.md` — `▶ 현재 포인터` 최상단 블록
3. `test/harness/test_work_engine_context_gaps.py` — 남은 공백 둘이 **단언으로** 적혀 있다
4. `test/integration/test_automation_creates_a_bound_run_pg.py` — 생산자가 무엇을 보장하나
5. `test/e2e/test_work_engine_tick_live.py` — 라이브 관통 두 갈래(손으로 만든 run · 자동화가 만든 run)

🔴 **PLAN_61 밖으로 넘어가려면** `PLAN_00 §1.1` 의 `gate_status=Blocking` 두 행을 먼저
본다 — `PLAN_39`(LAB-01 노무사 서명 + protected production environment/GCP WIF·Secret
Manager) · `PLAN_41`(settlement provider 계약). 그리고 배포는
`HANDOFF_20260819_GCP배포.md` 의 차단 3건이 여전히 선행이다 — 특히
**`.env.bak.20260815` 회전 전 배포 금지.**
