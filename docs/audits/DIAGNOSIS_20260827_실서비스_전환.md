> 2026-10-29 정리: 종료 고객과 폐쇄 환경의 식별정보를 제거했습니다. 아래 내용은 작성 당시의 기록입니다.

# 실서비스 전환 진단 리포트

**작성일** 2026-08-27 · **대상** `종료된 시연 브랜치` (main 대비 148 커밋 · 795 파일 · +113,137 / −2,330)
**목적** 시연을 떠나 **실서비스 개발**로 진입하기 전, 지금 무엇이 서 있고 무엇이 비어 있는지를 확정한다.

---

## 0. 이 문서의 지위와 읽는 법

### 0.1 무엇인가 / 무엇이 아닌가

**이다** — 실측 기록이다. 모든 판정에 `파일:줄` 또는 실행한 명령이 붙는다.
**아니다** — 계획이 아니다. 무엇을 먼저 할지 여기서 정하지 않는다. 또한 **완결된 감사도 아니다** — §12 에 이 진단이 못 본 자리를 적었다.

### 0.2 사용자 결정 (2026-08-27) — 이 진단의 전제

1. **구현 우선순위 없음** — 순서대로 진행한다.
2. **기획된 모든 기능을 production level 로** 구현한다. 기능은 앞으로 **더 추가된다** (지금 집합은 하한이지 상한이 아니다).
3. **AI Agent 는 되도록 쓰기 도구 호출까지** 한다 — 조회 전용이 아니다.

> 1번으로 `PLAN_54 §9①`이 요구하던 *"2026-08-22 미팅 결과로 로드맵 순서 재검토"* 는 **해소됐다.** 회의록 부재도 더는 차단이 아니다.

### 0.3 신뢰도 표기

| 표기 | 뜻 |
|---|---|
| ✅ **실측** | 명령을 실행했거나 코드를 열어 확인. 다수는 **두 번**(진단 에이전트 + 작성자 독립 재측정) |
| 🧪 **뮤테이션 증명** | 대상을 실제로 망가뜨려 센서가 반응하는지 확인(원복 완료) |
| 📄 **대조 정보** | 문서 기반. 코드로 재확인하지 않음 |
| ❓ **미확인** | 조사 범위 밖 |

🔒 **계획서(`docs/plans/*.md`)는 근거로 쓰지 않았다.** 이 레포는 자기신고 `✅` 가 *"거짓말이 아니라 인접한 참"* 으로 미끄러진 사례를 여럿 기록한다. 계획서는 대조군으로만 인용했다.

---

## 1. 한 장 요약

**만들어진 것은 많고 배선도 거의 닫혔다.** 백엔드 218 operation, 화면 47장, BFF 80/84 프록시, 활성 RED 0, `TODO`/`FIXME` 0, pytest 5,265건 수집.

**그런데 프로덕션에서는 프로세스가 뜨지 않는다.** `APP_ENV=prod` 로 실제 부팅해 보면 **두 지점**에서 죽는데 둘 다 env 로 못 푼다 — ① 실 결제 어댑터가 없어 `MockPaymentGatewayAdapter` 가 자기 생성을 거부하고, ② `/tick` 이 요구하는 `deep_agent_runtime` 을 **넘겨주는 호출자가 코드베이스에 0건**이다.

**AI 에이전트는 계약이 전부 서 있는데 트리거가 없다.** 도구·정책·승인·outbox 원자성이 실재하고 라이브 PG 로 검증되는데, `mon03`·`exe01` run 을 만드는 production 코드가 **0건**이다. 유일한 생산자는 데모 시드 스크립트와 로컬 개발 스크립트다.

**그리고 LLM 이 실제로 쥐는 도구는 선언된 것보다 훨씬 좁다** — 카탈로그 19종 중 조립 경로에 등장하는 것은 `agent_execute` 하나뿐이고, 실제 목록은 `retrieve_*` 5종 + `emit_signal` + `draft` (+`agent_execute`) 8개다. 그 `retrieve_*` 5종은 **읽을 행이 없다.**

**유일한 배포 시도(2026-07-13)는 코드 결함이 아니라 사람 서명 부재로 죽었다** — LAB-01 노무 검수 Ed25519 2건. `deploy` 잡은 시작조차 못 했으므로, 위의 두 조립 크래시는 **아직 드러날 기회도 없었다.** 셋 다 살아 있는 별개의 차단 사유다.

> 다음 국면의 일은 "더 만들기" 가 아니라 **바깥을 닫고 이어 붙이는 것**에 가깝다.

---

## 2. 측정 하네스 — 어떻게 쟀나

### 2.1 7개 독립 진단 (subagent, sonnet)

| # | 렌즈 | 규모 |
|---|---|---|
| 01 | capability 12종 층별 구현 | 78 tool calls · 307k tokens |
| 02 | AI Agent 쓰기 도구 경로 | 100 · 387k |
| 03 | 화면 ↔ 백엔드 배선 등급 | 88 · 346k |
| 04 | `docs/specs` 기획 전부 대비 미구현 | 61 · 306k |
| 05 | `APP_ENV=prod` 조립 거부 전수 | 153 · 463k |
| 06 | 죽은·공허한 테스트 (뮤테이션) | 131 · 407k |
| 07 | 시연 잔재·죽은 코드 (도달성) | 127 · 378k |

합계 **738 tool calls · 약 2.6M tokens**. 7개 전부 파일로 보고서를 남겼고, 작성자가 **주장 단위로** 표본을 재측정했다.

### 2.2 증거 강제 — 왜 이렇게 했나

이 레포는 **위임 검증이 증거를 지어낸 사고**를 기록한다 — 결론은 맞고 근거가 가짜라 보고서만 보면 완벽해 보였다. 그래서 하네스를 먼저 세웠다:

1. 🥇 **보고서를 파일로 강제.** 프롬프트 맨 앞에 *"채팅에 내지 말고 지금 즉시 Write 로 `<경로>`에 만들고 섹션마다 갱신하라"*. 최종 텍스트는 계약 문장만으로 신뢰할 수 없다 — 실제로 7개 중 **6개가 최종 텍스트로 보고서를 반환하지 않았다**(`(no action needed)` 등). 파일이 없었으면 전부 유실이다.
2. **판정마다 증거 한 줄** — `증거: <명령 또는 파일:줄> → <결과>`. 없으면 "미확인" 으로 적도록 강제.
3. **"없다" 전에 양성 대조** — 이 레포에서만 7번 오진한 형태(조립된 URL·프록시 헬퍼 9종·`grep -v` 제외 조건·주석 안의 문자열).
4. **정본 도구 지정** — FastAPI 라우트는 `app.openapi()`(`app.routes` 는 157→11 로 보인다), 추적 여부는 `git ls-files`(`find` 아님).
5. **마지막 절에 "내가 틀렸을 수 있는 자리" 를 반드시 쓸 것.** 7개 전부 이 절을 썼고, 실제로 그 절이 지목한 자리에서 오류가 나왔다.
6. **작성자가 표본을 기계 대조** — 아래.

### 2.3 🔴 대조에서 걸러진 것 — 틀린 주장 5건

**이 절이 이 리포트에서 가장 중요하다.** 겹쳐 재지 않았다면 아래 다섯이 그대로 결론이 됐다.

| # | 주장 | 누가 | 판정 | 실제 |
|---|---|---|---|---|
| 1 | *"`.omc/state/` 하네스 산출물 5개가 실수로 커밋돼 있다"* | **작성자** | 🔴 **거짓** | `git ls-files \| grep "\.omc/"` → **0건**. `.gitignore:2` 가 막는다. `find`(파일시스템)로 세고 *"존재한다"* 를 *"커밋됐다"* 로 읽었다 |
| 2 | *"`_INSTRUCTIONS` 에 peo02 도 있다"* | **작성자** | 🔴 **거짓** | 실제 2개(`mon03`·`exe01`). 내 grep 이 잡은 `peo02` 줄은 **다른 딕셔너리**(`STAGED_EXECUTING_INSTRUCTIONS`)였다 — 줄 단위 grep 은 dict 소속을 모른다 |
| 3 | *"Grep 도구가 한글 정규식에서 위음성·위양성"* | 04 | 🔴 **재현 불가** | 같은 패턴을 작성자가 돌리니 bash grep 과 **정확히 같은 6개 파일**. 계측기 고장 보고가 오보였다 |
| 4 | *"`draft_review_reply` 프로덕션 호출자 0건"* | 01 | 🟡 **근거 부정확 · 결론은 참** | AST 로 세니 `api/growth.py:754` 에 실호출이 있다. 다만 그 엔드포인트로 가는 **BFF 프록시가 없어**(형제 5개는 있다 = 양성 대조) 웹에서 도달 불가 → **"죽은 코드" 가 아니라 "배선 안 된 기능"**. 처방이 정반대다 |
| 5 | *"`create_product_workflow` 호출자 0건"* | **작성자의 AST 파서** | 🔴 **계측기 버그** | 내 파서가 *"같은 파일에 동명 정의가 있으면 호출을 버리도록"* 짜여 있었다. 고쳐서 다시 세니 **1건**(`schedules.py:2852`), `sed` 로 그 줄을 열어 양성 대조 |

🥇 **다섯 중 셋이 작성자(오케스트레이터)의 오류다.** 검증자가 더 정확하다는 보장은 없다 — **겹쳐 재는 것**만이 드러낸다.

⚠️ #3 때문에 04 보고서의 다른 판정도 추가 표본을 봤고, 실제로 하나가 더 흔들렸다(§6.3).

---

## 3. 층별 규모 — 실측 ✅

| 층 | 실측 | 정본 |
|---|---:|---|
| 백엔드 API | **195 path / 218 operation** | `app.openapi()` |
| 백엔드 소스 | 456 파일 / **104,672 줄** | domain 159 · application 65 · infrastructure 232 |
| 웹 화면 | **47 장** | `web/app/**/page.tsx` |
| BFF 라우트 | **84 개** | `web/app/api/**/route.ts` |
| BFF→백엔드 프록시 | **80 / 84** | 프록시 헬퍼 9종 전수 |
| pytest 수집 | **5,265** | unit 3,058 · integration 1,246 · security 469 · harness 408 · e2e 44 · readiness 20 |
| web vitest | 163 파일 | |
| Playwright spec | 55 | 기본 23 · live 12 · demo 16 · qa 4 |
| 활성 RED (`awaiting_impl`) | **0** | 남은 2건은 문자열 인용이지 마커가 아니다 |
| `TODO`/`FIXME` | **src 0 · web 0** | |

⚠️ **"수집" 이지 "통과" 가 아니다.** 이 진단은 전체 pytest 를 돌리지 않았다(16~20분). 최근 통과 근거는 §9.4 의 CI 기록이다.

📊 **성장 속도 참고**: 2026-07-13 CI 로그의 `uv run pytest` 는 **1,486 passed** 였다. 6주 만에 수집 기준 3.5배가 됐다.

---

## 4. 🔴 치명 — 프로덕션에서 프로세스가 뜨지 않는다

진단 05 가 **실제로 `APP_ENV=prod` 로 부팅을 시도**해 실패 지점을 순서대로 걸어갔다(더미 값을 채우며 재실행). 14개 중 앞의 11개는 시크릿·설정이라 값만 넣으면 풀린다. **뒤의 둘은 못 푼다.**

### 4.1 결제 게이트웨이 — API **전체**를 막는다 ✅

```
composition.py:877   payment_gateway=MockPaymentGatewayAdapter()
  → onboarding_mock.py:82 → :42  _refuse_in_prod(...)
  → MockAdapterInProduction:
     "MockPaymentGatewayAdapter is a mock adapter and must not run with APP_ENV=prod"
```

🔴 **범위 정정** — 초기 판정은 *"prod 에서 온보딩 서비스가 안 선다"* 였다. **틀렸다.** `build_onboarding_service()` 는 `create_app()` 이 **무조건** 호출하므로, 죽는 것은 매장 등록 화면이 아니라 **API 프로세스 전체**다.

그리고 레포에 실 `PaymentGatewayPort` 구현체가 **존재하지 않는다** — `class .*PaymentGateway` 는 이 Mock 하나뿐. 선행 조건은 코드가 아니라 **B1 PG 벤더 선정(사업 결정)** 이다.

### 4.2 `/tick` — prod 에서 **항상** 조립 실패, 우회 불가 ✅

```python
# composition.py:3616
if prod and drive is None and deep_runtime is None:
    raise RuntimeError("APP_ENV=prod requires the MON-03 Deep Agent runtime")
```

작성자 독립 확인:

