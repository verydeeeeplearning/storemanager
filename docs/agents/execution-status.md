# 구현 실행 상태 (계층 2 · 백엔드 구현 착수 전에 연다)

**2026-10-16 현재 기준:** 사용자 지시로 기존 R0~R5 구현을 계속합니다. W의 [최신 공통 인계](../release/plan71/HANDOFF_next_agent_20261016.md)와 [구현 계획 v3.3](../release/plan71/AUTONOMOUS_REDESIGN_EXECUTION_20261015.md)을 따릅니다. R2 계약·변이와 R3-A 회신 조회·원자성을 보완했고 전체 인수는 미결입니다. 아래 중지·진행 문구는 과거 이력입니다. 이미 제거한 코드·표를 옛 미결 문구만 보고 다시 작업하지 않습니다.

**2026-10-11 최신 인계:** [공통 인계](../release/plan71/HANDOFF_next_agent_20261011.md)가 현재 기준입니다. 후보 번호(m19~m29), 검증 증거 위치, 사용자 결정, 남은 일, 실행 방법이 그 문서에 있습니다. 2026-10-10의 사용자 중지 지시, Codex 구현 지시, Claude 인계 안내는 이력이며, 사용자가 재개를 지시해 병렬 흐름으로 구현을 진행했습니다. 전체 제품 기능 64개와 기반 7개를 유지하고, 실제 완료 근거 없이 범위를 줄이거나 목표를 완료 처리하지 않습니다.

> **이 파일은 자동으로 적재되지 않는다.** 코드를 고치지 않는 세션에서는 읽지 않아도 된다.
>
> 🔴 **백엔드 커널을 구현하려면 이 파일을 먼저 읽는다.** 다음 작업은 추측하지 않고
> 아래 절차로 결정한다. 절차의 정본은 `docs/HARNESS_PROTOCOL.md` §1 이다.
>
> ⚠️ **이 파일은 빠르게 낡는다.** 여기 적힌 상태와 `docs/plans/PLAN_00_index.md §1.1
> Active Plan Registry` 가 어긋나면 레지스트리가 이긴다.

## 구현 실행: 상태 & 다음 작업 (Execution — Status & Next Action)
> **백엔드 구현 착수 전 필독.** AGENT는 이 섹션 → `docs/plans/PLAN_00_index.md`(레지스터) → `docs/plans/PLAN_25_phase1_wbs.md`(WBS) 순으로 읽어 "지금 무엇을 할지"를 결정한다.

**2026-10-11 PLAN_70 상태:** [PLAN_70](../plans/PLAN_70_autonomous_manager_agent.md)은 Phase 1~7이 완료됐고 Phase 8은 진행 중입니다. 묶음 B0(공유 심볼 추출), A(route 8개 제거), C(옛 단계 src 모듈 40개·플래그 4개·시험 59개 파일 제거), C 후속(옛 직원 연락 준비 경로와 조건부 옛 모듈 제거, 옛 접수 시험 2개의 native 이전), D(옛 단계 표 17개 DROP, migration 0275~0279), E(OpenAPI·BFF·웹 정리, 10번 route와 BFF 3개와 `[surface]` 키 `owner` 제거), F(문서·센서 정리)가 끝났습니다. 남은 일은 보류 5개 표 제거, 8.7 질문 패널 흡수, 최종 품질 게이트(`pnpm run verify:full` 1회와 매니저 Playwright 전체)입니다. 코드는 W(`C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저`)에 미커밋 상태로 있습니다. 기억 저장소 `agent_store`와 한국 시간 22:00~08:00 직원 연락 보류 결정은 유지합니다. 아래 PLAN68 문단의 mgr01 단계 파이프라인은 PLAN_70이 대체했고 Phase 8이 코드와 표를 제거한 과거 기록입니다.

