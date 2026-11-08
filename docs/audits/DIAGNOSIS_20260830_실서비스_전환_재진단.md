> 2026-10-29 정리: 종료 고객과 폐쇄 환경의 식별정보를 제거했습니다. 아래 내용은 작성 당시의 기록입니다.

# 실서비스 전환 **재**진단 리포트

**작성일** 2026-08-30 · **대상** `종료된 시연 브랜치` @ `60a50d9`
**기준선** `DIAGNOSIS_20260827_실서비스_전환.md`(초판) — 그 사이 **38 커밋**
**목적** 초판이 세운 전수 목록이 3일 만에 어디까지 닫혔는지, 그리고 **초판이 못 본 자리**가 무엇인지를 다시 확정한다.

---

## 0. 이 문서의 지위

### 0.1 무엇인가 / 무엇이 아닌가

**이다** — 초판과 같은 규칙의 실측 기록이다. 판정마다 `파일:줄` 또는 실행한 명령이 붙는다.
**아니다** — 계획이 아니고, **초판의 대체본도 아니다.** 초판은 그대로 유효하고 이 문서가 그 위에 델타를 얹는다.

🔒 **초판의 규칙을 그대로 이어받는다: 계획서(`docs/plans/*.md`)를 근거로 쓰지 않았다.**
이번에도 그 규칙이 값을 했다 — §4.5 참조. 계획서의 `Status` 줄 넷이 실제 코드보다 뒤처져 있었다.

⚠️ **subagent 를 쓰지 않았다.** 초판은 7개 독립 진단(272KB)을 종합했고, 이 재진단은 **작성자 단독 실측**이다. 표본이 하나라 초판보다 **넓이가 좁다** — §8 에 그 대가를 적었다.

### 0.2 전제 (변동 없음)

사용자 결정 U1~U8 이 그대로 이 진단의 전제다. 특히 **U2**(기획된 모든 기능을 production level)와 **U3**(에이전트는 되도록 쓰기까지)가 §4.4·§5 의 판정 기준이다.

### 0.3 신뢰도 표기 (초판과 동일)

| 표기 | 뜻 |
|---|---|
| ✅ **실측** | 명령을 실행했거나 코드를 열어 확인 |
| 🧪 **런타임 확인** | 실제로 import·조립해 값을 읽음 |
| 📄 **대조 정보** | 문서·주석 기반. 코드로 재확인하지 않음 |
| ❓ **미확인** | 조사 범위 밖 |

---

## 1. 한 장 요약

**초판이 세운 코드 목록(A그룹 14건)은 거의 다 닫혔다.** 14건 중 **12건이 코드 차원에서 종료**, 1건(A1)은 골격만 서고 벤더 결정을 기다리며, 1건(A14)은 절반만 닫혔다(범위 정의는 사람 판단으로 남겼다). 정리 항목 A′ 5건 중 3건도 종료다.

**그런데 초판의 1번 문장 — *"프로덕션에서 프로세스가 뜨지 않는다"* — 은 여전히 참이다.** 막는 자리가 **둘에서 하나로** 줄었고 그 하나가 코드가 아니라 사람 결정(PG 벤더)일 뿐이다. 🔴 그리고 *"prod 조립이 성공한다"* 는 문장은 **아직 한 번도 측정된 적이 없다** — 그 테스트는 `awaiting_impl` 로 자동 skip 되고 있고, 활성 단언은 그 반대(*"결제에서 막힌다"*)를 고정한다.

🥇 **다만 그 "하나" 는 이 재진단이 실제로 재서 확인했다**(§14.0.2·§14.0.3). 벤더를 고르지 않고 **더미 전송만 꽂아** 조립하니 앱이 라우트 **196개**로 완전히 섰다 — 즉 문 뒤에 코드 공백이 더 있는 것이 아니다. 그리고 마커를 떼는 날을 흉내 내니 T1 이 초록으로, 형제 센서가 빨강으로 **설계대로** 뒤집혔다. ⚠️ 그 초록을 T1 이라고 부르면 안 된다 — *"준비됐다"* 가 아니라 *"남은 것이 코드가 아니다"* 만 말한다.

**에이전트는 12 capability 중 2개에서만 돈다**(`exe01`·`mon03`). 🧪 런타임 실측이다. 초판 때는 1개였으므로 늘긴 했지만, U2 의 *"기획된 모든 기능"* 에 비하면 분자가 2다. 나머지 10 중 7 은 애초에 도구가 0개인 결정론 경로이고, 3(`lab01`·`peo01`·`peo02`)은 각각 **다른 이유로** 등재된 제외·대기다.

🔴 **그리고 이번 재진단의 수확은 A그룹이 아니라 그 바깥에서 나왔다.**

| # | 초판이 못 본 것 | 무게 |
|---|---|---|
| **N1** | `backend-tests` CI 가 **2026-08-21 이후 한 번도 초록이 아니다.** 마지막으로 *실제 실행된* CI(08-28)는 **7 failed · 4 errors** 였고, 그 뒤 수정은 CI 가 확인한 적이 없다 | 🔴 이 브랜치의 모든 초록이 *"내 기계에서"* 다 |
| **N2** | 브랜치가 `origin/main` 보다 **4 커밋 뒤처졌고**, 그 4개가 미러 불변식을 **34파일** 위반한다 — 지금 머지하면 빨간 센서를 들여온다 | 🔴 머지 경로가 막혀 있다 |
| **N3** | `test_demo_capture_freshness` 는 `st_mtime` 비교다 — CI 체크아웃에서는 **구조적으로 의미가 없다** | 🟡 머지 게이트의 상시 플레이크 원 |
| **N4** | T1(prod 조립 성공)은 **활성 RED 1건**으로 남아 있다. AGENTS.md 의 *"활성 RED 0개"* 는 낡았다 | 🟡 문서-코드 불일치 |
| **N5** | `PLAN_60` 의 `Status` 줄 4개가 실제 코드보다 뒤처졌다(P1·P2·P5·P6 가 `Pending`/`차단` 인데 실물이 서 있다) | 🟡 다음 사람이 안 한 일로 읽는다 |
| **N6** | `.gitignore` 의 도구-산출물 구간이 **오타 한 글자**로 열려 있다(`.codex-tmp/` vs 실물 `.codex_tmp/`). 79MB + 루트 로그 13개가 미ignore 이고 그중 하나에 **JWT 형태 토큰**이 있다 | 🔴 `.env.bak` 사고와 **같은 모양**의 열린 문 |
| **N7** | CI 잡을 로컬에서 그대로 재현하니 1~3단계는 초록인데 **4단계가 exit 1** 이다. `e199096`(08-29)이 blocking 공백을 하나 더 등재해 지연 허용(정확히 LAB01 둘)이 깨졌다 | ✅ **닫았다** — 4단계를 형제 잡 `release-readiness` 로 분리(§4.7.1). 9/1 에 `pytest` 는 초록, 출시 게이트만 빨갛다 |
| **N8** | `playwright.qa.config.ts` 는 **npm 스크립트가 없어 한 번도 돌지 않았다.** 붙여서 돌리니 첫 실행이 **26 failed — 전부 화면 대비 위반**이고, 원인은 화면별 결함이 아니라 공용 토큰 **두 쌍**이었다 | 🔴 26장이 다른 스위트 전부에서 초록이었다 — `toBeVisible()` 은 대비를 안 본다 |

> 초판은 *"다음 국면의 일은 더 만들기가 아니라 바깥을 닫고 이어 붙이는 것"* 이라 적었다. 3일 뒤 그 문장은 **더 좁아졌다** — 이어 붙일 것은 거의 다 붙었고, 남은 것은 **바깥**(사람 결정 · 외부 자원)과 **검증 경로**(CI · 머지)다.

---

## 2. 규모 델타 ✅

| | 초판 (08-27) | 지금 (08-30) |
|---|---:|---:|
| `main` 대비 커밋 | 148 | **186** |
| `main` 대비 파일 | 795 | **987** |
| diff | +113,137 / −2,330 | **+142,947 / −2,714** |
| `origin/main` 대비 **뒤처짐** | 0 | 🔴 **4** |
| `src/**/*.py` | — | 475 |
| `test/**/test_*.py` | — | 763 |
| 웹 화면(`page.tsx`) | 47 | **47** |
| BFF `route.ts` 파일 | (초판은 *프록시 80/84* 를 셌다 — 다른 단위) | 84 |
| 마이그레이션 | — | 96 |
| `TODO`/`FIXME` (src+web) | 0 | **0** |
| 활성 `awaiting_impl` | 0 | 🔴 **1** |
| `TOOL_SPECS` 도구 실물 | 19 | **31** 🧪 |
| 지시문이 매핑된 capability | 1 (`mon03`) | **2** (`+exe01`) 🧪 |
| `[surface]` 등록 키 | 22 | 24 (그중 **6장이 제품 허브에 승격**) |
| readiness 매니페스트 노드 | — | 49 (passing 46 · blocked 2 · awaiting 1) |
| 게이트 활성화 지도 | 없음 | **12 게이트** |

---

## 3. 초판 §10 전수 목록 — 3일 뒤

### 3.1 A. 코드·배선 14건 → **12 종료 · 1 골격 · 1 절반**

| # | 초판이 적은 것 | 지금 | 근거 |
|---|---|---|---|
| **A1** | 실 `PaymentGatewayPort` 어댑터 | 🟡 **골격 완료 · 벤더 대기** | `drivers/payment_gateway.py` 에 `BillingKeyPaymentGateway` + `BillingKeyTransport` 프로토콜. 🔴 `VENDOR_TRANSPORTS = {}`(`:218`) — **비어 있는 것이 곧 판정**이고, `composition.py:990` 이 prod 에서 *무엇이 없는지 말하며* 죽는다 |
| **A2** | `deep_agent_runtime` 주입 | ✅ **요구를 걷었다** | `composition.py:4203-4217`. 조사는 tick **밖**에서 돈다(`timeout` 24h > run lease 1h). 자리를 비우지 않고 `test/unit/deploy/test_dossier_worker_entrypoint.py` 가 대신 지킨다 |
| **A3** | `mon03`/`exe01` run 트리거 | ✅ **배선** | `build_product_workflow_gateway()` → `api/main.py:346`. 막던 것은 경로 부재가 아니라 **manifest·라우트·예산 3층**이었고 셋 다 공급자가 생겼다 |
| **A4** | `AutomationEventWorker` 스케줄 | ✅ **종료** | `runtime/automation_scheduler.py` + `scripts/workers/run_automation_scheduler.py` + 배포 `AUTOMATION_JOB` |
| **A5** | `ToolExecutionRegistry` 6종 결선 | ✅ **종료** | `composition.py:3519 build_agent_kernel_tools` → `kernel_tools_for=` (`:3669`). `Container.kernel_tools` + `kernel_middleware` 가 **짝으로** 온다 |
| **A6** | `mcp_*`·`sandbox_execute` 결선 | ✅ **종료(런타임 조건부)** | 같은 자리. 런타임이 없으면 **광고하지 않는다** — 모델이 없는 도구를 계속 고르지 않게 |
| **A7** | `retrieve_*` 의 쓰는 쪽 | ✅ **종료** | `agents/persistence/observation_refresh.py`(production writer) + 배포 `OBSERVATION_JOB`. 전신인 *공백 등재* 센서가 빨개지며 스스로 교체를 지시했다 |
| **A8** | `[surface]` 갇힌 기능 승격 | ✅ **종료** | `web/lib/deep-surfaces.ts` — 6장(`labor`·`monitoring`·`forecast`·`franchise`·`social`·`location`)을 **BFF 네임스페이스 규칙**으로 `/ops`·`/store` 허브에 건다. 정적 라우트를 만들지 않아 섀도잉을 피했다 |
| **A9** | `notification_deliveries` 소비자 | ✅ **종료 — 설계 판정 ⓑ** | 알림은 **원천이 아니라 부속**이다. `api/manager.py:1652` 의 `LEFT JOIN LATERAL` 이 브리핑 카드에 문구만 얹어 중복이 원리적으로 불가능하다. `target_ref` 절이 행위자 격리를 한다 |
| **A10** | OKF 인입·파기 Cloud Run Job | ✅ **종료** | 배포에 `OKF_INGEST_JOB`·`OKF_PURGE_JOB`(+`GRANTS_INGEST_JOB`) 이 등재되고 Scheduler 까지 붙는다 |
| **A11** | 실명한 보안 센서 | ✅ **종료** | `test/unit/api/test_app_hardening.py` — `app.openapi()` ∪ 라우터 재귀 |
| **A12** | LAB-01 화면(S11) | ✅ **종료** | `deep-surfaces` 의 `labor` — 백엔드·BFF·화면이 다 있었고 **문이 없었던 것**이 맞았다 |
| **A13** | GRO-01 리뷰 웹훅 | ✅ **종료** | `api/review_webhooks.py` + `main.py:734` 마운트. 미설정 시 503 fail-closed |
| **A14** | `-m security` 범위 공백 | 🟡 **절반** | `test/harness/test_security_gate_scope.py` 가 **줄어드는 것**을 막는다. 🔒 *"무엇이 출시 보안 게이트인가"* 는 **스캐너가 정할 일이 아니라고 명시적으로 남겼다** — 사람 판단 |