| 확인 | 결과 |
|---|---|
| `create_app` 파라미터 | **36개 — `deep_agent_runtime` 도 `driver` 도 없다** |
| `main.py:358` 이 `build_tick_runtime()` 에 넘기는 인자 | 4개 (`mcp_runtime`·`sandbox_runtime`·`trace_exporter`·`artifact_resolver`) |
| `deep_agent_runtime` 이 `src/`+`scripts/` 에 등장하는 곳 | **정확히 2곳 — 둘 다 `build_tick_runtime` 자기 안**(파라미터 선언 + 그 대입). **넘겨주는 호출자 0건** |

바로 위 주석이 이유를 적어 뒀다 — *"PLAN_44 Phase 3 에서 에이전트 층과 함께 제거됐다. PLAN_45 배선 전까지 prod 는 fail-closed."* 의도된 fail-closed 인데, **닫을 파라미터조차 `create_app` 에 없는 상태**로 남았다.

🔴 **이 경로를 통과시키는 테스트가 0건이다.** `test_app.py`·`test_app_hardening.py` 의 모든 `create_app()` 호출이 `tick_runner=`·`readiness_probe=` 를 명시 주입한다 — *"아무 인자 없이 `APP_ENV=prod` 로 실제 조립되는"* 경로를 밟는 테스트가 없다. `test_app_hardening.py:49` 에 사람이 남긴 주석이 이 공백을 이미 알고 있었다: *"(APP_ENV 분기 마운트가 도입되면 prod 분기를 직접 토글하는 테스트로 강화한다.)"*

### 4.3 그런데 배포는 **그 앞에서** 죽었다 — 2026-07-13 실측 ✅

`gh run view 29256300183 --log-failed` 원문:

```
uv run ruff check .                      → All checks passed!
uv run mypy src                          → Success: no issues found in 225 source files
uv run pytest                            → 1486 passed, 8 skipped in 138.02s
uv run pytest -m security                → 238 passed
uv run pytest -m readiness               → 33 passed
uv run python scripts/checks/check_readiness_manifest.py →
  READINESS_FRESH_FAIL
  { "failures": ["lab01_calc_accuracy", "lab01_eligibility_exposure"], "ready": false }
##[error]Process completed with exit code 1.
```

**유일한 배포 시도는 코드 결함이 아니라 정확히 2건의 사람 서명 부재로 죽었다** — LAB-01 노무 검수 Ed25519. `docs/release/lab01/` 에는 서명 양식(`*.example`)과 서명 대상만 있고 **서명된 승인 파일이 없다.**

🔒 그리고 `deploy` 잡은 `gate` 실패로 **한 번도 시작되지 않았다.** 즉 §4.1·§4.2 의 조립 크래시는 **아직 드러날 기회조차 없었다.** 셋은 서로 독립인, 셋 다 살아 있는 차단 사유다.

또한 배포가 주입하는 `runtime_env` 문자열 전체에 결제 게이트웨이나 `deep_agent_runtime` 에 대응하는 변수가 **없다** — 파이프라인이 그 지점까지 갔더라도 같은 두 크래시를 피할 방법이 없었다.

---

## 5. AI 에이전트 — 계약은 서 있고, **트리거가 없다**

> 사용자 결정 3번(*"쓰기 도구 호출까지"*)에 직접 걸리는 절이다.

### 5.1 선언된 도구 ≠ 실제로 쥐어지는 도구 ✅

**정책 계약 표면** (`policy_hook.py` 의 `TOOL_SPECS`) — 작성자 실측, **31개**:

| category | 개수 | `_decide_kind` 판정 |
|---|---:|---|
| read · context · driver · domain | 18 | `EXECUTE_SYNC` |
| **propose** | 3 | **`STAGE_AND_INTERRUPT`** (HITL 정지) |
| **commit** | 4 | **`ENQUEUE_OUTBOX_AFTER_APPROVAL`** |
| notify (R3) | 2 | **`ENQUEUE_OUTBOX_AFTER_APPROVAL`** |
| notify (R2) | 4 | `EXECUTE_SYNC` |
| 그 외 | — | **`DENY`** ← fail-closed |

R3 집행 도구 6개: `agent_execute` · `commit_grant` · `sandbox_execute` · `schedule_confirm` · `notify_send` · `notify_send_staff`.
카탈로그 19종은 **전부 `TOOL_SPECS` 에 등재**돼 있다(누락 0).

🔴 **그런데 LLM 에게 실제로 쥐어지는 도구는 이 목록을 읽지 않는다** (진단 02, 작성자 재확인):

```
container.online_tools = retrieval_tools(5종, R0) + signal_tool(emit_signal, R2)
patrol_tools    = online_tools + draft
concierge_tools = online_tools + draft + agent_execute   ← executor 가 있을 때만
```

- `build_container` 는 **capability 인자를 받지 않는다** → `mon03` 과 `exe01` 이 **같은 Container 를 공유**한다.
- 카탈로그가 선언한 19종 중 `agent_execute` 를 빼면 이 조립 경로에 **하나도 등장하지 않는다** (`mcp_search`·`mcp_notify`·`sandbox_execute`·`propose_x`·`draft_grant_match`·`grant_api_fetch`·`okf_search`·`okf_view`·`state_query`·`propose_manual`·`notify_in_app`·`check_manual_submission`·`schedule_validate`·`propose_schedule`·`schedule_confirm`·`notify_attendance`·`notify_send_staff`·`review_labor_calculation`).

**결론: 오늘 LLM 이 부를 수 있는 쓰기 도구는 `agent_execute` 하나**이고, `emit_signal`(R2)은 승인 없이 나간다.

🔴 그리고 실제로 쥐는 8개 중 **5개가 `retrieve_*`** — `PLAN_58` 이 *"그것이 0행이고 채우는 production 코드가 없다"* 고 적어 둔 바로 그 도구들이다. **에이전트의 읽기 도구 대부분이 빈 결과를 돌려준다.**

### 5.2 쓰기 호출의 생애 — 구간별 ✅

| 단계 | 서 있나 | 근거 |
|---|---|---|
| 도구 등록(`TOOL_SPECS`) | ✅ | `policy_hook.py:362-368` |
| `ToolPolicyGateway` per-call 인가 | ⚠️ **`agent_execute` 엔 안 걸린다** — 별도 경로 | 진단 02 §2.1 |
| HITL 인터럽트 | ✅ | `apps.py:98-105` |
| 인터럽트 → 승인 행 생성 | ✅ (2026-08-26 수정됨) | `tick_driver.py`, `composition.py:2880-2886` |
| 승인 CAS + outbox insert 원자성 | ✅ **라이브 PG 확인** | `test_approval_outbox_atomicity.py` GREEN |
| outbox 워커 dispatch 메커니즘 | ✅ 메커니즘 / ⚠️ 카카오 provider 실연동 미확인 | |
| 인앱 알림의 **사람 쪽 소비자** | ❓ **미확인** — `notification_deliveries` 를 읽는 API 가 0건 | |

### 5.3 🔴 run 생산자 — 프로덕션에 없다 ✅ (작성자 AST 재확인)

| 생산자 | 프로덕션 호출자 |
|---|---:|
| `create_product_workflow` | **1건** — `schedules.py:2852`, `capability="peo01"` |
| `build_automation_event_worker` | **1건 — `scripts/seed/seed_franchise_demo.py:2315`** (데모 시드) |
| `/v1/automations` | **설계상 0** — `trigger_event()` 가 `auto_execute` 면 `PermissionDenied("automation execution is not enabled")`, 응답도 `"external_effect": false, "execution_performed": false` 를 명시 |

그 유일한 1건마저 LLM 루프에 닿지 않는다 — `peo01` 은 `prepared_decision_for(ctx, scope)` 가 **먼저** 잡아 결정론 경로로 흐르고 지시 검사에 닿지도 않는다. `prepared_decision_seam.py:23` 이 명시적으로 거부한다: *"peo01 에 지시문을 매핑하면 자유 텍스트 ReAct 가 확정 집행을 판단하게 된다."*

LLM 루프에 닿는 것은 `_INSTRUCTIONS` 의 **2개(`mon03`·`exe01`)** 뿐인데, **이 둘의 run 을 만드는 production 코드가 0건**이다.

> 🔴 **"에이전트가 쓰기 도구를 호출한다" 의 가장 앞단 공백은 도구도 승인도 아니라 *트리거*다.** 계약은 서 있고 파이프도 뚫려 있는데 아무도 물을 붓지 않는다. 지금 붓는 것은 데모 시드와 로컬 개발 스크립트뿐이다.

📄 `/tick` 을 주기적으로 부르는 Cloud Scheduler 도 배포돼 있지 않다(대조 정보).

### 5.4 쓰기까지 열려면 없는 것

1. **`mon03`/`exe01` run 을 만드는 production 트리거.** 후보 둘 다 존재하나 둘 다 안 이어져 있다 — (a) `create_product_workflow` 를 두 capability 에도 열기(현재 peo01 전용), (b) `AutomationEventWorker` 를 실제 스케줄러/이벤트 소스에 연결. 후자는 파일 docstring 이 스스로 *"intentionally not an HTTP surface"* 라고 적는다.
2. **Cloud Scheduler 실배포.** 1번이 풀려도 이것 없이는 큐가 안 드레인된다.
3. **`ToolExecutionRegistry` 6종(`draft_grant_match`·`propose_schedule`·`notify_attendance`·`check_manual_submission`·`review_labor_calculation`·`okf_search`)이 어떤 production driver 에도 안 물려 있다.** 코드·테스트 모두 존재하는데 **자리를 못 찾았다.**
4. **`mcp_search`/`mcp_notify`/`sandbox_execute` 가 도너 에이전트 도구 목록에 전혀 결선돼 있지 않다** — `MCP_ENABLED`/`SANDBOX_ENABLED` 를 켜도 마찬가지다. 그 플래그는 `build_runtime_tool_registry`/outbox 디스패치 쪽 스위치이지 `container.online_tools` 에 도구를 추가하는 스위치가 아니다.
5. **`peo02` 지시문은 써 뒀지만 `_INSTRUCTIONS` 에 미합류** — 근무 예정 데이터가 아직 읽기모델에 없어서라는 이유가 `instructions.py:178-190` 에 명시. 🥇 이것은 가짜 완료가 아니라 **센서로 등재된 정직한 대기**다(`test_approval_queue_producer.py` GREEN — "대기가 맞다" 는 것 자체가 고정돼 있다).
6. **`emit_signal` 이 인앱 착지 후 사람이 보는 화면 미확인** — 쓰기(DB insert)는 일어나지만 그 효과가 사람에게 도달하는지 모른다.
7. **카카오 등 외부 provider 실연동 미확인.**

---

## 6. 기능 — 기획 대비 실측

### 6.1 capability 목록이 **세 벌**이다 ✅

| 출처 | 개수 |
|---|---|
| 구 SPEC (`내가게매니저_제품SPEC_v1.0.md` §8~13/§20.1) | **16개** — PEO-01/02/03·LAB-01, MON-01/02/03, GRO-01/02/03, INT-01/02/03, EXE-01/02/03 |
| 최신 Agentic 문서 (2026-08-24 §4) | **F01~F10 10개 기능** — 위 16개 중 12개만 참조 |
| 코드 (`capability_catalog.py`) | **12개** — `mon03 exe01 peo01 peo02 lab01 mon02 exe02 int01 int02 inc01 gro01 gro03` |

**16개 중 코드에 없는 5개**: `PEO-03`(직원관리앱) · `MON-01`(세무보조) · `GRO-02`(SNS콘텐츠) · `INT-03`(상권분석+로드맵) · `EXE-03`(프랜차이즈로드맵).
**코드에 있는데 원 16개에 없던 것**: `inc01`(매장 Incident Commander, F09) — 원 SPEC 의 5-서브시스템 분류에 "사고" 축 자체가 없었다.

### 6.2 "도구 0개" 7종은 **미완성이 아니다** ✅

`mon02·exe02·int01·int02·inc01·gro01·gro03` 은 `AGENT_RUN_CAPABILITY_IDS`(= `"outer_graph" in decision_modes`)에 **아예 없다.** `require_agent_run_capability()` 가 이들에 대해 `InvalidValue("capability is not enabled for outer graph runs")` 를 던지고, 이 함수는 `run_factory.py`·`run_context.py`·`composition.py`·`artifacts.py`·`eval_promotion.py`·`capability_sensors.py` 에서 **run 생성·아티팩트 조회·승격 검증 시점마다** 호출된다. 즉 구조적으로 에이전트 파이프라인 진입이 막혀 있다 — **결정론 전용 분류**다.

7종 중 **6종**(mon02·exe02·int02·inc01·gro01·gro03)은 도메인·유스케이스·영속(대부분 append-only 트리거까지)·API·화면이 전부 실재하고 실제 조작(입력 폼·확인/종결 버튼)까지 가능하다.
**int01 하나만** 화면이 사실상 없다 — 영속도 전용 스키마 없이 범용 `store_metrics` 를 빌려 쓴다.