**2026-10-03 PLAN68 구현 착수(이력, 단계 파이프라인은 PLAN_70 Phase 8이 제거):** 사용자 요청으로 자율형 운영 매니저 전체 48개 기반 작업과 SMB/PLUS 확장 목표를 진행한다.
[실행 대장](../release/plan68/implementation-status.json)이 작업 상태를,
[구현 인계](../release/plan68/implementation-handoff.md)가 현재 소스·검증·살아 있는 시험 세션과 다음 작업을 기록한다.
도메인/포트·제품 계약 검증은 실 PostgreSQL 저장·API·worker·실사용 인수와 구별한다.
2026-10-04 최신 증분은 [메시지 worker 첫 패스·실행 전달](../release/plan68/manager-message-settlement-20261004.md)이다. mgr01 staged catalog·실 reader/도구에 이어 actual private claim/source/hash/store aliases→canonical input·current-source/per-model-turn 재검증과 runtime/business 분리·forward0146·네 compiled instruction/feature tool 경계를 구현했다. no-delegation/private 해석 profile·source-bound producer/restore·final tick guard·immutable checkpoint/typed consumer DI까지 구현했다. optional 영업일·forward0148 actual private work evidence와 reread/latest-version/observed as_of·frozen R0/R2/empty args 계획 입력까지 연결했다. successful completed 해석의 readonly 인계·stable actual task preview/current delegation/original objective·source-bound plan request/after-freeze policy guard까지 구현했다. 실제 frozen plan source의 input/preview/policy 재구성·typed plan consumer·forward0149 immutable private candidate와 새 소비자/reclaim의 모델 중복 호출 방지를 구현했다. mgr01 artifact metadata/pure registry 결속과 실제 저장 후보→초기 INTENT_DRAFT Decision/audit→atomic draft/answer/message-DONE를 구현했다. commit 전 모든 task 항목/current source/latest evidence/policy/claim을 검증한다. actual human confirm의 current work-evidence/projection과 Case/snapshot/metadata head, 명시적 input/review TTL·processing lease 분리·정상 terminal version advance readonly provenance를 연결했다. worker 첫 패스의 current claim/동일 generation renew·원 입력 window/hash private request·canonical allocation/link 복구를 구현했다. 완료 해석→항목 계획/답변/mixed item/전체 worker 복구/default caller/sensor/admission·새 UI/3D/voice와 전체 gate는 남아 있다.
기존 PLAN66/67 상태 및 외부·사람 게이트는 그대로 유지한다.

**2026-09-11 PLAN66 후속:** 문서 manifest/개정 worker/재검토·후속 발행과 자료 반환 파일,
삭제 명령 전 범위 재확인, 수기 CSV 재실행 도구의 현재 상태는
[로컬 후속 구현](../release/plan66/local-continuation-20260911.md)에 기록한다.
국소 및 이전 전체 시험을 최신 후보의 전체 통과로 합산하지 않는다.

**현재 상태**: Phase 1 **mid-flight**, Phase 2 **In Progress**. 기반·드라이버·MVP capability·크로스커팅 readiness/security/observability와 PLAN_39 M0.1~M6의 production code path가 구현됐다. 실제 Cloud Run/Scheduler/Supabase/외부 endpoint rollout은 외부 자원·secret 설정과 배포 run evidence가 별도로 필요하다. **정확한 활성 상태의 정본은 `PLAN_00_index.md §1.1 Active Plan Registry`(`implementation_status` 열)** 다. `test/`의 `@pytest.mark.awaiting_impl` RED 스텁이 남으면 그것이 다음 실행 spec이다. ⚠️ **`pytest`가 전부 통과해도 hosted rollout 완료를 뜻하지 않는다.**

**다음 작업을 찾는 절차(결정론적)**:
1. `PLAN_00_index.md §1.1 Active Plan Registry` → `gate_status=Blocking` 행의 `blocking_gate`/`next_action`에서 **현재 차단 게이트**를 확인.
2. `PLAN_25` 상단 `▶ 다음 실행 작업`(현재 포인터) → `§3 주차별 To-Do`에서 현재 주차의 미완 작업(`W1.x …`)을 고른다. 순서는 `PLAN_00 §6` / `PLAN_25 §2` 종속 그래프를 따른다.
3. 해당 작업의 상세 PLAN(예: `PLAN_01_foundation.md` Phase N)에서 **RED 테스트 경로 → GREEN 구현 파일**을 따른다. TDD: RED→GREEN→REFACTOR + 품질게이트. 구현은 항상 `ports` 패키지(포트)에만 의존(Clean Arch).
4. 남은 RED는 `pytest -m awaiting_impl`로 확인. 구현 시 마커를 제거하며 GREEN 전환.