### 3.2 A′. 정리 5건 → 3 종료

| # | 지금 | 비고 |
|---|---|---|
| A′1 | ✅ `web/.next-broken/` 삭제 (3.45GB · 32,415 항목) | ⚠️ 다만 `web/.next` 가 **다시 3.0GB** 다. 미추적 빌드 캐시라 무해하지만 디스크 압박은 돌아왔다 |
| A′2 | ✅ `playwright.capture.config.ts` 삭제 | 이관 때 `deviceScaleFactor: 2` 손실을 먼저 복구했다. 남은 config 5개는 **전부** `test_e2e_suite_registry.py` 에 등재 |
| A′3 | ⏸ 브랜드 되돌림 | Q2 미결. `종료 고객` 문자열은 web 소스 **11파일** |
| A′4 | ⏸ 중복 2쌍 | 사전 부채 |
| A′5 | ⏸ 81개 모듈 판정 | 사전 부채 |

### 3.3 B. 외부 인프라 → 🔴 **초판의 분류가 두 건 틀렸다**

| # | 초판 | 재판정 |
|---|---|---|
| **B1** (MCP 서버) | *"prod 기동을 막는다 — 서버 목록이 비면 파싱에서 거부"* | 🔴 **틀렸다.** MCP 매니페스트는 **검수 산출물**이지 살아 있는 서비스가 아니다. `test_prod_assembly.py:_mcp_manifest()` 가 GCP 없이 레포 안에서 만들어 통과시킨다. 막는 것은 *도구 실행*이지 *조립*이 아니다 |
| **B2** (샌드박스) | 상동 | 🔴 **상동.** `_sandbox_profiles()` 가 격리 프로필로 조립을 통과시킨다 |
| B3 (kp-db GCE) | 미배포 | 변동 없음 |
| B4 (Langfuse) | 미배포 | 변동 없음. 부재는 조립을 죽이지 않는다(T2 가 단언) |
| B5 (Scheduler) | 미배포 | 워크플로에는 등재됨(§3.1 A4·A10) — 실행은 GCP 대기 |
| B6 (WIF·Secret Manager) | 미배포 | 변동 없음 |

🥇 **재분류의 진짜 함의 — prod 조립은 "차단 두 곳" 짜리 문제가 아니었다.** 실측하면
`composition.py` 한 파일에만 `APP_ENV=prod requires …` 로 죽는 자리가 **32곳**이다.
초판이 지목한 둘은 그중 **코드로만 풀리는** 둘이었고, 나머지는 값·자원 게이트다.
`test_prod_assembly.py` 의 머리말이 그것을 이미 적고 있었다 — *"실제로 돌려 보니 그 둘
**앞에** 설정 게이트가 일곱 개 있었고, 그중 둘(MCP·샌드박스)은 GCP 의존으로 분류돼
있었는데 아니었다."* 🔒 **읽어서는 안 보이고 돌려야 보인다**는 것이 이 자리의 교훈이다.

⚠️ **ID 충돌 주의**: 초판의 **B1 = MCP 서버**인데 `PLAN_60`·게이트 지도의 **B1 = 결제 PG 벤더**다. 같은 기호가 두 문서에서 다른 것을 가리킨다 — 인용할 때 반드시 출처를 밝혀야 한다.

### 3.4 C. 시크릿 — 🔴 **목록 자체가 틀려 있었다**

초판은 C그룹을 *"값만 채우면 되는 것"* 으로 분류했다. 그런데 런타임 시크릿 이름이 **네 곳**에 있고 **넷이 완벽히 일치했는데, 넷 중 어느 것도 조립이 실제로 요구하는 것에서 나오지 않았다.** 4개가 빠져 있었다(`AT_REST_KEY`·`STOREOS_PHONE_HASH_PEPPER`·`NAVER_CLIENT_ID`/`_SECRET`) — 그대로 배포하면 컨테이너가 **부팅에 실패**한다.

🔒 넷째 변을 `test/unit/deploy/test_deploy_covers_prod_requirements.py` 가 채운다. 보려면 목록을 읽는 것이 아니라 **소비자에서 역추적**해야 했다([[sync-list-cannot-count-itself]]).

### 3.5 D. 사람 결정 10건 → **변동 0**

| # | 항목 | 상태 |
|---|---|---|
| D1 | LAB-01 Ed25519 서명 2건 | 🔴 그대로. readiness 2 노드가 `blocked_on_signoff` · `release_claim_allowed=false` |
| D2 | `.env.bak.20260815` 키 폐기 | 🔴 그대로. **`HEAD` 와 `origin/main` 양쪽에 추적 중**. `test_no_secret_files_tracked.py:_KNOWN_TRACKED` 가 예외로 등재 |
| D3 | PG 벤더 | 🔴 그대로 — 사용자가 *"벤더는 나중에 정하고"* 로 명시 이연(2026-08-30) |
| D4~D10 | 카카오·네이버·POS·PIPA·세무·runbook·정산 | 변동 없음 (D4 는 U6 로 **닫는 쪽**으로 결정됨) |

---

## 4. 🔴 초판이 못 본 자리 — 이번에 드러난 것

### 4.1 N1 — `backend-tests` 는 **9일째 초록이 아니다** ✅

```
backend-tests 전 이력 (종료된 시연 브랜치)
  2026-08-30 03:20  failure    60a50d9   ← 3~5초. 분 소진
  2026-08-29 00:12  failure    ad720b3
  2026-08-29 00:10  failure    9a5edab
  2026-08-28 23:54  failure    af9d67e
  2026-08-28 23:38  failure    e199096
  2026-08-28 23:06  failure    9953576   ← 20분 32초. 실제로 돌았다
  2026-08-27 15:23  failure    f1e2f28
  2026-08-21 07:49  success    51a3b7c   ← 마지막 초록
```

🔴 **마지막으로 *끝까지 돈* CI 는 초록이 아니었다.** `9953576` 의 결과:

```
7 failed, 5173 passed, 27 skipped, 9 warnings, 4 errors in 1232.64s
```

| 실패 | 성격 |
|---|---|
| `test_prod_assembly.py` **4 ERROR** | `.venv/Scripts/python.exe` 하드코딩 — Linux 러너에 `Scripts/` 가 없다. ✅ **고쳐졌다**(`sys.executable`) |
| `test_business_date_single_source` | `web/lib/display-date.ts` 가 서울 영업일을 두 번째로 만든다 |
| `test_contract_enum_label_parity` | 웹이 스키마에 없는 역할 3종을 번역 — 죽은 분기 |
| `test_policy_vocabulary_parity` ×2 | `ESCALATION_ROLE_LABEL` 사전을 못 찾음 |
| `test_readiness_manifest` | 마커 수집과 매니페스트 불일치 |
| `test_demo_capture_freshness` | §4.3 참조 |
| `test_qa_screen_manifest` | `'재고·발주'` vs `'재고 · 발주'` — 공백 하나 |

이 7건은 그 뒤 `01fbdec`·`f65c509` 에서 손댔고 **로컬에서는 지금 전부 초록이다**(§9.1). **그런데 CI 가 그 수정을 확인한 적이 없다** — 이후 실행은 전부 3~5초 만에 죽었기 때문이다(GitHub Actions 분 2,000/2,000 소진, 2026-09-01 초기화).

🥇 **그래서 이 브랜치의 어떤 초록도 지금은 *"내 기계에서"* 라는 진술이다.** 초판 §12-1 이 *"CI 는 2회만 돌았다"* 로 적었던 것이 3일 만에 **더 나빠졌다** — 돌기는 더 돌았는데 **한 번도 초록이 아니었다.**

⚠️ 그리고 `e2e` 잡은 같은 `9953576` 에서 **성공**했다. 잡별로 상태가 갈리므로 *"CI 가 빨갛다"* 를 하나로 말하면 안 된다.

### 4.2 N2 — `origin/main` 과 발산했고, 머지하면 **빨간 센서를 들여온다** ✅

초판 때 이 브랜치는 `main` 을 완전히 포함했다(`HEAD..main = 0`). 지금은:

```
origin/main..HEAD = 175      HEAD..origin/main = 4
```

`origin/main` 이 앞선 4 커밋:

```
5ab62e5 Revert "docs(biz): storemanager 폴더에만 있던 사업문서를 repo로 편입"
8ad6c74 docs(biz): storemanager 폴더에만 있던 사업문서를 repo로 편입
5ff98b3 chore(claude): infra-loop 7개 skill을 프로젝트 스킬로 복원
e551066 Merge pull request #36 …
```

🔴 **`5ff98b3` 이 미러 불변식을 깨뜨린다.** 실측:

```
origin/main 의 .claude/{agents,commands,skills} ∖ .codex/prompts/… = 34 파일
  skills/infra-build/SKILL.md
  skills/infra-build/assets/modules/README.md
  … (infra-build·infra-context·infra-harvest·infra-ops·infra-orchestrator·infra-spec·infra-verify)
반대 방향 = 0
```

`test/harness/test_harness_selfcheck.py:117 test_claude_codex_mirror_tree_parity` 는 `_MIRRORED_SUBDIRS = ("agents","commands","skills")` 의 **상대경로 집합 동일 + 바이트 동일**을 요구한다. 즉 **`origin/main` 은 지금 그 센서에 대해 빨갛다.**

⚠️ **그런데 아무도 그것을 못 봤다** — main 의 CI 도 2026-08-29 이후 전부 3~5초 만에 죽고 있다. 센서는 있는데 그것을 돌리는 게이트가 죽어서 위반이 **조용하다**. 이 레포가 여러 번 기록한 모양이다([[red-gate-hides-defects]]).

🥇 **처방은 미러를 맞추는 것이지 센서를 완화하는 것이 아니다.** `.codex/prompts/skills/infra-*` 7종을 같은 상대경로·같은 바이트로 넣거나, 두 skill 묶음을 함께 내리거나 — 어느 쪽이든 **결정**이고, 결정 없이 머지하면 머지한 사람이 남의 빨강을 물려받는다.

### 4.3 N3 — `test_demo_capture_freshness` 는 CI 에서 **구조적으로 의미가 없다** ✅

```python
# test/unit/test_demo_capture_freshness.py:91
def _shell_mtime() -> float:
    return max((_ROOT / path).stat().st_mtime for path in _SHELL_SOURCES)
```

의도는 옳다 — *"셸보다 오래된 그림은 그 셸로 찍힌 것일 수 없다"*. 그리고 이 센서는 실제 결함(2026-08-25 마진 화면 재설계 후 낡은 캡처)을 잡으라고 만들어졌다.

🔴 **그러나 `st_mtime` 은 git 이 보존하지 않는다.** CI 의 fresh checkout 은 모든 파일에 **체크아웃 시각**을 찍고, 그 순서는 임의다. 그래서 이 단언은 CI 에서 *제품 상태*가 아니라 *파일 기록 순서*를 재고, 결과는 **동전 던지기**다. 실제로 08-28 CI 에서 실패했다.

⚠️ 증상이 원인을 안 닮는다 — 실패 메시지는 *"시연 캡처가 현재 셸보다 오래됐다"* 라고 **제품 결함처럼** 말한다.

🔒 이것은 센서를 끄자는 말이 아니다. 로컬에서는 정확히 제 일을 한다. **머지 게이트에서 무엇을 재는지가 다를 뿐**이고, 그 구별이 지금 코드 어디에도 적혀 있지 않다.

### 4.4 N4 — T1 은 **아직 측정된 적이 없다** ✅

```python
# test/readiness/test_prod_assembly.py:409
@pytest.mark.awaiting_impl("PLAN_60 P1.4 — 실 결제 어댑터 골격 (A1 이 유일한 잔여 코드 공백)")
def test_prod_assembly_succeeds_with_reviewed_artifacts(probes) -> None:
```

`awaiting_impl` 은 **자동 skip** 이다. 즉 *"`APP_ENV=prod` 로 앱이 조립된다"* 는 문장은 **한 번도 초록이었던 적이 없다.** 지금 활성인 것은 그 반대를 고정하는 `test_payment_adapter_is_the_first_code_gap` — *"조립이 `PAYMENT_GATEWAY_VENDOR` 에서 막힌다"* 다.

🥇 **이 설계 자체는 옳다.** 결제 공백 등재는 *"조립이 실패한다"* 를 단언하므로 **초록이 곧 미준비**이고, 그래서 매니페스트가 `release_claim_allowed: false` 로 갈라 둔다. 게이트가 자기 반대를 증거로 쓰지 못하게 한 것이다.

🔴 **그런데 문서가 낡았다.** `AGENTS.md` 는 *"백엔드 활성 RED 스텁은 2026-08-15 기준 0개"* 라고 적는다. 실측하면 **1개**이고, 그 1개가 하필 이 제품의 종착점이다.

### 4.5 N5 — 계획서의 `Status` 가 실물보다 뒤처졌다 ✅