### 6.3 🔴 수렴 발견 — 레거시 `[surface]` 에 갇힌 기능들 ✅

**세 진단이 독립적으로 같은 곳을 가리켰다.**

- **01**: int01 의 유일한 실데이터 화면이 `[surface]/monitoring` — 메인 내비에서 끊긴 고아
- **04**: GRO-02·INT-03·EXE-03 이 *"백엔드+BFF 는 있는데 화면 없음"*
- **03**: `[surface]/page.tsx` 하나가 **22개 URL** 을 렌더하는데 그중 **1개(`labor`)만 실측**했고 나머지 21개는 조사하지 않았다고 자진 명시
- **작성자 재확인**: `[surface]` 키들의 `primaryNav` 참조 **0건**

🟡 **04 의 "화면 없음" 은 부정확했다.** 추적해 보니 `LiveFeatureSurface.tsx` 가 셋을 **모두 소비**한다. 다만 그것을 마운트하는 것은 `app/[surface]/page.tsx` **하나뿐**이고, 제품 내비(`primaryNav`: today·notifications·ops·store·onboarding·settings)에서 그리로 가는 링크가 없다.

> **정확한 문장**: 이들은 *"기획됐는데 미구현"* 이 아니라 **"만들어 놨는데 제품 셸에 안 꽂힌"** 상태다. 처방은 "구현" 이 아니라 **"이어 붙이기"** 다.

### 6.4 화면 47장 배선 등급 ✅

| 등급 | 정의 | 장수 |
|---|---|---:|
| **A. 실증됨** | `e2e/live/**` 가 실 Postgres 로 그 페이지를 완주 | **20** (43%) |
| **B. 배선됨·미실증** | 실 백엔드 경로로 fetch 하지만 live E2E 커버리지 없음 | **24** |
| **C. fixture 만** | — | **0** |
| **D. 정적/미배선** | 상류 호출 없음 | **3** |

- **C 등급 0장.** 조사한 47장 전부가 최소 하나의 실제 `/v1/...` 경로를 갖는다. 과거 *"BFF 60경로가 프록시 계층을 0회 실행"* 하던 상태에서 **최소 20장이 실제 실행**으로 바뀌었다.
- **D 3장**: `login`·`onboarding/intro`(원래 정적이어야 함) + `work/more`. 마지막 것은 비어 있는 게 아니라 `PendingWiring` 컴포넌트로 *"준비 중"* 을 **명시**하는 제품 결정이다(*"화면이 비어 있는 것은 결함이 아니라 정직한 상태다"*).
- **오배선 0건 (양방향).** 백엔드 218 중 BFF 가 안 부르는 3개는 `/healthz`·`/readyz`·`/tick` — 프런트가 부를 이유가 없는 것들이다. 역방향 13건은 전부 오탐이었다(동적 세그먼트 조립 6 · **주석 안의 문자열 2** · 정규식 절단 5).
- **직원(work) 표면 7장** — A 2 · B 4 · D 1. *"설계 8장인데 라우트 2개"* 였던 상태에서 **2 → 7** 로 닫혔다.

### 6.5 "사라진 화면 3장" — 재조사 결과 ✅ (2026-08-27 추가 조사)

> 🔴 **초기 판정이 틀렸다.** 처음엔 *"S11·S15·S16 이 조용히 사라졌고 폐기를 설명하는 결정 문서를 찾지 못했다"* 고 적었다. **둘 다 틀렸다** — 결정 문서는 같은 파일 안에 있었고, S11 은 사라지지도 않았다.

**결정 문서는 있다** — `SSOT_제품정의.md` 의 **D2**:

> *"Phase 1 MVP 화면 잠금 — **1차 필수(9개) = S1~S9** / **S10~S15 우선** / **S16 내부**"*

즉 셋 다 애초에 **MVP 밖**으로 명시 분류돼 있었다. "조용히 사라진" 것이 아니다.

**그리고 등급별로 갈라 보면 이상한 것은 하나뿐이다** (✅ 실측):

| 화면 | 등급 | 상태 |
|---|---|---|
| S10 근무표 | 우선 | ✅ `ops/schedule` |
| **S11 인건비 요약** | 우선 | 🟡 **제품 셸에 없음 — 그런데 `[surface]/labor` 에 살아 있다** |
| S12 마진 요약 | 우선 | ✅ `store/margin` |
| S13 지원사업 | 우선 | ✅ `store/grants` |
| S14 문의하기 | 우선 | ✅ `store/inquiries` |
| S15 파일럿 리포트 | 우선 | ❌ 미구현 — **파일럿을 안 했으니 자연스럽다** |
| S16 내부 rollout | **내부용** | ❌ 미구현 — 등급상 자연스럽다 |

🔴 **S11 은 §6.3 과 정확히 같은 패턴이다.** 없는 게 아니라 **레거시 `[surface]` 에 갇혀 있다**:

- `web/lib/surfaces.ts:92` — `labor: { title: '인건비·노무 요약', … }`
- 백엔드 실재 — `/v1/labor/payslips` · `/v1/labor/close` + `/v1/attendance/*` **11개**
- BFF 실재 — `web/app/api/labor/close/route.ts`
- 그리고 **진단 03 이 이것을 A등급으로 매겼다** — `e2e/live/tests/08-schedule-and-payroll.spec.ts:318` 의 `page.goto('/labor')` 가 **실 Postgres 로 완주를 실증**한다

> 🥇 즉 S11 은 *"만들어야 할 화면"* 이 아니라 **"제품 내비에 꽂아야 할 화면"** 이다. `primaryNav` 참조가 0건일 뿐, 기능·백엔드·자동검증이 전부 서 있다. **§6.3 의 `[surface]` 덩어리에 합류시킨다.**

**역방향** — `ops/tasks`·`ops/sessions/[sessionId]` 2장이 실재하는데 48-인벤토리에 ID 가 없다(PLAN_54 이후 추가분으로 보임).

**남은 진짜 공백은 S15·S16 둘**이고, 둘 다 등급상 MVP 밖이다.

---

## 7. 테스트 — 5,265건 중 무엇이 지키고 있나

### 7.1 🔴 실명한 보안 센서 — 뮤테이션으로 증명 🧪

**이번 진단의 가장 심각한 단일 결함이다.**

```python
# test/unit/api/test_app_hardening.py:46
def test_no_debug_or_test_routes_mounted():
    app = create_app(readiness_probe=lambda: [])
    forbidden = ("/api/test", "/system", "/debug", "/internal/test")
    leaked = [path for r in app.routes if (path := getattr(r, "path", "")).startswith(forbidden)]
    assert leaked == []
```

작성자 독립 실측:

```
app.routes = 32   (Route 4 · APIRoute 7 · _IncludedRouter 21)
  → _IncludedRouter 21개는 .path 속성이 없다 → getattr(r,"path","") → "" → 항상 False
openapi paths = 195 · 검사 사각 = 188  →  실명 비율 96%
```

🧪 **뮤테이션**: `main.py` 의 `return app` 직전에 `/api/test/leak-check-MUTATION` 라우트를 실제로 등록하고 `TestClient` 로 **200 `{"ok":true}`** 를 받아 살아 있음을 확인한 뒤 그 파일을 돌렸더니 → **4 passed** (문제의 테스트 포함 전부 초록). 원복 확인 완료.

✅ **지금 새고 있지는 않다** — 정본(`openapi()`)으로 다시 검사하니 금지 접두사 경로 **0건**. 즉 한 줄 고치면 되고, 고쳐도 오늘 당장 터지는 것은 없다. 다만 **그 가드는 한동안 아무것도 지키지 않았다.**

🥇 **왜 "실수" 가 아니라 "실명" 인가.** `app.routes` 를 믿지 말라는 교훈이 **이미 다른 4개 파일에 문서화**돼 있다:

| 파일 | 내용 |
|---|---|
| `test/harness/test_bff_backend_path_parity.py:221` | *"`app.routes` 를 직접 훑지 마라"* |
| `test/harness/test_list_detail_links_land.py:70` | 동일 경고 |
| `test/integration/test_onboarding_api_pg.py:401` | *"`app.routes` 가 아니라 `openapi()` 를 본다"* |
| `test/unit/api/test_plan40_route_gate_coverage.py:76` | *"정본은 `openapi()` 다. 열거가 비면 아래 단언들이 전부 공허하게 통과한다"* + **양성 대조 `assert len(ops) >= 150`** |

그 교훈은 PLAN_40 감사(2026-08-18) 때 얻어져 **그 이후 파일에는 전파됐는데**, `test_app_hardening.py`(PLAN_38 R7, 그보다 이전)는 **아무도 되돌아가지 않았다.**

> 🔒 **레포 어딘가에 정답이 있다 ≠ 그 정답이 모든 소비자에 반영됐다.**

같은 파일의 다른 3개 테스트(500 안전화·서버측 로깅·접근로그 비밀노출)는 `app.routes` 를 쓰지 않아 문제없다 — **이 함수 하나만** 실명이다.

### 7.2 나머지 유형은 대체로 건강하다 ✅

| 유형 | 정적 스캔 | 확인 후 판정 |
|---|---:|---|
| `assert True` 류 자명 단언 | **0** | 이 형태의 안티패턴이 레포에 없다 |
| 단언 0건 함수 | 17 | 스캐너 오탐 5(커스텀 helper 3 + try/except/else 2) + 의도적 *"no raise"* 관용구 12 |
| `except: pass` | 2 | 0건 실위험 — 둘 다 `else: raise` 짝이 있는 수기 `pytest.raises` 대체 |
| 영구 skip | 29건/24파일 | **"결코 참이 안 되는" skip 0건.** 플랫폼 조건부 1(symlink, CI 에선 정상) + **문서화 안 된 CI 상시 skip 2**(vitest `*.pg.integration.test.ts`) |
| 중복(동명 33쌍) | 33 | 표본 4쌍 → 3쌍은 의도된 계층 분리, **1쌍만 진짜 손-복붙**(entrypoint 안전계약) |
| 시연 전용 | pytest 6 + e2e ~16 | pytest **3/6 이 순수 시연 전용**(스크립트 1개에 결속), 나머지는 제품 회귀도 막는다 |

⚠️ `"empty + 양성대조 없음"` 휴리스틱이 **175개 파일**을 걸었으나 **표본만 검토**했다. 표본 다수가 오탐이었지만 전수는 미검토 — 그 안에 두 번째 실명 센서가 있을 가능성이 남는다.

### 7.3 뮤테이션 결과표 🧪 (4건, 전부 원복 확인)

| # | 대상 | 무엇을 망가뜨렸나 | 결과 |
|---|---|---|---|
| 1 | `test_clean_arch_boundaries::test_domain_has_no_outward_or_external_imports` | `domain/entities/core.py` 에 `import fastapi` | **CAUGHT** (정확한 위반 경로 지목) |
| 2 | `test_app_hardening::test_no_debug_or_test_routes_mounted` | 살아 있는 `/api/test/leak-check-MUTATION` 라우트 등록 | 🔴 **MISSED** |
| 3 | `test_domain_import_order` (2함수) | `ports/common.py` 에 entities import (순환 유발) | **CAUGHT 2/2** (서브프로세스로 실제 `ImportError` 재현) |
| 4 | `test_automation::test_schedule_automation_passes` | `validate_trigger_spec` 의 SCHEDULE 분기를 무조건 거부로 | **CAUGHT 2/2** (*"no raise"* 관용구가 실제로 작동함을 입증) |
| 철회 | `test_interrupt_becomes_an_approval_row` | — | 대상 `tick_driver.py` 가 **다른 세션에 의해 이미 92줄 수정**돼 있어 중단 |

⚠️ **작업 트리가 공유물이라는 것이 실제로 관측됐다** — `git status --porcelain -- src/ test/ scripts/` 에 30개 이상 파일이 unstaged 수정 상태였다. 이후 뮤테이션 대상은 클린 확인된 파일로만 골랐다.

---

## 8. 시연 잔재·죽은 코드

> 사용자 요청: *"쓸데없이 구현되어 있는 테스트나 요소들 — 시연용 + 실수."*
> 🔒 **인벤토리이지 정리 작업이 아니다.** 시연이 오늘 저녁까지 이어지므로 진단 07 은 **아무것도 삭제하지 않았다.**

### 8.1 결론 먼저 — 코드 차원의 "실수" 는 예상보다 훨씬 적다

148 커밋·795 파일을 건드린 시연 브랜치인데:

| 항목 | 실측 |
|---|---:|
| 백엔드 진짜 미도달 모듈 | **457개 중 1개** (그마저 의도된 빈 패키지 표식, 이미 센서 등재) |
| 웹 진짜 dead-code | **526개 중 0개** |
| 추적 중인 실수 산출물 | **1건** (`.env.bak.20260815`, 기존 센서 등재) |
| 중복 죽은 파일 | **1건** (`playwright.capture.config.ts`) |

**가장 큰 것은 git 밖에 있다** — 로컬 디스크 **3.2GB**.

### 8.2 🥇 즉시 정리 가능 — `web/.next-broken/` ✅ (작성자 재확인)

```
파일 수  : 12,263
추적 여부: git ls-files → 0건 · .gitignore:43 이 막는다 (이 브랜치가 추가한 항목)
크기     : 3.2GB
```

Turbopack 캐시 패닉 사고(`next build`↔`pnpm dev` 교차 실행, AGENTS.md 에 상세 기록)의 **포렌식 보존본**으로 보인다(하위 폴더명 `dev.bak.425/` 가 사고 시점을 암시).

> **미추적이므로 삭제해도 커밋 이력·다른 사람 클론에 영향 0.** 시연과 무관하게 지금 지워도 안전한 유일한 항목이다.

### 8.3 죽은 복제본 1건 — `playwright.capture.config.ts` ✅ (작성자 양성 대조)

| config | package.json | workflows | e2e/tsconfig |
|---|---:|---:|---:|
| `capture` | **0** | **0** | **0** |
| `demo` | 2 | 0 | 0 |
| `live` | 1 | 0 | 2 |
| `qa` | 0 | 0 | 1 |
| `rehearsal` | 1 | 0 | 0 |

**`capture` 만 모든 곳에서 0건**이고 형제 넷은 어딘가에 참조가 있다 — 양성 대조가 성립한다.

기능은 이미 `playwright.demo.config.ts` 의 `capture` 프로젝트로 **완전히 흡수**됐고, 그 사실이 코드 주석에 자체 기록돼 있다(*"캡처 spec 을 어떤 프로젝트도 집지 않고 있었다(PLAN_56 Phase 8 실측)… `pnpm run e2e:demo:capture` 로 따로 부른다"*). 두 파일의 마지막 커밋이 같아(`ace30bc`) **삭제된 것이 아니라 나란히 살아 있는 죽은 복제본**이다.

### 8.4 "죽은 코드" 로 잡힌 81개는 **이 브랜치 것이 아니다**

`ast` import 그래프를 `src/`·`test/`·`scripts/` 전수(457·751·27 파일)로 두 번 돌렸다:

```
(A) 전체 진입점(main+composition+scripts+test) → 456/457 도달, 미도달 1
(B) 프로덕션 진입점만(test 제외)              → 375/457 도달
    ⇒ "test/ 에서만 닿는" 모듈 81개
```

🔒 **그 81개 중 79개는 이 브랜치가 만들지 않았다.** `changed_files.txt`(795개)와 대조하니 **딱 2개**만 이 브랜치가 손댔고, 그마저 "몇 줄 추가" 이지 "죽은 상태로 만들었다" 가 아니다.

그리고 그 81개의 다수는 **의도된 설계**로 확인됐다 — 포트 fake, 프레임워크 컨벤션 로딩, 선제 스캐폴드. 4건은 직접 양성/음성 대조까지 했다.

> **시연 브랜치를 되돌리는 것과 무관한 사전 부채**다. 별도 후속 작업으로 분리하는 것이 맞다.

### 8.5 중복 구현 2쌍 (사전 부채)

| 쌍 | 상태 |
|---|---|
| 마진 계산 — `src/application/use_cases/compute_margin.py` ↔ 살아 있는 경로 | 두 병렬 구현 중 **하나만 살아 있음** |
| MON-03 dossier 생성 — `agents/{dossier_runner,dossier_draft_seam}.py` | 두 병렬 seam 중 **하나만 살아 있음** |
| `deep_agent_jobs.py` — `api/` 와 `agents/` 에 동명 파일 | ❓ **내용 비교 미완료** |

그 외 `.claude` ↔ `.codex` 중복 blob 16그룹은 **의도된 미러**(`test_harness_selfcheck.py` 가 강제)다. 다만 `e2e-harness-kit/` 에 **세 번째 사본**이 있고 이것은 미러 센서 밖이다 — 구조적 위험으로만 기록(브랜치 무관).

### 8.6 브랜드 되돌림 비용 — **치환 한 번으로 끝나지 않는다**

```
경로에 브랜드명: 89 파일 (= docs/biz/종료 고객_미팅_20260822/ 디렉터리 자체)
내용에 브랜드명: 50 파일 — docs 26 · web 12 · e2e 6 · scripts 2 · playwright config 3 · test 1
그중 실제 화면에 노출되는 제품 코드: 9 파일
```

| 구성요소 | 난이도 |
|---|---|
| 텍스트 레이블 7곳(`layout.tsx`·`manifest.ts`·`AppNav`·`AppShell`·`login`) | 쉬움 — 기계적 치환 |
| 로고 SVG(`BrandSprite.tsx`) | 쉬움 — **되돌림 절차가 `build-brand-sprite.mjs` 에 이미 문서화**(모범 사례). `ASSETS` 2줄 되돌리고 재생성 |
| **색상 토큰**(`globals.css`) | **중간~어려움** — 값 상호의존 미추적 |
| **형태 토큰**(pill 반지름) | **중간** — `globals.css:1012` 가 반지름을 **브랜드 귀속으로 명시**한다 |
| **`brand-tokens.test.ts` 단언값** | 쉬우나 **잊으면 즉시 빨간 CI** |

🔴 **`brand-tokens.test.ts:44` 가 자기 상태를 커밋 로그처럼 적어 두고 있다** — *"종료된 시연 브랜치 브랜치에서 값만 종료 고객 오렌지로 교체했다(2026-08-21)"*. 즉 **그 테스트는 지금 "종료 고객 오렌지" 를 정답으로 고정하고 있다.** 색을 되돌리면 즉시 빨개진다 — 이건 코드가 죽은 게 아니라 **테스트가 잘못된 대상에 고정된 것**이고, 되돌릴 때 **같은 커밋에서 함께** 되돌려야 하는 짝이다.

### 8.7 시연 자산의 처분 — 갈라서 봐야 한다

| 항목 | 제안 | 시연 전 가능? |
|---|---|---|
| `web/.next-broken/` (3.2GB, 미추적) | **삭제** | ✅ **예** |
| `playwright.capture.config.ts` | 삭제(중복) | 아니오 |
| `scripts/e2e/reset_demo_runs.py` (285줄) | **유지 — 자산.** 브랜드 무관 일반 패턴 | — |
| `e2e/demo/**`·`e2e/qa/**` | **유지 — 자산.** 재사용 시 문구만 세탁 | — |
| `scripts/seed/seed_franchise_demo.py` (3,022줄) | **판단 필요** — 재사용 시 브랜드 중립 이름으로 리네임 검토 | 아니오 |
| `scripts/e2e/build_demo_backup.mjs` 산출물 갱신 | **판단 필요** — 8/21 백업이 최신 화면과 다를 수 있음 | 결정만 |
| `docs/biz/.../` untracked 27개(제안서 v2/v3) | **판단 필요 — 영업 판단** | — |
| `design/캐릭터/Graphics/**` 대형 PNG **121MB** | **판단 필요 — 디자인 아카이브 정책** (브랜치 무관, main 에 이미 있음) | — |
| 마진/dossier 중복 구현 2쌍 | **판단 필요 — 별도 후속 작업으로 분리 권장** | — |

⚠️ **리네임에는 짝이 있다** — `scripts/seed/seed_franchise_demo.py` 를 지우거나 이름을 바꾸면 `test_demo_seed_uses_the_product_path.py` 가 하드코딩 경로로 깨진다. 같은 커밋에서 함께.

⚠️ **시연 전용 테스트 3개는 "조용히 무관해질" 위험이 있다** — 다음 데모가 새 스크립트/디렉터리 이름을 쓰면, 이 파일들은 *"실패하며 정리를 요구"* 하는 대신 **초록인 채로 무의미**해진다(스크립트 파일이 존재하는 한 skip 되지 않으므로). 다음 데모 착수 시 재확인이 필요하다.

---

## 9. 보안·격리·관측·CI

### 9.1 보안 ✅
- `pytest test/security` → **469 passed**
- RLS: 164 테이블 중 **167/167 정책 커버**(⚠️ 정규식 기반 SQL 텍스트 분석. 실 스키마 조회는 아님 — §12)
- 테스트 표면(`/api/test/*`) prod 차단: 확인됨

### 9.2 시크릿 위생 ✅ (작성자 독립 재측정)
추적 중인 하네스·임시·백업 산출물은 **`.env.bak.20260815` 단 1건**이다 (패턴 `.omc/`·`/.claude/`·`agent-replay`·`mission-state`·`subagent-tracking`·`last-tool-error`·`*.log`·`out.txt`·`*.tmp`·`*~`·`*.bak` 전수).

그 하나는 값이 채워진 키 144개를 담고 그중 **15개가 현행 `.env` 와 해시가 같다**(`SUPABASE_SERVICE_ROLE_KEY`·`OPENAI_API_KEY`·`DEEPSEEK_API_KEY`·`TICK_SHARED_SECRET`·`TOOL_RECEIPT_HMAC_KEY` 등). `test/security/test_no_secret_files_tracked.py` 가 예외로 등재해 상태 변화가 갱신을 강제한다.

🔒 제거 이연은 이미 내려진 결정이지만(`PLAN_49 §0.6.1`), **배포는 회전 뒤**라는 조건이 붙어 있다. `git rm` 은 폐기가 아니다 — 히스토리의 값은 그대로 유효하다.

### 9.3 관측 📄
트레이스 싱크는 self-host Langfuse 로 단일화됐고 메커니즘·로컬 스택은 GREEN. **운영 인스턴스 배포가 없다**(PLAN_34 A.13).

### 9.4 CI 실황 ✅

```
e2e            success × 28
backend-tests  success × 24   (failure 2 · cancelled 2)
discord-notify success × 28
Live Adapter Checks  failure × 16   ← 성공 0
backend-deploy failure × 1          ← §4.3
web-deploy     실행 없음
```

🔴 **`Live Adapter Checks`(야간)가 16전 16패**다. 시크릿 5개 미설정(`SUPABASE_URL`·`SUPABASE_SERVICE_ROLE_KEY`·`KP_DATABASE_URL`·`KP_APP_DATABASE_URL`·`LAW_OC`) + `DEEPSEEK_API_KEY`·`OPENAI_API_KEY` 가 **빈 값으로 저장**돼 있다(`gh secret set` 비대화형이 stdin EOF 로 조용히 빈 값을 저장한다 — 워크플로 주석에 실측이 남아 있다).

> **외부 어댑터(DeepSeek·OpenAI·Supabase·지식평면 DB·국가법령 API)가 살아 있는지 CI 가 한 번도 확인한 적이 없다.** 매일 빨간 잡은 아무도 보지 않는다.

🔒 **초록의 의미를 좁혀 읽어야 한다.** `e2e` 는 `E2E_MOCK=1` fixture 경로다. 실 백엔드를 타는 `e2e:live`(12 spec, 8흐름)는 **CI 에 없다**(결정 2026-08-20).

⚠️ **이 브랜치의 148 커밋 중 CI 가 돈 것은 2회**다 — push 트리거가 `branches: [main]` 뿐이라 PR 로 올린 두 시점만 검증됐다.

---

## 10. 실서비스까지 닫아야 하는 것 — 전수 목록

> 사용자 결정 1번(*"우선순위 없음"*)에 따라 **순서 없이** 나열한다.

### A. 코드·배선 (개발로 풀 수 있다)