**현재 진입점(요약 — 정본 순서는 `PLAN_25` 상단 `▶ 다음 실행 작업`)**:
- **완료된 선결**: Sprint 0 포트 계약 동결, `PLAN_27` Tasks 0–7 계약/센서, `PLAN_01`·`PLAN_02` 기반, MVP 4개 capability seam + real PG 배선(EXE-01·MON-03·PEO-01·MON-02), `PLAN_28` readiness manifest baseline/self-check, `PLAN_29` observability/readiness entries, `PLAN_06` active security/privacy/eval/quality gates. **PEO-02(PLAN_35)** 도메인+분류기+persistence+notify+e2e GREEN(2026-06-25). **LAB-01(PLAN_36)** calc+persistence+real adapter loop GREEN, W0.5 노무사법 게이트 해제(2026-06-25). FastAPI api container(`src/infrastructure/api/main.py`) + composition root(`src/infrastructure/composition.py`) 신설. State Plane 실어댑터(PostgresStateRepository·OutboxService·GucTenantScope) 로컬 Postgres 배선(373 tests). ModelGateway text provider는 **DeepSeek ChatDeepSeek** 로 전환(PLAN_44 Phase 4, 2026-08-14; 당시 모델명 `deepseek-chat` → **2026-08-19 정식 ID `deepseek-v4-flash` 로 교체**. `deepseek-chat`·`deepseek-reasoner` 는 레거시 별칭이고 **둘 다 v4-flash 로 해소**돼, 이름만 다른 두 슬롯이 같은 모델이 되면서 근거대조가 자기검토가 돼 있었다 — 실측); OpenAI는 OKF 임베딩·비전에만 유지. MON-03 BizinfoDriver 실배선·live 검증 완료.
- **현재 차례**: PLAN_39 M0.1~M6 구현과 local technical gate는 complete다. **⚠️ 2026-08-14 PLAN_44로 에이전트 실행 층이 제거됐다.** `/tick` 엔드포인트와 인증·drain 가드는 존치하나 `tick_runner`가 없으면 503으로 fail-close 한다. 존치 골격(ToolPolicyGateway·approval/outbox 원자성·RLS·checkpointer·durable budget·run queue)은 무손상이며, 실행 층 재배선은 **PLAN_45(도너 이식)** 가 소유한다. PLAN_45 **Phase 1·2·4 완료**(2026-08-14): 권위 경계 접합부 4종(`src/infrastructure/agents/*_seam.py`)이 도너의 집행·알림·모델·검색을 승인·outbox·ModelGateway·ToolPolicyGateway 뒤로 돌리고, 도너 엔진 94파일 + 자체 스위트 614 tests가 `src/{domain,application,infrastructure}/agents/`·`test/{unit,integration,e2e}/agents/`에 착지했다. **Phase 3.0~3.3 완료**(2026-08-14): `/tick`의 `GraphDriver` 자리에 도너 그래프가 배선됐다 — `AgentGraphDriver`(삭제된 driver에서 INV-1 3분기만 복구)·`build_agent_tick_driver`(run별 identity·정책·예산을 `RunContextResolver`로 적재, 승인 resume 결속). ModelGateway 포트를 확장해 **도구 호출 채널**을 열었다(`ModelResult.tool_calls`, 기본 `()`라 BLOCK이 도구 호출을 흘리지 않는다) — ReAct는 모델이 도구 호출을 돌려주지 못하면 툴이 한 번도 발화하지 않는다. 그 경고는 실제로 실현돼 있었고(2026-08-15 재현, PLAN_46 F-11: 채널은 열렸지만 채우는 production 코드가 0건이었다), **PLAN_46 Phase 3B에서 해소됐다** — `ModelRequest.tool_schemas`(1급 계약)로 도구 스키마가 흐르고, 게이트웨이가 **redaction 뒤·admission 앞**에 payload로 합류시키며(예산이 스키마를 센다), `deepseek_provider`가 `bind_tools` 후 3-튜플을 돌려준다. 구조화 출력은 별도 수정 없이 함께 풀렸다 — `ToolStrategy`가 스키마를 합성 툴로 바꿔 같은 채널을 타기 때문이다. `/tick`은 `driver_kind: "agent"`를 보고한다. ⚠️ **지시 매핑은 `mon03`뿐이다**(`agents/instructions.py`) — capability 카탈로그에서 deep agent 계약을 선언한 것이 mon03뿐이고, 나머지(`exe01`·`lab01`·`peo01`·`peo02`)는 매핑 없이 fail-closed 한다. `lab01`은 노무사 Ed25519 검수 게이트라 임의 전환 금지. MCP는 Phase 5가 소유한다. 도너에는 `tenant_id`·RLS·outbox·멱등·승인 개념이 **없으므로**(전 트리 grep 0) 도너 저장소·체크포인터 경로(`persistence/postgres.py`)는 의도적으로 착지시키지 않았다. 검증 수치의 정본은 `PLAN_25` 상단 **측정 근거**(최신 clean full run)다 — 본 문서에는 라이브 수치를 중복 기록하지 않는다. 잔여는 `lab01_calc_accuracy`·`lab01_eligibility_exposure` exact review target에 대한 독립 노무 전문가 Ed25519 서명과 protected GitHub `production` environment/GCP WIF·Secret Manager·실 tenant baseline을 입력한 실제 hosted rollout이다.
- **남은 구현 묶음**: `PLAN_32` OKF Knowledge Plane 잔여(A7 임베딩 dim 동결·A10 인입 e2e·전14법령 대량적재·운영 GCE 배포 — **실어댑터와 P0 confirmation은 완료**), ~~F-D /tick 실배선~~(✅ PLAN_38 Phase 4~7), ~~운영 표면 하드닝~~(✅ Phase 8), ~~§6 보안 동적검증~~(✅ Phase 9 — vision sanitizer·KP RLS·Cypher lock-in·동시성 2026-06-27), ~~LangSmith/OTel real sink/exporter~~(✅ 2026-08-15 — 싱크를 self-host Langfuse로 단일화하고 프로덕션 조립으로 실 span 관통 검증. 잔여=운영 인스턴스 배포, PLAN_34) → 2026-10-10 사용자 결정 D2-1로 LangSmith(SaaS)를 먼저 쓰고 나중에 self-host로 이전한다(`STOREOS_TRACE_SINK`, AGENTS.md §5, PLAN_71 C08), 카카오·POS 실배선(PLAN_37·PLAN_02), PLAN_34 Cloud Run/Scheduler/CI 실제 rollout, ~~PLAN_38 F-J~~(✅ evidence closeout 2026-07-17 — PLAN_38 잔여 0). PLAN_35 잔여=실 read model web 표면. PLAN_36 개발측 잔여 없음(2026-07-17 정정 — 잔여=독립 노무 검수 Ed25519 서명뿐). PLAN_37 amendments overlay(EXE-01 사진재설계·문의하기·카카오 부분개방·온보딩 동의). Phase 2 `PLAN_08`–`PLAN_23`은 In Progress이며, 특히 실제 실행승인은 approval-linked outbox+resume 원자 계약 전까지 제품 표면에서 fail-closed다. Phase 2는 현재 Phase 1 완료 게이트로 세지 않는다.
- **계획 문서 범위**: 계획 문서는 번호상 `PLAN_43`까지 존재한다(정본=`PLAN_00 §1.1.1`). "남은 plan"은 번호가 아니라 `PLAN_00 §1.1 Active Plan Registry`의 `implementation_status`/`gate_status`와 `PLAN_25` 현재 포인터로 판단한다.