| `PLAN_60` | 문서가 말하는 것 | 코드가 말하는 것 |
|---|---|---|
| P1 | `Pending` | P1.3(A2 완화)·P1.4(A1 골격)·P1.5(대조군) 실물 존재 |
| P2 | 🔴 `차단 — 다른 세션의 미커밋 작업이 상류에 있다` | P2.4~P2.7 이 커밋돼 있다(`4dd4096`) |
| P5 | `Pending` | P5.1·P5.2·P5.3 커밋 완료(`d924143`·`6400307`·`66a1c77`) |
| P6 | `Pending` | P6.1(deep-surfaces)·P6.6 실물 존재 |

⚠️ 이것이 초판이 *"계획서를 근거로 쓰지 않는다"* 고 정한 이유의 **정확한 재현**이다. 다만 방향이 반대다 — 이번엔 계획서가 실제보다 **덜** 했다고 말한다. 어느 방향이든 다음 사람의 판단을 틀리게 만든다([[self-reported-progress-slips-one-step]]).

### 4.6 N6 — `.gitignore` 의 마지막 열거 구간이 **실물 셋 중 둘을 이미 놓치고 있다** ✅

지금 `git status` 의 `??` 는 이렇다. **하나도 ignore 되지 않는다**(`git check-ignore` 실판정):

| 미추적 실물 | 크기 | ignore? |
|---|---|---|
| `.codex-docx-work/` | 69 MB | ❌ |
| `.codex_tmp/` | 9.6 MB | ❌ |
| 루트 `*.log` 13개 | 334 KB | ❌ |

🔴 **원인은 규칙 위반이 아니라 규칙 부재다 — 그리고 그 부재가 오타 한 글자다.**
`.gitignore:45-47` 의 *"도구가 남기는 작업 디렉터리"* 는 `.codex-tmp/`(**하이픈**) 한 줄인데
디스크의 실물은 `.codex_tmp/`(**밑줄**)과 `.codex-docx-work/` 다. 이름을 한 글자 바꾸면
통과하는 규칙 — `.env.bak.20260815` 이 실제 키 15개를 `origin/main` 에 올린 그 경로와
**같은 모양**이다.

🥇 **같은 파일이 그 교훈을 이미 두 번 적어 놨다.** 36–40행(Playwright 산출물)과
61–64행(시크릿)이 각각 *"열거가 아니라 **포괄**로 막는다"* 고 선언하고 그 옆에
[[sync-list-cannot-count-itself]] 까지 달아 뒀다. 세 번째 구간만 아직 열거로 남아 있고,
그 구간이 지금 **셋 중 둘을 놓치고 있다.**

⚠️ **`*.log` 규칙은 아예 없다.** 추적 중인 `.log` 는 **0건**이라 아직 사고는 아니다 —
초판 §A′ 도 그 0건을 확인했고 그 확인은 옳았다. 하지만 그것은 **상태에 대한 진술**이지
규칙이 아니다([[prose-rule-is-not-a-guard]]). `git add -A` 한 번이 상태를 바꾼다.

🔴 그리고 그 로그가 비어 있지 않다 — `cap3.log` 에 **JWT 형태 토큰 1건**이 있다
(값은 읽지 않고 패턴별 개수만 셌다: `eyJ…` 1 · `SECRET` 1 · DSN 0 · `sk-` 0).

🔒 **초판이 이 자리를 못 본 이유가 분명하다.** 초판 §A′ 는 *"추적 중인 산출물"* 을
전수했다 — 즉 `git ls-files` 를 봤다. 이 결함은 `git ls-files` 에 **정의상 나타나지 않는다.**
아직 안 들어왔기 때문이다. 들어오는 문을 보려면 `git check-ignore` 를 물어야 한다.

### 4.7 N7 — 🔴 **9/1 에 분이 복구돼도 `backend-tests` 는 빨갛다** ✅

N1 은 *"CI 가 9일째 안 돌았다"* 였다. 그래서 CI 잡을 로컬에서 **CI 의 env 그대로**
재현했더니(§9.2), 1~3단계는 전부 초록인데 **4단계가 exit 1** 이다.

```
[4/4] check_readiness_manifest.py --defer-external-approvals-to-production
READINESS_FRESH_FAIL
  failures: lab01_calc_accuracy · lab01_eligibility_exposure
            · prod_assembly_from_reviewed_artifacts
```

🔒 **실증 — 원인은 셋째 하나다.** 그 항목만 뺀 매니페스트 사본으로 같은 명령을 돌리면
`READINESS_TECHNICAL_PASS_EXTERNAL_APPROVAL_DEFERRED` · **exit 0** 이다.

**왜 그 하나가 게이트를 뒤집나.** CI 의 지연 허용은 의도적으로 좁다 —
`only_external_approvals_pending()` 은 실패 집합이 **정확히 LAB01 둘**일 때만 참이고,
`test_technical_ci_defers_only_exact_external_lab_approvals` 가 그 좁음을 이미
고정하고 있다(제3의 실패가 끼면 거짓). 그런데 `e199096`(**08-29**, A2 종료)이
blocking `awaiting_impl` 항목을 **하나 더** 등재했다 — T1 이다.

⚠️ **두 결정 각각은 옳고, 그 상호작용만 아무도 안 봤다.** 예외를 좁게 둔 것도 옳고
(넓히면 *초록이 곧 미준비*), 공백을 blocking 으로 등재한 것도 옳다(AGENTS.md 가 그
이유를 적어 뒀다). `PLAN_60` 도 커밋 메시지도 4단계를 **한 번도 언급하지 않는다.**

🥇 **그리고 그것을 알려 줄 게이트가 이미 죽어 있었다.** 분 소진으로 CI 가 08-28 이후
실행되지 않았으므로, 08-29 의 커밋이 CI 를 빨갛게 만든 사실이 **어디에도 나타나지
않았다** — [[red-gate-hides-defects]] 가 N1 위에 한 겹 더 쌓인 모양이다.

**P0 에 주는 의미**: *"CI 재부착"* 은 9/1 에 분이 돌아오는 것만으로 끝나지 않는다.
그날 `backend-tests` 는 **빨갛게 뜬다.** 선택지는 셋이고 **셋 다 정책 판단**이다:

| | 무엇 | 대가 |
|---|---|---|
| ⓐ | 그대로 둔다 — 출시 게이트니까 미준비면 빨간 게 맞다 | `backend-tests` 가 머지 게이트로는 무의미해진다. 이 레포가 **세 번** 고친 *"빨간 게 깨진 건지 안 돈 건지 모르는"* 모양 |
| ⓑ | 4단계를 **별도 잡**으로 분리 (`quality`/`pytest` 를 나눈 것과 같은 처방) | 잡 하나가 늘어 kp-db 빌드·PG 서비스가 한 벌 더 — **분이 유한하다** |
| ⓒ | 지연 허용을 등재된 코드 공백까지 넓힌다 | 🔴 *초록이 곧 미준비*. 권하지 않는다 |

🔒 **나는 게이트를 건드리지 않았다.** 대신 그 사실을 **센서로 등재**했다 —
`test_readiness_manifest.py::test_todays_blocking_gaps_make_the_technical_ci_gate_red`
가 오늘의 blocking 공백 셋을 고정하고, 벤더가 정해지거나 서명이 들어오면 **빨개지며**
*"이제 4단계가 초록일 수 있다"* 를 말한다([[register-gaps-as-sensors]]).

### 4.7.1 ✅ 결정 — **ⓑ 를 골랐다** (사용자, 2026-08-30)

4단계를 형제 잡 **`release-readiness`** 로 떼어냈다. 2026-08-18 에 `quality` 를 떼어낸
것과 **같은 처방이고 같은 이유**다 — 잡 결과 하나가 두 질문에 답하고 있었다.

| | 전 | 후 |
|---|---|---|
| `pytest` 잡 | 5,600여 건 초록인데 **꼬리 한 스텝** 때문에 빨강 | 초록 = *"코드가 건강하다"* |
| 출시 게이트 | 그 빨강에 섞여 안 보인다 | `release-readiness` 빨강 = *"출시 준비가 아니다"* |

🔒 **게이트를 무르게 한 것이 아니다.** 지연 허용은 **넓히지 않았고**(ⓒ 기각),
`backend-deploy.yml` 은 워크플로 **전체**를 `uses:` 로 부르므로 배포는 여전히 막힌다.
바뀐 것은 두 문장을 **따로 읽을 수 있게** 된 것뿐이다.

💰 **분 비용은 작다.** 체커는 PG·kp-db·pnpm 이 필요 없다 — DB env 를 전부 걷어내고
돌려서 확인했다(같은 `READINESS_FRESH_FAIL` · 같은 공백 셋 · exit 1). 새 잡은
checkout + `uv sync` + 아티팩트 다운로드뿐이다.

⚠️ **이 분리의 유일한 조용한 실패 모드는 입력을 흘리는 것이다.** 아티팩트 이름이
어긋나도 잡은 빨갛게 뜨는데, 그 빨강이 *"출시 미준비"* 와 구별되지 않는다 — 막으려던
병이 한 겹 안쪽에서 재발하는 모양이다. 그래서 업로드는 `if-no-files-found: error` 이고
센서가 **생산 이름 == 소비 이름**을 단언한다.

🥇 센서는 `test_ci_gate_placement.py::test_the_release_gate_is_a_sibling_job_not_a_trailing_step`
이고 **뮤테이션 5/5 CAUGHT** 다(꼬리로 되돌리기 · 아티팩트 이름 어긋내기 · `needs` 삭제 ·
체커 무력화 · 업로드 이름 바꾸기). 🔒 그 과정에서 앵커 3개가 0건으로 나왔는데 원인은
**이 파일이 CRLF** 라는 것이었다 — `cat -A` 는 `$` 만 보여 줘서 LF 라고 답했다
([[crlf-breaks-byte-level-anchors]] 가 경고한 그대로, 확인용 도구가 반대 결론을 준다).

---

## 5. 에이전트는 지금 무엇을 하나 — 🧪 런타임 실측

```
TOOL_SPECS            31 개
CAPABILITY_CATALOG    12 개
지시문 매핑            2 개 — exe01, mon03
```

| capability | 도구 | 판정 |
|---|---|---|
| **exe01** | `state_query` `check_manual_submission` `propose_manual` `notify_in_app` **`agent_execute`** | ✅ **에이전트가 돈다 · 쓰기 열림**(U3). `agent_execute` 는 `allowed_capabilities=("exe01",)` 로 좁혀져 있다 |
| **mon03** | `grant_api_fetch` `draft_grant_match` `okf_search` `okf_view` `state_query` `mcp_search` `mcp_notify` `sandbox_execute` `propose_x` | ✅ 돈다. `mcp_*`·`sandbox_execute` 는 런타임 부재로 **광고되지 않는다** |
| lab01 | `state_query` `review_labor_calculation` `notify_in_app` | ⛔ 지시문 없음 — **노무사 Ed25519 게이트**(D1). 계약을 바꾸면 검수 대상이 바뀐다 |
| peo01 | `state_query` `okf_search` `okf_view` `schedule_validate` `propose_schedule` `schedule_confirm` | ⛔ **영원히 제외** — F03 확정은 결정론 경로가 소유 |
| peo02 | `state_query` `notify_attendance` `notify_in_app` `notify_send_staff` | 🟡 **다음 차례로 등재**(`_STAGED_NEXT`) |
| exe02·gro01·gro03·inc01·int01·int02·mon02 | (0개) | ⛔ 결정론 경로 소유 — §5.1 참조 |

### 5.1 U2 를 숫자로 — **12 기획 → 5 실행가능 선언 → 2 실제 실행** 🧪

`capability_catalog` 의 `readiness_requirements` 가 그 계단을 스스로 말한다:

| 단계 | 개수 | 누가 강제하나 |
|---|---:|---|
| 기획된 capability | 12 | `CAPABILITY_CATALOG` |
| **실행가능 선언** (`runtime_artifact` + `active_sensor`) | **5** — `exe01` `lab01` `mon03` `peo01` `peo02` | `runtime/artifacts.py:281` 이 그 둘이 없는 capability 의 run 을 **거부**한다 |
| 나머지 | 7 — `exe02` `gro01` `gro03` `inc01` `int01` `int02` `mon02` | 전부 `*_domain_green` + `*_runtime_sensor_pending` |
| **실제로 도는 것** (지시문 매핑) | **2** — `exe01` `mon03` | `agents/instructions.py` |

🥇 **초판 §6.2 의 판정 — *"도구 0개 7종은 미완성이 아니다"* — 은 절반만 맞았다.**
그 7종은 도메인이 초록이고 결정론 경로가 소유하는 것이 맞지만, 카탈로그는 그것을
*"완성"* 이라 부르지 않는다 — **`runtime_sensor_pending`** 이라고 부른다. 두 문장은
U2(*"기획된 모든 기능을 production level"*)에 대해 **다른 답**을 준다.

⚠️ 그리고 그 문자열은 **카탈로그 밖에 소비자가 0건**이다(실측). 즉 `*_runtime_sensor_pending`
자체는 아무것도 막지 않는다 — 막는 것은 **`runtime_artifact`·`active_sensor` 의 부재**이고,
`pending` 은 사람이 읽는 라벨이다. 게이트처럼 생겼지만 게이트가 아니다.