| # | 항목 | 막는 것 |
|---|---|---|
| A1 | 실 `PaymentGatewayPort` 어댑터 | **API 전체 기동** (선행: D3 벤더 선정) |
| A2 | `deep_agent_runtime` 을 `create_app()`/`build_tick_runtime()` 에 주입하는 production 코드 | **`/tick` 조립 = API 기동** |
| A3 | `mon03`/`exe01` run 트리거 (`create_product_workflow` 확장 또는 `AutomationEventWorker` 연결) | 에이전트가 **한 번도 안 돈다** |
| A4 | `build_automation_event_worker` 를 부르는 Cloud Scheduler/Run Job | 자율 자동화 승인요청 생성 경로 |
| A5 | `ToolExecutionRegistry` 6종을 driver 에 결선 | 선언된 도구가 **자리를 못 찾음** |
| A6 | `mcp_*`·`sandbox_execute` 를 `container.online_tools` 에 결선 | 플래그를 켜도 에이전트가 못 쓴다 |
| A7 | `retrieve_*` 5종의 **쓰는 쪽** | 에이전트 읽기 도구가 빈 결과 |
| A8 | `[surface]` 에 갇힌 기능들을 제품 셸로 (int01·GRO-02·INT-03·EXE-03) | 도달 불가 |
| A9 | `notification_deliveries` 를 읽는 API·화면 | 알림이 사람에게 안 닿음(미확인) |
| A10 | OKF 인입·파기 워커 Cloud Run Job + 이미지 push 경로 | 업로드가 조용히 큐에 쌓임 |
| A11 | `test_app_hardening::test_no_debug_or_test_routes_mounted` **한 줄 수정** | 보안 가드 96% 실명 |
| A12 | LAB-01 화면(인건비 요약, S11) | 기획 대비 공백 |
| A13 | GRO-01 원 스펙(외부 리뷰 플랫폼 웹훅) | 현재 0건 |
| A14 | `pytest -m security` 마커 커버리지 공백 | 무엇이 보안 게이트인지 범위 불명 |

### A′. 정리 (기능을 막지는 않는다 — §8)

| # | 항목 | 비고 |
|---|---|---|
| A′1 | `web/.next-broken/` 삭제 (3.2GB · 12,263파일 · 미추적) | ✅ **시연 후 삭제 결정**(태환, 2026-08-27). 기술적으로는 시연 전에도 안전했으나 시연 중 변경을 만들지 않기로 함 |
| A′2 | `playwright.capture.config.ts` 삭제 (죽은 복제본) | 시연 후 |
| A′3 | 브랜드 되돌림 — 텍스트 7곳 + 로고 + **색상·형태 토큰 + `brand-tokens.test.ts` 짝** | Q2 에 종속 |
| A′4 | 마진 계산 · dossier 생성 중복 2쌍 정리 | 사전 부채, 별도 작업 |
| A′5 | `test/ 에서만 닿는` 81개 모듈 판정 | 79개가 사전 부채, 별도 작업 |

### B. 외부 인프라 (배포·존재해야 한다)

| # | 항목 | 막는 것 |
|---|---|---|
| B1 | 리뷰된 MCP 서버 **최소 1개** (pinned schema/sha256/risk tier) | **prod 기동** — 서버 목록이 비면 파싱 단계에서 거부 |
| B2 | 실제 응답하는 remote sandbox 실행 서비스 | **prod 기동** + `/tick` 도구 실행 전체 |
| B3 | kp-db(PG16+AGE+pgvector) 운영 GCE | OKF 지식 플레인 |
| B4 | 운영 self-host Langfuse | 관측 |
| B5 | Cloud Scheduler 실배포 | 큐 드레인 |
| B6 | GCP WIF · Secret Manager · protected `production` env | hosted rollout 전량 |

### C. 시크릿·설정 (값만 채우면 된다)

`TICK_SHARED_SECRET`(또는 `google_oidc` 전환) · `RUNTIME_ARTIFACT_MANIFEST_JSON`+`SERVICE_VERSION` · `TOOL_RECEIPT_HMAC_KEY` · `TICK_OUTBOX_DISPATCHER`+`OUTBOX_DISPATCH_ENDPOINT`+`OUTBOX_DISPATCH_HMAC_KEY` · `STOREOS_PHONE_HASH_PEPPER` · `STOREOS_SERVICE_DSN` · `SUPABASE_URL`+`SERVICE_ROLE_KEY`+`PUBLISHABLE` · `OPENAI_API_KEY` · `DEEPSEEK_API_KEY` · `KP_APP_DATABASE_URL`/`KP_DATABASE_URL` · `OKF_INGEST_TENANT_ENV` · `AT_REST_KEY` · `NAVER_CLIENT_ID`+`SECRET` · `RUNTIME_CANARY_SALT_VERSION` · `MCP_MANIFEST_JSON`(B1 선행) · `SANDBOX_CONTROL_ENDPOINT`+`CREDENTIAL_REF`(B2 선행) · `RUNTIME_LIVE_DEPENDENCY_PROBES_JSON`+`SANDBOX_EXECUTION_PROFILES_JSON`(**digest-pinned 이미지 필수**) · `LANGFUSE_*`+`OTEL_EXPORTER_OTLP_ENDPOINT`(B4 선행) · `BIZINFO_CRTFC_KEY`

⚠️ 그리고 **`Live Adapter Checks` 의 빈 값 시크릿 2개를 다시 넣는 것**(§9.4).

### D. 사람 결정·승인 (코드가 대신할 수 없다)

| # | 항목 | 소유 | 비고 |
|---|---|---|---|
| D1 | **LAB-01 Ed25519 서명 2건** | 동건(섭외) | 🔴 **유일한 배포 시도가 정확히 이것으로 실패** |
| D2 | `.env.bak.20260815` 키 폐기·재발급 | 진영 | 배포 전량 |
| D3 | **B1 PG 벤더·요금·플랜** | 동건·태환 | 🔴 **최장 리드타임 · A1 의 선행** |
| D4 | 카카오 비즈니스 채널·템플릿 심사 | 동건 | 알림·캠페인 |
| D5 | 네이버 지역검색 API 키 | 진영 | 지도 |
| D6 | POS 실연동 계약 | 태환·동건 | 자동 매출(수기 우회 가능) |
| D7 | PIPA 동의 문구 확정 | 법무 | |
| D8 | 세무(MON-01) 법무 확인 | 법무 | Phase 2 선행 |
| D9 | PLAN_43 runbook 안전 검토 | 사람 | inc01 |
| D10 | PLAN_41 정산 provider/source contract | — | Not Started |

---

## 11. 사용자 답변 대기

| # | 질문 | 왜 필요한가 |
|---|---|---|
| **Q1** | **PG 벤더·요금·플랜** (D3) | A1 의 선행이고, A1 없이는 **prod 에서 프로세스가 안 뜬다.** 최장 리드타임 |
| **Q2** | **종료 고객 는 파일럿 고객이 되나** | 브랜드를 마이파이소로 되돌리나 / 테넌트별 테마(화이트라벨 신설)로 가나 / 이 브랜치를 `main` 에 머지하나. `PLAN_55:46` 의 *"종료 고객 유지 · 머지 금지"* 는 **시연 기간 한정** 결정이라 그 뒤가 비어 있다 |
| ~~**Q3**~~ | ~~S11·S15·S16 은 살아 있나~~ | ✅ **추가 조사로 해소**(§6.5) — D2 가 등급을 명시했고, S11 은 `[surface]/labor` 에 A등급으로 살아 있다. 남은 것은 S15(파일럿 리포트)·S16(내부용) 둘이고 **둘 다 등급상 MVP 밖**이다 |
| **Q4** | **첫 출시 형태** — 파일럿 3매장 / 종료 고객 12매장 / 공개 | 배포 규모·보안 게이트 순서·과금 시점이 갈린다 |
| **Q5** | **에이전트 쓰기의 범위** — 결정 3번이 *"되도록"* 인데, R3 6종 전부인가 일부인가 | A3~A6 의 설계가 갈린다 |
| **Q6** | `test_app_hardening` 실명 센서(A11)를 **시연 전에 고칠까 시연 후 묶음에 넣을까** | 한 줄이고 위험 없음 |

---

## 12. 이 진단이 틀렸을 수 있는 자리

🔒 §2.3 에서 이미 **틀린 주장 5건**을 걸러냈다(그중 셋이 작성자 오류). 아래는 **아직 안 걸러진** 자리다.

1. **전체 pytest 를 돌리지 않았다.** §3 의 5,265 는 *수집* 개수이지 *통과* 개수가 아니다. 최근 통과 근거는 CI 기록(§9.4)이고 그것은 **main 기준**이다 — 이 브랜치 148 커밋 중 CI 는 2회만 돌았다.
2. **`"empty + 양성대조 없음"` 175개 파일이 전수 미검토**다(§7.2). 두 번째 실명 센서가 그 안에 있을 수 있다.
3. **RLS 커버리지 167/167 은 SQL 텍스트 분석**이지 실 스키마 조회가 아니다. 확장이 만드는 테이블 등 마이그레이션 텍스트 밖의 경로는 놓쳤을 수 있다. 정책의 `USING`/`WITH CHECK` **의미적 정확성**은 검증하지 않았다(행동 테스트 469건에 위임).
4. **MCP/sandbox 실물 부재는 "레포 안 증거 없음"** 에 근거한다. `gcloud` 인증이 없어 GCP 콘솔을 직접 못 봤다.
5. **`[surface]` 의 22개 URL 중 1개만 실측**했다(§6.3). 나머지 21개의 실제 상태는 미확인이다.
6. **`e2e/demo/**`·`e2e/qa/**` 는 얕게만 봤다**(TypeScript, 진단 06 자진 명시).
7. **동명 함수 33쌍 중 4쌍만 확인**했다. 표본 4개 중 3개가 오판이었으므로 나머지를 중복으로 단정하면 안 된다.
8. **작업 트리가 다른 세션과 공유 중이다.** 진단 도중 30개 이상 파일이 unstaged 수정 상태였다(§7.3). 이 리포트의 코드 인용은 **읽은 시점의 상태**다.
9. **lab01 화면 확인은 사실상 포기했다**(진단 01 자진 명시) — `lab01`·`review_labor_calculation` 문자열이 `web/` 에 0건이라는 것만 확인했다.
10. **`grant_api_fetch`(BizinfoDriver)** — AGENTS.md 는 실배선·live 검증 완료라고 적는다. 사실이라면 mon03 에 도구가 하나 더 있을 수 있다(진단 02 자진 명시).
11. ~~`deep_agent_jobs.py` 동명 두 파일 미비교~~ → ✅ **해소** — 156줄 vs 701줄, 클래스가 다르다(`PostgresDeepAgentJobService` = API 표면의 조회·취소 / `PostgresDeepAgentJobStore` = 런타임 저장소). **중복 아님.** 다만 `_TERMINAL = frozenset({"completed","failed","cancelled","timed_out","budget_exhausted"})` 가 **양쪽에 똑같이 두 벌** 있다(`api:27` · `agents:94`) — 작은 단일출처 위반.
12. ~~동명 33쌍 중 29쌍 미확인~~ → ✅ **해소** — `ast` 로 전수 비교했다. **AST 덤프가 동일한(=진짜 복붙) 쌍은 0건**, 33개 전부 **이름만 같고 본문이 다르다.** 가장 많이 겹친 `test_the_inventory_is_not_empty`(7곳)는 이 레포의 **양성 대조 관용구**이지 중복이 아니다. 진단 06 이 지목한 entrypoint 쌍도 dump 1677 vs 1802 로 *유사하나 표류한* 상태 — 삭제가 아니라 리팩터 후보다.
13. **`e2e-harness-kit/` 의 성격을 추정으로 판정했다**(§8.5) — 배포용 스냅샷인지 방치된 사본인지 확인 안 함.
14. **GCP 콘솔 미확인** → 📌 **조사 불필요로 종결**(태환, 2026-08-27: *"GCP쪽은 아직 준비 안되어있어"*). 즉 §10 B그룹의 "레포 안 증거 없음" 판정이 **사실과 일치**한다.
15. **`openapi` 218 operation 의 소비자 분석은 근사치다**(진단 07 자진 명시) — 라이브 서버를 띄우지 않았다.
16. **브랜드 형태 토큰(pill 반지름)이 마이파이소 원래 값과 다른지 직접 대조하지 않았다**(§8.6) — `globals.css:1012` 의 브랜드 귀속 주석으로 추론했다.

### 12.1 남은 것 중 **계획을 바꿀 수 있는 것** (우선순위 있음)

위 16개 중 대부분은 정밀도 문제다. 아래 다섯은 **결론이 달라질 수 있는** 것들이다:

| # | 무엇을 | 왜 계획을 바꾸나 | 언제 |
|---|---|---|---|
| **R1** | **전체 pytest 1회** | 5,265 는 *수집*이다. 이 브랜치 CI 2회 이후 커밋이 계속 쌓였다 — **계획의 기준선이 초록인지 빨간지를 모른다** | 지금 가능(16~20분, 다른 pytest 세션과 충돌 금지) |
| **R2** | **에이전트 쓰기 경로 로컬 종단 관통 1회** | 계약은 확인했으나 `run 생성 → 도구 호출 → HITL → 승인 → outbox → 부작용` 을 흘려 본 적이 없다. 이 레포는 정확히 그 자리에서 [[two-guards-cancel-each-other]] 를 겪었다 | 시연 후 |
| **R3** | **`[surface]` 22개 URL 전수** | §6.3·§6.5 의 덩어리가 **얼마나 큰지 모른다**. 5개만 확인됐다(int01·GRO-02·INT-03·EXE-03·**S11**). 승격 대상 수가 범위를 직접 바꾼다 | 지금 가능 |
| **R4** | **B등급 24장 실증** | *"배선이 있다 ≠ 배선이 돈다"* 의 **남은 절반**. A 20장만 실 PG 완주가 증명됐다 | 시연 후 |
| **R5** | **`"empty + 양성대조 없음"` 175개 중 `test/security`·`test/harness` 잔여** | **첫 실명 센서가 보안 가드였다.** 두 번째가 있다면 그것도 보안일 수 있다 | 지금 가능 |