🔴 **배포를 이어받는 경우 `docs/operations/HANDOFF_20260819_GCP배포.md` 를 먼저 읽는다.**
차단 3건이 그 문서에 정리돼 있다 — ① `.env.bak.20260815` 이 추적 파일로 `origin/main` 에
있고 현행 키 15개와 해시가 같다(회전 전 배포 금지) ② 인입·파기 워커에 Cloud Run Job 이
없어 업로드가 조용히 큐에 쌓인다(PLAN_34 A.12) ③ LAB-01 게이트 2건은 사람 서명이다.
①·②는 각각 `test/security/test_no_secret_files_tracked.py` ·
`test/unit/deploy/test_backend_deploy_workflow.py` 가 센서로 등재하고 있다.

**사람 개입 필요(작업 전 확인)**:
- `PLAN_00` C4 가격: ✅ **운영 중 결정**(2026-06-26) — 최종 가격 숫자는 출시·운영하며 확정, 현 시점 비차단. cost 게이트는 잠정값으로 진행.
- `PLAN_25` W0.4 개인정보보호법 입력: **직원 동의문서 = 사용자 전달 → 반영**(2026-06-26, 동의 문구·범위는 개발 결정사항 아님). 개발측 잔여 = 목적 제한·retention/redaction 메커니즘.
- `PLAN_25` W0.5 노무 검토: ✅ 노무사법 검토 완료(2026-06-25) — LAB-01(PLAN_36) 착수 게이트 해제. 세무(MON-01)는 Phase 2 착수 전 법무 확인 필요(현재 비차단).
- `PLAN_36` LAB-01 출시 검수: **사람 확인 필수** — 2026 실 요율·공휴일·5인 분기 계산 정확도(`lab01_calc_accuracy`)와 연차/퇴직금 자격 임계 및 점주 노출(`lab01_eligibility_exposure`)은 노무 전문가가 maker와 독립적으로 승인해야 한다. 코딩 에이전트가 이 사인오프를 대신하거나 readiness 값을 임의로 바꾸면 안 된다.
- `PLAN_25` W0.6 인프라/시크릿 결정: ✅ 결정됨(2026-06-25) Supabase=Seoul, ~~LangSmith=hosted~~ → **트레이스 싱크=self-host Langfuse로 개정(2026-08-15, `docs/agents/langchain-ecosystem.md` §5)** → 2026-10-10 D2-1로 다시 개정: 지금은 LangSmith(SaaS), 이후 self-host 이전, RBAC=전원 Admin, env=`.env.example`. LangSmith project 콘솔 셋업·service key 발급은 **더 이상 차단 항목이 아니다**(어댑터는 비활성 존치). 잔여=Supabase 콘솔 실셋업.
- `PLAN_32` ✅ AGE GO 확정(2026-06-25): self-host PG16+AGE+pgvector 전용DB·인입 Cloud Run Job(PLAN_34 A.12).
  ✅ **AGE 실설치 confirmation 완료(2026-08-15 실측)** — `storeos-kp-db`에서 `age 1.5.0`·`vector 0.8.3` 확인. `AgeOKFAdapter` + 실 kp-db 통합테스트 GREEN이므로 이 P0는 이미 닫혀 있었다(레지스터 `gate_status=Open`).
  잔여: **A7 임베딩 dim 동결은 지금 닫을 수 없다** — 계획서가 정한 동결 조건이 "운영 목표(in-VPC KURE/Vertex 등) A/B 후"인데 그 대상이 아직 없다. OpenAI 변형끼리만 비교해 **비가역 동결**을 확정하면 운영 전환 때 되돌릴 수 없다. in-VPC 후보가 생긴 뒤 측정한다.