**쓰기 도구 판정표**(`test/harness/test_agent_write_openings.py`) — 목록을 손으로 적지 않고 **차집합으로 유도**한다:

| 도구 | 판정 |
|---|---|
| `agent_execute` | **OPEN** — 승인 행만 만들고 효과는 점주 승인 뒤 outbox 가 낸다 |
| `notify_in_app` | **OPEN** — U8 인앱 경로 |
| `sandbox_execute` | GATED — B2 |
| `mcp_notify` | GATED — MCP 매니페스트. 🔴 계획서 표에 **없던 도구**였다 |
| `commit_grant` · `notify_send` · `notify_send_staff` · `schedule_confirm` | **도달 집합에 나타나면 안 됨**(U6·U7·U8·결정론 소유) |

---

## 6. 종착점 T1·T2·T3

| | 상태 | 근거 |
|---|---|---|
| **T1** prod 조립 성공 | 🔴 **미측정**(awaiting_impl skip) · 잔여 차단 = **PG 벤더 1건** — 🥇 그 *"1건"* 은 이제 추론이 아니라 **측정**이다(더미 전송을 꽂으면 조립 성공 · 라우트 196) | §4.4 · **§14.0.2** |
| **T2** 외부 부재 시 동작 | ✅ 센서 | `test/readiness/test_external_absence_matrix.py` — MCP·샌드박스 부재는 조립을 **거부**, 트레이스 싱크 부재는 **거부하지 않고 readiness 가 보고** |
| **T3** 게이트 활성화 지도 | ✅ 센서 · **12 게이트** | `test/harness/test_gate_activation_map.py` — 게이트마다 담당 센서가 ① 실재 ② 그 게이트를 언급 ③ 실패 메시지에 다음 행동 |

**12 게이트**: B1 결제 벤더 · B2 샌드박스 · MCP 매니페스트 · 트레이스 싱크 · Langfuse 실험 스케줄러 · 리뷰 인입(✅ 닫힘) · U6 카카오(의도적 폐쇄) · U7 자동제출(의도적 폐쇄) · 도너 미도달 모듈 · LAB-01 서명 · 배포 시크릿 값 주입 · 추적된 시크릿 파일 폐기.

---

## 7. 이 재진단이 실제로 돌린 것

| 스위트 | 결과 |
|---|---|
| `uv run pytest` (전체) | ✅ **5,579 passed · 67 skipped · 0 failed** (21m36s · `PYTEST_EXIT=0`) |
| §4.1 의 CI 실패 7건 재실행 | ✅ **56 passed · 1 skipped**(그 1 skip 이 T1) — §9.1 |
| `pnpm typecheck` | ✅ **0 errors** (web + e2e tsconfig) |
| `pnpm --dir web test:unit` | ✅ **2,102 passed · 5 skipped** (수정 후 재측정, +6 = 새 회귀 테스트) |
| `node --test web/lib/e2e-mock.test.mjs` | ✅ **7 pass** |
| `pnpm run e2e:test` | ✅ **227 passed** (1.6m · `E2E_EXIT=0`) — §11.5 |
| **`pnpm run e2e:live`** | 🔴 **61 중 1 failed → 제품 결함** → 수정 후 ✅ **61 passed** (2.4m · `LIVE_EXIT=0`) — §11.6 |
| `test/harness` (웹 소스를 읽는 센서) | ✅ **468 passed** (수정 후) |
| **`pnpm run e2e:demo`** | 🔴 **결함 6자리** → 수정 후 ✅ **255 passed** — §11.9 |
| **`pnpm run e2e:rehearsal`** | 🔴 하네스 1자리(컨테이너 이름 박제) → 수정 후 ✅ **11 passed** — §11.11 |
| **`pnpm run e2e:qa`** (신규 스크립트) | 🔴 **83 passed · 26 failed — 전부 a11y 대비** → 수정 후 ✅ **109 passed** (1.8m · `QA_EXIT=0` · 위반 0건 · Traceback 0 · 5xx 0) — §13 |
| **CI `pytest` 잡 로컬 재현** (kp-db 기동 + CI env 그대로) | 🔴 **1~3단계 초록 · 4단계 exit 1** — 5,621 passed · 26 skipped · 22m26s · 커버리지 89.6% · security 720 · readiness 56 — §9.2 · §4.7 |
| **CI `quality` 잡 로컬 재현** | ✅ `uv lock --check` · `ruff format --check` (1,298) · `mypy src` (475) 전부 통과 — §9.2 |
| CI (GitHub 러너에서 실제 실행) | ❌ **불가** — Actions 분 소진(2026-09-01 초기화) |

🔒 **돌리지 않은 것을 초록이라 적지 않는다.** 그리고 `e2e:live` 는 종료 코드만 보지 않고 `[WebServer]` 로그의 `Traceback`·5xx 를 함께 셌다 — 이 레포가 *"40 passed 인데 서버가 296번 500"* 을 겪은 자리다.

---

## 8. 이 재진단이 틀렸을 수 있는 자리

1. 🔴 **표본이 하나다.** 초판은 7개 독립 진단의 교차대조로 **틀린 주장 5건**을 걸러냈다. 이 문서에는 그 장치가 없다 — 작성자 오류가 그대로 남는다.
2. ✅ ~~**웹 E2E 5종을 하나도 안 돌렸다.**~~ → **`e2e:test` 는 돌렸다**(227 passed, §11.5). A8·A12 는 이제 브라우저 검증이다.
   ✅ ~~**나머지 넷은 여전히 안 돌렸다.**~~ → **`e2e:live` 도 돌렸다**(61 passed, §11.6). 그것이 유일하게 실 백엔드를 관통하므로 *"BFF 프록시가 실제로 돈다"* 는 이제 **확인됐다** — 그리고 그 실행이 제품 결함 F09 를 하나 드러냈다.
   ⚠️ **여전히 안 돌린 셋: `e2e:demo` · `e2e:rehearsal` · `playwright.qa`.** 앞의 둘은 데모 시드를 전제하고 마지막은 npm 스크립트가 없다.
3. **A9 의 ⓑ 판정은 SQL 을 읽은 것**이다. `test/integration/test_briefing_agent_notification_pg.py` 는 실재하고 전체 pytest 안에서 초록이지만, 그 파일을 따로 열어 무엇을 단언하는지 읽지는 않았다.
4. **런타임 실측(§5)은 import 시점의 정적 카탈로그**다. 실제 run 에서 모델이 받는 도구 목록은 테넌트 `allowed_tools` 로 더 좁아진다 — 그 교집합은 재지 않았다.
5. **B1·B2 재분류(§3.3)는 `test_prod_assembly.py` 의 더미 산출물 기준**이다. *"모양이 유효한 매니페스트로 조립이 성립한다"* 는 *"실제 MCP 서버 없이 운영된다"* 가 아니다 — 그 프로세스는 첫 MCP 호출에서 죽는다.
6. **N3 의 `st_mtime` 판정은 코드 읽기**다. CI 체크아웃이 실제로 어떤 mtime 을 남기는지 러너에서 확인하지 않았다.
7. **GCP 미확인** — 초판과 동일(사용자 확인으로 종결).
8. **작업 트리가 여전히 공유 중**이다. 이 문서의 코드 인용은 **읽은 시점**의 상태다.
   ✅ ~~미추적 잔재 14건~~ → 그 잔재를 조사한 것이 **N6** 이 됐다(§4.6). 이제 `??` 는 사용자 문서 하나뿐이다. ⚠️ 다만 **ignore 했을 뿐 지우지 않았다** — 디스크에는 그대로 있다.
9. **N7 의 4단계 판정은 로컬 실행**이다(§9.2). 명령·플래그·매니페스트는 CI 와 동일하지만 러너는 Linux·깨끗한 체크아웃이다. junit 노드 ID 매핑이 플랫폼에 따라 달라질 여지는 확인하지 않았다 — 다만 실패 3건의 **원인**(blocking 공백 셋)은 매니페스트에서 직접 읽은 것이라 플랫폼과 무관하다.

---

## 9. 측정 부록 — 전체 pytest

```
5579 passed, 67 skipped, 9 warnings in 1296.42s (0:21:36)
PYTEST_EXIT=0
```

🔒 **clean full run 이다.** 스위트가 도는 동안 `src/`·`test/` 를 만지지 않았고([[edits-during-a-running-suite]]), 시작 전에 다른 pytest 세션이 없음을 확인했다.
⚠️ `-q` 를 더하지 않았고 파이프로 받지도 않았다 — `N passed` 줄과 종료코드를 둘 다 남겼다.

### 9.1 §4.1 의 CI 실패 7건 — 로컬은 전부 초록 ✅

```
pytest test/harness/test_business_date_single_source.py \
       test/harness/test_contract_enum_label_parity.py \
       test/harness/test_policy_vocabulary_parity.py \
       test/readiness/test_readiness_manifest.py \
       test/unit/test_demo_capture_freshness.py \
       test/unit/test_qa_screen_manifest.py \
       test/readiness/test_prod_assembly.py -rs

56 passed, 1 skipped in 27.90s
SKIPPED [1] test_prod_assembly.py:409: awaiting_impl RED stub
```

🥇 **그 1 skip 이 정확히 T1 이다**(§4.4). 즉 *"이 스위트가 초록"* 과 *"prod 조립이 성공한다"* 는 **같은 문장이 아니다.**

🔴 **그리고 이 56 passed 는 CI 에 대해 아무것도 증명하지 않는다.** `test_demo_capture_freshness` 는 `st_mtime` 을 재므로(§4.3) 로컬 초록이 러너의 결과를 예측하지 못한다. 나머지 6건은 소스를 고친 것이라 고쳐졌다고 볼 근거가 있지만, **확인은 2026-09-01 이후의 CI 가 한다.**

### 9.2 🔴 CI 잡 전체를 **CI 의 env 그대로** 재현했다 ✅

§9.1 은 *"확인은 9/1 이후의 CI 가 한다"* 로 끝났다. 그 문장을 좁히려고, CI 가 못 도는
동안 **CI 가 하는 일을 로컬에서 그대로** 했다. 분을 한 푼도 쓰지 않는다.

**환경을 CI 와 맞췄다** — 그전까지 이 자리가 사각지대였다:

| CI 가 주는 것 | 로컬에서 한 것 |
|---|---|
| `services: postgres:16` @ 5433 | 이미 떠 있는 `storeos-test-pg` |
| kp-db 이미지 빌드 후 `docker run` | 같은 이미지(`storeos/kp-db:ci`)로 컨테이너 기동 — **`age 1.5.0` · `vector 0.8.3` · `kp_app` 역할 확인** |
| `STOREOS_REQUIRE_PG=1` · `STOREOS_REQUIRE_BFF_PG=1` | 동일 (skip → **fail** 승격) |
| `KP_DATABASE_URL` · `KP_APP_DATABASE_URL` | 동일 |

🥇 **이것이 왜 중요한가 — 내 이전 초록에는 그 테스트들이 없었다.** 로컬은 5432 가 비어
있어 KP/AGE 경로가 **조용히 skip** 됐다. 숫자가 그것을 보여 준다:

| | 이전 clean full run (§7) | 이번 CI 재현 |
|---:|---:|---:|
| passed | 5,579 | **5,621** |
| skipped | 67 | **26** |
| 합계 | 5,646 | 5,647 |

🥇 **skip 이 41건 줄었다** — 그만큼이 *"안 깨졌다"* 가 아니라 **"돈 적이 없다"** 였다.
⚠️ 합계가 1 다른 것은 두 측정이 **다른 커밋**이기 때문이다(그 사이 F09 수정·미러 복구가 들어갔다). 판단 근거는 합계가 아니라 **skip 감소분**이다.

**4단계 결과** (CI 의 순서·플래그 그대로):

| # | 명령 | 결과 |
|---|---|---|
| 1 | `pytest --cov=src --cov-report=term` | ✅ **5,621 passed · 26 skipped** · 22:26 · 커버리지 **89.6%** (41,373 stmt / 4,312 miss) |
| 2 | `pytest -m security` | ✅ **720 passed** · 2:22 |
| 3 | `pytest -m readiness --junitxml=…` | ✅ **56 passed · 1 skipped** (그 1 = T1) |
| 4 | `check_readiness_manifest.py --defer-external-approvals-to-production` | 🔴 **exit 1** — §4.7 |

⚠️ **`quality` 잡도 따로 재현했다**: `uv lock --check` ✅ · `ruff format --check src test scripts` ✅ (1,298 파일) · `mypy src` ✅ (475 파일) · `ruff check .` 은 249건이 나오지만 **전부 미추적 `.codex-docx-work/`** 라 CI 체크아웃에는 존재하지 않는다(N6 으로 이제 ignore 된다).

🔒 **그래도 이것이 CI 를 대신하지는 않는다.** 러너는 Linux·깨끗한 체크아웃이고 여기는
Windows·오염된 작업 트리다. 특히 §4.3 이 지적한 `st_mtime` 계열은 **원리적으로**
로컬이 예측할 수 없다(그래서 §11.1 에서 git 시각으로 옮겼다). 이 절이 좁히는 것은
*"돌면 어디서 멈추는가"* 이지 *"러너에서 초록인가"* 가 아니다.