### 12.2 이번 진단이 **아예 보지 않은 영역**

정확성·배선·보안만 봤다. *"production level"* 에 필요한 아래 다섯은 **한 줄도 조사하지 않았다** — 기능 목록에 안 잡히므로 계획에 넣을지는 **범위 판단(사용자)** 이다:

1. **성능·부하** — 동시 사용자 한계, 느린 쿼리
2. **백업·복구** — RPO/RTO 정의, 실 매장 데이터 유실 시나리오
3. **비용 모델** — 매장당 LLM 호출 비용 (§5 의 *"대화 경로 지출이 월 예산에 안 쌓인다"* 가 여기 걸린다)
4. **장애 대응** — 알림·runbook·on-call
5. **데이터 마이그레이션** — 기존 매장 데이터 이관 경로

---

## 13. 추가 조사 로그 (초판 이후)

> 🔒 이 절은 **덧붙이기만 한다.** 초판의 판정이 뒤집히면 원문을 지우지 않고 **취소선 + 정정**으로 남긴다 — 무엇이 언제 왜 바뀌었는지가 다음 사람에게 필요하다.

### 13.1 2026-08-27 · 1차 추가 조사 — §11 의 "확인만 하면 되는 것" 4건

| 항목 | 결과 | 리포트 반영 |
|---|---|---|
| GCP 콘솔 실제 상태 | 📌 **조사 불필요로 종결** — 사용자 확인(*"GCP쪽은 아직 준비 안되어있어"*). §10 B그룹의 "레포 안 증거 없음" 판정이 사실과 일치 | §12-14 |
| `deep_agent_jobs.py` 동명 두 파일 | ✅ **중복 아님** — 156줄/`PostgresDeepAgentJobService`(API 조회·취소) vs 701줄/`PostgresDeepAgentJobStore`(런타임 저장소). 🟡 다만 `_TERMINAL` frozenset 이 **양쪽에 똑같이 두 벌**(`api:27`·`agents:94`) | §12-11 |
| 동명 테스트 함수 33쌍 | ✅ **진짜 복붙 0건** — `ast` 전수 비교로 33개 전부 이름만 같고 본문이 다름. 최다 중복 `test_the_inventory_is_not_empty`(7곳)는 **양성 대조 관용구**로 오히려 권장 습관 | §12-12 |
| S11·S15·S16 폐기 여부 | 🔴 **초판 판정이 틀렸다 — §6.5 전면 개정** | §6.5 · §11 Q3 |

**S11 건이 이번 추가 조사의 수확이다.** 초판은 *"조용히 사라졌고 폐기 결정 문서가 없다"* 고 적었는데:

1. **결정 문서는 같은 파일 안에 있었다** — `SSOT_제품정의.md` 의 **D2**(*"1차 필수=S1~S9 / S10~S15 우선 / S16 내부"*). 셋 다 애초에 MVP 밖으로 명시 분류돼 있었다.
2. **S11 은 사라지지도 않았다** — `[surface]/labor` 에 살아 있고, 백엔드·BFF 가 전부 있으며, 진단 03 이 **A등급**(실 PG 완주 실증)으로 매겼다.

🥇 **그 결과 §6.3 의 `[surface]` 덩어리가 넷에서 다섯으로 늘었고, 그중 하나는 이미 A등급이다.** 이 덩어리의 처방은 "구현" 이 아니라 **"제품 내비에 꽂기"** 라는 것이 더 단단해졌다.

🔒 **초판이 왜 틀렸나** — 화면 인벤토리 두 벌(`SSOT_제품정의` 16장 vs `SPEC_화면_배선` 48장)을 대조하며 *"양쪽에 없으면 없는 것"* 으로 판정했는데, **`[surface]` 라우트가 두 인벤토리 어디에도 등재되지 않은 제3의 표면**이었다. 같은 병이 §6.3 에서 이미 관측됐는데도 §6.5 에는 적용하지 못했다 — *"레포 어딘가에 정답이 있다 ≠ 그 정답이 모든 소비자에 반영됐다"*(§7.1)가 **이 리포트 자신에게도** 적용된 사례다.

### 13.2 2026-08-27 저녁 · 시연 종료 후 진단 (§14 실행)

**환경 사실** — 진단 시작 시점: 시연 서버 2개가 살아 있었다(Next dev PID 39888 · `run_local_dev_api.py` PID 50416, `/healthz` 200). 다른 pytest 세션은 없었다(python 프로세스는 전부 MCP 서버). `src/`·`test/`·`scripts/` 에 **미커밋 수정 49건** — 이 결과들은 **그 작업 트리 상태에 대한 측정**이다.

#### ✅ P13 — `[surface]` 22개 전수 → **승격 대상은 6장**

`surfaces.ts` 최상위 키 **22개**, 그중 `LiveFeatureSurface` 가 실제 백엔드로 fetch 하는 것은 **11개**(`schedule`·`labor`·`margin`·`grants`·`orders`·`reviews`·`monitoring`·`forecast`·`franchise`·`social`·`location`). 나머지는 **정적 프로토타입 문자열**이다(`monitoring` 정의에 `'₩2.84M'` 이 하드코딩돼 있다 — 그런데 `monitoring` 은 live 목록에도 있어 **정적 정의는 껍데기이고 실제로는 라이브로 덮인다**).

제품 셸에 **동등 라우트가 없는 8장**:

| 키 | 제목 | LFS | BFF | 판정 |
|---|---|:--:|:--:|---|
| `labor` | 인건비·노무 요약 | ✅ | ✅ | **승격 대상** — §6.5 의 S11. 이미 **A등급** |
| `social` | SNS 콘텐츠 | ✅ | ✅ | **승격 대상** (GRO-02) |
| `monitoring` | 매장 모니터링 | ✅ | ✅ | **승격 대상** (int01) |
| `forecast` | 수요·인력 예측 | ✅ | ✅ | **승격 대상** (int02) |
| `location` | 상권·입지 브리프 | ✅ | ✅ | **승격 대상** (INT-03) |
| `franchise` | 프랜차이즈 로드맵 | ✅ | ✅ | **승격 대상** (EXE-03) |
| `tax` | 세무 검토 패키지 | ❌ | ❌ | **정적 껍데기** — openapi 에 `tax` 경로 **0건** (MON-01) |
| `reports` | 파일럿 리포트 | ❌ | ❌ | **정적 껍데기** — openapi 에 `report` 경로 **0건** (S15) |

🥇 **답: 승격 대상 6장.** 계획의 한 덩어리 크기가 확정됐다 — "구현" 이 아니라 **"제품 내비에 꽂기"** 6건.
🔒 `tax`·`reports` 를 보고 *"§6.5·진단 04 가 또 틀렸나"* 를 의심했으나, **백엔드가 0건**이라 두 판정(*"MON-01 은 흔적조차 없다"*·*"S15 미구현"*)은 **유지된다.** 정밀도만 올라갔다.

#### 🔴 P15 — `retrieve_*` 는 **비어 있다.** 그리고 하마터면 반대로 결론 낼 뻔했다

`storeos_dev` 실측: **`agent_store` 37행** (12 매장 × 3키 + shared 1).

| 키 | 행수 | 대응 도구 |
|---|---:|---|
| `/profile/store.json` | 12 | `retrieve_store_profile` |
| `/criteria/operations.json` | 12 | `retrieve_criteria` |
| `/operations/manual-checks.json` | 12 | `retrieve_owner_operations` |
| `/notices/collected.json` | 1 | `retrieve_external_notice` |
| *(`/ledger/`)* | **0** | `retrieve_case_history` |

**37행을 보고 *"PLAN_58 의 '0행' 주장이 낡았다'* 로 판정할 뻔했다.** 쓴 주체를 추적하니 뒤집혔다:

```
read_store_facts        → 호출자 1곳: scripts/seed/seed_franchise_demo.py
read_manual_check_facts → 호출자 1곳: scripts/seed/seed_franchise_demo.py
read_notice_facts       → 호출자 1곳: scripts/seed/seed_franchise_demo.py
```

🔴 **`ObservationProjector` 의 유일한 실질 호출자가 시연 시드다.** 즉 그 37행은 **시연을 위해 심어진 것**이고, 프로덕션에는 채우는 경로가 없다. `StoreLedger`(case_history)는 반대로 **production 배선이 3곳**(`composition.py`·`container.py`·`mcp/server.py`)인데 **0행**이다 — §5.3 의 *"agent run 이 한 번도 안 돈다"* 와 정확히 일치한다.

> 🥇 **§5.1 의 판정이 실측으로 확인됐다** — 에이전트가 실제로 쥐는 8개 도구 중 5개(`retrieve_*`)는 프로덕션에서 빈 결과를 준다. [[readers-without-a-writer]] 의 교과서적 사례이고, **행 수만 보고 판정했으면 정반대로 적었을 것**이다.

#### ✅ P16 — 공백이 아니었다 (질문이 잘못 세워졌다)

`notification-inbox.ts` 가 설계를 명시한다: *"알림함은 **브리핑을 다르게 자른 뷰**다. 백엔드 `/v1/notifications` 는 존재하지 않는다 — 만들면 동일 사건 1카드 원칙을 코드로 어긴다. 푸시·메일 발송은 별개 경로이고 outbox 가 소유한다."*

실측: 브리핑(`manager.py:1829`)이 읽는 표는 `approval_requests`·`graph_runs`·`outbox`·`manager_cases`·`driver_calls`·`store_metrics` 등이고 **`notification_deliveries` 는 없다.** 두 경로가 의도적으로 분리돼 있다. §5.2 의 ❓ 는 **해소**한다.

#### ✅ P17 — 웹 스위트 전부 통과 · **그리고 BFF 관통을 처음으로 실행했다**

| 스위트 | 결과 |
|---|---|
| `pnpm typecheck` (web+mobile+e2e) | **exit 0 · 오류 0줄** (⚠️ 아래 계측 주의) |
| `pnpm --dir web test:unit` (vitest) | **2,074 passed · 5 skipped** (162 파일 통과 · 2 skip) |
| `node --test web/lib/e2e-mock.test.mjs` | **7 passed** (vitest 가 안 집는 파일 — 따로 안 부르면 영원히 안 돈다) |

⚠️ **계측 주의**: 처음에 `EXIT=$?` 를 `\| tail` **뒤**에 뒀다 — 그것은 `tail` 의 종료코드다([[pipe-eats-the-exit-code]]). 파이프 없이 다시 돌려 **진짜 exit 0** 을 확인했다.

🥇 **skip 되던 2개가 무엇인지 확인하고 실제로 돌렸다.** `web/test-support/*.pg.integration.test.ts` 는 `describe.skipIf(STOREOS_BFF_PG_INTEGRATION !== '1')` 로 잠겨 있었다 — **BFF→백엔드 관통을 자동화된 형태로 검증하는 유일한 자산**이다. 시연 백엔드(:8080)가 살아 있는 동안 켜서 돌렸다:

```
Tests  3 passed | 2 failed (5)
```

**두 실패는 제품 결함이 아니라 입력 부재다:**

| 실패 | 사유 |
|---|---|
| `returns the exact durable ManagerCase…` | `expected 401 to be 200` — **유효 토큰이 없다.** 백엔드의 실 JWT 검증이 정상 작동한 것 |
| `플래그 off → 503` | `STOREOS_BFF_GATED_API_URL` 미설정 — 플래그가 꺼진 **두 번째 백엔드 인스턴스**가 필요하다 |

🥇 **그리고 `연결 실패 → 502` 가 통과했다.** 이것이 §9.4 가 지적한 *"프록시가 0회 실행"* 공백을 **처음으로 실제로 뚫은 증거**다 — BFF 프록시 코드가 실행돼 실 백엔드에 HTTP 로 닿았고, 502(도달 실패)와 401(도달 후 거절)을 **구분**했다.

#### ✅ P1 — **전체 pytest 그린. 기준선이 확정됐다**

```
PYTEST_EXIT=0
5242 passed, 23 skipped, 9 warnings in 1533.22s (0:25:33)
```