- `PLAN_34` 배포 사인오프: Cloud Run/Scheduler/Supabase Seoul/env/secrets, Discord notify-only, auto-deploy/prod-preview 정책.
- `PLAN_37` 카카오 알림톡: 비즈니스 채널·알림톡 템플릿 심사·비용. 파일럿=근무·출퇴근·업무지시 알림만 개방 방침.
- `PLAN_25` W8/W13 파일럿 현장 확인: 3개 매장/청춘로 커피 피드백과 출시 판단. (⚫ 종료 고객 프로젝트가 2026-09-14 에 종료되어 파일럿 고객사가 아직 정해지지 않았다. '청춘로 커피' 는 `PLAN_25` W8.1 의 '종료 고객 커피' 와 같은 대상으로 판단했다.)

**빌드 순서**: PLAN_01 → PLAN_02 → (PLAN_03·04·05·05B 병렬) → PLAN_06(상시·출시게이트). Phase 1 신규(2026-06-25): PLAN_35(PEO-02 출퇴근)·PLAN_36(LAB-01 노무)는 PLAN_01·05 이후 병렬 착수 가능. PLAN_37(amendments overlay)은 기존 EXE-01·PEO-01·카카오 UX 개정. 전체 Phase 1 범위 정본=`PLAN_25`+`PLAN_00 §1.1`. dev-day·critical path·마일스톤(M1~M6)은 `PLAN_25`.