## 10. 다음 한 걸음 — 지목이지 권고가 아니다

이 문서는 계획이 아니므로 순서를 정하지 않는다. 다만 **다른 것에 종속되지 않고 지금 할 수 있는 것**과 **사람만 할 수 있는 것**을 갈라 둔다.

**코드로 지금 할 수 있는 것**
- ✅ **N2 — 닫았다** (§11.7). 🔒 처음엔 *"머지가 선행이라 공유 트리를 건드린다"* 로 미뤘는데, **머지 없이 닫을 수 있었다.**
- ✅ **N3 — 닫았다** (§11).
- ✅ **N4·N5 — 닫았다** (§11).
- ✅ **§8-2 — 닫았다.** `e2e:test` 227 passed(§11.5) + `e2e:live` **61 passed**(§11.6). 🥇 그 과정에서 **제품 결함 1건**이 나왔고 고쳤다 — 직원 사고 접수가 매장당 1건만 되던 것.
- ✅ **N6 — 닫았다** (§11.8). 열거를 포괄로 바꾸고 센서 4건 + 뮤테이션 2회.
- 🟡 **N7 — 절반만 닫았다** (§4.7). 사실은 **센서로 등재**했지만, 게이트를 어떻게 할지는 아래 사람 몫이다.
- ✅ **남은 스위트 셋 — 전부 돌렸다** (§12·§13). `e2e:demo` **255 passed**(결함 6자리 수정), `e2e:rehearsal` **11 passed**(하네스 1자리), `e2e:qa` 는 **스크립트를 만들어** 돌렸고 **26 failed → a11y 위반 0건**.
- 🔴 **N8 — 닫았다** (§13). 화면 26장이 사실 공용 토큰 **두 쌍**이었다.

**사람만 할 수 있는 것** (코딩 에이전트가 대신하면 안 되는 것)

| | 무엇 | 왜 사람인가 |
|---|---|---|
| D1 | LAB-01 Ed25519 서명 2건 | 노무 전문가가 maker 와 **독립적으로** 승인해야 한다. 대신 서명하거나 readiness 값을 바꾸면 게이트가 무의미해진다 |
| D2 | `.env.bak.20260815` 키 **폐기·재발급** | `git rm` 은 폐기가 아니다. 히스토리에 남은 15개가 여전히 유효하다 — **배포 전 회전** |
| D3 | 결제 PG 벤더 | 사용자가 명시 이연(2026-08-30). T1 이 여기 걸려 있다 |
| A14 | *"무엇이 출시 보안 게이트인가"* 의 범위 | 스캐너가 정할 일이 아니다 |
| **N7** | 위 ⓐ·ⓑ·ⓒ 중 무엇 | 유한한 Actions 분을 쓰는 선택이자 *"CI 초록"* 의 의미를 정하는 출시 정책 |
| — | Actions 분 (2,000/2,000, 9/1 초기화) | 유료 전환·self-hosted 러너는 비용 결정 |

---

## 11. 이 재진단이 **고친 것** (2026-08-30)

진단은 계획이 아니지만, *"지금 할 수 있고 다른 것에 종속되지 않는"* 셋은 여기서 닫았다. 🔒 셋 다 **P0 의 목적**(*"이후 모든 초록이 '내 기계에서' 라는 진술이 되지 않게"*)에 직결된다 — 9/1 에 CI 가 돌아왔을 때 **제품과 무관한 이유로 빨개지지 않도록** 하는 일이다.

### 11.1 N3 — 캡처 신선도 판정을 git 시각으로 옮겼다

`test/unit/test_demo_capture_freshness.py`

| 무엇 | 왜 |
|---|---|
| `_content_time(path)` 신설 — **git 이 기록한 커밋 시각** | `st_mtime` 은 checkout 이 덮어쓴다. 러너에서는 *제품 상태*가 아니라 *파일 기록 순서*를 재고 결과가 동전 던지기가 된다 |
| 미커밋 수정은 `max(커밋, mtime)` | 커밋 시각만 보면 로컬 편집 중에 조용히 통과해 **신호가 한 걸음 늦는다** |
| `_stale_against()` 로 판정을 **한 함수에** 모음 | 양성 대조가 판정을 복제하면 대조가 아니다 — 복제본은 원본이 썩어도 초록이다([[existence-check-is-not-correctness]]) |
| `encoding="utf-8"` 을 못박음 | 기본값이 로케일이라 Windows 에서 cp949 가 되고, 이 레포 경로의 한글에 **디코딩 예외로 죽었다**(실측) |
| 🔒 **양성 대조 ④ 신설** — `test_the_verdict_reads_git_time_not_mtime` | mtime 회귀는 **로컬에서 멀쩡히 돌아간다.** 빨개지는 곳은 CI 뿐이고 거기서도 매번은 아니라, 사람이 알아채기 전에 *"플레이크"* 로 분류될 자리다 |

🧪 **뮤테이션 1회**: `_content_time` 을 `st_mtime` 으로 되돌리자 **1 failed** → 원복 후 **6 passed**(바이트 동일 확인). 새 대조가 실제로 발화한다.

### 11.2 N4 — `AGENTS.md` · `TESTING.md` 의 *"활성 RED 0개"*

둘 다 **2026-08-15 기준 0개**라고 적고 있었다. 실측은 **1개**이고 그것이 T1 이다. 숫자만 고치지 않고 **왜 그 1건이 특별한지**를 함께 적었다 — *"조립이 성공한다"* 가 자동 skip 이라 한 번도 초록이 아니었다는 사실, 그리고 활성 단언이 그 반대라는 것.

### 11.3 N5 — `PLAN_60` 의 `Status` 4줄

| | 고치기 전 | 고친 뒤 |
|---|---|---|
| P1 | `Pending` | 🔵 P1.1~P1.5 완료 · 잔여는 **B1** |
| P2 | 🔴 `차단 — 다른 세션의 미커밋 작업` | ✅ 완료 — 그 작업은 `01fbdec` 로 커밋됐다 |
| P5 | `Pending` | ✅ P5.1·P5.2·P5.3 완료 |
| P6 | `Pending` | 🔵 8건 완료 · P6.3 은 `[~]` |
| P7.5 | `[~] clean 은 아니다` | ✅ **오늘 clean 으로 다시 쟀다** (5,579/67/0) |

🔒 **차단 기록을 지우지 않았다.** P2 의 옛 차단 사유는 `<details>` 없이 그대로 두고 Status 줄에서 해소를 밝혔다 — 왜 한때 멈췄는지가 다음 사람에게 필요하다.

### 11.4 검증

```
ruff check · ruff format --check   ✅
pytest test/harness test/unit/test_demo_capture_freshness.py test/readiness
  → 507 passed, 1 skipped (2m04s)
```

그 1 skip 이 T1 이다 — §9.1 과 같은 이유다.

### 11.5 §8-2 — 웹 E2E 를 돌렸다 (A8·A12 브라우저 검증)

```
E2E_MOCK=1 E2E_TEST_SECRET=local-only E2E_USER_EMAIL=e2e@local.test pnpm run e2e:test
227 passed (1.6m)   E2E_EXIT=0
```

🔒 **돌리기 전에 `:3000`·`:3100`·`:3200` 이 비었는지 먼저 봤다.** 로컬은
`reuseExistingServer: !CI` 라 떠 있는 것을 **무엇이든 채택**하고, 재사용 경로는
`webServer.env` 의 `.env.local` 차단을 통째로 건너뛴다 — 그러면 실패가 제품 결함처럼
생긴다([[재사용된 dev 서버가 방어를 우회한다]]). `web/.next` 도 `dev/` 뿐이었다.

**§3.1 의 소스 읽기 판정 둘이 브라우저 증거로 승급했다:**

| 무엇 | 어디 |
|---|---|
| **A8** — 6장이 두 허브에서 **실제로 눌린다**(존재 + `href` + 클릭 → `/labor` 도착) | `e2e/tests/deep-surfaces.spec.ts` 3건 |
| **A8·A12** — 6장 전부가 **대비**를 통과한다 | `readable-surfaces.spec.ts` — `/labor`(144) · `/monitoring`~`/location`(171~175) |
| **A12** — `/labor` 의 내용이 **잘려 사라지지 않는다** | 같은 파일(187) |

🥇 **그 spec 이 스스로 이유를 적고 있다**: 유닛 센서(`deep-surfaces.test.ts` 10건)는
레지스트리가 정합한지만 보므로 **아무도 렌더하지 않아도 전부 통과한다.** 6장이 오래
숨어 있던 이유와 같은 모양이라([[readers-without-a-writer]]) 브라우저가 필요했다.

⚠️ **그리고 이것이 실 백엔드를 증명하지는 않는다.** `E2E_MOCK=1` 은 fixture 경로다 —
BFF 프록시가 실제로 도는지는 `e2e:live` 가 답한다(§11.6).

### 11.6 🔴 `e2e:live` 를 돌렸고, **제품 결함이 하나 나왔다**

§8-2 의 잔여였던 실 백엔드 관통도 돌렸다. 먼저 **선행 조건에서 함정을 하나 확인했다**:

```
storeos_live: model_spend_events 없음 · 166 테이블   ← 5 뒤처짐
storeos      : 있음 · 171 테이블
```

🔴 `storeos_live` 는 **아무도 마이그레이션하지 않는다**(`storeos` 는 `pg_migrated` 가 한다).
그대로 돌렸다면 서버가 `UndefinedColumn` 을 쏟으면서 스위트는 초록이었을 것이다
([[graceful-degradation-hides-a-500]]). 먼저 migrate 했다(`applied=1 skipped=95`).

**첫 실행: 60 passed · 1 failed.** 그 1건이 진짜였다.

| | |
|---|---|
| 실패 | `14-cases-and-incidents.spec.ts:75` — 직원이 접수한 사고가 점주 목록을 거쳐 상세로 열린다 |
| 화면 | `접수했습니다` 가 안 뜨고 폼에 머문다 |
| 서버 | `POST /api/redacted-summaries 201` → `POST /api/incidents` **409** |

**원인 — `[[one-field-two-questions]]` 의 교과서적 재현이다.**

`web/lib/incident-intake.ts:171` 이 모든 직원 접수에 **상수** `'staff_report:web'` 을
`sourceRef` 로 보낸다. 그 필드의 주석은 그것을 *"어느 경로로 들어왔나"* 로 설명한다.
그런데 저장소는 같은 필드를 **사건 식별자**로 쓴다:

```sql
-- migration 0058
UNIQUE (tenant_id, store_id, source_ref)
```
```python
# incident_repository.py:392 create()
#   같은 source_ref + 같은 타입·요약  → 기존 건을 돌려준다 (멱등 재시도)
#   같은 source_ref + 다른 타입·요약  → IncidentConflict → 409
```

⇒ **매장당 직원 사고 접수가 평생 1건이다.** 두 번째부터 409 이고, 그 409 는
`intakeOutcome` 의 어느 갈래(403·503·422·400)에도 안 걸려 **`failed` 로 접힌다** —
화면은 이유 없이 폼에 머문다. 급한 사고를 적던 사람에게 가장 나쁜 실패 모양이다.

🥇 **왜 이제야 보였나.** 상수는 **첫 접수에서 항상 성공**한다. 유닛 테스트는
`expect(body.sourceRef).toBe('staff_report:web')` 로 그 상수를 **고정하고 있었고**,
fixture E2E 는 실 DB 제약을 타지 않는다. 두 번째 접수를 실 Postgres 로 시도하는 경로가
**`e2e:live` 하나뿐**이었다.

**고친 방식** — 난수가 아니라 **직전 호출이 만든 요약 참조에서 파생**한다:

```ts
export function staffReportRef(summaryRef: string): string  // 'redacted:X' → 'staff_report:web/X'
```

🔒 그래야 **재시도가 멱등**이다(같은 요약 → 같은 ref → 서버가 기존 건을 돌려준다).
난수였다면 재시도가 사고를 둘로 만든다 — 그 UNIQUE 가 원래 하려던 일을 되살린 것이다.
회귀 테스트 6건을 붙였다(서로 다름 · 재시도 동일 · 경로 유지 · 저장소 CHECK 형식 + 그
패턴의 **양성 대조** · 접두사 없는 참조).

⚠️ **그리고 이 결함이 두 번째 사실을 가리고 있었다**: `scripts/e2e/reset_live_e2e.py` 는
사고를 치우지 않는다. 상수 ref 였을 때는 그것이 *"어제 남긴 행 때문에 오늘 못 돈다"*
([[suite-writes-block-its-own-rerun]])로 **보였다.** 파생 ref 로 바꾸면 그 의존이
사라진다 — 리셋을 늘리지 않고 닫혔다.

**재실행 (수정 후)**

```
61 passed (2.4m)   LIVE_EXIT=0
  ok 61  직원이 접수한 사고가 점주 목록을 거쳐 상세로 열린다 (2.5s)
Traceback 0 · 5xx 0
```