🥇 **수집 5,265 = 통과 5,242 + skip 23.** 숫자가 정확히 맞으므로 **조용히 사라진 테스트가 없다**([[refactor-blinds-the-sensor]] 의 두 번째 얼굴 — `git diff` 없이 알 수 있는 유일한 신호). 실패·에러 **0건**.

🔒 **이 그린이 무엇에 대한 진술인가**: 이 브랜치의 **미커밋 수정 49건을 포함한 현재 작업 트리**다. `main` 도, 마지막 CI 커밋도 아니다. 그리고 §3 의 *"수집이지 통과가 아니다"* 단서는 **이제 해소된다.**

📊 2026-07-13 CI 의 `1,486 passed` 대비 **3.5배**. 그 사이 성장분이 전부 그린이다.

#### ✅ P14 — 후보 15건 중 4건 뮤테이션 검증 → **전부 살아 있음**

| 대상 | 탐침 | 판정 |
|---|---|---|
| `test_langfuse_boundary.py` | 에이전트 트리에 `langfuse` 토큰 삽입 | **CAUGHT ✅** (1 failed / 3 passed) |
| `test_trace_sink_destination.py` | `src/` 에 `cloud.langfuse.com` 하드코딩 | **CAUGHT ✅** (1 failed / 13 passed) |
| `test_agent_container_wiring.py` | `settings.review_model` 읽기 삽입 | **CAUGHT ✅** (1 failed / 4 passed) |
| `test_domain_import_order.py` | *(진단 06 이 이미 확인)* | **CAUGHT ✅** |

🔴 **세 번째는 처음에 MISSED 로 나왔고, 그것이 내 오류였다.** 첫 탐침으로 `_MUTATION_MODEL = "deepseek-v4-flash"`(하드코딩 모델명)를 심었는데, 그 테스트가 실제로 찾는 것은 **`settings.<모델슬롯>` 읽기**였다(`_MODEL_SLOT_FIELDS = ("analyst_model","review_model","concierge_model","searcher_model")`). **검사 대상이 아닌 것을 심고 "안 잡았다" 라고 적을 뻔했다** — [[mutation-instrument-lies]] 의 정확한 형태다. 검사 본문을 읽고 올바른 모양으로 다시 걸자 CAUGHT 였다.

🔒 **원복은 바이트 복원 + `git status --porcelain` 으로 확인했다.** `git checkout`/`restore` 는 쓰지 않았다([[checkout-head-destroys-session-work]]). `test_donor_reachability.py` 는 **다른 세션이 수정 중**이어서 대상에서 제외했다.

**결론**: `test_app_hardening` 의 실명은 **지금까지 확인된 범위에서는 고립된 사례**다 — 검증한 4건이 전부 살아 있었다. 그리고 **내 스캐너의 위양성률이 높다**(15건 중 최소 4건이 위양성). ⚠️ 나머지 **11건은 미검증**이다.

#### (참고) 좁히기 과정 — 휴리스틱이 세 번 바뀌었다

`test/security`·`test/harness` 의 테스트 함수 **602개**를 `ast` 로 훑었다.

| 단계 | 건수 | 왜 |
|---|---:|---|
| 1차 휴리스틱(빈 단언 + 함수내 양성대조 없음) | 181 | ❌ **너무 헐렁했다** — 구성된 입력에 대한 정상 보안 단언까지 잡았다 |
| 2차(레포·DB **열거** 기반으로 한정) | 35 | `test_app_hardening` 의 실명이 정확히 이 형태였다(`app.routes` 열거) |
| 3차(양성 대조를 **파일 단위**로 — 이 레포 관용구) | **15** | 후보 |

#### 🧹 시연 서버 정리 (E2E 선행)

`§14.1` 이 적어 둔 대로 시연 서버 둘을 멈췄다 — **소유를 먼저 증명하고**(`Win32_Process` 로 명령줄·부모 확인: Next dev PID 39888 · `run_local_dev_api.py` PID 50416) 종료했다. `:3000`·`:8080` 해제 확인. `web/.next` 는 `dev/` 만 있고 `BUILD_ID`·`export-marker.json` 이 없어 **프로덕션 산출물과 섞이지 않은 상태**였다(섞이면 테스트 표면이 404 가 된다).

#### ⏳ 진행 중 · 대기

| 항목 | 상태 |
|---|---|
| **P5 `e2e:test`** | 진행 중 |
| P4 `e2e:live` | 대기 — `storeos_live` 마이그레이션·시드 선행 필요 |
| P2 `e2e:demo` · P3 `e2e:rehearsal` | 대기 |
| P18 qa 수동 스위트 | 대기 |

---

### 13.3 2026-08-27 · 사용자 결정 반영 — 계획 수립 단계

> 🔒 여기부터는 **진단이 아니라 결정**이다. 결정이 위 판정 중 하나를 뒤집었으므로
> 그 자리를 취소선 대신 **대조표**로 남긴다 — 판정 자체는 그때의 근거로 옳았고,
> 바뀐 것은 전제다.

**결정 8건** (정본 = `docs/plans/PLAN_60_production_transition.md` §0.1)

| # | 결정 |
|---|---|
| U1 | 구현 우선순위 없음 — 순서대로 |
| U2 | 기획된 **모든** 기능을 production level. 기능은 더 추가될 예정 |
| U3 | AI Agent 는 되도록 **쓰기 도구 호출까지** |
| U4 | 종착점 = **코드·배선 완결**(게이트 열리면 즉시 뜨는 상태). GCP 는 병렬 트랙 |
| U5 | 종료 고객 = **실고객**. 현 디자인 유지. 역할별 화면 구분·커스터마이징은 후속 |
| U6 | **카카오 기능 제외** |
| U7 | 지원사업은 **자동 제출만 제외** — 기능 유지 |
| U8 | 알림은 **앱 안 알림함만** |

#### 🔴 결정이 뒤집은 판정 1건 — A9

| | 초판 (§13.2 P16) | U8 이후 |
|---|---|---|
| 판정 | 🟡 **갭이 아니다** | 🔴 **갭이다** |
| 근거 | 알림함은 브리핑을 재단한 뷰이고, 별도 알림 저장소를 안 만든 것은 *"같은 사건이 두 개의 할 일로 보인다"* 를 막는 **의도적 설계**(`web/lib/notification-inbox.ts:1-20`) | 외부 채널(카카오·SMS·이메일·푸시)을 전부 뺐으므로 **in-app 이 유일한 도달 경로**인데, `notification_deliveries` 를 읽는 곳이 `web/` 에 **0건** |

🔒 **초판 판정은 그때의 전제에서 옳았다.** 외부 채널이 살아 있는 세계에서는 in-app 이
유일 경로가 아니었고, 중복 금지 원칙이 더 큰 값이었다. **전제가 바뀌자 같은 사실이 다른
결론을 낳았다** — 판정을 지우지 않고 남기는 이유가 이것이다.

⚠️ 그리고 이것은 [[readers-without-a-writer]] 의 **거울상**이다. writer 는 셋
(`drivers/notify.py:69` · `runtime/tool_execution.py:214` · `runtime/schedule_approval.py:479`)
이고 reader 가 0 이다. 진단이 P16 에서 *"브리핑이 이 테이블을 안 읽는다"* 를 이미 관측했는데
**갭으로 세지 않았다** — 관측은 맞았고 해석이 전제에 묶여 있었다.

#### 결정이 지운 것

| 항목 | 처분 |
|---|---|
| **A′3** 브랜드 되돌림 (텍스트 7곳 + 로고 + 색상·형태 토큰 + 짝 테스트) | ⚫ **삭제** (U5) — 종료 고객 디자인이 제품 디자인이다 |
| **D4** 카카오 비즈니스 채널·템플릿 심사 | ⚫ **소멸** (U6) |
| **Q1~Q6** | ✅ 전부 해소 — Q1(PG)=D3 게이트 유지 · Q2=U5 · Q3=§6.5 · Q4=U4 · Q5=U3·U6·U7 · Q6=P0.4 |
| **§12.2** 5영역 (성능·백업·비용·장애·이관) | ⏭ **후속 트랙** (U4) — 종착점이 코드·배선이므로 운영 국면 별도 계획 |

#### 계획 수립 중 추가로 측정한 것

| 무엇 | 결과 |
|---|---|
| **카카오 코드 표면** | **3파일** — 계획서 1(`PLAN_09`) + 보안 테스트 2. 실구현 0 ⇒ U6 의 비용은 0 |
| **지원사업 코드 표면** | **57파일** — 도메인 엔티티·`BizinfoDriver`·API 9라우트·BFF 4·화면 3장·컴포넌트 2. `POST /v1/grants/dossiers/{case_id}/manual-submission` 이 **이미 사람 제출 경로** ⇒ U7 의 추가 작업 거의 0 |
| **`commit_grant`** | 어느 capability 의 `tool_names` 에도 **미배정**이나 `test/` 참조 **0건** ⇒ 지금은 **우연**. U7 을 지키려면 센서가 필요하다 (PLAN_60 P0.2) |
| **에이전트 지시 × run 생산자** | `mon03`·`exe01` = 지시 O·생산자 X / `peo02` = 문구만 / `lab01` = D1 게이트 / **`peo01` = 영원히 제외가 *의도*** — `instructions.py:18` 이 명시하고 `test_prepared_decision_consumer.py` 가 부재를 지킨다. `schedules.py:2852` 의 run 은 **결정론 경로**이지 에이전트 run 이 아니다 |
| **`retrieve_*` 5종** | 🔒 **문자열 grep 0건은 도구가 없다는 뜻이 아니었다** — `retrieval.py:89` 가 `retrieval_tool_name(entry.key)` 로 **이름을 조립**한다([[assembled-paths-erase-the-caller]]). 실행 구현은 있고 없는 것은 **읽을 행**이다. §5.1 판정 유지 |
| **CI 실황** | 마지막 실행 **2026-08-21**(6일 전). 이후 커밋에 **0회**. `origin/main` 대비 **137 커밋 앞섬**, PR #36 은 MERGED 로 닫힘 ⇒ 새 draft PR 필요 (PLAN_60 P0.5) |

🥇 **`peo01` 건은 하마터면 오진이 될 뻔했다.** production run 생산자가 있는 것을 보고
*"지시와 생산자가 엇갈렸다"* 로 결론낼 뻔했는데, **코드가 이미 각 항목의 이유를 적어
두고 있었다.** 두 목록을 겹쳐 보고 나온 결론은 [[grep-shaped-conclusions]] 의 형태다 —
겹치기 전에 각 항목이 자기 이유를 갖고 있는지 먼저 읽어야 한다.

---

### 13.4 2026-08-29 · PLAN_60 P7 종료 — 종착점을 테스트로 못박았다

> 🔒 이 절은 **진단의 종료 기록**이다. 진단이 제기한 것 중 무엇이 센서가 됐고 무엇이
> 왜 안 됐는지를 적는다. 안 된 것을 안 적으면 다음 사람이 이 문서를 완료로 읽는다.

**§1 종착점 T1·T2·T3 의 현재**

| | 상태 | 어디 |
|---|---|---|
| **T1** prod 조립 성공 | 🔴 **막힘 — 코드가 아니라 사람** | `test_prod_assembly.py` 가 *"유일한 잔여 차단이 B1"* 을 단언한다. 벤더가 정해지면 그 테스트가 빨개지며 다음 할 일을 지목한다 |
| **T2** 외부 부재 시 동작 | ✅ 센서 | `test/readiness/test_external_absence_matrix.py` (7 tests) |
| **T3** 게이트 활성화 지도 | ✅ 센서 | `test/harness/test_gate_activation_map.py` (7 tests · 게이트 **12건**) |

**🔴 P7.4 가 진단이 보지 못한 결함을 하나 찾았다.**

진단 §10 C그룹은 시크릿을 *"값만 넣으면 되는 것"* 으로 분류했다. 그런데 **넣어야 할
값의 목록 자체가 틀려 있었다** — 런타임 시크릿 이름이 네 곳에 있고 넷이 **완벽히
일치했는데**, 넷 중 어느 것도 *조립이 실제로 요구하는 것*에서 나오지 않았다. 4개가
빠져 있었고(`AT_REST_KEY`·`STOREOS_PHONE_HASH_PEPPER`·`NAVER_CLIENT_ID/_SECRET`),
그 상태로 배포하면 **컨테이너가 부팅에 실패**한다.

⚠️ 진단이 이걸 못 본 이유가 중요하다 — 진단은 **목록을 읽었다.** 목록끼리는 합의하고
있었으므로 읽어서는 보이지 않는다. 보려면 **소비자에서 역추적**해야 했다
([[sync-list-cannot-count-itself]]). 넷째 변을 이제
`test/unit/deploy/test_deploy_covers_prod_requirements.py` 가 채운다.

🔴 그리고 그 수정 중에 **내 손에서 결함이 하나 더 났다.** 결제 쓰기용 소유자 롤 DSN 을
런타임에 배선했는데, 그 시크릿은 migration SA 에게만 grant 돼 있고 부트스트랩이 api SA
접근을 **명시적으로 revoke** 한다. 이름을 `--set-secrets` 에 적는 것만으로는 컨테이너가
읽지 못한다 — 되돌리고 **권한 결정**으로 등재했다(사람이 골라야 한다).

**측정 (2026-08-29)**

| 스위트 | 결과 |
|---|---|
| `pytest` 전체 | **4,461 passed · 959 skipped · 3 failed** (247초) |
| `pnpm typecheck` | ✅ |
| `pnpm --dir web test:unit` | **2,090 passed · 5 skipped** |
| `node --test web/lib/e2e-mock.test.mjs` | **7 passed** |
| `pnpm run e2e:test` | **226/227 · 225/227** (2회) — 실패는 매번 **다른 테스트**의 `apiRequestContext.post: read ECONNRESET` |
| `e2e:live` · `e2e:demo` · `e2e:rehearsal` | 🔴 **불가** — 이 기계에 테스트 Postgres 가 없다(Docker 데몬은 떴으나 컨테이너 0개) |
| CI | 🔴 **불가** — Actions 분 2,000/2,000 소진, 2026-09-01 초기화 |

⚠️ **pytest 실패 3건은 전부 `test/unit/test_demo_seed_failure_is_loud.py`** 이고, 그
스크립트(`seed_franchise_demo.py` +538줄)와 테스트는 **다른 세션의 미커밋 작업**이다.
원인은 `ConnectionRefusedError`(로컬 서버 부재)다.

⚠️ **웹 E2E 의 실패는 `ECONNRESET` 이고 매번 다른 테스트에서 난다** — `AGENTS.md` 가
적어 둔 전송 서명이다. 🔴 다만 그 문서가 말한 *"곧바로 다시 돌리면 깨끗하다"* 는
**오늘 성립하지 않았다**(1건 → 2건). 서버측 치명 신호(`uncaughtException`·Turbopack
패닉)는 없고 `web/.next` 도 `dev/` 뿐이라, 죽어 가는 서버가 아니라 **워커 11개가 cold
`/api/test/seed` 컴파일을 두드리는 쪽**으로 보인다. 🔒 CI 는 `workers: 1` 이라 이 조건이
성립하지 않는다 — 그래서 CI 는 조용하고 로컬만 빨갛다. **재시도로 삼키지 않았다.**

🔒 **그래서 이것을 clean full run 이라 부르지 않는다.** 남의 미커밋 작업이 섞인 트리에서
잰 숫자다([[working-tree-is-not-mine-alone]]). 돌리지 못한 셋을 초록이라 적지도 않는다.

---

### 13.5 2026-08-29 · §12.2-3 의 절반이 닫혔다 — 그리고 **진단의 문장이 실제보다 좁았다**

§12.2-3 은 비용 모델을 *"보지 않은 영역"* 으로 미루면서 괄호에 §5 의 한 줄을 달았다:
*"대화 경로 지출이 월 예산에 안 쌓인다."* PLAN_60 P5.3 으로 그것을 닫으러 갔더니
**공백이 그 문장보다 넓었다.**

| 실측(2026-08-29) | 진단의 문장이 주는 인상 |
|---|---|
| 기간 지출을 합산하는 질의 **전 트리 0건** | *"대화 경로만"* 안 쌓인다 |
| 운영 대시보드 *"이번 달 사용액"* = **하드코딩 `None`** | 화면은 이미 답하고 있다 |
| run 경로도 행만 남고 **아무도 월 단위로 세지 않음** | run 경로는 쌓인다 |

🔴 **이름이 반대를 가정하게 만들었다.** 컬럼 이름이 `monthly_model_budget_krw` 인데
실제 쓰임은 `min(호출당 상한, 월 상한)` — **호출당 상한**이었다. 월간이라는 단어가
*"월 단위로 무언가 일어난다"* 를 읽는 사람 머릿속에 넣는다([[whose-limit-is-this]]).

✅ **닫은 것(회계)**: `model_spend_events`(migration 0096, append-only·RLS·`actor_id` 없음) +
대시보드가 두 원천을 **서울 기준** 달 경계로 합산. 되읽기까지 검증
(`test/integration/test_model_spend_accumulates_pg.py` 5 tests, 실 PG).

⚠️ **닫지 않은 것(집행)**: 월 누적으로 **막는 자리는 지금도 0곳**이다(막는 것은
`max_runs_per_day` = run **개수**). 그 부재는 산문이 아니라 센서로 등재했다 —
`test_cost_still_blocks_nothing`. 그 단언이 빨개지면 결함이 아니라 *"누군가 집행을
만들었다"* 는 뜻이다([[register-gaps-as-sensors]]).

🥇 **덤으로 결함 1건이 나왔다.** `build_model_gateway(budget_ledger=…)` 가 그 인자를
`if conn_factory is not None:` 블록 **안**에서만 처리해, 대화 경로(=`conn_factory` 를
일부러 안 넘긴다)의 주입이 **조용히 버려지고 있었다.** 호출부는 옳았고 소스를 읽는
센서도 초록이었다 — 결함이 호출부 **반대편**에 있었기 때문이다
([[wiring-exists-vs-wiring-runs]] 세 번째 형태). 센서를 런타임 동일성 검사로 바꿨다.

§12.2 의 나머지 넷(성능·백업·장애·이관)은 여전히 **범위 판단 대기**다.

## 14. 시연 종료 후 진단 목록

> 오늘(2026-08-27) 저녁 시연이 끝난 뒤 돌릴 것. **왜 시연 중에는 못 하는가**를 함께 적는다 — 이유를 안 적으면 다음에 누군가 시연 중에 돌린다.

### 14.1 🔴 반드시 시연 후 — 시연 환경을 파괴한다

| # | 무엇을 | 왜 시연 중 금지인가 |
|---|---|---|
| **P1** | **전체 pytest 1회** (R1) | `clean_db` 가 테스트마다 **121테이블 TRUNCATE** 한다. 공유 DB 를 쓰면 시연 데이터가 사라진다. ⚠️ 동시에 두 세션 금지(`DROP SCHEMA` 경합) |
| **P2** | **`pnpm run e2e:demo`** (16 spec) | `reset` 프로젝트가 `auth` **앞**에 서서 버려진 run 취소·아티팩트 핀 갱신·케이스 정리를 한다 — **시연 데이터를 직접 건드린다** |
| **P3** | **`pnpm run e2e:rehearsal`** | 상동. 게다가 쓰기 flow 라 근무 주기·근거·발주를 새로 만든다 |
| **P4** | **`pnpm run e2e:live`** (12 spec) | `storeos_live` 를 **테넌트 단위로 리셋**한다 |
| **P5** | **`pnpm run e2e:test`** (23 spec) | dev 서버를 띄운다 — **Next 16 은 같은 디렉터리에 dev 서버 둘을 거부**한다(포트가 달라도). 시연용 서버가 죽는다 |
| **P6** | **에이전트 쓰기 경로 종단 관통** (R2) | `graph_runs` 에 행이 생기면 브리핑에 **"자동 처리 중 N"** 이 올라간다 — **시연 화면이 바뀐다** |
| **P7** | **B등급 24장 실증** (R4) | live 스위트를 확장해야 하므로 P4 와 같은 이유 |

### 14.2 🟡 시연 후가 안전 — 소스를 만진다

| # | 무엇을 | 비고 |
|---|---|---|
| **P8** | **`web/.next-broken/` 삭제** (3.2GB) | ✅ 결정됨. 삭제 후 `pnpm --dir web build` 1회로 무해함 확인 |
| **P9** | **실명한 보안 센서 수정** (§7.1 · A11) | 한 줄. `app.routes` → `openapi()["paths"]` + 양성 대조 `assert len(ops) >= 150` |
| **P10** | **`playwright.capture.config.ts` 삭제** | 죽은 복제본(§8.3) |
| **P11** | **브랜드 되돌림 리허설(dry-run)** | 🔴 `globals.css` 색상·형태 토큰의 **상호의존이 미추적**이다. 실제로 되돌려 보고 `brand-tokens.test.ts`·`brand-shape.test.ts`·대비 검사가 어떻게 반응하는지 재야 **진짜 비용**을 안다. Q2 답이 "되돌린다" 일 때만 |
| **P12** | **`_TERMINAL` 중복 해소** | 작은 단일출처 위반(§13.1) |

### 14.3 🔵 지금도 가능하지만 시연 후가 조용함

| # | 무엇을 | 비고 |
|---|---|---|
| **P13** | **`[surface]` 22개 URL 전수** (R3) | 읽기 전용. **승격 대상이 5개인지 15개인지가 계획의 한 덩어리 크기를 정한다** |
| **P14** | **`"empty + 양성대조 없음"` 175개 중 `test/security`·`test/harness` 잔여** (R5) | **첫 실명 센서가 보안 가드였다** — 두 번째가 있다면 그것도 보안일 수 있다 |
| **P15** | **`retrieve_*` 5종이 정말 0행인가** | 실 DB 조회. §5.1 의 *"에이전트 읽기 도구 대부분이 빈 결과"* 는 계획서 인용이지 실측이 아니다 |
| **P16** | **`notification_deliveries` 의 사람 쪽 소비자** | §5.2 의 유일한 ❓. 쓰기는 일어나는데 도달하는지 모른다 |
| **P17** | **웹 스위트 3종** | `pnpm typecheck` · `pnpm --dir web test:unit` · **`node --test web/lib/e2e-mock.test.mjs`**(vitest 가 안 집는다 — 따로 부르지 않으면 영원히 안 돈다) |
| **P18** | **`playwright.qa.config.ts` 수동 스위트** (4 spec) | npm 스크립트가 없어 손으로만 돈다 — 이번 진단에서 실행 안 함 |

### 14.4 🥇 **시연 자체가 만들어내는 정보** — 놓치면 다시 못 얻는다

시연은 이 제품이 **사람 앞에서 돌아간 유일한 회**다. 끝나고 나면 아래는 기억에서만 회수할 수 있다:

| # | 무엇을 | 왜 |
|---|---|---|
| **P19** | **대본대로 안 된 지점 전수 기록** | 어떤 화면에서 멈췄나, 어떤 문구가 오해를 샀나. **결함 목록이자 UX 신호** |
| **P20** | **실제 LLM 호출의 지연·비용 관측** | §5 의 대화 표면이 실 DeepSeek 을 탔다. **매장당 비용 모델(§12.2-3)의 유일한 실측 표본**이 여기서 나온다 |
| **P21** | **대표·현장 질문 원문** | 무엇을 물었나가 **다음 기능 우선순위의 원자료**다. 사용자 결정 1번(*"우선순위 없음"*)은 지금 시점의 판단이지 영구 결정이 아니다 |
| **P22** | **시연 중 발생한 서버 오류·로그** | 재현 조건이 사라지기 전에 회수 |

⚠️ **P19~P22 는 코드가 아니라 사람이 기록해야 한다.** 시연 직후가 아니면 정확도가 급격히 떨어진다.

### 14.5 그리고 아직 **범위 판단이 필요한 것** (§12.2)

성능·부하 / 백업·복구 / 비용 모델 / 장애 대응 / 데이터 마이그레이션 — 다섯 다 *"기획된 기능"* 목록에 안 잡히지만 **production level 에는 필요**하다. 계획에 넣을지는 사용자 결정이다.

---

## 부록. 원 진단 보고서 위치

이 리포트는 7개 보고서(272KB)의 종합이다. 원문은 **`docs/audits/diagnosis_20260827_원본/`** 에 보존했다(세션 스크래치패드는 사라지므로 옮겼다):

| 파일 | 크기 | 렌즈 |
|---|---:|---|
| `01_capability.md` | 25KB | capability 12종 층별 |
| `02_agent_write.md` | 30KB | 쓰기 도구 경로 |
| `03_wiring.md` | 28KB | 화면↔백엔드 등급 |
| `04_spec_gap.md` | 30KB | 기획 대비 |
| `05_prod_readiness.md` | 38KB | prod 조립 (실제 부팅 로그 포함) |
| `06_dead_tests.md` | 49KB | 죽은 테스트 + 뮤테이션 |
| `07_dead_code.md` | 53KB | 시연 잔재 + 도달성 |

🔒 **원문은 각 진단이 쓴 그대로다** — 이 리포트가 §2.3 에서 걸러낸 **틀린 주장 5건도 원문에는 그대로 남아 있다.** 원문을 인용할 때는 §2.3 을 먼저 읽어라.