🔒 **종료 코드만 보지 않았다** — `[WebServer]` 로그의 `Traceback`·`5xx` 를 함께 셌다.
`e2e:live` 는 잘 저하되는 화면 때문에 **초록이면서 서버가 296번 죽은** 전례가 있다.

⚠️ **로그 신호가 하나 남아 있다** — `checkpoint retention sweep failed …: UndefinedTable`.
확인해 보니 `storeos_live` 에 `checkpoints`·`checkpoint_writes` 가 **없다**. 배포에는
전용 Job(*"Initialize LangGraph checkpointer schema and tenant RLS"*)이 그것을 만들므로
**제품 결함이 아니라 로컬 환경 공백**이다. 다만 그 뜻은 *"체크포인트 보존 스윕이 로컬에서
한 번도 실행된 적 없다"* 이므로 초록으로 세지 않는다.

**사람만 할 수 있는 것 (변동 없음)**
- D3 PG 벤더 → A1 → T1 (사용자가 명시 이연)
- D1 LAB-01 Ed25519 서명 2건
- D2 `.env.bak.20260815` 키 폐기·재발급
- A14 의 나머지 절반 — *"무엇이 출시 보안 게이트인가"*
- 초판 §12.2 의 다섯 중 넷(성능·백업·장애·이관) — 범위 판단. 🔒 비용은 **회계만 닫혔고 집행은 여전히 0곳**이며, 그 부재는 `test_cost_still_blocks_nothing` 이 등재하고 있다.
- GitHub Actions 분 (2026-09-01 초기화) — 그전까지 CI 는 판정 도구가 아니다.

### 11.7 N2 — 미러를 맞췄다. **머지 없이**

처음 판단은 *"고치려면 `origin/main` 머지가 선행이고 그것은 공유 작업 트리를 건드린다"*
였다. 🔴 **그 판단이 틀렸다.** 머지하지 않고도 같은 바이트를 가져올 수 있다:

```python
blob = git show origin/main:<path>        # 머지 없이 blob 만 읽는다
→ .claude/skills/infra-*/…  와  .codex/prompts/skills/infra-*/…  양쪽에 동일 바이트
```

`.claude` 34 + `.codex/prompts` 34 = **68파일**. 결과:

| | 전 | 후 |
|---|---:|---:|
| `.claude` 에만 있는 파일 | 34 | **0** |
| `.codex` 에만 있는 파일 | 0 | **0** |
| `git diff origin/main -- .claude/skills` | — | **빈 출력** = 바이트 동일 |

🥇 **마지막 줄이 요점이다.** 우리 쪽이 main 과 **바이트 동일**이므로 나중 머지가
충돌 없이 지나가고, 그때 미러가 이미 맞아 있다. 즉 이 커밋은 불변식을 복구하면서
**머지 경로도 함께 연다.**

🔒 **이것을 범위 결정으로 보지 않은 이유**: `AGENTS.md` 가 처방을 명시한다 —
*"한쪽을 추가/수정/삭제하면 다른 쪽도 **같은 경로로** 반영한다."* main 의 커밋
(`5ff98b3 infra-loop 7개 skill을 프로젝트 스킬로 복원`)이 한쪽을 추가했으므로,
다른 쪽을 채우는 것은 결정이 아니라 **규칙의 이행**이다. 반대 선택(양쪽에서 내리기)은
남의 의도를 되돌리는 것이라 그쪽이야말로 결정이다.

⚠️ **`git show origin/main:<path>` 를 Git-Bash 에서 직접 쓰면 안 된다** (실측).
MSYS 가 그것을 경로로 보고 `origin\main;…` 로 바꿔 `unknown revision` 이 난다.
그리고 `>` 리다이렉션은 **먼저 파일을 비우므로** 빈 파일 68개가 남았다
([[open-w-truncates-before-write]] 의 사촌). 파이썬 `subprocess` 로 다시 했다.

**검증**: `test_harness_selfcheck.py` 8 passed(미러 트리 parity + 바이트 동일) ·
`pytest test/harness` **468 passed**.

🥇 **그런데 위 표는 전부 *이 브랜치*에 대한 것이다** — *"머지 경로도 함께 연다"* 는 아직
추론이었다. 그래서 **머지 결과 트리를 직접 만들어** 확인했다(실제 머지는 하지 않는다):

| 확인 | 결과 |
|---|---|
| `git merge-tree --write-tree origin/main HEAD` | ✅ **충돌 0** (exit 0) |
| `git diff HEAD origin/main -- .claude/skills` | ✅ **빈 출력** = 바이트 동일 |
| 머지 트리의 `.claude/skills` | **43 파일** |
| 머지 트리의 `.codex/prompts/skills` | **43 파일** — 🥇 **머지 후에도 parity** |

⚠️ **`HEAD...origin/main`(세 점)으로 보면 34 파일이 다르게 보인다.** 그것은 *"main 이
분기 후 무엇을 했나"* 이지 *"두 트리가 다른가"* 가 아니다 — 이미 같은 바이트를 가져와도
그 목록은 줄지 않는다. 두 점(`HEAD origin/main`)으로 물어야 트리 비교다.


### 11.8 N6 — `.gitignore` 의 열린 문을 닫았다

`.gitignore` 의 도구-산출물 구간이 열거였고, 그 열거가 이미 **실물 셋 중 둘**을 놓치고
있었다(§4.6). 같은 파일이 그 교훈을 두 번 적어 둔 뒤였으므로 처방은 그 두 곳과 같다 —
**열거를 포괄로 바꾼다.**

| 전 | 후 | 왜 |
|---|---|---|
| `.codex-tmp/` (한 줄) | `.codex-*/` · `.codex_*/` | 실물은 `.codex_tmp/`(밑줄)·`.codex-docx-work/` 였다. 글자 하나로 통과했다 |
| (없음) | `*.log` | 규칙이 없었다. 추적 0건은 **상태**이지 규칙이 아니다 |

**실판정 검증** (`git check-ignore --no-index` — 패턴을 눈으로 읽어 추측하지 않는다):

| 경로 | 판정 |
|---|---|
| `.codex-docx-work/` · `.codex_tmp/` · `.codex-tmp/` | IGNORED |
| `api.log` · `cap3.log` · `web/x.log` | IGNORED |
| `.codex/prompts/skills/infra-ops/SKILL.md` | **추적 유지** (두 패턴 어디에도 안 걸린다) |

⚠️ **지우지 않고 ignore 했다.** 작업 트리는 다른 세션과 공유되고([[working-tree-is-not-mine-alone]])
그 로그들을 누가 보고 있을 수 있다. 닫으려던 것은 *디스크*가 아니라 **git 으로 들어오는 문**이다.

🔒 **남은 `??` 는 사용자 문서 하나뿐**(`LiteLLM_AI_Gateway_…docx`). 산출물이 아니므로
ignore 하지도 지우지도 않았다 — 그것을 어떻게 할지는 내 판단이 아니다.

**센서** — `test/security/test_no_secret_files_tracked.py` 에 4건을 더했다(같은 파일이
소유한다. 새 파일을 만들면 *"들어오면 안 되는 파일"* 의 주인이 둘이 되어 이 항목이
고치려는 열거 문제를 그대로 재생산한다).

| 테스트 | 무엇을 |
|---|---|
| `test_no_log_file_is_tracked` | 추적된 `.log` 0건 |
| `test_gitignore_blocks_logs_and_tool_scratch` | 들어오는 **문** — `git ls-files` 에는 정의상 안 보이는 결함 |
| `test_ignore_patterns_do_not_swallow_mirrored_assets` | 🔒 양성 대조 — 패턴이 **너무 넓지 않은지** |
| `test_the_probe_can_actually_fail` | 판정기 자체가 고장이 아닌지 |

**뮤테이션 2회** (저장 바이트에서 복원 · 복원 후 바이트 동일 확인 — [[mutation-instrument-lies]]):

| 죽인 것 | 발화 | 판정 |
|---|---|---|
| `.codex-*/` · `.codex_*/` · `*.log` 세 줄 주석 처리 | `test_gitignore_blocks_logs_and_tool_scratch` **1건만** | 좁은 규칙 → 좁은 발화. 건강한 모양 |
| 두 줄을 `.codex*/` 하나로 "간단히" 합침 | `test_ignore_patterns_do_not_swallow_mirrored_assets` **1건만** | 🥇 앞 테스트는 **그대로 초록**이었다 — 대조가 없었으면 이 변경이 미러 자산 2개를 조용히 ignore 시키고도 통과했다 |

🥇 **두 번째 뮤테이션이 이 묶음의 값이다.** `.codex*/` 는 누구나 시도할 "정리" 인데,
그것이 `.codex/prompts/skills/…` 를 삼켜 미러 불변식 센서를 실명시킨다
([[refactor-blinds-the-sensor]] 의 gitignore 판). 주 테스트는 그것을 볼 수 없다.

### 11.9 §10 의 마지막 🔴 — `e2e:demo` 를 돌렸고 **여섯 자리가 나왔다**

§10 은 *"남은 스위트 셋"* 을 마지막 🔴 로 남겼다. 그중 `e2e:demo` 를 돌렸다.

🔴 **먼저, 그 스위트는 돌 수 있는 상태가 아니었다.** `storeos_dev` 는 **테이블 0개**였다.
벽이 넷이었고 **넷 다 증상이 원인을 안 닮았다** — 순서는 이제 `AGENTS.md` §A 에 있다:

| 벽 | 화면·로그가 말한 것 | 진짜 원인 |
|---|---|---|
| ① 미마이그레이션 | — | `storeos_dev` 는 **아무도 안 한다**(pytest 의 `storeos` 만 자동) |
| ② 체크포인터 미설치 | `/tick 500` · *"자동 처리 중 0"* | `relation "checkpoints" does not exist` — §D 에 그 명령이 없었다 |
| ③ `--env-file .env` | `platform service identity is unavailable` | `.env` 의 **hosted DSN** 이 이긴다. 진짜 원인은 `except Exception` 이 지운다 |
| ④ 실패한 run 잔여 | `살아 있는 run 이 이미 있다` | [[suite-writes-block-its-own-rerun]] → `reset_demo_runs.py` |

**그리고 결함 여섯.** AGENTS.md 표는 이 스위트를 *"19건 빨강"* 으로 적어 뒀는데 실제는
**6 failed · 248 passed** 였다(그 사이 재설계 수정으로 줄었다). 여섯을 갈라 보면:

| # | 종류 | 실체 |
|---|---|---|
| 1 | 🔴 **하네스 — 한 실행 안에서** | 테스트 #52(`05` › campaigns)가 만든 케이스 2건이 브리핑 3건 상한을 밀어 테스트 #80(`06` 기한 지남)을 죽였다 |
| 2 | 낡은 등재 | 등재 없이 표가 자랐다(`TABLE_ROUTES` 의 **반대 방향** 단언이 잡았다) |
| 3·4 | 🔴 **클래스가 두 질문에 답했다** | `DeepSurfaceLinks` 가 `.ops-area` 를 *모양* 때문에 빌려 썼는데 spec 둘은 그것을 *정체성*으로 셌다 → 3 대신 4 |
| 5·6 | 🔴 **제품 결함** | `캠페인 기회 검토 필요` 는 매장마다 하나씩 생기는 정상 자료인데 접근 이름이 **제목뿐**이라 `/today`·`/notifications` 에서 겹쳤다 |

🥇 **1번이 이 실행의 값이다 — 그리고 그 함정은 이미 문서화돼 있었다.** `06` 의 주석이
*"`05-no-jargon` 이 캠페인 라우트를 등재하면 **같은 함정이 그쪽으로 옮겨간다.** 되살릴
때는 상태 리셋을 함께 만들어야 한다"* 고 적어 뒀는데, `4836764`(08-27)가 등재만 하고
짝을 만들지 않았다. `e2e:demo` 는 CI 에 없으므로 **사흘 동안 조용했다.**

⚠️ 실패 문구가 *"기한이 지난 항목이 없다 — 시드를 다시 돌려라"* 라 **시드 결함처럼**
읽혔다. 시드는 옳았다.

**고친 방식** — 리셋으로는 못 고친다(리셋은 실행 *사이*만 지킨다). **순서**로 고쳤다:

| 자리 | 무엇 |
|---|---|
| `e2e/demo/jargon.ts` (신규) | 은어·UUID 검사 **본체**. 두 벌로 갈라지면 한쪽만 고쳐진다 |
| `harness.ts` | `SELF_CORRUPTING_ROUTES` — 목록의 **단일 소유자**. `06` 도 이제 여기를 본다 |
| `14-self-corrupting-routes.spec.ts` (신규) | 더럽히는 라우트를 **맨 뒤**에서 본다 + 목록이 비면 빨개지는 등재 단언 |
| `web/app/ops/page.tsx` | `data-ops-area` — 정체성과 모양을 가른다 |
| `web/lib/inbox-item.ts` | `caseAccessibleName` · `storeDisplayName` — 접근 이름과 매장 표시의 단일 소유자 |

🔒 **5·6 의 수정이 `00-preflight` 를 깨뜨렸다** — `getByRole('link', {name, exact: true})`
가 제목만 맞히고 있었는데 접근 이름이 `제목 — 매장` 이 됐다. 그 실패는 *"시연 시드가
없다"* 로 읽혔다(**원인과 정반대**). 접근 이름은 접근성 요구에 따라 계속 자라므로,
존재를 묻는 단언을 **표의 행**으로 옮겼다.

**검증** (같은 커밋·같은 DB, 세 번 돌렸다):

| 실행 | 결과 |
|---|---|
| 1차 | 🔴 **6 failed · 248 passed** |
| 2차 (하네스·클래스·접근 이름 수정 후) | 🟡 **2 failed · 253 passed** — 남은 둘은 내가 방금 만든 것(`00-preflight` 이름 매칭 · `campaigns` 읽는 표 등재) |
| 3차 | ✅ **255 passed** · `DEMO_EXIT=0` · `Traceback 0` · `5xx 0` |

⚠️ **종료 코드만 보지 않았다** — `[WebServer]` 로그의 `Traceback` 과 5xx 를 함께 셌다
([[graceful-degradation-hides-a-500]]). 그리고 `test/harness` **468 passed**(웹 소스를
읽는 센서 전부) · `pnpm typecheck` 0 errors · 웹 유닛 **2,102 passed** + 새 회귀 6건.

🔒 **255 는 248 보다 크다** — 검사를 줄여 초록을 만든 것이 아니다. `14-…` 가 3건을
더했고(더럽히는 라우트의 은어·UUID + 등재 단언), 나머지는 자리를 옮겼을 뿐이다.

### 11.10 나머지 두 스위트 — `e2e:test` · `e2e:live` 재확인

§11.9 의 수정이 **접근 이름을 바꿨으므로** 그 이름을 붙잡는 다른 스위트가 낡을 수 있다
([[redesign-goes-stale-in-three-suites]]). 둘 다 돌렸다.

| 스위트 | 결과 |
|---|---|
| `pnpm run e2e:test` | ✅ **227 passed** (1.4m) |
| `pnpm run e2e:live` | ✅ **61 passed** (2.3m) · Traceback 0 · 5xx 0 · **UndefinedColumn 0** |

🔴 **첫 시도의 `e2e:test` 는 "1 failed · 225 did not run" 이었다.** `E2E_TEST_SECRET`·
`E2E_USER_EMAIL` 미설정으로 `setup` 이 죽었고, 그 뒤 225건은 *"통과 못 함"* 이 아니라
**실행된 적 없음**이다([[red-gate-hides-defects]]). AGENTS.md §A 가 이미 적어 뒀듯
그 둘은 외부 시크릿이 아니라 **로컬 대칭값**이라 그냥 정하면 된다.

🔒 **`UndefinedColumn 0` 을 따로 셌다.** 2026-08-29 에 같은 스위트가 **40 passed 인데
서버가 296번 500** 이었던 자리다 — 그때 원인이 `storeos_live` 미마이그레이션이었고,
이번엔 돌리기 전에 마이그레이션과 **체크포인터**를 먼저 확인했다(§11.9 의 벽 ②).

### 11.11 `e2e:rehearsal` — 컨테이너 **이름**이 스위트를 기계 상태로 만들었다

마지막 스위트를 돌리자 `3 passed · 1 failed · **7 did not run**` 이었다.

```
Error: psql 실패 (1): container 701cf1a6… is not running
```

`relay.spec.ts` 가 `docker exec storeos-db psql …` 로 DB 를 되읽는데, 이 기계에서 5433 을
서비스하는 것은 **`storeos-test-pg`** 였다(`storeos-db` 는 35시간 전에 멈춘 다른
컨테이너다). 자료는 멀쩡했고 **이름만 달랐다.**

⚠️ 뒤 7건은 *"통과 못 함"* 이 아니라 **실행된 적 없음**이다([[red-gate-hides-defects]]).

🥇 **스위트가 신경 쓰는 것은 이름이 아니라 *5433 을 서비스하는 Postgres* 다.** DSN
상수들이 이미 포트로 적혀 있으니 그 포트를 단일 출처로 삼으면 컨테이너를 어떻게
띄웠든 따라간다.

| 자리 | 무엇 |
|---|---|
| `e2e/fixtures/db.ts` (신규) | `dbContainer()` — `docker ps --filter publish=5433` 로 찾는다. `psql(db, query)` 도 여기가 소유 |
| `relay.spec.ts` · `qa/api/00-preflight` · `qa/api/01-idor` | 박아 둔 이름 3곳을 전부 이쪽으로 |
| `test_live_e2e_harness_contract.py` | 🔒 **사본이 다시 생기는 것을 막는다** — `e2e/**/*.ts` 에서 `docker exec <이름>` 모양을 찾으면 실패. 양성 대조 포함 |

**검증**: `e2e:rehearsal` ✅ **11 passed** (41.7s). 하네스 계약 **38 passed**.

---

## 12. 웹 스위트 전수 — 이 재진단이 닫은 것

| 스위트 | 재진단 시작 시점 | 지금 |
|---|---|---|
| `pnpm run e2e:test` | ❓ 미실행 | ✅ **227 passed** |
| `pnpm run e2e:demo` | ❓ 미실행 (문서엔 *"19건 빨강"*) | ✅ **255 passed** |
| `pnpm run e2e:live` | ❓ 미실행 | ✅ **61 passed** (Traceback 0 · 5xx 0) |
| `pnpm run e2e:rehearsal` | ❓ 미실행 | ✅ **11 passed** |
| `pnpm run e2e:qa` | ❓ npm 스크립트조차 없음 | ✅ **109 passed** (1.8m · `QA_EXIT=0`) — §13 |

🔴 **다섯 중 넷이 이번에 처음 돌았고, 넷 다 결함을 냈다** — `e2e:live` 는 제품 결함 F09,
`e2e:demo` 는 여섯 자리, `e2e:rehearsal` 은 하네스 하나, `e2e:qa` 는 **화면 26장의 대비**.
🥇 *"돌리지 않은 스위트는 빨간 것도 초록인 것도 아니고 **그냥 없다**"* 가 이 재진단에서
네 번 확인됐다.

---

## 13. QA 라운드 — 한 번도 돈 적 없던 스위트

### 13.1 왜 안 돌았나 — 막은 것은 셋이었고 **셋 다 우리 것**이었다

`playwright.qa.config.ts` 는 레포에 있었지만 `package.json` 에 이름이 없었다. 그러나
스크립트를 붙여도 곧바로 돌지 않았다 — 막은 것이 하나 더 있었다.

| 막은 것 | 무엇이었나 | 어떻게 보였나 |
|---|---|---|
| npm 스크립트 부재 | `package.json` 에 항목이 없다 | 문서 표가 *"npm 스크립트가 없다"* 로 등재 |
| `storeos_qa` 부트스트랩 부재 | 마이그레이션·시드·체크포인터를 아무도 안 걸었다 | 실행하면 빈 화면 / 500 |
| 산문이 가드보다 **좁았다** | `seed_local_dev.py` 독스트링이 *"`storeos_dev` 로 끝나지 않으면 거부"* 라고 적었다 | **코드는 이미 셋을 허용**(`LOCAL_DEV_DATABASES`)했는데 문서만 하나를 말해, `storeos_qa` 의 기본 행을 만들 **방법이 없어 보였다** |

🥇 셋째가 이 재진단에서 새로 배운 모양이다. 산문이 가드보다 **넓으면** 사람이 위험한
일을 한다는 것은 알고 있었지만, **좁아도 결과는 같다** — 사람이 *"그건 못 하는 일"* 이라고
믿고 시도를 멈춘다. `missing-dependency-is-not-a-blocker` 의 문서판이다.

### 13.2 첫 실행이 낸 것 — **26 failed, 전부 a11y**

```
83 passed · 26 failed (2.5m)
```

api·frontend 61건은 처음부터 초록이었다. 빨간 26건은 **전부** `axe-core` 대비 위반이고,
목록이 `/today`·`/store/*`·`/settings/*`·`/ops/*` 를 가리지 않고 덮는다 — 즉 화면별
결함이 아니라 **공용 토큰 두 개**의 문제였다.

🔒 **`toBeVisible()` 은 대비를 보지 않는다**(AGENTS.md 가 이미 적어 둔 것)의 재확인이다.
같은 26장이 `e2e:test` 227 · `e2e:live` 61 · 웹 유닛에서 전부 초록이었다.

### 13.3 26장을 **두 쌍**으로 줄인 방법

화면마다 색을 고르면 26번 고른다. 대신 리포트 45장의 JSON 을 합쳐 위반 노드를
**색 쌍으로 집계**했더니 원인이 둘이었다:

| # | 자리 | 실제 비율 | 원인 |
|---|---|---|---|
| ① | `.chart-heat > small` | **3.53:1** | `opacity: .85` 가 전경(`#b45309`)을 배경 쪽으로 섞어 `#bf6b26` 으로 **끌어내렸다** |
| ② | `.urgent-interrupt .reg-hint` | **4.49:1** | 중립 `--sub` 가 **틴트 배경** 위에 놓였다 — 기준을 0.01 차이로 못 넘는다 |

🔒 **`opacity` 는 색을 안 바꾼 것처럼 보이지만 대비를 바꾼다.** 소스에는 여전히
`#b45309` 라고 적혀 있으므로 색값을 아무리 들여다봐도 안 보인다 — 계산해야 보인다.

고친 방법도 각각 다르다. ①은 `opacity` 를 지우고 `display:block` 으로 의도(줄바꿈)만
남겼다. ②는 **새 토큰 `--sub-on-tint: #655e58`** 를 만들었다 — 중립 `--sub` 를 어둡게
바꾸면 26장 전부의 본문 톤이 따라 어두워지므로, 틴트 배경 위에서만 쓰는 변종을 따로 뒀다.
값은 눈으로 고르지 않고 **후보 5개를 재서** 골랐다(틴트 4.5+ · 흰 배경도 4.5+ 유지).

### 13.4 재실행

```
48 passed (1.7m) · 리포트 45장 · 위반 0건
```

⚠️ 판정은 요약 줄이 아니라 **리포트 45장을 다시 합산**해서 했다 — 종료 코드는 스위트가
무엇을 건너뛰었는지 말하지 않는다([[graceful-degradation-hides-a-500]]).

🔒 **그 재실행은 `--project=a11y` 였다** — api·frontend 61 은 첫 실행에서 초록이었지만,
*"두 번의 부분 초록"* 은 *"한 번의 전체 초록"* 이 아니다. 그래서 세 프로젝트를 한 번에
다시 돌렸다:

```
109 passed (1.8m) · QA_EXIT=0 · Traceback 0 · 5xx 0
```

⚠️ 이 구분을 남기는 이유는 이 레포가 정확히 그 자리에서 한 번 속은 적이 있기 때문이다 —
`e2e:live` 는 **40 passed** 인데 서버가 500 을 296번 냈다. 종료 코드는 스위트가 무엇을
건너뛰었는지도, 서버가 그 아래에서 무엇을 했는지도 말하지 않는다.

### 13.5 남긴 센서

- `package.json` 에 `e2e:qa` 추가 → 이름이 생기자 `test_e2e_suite_registry.py` 의
  `_NO_SCRIPT_YET` 등재가 **예고한 대로 빨개졌고**, 그 빨강이 문서 표까지 함께 고치게 했다.
  등재는 이제 비었지만 검사는 남는다 — 새 수동 스위트가 생기면 다시 빨개진다.
- `AGENTS.md` §B 표의 그 행 = `pnpm run e2e:qa`, 그리고 `storeos_qa` 부트스트랩 3줄.
- `seed_local_dev.py` 독스트링을 가드와 같은 넓이로(세 DB) 고쳤다.

---

## 14. P0~P7 의 *"완료"* 는 무엇에 근거하나

🔴 **이 절을 쓰는 이유.** 앞 절들에서 P1·P2·P4·P5·P6 을 *"완료"* 라고 적을 때 근거가
**계획서의 ✅ 한 칸과 grep 한 줄**이었다. 그것은 거짓말이 아니라 **인접한 참**이다 —
이 레포에서 계획서의 완료 표시가 실제보다 한 칸 앞서 있던 적이 여러 번 있다
([[self-reported-progress-slips-one-step]]). 그래서 각 주장에 **그것을 소유한 테스트**를
붙였다. 아래 표의 오른쪽 칸이 없으면 왼쪽 칸은 주장이지 측정이 아니다.

| Phase | 주장 | 그 주장을 소유한 센서 |
|---|---|---|
| P1 | A2 `deep_agent_runtime` 주입 | `test/unit/deploy/test_dossier_worker_entrypoint.py` · `test/integration/test_tick_runtime.py` · `test/unit/test_composition.py` |
| P1 | A1 결제 골격 | `test/unit/drivers/test_payment_gateway.py` · `test/readiness/test_prod_assembly.py::test_payment_adapter_is_the_first_code_gap` |
| P2 | A3 run 트리거 | `test/harness/test_agent_run_producer_wiring.py` · `test/integration/test_product_workflow_gateway_pg.py` |
| P2 | A5·A6 도구 결선 | `test/unit/agents/test_kernel_tools_are_bound.py` |
| P2 | A7 쓰는 쪽 | `test/harness/test_agent_store_writer.py` · `test/harness/test_donor_reachability.py` |
| P3 | `agent_execute` 개방 · 제외 4종 | `test/harness/test_agent_write_openings.py` (목록을 손으로 적지 않고 **차집합으로 유도**) |
| P4 | A9 알림 도달 | `test/harness/test_notification_source_of_truth.py` · `test/integration/test_briefing_agent_notification_pg.py` |
| P5 | LLM 실답변 · 인용 | `test/harness/test_answer_numbers_stay_computed.py` · `test/evals/test_dossier_field_citations.py` · `test/e2e/agents/test_assistant_phrasing_live.py` |
| P6 | A8 `[surface]` 6장 승격 | `web/lib/deep-surfaces.test.ts` |
| P6 | A13 GRO-01 웹훅 | `test/harness/test_review_webhook_wiring.py` · `test/security/test_review_webhook_route.py` |
| P7 | T2 외부 부재 | `test/readiness/test_external_absence_matrix.py` |
| P7 | T3 게이트 지도 12개 | `test/harness/test_gate_activation_map.py` |
| P7 | **T1 prod 조립** | 🔴 **소유 센서가 skip 중**(`awaiting_impl`) — 활성인 것은 그 반대(`test_payment_adapter_is_the_first_code_gap`)다 |

### 14.0 묶음 종료 전체 실행 — **CI 4단계를 그대로**

`STOREOS_REQUIRE_PG=1` · `STOREOS_REQUIRE_BFF_PG=1` 로 skip 을 실패로 승격해서 돌렸다.

| 단계 | 결과 |
|---|---|
| `pytest --cov` | 🔴 **1 failed** · 5,628 passed · 26 skipped · 21m59s · 커버리지 **89.6%** |
| `pytest -m security` | ✅ **720 passed** |
| `pytest -m readiness` | ✅ **57 passed · 1 skipped**(= T1) |
| 출시 게이트(4단계) | 🔴 `READINESS_FRESH_FAIL` exit 1 — **예상대로**. 이제 이 빨강은 형제 잡 `release-readiness` 안에만 있다(§4.7.1) |

### 14.0.1 🔴 그 1 failed 는 **이 재진단이 만든 회귀**였다

```
FAILED test/unit/test_demo_capture_freshness.py::test_the_demo_captures_are_not_older_than_the_shell
```

a11y 수정(§13)이 `web/app/globals.css` 를 건드렸고, 그 파일은 이 센서의 **셸 정본 2개 중
하나**다. 즉 시연 문서의 캡처 30장이 그 순간 *"지금 제품이 아닌 그림"* 이 됐다.

🥇 **네 번의 국소 실행이 전부 놓쳤다.** a11y 커밋 뒤에 돌린 것은 harness 468 · deploy 206 ·
readiness 34 · 웹 유닛 2,108 이었고 **넷 다 초록**이었다. 이 테스트는 `test/unit/` 에 있어서
어느 선택에도 안 들어갔다. `HARNESS_PROTOCOL §7` 의 *"묶음 종료 시 전체 한 번"* 이
정확히 이것을 위해 있다 — 국소 실행의 위험은 **다른 디렉터리의 센서가 조용히 깨지는 것**
([[narrow-test-runs-hide-broken-doubles]]).

🔒 **그리고 이 회귀를 잡을 수 있었던 것은 N3 수정 덕이다.** 이 센서는 원래 `st_mtime` 을
비교했는데(CI 체크아웃에서 구조적으로 무의미), 이번 재진단에서 **git 이 기록한 시각**
비교로 바꿨다(§11). 그 수정이 없었다면 이 회귀는 로컬에서도 CI 에서도 조용했을 것이다.
🥇 고친 센서가 **그 세션 안에서** 자기 값을 증명한 자리다.

**처방**: `pnpm run e2e:demo:capture` 로 30장을 다시 찍었다(15 passed · 2.2m · 캡처 창은
서울 9~23시). 센서 재실행 **5 passed · 1 skipped**.

⚠️ **찍고 끝내지 않고 열어 봤다.** 이 레포는 캡처 30장을 다시 찍고 끝냈다가 *열어 보니
제품 결함 아홉*을 만난 적이 있다([[rendered-output-needs-human-eyes]]). 이번에 바꾼 두
요소가 실제로 든 화면(`10b_근무표_주간.png`)을 골라 확인했다 — 분홍 긴급 배너의 회색
보조 문구(`.reg-hint`)와 근무 셀의 `<small>`(바리스타 · 야간 · 마감) 둘 다 제대로 읽힌다.
브리핑(`01_today_브리핑.png`)도 온전하다.

🔒 그 브리핑의 *"자동 처리 중 0"* 은 저하가 아니다 — `graph_runs` 를 되읽어 확인했다
(cancelled 2 · created 1 · waiting_approval 1). 그 `waiting_approval` 하나가 화면의
*"내 결정이 필요한 일"* 로 나와 있다. [[zero-firings-looks-like-idle]] 이 경고하는 자리라
숫자만 보고 넘기지 않았다.

### 14.0.2 🥇 T1 의 **문 뒤**를 실제로 열어 봤다 — 그리고 내 의심이 틀렸다

이 문서와 커밋이 반복해 온 문장이 하나 있다: *"남은 코드 차단은 PG 벤더 하나."* 그런데
그 근거로 든 테스트의 이름은 `test_payment_adapter_is_the_**first**_code_gap` 이다.
**"첫" 과 "유일한" 은 다르다** — 벤더를 고른 뒤 33번째 게이트를 만나면 그 보고는 틀린 것이
된다. 그리고 이 레포는 정확히 그 구별에서 이미 한 번 틀렸다(§3.3: 초판의 *"차단 두 곳"* 이
실제로는 32곳 중 오분류 둘).

그래서 **벤더를 고르지 않고** 그 자리만 메워서 쟀다 — 자식 프로세스 안에서만
`VENDOR_TRANSPORTS` 에 더미 전송을 꽂고 `create_app()` 을 다시 불렀다.

```
RESULT=OK
PATHS=196
```

🔴 **내 의심이 반증됐다.** 문 뒤에는 아무것도 없다 — 벤더 하나만 메우면 `APP_ENV=prod`
앱이 라우트 **196개**로 완전히 선다. 그러니 *"남은 것은 사람 결정뿐"* 은 이제 **추론이
아니라 측정**이다.

🔒 **그런데 이 초록을 T1 이라고 부르면 안 된다.** 여기 초록은 *"prod 가 준비됐다"* 가
아니라 *"남은 것이 코드가 아니다"* 만 말한다. T1 은 **실제 벤더 전송**으로 조립되는 것이고
그 단언은 여전히 RED(`awaiting_impl`)다. 둘을 섞으면 게이트가 자기 반대를 증거로 쓴다.

**남긴 것**: `test_the_payment_vendor_is_the_only_thing_left_behind_t1` (뮤테이션 **3/3
CAUGHT** — 등록 삭제 · 양성 대조 파괴 · **탐침 순서 뒤집기**). 셋째가 특히 중요하다:
새 탐침을 `app` 앞에 두면 그것이 `os.environ` 을 바꿔 *"첫 공백이 벤더"* 단언을 조용히
거짓으로 만드는데, 그 오염을 센서가 잡는다.

💰 비용은 로컬 **+1.2초**다(23.97s → 25.18s). 같은 자식 프로세스에 5번째 탐침으로 넣었다 —
프로세스를 나누면 앱 import 가 한 번 더 늘고, 그것이 예전에 CI 를 30분 한도로 밀어냈다.

⚠️ **그리고 근거 없는 문장을 하나 지웠다.** `test_payment_adapter_is_the_first_code_gap`
의 docstring 이 *"prod 조립의 **유일한** 잔여 차단"* 이라고 적고 있었는데, 그 파일의 코드는
그것을 증명하지 않았다. 센서 안의 산문도 산문이다([[prose-rule-is-not-a-guard]]).

### 14.0.3 🥇 **한 번도 실행된 적 없는 단언**을 미리 돌려 봤다

T1(`test_prod_assembly_succeeds_with_reviewed_artifacts`)은 `awaiting_impl` 이라 **자동
skip** 이다. 즉 그 본문이 옳은지는 **마커를 떼는 날 처음** 드러난다. 그날은 벤더를 고른
사람이 혼자 있는 날이고, 거기서 틀린 것이 나오면 인수인계가 그 자리에서 막힌다.

그래서 그날을 흉내 냈다 — ① 더미 전송 등록 ② `_prod_env()` 에 벤더 env 2개 추가
③ 마커 제거. (임시 적용 후 sha256 으로 원복 확인.)

| | 지금 | 벤더가 정해진 날 |
|---|---|---|
| **T1** | SKIPPED | ✅ **GREEN** |
| `..._first_code_gap` | GREEN | 🔴 **RED** — *"prod 조립이 성공했다 — A1 이 해소됐다"* |

🥇 **둘 다여야 인수인계가 성립한다.** 형제가 초록으로 남으면 그날 이후로도
*"아직 벤더가 없다"* 라고 계속 말하게 되고, 그 실패는 조용하다 — 다음 사람은 그것을
사실로 읽는다. 실측 결과 **설계대로 동작한다.**

**남긴 것**: 그 사실을 `awaiting_impl` 사유 문자열에 **할 일 셋**으로 적었다. 마커를 떼는
사람이 보는 유일한 문장이 거기이기 때문이다 — 종전 문구는 *"실 결제 어댑터 골격"* 한
마디여서 ②(env 추가)를 말하지 않았고, 그것을 빠뜨리면 T1 은 마커를 떼도 **빨갛다**.

⚠️ 이 흉내를 **상시 테스트로 만들지는 않았다.** 테스트 파일 자신을 고쳐야 성립하는
검사라 깨지기 쉽고, `create_app` 이 한 번 더 늘어 CI 예산을 먹는다. 대신 **측정 결과를
인수인계 지점에 적어** 두는 쪽을 골랐다.

### 14.1 🥇 P6 의 센서를 특별히 열어 봤다 — *존재*가 아니라 *정확성*을 묻는가

이 레포에는 링크 테스트가 초록인데 F02 가 엉뚱한 화면을 가리킨 전례가 있다
([[existence-check-is-not-correctness]]). `hasOwn(registry, key)` 는 **대상이 실재하는지**만
묻기 때문이다. 그래서 승격 6장의 센서가 무엇을 단언하는지 직접 읽었다:

- 🔒 **링크 문구 == 도착 화면 제목** — *보기* 를 약속하고 *확정* 화면을 연 전례(A-09)를 고정
- 🔒 **배치가 BFF 네임스페이스 규칙을 따른다** — 취향이 아니라 규칙
- 🔒 **정적 라우트를 만들지 않았다** — 만들면 `[surface]` 가 조용히 가려진다([[static-route-shadows-dynamic]])
- 🥇 **역방향**: *"라이브 화면에는 전부 집이 있다"* — 빠뜨린 것을 잡는 유일한 방향
- 🔒 **양성 대조**: 스캐너가 최소 10장·6그룹을 실제로 찾는다

그리고 `tax`·`reports` 는 **의도적으로 승격하지 않았다** — openapi 에 대응 경로가 0건인
정적 껍데기라, 링크를 걸면 빈 화면으로 데려간다. 그 판단이 주석으로 남아 있다.

### 14.2 P4 의 센서도 열어 봤다 — **설계 판정**이 가장 과장되기 쉬운 자리라서

A9 는 코드가 아니라 *"알림은 원천이 아니라 부속"* 이라는 **판정**이다. 판정은 산문으로
남기기 쉽고, 산문은 아무것도 강제하지 않는다. 그런데 이 센서는 판정을 스키마와 SQL 로
번역해 놓았다:

- `run_id` 가 **있어야 한다**(카드와 짝짓는 유일한 키) · `store_id` 가 **없어야 한다**
- 🥇 **부재를 증거로 쓴다** — 알림이 스스로 스코프할 일이 없다는 것이 곧 *"부속"* 의 뜻이다.
  누가 `store_id` 를 더하면 그것은 ⓐ 로 미끄러지는 첫걸음이고 그때 빨개진다
- 브리핑이 `LEFT JOIN LATERAL` 로 읽는지 · 중복 제거가 `run_id` 로 되는지 · 매장을
  `run.store_id` 로 가르는지를 각각 단언

🔒 그리고 이 파일에는 **판정이 한 번 다시 이뤄진 이력**이 적혀 있다. 처음엔 *"컬럼이
없으므로 ⓐ 불가"* 였는데, P4 구현이 `run_id` 를 추가하자 이 센서가 빨개져서 **컬럼을
더한 사람이 판정문을 다시 읽게** 만들었다. 결론은 그대로 ⓑ 였지만 근거가 좁아졌다.
공백을 센서로 등재해 두면 상태가 바뀔 때 갱신이 강제된다는 것의 실제 사례다
([[register-gaps-as-sensors]]).

