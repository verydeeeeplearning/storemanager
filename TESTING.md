# TESTING.md — 백엔드 Agent Kernel 테스트 하네스 (단일 출처)

> **2026-10-19 W 후속 통합:** 반환 범위 교체·관측 종료 분류·월 한도 사유 전달·새 프로세스 import 복구를 선택 통합했습니다. [호환성 근거](docs/release/plan71/runs/r5-integrated-candidate-20261019/candidate-compatibility-v2.json)는 단위·하네스 2,318개 통과·기존 배포 전환 2개 건너뜀, 실제 PG 246개, 웹 4,285개·기존 6개 건너뜀과 production build를 구분합니다. [공통 인계](docs/release/plan71/HANDOFF_next_agent_20261019.md)의 표준 전체 게이트와 실제 Agent 인수는 별도입니다. 앞 v3 전체 검사는 새 프로세스의 순환 import에서 실패했으며 해당 오류의 회귀·실제 서버 검증을 추가했습니다.

> LangGraph active runtime 커널의 테스트 운영 규칙 단일 출처. bounded LangChain inner agent, soft memory, MON-03 Deep Agents, reviewed MCP와 approved-outbox remote sandbox까지 PLAN_39 active 범위를 포함한다. 웹 UI E2E는 `e2e/SSOT.md`.

M5 status: MON-03 async dossier Deep Agents lifecycle is active; general-purpose Deep Agents remains planned/contract-only.
> **PLAN_39 status: M0.1~M6 production code path implemented; 아래 센서와 최종 gate 결과로 판정한다.**
> 이 하네스는 **PLAN_01·PLAN_06 + 각 capability(PLAN_03/04/05/05B) Phase 5**의 RED 단계를 정확한 경로로 미리 깐 것이다.

Phase 2(PLAN_08~23)는 2026-07-13에 로컬 수직 슬라이스까지 구현됐다. `test/unit/phase2/`는 순수 domain/use-case 규칙, `test/integration/test_phase2_platform_schema.py`는 로컬 schema/JWT/RLS, FastAPI composition root는 runtime approval CAS→approval-linked outbox→run resume, control/quota, signed POS webhook, eval/promotion/canary, growth/internal-operation, dashboard, automation registry를 연결한다. `e2e/tests/`와 web/mobile typecheck는 runtime approval·대시보드 inspector·직원 출퇴근/업무/동의 표면을 센싱한다. 이 GREEN은 **로컬 DB/API 경계**의 증거일 뿐, hosted 배포나 외부 공급자 실행의 완료를 뜻하지 않는다. PLAN_21은 PLAN_35/36으로 superseded 상태를 유지한다. 활성 `awaiting_impl` RED는 **0개**다(2026-09-06 실측. `uv run pytest -m awaiting_impl --collect-only` 가 6,835건을 수집하고 **0건**을 고른다). 🔴 **같은 날 4개였다가 다시 0개가 됐다.** PLAN_65 Phase 1 이 샌드박스 제어 서비스 계약을 RED 4건으로 세웠고(`test/integration/test_sandbox_control_contract.py`), Phase 2 가 실 앱(`src/infrastructure/api/sandbox_control.py`)을 세우며 같은 날 마커를 뗐다. 그 스위트는 실 `httpx.Client`(`fastapi.testclient.TestClient`)를 실 ASGI 앱에 연결해, 단위 층의 `FakeClient` 가 통과시키던 것과 같은 것을 **서버가 실제로 만들 수 있는지** 묻는다. 거절 규칙은 성공 경로만으로는 확인되지 않으므로 `test/unit/api/test_sandbox_control_service.py` 가 인증·버전·격리·한도·참조 소유자를 각각 잰다. 세 규칙은 뮤테이션으로 발화를 실측했다(남의 테넌트 참조 통과·`not_found` 응답에 칸 추가·조회 응답이 원장 대신 헤더를 되울림). Phase 3(같은 날)은 그 서비스에 **내구 원장과 실행 엔진**을 붙였다 — 마이그레이션 `0107` 이 전용 역할 `sandbox_control`·전용 GUC `sandbox.tenant_id`·phase 역행 금지 트리거를 세우고, `test/security/test_sandbox_control_ledger_rls.py` 가 제품 `app` 역할에 권한이 0인지까지 잰다(같은 DB 를 쓰는 이유는 레포의 절단·격리 기계를 그대로 쓰기 위해서이며, 권한은 나눈다). 실행 엔진은 둘이다 — `test/unit/sandbox/test_cloud_run_executor.py`(15건)는 Job 트리거 형태·대기 상한·매니페스트 해석을 재고, **판정이 없는 실행을 성공으로 읽지 않는다**를 정본 규칙으로 고정한다; `test/unit/sandbox/test_local_process_executor.py`(11건)는 그 편의가 운영으로 새지 않도록 두 겹(운영 거부·`acknowledged_unsafe` 요구)을 **먼저** 잰다. ⚠️ 두 파일 어느 쪽도 **실제 Cloud Run Job 이 요청을 받아들이는지는 재지 못한다**(GCP 프로젝트 재구축 전). 진입점은 `test/unit/api/test_sandbox_control_entrypoint.py`(17건)가 잰다 — 개발에서 제어 경로 일곱이 전부 503 `sandbox_control_unconfigured` 를 주고(404 는 *"그런 경로가 없다"* 로 읽혀 운영자를 클라이언트 URL 로 보낸다), 운영에서는 프로세스가 **아예 뜨지 못한다**. 🔴 **이 단계에서 인증 전 형식 누출이 실측으로 드러났다**: `_authority_guard` 는 인증을 먼저 하도록 쓰여 있었지만 FastAPI 의 바디 검증은 그 함수보다 앞서 끝나므로, 토큰 없는 호출이 빈 바디를 보내면 422 가 필수 필드를 하나하나 알려 주었다. `RequestValidationError` 처리기가 인증되지 않은 호출자에게 `_bearer` 와 글자까지 같은 401 을 주고, 두 401 코드(`_missing`·`_rejected`)를 그대로 따라간다 — 하나로 합치면 바디 형식이 맞았는지가 그 차이로 드러난다(이것도 시험이 잡았다). 네 규칙을 뮤테이션으로 실측했다(검증 처리기 무력화·인증된 호출자에게도 401·미조립 응답 404·진입점이 요청 강화 미부착). Phase 4(같은 날)는 그 서비스를 **배포 가능한 형태**로 만들었다 — `scripts/workers/run_sandbox_task.py`(러너)와 Terraform 선언(서비스 1·Job 1·신원 2·버킷 1·시크릿 2), 그리고 `backend-deploy.yml` 배선이다. 🔴 **이 단계가 Phase 3 의 설계 결함 하나를 고쳤다**: 제어 서비스가 매니페스트만 읽고 참조를 만들면, 원장이 가리키는 바이트를 **실행된 코드가 나중에 다시 쓸 수 있다.** 그래서 러너 버킷을 제품 버킷과 분리하고, 제어 서비스가 바이트를 옮기며 상한을 다시 건다 — 러너가 자기 안에서 건 상한은 러너를 장악한 코드가 지우면 그만이므로, 강제는 경계 바깥에서만 성립한다. `test/unit/sandbox/test_sandbox_runner.py`(11건)는 러너가 **항상 0 으로 끝나는지**(자식 코드로 끝나면 Cloud Run 이 재시도하고 재시도는 같은 요청을 두 번 실행한다), 매니페스트를 **마지막에** 적는지, 자식이 출력 버킷·접두사를 물려받지 않는지를 잰다. 배포 쪽은 `test/unit/deploy/`(418건)가 지킨다 — `test_the_sandbox_control_service_is_deployed_private`(내부 전용·제품 시크릿 없음·러너 Job 에 시크릿 0·재시도 0)와 `test_runtime_definition_parity.py::test_the_on_demand_job_is_deliberately_unscheduled`(러너에 Scheduler 가 붙으면 **아무도 요청하지 않은 샌드박스 실행이 주기적으로 돈다**). 🔴 **이 과정에서 연결 예산 센서가 지도를 하나 더 세고 있던 것이 드러났다** — `test_connection_budget.py` 의 Job 파서가 `local.jobs` 의 닫는 중괄호를 종료로 읽지 못해 `local.job_schedules` 까지 삼켰고, Job 9개를 15개로 셌다. 그 오차는 예산을 **보수적인 쪽으로** 틀리게 했으므로 아무 신호도 내지 않았고, 값이 상한 100 에 정확히 걸려 있다가 Job 을 하나 더하자 그때서야 빨개졌다. 파서를 고치고 대조 시험을 함께 뒀다. ⚠️ `--no-allow-unauthenticated` 금지 규칙은 **구간별로** 좁혔다 — 배포되는 서비스가 제품 API 하나뿐일 때만 옳은 규칙이었고, 그대로 두면 반드시 비공개여야 하는 서비스가 비공개라고 선언하지 못한 채 배포된다. ⚠️ GCP 프로젝트가 없어(`terraform init` 이 상태 버킷에서 403) `terraform validate` 는 백엔드를 뗀 사본에서만 돌렸고 `plan`·`apply` 와 워크플로 실행은 하지 못했다. 이 단계가 세운 것은 **선언과 그 선언을 지키는 센서**다. 🔴 **2026-09-04 정정.** 이 자리는 오래 *"1개다(2026-08-30) — `test_prod_assembly_succeeds_with_reviewed_artifacts`(PLAN_60 P1.4). 그 1건이 §1 종착점 T1 이라 자동 skip 되는 동안 그 문장은 한 번도 초록이었던 적이 없다"* 고 적혀 있었다. 결제 벤더가 토스페이먼츠로 정해지며 그 마커를 실제로 뗐고 **T1 은 초록이 됐다**; 짝이던 `test_payment_adapter_is_the_first_code_gap` 은 지우지 않고 `test_removing_the_payment_vendor_still_fails_closed`(벤더 env 를 빼면 여전히 막히는가)로 옮겨 적어 대조군으로 남겼다. 매니페스트가 둘을 `release_claim_allowed`로 가르는 구조는 그대로다(공백 등재는 초록이 곧 미준비다). 2026-08-15~08-29 사이에도 0개였다. ⚠️ 이 숫자는 손으로 세지 않는다 — 위 `--collect-only` 명령이 정본이고, 문서가 그것과 갈리면 문서가 틀린 것이다. PLAN_46 **F-13**이 RED 2건을 세웠다가 같은 세션에 해소했다 — `_messages_payload`·`_to_messages` 양쪽이 도구 대화 필드를 버려서 툴을 부른 뒤 **두 번째 모델 호출**이 `KeyError: 'tool_call_id'`로 죽었다. C2는 한 턴만 재므로 이 칸을 보지 못했다. 지금은 `test/unit/agents/test_message_roundtrip.py`(왕복 보존)와 `test/security/test_tool_call_payload_scan.py`(도구 인자가 PII 스캔을 지나는가 + OpenAI 형상을 payload에 쓰지 않는 이유)가 함께 지킨다. PLAN_46 Phase 1이 컨테이너 배선 결함 2건을 RED로 세웠고 Phase 2·3이 배선하며 마커를 제거했다 — `test/harness/test_agent_container_wiring.py`는 이제 **회귀가드**로 상시 GREEN이다(배선을 되돌리거나 도너가 새 포트를 추가하면 빨개진다). 짝이 되는 `test/harness/test_donor_reachability.py`는 도너 미도달 집합을 의도 목록과 양방향 대조하고, ModelGateway를 우회하는 도너 모듈이 도달 가능해지면 실패한다. 세 번째 짝인 `test/harness/test_langchain_ecosystem.py`(상시 GREEN, 13건)는 **LangChain 생태계 계약**을 설치본에서 직접 확인한다 — 선언(`pyproject.toml`)과 설치본 정합, 우리가 의존하는 심볼·인자(`ToolStrategy`·`ProviderStrategy`·`create_agent(response_format=)`·`create_deep_agent`)의 실재, 도메인 파생 JSON 스키마가 프레임워크 바인딩을 통과하는지. 규약 정본은 `AGENTS.md` "항상 적용되는 규약"이고, 근거와 결정 이력은 `docs/agents/langchain-ecosystem.md` 다. 아직 만족시키지 못한 계약은 `_KNOWN_GAPS` 대장에 **소유 PLAN과 함께** 등록되고, 공백이 메워지면 센서가 빨개져 항목 삭제를 강제한다 — **현재 0건**(F-11이 Phase 3B에서 해소되며 센서가 실제로 빨개져 갱신을 강제했고, 같은 자리가 회귀가드로 뒤집혔다). 모델 경계의 도구·구조화 출력 채널은 `test/unit/model/test_provider_tool_channel.py`(상류: 실 provider가 `bind_tools`로 스키마를 걸고 3-튜플을 돌려주는가)·`test/unit/agents/test_structured_output_channel.py`(하류: `structured_response`가 실제로 나오는가, 예산이 스키마를 세는가)·`test/unit/agents/test_agent_tool_roundtrip.py`(**실 조립 end-to-end** — `build_container`→`build_patrol_agent`→seam→실 게이트웨이→실 provider, HTTP 한 지점에서만 멈춘다)가 함께 지킨다. PLAN_46 Phase 7(신원 3축)은 네 파일이 지킨다: `test/unit/domain/test_identity_axes.py`(축 경계·평평한 직렬화 왕복·`UNPINNED_NO_GRAPH`가 지어낸 핀을 대체했는지 — composition이 다시 `"g1"`을 심으면 빨개진다), `test/unit/kernel/test_tool_policy_graph_pin.py`(R0/R1 면제·**R2+ 필수**·반쪽 핀 거부, 그리고 **공허한 일치 금지** — tenant를 지닌 정책은 부재를 선언할 수 없다), `test/unit/agents/test_donor_tool_registry.py`(도달 가능한 도너 도구 7종의 canonical spec·H-13 티어 배정표·주입 권위가 모델 인자로 새지 않는지). MCP 경계의 티어 게이트 시험(R2+는 MCP 경계에서 실행되지 않고 job handle을 돌려준다)은 MCP 인바운드 서버와 함께 2026-10-07 PLAN_70 B7a 에서 삭제했다. PLAN_46 종료 후 자기점검(2026-08-15)이 **조립 이음매** 두 건을 더 세웠다: `test/integration/agents/test_source_watch_assembly.py`(상시 실행 — 네트워크 드라이버만 대역, 나머지는 실 PG·RLS·읽는 쪽까지 실물. 소스 감시는 부품이 M32~M35로 전부 덮여 있었지만 그것들을 **묶는** `composition.run_source_watch`는 호출자·테스트가 둘 다 0건이었다. 성공 주기가 읽는 축의 정지 판정을 뒤집는 교차를 단언한다 — 두 축을 잇는 유일한 테스트다. 짝인 `test/integration/test_source_watch_live.py`는 실 키가 있을 때 상류 `apply_end` 형식 가정을 잰다)와 `test/harness/test_env_key_parity.py::test_no_key_is_documented_as_an_empty_value_with_a_trailing_comment`(`.env.example`에 `KEY=  # 설명` 형태 금지 — python-dotenv·pydantic-settings는 **주석을 값으로** 읽고 `uv --env-file`은 빈 값으로 읽는다. 47줄이 그 형태였고 거기 크레덴셜 5개가 있어 `cp .env.example .env`만으로 `use_tavily`가 True가 됐다). 같은 세션에서 **트레이스 싱크를 self-host Langfuse로 단일화**했고(사용자 판정, AGENTS.md §5) 두 센서가 이를 지킨다: `test/unit/observability/test_trace_schema.py`(속성 이름이 `storeos.*` + 매핑 필드 `langfuse.session.id`이며 — 🔒 **싱크 교체가 정보를 넓히지 않는다**: `actor_id`·`actor_role`은 이전에도 지금도 미노출이고 `langfuse.user.id`를 주지 않는다. 벤더 접두사 금지도 함께 고정한다)와 `test/integration/test_otel_exporter.py::TestOtlpAuthHeadersComeFromOneSource`(OTLP Basic auth를 `LANGFUSE_*`에서 **파생** — 손으로 넣으면 같은 키가 두 출처가 되어 갱신 때 트레이스가 조용히 401로 죽는다. 명시 `OTEL_EXPORTER_OTLP_HEADERS`가 이기고, 비-Langfuse endpoint는 파생하지 않으며, 키 부재는 경고를 남긴다). **PLAN_48(D10 온보딩 인증 제거, 2026-08-16)** 은 문서 결정을 스키마 센서로 못박았다 — `test/harness/test_no_blocking_uniqueness.py`(상시 GREEN, 4건)는 마이그레이션 전량에서 UNIQUE를 뽑아 🔒 **금지 컬럼**(`canonical_key`·`address_normalized`·`phone_hash`)과 **금지 이름**(`uq_store_claims_single_active`·`uq_biz_verif_active`)에 닿으면 실패시킨다. 인증을 제거하면 악용 방어 3건(어뷰저 등록·알바 선점·관리주체 무통지 이관)이 근거를 잃는데, 셋의 뿌리가 `canonical_key UNIQUE`가 만드는 **전역 단일 ACTIVE Claim이라는 희소 자원**이었다 — 자원을 안 만들면 경합이 없다. 문제는 `UNIQUE`가 개발자에게 자연스러운 선택이라 결정이 조용히 뒤집히기 쉽고, 그 실패가 우리 테스트가 아니라 **고객 등록 화면에서**(분점·양수도·동명이인 등록 불가) 나타난다는 것이다. 그래서 컬럼이 생기기 **전에** 문지기를 세웠다. 공허한 통과 방지로 인벤토리 비어있지 않음 + **양성 대조**(파서가 실재하는 `tenant_id,id`·`tenant_id,staff_id` UNIQUE를 실제로 찾아낸다 — 파서가 고장 나면 금지 항목도 못 찾으므로 대조가 없으면 센서 전체가 무의미하다)를 함께 걸었고, **뮤테이션 4회로 실측**했다(금지 3종 전부 탐지 · 무해한 `stores(tenant_id, name)` UNIQUE는 통과 — 과탐 없음). 같은 결정으로 ~~`src/domain/services/business_verification.py`~~와 그 테스트가 제거됐다 — 판정할 정책이 사라지면 판정기도 사라진다. 반면 `BusinessRegistrationCheck` DTO와 `NtsBusinessDriver`는 PLAN_02 드라이버 계약이라 **남는다**(`test_runtime_contracts.py:199`가 검증하는 것은 도메인 서비스가 아니라 DTO다). **PLAN_50(정제 요약 저장소, 2026-08-17)** 은 네 층 48건을 세웠다 — 사고·고객문의 인입이 `redacted:` 참조를 **필수**로 받는데 그것이 가리키는 텍스트를 저장하는 곳이 레포에 **0건**이었다(에이전트 경로마저 `f"redacted:{dedupe_key}"`로 dangling ref를 만든다). `test/unit/domain/test_redacted_summary.py`(27건)의 요점은 거부 규칙이 아니라 **양성 대조**다: `119`·`3번 냉장고`·`-18도`·`재부팅 3회`가 통과해야 한다 — 숫자를 통째로 막는 구현으로 후퇴하면 PII는 막히지만 **사고를 설명할 수 없게 되고**, 그건 기능이 없는 것만 못하다. 같은 파일이 **알려진 한계 2건**(한국어 인명 미탐지·한국어 지시문 미탐지)을 실패가 아니라 고정된 사실로 적어, 다음 사람이 보장 범위를 오해하지 않게 한다. `test/unit/api/test_redacted_summary_api.py`(10건)는 **DB를 건드리면 `AssertionError`를 던지는 연결 팩토리**로 역할 검사·본문 거부가 연결을 여는 것보다 **앞**임을 증명한다(뒤에서 하면 거부한 원문이 쿼리 로그에 남고 인가 없는 호출이 DB 왕복을 얻는다) — 주석으로만 적었으면 다음 리팩터에서 조용히 뒤집힌다. `test/integration/test_redacted_summary_pg.py`(7건)는 계획에 없던 층인데, 유닛(가짜 서비스)과 security(직접 SQL) 어느 쪽도 **API를 통과한 저장**을 보지 않아 딱 그 구멍이 있었다 — 핵심 단언은 "거부했다"가 아니라 **"쓰이지 않았다"**(`count(*)==0`)다. `test/security/test_redacted_summary_rls.py`(4건)는 cross-tenant 불가시·`WITH CHECK` 심기 방지·**추가 전용**(UPDATE/DELETE 모두 `InsufficientPrivilege`)·복합 FK를 잰다. 마이그레이션 `0078`의 CHECK은 `length`가 아니라 **`octet_length`**다 — `length`는 문자 수라 한글 2000자(6000바이트)를 허용해 도메인 한도와 어긋나고, **DB는 받고 도메인은 거부하는 값**이 생긴다. **PLAN_51 Phase 0·1(Langfuse 관측 완결, 2026-08-17)** 은 관을 넓히기 전에 **유출을 줄이고 목적지를 고정**했다 — 순서를 이렇게 잡은 이유는 교차 검토가 계획 자체에서 PII 유출 지시를 찾았기 때문이다(`review_plan51_SYNTHESIS.md` F-1). `_safe_ref`는 *"콜론 있고 공백 없으면 이미 ref"*로 판정했는데 이 레포의 정본 직렬화가 `separators=(",", ":")`라 **압축 JSON이 그 조건을 만족했고**, `payload_ref`는 `data_class`와 무관하게 **무조건** export되는 유일한 속성이다. 즉 통과형 조건 하나가 가장 넓은 채널의 유일한 문지기였다 — 실측으로 `{"name":…,"phone":"010…"}`·`hong@example.com:010-1234-5678`· `owner:sk-live-…`·`note:hong@example.com` 4/4가 무변환 통과했다. `test/security/test_trace_ref_opacity.py`(33건)는 화이트리스트 반전을 고정하고, **짝 센서**가 파이썬 정규식 문자열이 마이그레이션 `0079`에 6회(ref 컬럼 수) 등장하는지 대조한다 — 이 설계의 유일한 실패 모드가 **한쪽만 고치는 것**이라서다(한쪽만 고치면 DB가 받는데 파이썬이 해싱하거나, 파이썬이 통과시키는데 DB가 거부해 tick이 죽는다). `test/integration/test_trace_ref_opacity_pg.py`(7건)는 실 Postgres가 정말 거부하는지 본다. 🔒 **PII 패턴 검사는 DB에 넣지 않았다** — 정상 ref 오탐이 INSERT 실패가 되고 그건 `tick.py:196-206`의 lease 반납+재raise로 **결정론적 무한 재시도**가 된다. `test/security/test_trace_sink_destination.py`(14건)는 `AGENTS.md §5`의 self-host 결정을 코드로 만든다 — 그전까지 강제 코드가 **0줄**이라 `https://cloud.langfuse.com/api/public/otel`이 경로 검사를 통과하고 **Basic 인증까지 붙어** 정상 전송됐다(실측). 벤더 SaaS 도메인은 allowlist로도 열리지 않고, prod에서 `STOREOS_TRACE_SINK_HOSTS` 미설정은 **조립 실패**다. `test/security/test_trace_tenant_optout.py`(4건)는 3층을 관통하는 `tenant_trace_enabled`에 production 공급자가 **0건**이었던 것을 닫는다 — 옵션 인자를 아무도 넘기지 않으면 그건 미설정이 아니라 *"전 테넌트 항상 국외 전송"*이라는 **동작**이다. ⚠️ 이 파일은 처음에 **잘못된 이유로 통과했다**: 빌더 기본 `trace_policy_ref="tp1"`이 도메인 allowlist에 없어 `prepare_trace_export`가 ValueError를 내고 `_fan_out`이 삼켜 export 다리가 애초에 안 열렸다 — 실 정책 ref로 바꿔 *"기본 테넌트는 나간다"*를 함께 단언해 차이가 옵트아웃 때문임을 고정했다. Phase 1은 **계측 층을 옮겼다**: `test/unit/observability/test_span_export_visibility.py`(4건)의 핵심 단언은 `sink.export(...) is True` **이면서** `counts.failed == 1`이다 — `BatchSpanProcessor`가 span을 큐에 넣고 True를 돌려주므로 401·타임아웃은 **워커 스레드**에서 일어나고, 발행 경로(`_fan_out`)에 계측을 달면 영원히 0을 센다. 그래서 `CountingSpanExporter`가 `BatchSpanProcessor` **안쪽**에 들어간다. 로그에는 `span_id`(조인 키)와 예외 **타입**만 남긴다 — psycopg 예외 문자열에는 컬럼 값이 실린다(실측 `Key (email)=(hong@example.com)`). 실 스모크에서 틀린 키의 실패 모드는 깔끔한 401이 아니라 **10초 read timeout**이었다. `test/unit/observability/test_trace_record_is_not_fatal.py`(5건)는 SC-7이 미래 위험이 아니라 **현존 위반**임을 고정한다 — `fail_closed=False`는 export 다리만 지배하고 raise 지점 대부분이 그 앞(`_validate_envelope`·`register_baseline`· 내구 저장소)이다. `record` 계약은 그대로 두고(삼키면 A-6 baseline 보호가 사라진다) 호출 지점만 `record_guarded`로 봉쇄하며, **AST 짝 센서**가 `build_agent_tick_driver`의 `tracer.*` 호출이 `record_guarded`뿐임을 강제한다(호출자가 기억해야 하는 규약은 지켜지지 않는다). 🔒 두 Phase 1 파일에 **`readiness` 마커를 달지 않았다** — 그 마커는 `readiness_manifest.json`(32개 큐레이션 게이트)의 정확집합 센서에 등재돼야 하고 등재는 곧 blocking 게이트+소유자 선언이다. readiness 3상태 설계는 PLAN_51 Phase 7이 소유한다.

## 0. 현재 상태
### PLAN_68 자율형 운영 매니저 — 계약 구현 착수 (2026-10-03)

> 2026-10-11: 이 절의 시험 중 취소선이 그어진 항목은 PLAN_70 Phase 8에서 삭제된 시험이다. 삭제를 지키는 센서와 새 시험은 바로 아래 'PLAN_70 Phase 8·PLAN_71 병렬 구현 이후의 시험 상태'에 있다.

[제품 계약](docs/specs/autonomous_manager_contract.md)과 [48개 작업 실행 대장](docs/release/plan68/implementation-status.json)이 신규 범위를 소유한다. 현재 대화/책임/다음 행동/이벤트의 도메인과 포트, 순수 웹 상태 계약을 구현 중이다. PostgreSQL repository·API·worker·실제 UI·모델 행동·운영 인수는 별도로 연결하고 검증한다. `awaiting_impl`이 0이어도 계획의 미구현 작업이 완료되는 것은 아니다.

| 소유 작업 | 계약 센서 | 검증하는 경계 |
|---|---|---|
| K01·K03 | `test/unit/domain/test_manager_conversation_contracts.py` | 개인 대화의 현재 scope·보존 만료, 메시지와 접수 결속, lease 세대·stale worker·재시도 상한 |
| K03 | `test/unit/domain/test_conversation_cursor.py` | 서명 변조·사용자/매장/대화 변경·만료·조회 상한과 snapshot high-watermark |
| K01 | `test/unit/domain/test_responsibility_contracts.py` | 책임 수명·정책 결속·중지 barrier·CAS·반복 책임과 회차의 완료 구분 |
| K01 | `test/unit/domain/test_manager_next_action_contracts.py` | 다음 행동 후보의 근거·정책·도구·scope·현재 버전과 선택 가능성 |
| K01 | `test/unit/domain/test_manager_event_contracts.py` | 원천 사건의 immutable 결속·중복 전달·동일 키 다른 내용 충돌 |
| K01 | `test/unit/domain/test_runtime_contracts.py` | 단일 포트 표면의 재수출과 지속 접수/처리 계약 |
| U01 | `web/lib/manager-conversation-contract.test.ts` | 메시지 접수·처리, 업무 접수, 실제 예약, 증거 있는 완료를 독립 표시 |
| U01 | `test/unit/domain/test_manager_conversation_label_parity.py` | MESSAGE_LABELS와 서버 처리 enum의 정확 일치·한국어 표시 및 변조 반례 |
| K02 | `test/integration/test_manager_conversations_pg.py`, `test/security/test_manager_conversation_rls_pg.py` | 실제 app-role PG의 private RLS·현재 권한·atomic append·replay·CAS·DB 전이 가드 |
| K03 | `test/integration/test_manager_conversations_api_pg.py` | 실제 FastAPI→서비스→PG 접수·재조회·scope·권한 철회·고정 cursor. processor readiness는 명시 controlled seam |
| K03 | `test/unit/application/test_manager_conversations.py`, `test/unit/api/test_manager_conversations_api.py`, `test/unit/api/test_manager_conversation_routes.py`, `test/unit/infrastructure/test_manager_conversations_composition.py` | 서비스·HTTP·실 app 라우팅·구성 경계; 소비자 미구성 시 접수 차단 |
| Q02 | `test/security/test_manager_conversation_rls_pg.py`(+6), `test/integration/test_manager_conversations_api_pg.py`(+6), `test/integration/test_manager_conversations_pg.py`(+3) | app 역할 연결로 판정하는 타 owner 쓰기 거절, 타 tenant·위조 tenant GUC, store_manager 매장 범위, HQ·staff 0행, intake 행 UPDATE·DELETE 권한 없음, 생성·발화 재전송과 충돌 409, 커밋 후 응답 유실 재전송, 토큰 역할과 DB 멤버십 불일치 404, superuser 연결 거절 |
| Q02 | ~~`test/integration/test_manager_intents_api_replay_pg.py`~~(신규 3), ~~`test/integration/test_manager_intent_acceptance_pg.py`~~(+2), ~~`test/integration/test_manager_message_tick_e2e_pg.py`~~(+1) | 검토 후 철회 시 API 확정 404, 새 앱 인스턴스 재확정의 같은 Case, 같은 확정 key의 다른 검토 409, 세 업무 확정 Case 3건과 1건 stale 시 2건 접수, case 대상 없는 STOP·CHANGE의 `target_required` 확인 질문과 기존 Case 불변 |
| Q02 | `test/unit/auth/test_identity_platform_jwt.py`(+1), `test/unit/domain/test_manager_message_item_result.py`(+1 함수, 매개변수 9), `web/components/ManagerConversationSurface.test.tsx`(+2) | 만료 토큰 401, STOP·CHANGE 대상 규칙 표, Enter와 IME 조합 중 Enter 미전송, 브라우저 저장소 미기록. 실 백엔드 재방문 E2E와 실기기 모바일 smoke는 미검증 |

실행 명령·RED/GREEN·한계는 `docs/release/plan68/evidence/`에 기록한다. 위 단위 센서로 DB 원자성·RLS·실 worker 복구나 고객 흐름이 통과했다고 주장하지 않는다. 전용 로컬 PG 준비와 실제 DB 인수는 대장의 해당 증거를 따른다.

### PLAN_70 Phase 8·PLAN_71 병렬 구현 이후의 시험 상태 (2026-10-11)

PLAN_70 Phase 8이 mgr01 단계 파이프라인(해석, 계획, 게시, 정산, 재확인, 원천 사건, 재판단, 회차)의 코드와 시험을 지웠다. 아래 PLAN68 절에서 취소선이 그어진 시험은 이때 삭제된 것이다. 삭제 안내가 붙은 절의 단계 이름(`ConsumeManagerWakeups`, `ConsumeManagerSourceEvents`, `ReassessManagerCase` 등)도 더 이상 존재하지 않는다. 현재 매니저 경로는 native 에이전트(`manager_agent_*`, `manager_native_*`, `autonomous_manager_*`)이며, 그 경로의 시험은 PG 시험 `test/integration/test_manager_*_pg.py`와 `test/integration/test_autonomous_manager_intents_pg.py`가 소유한다. 서로 다른 후보의 통과 수를 합산하지 않는다. 후보별 실행 결과와 로그 위치는 [공통 인계](docs/release/plan71/HANDOFF_next_agent_20261011.md)를 따른다.

삭제와 재작성 요약(각 흐름 보고서가 정본이다).

| 흐름 | 삭제 | 재작성·이전 |
|---|---|---|
| p8a (묶음 A) | 재할당 요청·family·지시 충돌 시험 파일 10개 | 단건 GET·confirm 검사를 목록·배치 route로 옮김 |
| p8c (묶음 C) | 옛 단계 시험 파일 59개(시험 함수 370개) | 33개 파일을 함수 단위로 좁힘 |
| p8c2 | 옛 직원 연락 준비 경로 시험 파일 20개(시험 함수 196개) | 보호 2개를 `test/integration/test_schedule_artifact_privacy_pg.py`(직원 쪽 비공개 payload 차단)와 `test/integration/test_schedule_reply_receipts_pg.py`(회신 영수증 같은 commit)로 다시 둠, 평가 시험 `test/integration/test_feature_eval_decision_judge_pg.py`를 `view-016` 사례로 옮김 |
| p8c3 | | `test/integration/test_manager_intent_dismissal_pg.py`와 `test/integration/test_manager_reviewed_goal_pg.py`를 native fixture 위로 다시 씀 |
| p8d | 옛 SQL 함수만 시험하던 owner lookup 시험 1개 | |
| p8e·p8e2 | 지운 웹 심볼·BFF route의 단위 시험 | `web/lib/manager-conversation-contract.test.ts`의 R68-08 시험을 살아 있는 심볼로 다시 씀 |

삭제를 지키는 센서.

| 센서 | 검증하는 경계 |
|---|---|
| `test/harness/test_native_manager_modules_avoid_legacy_stage_modules.py` | native 매니저 모듈이 옛 단계 모듈을 함수 안 지연 import 포함 어디에서도 import하지 않음(AST, 양성 대조 포함) |
| `test/harness/test_legacy_manager_stage_modules_are_gone.py` | 지운 모듈 파일, 포트, 플래그 이름(`MANAGER_RESPONSIBILITIES_ENABLED`, `MANAGER_SOURCE_EVENTS_ENABLED`, `MANAGER_WAKEUPS_ENABLED`, `MANAGER_REASSESSMENT_ENABLED`, `MANAGER_DECISIONS_ENABLED` 등)이 다시 생기지 않음 |
| `test/harness/test_removed_stage_tables_are_not_named_in_code.py` | 지운 표(0279의 17개, 0291~0293의 7개), 함수, 트리거, writer 역할 이름이 `src`, `scripts`, `test`, `e2e`, `web`에 남지 않음(면제 목록 파일 제외) |
| `test/integration/test_legacy_stage_tables_dropped_pg.py` | DROP migration 0275~0279의 순서, 표 17개 부재, 남기는 트리거, run 큐 claim SQL, 근무·마진·지원사업 Case 갱신, native 자율 초안·접수·기각 INSERT, 옛 행이 있으면 거부 |
| `test/integration/test_decision_ledger_tables_dropped_pg.py` | migration 0290~0291(2026-10-12): 판단 원장 표 4개, 함수 16개, 접수 트리거 5개 부재, 접수 링크 표의 NOT VALID CHECK, 행 검사 전 배타 잠금, 원장 행이 있으면 거부하는 업그레이드 경로와 운영자 경로 |
| `test/integration/test_work_evidence_table_dropped_pg.py` | migration 0292: `agent_manager_work_evidence`와 원천 함수 부재, 행 검사 전 잠금, 행이 있으면 거부, 검토 목록이 이 표를 읽지 않음 |
| `test/integration/test_manager_writer_cleanup_pg.py` | migration 0293: `manager_decision_writer` 조회 함수 5개와 정책·권한 회수, 책임 접수 표 2개 부재, 외래 키 조건부 제거, 교체한 트리거 함수의 `search_path`가 `pg_temp`로 끝남, 운영자 경로가 부모 표와 명령 표를 비우지 않음 |
| `test/integration/test_acceptance_old_shape_rls_pg.py` | 접수 트리거를 지운 뒤 `app` 역할(운영 GUC 문맥)의 옛 모양 접수 행과 책임 행이 RLS·CHECK에 거부되고, 같은 문맥의 native 모양은 통과함(통제 포함) |
| `test/integration/test_manager_store_query_pg.py`, `test/integration/test_manager_store_query_composition_pg.py`, `test/unit/application/test_manager_store_query.py`, `test/unit/agents/test_manager_store_query_tool.py`, `test/unit/infrastructure/test_manager_store_query_policy_filter.py` | PLAN70 8.7: 매니저 읽기 도구 `manager_store_query`가 질문 패널 use case와 같은 답을 내고, 범위를 서버가 멤버십으로 정하며 범위 밖 매장·다른 테넌트·staff를 거절함 |
| `web/components/ManagerConversationPanel.test.tsx`, `web/lib/assistant-surfaces.test.ts` | 기존 별도 질문 입구는 공통 매니저 대화 패널로 통합했습니다. 허용된 역할·현재 화면·매장·패널 닫기를 확인합니다. |
| `test/unit/api/test_manager_removed_routes.py` | 제거한 `/v1/manager/*` route 9개가 제공되지 않고 유지 route는 그대로 제공됨 |
| `test/unit/infrastructure/test_manager_agent_switch.py` | `MANAGER_AGENT_ENABLED`가 끄기 스위치로만 동작하고 옛 경로로 돌아가지 않음 |
| `test/unit/infrastructure/test_manager_shared_symbol_owners.py` | 공유 심볼이 native 소유 모듈에 있음 |
| `web/lib/removed-dead-symbols.test.ts`, `web/lib/removed-manager-routes.test.ts` | 지운 웹 심볼과 BFF route 파일이 다시 생기지 않고, 지운 route를 부르는 소스가 없음 |
| `test/harness/test_security_gate_scope.py` | 보안 게이트 기준선(파일 249개). 지운 시험만큼 낮췄으므로 병합 뒤 다시 잰다 |

PLAN71 F024·F053 후속에는 `test/integration/test_settlement_settings_pg.py`, `test/integration/test_manager_read_policy_backfill_pg.py`, `test/harness/test_settlement_web_contract.py`, `web/components/SettlementWorkspace.test.tsx`, `web/lib/settlement-bff.test.ts`, `e2e/tests/plan71-settlement-withdrawals.spec.ts`가 있습니다. 매장 설정과 재전송·정산 차이·조회 정책·라벨 계약·모바일 화면을 검증합니다. 브라우저 API는 합성 대역이며 실제 원장·권한·파기는 PG에서 따로 검증합니다.

PLAN71 F024 정정·철회 후속(2026-10-18)은 `test/integration/test_settlement_corrections_pg.py`와 `test/integration/test_settlement_ledger_governance_pg.py`가 원본 보존, 유효 행 합산, 동시 요청·조회, 권한, 반환·파기 복구를 실제 PG에서 검증합니다. API의 명시적 대체·철회 계약은 `test/unit/api/test_settlement_ledger_contract.py`, 폼 가까이의 오류와 입력 보존은 `web/components/SettlementWorkspace.test.tsx` 및 위 Playwright 파일이 확인합니다. 브라우저 API는 합성 대역이며 제품 Agent·금융 공급자 인수는 별도입니다. [후속 실행 기록](docs/release/plan71/runs/r4-finance-20261018/progress.md)에 후보별 RED·변이·복원·전체 검사 근거를 남깁니다.

정산 조회 상한은 `test/integration/test_settlement_read_limit_pg.py`가 실제 2,001건 반례와 정산서·기간 입금·연결 입금·정정 이력의 경계를 확인합니다. 일부 행만 합산한 결과를 반환하지 않으며, 초과 시 API는 `read_limit_exceeded`로 거절합니다. 위 웹·브라우저 시험은 그 이유의 표시, 이전 합계 제거와 재조회를 확인합니다. 큰 원장의 페이지 조회는 후속 범위입니다.

PLAN71 F027의 `test/unit/domain/test_tax_handoff_packet.py`, `test/unit/domain/test_tax_handoff_packet_bundle.py`, `test/unit/application/test_tax_handoff_packets.py`, `test/unit/api/test_tax_handoff_packets_contract.py`는 준비본·ZIP 전체·정확한 승인·점주 보고·HTTP 입력·재전송을 확인합니다. 공개 포트 표면은 `test/unit/domain/test_runtime_contracts.py`에도 고정합니다. 이 단위 시험의 저장·권한 포트와 신원 해석은 대역입니다. 격리 검증과 통합 근거는 `docs/release/plan71/runs/r4-finance-20261018/`의 복원 자료와 공통 진행 기록에 보존합니다.

`test/integration/test_tax_handoff_packets_pg.py`는 수신자·기간별 정책·원본 증빙 연결부터 실제 PG의 준비본·승인·점주 전달 보고까지 확인합니다. 원천 snapshot, 동시 요청, 생성 한도, 현재 멤버십·유료 권한·수신자 철회, 저장 실패·응답 유실·파일 변조·동일 요청 복구, 정확한 ZIP 반환·파기 보류·이용 종료 쓰기 차단을 포함합니다. 매장·기간별 설정·증빙 선택지·준비본·승인·보고를 재방문 때 복원하며, 목록 조회에서 파일 본문을 읽지 않는 것도 확인합니다. 실제 PostgreSQL을 사용하며 신원 해석과 객체 스토리지는 합성 대역입니다. 수신자 본인 확인·전문가 검토·실제 스토리지 공급자·제품 Agent trace·화면 인수로 세지 않습니다. W 통합 및 전체 게이트 결과는 후속 기록을 따릅니다.

F027의 웹 검사는 `web/components/TaxHandoffWorkspace.packets.test.tsx`, `web/lib/tax-handoff-workspace.test.ts`, `web/lib/tax-handoff-packet-bff.test.ts`, `e2e/tests/plan71-tax-handoff-packets.spec.ts`입니다. 재방문·수신자 설정·증빙 연결·준비·승인·점주 기록, 같은 준비본의 저장 재시도, 누락·철회·권한 회수와 375px 화면을 검사합니다. 웹·브라우저 API는 합성 대역입니다. 반환 경로의 원본 매장 이동·파기 대기·manifest 변경은 위 PG 파일의 `test_returned_packet_cannot_restore_originals_after_source_access_changes`가 보관된 ZIP의 우회 반환을 막는지 확인합니다. 화면의 입력부터 실제 공급자·Agent까지 이어지는 전체 인수로 확대하지 않습니다.

F027 증빙 정정의 도메인·HTTP 대역 검사는 `test/unit/domain/test_tax_evidence_changes.py`와 `test/unit/api/test_tax_evidence_changes_contract.py`입니다. `test/integration/test_tax_evidence_changes_pg.py`는 실제 PG에서 변경 판의 경쟁·재전송·철회·복원, 현재 원본 확인, 이전 준비본과 승인 차단, 준비 중 바이트의 재결속 방지를 확인합니다. 기존 패킷 반환 검사에는 사유·작성자·판을 가진 변경 이력도 포함합니다. 마이그레이션 0355의 후보·W 통합·실제 Agent 인수 여부는 공통 진행 기록을 따릅니다.

후속 일반 지식 업로드의 매장 신원·기존 원본 재사용·현재 상태 권한은 `test/unit/domain/test_knowledge_document_identity.py`, `test/unit/api/test_tax_evidence_upload_scope.py`, `test/unit/api/test_knowledge_ingest_status_scope.py`, `test/unit/okf/test_dossier_attachment_files.py`에서 확인합니다. `test/unit/api/test_tax_upload_workspace_contract.py`는 대기·실패 메타데이터를 처리된 증빙과 구분합니다. `test/integration/test_tax_evidence_upload_scope_pg.py`의 11개는 실제 PG·HTTP·worker와 엄격한 저장소·파서 대역을 사용합니다. 실제 모델·지식 색인·수신 trace의 인수로 세지 않습니다.

후속 화면·응답 검사는 `web/components/TaxHandoffWorkspace.upload.test.tsx`, `web/lib/tax-evidence-upload.test.ts`, `web/lib/tax-private-originals.test.ts`입니다. 일반 지식 경유 세무 업로드를 DCM-006 목적의 전용 원본 보관 경로로 대체했습니다. `web/lib/tax-original-boundary.test.ts`는 실제 BFF의 전용 경로·현재 매장 조회·서버 바이트 재시도와 입력 위조·출처 거절을 확인합니다. 새 원본은 지식 잡·분석 완료로 표시하지 않으며 보관 확인 후에만 증빙으로 선택합니다. 세부 결정은 `docs/release/plan71/runs/r4-finance-20261018/TAX_ORIGINAL_BOUNDARY_20261018.md`이며 W 통합과 전체 인수는 별도입니다.

`test/integration/test_tax_private_originals_pg.py`는 실제 PG·HTTP와 저장소·신원 대역으로 전용 원본 원장, 일반 지식 enqueue 금지, 서버 바이트 재시도·응답 유실·손상 객체, 현재 권한·매장·테넌트 격리, RLS·불변 정보, 한도 경쟁, 증빙·준비본 ZIP·철회·복원·정확한 원본 반환을 확인합니다. API 404의 본문 실패 2개는 구현 전 RED 이력입니다. 초기 fixture 준비 오류와 반환 시험의 탈퇴 활성화 누락·객체 수 오답은 제품 실패로 세지 않습니다. 파기는 보존 검토로 보류되며 실제 객체 삭제·복원 차단 실행기, 외부 저장소·Agent 도구·수신 trace는 별도 미결입니다. `test/unit/domain/test_tax_original.py`는 목적·범위·바이트의 신원과 문서 해석을 주장하지 않는 불변 정보를 확인합니다. 실행 결과와 미통합 후보는 공통 진행 기록과 격리 복원 자료를 따릅니다.

증빙 변경의 웹 경계는 위 workspace·BFF·준비본 컴포넌트 시험에서 현재 판과 사유, 서버 작성자·시각의 위조 거절, 같은 요청의 재시도, 증빙 판 변경 뒤 새 준비 요청, 이전 승인 차단과 원본 부재를 확인합니다. `e2e/r4-scope/tax-evidence.spec.ts`는 실제 앱·Chromium의 375px 화면에서 철회·복원·새 준비본·권한 회수를 확인하며 API는 합성 대역입니다. 실행 명령과 대역 경계는 `e2e/SSOT.md`와 `docs/agents/e2e-control.md`를 따릅니다.

PLAN71 2026-10-13 후속 시험은 `test/integration/test_replay_grant_ledger_pg.py`, `test/integration/test_replay_agent_server_live_pg.py`, `test/integration/test_document_withdrawal_governance_pg.py`입니다. 사용 이력의 재시작·동시성, 실제 서버 HTTP·권한 회수·효과 0, 문서 철회 기록의 범위·법적 보류·복원 차단을 검사합니다. 모델·원천은 합성, 멤버십·사용 이력·거버넌스는 실제 PG입니다. `test/unit/evaluation/test_replay_agent_server.py`에 잘못된 인증 입력·현재 멤버십 검사를 더했습니다.

m31의 추가 시험은 `test/integration/test_manager_agent_intake_mixed_pg.py`, `test/integration/test_manager_memory_pg.py`, `test/integration/test_briefing_exception_ranking_pg.py`, `test/integration/test_notification_delivery_stage_pg.py`, `test/integration/test_settlement_ledger_pg.py`, `test/integration/test_document_source_withdrawal_pg.py`, `test/integration/test_document_deletion_read_scope_pg.py`, `test/integration/test_decision_shadow_report_pg.py`, `test/integration/test_decision_spend_model_name_pg.py`입니다. 이전 흐름 증거와 현재 후보 통과를 합산하지 않습니다. [재개 기록](docs/release/plan71/runs/resume-20261013.md)이 실제 결과를 구분합니다.

PLAN_71·PLAN_70 병렬 흐름이 새로 만든 시험(후보 m20~m29). 이 표는 파일의 존재와 검증 경계를 적으며, 통과 여부는 후보별 로그를 따른다.

| 흐름 | 시험 | 검증하는 경계 |
|---|---|---|
| c02 | `test/unit/evaluation/test_application_scenarios.py`, `test/unit/evaluation/test_feature_scope_links.py`, `test/unit/evaluation/test_scenario_slot_ledger.py`, `test/integration/test_feature_eval_manager_admission_pg.py` | 71개 설계와 실행 대장·작업표 연결, 슬롯 142개의 design_only/authored/executed 구분, 접수 시나리오 |
| c03·c08 | `test/unit/observability/test_trace_projection.py`, `test/unit/observability/test_trace_route_binding.py`, `test/unit/observability/test_langsmith_sink.py`, `test/unit/observability/test_trace_sink_router.py`, `test/unit/observability/test_trace_sink_selection.py`, `test/security/test_langsmith_egress.py`, `test/security/test_langsmith_lineage_egress.py`, `test/security/test_trace_sink_single_destination.py`, `test/harness/test_langsmith_boundary.py`, `test/integration/test_manager_agent_langsmith_trace_pg.py` | LangSmith 전송 투영·전선 방어·목적지 allowlist, sink 선택과 이중 전송 0, 전환·복귀 |
| c04·c04b | `test/unit/observability/test_trace_causal_source.py`, `test/integration/test_manager_agent_trace_cost_pg.py` | 모든 실행 유형의 root와 비용 1회, native 매니저 span 외부 전송에 본문과 `actor_id`가 없음 |
| c05·c06 | `test/unit/evaluation/test_sdk_feature_eval.py`, `test/unit/evaluation/test_feature_promotion.py`, `test/unit/evaluation/test_feature_eval_sensors.py`, `test/unit/evaluation/test_trajectory_runtime.py`, `test/unit/evaluation/test_product_path_runner.py`, `test/unit/evaluation/test_product_path_coverage.py`, `test/integration/test_feature_gate_bridge_pg.py`, `test/integration/test_golden_trajectory_runtime_pg.py`, `test/integration/test_feature_eval_manual_check_pg.py`, `test/integration/test_feature_eval_responsibility_rounds_pg.py` | SDK 평가와 승격 판정 연결, 실제 제품 경로 runner와 oracle. 평가 시험은 승인된 평가 DB(`storeos_plan71_eval_*`)에서만 돈다 |
| dm1·dm2·dmw | `test/unit/domain/test_decision_contracts.py`, `test/unit/model/test_decision_gateway.py`, `test/unit/model/test_decision_provider.py`, `test/unit/model/test_decision_composition.py`, `test/unit/model/test_decision_ledger_route.py`, `test/unit/model/test_decision_live_check_script.py`, `test/unit/model/test_decision_circuit_breaker.py`, `test/unit/model/test_runtime_decision_port.py`, `test/unit/evaluation/test_decision_grader.py`, `test/unit/observability/test_tracing_decision_gateway.py`, `test/unit/domain/test_decision_routing.py`, `test/unit/agents/infrastructure/test_decision_grounding.py`, `test/unit/agents/infrastructure/test_decision_grounding_shadow.py`, `test/unit/agents/application/test_decision_grounding_keeps_policy_axes.py`, `test/unit/infrastructure/test_decision_wiring.py`, `test/unit/infrastructure/test_decision_end_to_end.py`, `test/harness/test_decision_consumers_are_not_policy.py`, `test/integration/test_decision_policy_grant_pg.py`, `test/integration/test_feature_eval_decision_judge_pg.py` | Decisions API 포트·어댑터·예산 원장·감사, 거절·오류·시간 초과 시 기존 경로로 복귀, 연속 실패 차단, 정책 판단은 Decision으로 바꾸지 않음. 실제 API를 호출하지 않는 대역 시험이다. 점주 질문 분류 소비자(질문 패널)는 PLAN70 8.7 2단계(2026-10-12)에서 패널과 함께 지웠다 |
| loop | `test/unit/domain/test_loop_limits.py`, `test/unit/agents/test_run_limit_registry.py`, `test/unit/infrastructure/test_manager_agent_limit_handover.py`, `test/unit/infrastructure/test_manager_agent_loop_guard_trace.py`, `test/integration/test_manager_followup_loop_guard_pg.py`, `test/integration/test_tenant_run_ceiling_pg.py` | 작업 종류별 상한과 상한에 닿았을 때 같은 일을 다시 예약하지 않음 |
| mset·p7r·ctp·p7g·p7gfix | `test/unit/domain/test_manager_morning_check.py`, `test/integration/test_manager_morning_check_pg.py`, `test/integration/test_manager_round_completion_pg.py`, `test/integration/test_manager_round_result_read_pg.py`, `test/integration/test_manager_staff_contact_settlement_pg.py`, `test/unit/application/test_manager_staff_contact_settlement.py`, `e2e/manager/tests/agent-responsibilities.spec.ts`, `e2e/manager/tests/agent-staff-contact.spec.ts`, `e2e/manager/tests/agent-goal-progress.spec.ts`, `e2e/tests/morning-check-settings.spec.ts` | 아침 점검 점주 설정, 회차 완료 정의, 연락 준비의 후속 약속 대체, 매니저 Playwright(Playwright는 미실행) |
| f006·f022·f031·f042·f030c·f040b | `test/integration/test_manager_agent_followups_pg.py`, `test/integration/test_staff_task_completion_pg.py`, `test/integration/test_dossier_transition_currency_pg.py`, `test/integration/test_location_freshness_pg.py`, `test/integration/test_grant_requirement_confirmation_pg.py`, `test/integration/test_campaign_mixed_unit_acknowledgement_pg.py` | 충돌 질문 플래그, 직원 할 일 완료, 준비실 전이별 재검증, 입지 자료 기준일, 점주 요건 확인, 단위 혼합 캠페인 확인 |
| l1import·l2conn | `test/integration/test_sales_import_pg.py`, `test/integration/test_sales_import_governance_pg.py`, `test/unit/domain/test_sales_import.py`, `test/unit/domain/test_sales_source_reconciliation.py`, `test/integration/test_connection_settings_pg.py`, `test/unit/application/test_connection_settings.py`, `test/unit/domain/test_provider_connection.py`, `e2e/tests/sales-import.spec.ts`, `e2e/tests/settings-connections.spec.ts` | 매출 파일 가져오기와 원천 대사, 연결 설정 상태 전이. Playwright는 미실행 |
| l3bill | `test/integration/test_billing_l3_scenarios_pg.py`, `test/integration/test_recurring_billing_local_run_pg.py`, `test/unit/test_local_fake_toss.py` | 응답 유실·취소 경합·UNKNOWN 대사·환불 정정과 반복 청구 로컬 실행. 외부 결제사는 호출하지 않는다 |
| l5social | `test/unit/domain/test_channel_publication.py`, `test/unit/application/test_channel_publishing.py`, `test/unit/drivers/test_channel_publishing_stub.py`, `test/harness/test_channel_publishing_contract.py` | 승인한 본문만 게시, 승인 뒤 변경은 재승인, 같은 승인으로 두 번 게시하지 않음 |
| l6data | `test/unit/drivers/test_data_go_kr_gateway.py`, `test/unit/drivers/test_kstartup_driver.py`, `test/unit/drivers/test_semas_store_driver.py`, `test/unit/drivers/test_molit_trade_driver.py`, `test/unit/drivers/test_kma_forecast_driver.py`, `test/integration/test_kstartup_ingest_pg.py`, `test/integration/test_data_go_kr_live.py` | data.go.kr 4개 원천 드라이버 계약. `test_data_go_kr_live.py`는 `STORE_OS_LIVE_TESTS=1`일 때만 돌며 2026-10-10에 4 passed를 기록했다 |
| l7tax | `test/integration/test_tax_handoff_pg.py`, `test/integration/test_ecount_order_export_pg.py`, `test/unit/domain/test_tax_handoff.py`, `test/unit/domain/test_ecount_files.py`, `test/unit/domain/test_tax_invoice.py`, `test/unit/application/test_tax_invoice_issuer.py`, `test/harness/test_tax_handoff_vocab_parity.py`, `test/harness/test_ecount_vocab_parity.py` | 세무 전달 CSV, 이카운트 파일 형식, 전자세금계산서 포트의 승인·멱등 |
| ux71 | `test/integration/test_manager_question_reply_pg.py`, `test/unit/api/test_manager_agent_questions_api.py`, `test/harness/test_bff_backend_path_parity.py`, `test/integration/test_governance_return_artifact_pg.py`, `test/integration/test_governance_purge_effects_pg.py`, `e2e/tests/plan71-uiux-regressions.spec.ts` | 원래 비공개 질문·현재 사용자/역할·업무 버전에 답변 결속, 같은 Case의 native 재확인, 유실 응답의 같은 키 재시도, 식별정보 저장 거절, 반환·파기·삭제 뒤 입력 철회, 모바일 메뉴와 정산 읽기. 실제 실행 결과는 PLAN71 최신 검증 기록을 따릅니다. |
| p71-c04 | `test/unit/agents/test_manager_tool_policy.py`, `test/unit/agents/test_manager_read_tools.py`, `test/unit/observability/test_tracing_tool_executor.py`, `test/integration/test_manager_agent_trace_cost_pg.py`, `test/integration/test_dossier_runner_pg.py` | native 서비스·부모/조사 조회의 정책 경계 추적, 거절·실패 구분과 본문 비전송. 실제 생산 job의 산출물/초안 계약, 위임 리스와 원장 결속, 잘못된 워커·취소 거절, 실제 그래프 초안 생성·정산 사용량. 비동기 추적 범위와 전체 PLAN71 완료는 별도 인수합니다. |
| p71-f031-projection | `test/integration/test_dossier_result_projection_pg.py`, `test/integration/test_dossier_transition_currency_pg.py`, `test/unit/agents/test_dossier_worker.py` | 실제 app 역할의 완료 결과 자동 연결, 동의·원천·보존·기한 재검증, 저장 내용의 digest·허용 근거와 인용 대조. 저장소 실패 후 모델 재실행 없는 회복, 동시 반영의 단일 초안, 잘못된 앞 결과 뒤의 정상 결과 처리, 실제 워커 조립의 새 조사 결과 반영을 확인합니다. 외부 공급자는 대역이며 F031 전체 인수는 별도입니다. |
| p71-f031-submission-source | `test/unit/mon/test_grant_application_sources.py`, `test/unit/mon/test_grant_submission_packet.py`, `test/integration/test_grant_revision_pg.py` | 공고 상세 URL·접수기관 문구의 실제 저장·개정·이전 Case 차단을 확인합니다. 상세 URL을 제출 포털로 추정하지 않습니다. 제출 자료 값 객체는 공식 출처의 미확인과 확인된 빈 목록을 구분하고, 서식·필수 자료·제출처·개인정보 참조와 tenant/store/Case/artifact/source/requirements/packet 버전을 결속합니다. 사용자 출처 기록과 원본 다운로드 확인으로 최종 확인을 대신하지 못합니다. 공식 SourceAdmission 포트·제출 자료 저장·API·DB 상태 전이·UI는 후속이며 이 값 객체의 단위 검사를 전체 F031 인수로 읽지 않습니다. |
| p71-f031-source-capture | `test/unit/domain/test_runtime_contracts.py`, `test/unit/drivers/test_grant_application_source_capture.py`, `test/unit/deploy/test_application_source_composition.py`, `test/integration/test_application_source_capture_pg.py` | 서버가 Case·공고·현재 동의·권한에서 원문 요청을 구성합니다. 기업마당의 허용 주소를 익명으로 조회하며 리다이렉트·미지원 형식·2MiB 초과 응답을 거절합니다. 실제 PG에서 바이트·해시 불변, 같은 요청의 재사용, app 직접 쓰기 차단, 검토된 매장·테넌트 파기와 보존 의무를 확인합니다. HTTP 시험 대역과 실제 정부 조회를 구분합니다. 원문 수집은 공식 서식 완성·필수 서류 확인·최종 제출 준비 완료를 뜻하지 않으며 제출 자료 저장·API·DB 전이·화면 연결은 후속입니다. |
| p71-f031-rejected-result | `test/integration/test_dossier_rejected_result_pg.py`, `test/unit/agents/test_dossier_result_admission.py`, `test/unit/storage/`, `test/integration/test_supabase_storage.py` | 영구 연결 거절의 별도 기록, 완료 job·결과·정산 보존, 복구된 기존 결과의 연결 우선, 저장소 장애·동의/권한 철회·보존 만료의 새 조사 차단, 동시 생성 한 건과 동일 요청 재전송을 확인합니다. app 역할 기록 수정/삭제와 타 테넌트 읽기를 막습니다. 저장소 덮어쓰기 검사는 GCS SDK·Supabase HTTP 대역과 실제 로컬 파일을 사용하며 외부 클라우드 검증을 뜻하지 않습니다. |
| p71-c04-async | `test/integration/test_dossier_trace_pg.py`, `test/unit/deploy/test_dossier_worker_trace_shutdown.py`, `test/integration/test_trajectory_query_budget_pg.py` | 실제 조사 워커의 job·시도·요청별 기록과 원장 비용, 종료된 부모·취소·옵트아웃·테넌트 격리, 가려진 참조의 멱등을 확인합니다. 부모 run의 원래 시각·정책·route를 보존하고 별도 업무 run을 만들지 않습니다. 실제 LangSmith SDK의 전송 대역으로 계층·본문/actor_id 미전송과 flush를 확인하며 실제 외부 수신은 별도입니다. CLI의 정상·오류·SIGTERM 종료와 전송 실패 격리를 포함합니다. |
| p71-f031-entry | `test/integration/test_dossier_entry_context_pg.py`, `test/unit/agents/test_dossier_research_step.py`, `test/unit/agents/test_dossier_worker.py`, `test/unit/agents/test_dossier_citation_admission.py` | 웹의 빈 질문·문서 시작 요청에서 현재 동의 범위의 매장 프로필 값·근거를 고정하고 실제 조사 워커·예산 원장·엄격한 결과 연결로 초안까지 확인합니다. 개인정보·빈 값·타 테넌트·동의 철회·근거 없는 입력을 제외하고 조사 뒤 프로필 변경이 고정 입력을 바꾸지 않는지 확인합니다. 실행 코드 digest의 워커 재대조와 내부 근거 ref의 URL 인용 허용 제외도 포함합니다. 모델과 파일 저장소는 대역이며 문서 본문·보완 재조사와 외부 공급자 인수는 별도입니다. |
| p71-f031-model-authority | `test/integration/test_dossier_entry_context_pg.py`, `test/integration/test_dossier_trace_pg.py`, `test/unit/agents/test_dossier_model_authority.py` | 큐 생성 뒤 목적 동의 철회·공고 개정·보존 만료·마감 경과가 발생하면 실제 모델 포트 호출 전에 차단하고 공급자 호출·예산 예약·파일 저장이 0건인지 확인합니다. 운영 워커에 필수로 배선하며 매 모델 호출마다 Case/job/run/store/tenant 결속을 재검증합니다. 실제 준비실에 연결한 워커의 차단 추적과 LangSmith SDK 전송 대역도 포함합니다. 이미 시작한 공급자 요청의 취소나 운영 수신을 입증한 것으로 표시하지 않습니다. |
| p71-f031-deadline | `test/integration/test_dossier_transition_currency_pg.py`, `test/integration/test_dossier_case_pg.py`, `test/e2e/test_grant_dossier_completion.py` | 조사 선별의 동의·원천·보존·마감·취소·미답변과 테넌트 경계. 운영 기본 DB 시각의 지난/남은 기한과 합성 서비스·선별 시계의 일치를 확인합니다. 마감이 지난 Case를 조사로 보내지 않습니다. |

### PLAN_66 상용화 보강의 검증 범위 (2026-09-10)

**완료 판정 정정:** 과거 국소 테스트 통과만으로 표시한 17개 완료 판정을 철회했다. 현재 제품 경로의 미연결·파기 효과 미검증 등은 [완료 주장 감사](docs/release/plan66/completion-claim-audit.md)에 기록한다. 아래 실행 수치를 해당 변경 이후 전체 기능의 통과 증거로 재사용하지 않는다.

[PLAN_66](docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md)은 QA 집계·재개/승인 복구·POS 무결성부터 구현 중이다. 실제 실행 결과와 미완 작업은 [실행 대장](docs/release/plan66/implementation-status.json)·[로그](docs/release/plan66/execution-log.jsonl)에 기록한다. 신규 `test/integration/test_agent_recovery_pg.py`는 실제 app-role queue와 tenant-bound PostgreSQL saver를 새 Python 프로세스에서 재개하고, 일시 예외·hard exit·중간 checkpoint 각각의 완료 노드 재실행 여부를 확인한다. 제품 배포나 실제 LLM·외부 효과 검증은 이 센서의 범위가 아니다. PG가 필요한 검증은 `STOREOS_REQUIRE_PG=1`로 skip을 통과로 오인하지 않는다.

2026-09-09~10 진행분: `test/integration/test_subscription_races_pg.py`와 `test/integration/test_onboarding_api_pg.py`의 BIL-02 경합/UNKNOWN 회복은 29건, POS-02 v2 envelope를 포함한 `test/integration/test_pos_webhook_api_pg.py`는 13건, IAM role·claim sync 묶음은 33건과 multiprojection 7건을 통과했다. BIL-03 recurring ledger는 9건, BUD-02 UNKNOWN reconciliation과 기존 budget/model bundle은 32건, POS-04 production-wired reconciliation은 6건을 공유 PostgreSQL에서 통과했다. `0109`~`0114` migration이 fresh fixture에 적용됐고 focused commercial unit 41건, root ruff/format/mypy가 통과했다. 웹 전체 Vitest는 2,288 passed/5 skipped, typecheck·lint·OpenAPI drift check도 통과했다. 이 수치는 local contract 증거이며 실제 POS/결제 provider·Identity Platform·GCP rollout·고객 운영 증거를 대체하지 않는다. 초대 수락 UI는 configured Supabase session을 `requiresTokenRefresh` 신호 뒤에 갱신하고 실패 시 login으로 보낸다.

- Phase 2에는 로컬 Postgres migration(0014~0024), FastAPI router/composition, store/tenant RBAC, runtime approval의 immutable envelope·CAS·단일 linked outbox·durable resume 경계가 있다. 승인 API는 효과를 직접 실행하지 않고 재개만 인가한다. control-plane 정책/동의/일일 quota ledger, POS HMAC webhook, eval dataset·promotion·canary, 성장 초안/캠페인 preview, 내부 운영 read model/추천, dashboard inspector, 직원앱 출퇴근·업무완료·동의, automation registry의 event→review inbox가 모두 로컬 API로 검증된다.
- 로컬 bootstrap도 migration runner·Compose one-shot migration service·E2E CI mock-production guard까지 배선됐다. 다만 웹 E2E의 mock은 실제 Supabase/공급자 계정을 대체하지 않는다.
> 🚨 **`uv run --env-file .env pytest`로 전체 스위트를 돌리지 마세요** (실측 2026-08-16).
> `.env`의 `DATABASE_URL`·`STOREOS_APP_DSN`은 **hosted Supabase**를 가리키므로 테스트가
> 로컬 테스트 DB가 아니라 운영 DB로 붙습니다. 정상 게이트는 그냥 `uv run pytest`이고,
> `conftest.pytest_configure`의 `load_local_env`가 **provider 크레덴셜만** 올립니다
> (`PROVIDER_CREDENTIAL_ENV` allowlist — `.env`는 설정 파일이 아니라 "기입 양식"입니다).
> `--env-file`은 **개별 라이브 테스트를 지목해서** 돌릴 때만 씁니다:
> `uv run --env-file .env pytest test/integration/test_bizinfo_live.py`.

- 아직 사람/외부 게이트인 것은 vendor OAuth 및 실제 publish/send, 카카오 채널·템플릿 심사와 credential, POS 파트너/가맹점 live credential, 세무·법률 sign-off, hosted/native/cloud rollout, 실제 platform identity·tenant 설정이다. 이 항목은 로컬 API가 존재해도 자동으로 열린 것으로 취급하지 않는다.
- 지금 green인 것: harness self-check, domain/runtime contracts, PLAN_01·02 기반 seam, MVP capability seam, PLAN_06/27/28/29 security/readiness/observability 대표 센서.
- Local production preflight evidence(2026-07-13): `1,594 collected / 1,586 passed / 8 external-live skipped`, `security 255 passed`, `readiness 34 passed`, Playwright `12 passed`, digest-pinned Wolfi runtime image의 Trivy HIGH/CRITICAL `0`.
- Readiness current-state note: 2026-07-13 기준 `pytest -m readiness`는 34개를 수집해 모두 GREEN이다. 그러나 fresh manifest release claim은 `lab01_calc_accuracy`·`lab01_eligibility_exposure` 두 항목이 독립 노무 검수 전 `release_claim_allowed=false`라 정확히 FAIL한다. 활성화에는 exact review target에 대한 독립 노무 전문가의 Ed25519 서명과 배포 시 고정한 trusted public-key keyring이 필요하다. 나머지 PLAN_06/28/29/34 로컬 계약 evidence는 collected/passing이다. 이 두 값을 테스트 통과만으로 변경하지 않으며, 실제 Cloud Run/Scheduler/Supabase/CI rollout도 운영값·시크릿 입력 후 별도 증거를 남긴다.
- GitHub `main` preflight evidence: 커밋 `de16c19`의 [backend-deploy run 29256300183](https://github.com/verydeeeeplearning/storemanager/actions/runs/29256300183)에서 full regression `1,486 passed / 8 external-live skipped`, security `238 passed`, readiness `33 passed`까지 GREEN이고 위 두 fresh-manifest 항목에서만 deploy가 fail-closed 됐다.
- **TDD 전환 절차**: 해당 PLAN phase 구현 시 ① `src/...` GREEN 작성 ② 해당 테스트의 `awaiting_impl` 마커 제거 + 본문 작성 ③ `pytest` green 확인.

### 0.1 신규 계약 테스트 — PLAN_31 Tier 0 적용 완료 (2026-06-19, GREEN) [PLAN_31 T0-1~T0-4]

`test/unit/domain/test_runtime_contracts.py`는 `awaiting_impl` 없이 **현재 GREEN**이며, PLAN_31 Tier 0 계약 4종을 검증한다.

| 검증 대상 | 계약 | 근거 finding |
|---|---|---|
| `InjectionPolicy = Literal['allow','sanitize','quarantine','block']` | `OKFSearchResult.injection_policy` typed admission gate | PLAN_31 T0-1 ([T2]·[T4]·[T5]·[T6]·[T7]·[T10]) |
| `DocumentReadAccess{tenant_id,actor_id,authorized_store_ids,role}` | 불투명한 제품 신원을 유지하는 불변 문서 읽기 계약입니다. 매장·테넌트 UUID와 비어 있지 않은 actor를 검증하며, 실제 읽기 때 현재 멤버십·RLS를 다시 확인합니다. | PLAN71 F031 · `test_document_read_access_binds_opaque_product_principals_and_immutable_store_scope` |
| `DocumentFilePin{track_id,content_sha256,manifest_digest}` · `DocumentFileMetadata{pin,content_type,extension,size_bytes}` · `DocumentFileReaderPort` | 원본 파일의 불변 결속과 현재 읽기 계약입니다. 승인·매장 권한·개정·실바이트 해시·형식·용량을 읽기 전후 대조하며 storage key는 내보내지 않습니다. 최신 초안·고정 조사 입력·현재 Case/목적동의/보존/마감과 함께 대조합니다. 사용자가 자료 선택과 네 확인 항목을 마치면 전량 검사한 원본 ZIP을 반환하며 제출 기록을 만들지 않습니다. 공식 서식·필수 서류 목록과 전체 제출 패킷 인수는 별도입니다. | PLAN71 F031 · `test_document_file_reader_pg.py` · `test_dossier_attachment_bundle.py` · `test_dossier_attachment_download_pg.py` · `test_document_original_contracts_are_public_pinned_and_never_expose_storage_keys` |
| `PolicySnapshotRef` 16필드 exact-field parity + `SideEffectJob`에 `policy_snapshot_ref` 존재(`ReviewJob`은 2026-10-07 PLAN_70 Phase 2 에서 삭제) | delegation ref/version/hash·compiled authorization digest·revocation epoch를 포함한 async carrier policy bypass 차단 | PLAN_31 T0-2 + PLAN_40A §5 |
| graph runtime snapshot schema v3 strict decode + v1/v2 `version_unavailable` terminalization-only | PLAN_39가 점유한 v2 의미를 바꾸거나 legacy JSON에 권한을 backfill하지 않고 delegation authority freeze | PLAN_40A §5 |
| `ToolCallEnvelope.category` Literal에 `'notify'` 포함 | `NotifyPort.send()` syscall boundary 경유 보장 | PLAN_31 T0-3 ([T2]·[T5]·[T6]) |
| `ModelGatewayPort.embed()` + `EmbeddingResult` | OKF embedding egress도 privacy/provider/budget gateway 경계 경유 | PLAN_27 Task 4 · PLAN_32 |
| `PolicySnapshot.embedding_provider/embedding_model` + `ModelRequest.model_route` | frozen NVIDIA text identity와 별도 embedding route를 정책 snapshot·budget 원장에 결박 | PLAN_39 M0.2 |
| `ModelRequest.purpose` = shared `ModelPurpose` + PLAN_40 phase2 purposes | catalog와 model egress 목적의 중복 Literal drift 차단 | PLAN_40 WP1 |
| `SubagentRuntimeManifest`·`FailureEnvelope` 필드 존재 | subagent lifecycle 계약 materialize | PLAN_31 T0-4 ([T3] F1/F4/F5/F6) |

이 테스트들은 `ports` 패키지 계약 변경 시 **즉시 회귀를 잡는 sentinel**이다. 마커 제거/추가 없이 유지한다.

### 0.2 EDD×Loop 합성 계약 테스트 — PLAN_33 P0 적용 (2026-06-24, GREEN) [PLAN_33]

같은 `test/unit/domain/test_runtime_contracts.py`(non-awaiting sentinel)가 PLAN_33 EDD×Loop 합성 계약을 검증한다. **동작(threshold·calibration·promotion·sink 호출)은 owning PLAN(11/27/29)** 이 소유 — 여기는 형상/배치만.

| 검증 대상 | 계약 | 근거 |
|---|---|---|
| `JudgeVerdict{verdict:go/no_go, category, reason, evaluator_version, run_id, trace_id}` | LLM-Judge = 카테고리별 go/no-go(bool) + 사유 누적(rubric 점수 아님) | PLAN_33 P1 |
| `FeedbackFlywheelEntry`(3단계 게이트 플래그 + promotion_status) | 실패→golden dataset 환류, 'traces are not automatically datasets' | PLAN_33 P4 |
| `TriggerKind`·`TriggerSpec`·`Automation` | Automations(스케줄/이벤트/goal) | PLAN_33 P3 |
| `TerminationReason`에 `no_progress`·`stalled` | 정지 3중의 무진전/오실레이션 축의 사유 값(판정 함수 `detect_no_progress()` 는 PLAN_70 Phase 2에서 제거) | PLAN_33 P2 |

> **단일 PR 동기화**(HARNESS_PROTOCOL §5): `ports` 패키지 ↔ 이 sentinel ↔ 본 문서. EDD 마커 `cheap_grader`·`llm_judge`·`capability`·`regression`는 `pyproject.toml`에 등록됐고, `test/evals/`에는 현재 dataset/Wilson smoke만 materialize됐다(§2.4).
> **P1~P4 GREEN 센서**: `test/unit/domain/test_automation.py` + runtime-delegated sensors `test/security/test_gate_placement_runtime.py`·`test/security/test_triage_routing.py`. 게이트 배치 검증, 무진전 판정, 환류 승격 판정의 순수 도메인 센서 3개는 대상 코드가 호출처 없이 삭제되어 PLAN_70 Phase 2에서 함께 제거했다. 매핑 표: §3 PLAN_33.

### 0.3 PLAN_38 감사 리메디에이션 — 계약 변경(2026-06-27, GREEN) [PLAN_38]

`test/unit/domain/test_runtime_contracts.py`(non-awaiting sentinel)에 다음 계약 변경이 단일 PR 3파일 동기로 반영됐다(ports 패키지 / test_runtime_contracts.py / 본 문서):

| 검증 대상 | 계약 변경 | 근거 |
|---|---|---|
| `ports.DeliveryResult`·`Actor`·`PendingWrite` | `Any` 자리표시자 → 실제 도메인 타입(DeliveryResult=런타임 import, Actor/PendingWrite=TYPE_CHECKING). `test_port_aliases_are_real_types` sentinel | 감사 F-K |
| `ports.AuditSink` | 신규 `@runtime_checkable Protocol`(`record(entry)`). ModelGateway durable audit seam(인메모리 list 보완). names sentinel + `hasattr(record)` | 감사 infra-api-observ-deploy-8 |
| `ports.SensorPort`·`RunContext`·`Observation` + `RuntimeState.capability` | F-D /tick 실배선 기질: ClaimedRun→RunContext 하이드레이션. SensorPort(observe)·RunContext(identity·policy·control·capability)·Observation DTO 신규, RuntimeState에 `capability` default 필드. `test_fd2_run_context_substrate_contracts` sentinel | 감사 F-D Phase 4(F-D-2) |
| `ports.ApprovalDecisionReader` | 신규 `@runtime_checkable Protocol`(`decision_for_run(run_id, scope)->str|None`). HITL durable resume tri-state 신호('yes'/'no'/None) — 거부 run terminal화로 park starvation 차단. names sentinel + `hasattr(decision_for_run)` | 감사 F-D Phase 6(F-D-3·INV-3) |
| `ports.ImageSanitizerPort`·`SanitizedImage` | 신규 `@runtime_checkable Protocol`(`sanitize(bytes)->SanitizedImage`) + frozen VO(data/format/width/height). vision egress 정화 경계(EXIF/GPS 제거·포맷 화이트리스트·decode-bomb 가드). names sentinel + `hasattr(sanitize)` + VO 필드 exact | PLAN_38 9A sec-vision |

후속(다음 ralph 런): F-I egress fail-closed·F-J AGE 원자성·F-D /tick 실배선·§6 보안 동적검증은 `PLAN_38_audit_remediation.md` Phase별로 진행.

### 0.4 PLAN_27 runtime snapshot freeze 보강 (2026-07-13, GREEN)

`RuntimeState.policy`와 `RunStateStore.create(identity, policy, scope)` 계약을 추가했다. 신규 agentic
run은 full `RuntimeIdentity`·`PolicySnapshot`을 원자 저장하고 load/resume은 저장본만 사용한다.
snapshot 없는 legacy non-terminal row는 model/tool 진입 전 `version_unavailable`로 종료한다.

| 검증 대상 | 센서 |
|---|---|
| contract shape | `test/unit/domain/test_runtime_contracts.py::test_fd2_run_context_substrate_contracts` |
| create→fresh load→resume exact round-trip + DB binding | `test/integration/test_runtime_state_machine.py` |
| live policy 재조회 없는 context 복원 + legacy fail-closed | `test/unit/application/test_run_context.py`·`test/integration/test_run_context_resolver.py` |
| 빈/불일치 replay version 거부 | `test/integration/test_async_identity_handoff.py::test_resume_replays_with_original_versions` |
| `/tick` terminal reason/status 정합 | `test/integration/test_tick_runtime.py::test_tick_marks_version_unavailable_as_failed` |
| frozen HITL timeout 복원·tenant RLS·bounded expiry·approval CAS race·legacy fail-closed | `test/unit/application/test_run_context.py`·`test/unit/kernel/test_hitl_approval_expiry.py`·`test/unit/runtime/test_hitl_approval_expiry_composition.py`·`test/integration/test_hitl_approval_expiry_pg.py` |

### 0.5 PLAN_39 M0.2~M4 active agent path (2026-07-13, 구현 완료)

`StaticModelGateway`는 frozen tenant/model-policy/policy, request↔PrivacyDecision tuple, DCM row와
policy ref, 선택된 provider/model을 결합 검증한다. 설정 누락·deny row·budget admission 실패는
provider 0회로 BLOCK하며, provider 호출 뒤에는 측정 usage의 필드·음수·model·cap 초과를 검증한다.
OpenAI/NVIDIA provider는 native output cap을 사용하고 빈 payload 문자열 fallback은 금지한다.
Tokenizer가 제공되지 않는 현재 경로는 canonical JSON UTF-8 byte 상한을
`utf8-json-bytes-v1`로 고정한다. 예약 row에 estimator version·reserved input·actual input을 함께
보존해 eval이 signed 오차(`actual - reserved`)를 재현할 수 있으며, version 누락은 provider 전 BLOCK한다.
OKF 기본 embedder 조립은 인증 identity에서 서버가 생성·저장한 embedding 전용 `RunContext`와
State DB factory를 요구한다. synthetic 빈 tenant/run fallback은 제거했으며, 저장된 full identity/policy
JSONB exact mismatch, terminal/non-callable status, 만료 lease, `(lease_owner, run_version)` claim 또는
OKF scope tenant mismatch는 provider 0회로 차단한다. claim은 checkpoint state/config/metadata가 아닌
LangGraph 비영속 Runtime context로 전달되고 graph node/task에서 stable logical-call ID를 만든다. 동일
wrapper 반복은 완료 cache를 쓰며, wrapper/process 재생성 후 같은 logical call은 crash-hold로 provider
0회 BLOCK되고, 같은 run/text의 다음 logical call은 별도 request id를 가진다. app role은
frozen identity/policy를 UPDATE하거나 graph run을 DELETE할 수 없다. production injected embedder와
1536차원 schema에 맞지 않는 embedding model도 조립 단계에서 거부한다.

| 검증 대상 | 센서 |
|---|---|
| tenant/version/privacy/DCM/provider/model binding + provider 0 | `test/security/test_model_gateway_privacy.py` |
| input/output/cost admission, measured·음수 usage, soft-cap warning | `test/unit/model/test_model_usage_measurement.py` |
| durable remaining-budget 예약/정산, duplicate/crash hold, overage·동시성·RLS·불변 settlement | `test/unit/model/test_model_budget_ledger.py`·`test/integration/test_model_budget_ledger.py` |
| stale-worker 차단: exact claim + graph logical-call replay/다음 호출 분리 | `test/integration/test_run_queue_pg.py`·`test/integration/test_run_context_resolver.py`·`test/integration/test_capability_graph.py::test_active_claim_and_graph_step_reach_context_resolver [PLAN_45 인수]`·`test/unit/okf/test_embedding_usage.py::test_gateway_embedder_binds_replay_and_distinct_logical_calls`·`test/integration/test_model_budget_ledger.py::test_run_claim_mismatch_blocks_embedding_before_provider` |
| claim checkpoint metadata 비유출 + lease 만료 뒤 실제 usage 정산 | `test/integration/test_checkpoint_state_json_safe.py::test_parked_state_is_json_serializable`·`test/integration/test_model_budget_ledger.py::test_postgres_settlement_records_provider_cost_after_claim_expires` |
| versioned estimator 결정성·누락 차단·reservation↔actual 오차 재현 | `test/unit/model/test_token_estimator.py`·`test/unit/model/test_model_usage_measurement.py`·`test/integration/test_model_budget_ledger.py::test_postgres_ledger_settles_actual_usage_and_enforces_remaining` |
| run-backed OKF builder, stored bundle/active lease/tenant exact binding, repeated calls, measured usage | `test/unit/test_composition.py`·`test/unit/okf/test_embedding_usage.py`·`test/unit/okf/test_age_adapter_embed_usage.py`·`test/integration/test_model_budget_ledger.py` |
| frozen run authority DB immutability | `test/integration/test_runtime_state_machine.py::test_app_role_cannot_mutate_or_delete_frozen_run_snapshot` |
| provider-native output cap·빈 payload fail-closed | `test/unit/model/test_openai_provider.py`·`test/unit/model/test_deepseek_provider.py` |
| capability/vision/OKF gateway 회귀 | ~~`test/unit/application/test_capability_tick.py`~~ (PLAN_44 제거 → PLAN_45 인수)·~~`test/integration/test_vision_gateway.py`~~ (PLAN_70 Phase 3 D-23 제거)·`test/unit/okf/test_embedding_usage.py` |

active path는 profile-aware selective redactor, factual/context projection, typed `AgentDecision`, real
tool executor, active `cost_ref`/trajectory emission까지 연결한다. `create_agent` inner loop는 같은
ModelGateway를 chat-model adapter로 사용하고 before-model에서 identity/context/turn/budget을,
wrap-tool에서 server registry·ToolPolicyGateway를, after-model에서 structured decision/evidence를
검증한다. inner checkpointer/HITL/side-effect tool은 없다. soft memory는 tenant/user/agent RLS,
consent·purpose·TTL·provenance, propose-only/quarantine/delete/export를 강제하며 State Plane/OKF를
덮지 않는다.

| 추가 검증 대상 | 센서 |
|---|---|
| factual sensor·deterministic context trim·typed opposite decision | ~~`test/unit/application/test_capability_tick.py`~~ (PLAN_44 제거 → PLAN_45 인수)·~~`test/integration/test_capability_graph.py`~~ (PLAN_44 제거 → PLAN_45 인수) |
| real use-case executor·immutable proposal·durable audit | `test/integration/test_agent_tool_execution_pg.py`·~~`test/e2e/test_tick_capability_loop.py`~~ (PLAN_44 제거 → PLAN_45 인수) |
| active terminal trajectory·cost/eval refs | `test/integration/test_agent_trace_spans.py`·`test/integration/test_runtime_trajectory_eval_canary_pg.py` |
| frozen observation window/cohort digest, authenticated independent review, DB-recomputed same-holdout primary·safety·cost·p95 evidence, promotion maker/checker | `test/unit/evaluation/test_experiment_gate.py`·`test/integration/test_eval_promotion_api_pg.py` |
| bounded LangChain middleware inner loop | ~~`test/unit/agents/test_inner_agent.py`~~ (PLAN_44 제거 → PLAN_45 인수) |
| inner model settled-result exact replay, collision/pending fail-closed, PII-free RLS ledger | ~~`test/unit/agents/test_inner_model_replay.py`~~ (PLAN_44 제거 → PLAN_45 인수)·~~`test/integration/test_inner_model_replay_pg.py`~~ (PLAN_44 제거 → PLAN_45 인수) |
| soft-memory RLS/consent/TTL/quarantine/delete/export | ~~`test/security/test_soft_memory_rls.py`~~ (PLAN_44 제거 → PLAN_45 인수)·~~`test/security/test_soft_memory_api_security.py`~~ (PLAN_44 제거 → PLAN_45 인수)·~~`test/integration/test_soft_memory_pg.py`~~ (PLAN_44 제거 → PLAN_45 인수) |
| active soft-memory candidate ToolPolicyGateway/quota/audit admission·frozen deny persistence 0·propose-only persistence·replay idempotency·opaque checkpoint refs | ~~`test/unit/memory/test_soft_memory_proposal_hook.py`~~ (PLAN_44 제거 → PLAN_45 인수)·~~`test/unit/application/test_capability_tick.py`~~ (PLAN_44 제거 → PLAN_45 인수)·~~`test/unit/agents/test_inner_agent.py`~~ (PLAN_44 제거 → PLAN_45 인수)·~~`test/integration/test_soft_memory_runtime_proposal.py`~~ (PLAN_44 제거 → PLAN_45 인수)·`test/integration/test_soft_memory_api_pg.py::test_runtime_candidate_creates_one_audited_pending_proposal_on_replay [PLAN_45 인수]` |

### 0.6 PLAN_39 M5 MON-03 Deep Agents production pilot (2026-07-13, GREEN)

MON-03 sensor가 명시적으로 dossier를 선택한 경우에만 frozen ref projection을 durable
`deep_agent_jobs`에 enqueue한다. 부모 LangGraph run은 child job ref를 checkpoint에 보존한 채
active/pending으로 lease를 반환하고, 다음 `/tick`에서 child terminal 상태를 exact rollup한다.
worker는 tenant별·전체 claim 수와 wall-clock을 제한하고, model/tool 경계마다 heartbeat·취소·deadline을
확인한다. crash reclaim은 attempt-scoped model/tool idempotency namespace를 사용하되 누적 budget은
동일 parent ledger에서 차감한다. authenticated GET/cancel 표면은 tenant/store membership과 manager role을
강제하며 frozen context·prompt·transcript·secret을 응답하지 않는다.

| 검증 대상 | 센서 |
|---|---|
| bounded specialist graph, attempt-scoped replay, timeout/heartbeat | ~~`test/unit/agents/test_mon03_deep_agent.py`~~ (PLAN_44 제거 → PLAN_45 인수) |
| parent pending→terminal exact rollup과 missing resolver fail-closed | ~~`test/integration/test_capability_graph.py`~~ (PLAN_44 제거 → PLAN_45 인수) |
| PostgreSQL RLS, heartbeat/reclaim, cancel-vs-complete 단일 winner | `test/integration/test_deep_agent_jobs_pg.py` (PLAN_44가 지웠고 **PLAN_45 Phase 3.5가 그대로 되살렸다** — 이 계약은 그래프가 아니라 `0033` 스키마에 걸려 있어 도너 이식과 무관하게 유효하다) |
| authenticated safe GET/cancel API | ~~`test/unit/api/test_deep_agent_jobs_api.py`~~ (PLAN_44 제거 → PLAN_45 인수) |
| outer enqueue→child graph/model/tool→parent complete 전체 경로 | ~~`test/e2e/test_mon03_deep_agent_job.py`~~ (PLAN_44 제거 → PLAN_45 인수) |
| per-tenant/global bounded drain과 outer failure 독립 drain | `test/integration/test_tick_runtime.py` |
| provider/lease/job/tick timeout window 조립 검증 | `test/unit/test_composition.py` |

현재 active multi-agent scope는 MON-03 비동기 dossier 한정이다. 다른 capability는 single-decision 또는
bounded inner-agent 경로를 사용하며 child lifecycle을 임의로 생성하지 않는다.

### 0.7 Executable digest rolling contract

`0048_runtime_executable_digest.sql`은 v1/v2 동시 쓰기를 허용하는 expand 단계다. 배포 workflow가
schema-v2 image를 100%로 전환하고 digest-less Cloud Run revision을 drain한 뒤에만 별도 contract job이
fresh v1/digest-less write를 원자적으로 차단한다. 기존 v1 run/job은 `version_unavailable`로만 종료된다.

| 검증 대상 | 센서 |
|---|---|
| expand/contract SQL 분리·명시적 production opt-in | `test/unit/deploy/test_storeos_migrations.py` |
| traffic 100%→legacy revision drain→contract 순서와 forward-only rollback | `test/unit/deploy/test_backend_deploy_workflow.py` |
| v1 writer expand 호환·v2 즉시 binding·atomic contract | `test/integration/test_runtime_executable_digest_migration_pg.py` |
| 기존 v1 run을 lease 없이 `version_unavailable` terminalize | `test/integration/test_run_queue_pg.py` |

## 1. 실행
```
pytest                      # 전체 커널 테스트
pytest -m "not awaiting_impl"   # 지금 도는 것만(하네스 self-check)
pytest -m security          # 침투/회귀 (cross-tenant·권한상승·injection·자동제출금지)
pytest -m integration       # 인프라 통합 (RLS·checkpointer·outbox·OKF)
pytest -m readiness         # 출시 게이트 (SPEC §18)
pytest -m e2e_loop          # capability 전체 운영 루프
```

**`live` 마커 (PLAN_45 Phase 2.7)** — 실 LLM/외부 API 크레덴셜로 **밖으로 나가는** 테스트.
`test/conftest.py`가 기본 skip하며 `STORE_OS_LIVE_TESTS=1`일 때만 실행된다.
도너처럼 `addopts`에 `-m "not live"`를 넣지 않는다 — 그러면 `pytest -m security` 같은
선택 실행이 `-m`을 덮어써 실 API를 때린다. opt-in 방식은 선택 실행과 무관하게 닫힌다.
```
STORE_OS_LIVE_TESTS=1 pytest -m live   # 크레덴셜 있을 때만
```

🔴 **한 번에 한 세션만 돌린다 — 이제 자물쇠가 강제한다** (2026-08-23).

로컬 Postgres(`storeos`)는 체크아웃 사이에 공유되고 `pg_migrated` 가 세션마다
`DROP SCHEMA public CASCADE` 로 시작한다. 두 세션이 겹치면 한쪽이 만든 표를 다른 쪽이
지우고, 그 실패는 **무관한 테스트에서 무관한 모양으로** 나타난다 — 실측:

```
.EFEFF.....FFFEEEFEEFEFEFE.....FFFFFFFF...F.F.....E....  [ 14%]
```

🥇 **이 그림은 코드 결함과 구별되지 않는다.** 그래서 개별 실패를 읽기 전에 물어라 —
*"좁은 변경이 무관한 것을 이렇게 많이 죽일 수 있나"*. 지금은 물을 필요가 없다:
`pg_migrated` 가 **부수기 전에** advisory lock 을 잡고, 못 잡으면 0.4초 만에 멈추며
누가 쥐고 있는지(pid·시작시각)를 말한다. 자물쇠는 연결이 끊기면 스스로 풀리므로
크래시한 실행이 다음 실행을 영구히 막지 않는다.

| 지키는 사실 | 센서 |
|---|---|
| 자물쇠를 `DROP SCHEMA` **앞**에서 잡는가 · 세션 내내 쥐고 있는가(generator) · 못 잡으면 `pytest.fail` 로 멈추는가 | `test/harness/test_shared_db_single_session.py` |

⚠️ 병행이 꼭 필요하면 **다른 DB 를 준다** — `STOREOS_TEST_ADMIN_DSN`·`STOREOS_TEST_APP_DSN`.
(§D 의 로컬 개발 DB `storeos_dev`, live E2E 의 `storeos_live` 가 분리돼 있는 이유와 같다.)

## 2. 계층 구조 (Clean Architecture)
- `src/domain/interfaces/ports/` — **contract-first** 포트(계약) 패키지. import 표면은 `src.domain.interfaces.ports`(모든 public 이름을 `__init__.py`가 명시 재수출), 물리 파일은 주제별 분할. capability·infra가 의존할 단일 표면.
- `test/conftest.py` — `awaiting_impl` 자동 skip 훅 + 공통 픽스처(actor/tenant/페이크).
- `test/fakes.py` — in-memory 테스트 더블(포트 구현). 실제 어댑터가 생기면 픽스처만 교체.
- 테스트는 포트에 대해 작성, 지금은 페이크로 검증 → 실제 구현으로 무중단 전환.

**도너 에이전트 트리 (PLAN_45 Phase 2.6/2.7)** — 이식된 에이전트 엔진과 그 자체 스위트:

| 경로 | 내용 |
|---|---|
| `src/{domain,application}/agents/` | 도너 도메인·유스케이스. **stdlib만** 씀(AST 가드가 강제) |
| `src/infrastructure/agents/` | 도너 어댑터 + **골격 접합부 4종**(`*_seam.py`) |
| `test/unit/agents/` · `test/integration/agents/` · `test/e2e/agents/` | 도너 스위트 |
| `test/support/models.py` | `ScriptedChatModel` — 실호출 없이 에이전트 배선을 검증하는 결정론 모델 |

접합부(`executor_seam`·`notifier_seam`·`model_seam`·`search_seam`)가 도너의 집행·알림·
모델·검색을 각각 승인·outbox·ModelGateway·ToolPolicyGateway 뒤로 돌린다. 도너 코드는
그대로 두고 **권위만 골격이 갖는다**.

**계약 확장 — `ModelResult.tool_calls` (PLAN_45 Phase 3.1)**

도너 ReAct 루프는 모델이 도구 호출을 돌려줘야 성립하는데 게이트웨이 경로에 그 자리가
없었다. 우회는 privacy·예산·감사를 통째로 건너뛰므로 **포트를 넓혔다**:

| 계약 | 변화 |
|---|---|
| `ModelToolCall` | 신설 — `name`·`arguments`·`call_id`. **요청이지 허가가 아니다** |
| `ModelResult.tool_calls` | 신설, 기본 `()` — BLOCK 경로가 기본값을 유지해 fail-closed |
| `Provider` | 3-튜플 `(text, usage, tool_calls)` **선택** 허용. 기존 2-튜플 무변경 |

센서: [`test/unit/model/test_model_tool_calls.py`](test/unit/model/test_model_tool_calls.py)
(9건 — 전달·하위호환·BLOCK 무유출·계약위반 차단 5종·인가 분리) ·
계약 sentinel `test_model_result_carries_a_tool_call_channel`.

**`/tick` 배선 (PLAN_45 Phase 3)**

| 센서 | 지키는 것 |
|---|---|
| `test/unit/agents/test_tick_driver.py` | INV-1 3분기(크래시창 멱등)·미승인 무전진·테넌트 바인딩 thread_id·**예외 살균**(C6) |
| `test/unit/agents/test_tick_driver_composition.py` | run별 권위를 `RunContextResolver`로 적재·지시 fail-closed |
| `test/unit/agents/test_subagent_authority.py` | **subagent 권위 봉인**(C4) — 외부효과 도구 위임 금지·R0/R1 상한·구조적 격리 회귀 |
| `test/unit/agents/test_instructions.py` | 매핑 없는 capability는 구동 불가 · 매핑된 것은 deep agent 계약 보유 |
| `test/integration/test_tick_runtime.py` (agent 절) | `driver_kind` 정직성 · 실 배선으로 모델 경계 도달 |

⚠️ 도너 도구 8종은 canonical 도구 레지스트리 밖이라 `ToolPolicyGateway` R-tier·quota·감사가
붙지 않는다(등록된 것은 `web_search`뿐). 권위는 접합부와 도너 ReviewGate가 잡는다 —
레지스트리 편입은 별도 결정(`PLAN_45 §7`).

### 2.1 RED Stub Inventory 운영 규칙

| 필드 | 의미 |
|---|---|
| `plan` | 소유 PLAN. 공동 소유면 primary PLAN을 쓰고 source_doc에 보조 PLAN을 기록 |
| `phase/task` | PLAN phase 또는 PLAN_27 Task |
| `file` | 실제 존재하는 테스트 파일 또는 future/backlog reference |
| `status` | `materialized_stub`, `active_green`, `future/backlog`, `missing_stub` |
| `active_now` | 현재 selectable RED inventory에 포함되는지 |
| `activation_gate` | 언제 `awaiting_impl` 제거/본문 구현 대상이 되는지 |
| `source_doc` | 근거 문서 |

대표 inventory:

| plan | phase/task | file | status | active_now | activation_gate | source_doc |
|---|---|---|---|---|---|---|
| PLAN_27 | Task 0 canonical contract parity | `test/unit/domain/test_runtime_contracts.py` | active_green + expandable | yes | W1.1 | PLAN_27, PLAN_01 |
| PLAN_28 | control-plane-ready kernel contract | `docs/plans/PLAN_28_agentops_control_plane_ready_kernel.md` + readiness manifest self-check | materialized_doc / missing_test_stub | yes | W1.1/W7.6 | PLAN_28 |
| PLAN_29 | OTel observability contract (LangSmith 제거 2026-08-15) | `docs/plans/PLAN_29_langsmith_observability_contract.md` + observability readiness entries | materialized_doc / active_green_readiness | yes | W7.2/W7.6 | PLAN_29 |
| PLAN_01 | P2 C5 backend GUC/direct disabled | `test/security/test_jwt_rls.py` | materialized_stub | yes | W1.2 | PLAN_01 |
| PLAN_07/33 | automation registry + event→review inbox | `test/integration/test_automation_registry_api_pg.py`, `test/security/test_triage_routing.py` | active_green_local_api | yes | scheduler/event bus·goal trigger는 fail-closed, hosted activation 별도 | PLAN_07, PLAN_33 |
| PLAN_08 | JWT direct path + tenant control/quota API | `test/integration/test_phase2_platform_schema.py`, `test/integration/test_control_plane_api_pg.py`, `test/integration/test_tenant_quota.py` | active_green_local_api | yes | 실제 platform identity/config·hosted RLS smoke | PLAN_08 |
| PLAN_09 | Kakao consent/template/dispatch guards (`dispatch_kakao` 와 그 시험은 PLAN_70 Phase 2에서 제거) | `test/unit/phase2/test_foundations.py`, `test/unit/drivers/test_notify.py` | active_green_contract; send_not_implemented | yes | transport·Skill/photo endpoint 구현 후 채널 심사/키 | PLAN_09 |
| PLAN_10 | POS mapper/ingest + signed webhook local boundary | `test/integration/test_pos_webhook_api_pg.py`, POS mapper/driver/ingest tests | active_green_local_api | yes | partner OAuth·가맹점 동의·live credential/worker/downstream activation | PLAN_10 |
| PLAN_11 | eval dataset/Wilson/promotion/canary local control plane | `test/integration/test_eval_promotion_api_pg.py`, `test/unit/phase2/test_foundations.py`, `test/evals/` | active_green_local_api | yes | LangSmith telemetry flywheel·운영 데이터·online traffic activation | PLAN_11 |
| PLAN_12~17 | GRO/INT draft/read/preview + internal-operation APIs | `test/integration/test_growth_api_pg.py`, `test/integration/test_internal_operations_api_pg.py`, `test/unit/phase2/test_growth.py` | active_green_local_api | yes | Google/Meta/Kakao/MOLIT/supplier source OAuth·publish/send·live data | PLAN_12~17 |
| PLAN_18~19 | 발주 추천·프랜차이즈 로드맵 local API | `test/integration/test_internal_operations_api_pg.py`, `test/unit/phase2/test_operations.py` | active_green_local_api | yes | supplier/POS live order execution과 real source activation | PLAN_18~19 |
| PLAN_20 | 세무 규칙/notice seam (`prepare_tax_review_package` 와 그 시험은 PLAN_70 Phase 2에서 제거) | `test/unit/phase2/test_operations.py`, 관련 세무 단위 테스트 | active_green_contract | yes | 세무 법률 sign-off·SaaS/신고 실행 | PLAN_20 |
| PLAN_22 | 직원 출퇴근·업무·동의 mobile/API boundary | `test/integration/test_employee_operations_api_pg.py`, web/mobile typecheck | active_green_local_api | yes | push/native-device/store rollout | PLAN_22 |
| PLAN_23 | runtime approval UI + redacted dashboard inspector + 직원앱 표면 | `e2e/tests/*.spec.ts`, `test/integration/test_product_approval_bridge.py`, `test/integration/test_dashboard_api_pg.py`, web/mobile typecheck | active_green_local_surface | yes | hosted identity, live data/push, native/hosted rollout | PLAN_23 |

`awaiting_impl` marker는 가능하면 `awaiting_impl("PLAN_x Phase/Task ...")`처럼 출처 인자를 가진다. bare marker는 legacy 허용 상태지만, 신규 stub은 출처 인자를 필수로 한다.

### 2.2 Readiness marker policy

- `pytest -m readiness`는 출시 게이트의 대표/capstone만이 아니라 W12 출시 판단에 직접 필요한 gate를 포함해야 한다.
- Readiness "green" means all blocking PLAN_28 manifest entries are collected, non-`awaiting_impl`, non-skipped, passing, and `release_claim_allowed=true`.
- `pytest -m readiness` exit 0 is insufficient when selected tests are skipped or only capstone stubs are selected.
- `test/readiness/*`는 manifest/capstone 역할을 한다.
- quality, SLO, runbook, trace/privacy/gateway처럼 readiness에 직접 영향을 주는 테스트는 `security`/`integration`/`unit` marker와 함께 `readiness` 보조 marker를 가질 수 있다.
- 최소 readiness 범위는 `test/readiness/test_readiness_gate.py`, `test/readiness/test_runbooks_minimal.py`, `test/unit/phase2/test_foundations.py`(승급 품질 판정), `test/unit/observability/test_slo_readiness.py`, trace/privacy/gateway 대표 테스트를 포함하도록 PLAN_06/25와 동기화한다.
- PLAN_28 readiness manifest schema는 `test_id`, `marker`, `source_plan`, `w12_requirement`, `owner`, `active_now`, `blocking`, `command`, `implementation_state`, `awaiting_impl_source`, `collected_by_readiness`, `last_result`, `release_claim_allowed`를 필수 필드로 한다.
- `test/readiness/readiness_manifest.json` + `test/readiness/test_readiness_manifest.py`는 manifest membership이 marker collection과 drift 나면 실패해야 한다.
- W12 전에는 `pytest -m "readiness and not awaiting_impl"`가 blocking evidence set을 수집하고 zero skip/pass해야 한다.

### 2.3 C5/JWT direct path split

- Backend worker는 transaction-local GUC를 유지한다. Phase 2 direct path는 검증된 Supabase JWT의 사용자 수정 불가 `app_metadata.tenant_id/role`만 사용한다.
- Data API grant는 membership self-read, consent self, staff task scope, inquiry self, notification self-read로 제한한다. 제어면·평가·시크릿 테이블은 app role 전용이다.
- 검증: `test/integration/test_phase2_platform_schema.py` + `test/unit/infrastructure/test_supabase_jwt.py`. JWT 누락/변조·user_metadata 권한상승은 fail-closed다.

### 2.4 Eval 테스트 마커 및 경로 정책 — PLAN_11 local control plane GREEN, external telemetry pending [PLAN_31 T8-F1/T8-F6/T8-F9]

> Wilson 하한·promotion/canary/rollback·known-good·dataset gate 순수 규칙은 `test/unit/phase2/test_foundations.py`와 작은 `test/evals/` smoke에서 GREEN이다. dataset·pinned model version·eval run·promotion 승인/반려·canary/rollback의 로컬 persistence/API는 `test/integration/test_eval_promotion_api_pg.py`로 검증된다. LangSmith telemetry→dataset flywheel, 실제 운영 데이터 축적과 online traffic activation은 별도 external/rollout gate이며, 자동 무검토 L3 승급은 열지 않는다.

#### Grader 마커 분리

| 마커 | 대상 capability | 성격 | CI 동작 |
|---|---|---|---|
| `@pytest.mark.cheap_grader` | MON-02(마진 계산)·PEO-01(근무제약) | code-based 결정론 grader | Wilson smoke는 full `pytest`에 포함. capability별 전용 grader/별도 marker CI step은 pending |
| `@pytest.mark.llm_judge` | EXE-01(Vision 신뢰도)·MON-03(지원금 초안 품질) | LLM 판정 필요 grader | preview/prod 환경 전용, CI 머지 비차단 |

`cheap_grader`와 `llm_judge`는 단일 테스트에 중복 부여하지 않는다. code-based 검증이 가능한 항목은 반드시 `cheap_grader`를 우선 적용한다.

#### Suite 분리 — capability vs regression

| suite | 경로 | `-m` 마커 | CI 신호 | 설명 |
|---|---|---|---|---|
| capability suite | `test/evals/capability/` | `-m capability` | 비차단 | "오를 언덕" — 능력 신장 측정. 일관 통과 시 `promote_to_regression()` |
| regression suite | `test/evals/regression/` | `-m regression` | active smoke는 full `pytest`가 실패로 표시한다(머지는 막지 못한다). 별도 marker workflow 는 없다 | 현재 Wilson threshold smoke. production dataset/backtest suite는 pending |

`pytest -m regression`은 현재 active Wilson smoke를 실행한다. 이 테스트는 full `pytest`에도 포함되어 실패 시 CI를 막지만, regression 전용 workflow나 production dataset/backtest를 의미하지 않는다. `pytest -m capability`는 비차단(리포트 전용)이다.

#### Golden dataset 경로

- capability별 golden dataset: `test/evals/golden/{capability}/` (예: `test/evals/golden/exe01/`, `test/evals/golden/mon03/`)
- 초기 체크인 규모: capability 4개 × 최소 5 라벨 = 20건 시작 → ~100건으로 성장
- `JudgeCalibrationReport.judge_disagreement_threshold` 정의는 PLAN_11 Phase 1 QG 항목으로 편입 (`JudgeCalibrationReport` 타입은 PLAN_70 Phase 2에서 제거)

#### 실행 명령 (PLAN_11 착수 후)

```
pytest -m regression                   # 현재 Wilson regression smoke
pytest -m "capability and not awaiting_impl"   # 능력 측정(비차단)
pytest -m cheap_grader                 # 현재 Wilson cheap-grader smoke
pytest -m llm_judge                    # LLM judge (preview/prod 전용)
```

### 2.5 정적/보안 스캐너 상태

현재 CI의 blocking Python gate는 `uv lock --check`, `ruff`, `mypy`, `pytest`, `pytest -m security`, `pytest -m readiness`이다. `bandit`, `semgrep`, `vulture`, `pip-audit`, `import-linter`는 아직 dev dependency/config/CI gate로 활성화되어 있지 않으며, 현 시점에서는 수동 감사 도구 후보로만 취급한다. 이 도구들을 차단 gate로 선언하려면 먼저 dev dependency와 설정 파일, false-positive triage 기준, CI step을 같은 PR에서 추가한다.

## 3. 플랜 → 테스트 매핑

### PLAN_01 기반 (커널 backbone)
| Phase | 테스트 | 마커 |
|---|---|---|
| P1 도메인·포트 | `test/unit/domain/test_entities.py`·`test_value_objects.py`·`test_write_path.py`·`test_runtime_contracts.py` | — |
| P2 State/RLS | `test/integration/test_rls_isolation.py`·`test_composite_fk.py` · `test/security/test_cross_tenant.py`·`test_jwt_rls.py` | integration/security |
| P3 Identity | `test/unit/application/test_identity.py` · `test/security/test_run_context_authority.py` · ~~`test/unit/kernel/test_run_budgets.py`~~ (PLAN_44 제거 → PLAN_45 인수) | security |
| P4 Kernel/HITL | ~~`test/integration/test_capability_graph.py`~~ (PLAN_44 제거 → PLAN_45 인수)·`test_resume_exactly_once.py`·`test_runtime_state_machine.py`·~~`test/unit/kernel/test_run_budgets.py`~~ (PLAN_44 제거 → PLAN_45 인수)·`test/unit/kernel/test_subagent_runtime_manifest.py` | integration |
| P5 Write-path/RBAC | `test/security/test_rbac_matrix.py`·`test_tool_gateway_policy.py`·`test_model_gateway_privacy.py` | security |
| P6 Outbox | `test/integration/test_outbox_idempotency.py`·`test_outbox_retry.py`·`test_approval_outbox_atomicity.py`·`test_async_identity_handoff.py` | integration |
| P7 OKF | `test/integration/test_okf_age_adapter.py` (파일 시스템 어댑터 `FsOKFAdapter` 와 그 시험 3개는 2026-10-07 PLAN_70 B6a 에서 삭제) | integration |

### PLAN_02 드라이버
| Phase | 테스트 | 마커 |
|---|---|---|
| P1 공통 베이스 | `test/unit/drivers/test_base_resilience.py`·`test_driver_observability.py` | — |
| P2 업로드/Vision | `test/integration/test_upload_driver.py`·~~`test_vision_eval.py`~~·~~`test_vision_gateway.py`~~ (PLAN_70 Phase 3 D-23 제거) | integration |
| P3 기업마당 | `test/unit/drivers/test_bizinfo_mapper.py`·`test/integration/test_bizinfo_fetch.py` | integration |
| P4 소진공/기상청 | (소진공·기상청 매퍼와 그 시험 파일, 법제처 어댑터 `LawRefDriver` 와 그 시험 파일은 2026-10-07 PLAN_70 B6h·B7h 에서 삭제) | integration |
| P5 notify | `test/unit/drivers/test_notify.py` | — |

### PLAN_06 크로스커팅 (출시 게이트)
| Phase | 테스트 |
|---|---|
| P1 PII | `test/security/test_model_gateway_privacy.py`·`test_staff_consent.py` (~~`test/security/test_pii_policy.py`~~·~~`test_consent_and_purpose.py`~~ 는 시험 전용 사본만 검사해 PLAN_70 Phase 3 D-14 에서 지움. 목적 외 이용 금지는 제품에 없는 규칙이라 `test/harness/test_rules_absent_from_the_product.py` 가 공백으로 등재) |
| P2 Trace/Injection | `test/security/test_trace_redaction.py`·`test_prompt_injection.py`·`test/integration/test_agent_trace_spans.py` |
| P3 Guardrails | `test/integration/test_automation_to_graph_run_pg.py`(끄기·하루 실행 한도) (~~`test/unit/test_guardrails.py`~~ 는 PLAN_70 Phase 3 D-14 에서 지움. 금액 상한·야간 발송 금지는 제품에 없는 규칙) |
| P4 Promotion | `test/unit/phase2/test_foundations.py`·`test/integration/test_eval_promotion_api_pg.py` (~~`test/integration/test_promotion.py`~~·~~`test/integration/test_quality_readiness.py`~~ 는 사본의 임계값(표본 30건)이 제품(50건)과 달라 PLAN_70 Phase 3 D-14 에서 지움) |
| P5 Cost | (~~`test/unit/test_cost_model.py`~~ 는 PLAN_70 Phase 3 D-14 에서 지움. 월 비용 산식은 제품에 없는 규칙) |
| P6 Readiness | `test/readiness/test_readiness_gate.py`·`test/readiness/test_runbooks_minimal.py` |

### PLAN_27 Agent Runtime Orchestration Contract
| Area | 테스트 |
|---|---|
| durable runtime state machine | `test/integration/test_runtime_state_machine.py` |
| runtime identity/full policy snapshot freeze | `test/integration/test_runtime_state_machine.py`·`test/integration/test_run_context_resolver.py` |
| canonical runtime contract parity | `test/unit/domain/test_runtime_contracts.py` |
| all-tool gateway | `test/security/test_tool_gateway_policy.py` |
| model privacy/binding/budget gateway | `test/security/test_model_gateway_privacy.py`·`test/unit/model/test_model_usage_measurement.py`·`test/unit/model/test_openai_provider.py`·`test/unit/model/test_deepseek_provider.py` |
| C5 GUC/JWT | `test/security/test_jwt_rls.py` |
| approval/outbox atomicity | `test/integration/test_approval_outbox_atomicity.py` |
| async identity handoff | `test/integration/test_async_identity_handoff.py` |
| subagent runtime manifest | `test/unit/kernel/test_subagent_runtime_manifest.py` |

### PLAN_28 AgentOps Control-Plane-Ready Kernel
| Area | Evidence |
|---|---|
| thin overlay / authority boundary | `docs/plans/PLAN_28_agentops_control_plane_ready_kernel.md` |
| readiness manifest schema | `test/readiness/readiness_manifest.json` + `test/readiness/test_readiness_manifest.py` |
| canonical data classification path | `docs/specs/data-classification.md` |
| policy snapshot ref propagation | `test/unit/domain/test_runtime_contracts.py` + PLAN_27 async/job tests |
| Phase 1/Phase 2 control-plane boundary | PLAN_25 W5/M2 gate and PLAN_28 out-of-scope section |

### PLAN_29 Observability Contract (OTel → self-host Langfuse)
| Area | Evidence |
|---|---|
| thin overlay / authority boundary | `docs/plans/PLAN_29_langsmith_observability_contract.md` |
| trace schema/envelope | `test/unit/observability/test_trace_schema.py` |
| metric dimensions | `test/unit/observability/test_metric_dimensions.py` |
| cost evidence | `test/unit/observability/test_cost_budget.py` |
| SLO readiness | `test/unit/observability/test_slo_readiness.py` |
| agent trace spans/order | `test/integration/test_agent_trace_spans.py` |
| eval sampling/retention | `test/integration/test_online_eval_automation.py` (~~`test/integration/test_eval_sampling_retention.py`~~ 는 PLAN_70 Phase 3 D-14 에서 지움. 오류·고비용·저점수 run 보존 판정은 제품에 없는 규칙) |
| trace redaction | `test/security/test_trace_redaction.py` |
| model gateway privacy | `test/security/test_model_gateway_privacy.py` |
| connector credentials no-trace | `test/security/test_credential_ref.py` (~~`test/security/test_connector_credentials.py`~~ 는 PLAN_70 Phase 3 D-14 에서 지움) |
| tenant trace isolation | `test/integration/test_runtime_trajectory_eval_canary_pg.py` (~~`test/security/test_isolation_surfaces.py`~~ 는 PLAN_70 Phase 3 D-14 에서 지움) |
| **ref 불투명성**(PLAN_51 P0.1/P0.2) | `test/security/test_trace_ref_opacity.py`(34) · `test/integration/test_trace_ref_opacity_pg.py`(6) |
| **싱크 목적지 강제**(PLAN_51 P0.3/P0.4) | `test/security/test_trace_sink_destination.py`(14) |
| **테넌트 국외이전 옵트아웃**(PLAN_51 P0.5) | `test/security/test_trace_tenant_optout.py`(5) |
| **전송 실패 가시성**(PLAN_51 Phase 1) | `test/unit/observability/test_span_export_visibility.py`(4) |
| **관측 실패의 비치명성**(PLAN_51 SC-7) | `test/unit/observability/test_trace_record_is_not_fatal.py`(6) |
| **baseline run 스코프 캐시**(PLAN_51 Phase 2) | `test/unit/observability/test_baseline_ref_cache.py`(4) |
| **exporter 단일화**(PLAN_51 Phase 2) | `test/unit/agents/test_tick_driver_composition.py`(주입 트레이서 재사용 · tracer 없이는 `TypeError`) |
| **OTel id 파생**(PLAN_51 Phase 3) | `test/unit/observability/test_otel_id_derivation.py`(6) — 폭 32/16 hex · 결정론 · raw 헤더 거부 |
| **trace 계층**(PLAN_51 Phase 3 · SC-1) | `test/unit/observability/test_trace_hierarchy.py`(4) — trace 1건·root 1개·자식 전부 parent |
| **커넥션 풀**(PLAN_51 Phase 2) | `test/integration/test_connection_pool_pg.py`(4) — 백엔드 재사용 · DSN당 풀 1개 · **테넌트 GUC 미누수** |
| **팩토리 계약**(PLAN_51 Phase 2) | `test/harness/test_connection_factory_contract.py`(3, 상시) — 팩토리 결과를 `with` 밖에서 붙잡으면 실패. 양성 대조 + 빌더 호출 면제 |
| **모델 경계 span**(PLAN_51 Phase 5a) | `test/unit/observability/test_tracing_model_gateway.py`(7) — 앞 5단 순서 · **R-1 회귀**(`APP_ENV=prod` 강제) · 원문 미노출 |
| **모델 경계 배선**(PLAN_51 Phase 5a) | `test/unit/agents/test_tick_driver_tracing.py` AST 센서 — 조립이 `gateway=traced_gateway` 를 넘기는가 |
| **도구 경계 span**(PLAN_51 Phase 5b) | `test/unit/observability/test_tracing_tool_executor.py`(6) — 거부는 `tool.call` 없이 · 실패는 둘 다 · 자유문자열 해싱 · **배선 검증 센서** |
| **접합부 span 소유권**(PLAN_51 Phase 5c) | `test/unit/agents/test_seam_span_ownership.py`(3) — 정책 경계가 하나임을 전제로 단언 · 소유하지 않은 어휘 미발화 |
| **종결 어휘·커버리지**(PLAN_51 Phase 4·6) | `test/unit/agents/test_tick_driver_tracing.py`(승인 대기 `approval.gate` · 실패 `guardrail.block` · **완료 시 `driver.call` 미발화**) · `test/unit/observability/test_terminal_coverage_gate.py`(8, **게이트 한계 고정 포함**) |
| **사용량 투영·싱크 상태**(PLAN_51 Phase 7) | `test/unit/observability/test_usage_projection.py`(5, 봉투 필드 불변 + 값 PII 스캔) · `test_trace_sink_readiness.py`(5, 4상태) |

### PLAN_26 AgentOps Cloud-native Overlay
| Area | 테스트 |
|---|---|
| runtime budgets/cost | ~~`test/unit/kernel/test_run_budgets.py`~~ (PLAN_44 제거 → PLAN_45 인수)·`test/unit/observability/test_cost_budget.py` |
| trust boundary | `test/security/test_run_context_authority.py` (~~`test/security/test_trust_boundary.py`~~ 는 PLAN_70 Phase 3 D-14 에서 지움) |
| isolation/credentials | `test/integration/test_rls_isolation.py`·`test/security/test_credential_ref.py` (~~`test/security/test_isolation_surfaces.py`~~·~~`test/security/test_connector_credentials.py`~~ 는 PLAN_70 Phase 3 D-14 에서 지움) |
| trace/metrics/SLO | `test/unit/observability/test_trace_schema.py`·`test_metric_dimensions.py`·`test_slo_readiness.py`·`test/integration/test_agent_trace_spans.py` |
| eval/degraded/readiness | `test/integration/test_online_eval_automation.py`·`test/unit/phase2/test_foundations.py`·`test/readiness/test_runbooks_minimal.py` (~~`test/integration/test_eval_sampling_retention.py`~~·~~`test/integration/test_degraded_mode.py`~~·~~`test/integration/test_quality_readiness.py`~~ 는 PLAN_70 Phase 3 D-14 에서 지움) |

### 런타임 spine · 지식 플레인 · 관측성 (IMPL_TRAJECTORY, 2026-06-25)
> `/tick` 런타임·OKF AGE·exporter 실배선. DB/kp-db 미가용 시 graceful skip.

| Area | 테스트 |
|---|---|
| `/tick` DB-as-queue (PLAN_34 §3.3) | `test/integration/test_run_queue_pg.py`(lease claim·visibility·격리) |
| `/tick` 런타임 패스 (PLAN_34 §3.2) | `test/integration/test_tick_runtime.py` · api `test/unit/api/test_app.py`(/tick·drain) |
| 실 LangGraph GraphDriver (PLAN_27 T6) | ~~`test/integration/test_graph_driver.py`~~ (PLAN_44 제거 → PLAN_45 인수)(interrupt/resume) · `test_tick_langgraph_e2e.py` |
| OKF AGE+pgvector 실어댑터 (PLAN_32) | `test/integration/test_okf_age_adapter.py`(hybrid·격리·staging) |
| 관측성 exporter (PLAN_29) | `test/integration/test_otel_exporter.py`(env-gated·redaction·**OTLP 인증 파생**). ⚠️ `test_langsmith_tracer.py`는 LangSmith 제거로 삭제됐다(2026-08-15) — 싱크는 self-host Langfuse 하나다 |

### Capability (MVP 4개 + Phase 1 신규 2개) — 각 Phase 5 = `test/e2e/*_loop` (Python 전체 루프, Playwright 아님)
> 실 PG 통합(`test/integration/test_*_real_repo.py`)은 로컬 Postgres 미가용 시 graceful skip(CI-safe). 2026-06-25 배선.

| Capability | 단위/통합 | 루프(E2E) |
|---|---|---|
| EXE-01 (PLAN_03) | `test/unit/exe/test_manual_domain.py` · `test/integration/test_manual_{capture,eval,distribute}.py`(eval은 PLAN_70 Phase 3 D-23 제거) · 실PG ~~`test/integration/test_exe01_real_repo.py`~~ (PLAN_70 Phase 3 D-23 제거) | — |
| MON-03 (PLAN_04) | `test/unit/mon/test_grant_match.py` · `test/integration/test_grant_{ingest,draft,deadline}.py` · `test/security/test_no_auto_submit.py` · 실PG `test/integration/test_mon03_real_repo.py`·`test_repo_jsonb.py`·`test_bizinfo_ingest_live.py`(gated) | `test/e2e/test_mon03_loop.py` |
| PEO-01 (PLAN_05) | `test/unit/peo/test_labor_constraints.py`·`test_conflict.py` · `test/integration/test_{schedule_input,generate_schedule,confirm_schedule}.py` · 실PG `test/integration/test_peo01_real_repo.py` | `test/e2e/test_peo01_loop.py` |
| MON-02 (PLAN_05B) | `test/unit/mon/test_margin_calc.py` (루프·use case 시험은 PLAN_70 Phase 2에서 제거) | — |
| PEO-02 (PLAN_35) 출퇴근·근태 | `test/unit/peo02/test_attendance_{classifier,entities}.py`·`test_notify_attendance.py` · 실PG `test/integration/test_peo02_persistence.py` | `test/e2e/test_peo02_loop.py` |
| LAB-01 (PLAN_36) 노무 | `test/unit/lab01/*` · `test/security/test_labor_no_autosubmit.py` · 실PG `test/integration/test_lab01_persistence.py`·`test_labor_rate_schema.py` · signed release gate `test/readiness/test_readiness_fresh_results.py` | 알림·web `labor` live 표면 GREEN(2026-07-17) — 잔여=독립 노무 검수 Ed25519 서명 |

### PLAN_33 EDD×Loop 합성 오버레이
| Phase | GREEN(센서·순수 도메인) | RED(awaiting_impl, 런타임 위임) |
|---|---|---|
| P0 평가계약 SSOT | `test/unit/domain/test_runtime_contracts.py::test_edd_loop_synthesis_contracts_match_plan_33` | — |
| P1 게이트 배치 | `test/security/test_gate_placement_runtime.py` (HITL R3/R4·maker≠checker). 배치 형상 검증 함수 `validate_gate_placement` 와 그 시험은 PLAN_70 Phase 2에서 제거 | — |
| P2 무진전/오실레이션 | — (판정 함수 `detect_no_progress` 와 그 시험, CAS 전이 시험은 PLAN_70 Phase 2에서 제거. 사유 값 `TerminationReason.NO_PROGRESS`·`STALLED` 만 남음) | — |
| P3 Automations/트리아지 | `test/unit/domain/test_automation.py` (validate_automation·decide_triage_route) + `test/security/test_triage_routing.py` (AutomationInbox 라우팅) | — |
| P4 환류 플라이휠 | — (`is_promotable` 판정과 always-green 센서는 PLAN_70 Phase 2에서 제거. `FeedbackFlywheelEntry` 필드는 `test/unit/domain/test_runtime_contracts.py` 가 확인) | — (승급 임계는 PLAN_11) |

도메인 서비스: `src/domain/services/automation.py` (순수 — ports+stdlib만). `gate_placement`, `progress`, `flywheel` 은 PLAN_70 Phase 2에서 제거했다.

> 합성 오버레이. 메커니즘은 PLAN_11(eval/promotion)·PLAN_27(정지 배선·HITL gateway)·PLAN_29(sink)·PLAN_07(AutomationInbox)에 위임. 상세: `docs/plans/PLAN_33_edd_loop_synthesis_overlay.md` + `docs/EDD_LoopEngineering_PLAN_SPEC_반영맵_20260624.md`.

### PLAN_34 Production 배포 토폴로지 (deployment overlay · 하류)

> 로컬 배포 기질 계약은 active GREEN. 실제 Cloud Run/Scheduler/Supabase/CI rollout은 운영값·시크릿 사인오프 후 진행한다. 결정 D34-1~8(PLAN_34 §0.3).

`backend-deploy.yml`은 `workflow_dispatch` 전용이다. promotion/active smoke 실패 시 배포 전 Cloud Run
traffic 비율·tag와 Scheduler mutable 설정·ENABLED/PAUSED 상태를 정확히 복원한다. 최초 candidate
배포 실패면 새 service를 삭제하고, 기존 service의 candidate 검증 실패면 배포 전 traffic 비율·tag를
복원하며, 최초 promotion 실패면 새 Scheduler job도 삭제한다. cleanup 실패는 exit 70이다.
LAB-01 activation은 독립 노무 전문가가 exact review target을 Ed25519로 서명하고 배포가 고정한
`LAB01_TRUSTED_REVIEWER_KEYS_JSON` keyring으로 검증될 때만 열린다.

| Phase | 파일 | 검증 |
|---|---|---|
| 1 | `test/unit/deploy/test_build_contract.py` | non-root · `uv.lock` frozen · 시크릿 비-bake |
| 2 | `test/unit/deploy/test_health.py` · `test/integration/test_graceful_drain.py` | liveness 의존성 미검사 · readiness 의존성 반영 · drain in-flight 유실 0 |
| 3 | `test/integration/test_tick_driver.py` | 동시 tick 중복 claim 0 · 부분진행 resume · 가시성 타임아웃 회수 (outbox 중복 dispatch 시험은 2026-10-07 PLAN_70 B7l 에서 삭제) |
| 4 | `test/security/test_deploy_surface.py` | 시크릿 런타임 주입(이미지 비노출) · service_role 경로 분리 · checkpoint RLS(D34-8) |
| 5 | (시험 파일은 2026-10-07 PLAN_70 B7l 에서 삭제) | 게이트 실패 시 배포 차단 · Discord notify-only · webhook 시크릿 env-only 를 재던 계약 함수와 함께 삭제했다. 실제 배포 게이트는 workflow 의 `needs.gate.result == success` 조건이 집행한다 |

**readiness 기여(PLAN_28 §4 deployment-readiness entries)**: `health_liveness_no_dependency` · `readiness_reflects_dependencies` · `graceful_drain_no_inflight_loss` · `tick_idempotent_claim` · `checkpoint_schema_rollback_compatible` · `secret_not_baked_in_image` · `service_role_path_isolated`. Blocking entry는 collected · non-`awaiting_impl` · non-skipped · passing일 때만 release claim 가능(PLAN_06 P6 정합).

### PLAN_54 배선 완성 (C1~C9 + x 횡단)

> **이 절이 답하는 질문**: *"화면과 백엔드가 둘 다 있는데 사이가 비어 있다"* 를 무엇이 잡는가.
> PLAN_54 는 그 공백을 63 Phase 로 메웠고, 그 과정에서 **하네스 센서 25종**이 새로 생겼다.
> 아래 표는 그 25종을 *무엇을 지키는가*로 묶은 것이다 — 설명은 각 파일 머리말의 첫 줄이다.

⚠️ **이 센서들의 공통 성격**: 전부 *"양쪽이 다 있는데 안 이어져 있다"* 를 잡는다. 그 상태는
**빨간 테스트가 아니라 정상으로 보이는 빈 화면**으로 나타나므로, 기능 테스트로는 잡히지 않는다.

**① 부르는 쪽이 없다 (생산자·호출자 부재)**

| 센서 | 지키는 사실 |
|---|---|
| `test/harness/test_agent_run_producer_wiring.py` | "자동 처리 중" 이 왜 항상 0 인지를 **코드가 말하게** 한다 |
| `test/harness/test_approval_queue_producer.py` | 승인 대기열에 **행을 만드는 것이 무엇인가** |
| `test/harness/test_case_action_callers.py` | 사고·문의 변경 경로 중 **무엇이 열렸고 무엇이 아직 닫혀 있는가** |
| `test/harness/test_inventory_write_callers.py` | 재고 쓰기 두 문에 **부르는 화면이 있는가** |
| `test/harness/test_campaign_inputs_have_suppliers.py` | 캠페인 판정의 입력에 **공급자가 있는가** |
| `test/harness/test_redacted_summary_read_path.py` | 정제 요약을 **읽는 경로**가 실제로 이어져 있는가 |
| `test/harness/test_reassign_target_source.py` | 재배정 대상 id 의 **출처** |

#### C6 Phase 6 — 확정 집행 루프의 가운데 칸 (배선 2026-08-24)

점주가 "확정 승인 요청" 을 누르면 도는 사슬은 셋인데 **가운데가 없었다**:

    ① 승인요청 → 불변 preparation + `graph_runs` 의 peo01 run          ✅
    ② `/tick` claim → **결정론 결정** → `approval_requests` 1행          ❌ → ✅
    ③ 점주 승인 → aggregate saga 가 shift 커밋 + 직원 알림              ✅

②를 만드는 `PostgresSchedulePreparedDecisionResolver` 는 실재했지만 **부르는 곳이
production 에 0건**이었다(PLAN_44 가 실행 층을 들어낼 때 소비자가 함께 사라졌고 PLAN_45 의
도너 그래프는 결정론 경로를 다시 붙이지 않았다). run 은 만들어지고 상태는 `queued` 로
정직하게 남는데 검토함이 비고, 그 0행은 *"승인할 것이 없다"* 와 구별되지 않았다.

🔒 **지시 매핑이 아니라 결정론으로 붙였다.** 확정 집행의 판단은 이미 preparation 에 얼려
`aggregate_payload_hash` 로 결속돼 있다 — 모델이 다시 판단하면 얼려 둔 것과 갈라지고, 그
어긋남은 점주가 누른 **뒤에** 드러난다. resolver 가 `product_preparation` authority 가 아닌
run 에 `None` 을 돌려주므로 **권위 경계는 넓어지지 않는다**(`EXECUTING_CAPABILITIES` 도 그대로 비어 있다).

| 지키는 사실 | 센서 |
|---|---|
| 결정론 갈래가 **지시 조회보다 먼저** 돈다 (peo01 은 매핑이 없어 뒤에 두면 그 자리에서 거부된다) | `test/unit/agents/test_tick_driver_composition.py` |
| 얼려 둔 결정 1개 = 승인 행 1개 · 정책이 막으면 대기열에 **안 올라간다** · 요약 없으면 거부 | `test/unit/agents/test_prepared_decision_seam.py` |
| **실 PG 에 F03 행이 실제로 생기는가** (묶음 해시 일치 · outbox 0) | `test/integration/test_product_workflow_gateway_pg.py` |
| 조립 지점이 **하나**인가 · 지시 매핑이 열리지 않았는가 | `test/harness/test_prepared_decision_consumer.py` |

🔴 **통합 테스트가 없었으면 배선은 조용히 실패했을 것이다.** 게이트웨이에 durable quota 를
주지 않아 R3 도구가 `durable quota enforcer unavailable` 로 **영구 거부**되고 있었다 —
단위 테스트는 게이트웨이를 대역으로 바꾸므로 이 자리를 보지 못하고, 밖에서는 그 거부가
*"검토함이 비어 있다"* 와 똑같이 보인다([[hard-fail-default-needs-a-supplier]]).
뮤테이션으로 그 자리를 되돌려 확인했다 — 통합 테스트 1건만 발화한다.

**② 들어가는 길이 없다 (도달 불가 화면)**

| 센서 | 지키는 사실 |
|---|---|
| `test/harness/test_deep_screens_are_reachable.py` | 깊은 화면에 **들어오는 길이 있는가** |
| `test/harness/test_list_detail_links_land.py` | 목록이 만드는 **상세 링크가 실제로 착지하는가** |
| `test/harness/test_case_exit_paths.py` | 상세에서 **나가는 길**이 그 일을 할 수 있는 화면인가 |
| `test/harness/test_grant_dossier_entrance.py` | 준비실에 **들어가는 문**이 생겼다 |
| `test/harness/test_operation_session_router_completeness.py` | 점검 세션 서비스의 능력이 **문 없이 남아 있지 않은가** |

**③ 어휘·숫자가 두 곳에 있다 (parity)**

| 센서 | 지키는 사실 |
|---|---|
| `test/harness/test_contract_enum_label_parity.py` | 계약 enum ↔ 화면 번역표 (**x3** — 다섯 묶음이 각자 넓히려던 것을 하나로) |
| `test/harness/test_campaign_vocabulary_parity.py` | F10 사유 코드를 **실제로 방출시켜** 번역표와 맞춘다 |
| `test/harness/test_campaign_send_window_web_parity.py` | 발송 허용 시간대가 **웹과 파이썬에서 같은 숫자인가** |
| `test/harness/test_goal_ref_parity.py` | `goal:<slug>` 어휘가 백엔드가 만드는 것과 같은가 |
| `test/harness/test_snapshot_schema_version_single_source.py` | 스냅샷 스키마 버전 숫자가 **한 곳에만** 있는가 |
| `test/harness/test_briefing_scope_single_source.py` | 브리핑 매장 수를 **한 곳에서만** 센다 |
| `test/harness/test_business_date_single_source.py` | 서울 영업일(`YYYY-MM-DD`)을 만드는 자리가 **하나**인가 — 통합 전 `web/` 에 **아홉 군데**가 있었고 그중 여섯이 *"오늘"* 을 네 가지 이름으로 각자 계산했다 |

**④ 화면이 봉투를 다 읽는가 / 옳게 읽는가**

| 센서 | 지키는 사실 |
|---|---|
| `test/harness/test_write_envelope_parity.py` | 화면이 **성공을 성공으로 읽는가** (**x1** — `{item}`·`{data}`·`bare` 세 봉투) |
| `test/harness/test_grant_screen_reads_the_envelope.py` | F06 화면이 **봉투에 실린 것을 다 읽는가** |
| `test/harness/test_approval_says_what_goes_out.py` | 검토함의 "내용" 칸이 **내용인가** |
| `test/harness/test_inventory_screen_composition.py` | 재고 화면이 **무엇을 한자리에 놓는가** |
| `test/harness/test_dossier_action_coverage.py` | 준비실 조치가 **부를 수 있는 것만** 그리는가 |

**⑤ 등재된 공백** — 아직 없는 것을 문장이 아니라 **단언**으로 적어 둔 자리

| 센서 | 지키는 사실 |
|---|---|
| `test/harness/test_operation_authoring_surface_gap.py` | 점검을 **만드는** 화면이 없다 |
| `test/harness/test_prepared_decision_consumer.py` | F03 확정 집행 루프가 **어디서 끊겨 있는지** |
| `test/harness/test_null_store_membership_exemptions.py` | `store_id IS NULL` 멤버십에 문을 열어 주는 자리들 |

> 🔒 ⑤는 **채우면 빨개진다.** 공백을 메우는 것이 옳은 방향이므로 막는 것이 아니라, 메울 때
> *같이 고쳐야 할 곳*을 실패 메시지가 지목하게 하는 장치다(`register-gaps-as-sensors`).

**⑥ 같은 "오늘" 을 두 시간대로 읽는다 (KST 경계)** — 이 레포가 **네 번** 앓은 자리

서버는 UTC 로 돌고 매장은 서울에 있다. KST = UTC+9 이므로 **KST 00:00~09:00 에는 UTC
날짜가 하루 뒤처진다.** 🔒 틀려도 예외가 나지 않는다 — 완벽히 정상인 날짜 문자열이
나오고, 화면에는 빈 목록이 뜨며, 빈 목록은 렌더에 **성공**한다. 하루 중 9시간만
틀리므로 낮에 확인하면 영원히 정상으로 보인다.

| 언제 | 무엇이 | 지금 무엇이 지키나 |
|---|---|---|
| 2026-08-21 | 시연 시드가 `NOW.date()`(UTC)로 심어 마진 화면이 `blocked` (**3곳**이었다) | `test/unit/test_demo_seed_business_date.py` |
| 2026-08-23 07:23 | 초대 수락 폼의 `_business_today` 가 `datetime.now(UTC).date()` (실측으로 발견) | `src/infrastructure/api/invitations.py` 주석 |
| 2026-08-23 | 🔴 **같은 파일의 만 나이 판정은 안 고쳐져 있었다** — 오늘 열아홉이 되는 사람이 그 9시간 동안 미성년으로 저장돼 법정대리인 동의를 요구받는다 | `test/integration/test_staff_invitations_pg.py` (`TestNineteenIsCountedOnTheKoreanCalendar`) |
| 2026-08-23 | 🔴 **에이전트 경로 3곳** — 마감 임박(D-3) 승격 · 자격 마감 · **일일 예산**의 "오늘" 이 전부 UTC. `SystemClock` 이 UTC 를 돌려준다 | `test/unit/agents/application/test_detect_changes.py` · `test/unit/agents/application/test_dispose_judgment.py` (`TestTodayIsTheKoreanDay`) |
| 2026-08-23 | 🔴 **POS 영업일 폴백** — 페이로드에 날짜가 없으면 웹훅 도착 시각의 UTC 날짜를 쓴다. 새벽 정산이 어제로 적히고 마진 화면만 조용히 빈다 | `test/unit/api/test_pos_business_date_is_korean.py` |
| 2026-08-23 | `web/` 에서 서울 날짜를 만드는 자리가 **아홉 군데**, 이름은 넷 | `test/harness/test_business_date_single_source.py` · `web/lib/business-date.test.ts` |
| 2026-08-23 | 🔴 **공고 마감일을 UTC 날짜로 판정** — 어제 마감된 지원사업이 열려 보이고 **준비실 게이트를 통과**했다 | `test/unit/api/test_grant_korean_business_day.py` · `test/integration/test_grant_match_api_pg.py`(KST 경계 3건) |

🔒 **그리고 그 여덟 건이 의미를 가지려면 먼저 고정돼야 하는 것이 있다** — *날짜를 묻는 것이 실제로 답을 가르는가*. `test/integration/test_margin_api_pg.py` 의 네 테스트가 전부 같은 날짜 하나로만 물어서, `business_date` 를 질의에서 통째로 빼도 **넷 다 초록**이었다(뮤테이션 실측). `test_the_business_date_actually_selects_the_day` 가 같은 API 를 오늘·내일로 두 번 불러 그 자리를 메운다 — **M1 Exit ③**.

그 자리를 12개 날짜 필터 전수로 넓혀 재 봤다. **여섯이 비어 있었다** — 마진 `date`, 근태 `month`, 근태예외 `date_from/to`, 그리고 "오늘의 현황" 세 축(업무 `due_at` · 근태 `work_date` · 점검 `captured_at`)이 **전부**. 여섯 다 *"필터를 통째로 빼도 관련 스위트가 전부 초록"* 이었다(뮤테이션 실측: 근태·예외는 **151건 전부 초록**, 일일현황 세 축은 **38건 전부 초록**). 씨앗이 한 창 안에만 있으면 *"그 창의 것"* 과 *"그 매장의 전부"* 가 같은 값이기 때문이다. 같은 뮤테이션에서 급여명세 `month` 와 점검세션 `from/to` 는 각각 1건이 잡히길래 *"그쪽은 이미 덮여 있다"* 고 적었는데, **급여명세 쪽은 오판이었다**(아래).

⚠️ **일곱 번째는 결함이 아니라 중복이다.** 캠페인 기회의 복구 조회(`ON CONFLICT DO NOTHING` 뒤)에 있는 `AND business_date=%s` 도 빼면 아무도 안 빨개지는데, 이유가 *비어서*가 아니다 — `business_date` 가 `projection_hash` 의 **입력에 이미 들어 있어** 해시 하나가 날짜를 이미 가른다. 발화시킬 수 없는 테스트를 지어내는 대신 그 사실을 여기에 적어 둔다.

| 지키는 사실 | 센서 |
|---|---|
| 마진 `date` 가 답을 가르는가 [**M1 Exit ③**] | `test/integration/test_margin_api_pg.py` |
| 근태 `month` · 예외 `date_from/to` 가 창 밖을 빼는가 (**양방향**) | `test/integration/test_employee_operations_api_pg.py` (`TestTheDateWindowActuallySelects`) |
| 급여명세 목록·마감 초안이 **그 달**만 담는가 (**양방향**) | `test/integration/test_employee_operations_api_pg.py` (`TestPayslipsShowOnlyTheMonthThatWasAsked`) |

🔴 **뮤테이션이 무엇을 바꾸는지도 검증 대상이다** (2026-08-24 정정). 위에서 급여명세
`month` 를 *"이미 덮여 있다"* 로 판정한 근거는 `month IS NOT NULL` 로 무력화했을 때 1건이
빨개진 것이었다. 그런데 그 형태는 psycopg 가 `str` 파라미터의 타입을 정하지 못해 **질의
자체가 거부**된다 — 빨간 것은 탐지가 아니라 **SQL 오류**였다. 비교를 남기는
`(month=%s OR TRUE)` 로 다시 재니 두 자리 다 **0건**이었고, 실제로 비어 있었다.

| 무력화 형태 | 파라미터 타입 | 결과 |
|---|---|---|
| `%s IS NOT NULL` | `str` | ❌ 질의 거부 — *모든* 테스트가 빨개져 "다들 잡는다" 로 읽힌다 |
| `%s IS NOT NULL` | `date` | ✅ psycopg 가 타입을 아므로 유효하다 |
| `(col=%s OR TRUE)` | 무엇이든 | ✅ 비교가 남아 타입이 유지된 채 절만 죽는다 |

🥇 **판별은 발화 개수의 모양으로 한다.** 좁은 절 하나를 죽였는데 그 파일이 통째로 빨개지면
그것은 탐지가 아니라 **도구 고장**이다([[reused-dev-server-bypasses-the-guard]] 와 같은 형태 —
비율이 원인을 가리킨다). 기대 모양은 *의도한 테스트 한둘만* 이다.

🔒 **창은 경계가 둘이다 — 한쪽만 덮이면 나머지는 조용하다** (2026-08-24). 같은 재측정에서
점검 세션 목록의 `from/to` 도 절반만 맞았다: **하한은 발화하고 상한은 0건**이었다. 씨앗이
07-14·07-15 뿐인데 창을 `07-15~07-15` 로 물었으니 **창 뒤에 제외할 것이 없었다.**

둘 중 하나를 만족해야 두 경계가 다 관측된다:

* **씨앗을 셋** 둔다 — 창 앞 · 창 안 · 창 뒤 (점검 세션 목록이 이 형태로 바뀌었다).
* **창을 양쪽으로 묻는다** — 6월을 물을 때 5월이 창 앞이고, 5월을 물을 때 6월이 창 뒤다
  (근태 `month` 와 급여명세 `month` 가 이 형태다. 양방향 단언이 경계 두 개를 함께 덮는다).

⚠️ **한 방향만 묻는 창 테스트는 절반짜리다.** 그런데 통과하므로 절반인 것이 보이지 않는다.
| "오늘의 현황" 세 축이 **각각** 그 날짜만 돌려주는가 (**양방향**) | `test/integration/test_employee_operations_api_pg.py` (`TestDailyStatusShowsOnlyThatDay`) |

⚠️ **마지막 것을 테스트가 못 봤던 이유**: 세 스위트 전부 시계를 주입하는데 주입값이
모두 *UTC 와 KST 날짜가 일치하는 15시간 구간*에 있었다. 기본 시계는 production 만
쓰고 테스트는 한 번도 쓰지 않는다 — **이음매만 무검증**인 형태다.

🔒 **이제 `src/` 에서 한국 시간대를 만드는 곳은 하나다** — `src/domain/services/korea_time.py`(`KST`·`kst_date`). 통합 직전에는 여섯 군데·네 이름(`KST`·`_SEOUL`·`_STORE_TIMEZONE`·`_KOREA_TIMEZONE`)이었고 타입도 `timezone(timedelta(hours=9))` 와 `ZoneInfo("Asia/Seoul")` 로 갈려 있었다. 소비자 10곳.

| 지키는 사실 | 센서 |
|---|---|
| 파이썬에서 만드는 자리가 **하나** · SQL 로 같은 판단을 하는 **다섯 곳**이 선언 목록과 정확히 일치 · 소비자 실재 | `test/harness/test_korea_timezone_single_source.py` |

🔴 **SQL 쪽 다섯 곳은 사람 열거로는 셋만 보였다.** 파서를 별칭에 강하게 고치자 `tool_quota`·`tenant_quota` 가 더 나왔다 — 둘 다 **일일 한도·사용량**을 세는 자리다. "오늘 몇 번 썼는가" 가 UTC 하루로 세어지면 한국의 새벽 9시간이 어제 몫에 얹힌다.

### ⑦ 다점포 분리 — 같은 테넌트의 두 매장

날짜 다음으로 물은 것은 **매장**이다. 질문의 모양이 같다: *매장을 묻는 것이 답을 가르는가.*

🔒 **RLS 는 대부분 테넌트만 자른다.** `pg_policies` 를 직접 조회한 결과다(문서가 아니라 DB):

| 테이블 | 정책 | store 인지 |
|---|---|---|
| `schedule_cycles` · `shifts` · `schedule_vacancies` | 1~2개 | **0개** |
| `sales` · `menu_costs` | 1~2개 | **0개** |
| `attendance_records` · `manual_checks` | 2개 | **0개** |
| `operation_sessions` | 5개 | 4개 |
| `staff_tasks` | 4개 | 2개 |

⚠️ 그리고 store 를 아는 정책조차 **tenant-wide 역할은 통과시킨다** — `f02_has_store_role` 안에
`app.current_actor_role() IN ('owner','hq_admin') OR membership.store_id = p_store_id` 가 있다.
즉 **점주 경로에서는 어느 테이블에서도 RLS 가 매장을 가르지 않는다.** 그런데 매장을 오가는
사람이 바로 점주다(`web/components/StoreSwitcher.tsx`).

🔴 **재는 방법에 함정이 있었다.** 매장 절을 `%s IS NOT NULL` 로 바꾸면 매장 id 가 파이썬
`str` 이라 psycopg 가 타입 없이 보내고 Postgres 가 *"could not determine data type"* 로 질의
자체를 **거절**한다. 그러면 그 파일의 테스트가 전부 빨개져 *"다들 잡고 있다"* 로 읽힌다 —
마진에서 실제로 한 번 그렇게 오독했다(25건 빨감 → 사실은 SQL 오류). `(store_id=%s OR TRUE)`
로 **비교를 남겨** 타입을 주고 무력화해야 답이 나온다. (날짜 조사에서 쓴 `IS NOT NULL` 은
파라미터가 `date` 객체라 타입이 붙어 유효했다 — 그래서 그쪽 결론은 그대로다.)

**한 자리씩 무력화한 실측**(`(store_id=%s OR TRUE)`):

| 모듈 | 매장 절 | 수리 전 | 수리 후 |
|---|---|---|---|
| `operation_sessions.py` | 17곳 | **17곳 전부 초록** | 7곳 발화 · 10곳은 **도달 불가**(아래) |
| `schedules.py` | 17곳 | **17곳 전부 초록** | **16곳 발화 · 잔여 0** · 1곳 중복(아래) |
| `finance.py` | 2곳 | 또래 표준 스위트만 잡음(2·3건) | + 마진 화면의 **직접** 증인 |

⚠️ **마진은 비어 있지 않았다.** 두 절 다 `test_margin_peer_baseline_pg.py` 가 잡고 있었다 —
그 파일이 같은 테넌트에 매장을 셋 심기 때문이다. 다만 그것은 **또래 표준**이라는 다른 기능의
테스트다. 이 화면의 성질을 이웃 기능이 대신 지키고 있었고, 그 기능이 옮겨가면 증인이 사라진다
([[refactor-blinds-the-sensor]]).

| 지키는 사실 | 센서 |
|---|---|
| 매장별 매출·**매장별 단가**가 섞이지 않는가 (**양방향**) | `test/integration/test_margin_api_pg.py` (`TestTwoStoresOfOneTenantStayApart`) |
| 점검 목록이 물은 매장만 보여주는가 (**양방향**) | `test/integration/test_operation_session_list_pg.py` (`TestTwoStoresOfOneTenantStayApart`) |
| 점검 **서식 이력**이 물은 매장 것뿐인가 · 재배정 대상이 **그 매장** 직원인가 (양성 대조 포함) | `test/integration/test_operation_session_list_pg.py` (`TestTemplatesAndAssignmentsStayInTheirStore`) |
| 초안 담당자가 **그 매장** 소속인가 (양성 대조 포함) | `test/integration/test_schedule_api_pg.py` (`test_another_stores_employee_cannot_be_put_on_this_stores_draft`) |
| 직원 화면 네 축(근무·주기상태·입력창·공석)이 물은 매장뿐인가 (**양방향**) | `test/integration/test_schedule_self_pg.py` (`TestTheSelfScreenStaysInTheAskedStore`) |
| 공석 후보 **심사 명단**이 그 매장 사람뿐인가 | `test/integration/test_schedule_api_pg.py` (`test_another_stores_employee_is_never_offered_this_stores_vacancy`) |
| 공석 화면 네 축(탐지범위·목록·미기록수·F03 케이스)이 물은 매장뿐인가 (**양방향**) | `test/integration/test_schedule_api_pg.py` (`test_the_vacancy_board_never_mixes_the_two_stores`) |
| **전보된 직원**(세션은 옛 매장, 소속은 새 매장)이 옛 화면을 못 여는가 | `test/integration/test_schedule_self_pg.py` (`test_a_transferred_employee_cannot_open_the_old_stores_screen`) |
| 후보 판정의 **근거**(근무가능을 읽을 주기 · 최근 부담)가 이 매장 사실뿐인가 | `test/integration/test_schedule_api_pg.py` (`test_the_candidate_verdict_is_never_built_from_the_other_stores_facts`) |
| 같은 주 **재요청**이 이 매장 주기를 돌려주는가 | `test/integration/test_schedule_api_pg.py` (`test_a_repeated_cycle_request_returns_this_stores_cycle`) |
| 근무표의 **주기와 확정 시프트**가 물은 매장 것뿐인가 (**양방향** · 점주·점장 둘 다) | `test/integration/test_schedule_api_pg.py` (`TestTwoStoresOfOneTenantStayApart`) |
| 남의 매장 세션을 id 로 집을 수 없는가 — **점주·점장 두 층 모두** | 같은 클래스 (`@pytest.mark.security`) |

🔒 **점검 세션 쪽은 닫혔다** (2026-08-24). 위의 *"가설이지 측정이 아니다"* 를 측정으로
바꿨다 — 17곳 중 **7곳이 발화**하고 나머지 10곳은 *비어 있는 것이 아니라* **생산자 때문에
도달 불가**다:

| 가리는 것 | 가려지는 절 |
|---|---|
| `operation_sessions` 의 `UNIQUE (tenant_id, session_id)` | 808 · 816 · 883 · 906 · 986 · 1006 · 1749 · 1252 |
| `template_id` 를 매장마다 **새 `uuid4()`** 로 만든다 (`create_template`) | 574 · 749 |

⚠️ **두 번째는 인덱스만 보고는 정확히 거꾸로 읽힌다.** UNIQUE 가
`(tenant, store, template_id, version)` 라 *"template_id 는 테넌트 안에서 유일하지 않다"* 로
읽고 두 매장에 서로 다른 항목까지 심어 다시 쟀는데 여전히 초록이었다 — 값을 만드는 코드가
매장마다 새 UUID 를 쓰기 때문이다. **인덱스는 무엇이 허용되는지를 말하고, 생산자가 무엇이
실제로 생기는지를 말한다**([[grep-shaped-conclusions]] 의 사촌: 정본을 봐도 *무엇을 묻는
정본인지*가 틀리면 결론이 틀린다).

### 근무표 — 17곳 전수 측정 (2026-08-24)

근무표에는 **매장을 아는 RLS 가 하나도 없다**(`schedule_cycles`·`shifts`·`schedule_vacancies`
정책은 전부 `tenant_id` 만 본다). 점검 세션은 `f02_has_store_role` 이 점장·직원 경로를 한 번
더 막아 주지만 여기는 그것도 없어, **질의의 `AND store_id=%s` 가 유일한 구분자**다.

17곳을 하나씩 `(store_id=%s OR TRUE)` 로 바꿔 관련 스위트(57건)를 돌린 결과다.

**발화 16곳 — 잔여 0** (2026-08-24 마감):

| 자리 | 무엇 | 센서 |
|---|---|---|
| L1521 · L1551 | 근무표 화면이 읽는 두 축(주기 · 확정 시프트) | `test_schedule_api_pg.py::TestTwoStoresOfOneTenantStayApart` |
| **L1433** | **초안 담당자의 매장 소속 — 인가 게이트** | `test_schedule_api_pg.py::…cannot_be_put_on_this_stores_draft` |
| L3029 · L3113 · L3148 · L3189 | 직원 화면 네 축(본인 근무 · 주기 상태 · 입력창 · 공석) | `test_schedule_self_pg.py::TestTheSelfScreenStaysInTheAskedStore` |
| **L1726** | **공석 후보 심사 명단** — 그 매장 직원 조회 | `test_schedule_api_pg.py::…never_offered_this_stores_vacancy` |
| L1942 · L2049 · L2066 · L925 | 공석 화면 네 축(탐지범위 · 목록 · 미기록 근태 수 · F03 케이스 참조) | `test_schedule_api_pg.py::…vacancy_board_never_mixes_the_two_stores` |
| **L942** | **직원 자기 매장 소속 확인** — 전보된 직원의 옛 화면 | `test_schedule_self_pg.py::…transferred_employee_cannot_open…` |
| L1711 · L1736 | 후보 판정의 근거(근무가능을 읽을 주기 · 최근 부담) | `test_schedule_api_pg.py::…verdict_is_never_built_from_the_other_stores_facts` |
| L1202 | 같은 주 재요청의 주차 재조회 | `test_schedule_api_pg.py::…repeated_cycle_request_returns_this_stores_cycle` |

**중복 1곳** — `L1997` 은 `attendance_record_id`(전역 uuid)로 키를 잡아 매장이 이미 정해진다.
뮤테이션이 초록인 것이 그 증거이고, 이제 *"잰 적 없음"* 이 아니라 **"재고 중복임을 확인함"** 이다.

### 마지막 셋은 *답이 갈리게 만드는 것* 이 일의 전부였다

`L1202`·`L1711`·`L1736` 은 테스트를 쓰는 것보다 **틀린 답이 나오게 만드는 것**이 어려웠다.
셋 다 "매장 절이 빠져도 결과가 같은" 씨앗에서는 영원히 초록이다.

| 자리 | 답을 가르려고 심은 것 |
|---|---|
| L1736 | 같은 사람의 지난 근무를 **두 매장에 하루씩** — 부담이 480 이면 이 매장만, 960 이면 섞인 것 |
| L1711 | 같은 사람의 근무가능을 A 주기엔 **가능**, A2 주기엔 **불가** — 어느 주기를 읽었는지가 자격으로 드러난다 |
| L1202 | `DB_STORE_A` 보다 **작은 id 의 매장**(`_STORE_A0`) — 재조회에 `ORDER BY` 가 없어 인덱스 store_id 순서가 답을 정한다 |

🔒 **동률 tiebreak 을 운에 맡기면 그 측정은 측정이 아니다.** `L1711` 은 주기 선택이
`ORDER BY week_start DESC, cycle.id` 인데 `week_start` 가 **월요일이어야 한다**(`isodow=1`)라
두 매장이 같은 주를 쓸 수밖에 없다 — 남는 갈림길이 `cycle.id` 뿐이라 두 주기의 id 를 손으로
골랐다. uuid4 에 맡겼으면 뮤테이션이 실행마다 다르게 발화했을 것이다.

⚠️ **`insufficient_break` 가 자격 단언을 매장과 무관하게 실패시킨다.** 8시간 근무에 휴게
0분을 주면 `labor_constraints=fail` 로 떨어져, 매장 절이 멀쩡해도 `eligible is False` 다.
근무 씨앗에는 휴게 60분을 준다(실측으로 한 번 여기 걸렸다).

🔒 **`candidate_order` 로는 이 자리를 잴 수 없다** (실측). 그 목록은 **자격을 통과한 사람만**
담고 자격의 첫 조건이 `availability_verified` 라, 근무가능을 낸 적 없는 직원은 아무도 거기
없다 — 이 설정에서 `candidate_order == []` 이었다. **빈 목록에 대고 *"남의 매장 사람이
없다"* 를 단언하면 항상 통과한다.** 판정은 후보 **스냅샷 아티팩트**로 한다 —
`rank_vacancy_candidates` 가 자격 불문 전원을 돌려주고 그것이 그대로 적히기 때문이다.
(양성 대조가 이 함정을 잡았다: `assert considered == {_STAFF_A, _STAFF_B}`.)

🔒 **공석 화면 넷은 순서가 곧 관측 조건이었다.** A 를 탐지한 **직후에** 읽으면 A2 의
케이스·공석이 아직 없어 케이스 참조 절(L925)이 답을 가르는지 잴 수 없다. 두 매장을 다
탐지한 **뒤에** 두 화면을 읽어야 넷이 동시에 관측된다.

⚠️ **왜 17곳이 통째로 무검증이었나** — 두 파일의 "다른 매장" 이 `DB_STORE_B` = **테넌트 B**
라 RLS 가 먼저 막는다. 교차테넌트 테스트는 매장 절이 전부 빠져도 초록이다. 같은 테넌트에
매장을 하나 더 두는 것이 이 결함군의 **유일한 증인**이다.

⚠️ **근무표 쪽은 성격이 다르다.** 점검 세션과 달리 `schedule_cycles`·`shifts`·`schedule_vacancies` 에는 매장을 아는 RLS 가 **하나도 없어서**(위 표) 남은 15곳은 점장·직원 경로까지 전부 질의의 절 하나에 걸려 있다. 덮은 2곳은 근무표 **화면이 읽는** 두 축(주기 L1521 · 확정 시프트 L1551)이고, 나머지는 초안·공석·가용성·근태 결속 경로다.

**웹 쪽 하네스 (vitest)** — `pnpm --dir web test:unit`

| 자산 | 지키는 사실 |
|---|---|
| `web/vitest.config.ts` 의 두 갈래 (**x4**) | `.test.ts`=node(어댑터) · `.test.tsx`=jsdom(화면). 이 분리 전에는 `.tsx` 가 include 에 없어 **컴포넌트 테스트가 0건 수집**됐다 |
| `web/components/*.test.tsx` | 화면 렌더·조작 단언. 쓰기 화면은 **실제 봉투 모양**으로 stub 한다 |
| `web/lib/bff-seam.test.ts` | 생산자(본문 빌더) ↔ 소비자(BFF 검사기)를 **한 단언 안에서** 만나게 한다 — 26쌍 + 드롭다운 값 전수 |
| `web/lib/write-action.test.ts`·`use-write-action.test.tsx` (**x1**) | 봉투 판정 · 주어 등록부 전체의 "영구 차단에 잠시 후 금지" · 훅 경계 |
| `web/lib/business-date.test.ts` | **서울 자정 경계** — UTC 15:00 앞뒤 1초. 🔒 `toISOString().slice(0,10)` 이 틀린 답을 준다는 것을 **함께 단언**해, 누군가 그것으로 되돌리면 빨개진다 |
| `test/web_reachability.py` | 컴포넌트는 `<Name` 렌더로, lib 은 import 로 도달을 센다 |

**live E2E (실 Postgres 관통)** — `pnpm run e2e:live` (CI 미실행, §E 참조)

`e2e/live/tests/` 에 등록 완주·마진·초대·이력·점검/업무지시·근무표/급여가 있다. 판정은 화면이
아니라 **컬럼**으로 한다(`scripts/e2e/live_e2e_probe.py`).

**매니저 접수 E2E (PLAN68 M1)** — `pnpm run e2e:manager` (CI 미실행). `e2e/manager/tests/` 의 `agent-conversation.spec.ts`(재방문·Enter 줄바꿈·320px)와 `agent-intake.spec.ts`(접수하지 않음 복원·맡기기). 모델은 고정 응답이므로 이 스위트의 초록은 배선의 증거이며 모델 품질의 증거가 아니다. 하네스가 기대는 값은 `test/unit/test_manager_e2e_harness_contract.py` 가 상시 고정한다.

> ⚠️ **이 절이 대신하지 못하는 것**: 위 센서는 전부 *배선*을 본다. 값의 정확성(LAB-01 계산),
> 레이아웃·대비, 실 외부 연동은 각각 readiness 게이트 · `e2e/tests/readable-surfaces.spec.ts` ·
> live 스위트의 몫이다.

## 4. 핵심 MUST (출시 게이트 — SPEC §18 / PLAN_06 P6)
- cross-tenant 데이터 접근 0건 · agent는 staging까지만(commit admin) · actor/tenant 권한상승 0
- 자동 제출/자격확정 0건(T3) · 근로/세무 계산 L4 영구 금지 · idempotency · HITL resume · PII 미유출

## 5. 백엔드 vs 웹 E2E 경계
- `test/` (pytest) = 커널 불변식 + capability 루프. **권한·격리·룰엔진 결정성은 여기서 강제**(SPEC §5.1).
- `e2e/` (Playwright) = 웹 UI 표면 센서(`e2e/SSOT.md`).
- Hermes Agent(내부 팀 운영, production 분리)는 두 하네스 대상 아님.

## PLAN_39 M6 MCP / remote sandbox

- `test/unit/mcp/test_secure_runtime.py`: 명시적 server/tool/capability allowlist, live schema·server/tool/protocol version pin, tenant-bound credential resolution, ToolPolicyGateway 선승인, raw output quarantine/ref-only와 structured projection 계약.
- `test/unit/mcp/test_integration.py`: outer gateway의 signed decision을 transport까지 보존하고 authorize 1회·remote effect 1회·result audit 1회를 강제하며 active event-loop sync bridge를 검증.
- MCP output은 raw quarantine과 별도로 pinned output schema 및 reviewed sanitizer를 통과한 `trusted_projection`만 inner-agent ToolMessage에 노출한다. 변조 영수증·native JSON type drift는 remote effect 전에 차단한다.
- `test/unit/sandbox/test_remote_sandbox.py`: per-run ephemeral workspace, network default-deny, host mount 0, digest-pinned image, CPU/memory/process/time/output 한도, timeout/create-response-loss teardown, artifact path traversal·inline output 차단, terminal exact replay 0-call, DB row-loss에도 mutation 전 remote durable ledger 조회, tenant/run/request/digest-bound torn-down recovery.
- `test/integration/test_mcp_sandbox_audit_pg.py`: `sandbox_executions` request authority collision 차단, app direct DML 철회, verified worker·tenant·request digest에 묶인 narrow lifecycle 함수, PG lease/CAS race 단일 소유자, lease takeover recovery, exact terminal replay와 app-role cross-tenant RLS.
- `test/integration/test_sandbox_outbox_dispatch_pg.py`: approved/resumed/completed outbox lease + frozen artifact exact match에서만 remote sandbox를 1회 호출하고 stale/변조/duplicate는 0회임을 검증.
- `test/security/test_mcp_sandbox_production_boundary.py`: API/runtime host shell·filesystem backend import 금지와 migration reference-only sensor.
- `test/unit/deploy/test_live_dependency_readiness.py`: production `/readyz`가 authenticated MCP discovery/read-only tool digest, sandbox health+no-side-effect execution·durable request-status recovery evidence, signed outbox relay evidence를 실제로 요구하고 unreachable/변조 응답 및 secret-bearing 예외를 fail-closed/redacted 처리하는지 검증. non-production은 외부 probe를 호출하지 않는다.

Focused gate:

```powershell
uv run pytest test/unit/mcp test/unit/sandbox test/unit/outbox/test_http_dispatcher.py test/unit/deploy/test_live_dependency_readiness.py test/security/test_mcp_sandbox_production_boundary.py
uv run pytest test/integration/test_mcp_sandbox_audit_pg.py
uv run ruff check src/infrastructure/mcp src/infrastructure/sandbox test/unit/mcp test/unit/sandbox
uv run mypy src/infrastructure/mcp src/infrastructure/sandbox
```

# PLAN_40 Agentic Manager 채택 테스트 (2026-07-14)

실행 소유권은 `PLAN_40_agentic_manager_adoption_record.md`와 owning PLAN/PLAN_41~43에 있다.
Draft 문서만으로 marker를 만들지 않으며, 채택된 첫 RED부터 일반 테스트로 수집한다.

- WP0 G0: `test/unit/phase2/test_operations.py`, `test/unit/phase2/test_growth.py`,
  `test/unit/peo02/`, `test/unit/mon/`, `test/unit/lab01/test_labor_payroll.py`.
- WP1 catalog: `test/unit/domain/test_capability_catalog.py`,
  `test/security/test_unknown_capability_fail_closed.py`, API/composition/artifact parity tests.
- WP2 proactive run: `test/integration/test_automation_to_graph_run_pg.py`,
  `test/security/test_automation_service_identity.py`.
- WP3 ManagerCase: unit → PG/RLS → API/RBAC → briefing projection → manager E2E 순서.
- PLAN_42 Customer Case는 common spine 뒤 활성화한다. PLAN_41 settlement와 PLAN_43 incident는 각
  blocking gate가 열린 뒤 first RED를 활성화한다.
- 외부 effect 테스트의 local callback/mock은 `HOSTED_VERIFIED` 증거가 아니다.
# PLAN66 로컬 후속 검증 (2026-09-11)

문서 개정/자료 반환/수기 CSV의 범위·전용 환경·실행 근거는
`docs/release/plan66/local-continuation-20260911.md`와
`docs/release/plan66/local-continuation-evidence-20260911.json`을 따른다.
새로운 원천 manifest와 반환 seal은 migrations 0136~0138이다.
실제 외부 색인·GCP·고객 자료·법정 서명은 이 로컬 시험의 통과에 포함하지 않는다.

> 2026-10-11: 아래 'PLAN68' 절들(2026-10-03~05)은 mgr01 단계 파이프라인(해석, 계획, 게시, 정산, 재확인, 원천 사건, 재판단)의 당시 검증 기록이다. PLAN_70 Phase 8이 그 단계의 코드와 시험을 삭제했으므로 취소선이 그어진 항목과 단계 이름은 현재 존재하지 않는다. native 경로의 시험은 'PLAN_70 Phase 8·PLAN_71 병렬 구현 이후의 시험 상태'를 따른다.

# PLAN68 지속 메시지 처리 저장 검증 (2026-10-03)

- `test/integration/test_manager_message_processing_pg.py`: 실제 app-role PG의 중복 claim,
  저장소 재조립 후 결과 commit, 만료 lease 재claim와 stale 결과 거절, 실패 재시도 상한,
  private content 결속, 결과·sequence·processing의 원자성, 현재 권한 철회 및 보존 만료.
- `test/unit/infrastructure/test_manager_message_processing_composition.py`: 기본 off,
  별도 maintenance 설정, app DSN fallback 금지, 좁은 maintenance role 조립.
- migration `0140_manager_message_retirement.sql`: NOLOGIN maintenance role은 DB가 확인한
  권한 철회/보존 만료의 receipt만 종료한다. app/PUBLIC 실행 권한·개인 원문 읽기 권한 없음.
  배포 시 worker login에 대한 명시적 role 부여가 필요하며 migration은 login·암호를 만들지 않는다.
- 모델·intent·Case 처리 소비자와 재시작 worker는 후속 K04 인수다. 저장 adapter 구성과
  국소 테스트 성공만으로 intake readiness·업무 완료·PLAN68 전체 gate를 올리지 않는다.

# PLAN68 scoped 사건 metadata 검증 (2026-10-03)

- ~~`test/integration/test_manager_events_pg.py`~~: current membership/service credential·epoch,
  origin actor와 actual caller 분리, source 원본 replay·내용 충돌·경합, app RLS/immutable,
  보존 만료·재전달 보존 연장 금지, 현재 매장 변경, 다매장 source identity.
- `test/unit/domain/test_manager_source_event_identity.py`: tenant/store/source/영업일/행/version/
  사건 종류의 stable key, 전달 반복 안정성과 입력 검증. 첫 K07 producer에서 factory 사용을 인수한다.
- ~~`test/unit/infrastructure/test_manager_event_composition.py`~~: 기본 off·explicit retention,
  구성 시 무접속과 intake off / processing on의 metadata 저장소 조립.
- migration0141은 raw payload가 없는 immutable 사건 metadata에 current actor/scope RLS를
  적용한다. Role 접근·current authority는 private conversation ACL과 별도이며 개인 원문 권한을 주지 않는다.
- 실제 source writer commit/전달·inbox 소비·Case 재개, 장기 감사 tombstone과 파기는 후속 인수다.
  국소 기록과 독립 review는 `docs/release/plan68/event-storage-implementation-20261003.md` 참조.

# PLAN68 책임 초안·중지 barrier 저장 검증 (2026-10-03)

- ~~`test/integration/test_manager_responsibilities_pg.py`~~: 실제 app-role PG의 현재 인가,
  책임 초안과 감사·command receipt의 원자 저장, 원본 snapshot replay, command/hash 충돌,
  concurrent create/stop CAS, stop_epoch·scope·policy 결속, 보존 만료와 연장 금지.
- raw app INSERT/UPDATE는 트랜잭션 종료 시 exact command/audit를 요구한다. matching triplet을
  직접 써도 current policy version/hash가 다르면 전체가 rollback된다. 기존 책임 초안의 중지에는
  새 정책이 필요하지 않으며 current authority는 항상 다시 검사한다.
- ~~`test/unit/infrastructure/test_manager_responsibility_composition.py`~~: 기본 off·명시 보존,
  연결을 열지 않는 구성, intake off / processing on 저장 조립. 실제 worker readiness는 별도다.
- migration0142의 상태 허용은 `PROPOSED`와 `STOP_REQUESTED`뿐이다. 문자열 acceptance/wakeup/
  control/completion ref를 넣어 ACTIVE나 완료를 주장할 수 없다. 이 제한은 K04/05/10/11의
  typed canonical owners·FK·retention 의미와 실제 caller를 연결한 후 별도 migration으로 확장한다.
- 현재 broad Responsibility 포트에 adapter 참조가 생긴 것은 전체 lifecycle 구현 증거가 아니다.
  실 mgr01/intent/source/wakeup 소비자, UI 및 SMB/PLUS 인수는 여전히 미완이다.
  Decision adapter의 후속 구현은 아래 내구 판단 저장·선택 기록을 따른다.

# PLAN68 판단 배포·정책·전체 관련 근거 검증 (2026-10-03)

- `ManagerNextAction`은 runtime artifact와 compiled authorization digest를 필수로 가진다.
  선택 guard는 현재 model/prompt/executable/toolset/authorization을 별도로 비교한다.
- `current_basis`는 canonical reader가 공급하는 전체 relevant set이다. 새 관련 source fact가
  추가됐으면 기존 근거가 아직 fresh여도 old decision을 거절하고 재판단해야 한다.
- ~~`test/unit/runtime/test_manager_decision_runtime.py`~~: 실제 manifest/registry 기반 binding,
  frozen policy pin/tenant/model, schema drift, forbidden action, unknown/rebound tool, immutable 결과.
- migration0142 current policy는 latest-effective 선택 후 expiry를 적용한다. 만료된 최신 버전 대신
  과거 버전을 부활시키지 않으며 raw app triplet도 동일하다. 기존 초안 stop은 계속 가능하다.
- 해당 체크포인트 이후 실제 Decision 저장/선택·normalized source metadata reader·producer-run
  provenance/head CAS를 구현했다. 최신 검증은 아래 기록을 따른다.

# PLAN68 내구 판단 저장·선택 (2026-10-03)

- ~~`test/integration/test_manager_decisions_pg.py`~~: 실제 graph_runs schema v4 생산자와 현재
  Case/Responsibility·정책 compiler·runtime artifact/executable registry·normalized source basis를
  사용한다. 새 관련 fact·취소된 Case·현재 권한 철회·만료·policy/runtime drift는 선택을 차단한다.
- migration0143 app는 판단/선택/head SELECT만 받는다. scoped NOLOGIN/NOBYPASSRLS writer의
  두 mutation 함수는 DB canonical full-body/transaction/principal/auth-context HMAC를 요구한다.
  app는 private key를 조회/생성하거나 writer 역할을 맡을 수 없다. 기본 키는 없다.
- source INSERT의 DB trigger와 selection은 같은 correlation fence를 취한다. 최신 source generation을
  먼저 읽고 expiry를 판정한다. expired latest가 older fact를 되살리거나 expired head가 dispatch로
  연결되지 않는다. key INSERT/UPDATE/DELETE와 proof verifier도 같은 tenant-key fence를 취한다.
- 증명은 repository 검증 provenance이며 승인/effect 권한이 아니다. 실제 gateway/outbox,
  private intent owner, mgr01/message/source/wakeup 소비자 및 전체 UI/SMB 인수는 계속 남는다.
- 최신 결과와 운영 제한은 `docs/release/plan68/decision-storage-implementation-20261003.md`와
  candidate/final XML을 따른다. K01/K02 및 전체 LOCAL/PILOT/EXPAND를 완료로 해석하지 않는다.

# PLAN68 private intent publication (2026-10-03)

- `ManagerIntentRepositoryPort.publish`: source message/live claim과 개인 owner/scope를 검증하고
  draft/revision + initial private Decision + assistant result + processing DONE을 동일 TX로 저장한다.
  payload/version/source/item/generation/policy/basis/기간 전체를 preview hash로 묶는다.
- migration0144: conversation/message/owner/revision composite FK와 private/full-scope RLS,
  immutable publication과 양방향 deferred integrity. raw publication marker만 commit할 수 없다.
- 최초 draft Decision은 실제 graph run의 private owner/subject/version/frozen preview hash와 결속한다.
  intent draft를 dispatch head로 선택하거나 다른 tenant-wide owner에게 private payload를 노출하지 않는다.
- ~~`test/integration/test_manager_intent_publication_pg.py`~~: restart/replay/concurrency/rollback/current
  revocation/private Decision/non-dispatch/multiitem/expiry 및 raw marker poison RED→GREEN을 검증한다.
- `validate_intent_review`는 검토 조건 guard다. 성공이 accepted command/Case/current-policy 검증은
  아니다. 이 게시 증분 뒤 accepted/confirm/Case handoff/API는 아래 2026-10-04에서 보강했으며 실 mgr01 worker/UI 인수는 남는다.
- 최신 결과와 전체 게이트 제한은 `docs/release/plan68/intent-publication-implementation-20261003.md`를
  따른다. publication 부품의 존재를 실제 message consumer/intake readiness로 올리지 않는다.


# PLAN68 인간 업무 확정·운영 snapshot·실 API (2026-10-04)

- `ManagerIntentAcceptancePort.confirm`은 current human authority·review/hash·canonical targets·최신
  source/policy/runtime을 확인해 operational accepted snapshot/command/item links·기존 Case·새 Decision
  selected head/audit를 한 TX로 저장한다. v2 goal/CompletionContract/observation/args가 preview에 포함된다.
- migration0145: private TTL 독립 운영 보존, accepting owner/current audited service 접근, 원 message/content
  provenance 식별자, deferred exact command↔link bijection과 accepted Case/source/goal/FK 결속.
  실제 파기·최종 tombstone lifecycle은 K15 인수이며 storage expiry와 동치가 아니다.
- ~~`test/integration/test_manager_intent_acceptance_pg.py`~~: actual work/replay, source/policy/current scope,
  concurrent keys, private TTL 뒤 accepted 복구, 다른 owner 비노출, raw link/orphan Case, partial outcome,
  progressed head의 original acceptance alias를 검증한다. 접수 provenance가 current head는 아니다.
- ~~`test/integration/test_manager_intents_api_pg.py`~~: mounted app→service→actual PG/RLS의 GET/batch/single
  confirm, body identity spoof 거절, no-store/private DTO, auth와 unconfigured503, idempotency를 검증한다.
- ~~`test/integration/test_manager_decisions_pg.py`~~: ordinary selected head advance와 old selection replay가
  head를 되돌리지 않음을 포함한다. selector는 initial INSERT / locked version+1 UPDATE CAS를 사용한다.
- `test/unit/policy/test_postgres_policy_provider.py`: 실제 multi-feature capability의 frozen workload
  feature·현재 정책 선택, 미지정/다른 feature 거절을 검증한다. catalog 첫 feature를 추정하지 않는다.
- 관련400/0skip과 최종 config-feature52/0skip, static/web/기존 panel E2E 및 전체 gate 실패의 정확한
  범위는 `docs/release/plan68/intent-confirm-implementation-20261004.md`와 candidate/XML을 따른다.
- 실제 mgr01 모델·message consumer·새 UI·ACTIVE 책임/wakeup/dispatch/effects/completion은 미완이다.
  builder와 API의 존재만으로 intake readiness 또는 K04/LOCAL/PILOT/EXPAND를 완료로 올리지 않는다.


# PLAN68 bounded manager intelligence / private model policy (2026-10-04)

- `ManagerIntelligencePort` returns interpretation/next-action candidates only. Stdlib domain DTOs
  enforce bounded source/target/basis/options/time and output shape; candidate is not work/effect authority.
- Actual `GatewayManagerIntelligence` uses LangChain create_agent + explicit ToolStrategy(handle_errors=False),
  per-turn frozen-input/expiry guard and ModelCallBudget max4. No manual LLM JSON parser, second durable loop,
  effect tool, independent checkpoint or success fallback. Current runtime source/profile is caller-owned.
- `manager_intake` ModelPurpose and manager-dc-v1/DCM009 keep old dc1/static-dc unchanged. Confidential
  redacted projection/contract/metrics_only only; restricted declared categories cannot lower their class.
- The private invocation disables SDK tracing and uses the yielded set_config_context Context to cut
  inherited callbacks/tags/metadata. callbacks=[] alone was shown insufficient by an actual handler probe.
- Model seam carries resolver lease_owner/run_version to the actual PostgreSQL budget ledger; valid claim
  reaches provider once and stale version reaches it zero more times.
- Functional: ~~test/unit/agents/test_manager_intelligence.py~~. Release security includes actor/input binding,
  PII-label and callback/trace tests plus test/security/test_manager_intelligence_privacy.py. Actual ledger
  seam: test/integration/test_model_budget_ledger.py. Role/source/registry/schema ownership remains canonical.
- Scope refreeze is measured by test_security_gate_scope::_contributors:171files/682AST test functions;
  parametrized pytest case counts differ. Evidence is manager-security-scope-refreeze.json.
- Final180/0skip, earlier agent853/0skip and PG19/0skip, static/OpenAPI and broad/full gate limitations are
  recorded in docs/release/plan68/manager-intelligence-implementation-20261004.md. These counts overlap.
- At this checkpoint actual mgr01 catalog/artifact/profile/readers/sensors/selector, canonical writer/message consumer and
  private source preparation/PII lifecycle/UI remain unassembled. No live-provider L2 acceptance or intake
  readiness/LOCAL/PILOT/EXPAND/whole-plan completion is implied by the bounded adapter tests.

### PLAN68 실제 업무 source/tool 증분 (2026-10-04)

- mgr01 is staged in the catalog; outer_graph and real run admission remain closed. F03/F05/F06 routes
  and four empty closed-schema read/domain tools are explicit. Source reads fence current actor/store,
  membership and feature entitlement; source gaps and stale evidence cannot be treated as no work.
- Finance reuses canonical margins and preserves freshness/watermarks without human observation writes.
  Schedule returns cycle/current draft and response aggregates without employee identity. Grants retain
  source health/catalog/dossier context and do not claim eligibility. These are observations, not Decision basis.
- The actual kernel supplier injects one app-factory source into registry and execution. Regression uses
  an absent environment DSN and proves four tool advertisements with the same executable source.
- Sources: test/integration/test_manager_work_sources_pg.py. Tool/DI/security boundaries:
  test/unit/runtime/test_manager_work_tools.py. Catalog: test/unit/domain/test_capability_catalog.py.
- Actual PG38/0skip and unit86/0skip, source Ruff/format/mypy and OpenAPI are scoped evidence in
  docs/release/plan68/manager-work-sources-implementation-20261004.md. Whole verify:full still stops at
  pre-existing lint182. Actual runtime profile/artifact/sensor/selector, producer/consumer, private source
  preparation, writer/worker and new UI remain incomplete; no LOCAL/PILOT/EXPAND readiness is implied.

### PLAN68 canonical message input / current source guard (2026-10-04)

- ManagerMessageInputSourcePort/root export/sentinel bind real private user source to processing owner/generation/lease,
  content hash/retention, current store alias options and exact immutable model input. Snapshot body is excluded from repr.
- Postgres loader reuses current app-role conversation/claim transactions. validate_interpretation reloads canonical
  source/membership/aliases and compares the whole prepared value. It is not workload planning source validation.
- Production intelligence builder requires a callable current source validator. The LangChain input middleware
  invokes it before each model turn; no long model transaction, handwritten provider parser or second durable loop.
- test/integration/test_manager_message_input_pg.py covers source/claim/membership/name/content/basis fences and
  two-store alias mapping. Controlled framework provider receives zero calls after pre-model revocation and only
  one call when membership is revoked during the first turn. This is real PG/framework L1, not live-model L2/runtime admission.
- Final PG34/unit89 passed0skip; broad harness774passed7failed2skip and fullverify old lint182 remain. Source
  Ruff/format622/mypy671/OpenAPI current and scoped CLEAR/APPROVE are recorded in
  docs/release/plan68/manager-message-input-implementation-20261004.md. Counts overlap; all handles terminal.
- Actual mgr01 runtime artifact/profile/sensor/selector, run producer/input digest publication, recoverable
  message consumer/canonical writer/private workload planning/PII lifecycle and new UI remain incomplete.
  K04/intake/LOCAL/PILOT/EXPAND/whole-goal readiness is not inferred from this component.

### PLAN68 runtime/business capability and compiled instructions (2026-10-04)

- ManagerNextAction.capability_ref remains the actual producer/runtime; mgr01 carries explicit
  business_capability_ref(peo01/mon02/mon03). Legacy non-manager payload/publication hashes omit the new null field.
- Forward0146 enforces runtime producer, business owner, subject feature, plan instruction/private DCM
  with the0144 private source/preview/policy/basis/audit checks preserved. Manager responsibility remains closed.
- runtime/manager_instructions.py is the shared deployment-owned registry. Model/Python/SQL check frozen
  instruction refs; actual create_agent prompt and kernel tool advertisement use the specific workload.
- ~~test/integration/test_manager_business_capability_pg.py~~ is synthetic lower-SQL structure proof; the public
  repository still rejects staged mgr01. It is not actual runtime/admission/readiness evidence.
- Final PG79/0skip, model/domain/ports/DI/tool148/0skip, donor/cleanarch+related161/0skip are overlapping
  evidence in docs/release/plan68/manager-business-instructions-implementation-20261004.md. Broad832/8fail/2skip
  had one own donor import issue fixed by moving registry to runtime;7deleted-doc failures and lint182 remain.
- Ruff/format624/mypy672/API current; scoped final CLEAR/APPROVE issues0. All handles terminal. Actual
  artifact/profile/run producer/sensor/selector/consumer/publication/private planning/general questions/UI
  and whole48/SMB/PLUS/Seamless LOCAL/PILOT/EXPAND acceptance remain incomplete.

### PLAN68 private interpretation producer/profile/checkpoint consumer (2026-10-04)

- Real mgr01 policy freeze distinguishes no-delegation, tool/A0-free private interpretation from explicit workload plans.
  Producer/restore and final tick guard verify frozen source input and stage/DCM/metrics/no-delegation authority.
- ManagerInterpretationRepositoryPort/root export/sentinel and forward0147 bind private classification to current
  source/claim/run provenance. Source validation and cache/save occur in one short app-role transaction; model outside it.
  Raw DB item targets/due/schema and cached items are both checked. Earlier saved run versions may be reused under
  a newer current claim with the same frozen input; future provenance is rejected.
- Actual typed consumer assembly restores input, revalidates cached classification, uses real LangChain ToolStrategy
  and GatewayManagerIntelligence only on miss, and persists a private stage checkpoint. Message stays PROCESSING;
  no draft/Decision/work/effect is created. Canonical factory still rejects staged mgr01; default caller is unconnected.
- ~~test/integration/test_manager_interpretation_checkpoint_pg.py~~ uses explicit synthetic producer rows and controlled
  provider L1, not artifact/admission/live-model L2 proof. Final related PG46/unit-boundary106 passed0skip. Root API current,
  Ruff/format629/mypy677 passed. Initial raw-target/cache HIGH was reproduced as2RED and fixed; final CLEAR/APPROVE0.
- Broad778passed7failed2skip predates final cache hardening; deleted-doc failures remain. Fullverify stopped at old
  lint182. All handles terminal. Sources/checks/limits: docs/release/plan68/manager-interpretation-implementation-20261004.md.
  Whole48/SMB/PLUS/Seamless, new UI/3D/voice, production intake and LOCAL/PILOT/EXPAND remain incomplete.

### PLAN68 actual private work evidence / bounded planning input (2026-10-04)

- Optional business_date is a calendar date distinct from due_at; legacy snapshot codec omits newNone and accepts
  missing date. Forward0148 preserves0147 guards and adds private versioned work evidence bound to live classification.
- ManagerWorkEvidencePort/root/sentinel and actual adapter read canonical workload owners. Reuse/plan inputs check
  full private source binding, actual projection/hash, stored row/latest version and expiry. Source change needs a new
  evidence version. Model as_of is evidence.observed_at; no numeric clipping or invented basis refs.
- Supported question/task may prepare observations; unsupported/responsibility/control needs other owners.
  No target/date/source is filled as today/0/healthy. Private source read after revocation commits nothing.
- Frozen R0read/R2compute and compiled workload toolset constrain model options. Pure mgr tools retain actual closed
  empty args schema. Foreign source arguments are rejected; source refs/watermarks remain in private snapshot/hash.
- Final related PG44/API13/unit-boundary111 passed0skip, Ruff/format631/mypy680/root API current, CLEAR/APPROVE0.
  Controlled planning context/framework/source L1 does not prove actual factory/admission/Decision readiness.
- Broad773passed7failed2skip and fullverify old lint182 remain. Broad diagnostic predates last narrow hardening;
  final scoped checks cover it. All handles terminal. Exact scope/sources: docs/release/plan68/manager-work-evidence-implementation-20261004.md.
  Default caller/artifact/plan run/draft/Decision/publication/settlement and whole48/SMB/PLUS/UI/3D/voice gates remain incomplete.

### PLAN68 completed interpretation handoff / task preview / plan producer (2026-10-04)

- for_planning is a separate current-private-source read for exact live producer or successful completed/closed-lease
  history. failed/policy_denied/cancelled are denied; get/save remain live-only and never reopen completed runs.
- Actual task preparer binds bounded work input/current compiled delegation/original private objective, stable
  UUID5/evidence observation time and provisional human-verified completion material. Question/no-store yieldsNone.
- Plan producer revalidates current source/evidence/input plus deterministic draft id/item/version/time/objective.
  Initial forged-preview HIGH was reproduced as5RED and repaired before factory. Actual factory remainsnotenabled;
  after-freeze policy guard compares preview ref/version/hash/compiledDigest beforeINSERT when admission is available.
- Final PG45/unit-boundary109 passed0skip; Ruff/format633/mypy682/root API current; final CLEAR/APPROVE0.
  Broad781passed7failed2skip predates forged-preview repair. Fullverify old lint182 remains. All handles terminal.
- Source/checks/limitations: docs/release/plan68/manager-plan-handoff-implementation-20261004.md.
  Material durability/exact rederive consumer/default caller/artifact/Decision/publication/settlement and full goals
  remainWATCH; component request capture/structural PG never substitutes for canonical runtime admission.

### PLAN68 restart plan source / private candidate consumer (2026-10-04)

- `resolve_reference` restores only successfully completed mgr01 provenance without an execution lease.
  Frozen budget remains required; ordinary executable resolution still rejects staged mgr01 admission.
  Postgres state decoding preserves the actual terminal reason.
- Actual plan source restores frozen child authority, completed parent, current private message/evidence,
  exact stable preview/input/hash/policy. Drift, revocation, stale lease/version and stop are denied.
- Typed plan consumer saves one immutable private candidate; a fresh instance after run reclaim reuses it
  without a second model call. Candidate storage is neither Decision/draft publication nor message settlement.
- Forward0149 validates exact candidate envelope, pure tool/risk/empty args, unique allowed basis/inputs,
  wait/recheck/null semantics and aware next time after actual evidence observation. Raw app malformed INSERT
  was reproduced RED before the fix;18 raw negatives and3 valid non-tool round trips are retained.
- Final synthetic PG39/unit115 passed0skip; Ruff/format639,mypy src634,root API current; scoped CLEAR/APPROVE0.
  Broad harness685passed7failed2skip (existing removed-doc citations/scan/PLAN66 source), fullverify old lint182
  remain failures. All handles terminal; no web UI/3D/voice changes or actual admission/default caller enabled.
- Source/checks/limitations: docs/release/plan68/manager-plan-consumer-implementation-20261004.md.

### PLAN68 saved plan -> initial private Decision/publication (2026-10-04)

- mgr01 manifest metadata is available for private planning pins, while run admission, readiness and active
  traffic routing stay closed. Actual model/prompt/executable/toolset/current policy are required for Decision.
- Separate for_publication contracts allow current live or successful completed/closed-lease plans;
  ordinary restore/get/save remain live-only. Saved candidate created_at binds stable initial Decision/audit.
- Actual publisher reuses existing draft/Decision/result/message-DONE transaction, rechecks all task items,
  private claim/run/cache/latest evidence/current source/current policy before inserts. No Case/outbox/dispatch.
- Canonical finance margins_from_cursor and manager source read_from_cursor permit current projection reread
  in the same publication transaction; existing finance API uses that calculation/access owner.
- PG58 and final source/finance PG40 passed0skip (overlap, not summed); unit91 passed0skip, finance unit6/4skip
  and its skipped DB security4 passed in PG40. Ruff/format638,mypy src635,root API current; CLEAR/APPROVE0.
- Fullverify old docs/tmp lint182 remains; broad harness evidence is separate. No new web/3D/voice acceptance.
  Actual human confirm's manager-work-evidence basis/review TTL, multi-item worker/answer/recovery/default caller,
  sensors/admission and all whole-plan gates remain pending.
- Source/checks/limitations: docs/release/plan68/manager-plan-publication-implementation-20261004.md.

### PLAN68 actual manager plan confirm / retained review lifetime (2026-10-04)

- Input source lifetime is explicit, bounded and capped by real content/conversation expiry plus message
  created_at+configured source freshness. Processing lease is still mandatory on every load/model/write.
  Forward0150 changes only classification retention maximum; current processing/run lease guards remain.
- Manager human confirm requires injected actual sources, complete current message/event/private work basis,
  exact evidence identity/version/hash/latest and same-cursor current projection/policy/runtime validation.
- Forward0151 and Python preserve successful completed/closed-lease/no-stop monotonic mgr01 review provenance;
  live mgr remains exact lease/version and non-manager keeps exact version. Metadata head does not open runs.
- Final synthetic PG81 passed0skip: real confirm/Case/head/replay, source/authority/provenance rejection and
  actual TTL12 private draft expiry while accepted receipt/selected head remain restorable. No illegal UPDATE
  or trigger bypass used to fake expiry; physical purge is separate K15 work.
- Unit123 and later composition12 passed0skip (overlap); Ruff/format639,mypy src635,root API current;
  independent CLEAR/APPROVE0. Whole fullverify old182lint and broad harness remain separate failures.
- Source/checks/limitations: docs/release/plan68/manager-plan-acceptance-implementation-20261004.md.
  Default worker/caller/heartbeat/recovery/mixed items/answers/sensors/admission, UI/3D/voice and whole gates pending.

### PLAN68 first message-worker pass / frozen interpretation run handoff (2026-10-04)

- Explicit renew keeps current live owner/generation/attempts and extends only lease_until (max300seconds).
  Forward0152 preserves every other processing field and never revives an expired claim.
- Frozen private request0153 stores original source window/hash/run ref without prompt/body/private URI.
  prepare -> existing canonical producer/factory -> current-source immutable link is intentionally split.
- Port-only ProcessManagerMessage is finite: terminal receipt or claim/renew/interpretation_requested;
  it never runs the model itself or publishes result/DONE. Builders opt-in, default caller/admission closed.
- Final synthetic PG38/unit63 passed0skip; Ruff/format642,mypy src638,root API current; CLEAR/APPROVE0.
  Controlled allocation/link gap is not actual mgr01 admission. Actual factory rejection has graph0/linkNULL.
- Raw app request hash/owner/generation/expiry rewrite and run relink denied; source drift denies allocation;
  lease stale owner/generation/authority/expiry denied. Current classic processing/producer regressions included.
- Source/checks/limitations: docs/release/plan68/manager-message-worker-first-pass-20261004.md.
  Plan continuation/answers/mixed item/actual default caller/active sensors/admission/full goals remain pending.

## PLAN68 메시지 continuation — 2026-10-04

> 2026-10-11: PLAN_70 Phase 8이 이 절의 단계 코드와 시험을 삭제했다. 취소선이 없는 이름도 현재는 존재하지 않을 수 있으며, 아래는 당시의 검증 기록이다.

`ManagerMessageRunHandoffPort.advance`는 현재 frozen request/link의 정상 completed interpretation을 actual reference/current source로 복원하고 supported TASK의 work evidence/preparer/canonical create_plan을 요청한다. `ManagerMessageContinuation`은 pending item을 명시하며 DONE을 표현하지 않는다. 포트 sentinel과 application caller를 함께 갱신했다.

검증: ~~`test/integration/test_manager_message_continuation_pg.py`~~(12), ~~`test_manager_work_evidence_pg.py`~~(23), 기존 handoff(9)의 synthetic PG44; 관련 unit/ports/composition/clean architecture65. 응답 손실 후 item key/evidence 재사용, 마지막 allocation 권한 철회, failed terminal/current source/link/dependency/staged factory 거절을 포함한다. stopped run은 실제 DB audit shape를 갖춰 종료 전에 요청하며 guard를 약화하지 않는다. 전체 gate의 기존 lint182와 harness의 기존 삭제 문서 실패는 별도다. 정본은 [checkpoint](docs/release/plan68/manager-message-continuation-20261004.md), [snapshot](docs/release/plan68/evidence/manager-message-continuation-candidate.json)이다.

## PLAN68 all-task 메시지 settlement — 2026-10-04

> 2026-10-11: PLAN_70 Phase 8이 이 절의 단계 코드와 시험을 삭제했다. 취소선이 없는 이름도 현재는 존재하지 않을 수 있으며, 아래는 당시의 검증 기록이다.

`ManagerMessageSettlementPort.settle`은 actual parent/link/current source와 모든 indexed child의 result를 검증해 durable terminal receipt를 반환한다. None은 아직 전체 result가 준비되지 않았다는 뜻이다. application caller는 tenant/message/generation과 terminal status를 검사한다. `ManagerIntentRepositoryPort.publish_text`는 정제 답변 content까지 기존 private publication transaction에 포함하며 orphan answer를 남기지 않는다. 포트 sentinel/DI/caller를 함께 갱신했다.

RED: text method 부재2·실 worker settlement 부재·다른 result reference owner를 받아들이는 construction 반례. 핵심 synthetic PG7와 기존 text/publication12 통과 뒤 관련 회귀를 합쳐 재실행한다. unit/ports/composition/clean architecture67 통과, 완료 후보의 검토 문구·20항목 2KB·receipt rebinding·reference owner mismatch를 포함한다. 정확한 최종 PG/static/harness 수치는 [checkpoint](docs/release/plan68/manager-message-settlement-20261004.md)와 [snapshot](docs/release/plan68/evidence/manager-message-settlement-candidate.json)을 따른다. mixed owners/default caller/admission/UI/3D/voice/전체 gate는 완료되지 않았다.

## PLAN68 K06 재개 약속 소비와 결정론 재확인 — 2026-10-05

> 2026-10-11: PLAN_70 Phase 8이 이 절의 단계 코드와 시험을 삭제했다. 취소선이 없는 이름도 현재는 존재하지 않을 수 있으며, 아래는 당시의 검증 기록이다.

/tick의 `_manager_wakeups` 단계(`ConsumeManagerWakeups`)가 due 약속을 claim(0147)하고, 접수자의 현재 권한을 사람 세션으로 다시 확인한 뒤 모델 없는 mgr01 'recheck' run을 만든다. 같은 tick의 run_tick이 `ManagerRecheckConsumer`로 그 run을 구동하며, 한 transaction에서 monitoring 유지와 다음 약속 supersede, needs_takeover, resolved 중 하나를 반영하고 0148 결과 행을 남긴다. `MANAGER_WAKEUPS_ENABLED`가 꺼져 있으면 두 부분 모두 조립하지 않는다.

검증(55468 / storeos_k05): ~~`test/integration/test_manager_recheck_tick_e2e_pg.py`~~(3, 세 결과와 모델 호출 0), ~~`test_manager_wakeup_recovery_pg.py`~~(5, claim 직후 중단, run 생성 직후 중단, 두 worker 경합, 시도 소진, 연결 전 인계), `test_manager_wakeup_claims_pg.py`(14, 조회 함수 범위와 회차 재시작 포함). 단위는 ~~`test_consume_manager_wakeups.py`~~, `test_manager_case_recheck.py`, ~~`test_manager_recheck_composition.py`~~, `test_wakeup_commitment.py`다. resolve 분기는 점주 확인 요구만 제거한 seam으로 확인했다. 현재 모든 접수 계약은 점주 확인을 요구하므로 실제 경로의 자동 완료는 아직 일어나지 않는다. worker heartbeat와 '처리 지연' 표시(Phase 5)는 `test_manager_worker_heartbeat_pg.py`(4), 대화 API 단위 시험 3건, 접수 화면 vitest 1건과 view vitest 1건으로 확인한다. 마지막 성공 tick만 지연 판정의 근거이며 설정 존재는 근거가 아니다. 계획과 차이는 [K06 계획서](docs/release/plan68/k06-implementation-plan-20261004.md) Notes 절에 있다.

## PLAN68 K07 원천 사건 inbox와 자료 보완 재확인 (2026-10-05)

> 2026-10-11: PLAN_70 Phase 8이 이 절의 단계 코드와 시험을 삭제했다. 취소선이 없는 이름도 현재는 존재하지 않을 수 있으며, 아래는 당시의 검증 기록이다.

점주가 메뉴 원가나 판매량을 저장하면 finance 저장 함수가 같은 트랜잭션에 영수증 1행을 남긴다(0150). /tick 의 `_manager_source_events` 단계(`ConsumeManagerSourceEvents`)는 영수증을 claim 하고 원천 행과 대조한 뒤, 같은 매장·영업일의 F05 접수 업무마다 `source.fact_changed` 사건을 서비스 주체로 기록한다(0151 대상 조회). 다음으로 monitoring 업무는 재확인을 앞당기고, agent 가 맡은 detected·assessing·planned 업무는 자료 대기 monitoring 으로 전환한다. K06 재확인은 회차마다 원천 조회 상태(read_unchanged, read_changed, read_failed, stale, no_baseline)와 digest 를 남긴다(0152). 단계는 `MANAGER_SOURCE_EVENTS_ENABLED` 와 K06 단계가 모두 있을 때만 조립된다.

검증(55468 / storeos_k05): `test/integration/test_margin_entry_manager_events_pg.py`(9, 실제 HTTP 저장, 판매 중복·409·422·403, 원자성, RLS, 트리거 lease 규칙), `test_manager_source_inbox_pg.py`(12, 자료 대기 전환, 앞당김, 중단 뒤 수렴, 두 worker, 역순·중복, 다른 영업일, 사람이 맡은 업무, 진행 중 회차 미룸, 격리, 서비스 주체 없음, 조회 함수 범위, 가드), ~~`test_manager_source_event_tick_e2e_pg.py`~~(3, 부분 상태에서 같은 Case ID 의 완결까지, 회차별 조회 상태, 단계 꺼짐), `test_manager_wakeup_claims_pg.py` 의 앞당긴 회차·간격 시험. 단위는 `test_source_event_receipt.py`, `test_manager_event_mapping.py`, `test_manager_source_read_state.py`, `test_manager_case_source_data.py`, ~~`test_consume_manager_source_events.py`~~, ~~`test_manager_recheck.py`~~ 다. 완결 판정은 K06 과 같은 seam(점주 확인 요구만 제거)으로 확인했다. 계획과 차이와 후속은 [K07 계획서](docs/release/plan68/k07-implementation-plan-20261005.md) Notes 절에 있다.

## PLAN68 K08-A 새 사실 재판단 (2026-10-05)

> 2026-10-11: PLAN_70 Phase 8이 이 절의 단계 코드와 시험을 삭제했다. 취소선이 없는 이름도 현재는 존재하지 않을 수 있으며, 아래는 당시의 검증 기록이다.

K06 재확인이 원천 변화(`read_changed`)를 확인하고 업무를 monitoring 으로 유지한 회차는 같은 transaction 에서 재판단 약속(`case_reassessment`, 0153)을 원장에 예약한다. /tick 의 재판단 단계는 그 약속을 claim 하고 접수자 대리 권한의 mgr01 `reassess` run 을 만든다. run 은 `create_agent` 와 `ToolStrategy` 로 F05 읽기·계산 도구를 실제로 호출해 다음 행동을 고르고, 결과를 `decision_version=n+1` 로 저장한 뒤 head CAS 로 선택한다. 결과 행(0154 `agent_manager_reassessment_results`)은 최종 후보 코드와 도구 호출 기록을 같은 transaction 에 남긴다. 판단 중 사실이 바뀌면 선택이 거절되고 재판단을 다시 예약하며, 같은 행동의 반복과 재판단 상한은 사람에게 넘긴다. 단계는 `MANAGER_REASSESSMENT_ENABLED`(기본 꺼짐)와 K06 단계가 모두 있을 때만 조립된다.

검증(55468 / storeos_k05): ~~`test/integration/test_manager_reassessment_tick_e2e_pg.py`~~(8, 판매량만 있을 때 자료 요청에서 원가 저장 뒤 계산으로 바뀌는 다음 행동과 결정·run·약속·원천 사건 추적, 판단 중 새 사실의 재예약, 재예약의 상한 포함, 재판단 상한, 카탈로그 밖 도구 기록, 모델 호출 예산 소진, run 생성 직후 worker 중단의 회수, 플래그 꺼짐), ~~`test_manager_reassessment_requests_pg.py`~~(9, 예약 수렴·대체·취소·격리). 단위는 ~~`test_reassess_manager_case.py`~~(use case 순서), ~~`test_manager_reassess_intelligence.py`~~(실제 도구 호출, 선택지 제한, 선택지 밖 레지스트리 도구, 기록 32건 상한, run 결합), ~~`test_manager_reassessment.py`~~, ~~`test_manager_reassessment_input.py`~~ 다. 모델은 시험용 scripted gateway 이며 실제 모델 호출은 없다. 계획과 차이와 남은 한계는 [K08-A 계획서](docs/release/plan68/k08a-implementation-plan-20261005.md) Notes 절에 있다.


## PLAN68 U05·Q03 Mac mini 로컬 중간 검증 (2026-10-05)

기준 HEAD는 `9d0e960864f2f0fc13b4aa2f5ee5e53618d9078d`이며 `codex/plan68-u05`의 미커밋 변경이다. [U05 기록](docs/release/plan68/u05-checkpoint-20261005-macmini.md), [Q03 시간 경계](docs/release/plan68/q03-clock-checkpoint-20261005-macmini.md), [Q03 계획](docs/release/plan68/q03-implementation-plan-20261005-macmini.md)을 따른다. 아래 검사는 M2 전체 gate나 PLAN68 전체 완료를 선언하지 않는다.

U05는 `test_manager_work_detail_pg.py`와 기존 승인/outbox·약속·aggregate 회귀를 함께 53 passed로 확인했다. tenant/store/run/approval 결속, 불명·부분 aggregate, 재개·배정·확인·수기 결과 기록 뒤 과거 stop epoch를 되살리지 않음을 포함한다. `agent-work-controls.spec.ts`는 실제 상세→중지 요청→소유 합성 run의 stop 소비→중지 확인과 목록 복귀, heartbeat 지연과 다른 탭 409 뒤 최신 액션을 본다. source/consumer 정상 여부를 알 수 없으면 다음 확인 시각을 약속하지 않는다.

Q03 ~~`test_manager_wakeup_hard_exit_pg.py`~~는 4개 절단 지점에서 실제 자식 PID를 `os._exit(137)`로 끝내고 다른 PID로 회복한다. 원래 run 재사용·generation·회차당 run/result/active 약속 1개와 replay 뒤 중복 없음·모델 호출 0을 확인한다. ~~`test_manager_wakeup_current_basis_pg.py`~~는 실제 1초 자료 TTL과 sleep 중 정책 철회에서 자료 오래됨/현재 권한 거절/상한 뒤 인계가 되며 fresh completion을 만들지 않음을 본다. 두 파일 6 passed, 50.00초다. pool deallocator의 PythonFinalizationError 종료 출력은 assertion 결과와 별도 관측이다.

준비 시각 ±1초와 미래 retry의 빠른 caller 시각으로 RED를 재현했다. PG private input과 claim은 잠금 뒤 DB 시각으로 판정하고 frozen 입력의 시각/만료/digest를 현재 원천과 대조한다. 입력·처리·handoff 52 passed다. 기존 일반 SQL 40001 실패 당시 정확한 false predicate는 미확정이며 이 통제된 재현과 구분한다. renew/complete/fail의 host 시각 경로가 남아 있어 processing 전체 clock drift 대응 완료가 아니다.

`agent-margin-reobserve.spec.ts`는 실제 finance UI/API의 원가·판매 commit과 독립 read-only DB oracle를 대조한다. 새로운 source receipt·새 run/read_changed/digest와 complete/partial coverage를 요구하며, 부분 판매409에서는 기존 판매4개를 보존하고 unresolved/unmet을 확인한다. 기존 사람 확인 조건은 유지하며 자동 업무 완료를 인수하지 않는다. 시연 모델과 실제 source/도구 자료는 별개다. K08-A reassessment flag는 이 브라우저 묶음에서 0이며 별도 PG 시험을 따른다.

E2E DSN은 정확한 `127.0.0.1`/`storeos_dev_plan68_e2e`와 query/fragment 부재를 요구한다. seed/fixture/tick 자식과 E2E API launcher는 상속된 libpq service/options를 제거하고 검증된 app/service/maintenance DSN을 쓴다. unsafe DSN과 prod는 child env 변경 전에 거절한다. 관련 Python 43 passed, TS8 passed다. 수정 뒤 static은 uv.lock 실제 검사·Ruff/format1895/mypy733 통과다.

앞선 manager E2E 전체는 11 passed/재시도0이다. child-env 수리 뒤 실행은 9 passed/2 failed였으며, 반복 사용한 전용 합성 DB의 quota100/100이 초기 intake를 차단함을 원장으로 확인했다. 그 DB는 `storeos_dev_plan68_e2e_diagnostic_20261005_0414`로 보존하고, 새 전용 DB에 같은154 migrations/상한100을 준비해 새 manager 전체11 passed/1.3분/재시도0을 확인했다. 가짜 libpq service 환경 주입도 유지했다. quota 상한이나 사용량 원장을 편의상 바꾸지 않는다.

full 진단은 이미 관측한 실패와 review 수리 항목 때문에 소유 pytest에 SIGINT를 보내 exit2, 2 failed/2423 passed/36 skipped로 끝냈다. 전체 gate 통과가 아니다. frozen2904 파일의 hash 변경은 0이었고, 실제 composition patch target/env template 실패는 수리 뒤 owning 센서가 통과했다. 새 전체 정적·센서·웹·빌드·보안 gate는 별도 결과로 기록한다. 실 모델 L2·실기 모바일·외부 채널·hosted rollout·고객 파일럿은 미검증이다.


05:14 UTC 후속 검증: 두 번째 full은 backend9failed9975passed40skipped로 종료(exit1)했으며 이후 단계는 실행되지 않았다. Bash3.2/label/정확 DB 센서/fixture import shadow 수리는 owning128 passed다. 별도 verify:web는2870passed6skipped/mobile61/mock7/type/OpenAPI current/lint0errors33warnings로 exit0이다. 추가로 해석 저장 adapter의 host authoring clock ±1초 RED2건을 재현했다. source/run 잠금 검증과 원래 replay 조회 뒤 DB 시각으로 최초 checkpoint를 저장하여 관련 PG5파일70passed1warning/exit0을 확인했다. SQL/초기 claim/source/run/digest/expiry를 완화하지 않았다. 최초 full사건의 정확한 SQL predicate는 로그 조회가 자동review에서 거절돼 미확정이다. 현재 static은 실제 lock/Ruff/format1896/mypy734 통과다. 변경된 runtime의 manager E2E와 새 full gate 결과는 별도로 기록한다.

2026-10-05 Mac mini 표준 환경 재검증: literal `pnpm run verify:full` exit1, 9990 passed/1 failed/40 skipped. 유일 실패는 governance return artifact source-drift PG 시험이다. root 소스2925 hash변경0이며 이후 web/build/security는 short-circuit되었다. 전체 게이트 통과가 아니다. durable log: `/Users/second_brain/Documents/Codex/2026-10-05/task-4/evidence/plan68-q03/full-standard-env-failed.txt`.


### 2026-10-05 Mac mini M2 동결 전체 게이트

실제 `pnpm run verify:full` session38879 exit0이다. Backend9991passed40skip, web2870passed6skip, security1184passed(backend 부분집합), format1896/mypy734, 모바일61/mock7, 타입/OpenAPI/Next build 통과다. 최신 manager browser11/retries0도 별도로 통과했다. 제품·시험 코드 변경0, 빌드 생성 next-env1이며 전체 로그 SHA 및 경고/PG 플래그/미완료 범위는 `docs/release/plan68/q03-full-gate-20261005-macmini.md`에 있다. 이 결과로 U05/Q03/M3/전체 PLAN68를 완료 처리하지 않는다.


## PLAN68 M3 Mac mini 신규 계약 접점 (2026-10-05)

`ManagerInstructionConflictPort`의 닫힌 human REASSIGN 메타데이터와 `ManagerIntentFamilyRepositoryPort`의 private 교정 후보·명시 head CAS를 공통 ports import와 runtime sentinel에 함께 등록한다. REASSIGN POST는 MANAGER_CASE_CONTROLS, GET은 MANAGER_CASES_READ를 요구한다. 신규 writer/0155~0157 SQL과 현재 ACL·동시성·HOLD·receipt 경계는 작성 중이며 실제 PG 인수 전 완료나 권한 부여를 선언하지 않는다. `src/domain/entities/write.py`의 기본 risk DTO와 conflict service actor DTO는 실제 정의 모듈에서 읽어 새 프로세스의 패키지 순환 import를 피한다. 기존 contract names 및 clean architecture 영향 단위는 통과했다.

U08 웹 본인 응답은 기존 capability `/me` API와 body 멱등키를 소비한다. 신규 웹 BFF·형식 parser·응답 화면·직원 요청 진입·근무표 링크가 scoped GREEN이며, 원요청 로그인 자동복귀·actual PG/browser·승인된 문의·확정근무표·receipt 완료는 별도 인수다. 현재 서버 관계와 유실 응답 exact replay를 보강하고 있지만 unit 결과만으로 실제 DB의 RLS/CAS를 통과했다고 주장하지 않는다.

2026-10-05 M3 shared contracts: closed instruction-conflict storage and private intent-family companion DI share actual publisher/acceptance/current-access owners. New routes remain default unavailable; no profile flag is enabled. K08-C composition RED14→related128 passed; shared literal verify:static with UV_NO_SYNC=1 (actual uv.lock check retained) resolved126, Ruff/format1916/mypy742 exit0 before subsequent K09/U08 repairs. OpenAPI regeneration/check and webTypeScript exit0. U06 reviewed UI bundle113 passed; owning lint0errors2 existing warnings. These are local slices; PG migrations0155-0157 and browser/dispatch acceptance remain unexecuted.


### 2026-10-05 Mac mini M3 첫 실제 PG

M3 전용 합성DB storeos_plan68_m3_20261005만 초기화하고 STOREOS_REQUIRE_PG=1을 적용했다. migration0155~0157/FK·재초기화·원장읽기권한·격리수리후 K08B31+K08C19+catalog3=53passed30.00s/exit0이다. 이후 full scheduleAPI/self·contact직접차단17·기존승인/outbox원자성 총97passed52.13s/exit0이다. 두 묶음과 catalog반복은 합산하지 않는다. source/로그SHA는 작업루트 evidence/plan68-m3-pg 결과에 있다. 이후 독립검토가 찾은 first-head/event경합과 U08상태/권한/잠금·Q03fairness/liveness 수리, actualproducer/dispatch/UI/전체M3는 미완료다.


### PLAN68 Mac mini — 2026-10-05T08:18:18.313497+00:00 Q03/K08 좁은 인수

기존 M2 full0와 별도 M3 결과를 구분한다. K08 first uncommitted head/direct event의 실제 Lock wait RED1을 확인하고 event Case 선잠금 수리 뒤 신규1+기존B31/C19=51passed28.97s/exit0이다. 첫 catalog 경로 오타 시도는 exit4/no tests ran이며 GREEN으로 세지 않는다. repeatable-read snapshot 반례는 source 검토 단계로 남아 실제 PG 인수를 이어간다.

Q03 liveness는 실제 app reader가 마지막 성공과 DB 관측 시각을 같은 SQL로 읽으며 heartbeat PG12passed1warning11.74s/exit0이다. Python3.14 pool deallocator 종료 메시지2는 별도 기록하며 실제 exit0을 바꾸지 않는다. lease/settlement 시계 및 Q03 전체 완료를 뜻하지 않는다.

Q03 attention metadata 공개 계약은 ports 재수출4·DueWakeup/claim_due pre-handover durable admission 문서·runtime sentinel7을 같은 묶음으로 갱신했다. 재수출 누락 RED7failed→runtime45+cleanarch7=52passed0.32s/exit0이다. 소유 unit2와 0158 metadata migration의 실제 PG 인수는 별도로 진행한다. 모든 결과는 evidence/plan68-m3-pg/q03-liveness-k08-race-progress.json에 정확한 로그 SHA와 함께 남겼다. 작업 완료 수 변경0이다.


2026-10-05T08:37:05.286432+00:00 후속 K08 raw Case UPDATE RR 반례를 실제1fail3pass로 재현하고 0155의 READ COMMITTED 요구를 Case/event 공통 head-read 경계로 옮겼다. 현재 owning57pass30.82s/exit0(K08B31/C19/race4/catalog3), app DML grant변경0이다. 앞선 event-only52 결과보다 최신이며 첫 Case head가 미커밋인 네 경합을 포함한다. Q03 attention actual owning29/related36도 exit0이지만 message lease/settlement 시계·full/browser·외부 운영·task completion은 이 범위가 아니다. 신규 attention PG file의 parent-only child DSN 수리는 fixture의 정확 connection config와 actual app role을 유지하고 os._exit137을 직접 확인한다. evidence/plan68-m3-pg/q03-attention-k08-common-isolation-result.json을 근거로 한다.


### 2026-10-05 Mac mini U08 Phase A 실제 상태별 접수 인수

전용 합성 `storeos_plan68_m3_20261005`, `STOREOS_REQUIRE_PG=1`에서 신규 `test_schedule_vacancy_admission_pg.py` 실제 44 passed, 1 warning, 31.05초, exit0이다. 현재 app non-bypass 역할, 10 lifecycle와 Case 없음의 GET/POST 일치, terminal 새 요청409/정확 receipt201, 현재 직원 권한 상실403/변경 command422, 기존 payload/hash와 Case/event/link 불변을 확인했다. 소스의 단위 묶음92 통과와 구분한다. 이 결과는 순차 snapshot admission 범위이며 Phase B 현재 권한 경합·첫 생성·acceptance/family 잠금 순환·브라우저·실제 승인/발송/U08 전체 완료는 미검증이다. 로그/hash는 task-4/evidence/plan68-m3-pg/u08-admission-and-message-phase1-first-result.json이다.

Q03 message Phase1 첫 actual PG는 2 failed/37 passed/34.08초/exit1이다. 신규 archive 시험의 version 증가 누락과 신규 barrier 연결 준비 오류를 수리 중이다. 제품 소스는 동결했고 이 실패를 DB 통과 증거로 사용하지 않는다.


### 2026-10-05 Mac mini Q03 message Phase 1 좁은 DB 시계 인수

신규 두 시험의 준비 부분만 수리한 뒤 실제 message processing39 passed/31.11초/exit0, source/input/handoff 영향3파일48 passed/24.84초/exit0이다. 전용 합성 M3 DB와 STOREOS_REQUIRE_PG=1을 사용했다. owning unit98와 canonical port/architecture53, Ruff/format/mypy0, 좁은 독립 source blocker0을 별도로 확인했다. post-lock DB 시각에 observed generation claim_or_renew, legacy live same-owner direct claim 거절, renew/fail 현재 lease, 원래 absolute retry, worker DB retention/archived history 및 실제 conversation lock wait 만료를 검증했다. 최초2failed37passed 기록은 보존하며 SQL guard/기대 완화 없이 archive version 전환과 default tuple PID/error propagation만 수리했다. 이 검증 snapshot의 source3와 final PG hash는 task-4/evidence/plan68-m3-pg/q03-message-phase1-passed-result.json이다. Phase2 private publication/final complete와 Phase3 evidence/planning/current policy 시계는 미완료이며 M3 full/browser·task/M2 gate를 올리지 않는다.


### 2026-10-05 Mac mini U08 A2 실제 원천 상태와 R1 권한 대기 반례

A2는 같은 옛 멱등키의 원래 receipt를 보존하면서, 이미 withdrawn인 원천에 새 key 철회를 409로 거절한다. 실제 admission46+기존 schedule API32=78 passed/1 warning/53.21초/exit0이다. 별도 R1 시험은 실제 app Case 잠금 대기 중 독립 admin commit으로 권한을 철회·이동·고용 종료한 뒤 6 failed/2 passed/1 warning/9.42초/exit1이다. 여섯 거절 경로가 실제201을 반환하며 권한 유지 두 대조는 통과했다. 신규 R1 파일만 포맷했고 제품 소스 수리는 아직 없다. A2 통과를 현재 권한 경합 해결로 사용하지 않는다. source/hash/로그는 task-4/evidence/plan68-m3-pg/u08-a2-green-and-r1-red-result.json이다. 넓은 Case-first 잠금 변경안은 기존 F02 Store→Case 및 Store/intent 참가자와의 cycle 검토 때문에 승인 전이며 전체 U08/M3/task 완료는 선언하지 않는다.


### 2026-10-05 Mac mini Q03 message Phase2 신규 실제 DB 인수

동결된 소유 source4와 신규 unit153/scoped static0 뒤, 실제 신규 publication clock PG11 passed/21.13초/exit0이다. 원 typed result/content 시간과 hash, before_publish 뒤 DB 최초 준비, 원 PROCESSING claim으로 final complete/family link 뒤 lease·retention 검사, 실제 graph run 잠금 대기 중 lease/source 만료 거절과 새 private 기록 전체 rollback을 확인했다. 첫 actual2failed9passed/16.03초는 신규 wait_until에 Connection.fetchone을 호출한 준비 오류였으며 새 helper1만 수리했다. 제품4·unit·기존PG·SQL·기대·TTL은 그대로다. 관련 기존7파일 회귀와 Phase3는 별도 진행 중이며 전체 메시지 clock/M3/full/browser/task 완료를 뜻하지 않는다. 정확 snapshot/로그는 task-4/evidence/plan68-m3-pg/q03-message-phase2-new-pg-passed-result.json이다.


Phase2 기존 영향7파일 후속은 실제151 passed/132.05초/exit0이다. 신규11과 관련151의 범위는 별도이며 다른 묶음과 겹친 시험을 전체 숫자에 더하지 않는다. 독립 source blocker0을 확인했고 두 실행 중 Phase3 source5는 이전 baseline으로 동결했다. source4·unit·수리한 신규PG SHA는 두 결과 뒤 동일하다. Phase3 시계·전체gate/browser/외부 인수는 남았다. task-4/evidence/plan68-m3-pg/q03-message-phase2-new-pg-passed-result.json의 정확 snapshot을 따른다.


### 2026-10-05 Mac mini U08 R1 현재 권한 대기 좁은 수리 인수

철회·이의 제기의 production projector 반환 뒤 같은 cur/Tx에서 기존 _self_access를 한 번씩 재호출하는 +2/-0 수리다. READ COMMITTED 최종 statement snapshot 전에 확정된 membership 철회·매장 이동·고용 종료를403으로 거절하고 staged artifact/Case/event/link 및 실행효과를 rollback한다. 신규16+기존 admission/API/self4파일 실제124 passed/1 warning/86.06초/exit0, scoped unit96 passed/1 warning/2.01초/exit0, Ruff/format/mypy0이다. 실제 source2 외 다른73정의/helper/replay bytes/AST 불변을 독립 확인했다. 제품 수리 전 expanded12failed4passed와 unit2failed78passed RED를 보존했다. 마지막check 이후 revocation TOCTOU, source-writer·최초생성·terminal·넓은 잠금순서/B0 인수는 남아 있으며 전체U08/full/browser/task 완료는 아니다. snapshot·로그SHA는 task-4/evidence/plan68-m3-pg/u08-a2-r1-narrow-passed-result.json이다.


### 2026-10-05 Mac mini Q03 Phase3 정책·evidence DB 시각 좁은 인수

신규 ~~`test/integration/test_manager_policy_clock_pg.py`~~의 실제 app non-bypass PG 18 passed / 1 warning / 30.09초 / exit 0이다. mgr01 current review와 신규 live factory의 정책 시각, tenant SHARE 뒤 DB observation, effective/expiry 경계, 기존 frozen run replay, 신규 evidence DB stamp와 immutable replay, 원 evidence 시각을 유지한 계획 준비, 실제 마지막 run SHARE 대기 뒤 TTL/lease 거절과 rollback을 확인했다. 소유 canonical unit 93 passed 및 Ruff/format/mypy exit 0과 구분한다.

첫 actual 2 failed / 16 passed / 30.22초 / exit 1은 신규 시험의 예외 기대가 기존 계약과 달랐던 두 경우다. 자연 TTL 뒤 private interpretation SELECT RLS가 행을 숨겨 기존 ManagerContractConflict로 거절하는 new/prior 기대만 정확한 타입·메시지로 수리했다. 제품 source5와 unit2는 그대로다. new/prior 및 preview의 자연 TTL 경로는 최종 helper에 도달하기 전 거절하므로 helper 자체의 실제 PG coverage로 세지 않는다. input의 실제 lease 재검증과 별도 post-validator unit RED2→GREEN2를 구분한다. 작성 중 잘못 놓인 미실행 expectation hunk는 독립 검토가 발견해 제거했고 최종 두 hunk 외 원파일 bytes를 보존했다.

공유 adapter 회귀와 새 full/browser는 남았다. 기존 factory/preparer의 delegation writer fence, 넓은 잠금순서·최종 check 이후 TOCTOU 및 외부 인수는 이 clock 수리로 해소되지 않는다. source7·최종 PG hash와 첫 실패/통과 로그는 task-4/evidence/plan68-m3-pg/q03-message-phase3-new-pg-passed-result.json에 있다. Q03/M2/task 완료 상태는 올리지 않는다.


Phase3 공유 adapter 후속 12파일은 실제 173 passed / 1 warning / 153.74초 / exit 0이다. private policy·work evidence·계획 준비/복원/발행/수락·family·settlement·legacy decisions·live factory·automation·delegation policy를 현재 clock snapshot으로 확인했다. 과거 Phase2 151 및 신규 18과 겹친 범위를 고유 통과 수로 합산하지 않는다. basic producer/handoff/tick, current full/browser와 gate 판단은 별도 남았다. task-4/evidence/plan68-m3-pg/q03-message-phase3-new-pg-passed-result.json에 정확 12파일과 로그 SHA를 추가했다.


Phase3 basic producer/handoff/default tick 실제 3파일은 21 passed / 1 warning / 25.58초 / exit 0이다. controlled gateway를 통한 실제 해석·업무 준비·plan publication·API confirmation, source revocation 및 worker hard exit/recovery를 확인했다. 실모델 품질 인수가 아니다. Python3.14 pool deallocator의 종료 메시지 2개는 로그에 보존하고 실제 shell exit 0과 구분한다. 소유 source5/unit2/PG bytes는 두 후속 실행 뒤에도 동일하며 새 current full/browser와 gate 판단은 남았다. task-4/evidence/plan68-m3-pg/q03-message-phase3-new-pg-passed-result.json에 정확 3파일과 로그 SHA를 추가했다.


### 2026-10-05 Mac mini U08 R2 source 대기 좁은 수리 인수

기존 projector와 R1 final self access 뒤 same-cur history를 다시 읽고 자기 staged withdrawal ID 하나만 제외해 current available 상태·처음 읽은 응답 ID·server canonical hash와 stored hash를 대조한다. 신규 helper 1개와 withdrawal 두 hunk +44/-0이며 다른 95개 함수·기존 SQL/locks/replay/response producer/global fold/objection/R1을 보존했다. 실제 신규 source race 6개 포함 5파일 130 passed / 1 warning / 91.88초 / exit 0이다. owning unit 82 및 관련 16은 각각 exit 0, Ruff/format/mypy도 exit 0이다. 기존 124와 합산하지 않는다. 최초 실제 4 failed / 2 passed 및 unit 2 failed / 80 passed RED를 보존하며, root 명령 경로 오류 exit 4 / no tests ran은 통과·제품 실패로 세지 않는다.

READ COMMITTED 최종 조회 전에 확정된 다른 철회와 새 available 응답을 409로 거절하고 staged source/Case/event/link를 rollback한다. 기존 same-key receipt와 fresh 응답의 새 command는 그대로다. 마지막 SELECT 이후 commit 전 source/authority TOCTOU, 최초 생성·terminal·넓은 잠금순서/B0·browser·전체 U08/M3/task 인수는 남았다. 정확 source/unit/PG SHA 및 로그는 task-4/evidence/plan68-m3-pg/u08-r2-current-source-passed-result.json에 있다.


### 2026-10-05 Mac mini 통합 소스와 K09·U08 후속 검증

현재 기준은 primary `codex/plan68-u05`, HEAD `07a0e5b7291823859ac130e94921eb1dfe6a3c85`와 통합 변경이다. 이전 M2 동결의 통과 기록을 현재 통합 결과로 바꾸지 않는다. 통합 `pnpm run verify:full` session 83857은 실제 exit 1이다. Backend 10,801 passed / 40 skipped는 exit 0이며 필수 47 base node의 68 expanded parameter가 실제 setup·call·teardown 모두 pass, skip 0이다. Web는 2,998 passed / 1 failed / 6 skipped이며 이후 mock·모바일·OpenAPI·build·추가 security 단계는 실행되지 않았다. 당시 3,005파일의 실행 전후 제품·시험 변경과 누락은 0이다. 정확 결과는 작업 루트의 [통합 실패 결과](/Users/second_brain/Documents/Codex/2026-10-05/task-4/evidence/plan68-integrated-current-full-running-result.json)과 `q03-current-backend-required-nodes-actual.json`에 있다.

유일한 웹 실패는 만료가 10:00 UTC인 contact fixture에 실제 13:11 UTC를 적용해 승인 버튼이 올바르게 닫힌 경우다. 테스트 한 건에 유효한 07:30 UTC 시각을 고정한 첫 수리는 21 passed / 1 failed / exit 1이었다. 설치된 Testing Library의 비동기 wrapper가 fake timer의 0ms drain을 기다리는 동작을 확인하고, 해당 callback의 조회·polling 3줄만 act 완료 뒤 동기 조회·직접 단언으로 바꿨다. 기존 38 matcher와 다른 10 callback, fixture·제품 만료 판정, 5초 grace advance와 20초 test timeout은 보존했다. V2의 실제 owning 2파일은 22 passed / 6.01초 / exit 0이다. 원 실패와 첫 수리 기록은 보존하며 이를 새 전체 통과로 대신하지 않는다.

K09 임시 default deny는 concrete aggregate authorizer 한 메서드에서 같은 tenant의 정확 step·outbox·approval binding과 저장된 contact marker를 읽어 실제 handler/start CAS 전에 거절한다. 새 producer나 연락 실행 허용을 추가하지 않았다. 의미 있는 unit RED 23 failed / 6 passed 뒤 격리 GREEN은 새 29와 기존 2파일의 107 passed / exit 0이다. Primary의 실제 PG 3파일은 41 passed / 18.77초 / exit 0, failure·error·skip 0이며 새 18개를 포함한다. `STOREOS_REQUIRE_PG=1`과 전용 합성 M3 DB의 실제 app non-superuser·non-bypass 역할을 사용했다. SQL marker projection·정확 ID JOIN·동일 transaction rollback·영구 worker 거절·기존 legacy positive·terminal receipt·cancel/expiry 우선순위를 확인했다. source hash와 정확 결과는 작업 루트의 [K09 실제 PG 결과](/Users/second_brain/Documents/Codex/2026-10-05/task-4/evidence/plan68-k09-current-pg-result.json)에 있다. 실제 contact producer·source phase freshness·공통 잠금·실행 활성화는 남았다.

U08 직원 화면은 서버가 `submit_objection`을 광고할 때 본인 근무 요청의 명시적 검토 요청을 기록한다. 개인 사유나 직원 선택 입력을 추가하지 않고 기존 objection API·고정 사유·멱등키·immutable receipt를 사용한다. 검토 요청의 none/pending/reviewed 상태와 요청 기록이 근무표 변경이나 검토 처리 완료를 뜻하지 않음을 표시한다. Owning unit은 19 passed, primary type와 scoped lint는 exit 0이다. 별도 실제 browser 1개는 8.5초 / exit 0 / worker 1 / retries 0이며 UI POST 1회의 실제 201, pending 재조회·재방문, own artifact 1개 및 Case planned→needs_takeover의 version/event +1을 확인했다. 별도 같은 세션 API client의 정확 원 command/key replay는 원 receipt를 반환하고 oracle 전체가 같다. 이 replay를 UI 유실 복구로 합치지 않는다. 해당 명령의 기존 scoped effects와 영향 shift facts delta는 0이며 모든 DB/runtime facts의 불변을 뜻하지 않는다. 실행 증거는 작업 루트의 [U08 실제 브라우저 결과](/Users/second_brain/Documents/Codex/2026-10-05/task-4/evidence/plan68-u08-browser-actual-result.json)과 [U08 원장 비교](/Users/second_brain/Documents/Codex/2026-10-05/task-4/u08-objection-ui-browser-draft/artifacts/u08-objection.json)이다.

이 후속은 전체 PLAN68·U05·U08·K09·Q03 또는 M2 gate 완료가 아니다. 현재 전체 gate 재검증과 독립 판단은 별도로 남는다. 로그인 복귀·점주 검토·공통 권한 잠금·실제 모델·실기기·hosted·외부 채널·운영 rollout의 보류를 유지한다. 실제 env와 다른 프로젝트는 변경하지 않았다.


### 2026-10-05 Mac mini 통합 full80891 실제 통과와 bounded M2 인수

Literal `pnpm run verify:full`은 실제 exit 0이다. 14:37:45→15:27:01 UTC, 49분 16초이며 frozen 3,007파일 digest ada34bf4e8533f7182256b44ba8e43ad21e62f41f43e772607c30b7729451bd5에 결속한다. Backend 10,848 passed / 40 skipped / 10 warnings, web 3,012 passed / 6 skipped, security 1,249 passed / 9,639 deselected / 10 warnings / skip 0이다. Lock·Ruff·format·mypy, web/mobile/e2e types, lint 0 errors / 32 warnings, mock 7개, mobile 61개, OpenAPI current, Next build가 완료됐다. Suite 수는 합산하지 않는다.

동일 outer backend에서 required 47 base / 68 expanded node의 setup/call/teardown 모두 실제 passed이며 skip·누락·실패 0이다. Strict binding은 metadata_valid와 required_binding_complete true이고 gate_decision은 not_made로 보존한다. 독립 reviewer가 별도로 K08-A/M2의 met_locally_with_recorded_gaps를 판정했다. Source 종료 후 delta는 허용 generated web/next-env.d.ts 한 개뿐이며 missing 0 / unexpected 0이다. 이 종료 후 문서 반영은 제품·시험 행동 변경이 아니다. Warning과 Python 3.14 pool finalizer nonfatal 메시지는 그대로 기록한다.

범위·정확 SHA·지원 G5/mutation/browser 증거 및 남은 한계는 [M2 로컬 인수 기록](docs/release/plan68/m2-gate-record-20261005.md)을 따른다. 과거 83857 exit 1, 93943 exit 2, 79285 exit 1을 새 성공으로 덮지 않는다. 전체 PLAN68·M3·49과업·21요구·외부 인수는 자동 완료하지 않는다.


### PLAN68 U08 최종 직원 권한 보호 — 2026-10-05 Mac mini

신규 철회·이의 접수의 최종 membership/staff positive row만 같은 트랜잭션에서 FOR SHARE NOWAIT로 보호한다. native55P03만 기존409로 whole-command rollback하며 초기·정확 replay 경로는 plain이고0행403/다른오류 원전파를 유지한다. 실제 RED는 unit2failed92passed, 신규PG8failed다. GREEN unit94passed0.62초, 신규PG8passed9.15초, 관련PG5파일130passed103.11초를 각각 root sole synthetic55468에서 확인했다(각 skip0/exit0/warning1). 첫 GREEN의 PG 접근 setup errors8/130은 환경 실패 기록으로 보존하고 v2 인수에 합산하지 않는다. Ruff lint·format·source mypy도 통과했다. node3단계·source/test/log hash와 독립판정의 정본은 [U08 최종 직원 권한 보호 기록](docs/release/plan68/u08-final-employee-authority-20261005-macmini.md)이다. queued Phase2·source phantom·Store정책·최초생성·broadG1·전체U08/M3는 미완료다.


### PLAN68 Q03 canonical model-source clock (2026-10-06)

Native RED before implementation: ~~`test/unit/agents/test_manager_model_source_clock.py`~~ (4 failed) and ~~`test/integration/test_manager_model_source_clock_pg.py`~~ (2 failed), `sourceclock-red1`, exit 1; frozen source unchanged. Interpret/plan validators now return the aware source-owner validation clock; input expiry and basis freshness use it before each provider call. Native integration freezes only the guard worker clock by ±1 day while real source/claim reads retain DB time. No expiry grace or preview/hash rebinding. GREEN: `sourceclock-green1`, 53 passed (the six regressions plus 47 port contract sensors), 1 warning, exit 0; source unchanged. Owning source/policy/recovery/security tests and harness/static passed on the frozen source recorded in docs/release/plan68/evidence/staff-source-20261006/qualification.json; clean literal verify:full also exited0. Counts overlap and must not be summed. This inventory evidence update is post-gate documentation only. This independently proven Q03 defect does not diagnose the earlier eleven partial-full failures.


### PLAN68 original accepted-review restoration (2026-10-06)

Native RED: five actual missing accepted_outcomes paths and one missing port contract; four access/expiry denials passed. UI RED after preserving and correcting the first unconfigured DOM-matcher failure: two missing original Case links failed, the old-version separation passed. A cold actual browser GET200 lacked accepted_outcomes; every one of the 263 existing public table row sets remained unchanged. Logs and source proofs are in the current work root plan68-intent-restore and plan68-canonical-phases/intentrestore-*. GREEN: native78, related96, UI55, whole web3322 passed/6 skipped, harness736 passed/2 skipped on their recorded freezes. Cold browser1 passed/retry0, all263 existing public row sets unchanged, manager POST/model/effect0. Counts overlap. Current combined contract bundle literal full exited0; no whole PLAN68 or formal task promotion.


### PLAN68 Q03 reassessment source clock — 2026-10-06

Actual owning RED: 9 failed (6 gateway freshness checks, 2 native host-offset rounds, 1 source port contract), no source edits during the gate. Current implementation binds the source-owner DB clock and current authority/run/occurrence/policy before each provider call. Owning GREEN75 passed/1 warning, related39 passed/1 warning, static1990 formatted/mypy753 on freeze f8d6cee4c59fef9cf21facfbf8767380f0e93767d3d0babc5549c9ffcf4097d8. Actual current-policy RED and missing port re-export RED are retained. Source-owner clock/current policy is checked before every reassessment provider call. This does not diagnose the earlier eleven integration failures or establish whole PLAN68 completion.


### PLAN68 reviewed goal and exact staffing weekly period — 2026-10-06

Reviewed operational goal is projected from the exact original accepted snapshot/receipt/Case link under current human membership and private/operational retention guards. Native23 passed, UI17 passed, static1992 formatted/mypy754; actual cold/reload browser1 passed/retry0, all263 public table row sets unchanged, owner exact summary/staff403/320-375-390px overflow0. Original whole-body browser assertion failure is retained; only its observation was scoped to the goal card. Existing business-fact provenance refs remain a separate K11 gap.

Contact preparation now verifies the actual original accepted basis business date against the locked schedule cycle's exact KST week before storing a preparation. Actual RED4 failed/1 passed; GREEN5 passed, subsequent producer+legacy-consumer+staff source16 passed. Existing initial synthetic model date was corrected before immutable source publication. A scoped legacy producer fixture preserves the existing downstream wrong-week denial; it is not current producer acceptance. No old source/hash/payload rewrite, expiry grace, assertion relaxation, grants or migrations. Private evidence expiry versus later operational periods remains K15. Related approval/APP/stop results and precise source/failure proofs are in [the qualified evidence](docs/release/plan68/evidence/review-recovery-20261006/qualification.json). Current combined contract bundle literal full exited0; formal49/21/M3+ and external holds remain unchanged.


### PLAN68 restored-review contract bundle — terminal full qualification

full 2026-10-06T12:30:21.203228+00:00→2026-10-06T13:31:59.459099+00:00 UTC exit0, freeze 831c44e969fe25dc6828597c1c0d12c47f72d9d30646037bba3a3c42a2f4a0dd, 4284 files. 11314 passed, 40 skipped, 10 warnings in 2772.22s (0:46:12)；  Test Files  260 passed | 3 skipped (263)；       Tests  3325 passed | 6 skipped (3331)； 1475 passed, 9879 deselected, 10 warnings in 870.54s (0:14:30)

All new owning native nodes and the original eleven nodes have actual setup/call/teardown pass. The original eleven failure cause remains unresolved. The report-only plugin changes no selection/outcomes; generated Next route import was restored to its frozen bytes. Exact raw logs/reports/freeze and warnings are retained in [qualification](docs/release/plan68/evidence/review-recovery-20261006/qualification.json). Counts overlap. This full proves this local contract bundle only; recurring parent/occurrence/stop, K11/K15 and M4~M6/49/21/model/device/pilot remain unfinished. No formal or external promotion.


### PLAN68 typed finite recurring review — next owning RED

The original v2 draft hash and accepted-snapshot JSON are captured before implementation. New typed v3 subclasses must bind finite start/end, the existing minimum wakeup cadence, and explicit latest-only restart terms without adding default fields to v2 serializers. Actual RED was 17 failed/7 passed, then owning GREEN 24 passed. The latest affected unit gate is 138 passed; original v2 draft hash and accepted JSON remain exact. Durable preview/acceptance/responsibility activation, occurrences/children/parent stop and actual model quality remain unqualified. No new authority is conferred by a schedule value.


### PLAN68 actual recurring preview — owning native RED

The typed domain and real ToolStrategy contract has actual GREEN evidence (24 owning tests, 84 related tests, canonical static gate). Actual native RED was 2 failed/1 passed, then current owning/related PostgreSQL GREEN 87 passed, including forward migration replay over immutable published data. UI RED3 → related GREEN113; whole web3328/6skip, static1998/mypy756, and actual browser1/retries0 pass. The first migration-init and HTTP observer errors are retained. Cold reads preserve every public row; original v8/ACK/APP work is preserved. Recurring acceptance, parent activation, wakeup/occurrence recovery, parent stop, operational retention and business completion remain unqualified. Existing v2 hashes and accepted snapshots are preserved.


### PLAN68 recurring parent acceptance — next owning native RED

Finite recurring review evidence is in `docs/release/plan68/recurring-review-20261006-macmini.md`. The next six actual native tests require current-window parent plus wakeup acceptance, future SCHEDULED state, exact receipt replay, retention-window denial, stale-review denial and raw app wakeup-rebinding denial. Actual execution and implementation remain pending at this inventory update. No parent owner is enabled by a private schedule DTO.

### PLAN71 F014 알림 시도와 실제 전달 증거

`test/unit/agents/application/test_signal_delivery_evidence.py`는 실제 발송 접합부·드라이버·유스케이스·원장·LangChain 도구 반환을 대역과 연결해 대기·앱 게시·수신자 도달·열람을 구분합니다. 영수증이 없는 반환, outbox 중복의 현재 결과 미확인, 수신거부, 미래·채널 불일치 증거, 예외 본문의 비밀 노출을 반례로 확인합니다. 기존 성공 대역은 명시적인 합성 도달 증거를 반환하며, NullNotifier는 전달 미확인으로 남습니다.

`test/integration/test_signal_delivery_evidence_pg.py`는 운영 조립 경로의 실제 알림 행·outbox·agent_store 원장을 대조하는 2개 검사입니다. `test/integration/test_agent_notify_wiring_pg.py`의 기존 6개와 새 `test/integration/test_notification_reminder_admission_pg.py`의 10개를 같은 소유 PG에서 순서대로 실행했고 18개 모두 통과했습니다. 실제 run 생성·lease 취득, 동일 요청의 저장된 영수증 재조회, 주제별 간격·상한, 미확인 발송의 새 시도 보류, 서로 다른 run의 동시성, 저장 중 실패 시 롤백, frozen 신원·정책 변경 거절, 실제 게시 시각을 대조합니다.

첫 실제 PG는 JSON 배열과 Python 튜플을 직접 비교해 정상 요청도 거절한 본문 실패 14개·통과 3개였습니다. 기존 run 상태 복원기를 사용한 뒤 정책 변경 반례를 추가했고 관련 18개가 통과했습니다. 동시성 시험은 첫 실행을 쓰기 전에 멈춰 두고 둘째 실행이 같은 주제의 writer에 들어오지 못하는지 직접 확인합니다. 정책 비교 생략·run마다 주제 초기화·재전송 시 writer 재진입·간격/횟수 무시·미확인 결과 누락·주제 잠금 제거의 6개 변이를 모두 실제 PG 본문 실패로 검출했고 기준·복원 뒤 각각 18개가 통과했습니다. 533개 보호 소스를 매번 복원했으며 적용 SQL은 변이하지 않았습니다.

이후 `test/integration/test_manager_case_notifications_pg.py`는 native 질문·인계의 실제 점주 앱 게시, 같은 트랜잭션·연결, 실패 시 질문 보존과 게시 실패 표시, 횟수에서 억제 기록 제외, 옛 미확인 기록 보류, 다른 점주·철회·만료·잘못된 수신자 거절, Case별 질문 필터와 HTTP 조회를 확인합니다. 새 0359는 짧은 질문 영수증 보존기한이 알림 횟수까지 초기화하지 않게 합니다. 기존 적용 SQL은 수정하지 않았습니다. 물리 파기 실행기의 전체 검증은 별도입니다.

native·기존 발송 허용의 기준선과 복원 뒤 PG는 각각 26개가 통과했습니다. 연결 누락·서비스 계정 수신자·억제 이유 누락·억제 기록 차감·게시를 열람으로 오인·같은 연결 무시·실패 숨김·Case 필터 누락·정책 무시·옛 미확인 이력 누락의 변이 10개를 본문 실패로 검출했고 보호 소스 563개를 복원했습니다. 준비 오류·skip과 적용 SQL 변이는 없습니다. 변경 뒤 하네스·Agent 단위 묶음은 2,510개 통과·2개 skip·분류 누락 1개 실패였습니다. 기존 Postgres 저장소를 쓰는 새 모듈을 이전 목록에 등록한 뒤 해당 파일은 21개 통과·2개 skip입니다. 이전 전체 실패를 통과로 바꾸어 기록하지 않으며 W의 clean 전체 게이트로 다시 확인합니다.

웹 표준 검사는 단위 4,281개 통과·6개 skip, 타입·린트·모바일 61개·OpenAPI 대조를 포함해 통과했습니다. 합성 API를 쓰는 실제 Next.js·Chromium의 375px 흐름은 고객 3개·인증 1개를 재시도 없이 통과했습니다. 게시·보류·실패·재방문, 질문 답변 접수 뒤 응답 유실과 같은 키 재확인, Case 새 조회를 확인했고 캡처를 직접 읽었습니다. 이 브라우저의 답변 API는 메모리 대역입니다.

W 선택 통합과 전체 게이트의 현재 상태는 공통 인계의 `runs/r5-reminders-20261019/` 후보를 따릅니다. 0357~0359는 소유 시험 DB에서만 실행했고 DEV/E2E는 0343을 유지합니다. 실제 Agent·모델·수신 trace·외부 공급자, run 없는 due 알림·보고 선호·긴급 보호·알려진 과거 영수증 대사·물리 반환/파기는 미검증입니다. 이번 자료를 F014/F061 전체 인수로 세지 않습니다.

### PLAN71 native 실행·재확인 표시의 실제 원장 대조

`test/integration/test_manager_native_execution_read_model_pg.py`는 실제 PG와 점주 HTTP GET에서 native 재확인 목적·소비자 정상/지연/미연결·미래/기한 경과, 내부 효과의 상세/목록 표시, 메모만 있는 경우, 서로 다른 두 예약, 읽는 도중 Case 개정과 membership 철회를 검사합니다. 첫 RED는 본문 실패 7개·통과 1개였습니다. 보완 뒤 11개가 통과했습니다. 단위·어휘 계약 68개도 통과했으며 전체 인수를 뜻하지 않습니다.

`tmp/native-read-model-mutations-v1.json`의 기준선·복원 뒤 PG는 각각 11개 통과, 준비 오류·skip 0개입니다. native 목적 누락·실제 효과 무시·결과 메모를 실행으로 오인·Case 버전 무시·membership 재검증 누락·서로 다른 예약 충돌 숨김의 변이 6개를 모두 의도한 본문 실패로 검출했습니다. 보호 소스 605개를 매회 복원했고 적용 SQL은 변이하지 않았습니다.

`pnpm run e2e:native-read-model`은 지정한 기존 합성 native Case를 실제 API/RLS·DB로 읽고, Next.js BFF와 375px Chromium에서 실행 표시·미완료·실제 약속 ID·기록된 결과·재방문을 확인합니다. 인증과 onboarding bootstrap은 대역이며 worker·모델·업무 생성은 실행하지 않습니다. production membership 조회의 행 잠금 때문에 DB read-only transaction은 사용할 수 없으며 HTTP GET 허용 목록으로 제한합니다. 2026-10-19 L45는 인증 1개·고객 흐름 1개가 26.7초에 통과했습니다. 최초 시험 기동 실패는 read-only transaction과 SELECT FOR SHARE 충돌이며 제품 동작 실패와 구분합니다.

L45의 원래 trace 수신 누락 4개와 원래 API 표시 오류, 보완 뒤 같은 원장 GET·브라우저, 소유 합성 약속 정리의 근거는 `docs/release/plan71/runs/r3b-r5-20261016/inventory-traces/semantic-review-L45-v1.json`과 주변 자료입니다. 합성 약속은 검토 뒤 실제 takeover API로 취소했으므로 이 브라우저 재실행에는 조건에 맞는 별도 소유 합성 Case를 지정해야 합니다. 같은 모델 업무를 자동 재실행하지 않습니다. 전체 게이트·R3-B 미결 경계·F014 실제 모델 알림과 전체 R4/R5는 별도입니다.

### PLAN71 F056 교체된 결제 키의 폐기 복구

0360은 새 카드 활성화와 같은 트랜잭션에 이전 키·폐기 상태·시도 수·재시도 시각을 저장합니다. 적용 뒤 발견한 CHECK의 NULL 허용 공백은 새 0361로 막았고 이미 적용한 0360은 수정하지 않았습니다. 현재 키와 폐기 대상이 같으면 호출하지 않습니다. 폐기 예약·완료 이력이 있는 키는 등록 응답에 다시 나타나도 활성화하지 않고 기존 키와 UNKNOWN 상태를 유지합니다. 실제 점주 상태 조회가 UNKNOWN을 반환하므로 기존 카드 변경 화면의 확인 중 경로를 따릅니다.

기존 반복 청구 job의 run-once가 저장된 폐기 의도를 재개합니다. 새 청구 활성화가 꺼져 있어도 이미 맡긴 폐기는 재개하며 완료한 키·5분 재시도 간격·동일 작업의 중복 호출을 확인합니다. 삭제는 10초 제한이고 승인 요청의 60초 이상 제한은 유지합니다. subscription과 operation 잠금 안에서 현재 키·작업 상태를 다시 확인하며 두 worker의 실제 잠금 대기를 관측했습니다. 폐기 결과를 DB에 기록하기 전에 프로세스가 종료되면, 이미 커밋된 의도와 같은 대상의 삭제 재시도로 복구합니다.

첫 PG 반례 3개가 실패했고 새 복구와 기존 교체 검사는 10개 통과했습니다. 확장한 22개도 통과했습니다. 더 넓은 기존 호출처 검사는 58개 통과·1개 실패였고, 모든 HTTP client에 승인용 60초 제한을 요구하던 대역을 역할별로 보완한 뒤 해당 1개가 통과했습니다. 이 묶음을 새 전체 59개 통과로 바꾸지 않습니다. 새 복구 10개 기준선·복원 뒤 10개가 통과했고 의도 누락·재활성화·현재 키 삭제·직접/목록 간격 누락·동시 잠금 누락·job 삭제 연결 누락의 변이 7개를 검출했습니다. 571개 소스를 복원했고 SQL은 변이하지 않았습니다.

키를 경로에 그대로 넣는 반례 3개는 처음 실패했습니다. 전체 키를 한 경로 값으로 인코딩한 뒤 관련 driver·job 단위 117개가 통과했습니다. 인코딩 제거 변이도 3개 본문 실패로 검출했고 복원 뒤 3개 통과·573개 소스 복원을 확인했습니다. 최종 Stage 정적 검사는 서식 2599개·mypy 966개를 포함해 통과했습니다. 실제 PG와 루프백 HTTP 모의 공급자를 사용했으며 실제 Toss·모델·Agent trace·운영 job 배포/스케줄 수신은 검증하지 않았습니다. 이전 키가 저장되지 않은 과거 미확인 기록의 안전한 복원, 늦은 등록 응답/해지의 별도 폐기 복구와 전체 F056/R5 인수는 남습니다.

### Native 알림 수신 설정과 이전 스키마의 등록 경계 보완 (2026-10-19)

하네스·API 묶음은 1929개 통과·2개 skip·11개 subtest 통과 뒤 native InAppNotifyDriver의 수신거부 공급자 누락 1개를 검출했습니다. 실제 PG 반례는 실패 3개·통과 2개였으며, 새 화면 경계 반례 1개도 실패했습니다.

매니저 질문·인계는 기존 업무지시(task_assigned)/inapp 설정을 같은 DB 연결·트랜잭션에서 조회합니다. 다른 주제의 거부를 합산하지 않습니다. 거부 시 질문은 유지하고 알림 게시·발송 횟수 차감 없이 opt_out 사유를 저장합니다. 조회 오류는 savepoint를 복원한 뒤 기존 fail-open 정책을 유지합니다. 신규 0362는 이 사유와 NULL 거부를 CHECK로 강제하며 이전 스키마에서는 게시를 주장하지 않습니다. 기존 적용 SQL은 변경하지 않았습니다. 긴급 알림의 별도 보호 정책과 옛 전체 주제 합산 배선의 검토는 이 보완에 합산하지 않습니다.

결제 등록은 0360~0361의 필드·제약이 준비돼 있어야 공급자를 호출합니다. 준비되지 않으면 새 의도·키 발급 없이 HTTP 503을 반환하며 구독 해지는 허용합니다. 공개 테이블을 바꾸지 않고 별도 스키마의 이전 구조로 검사했습니다. 실제 DEV/E2E의 카드 등록이나 공급자를 실행한 것은 아닙니다.

확장 PG 42개가 177.08초에 통과했습니다. 수신 설정/주제 무시·보류 이력 누락·거부를 게시 실패로 오인·조회 실패 savepoint 누락·스키마 확인 전 키 발급·native 스키마 표식 무시의 변이 7개를 본문 실패로 검출하고 633개 보호 소스를 복원했습니다. 기준선·복원 뒤 반례는 각각 6개 통과, 준비 오류·skip 0개입니다. 적용 SQL은 변이하지 않았습니다. API 단위 907개와 subtest 11개가 통과했습니다. 최종 정적 검사는 서식 2604개·mypy 967개를 포함해 통과했습니다.

화면 경계 단위 21개, 표준 웹 4282개 통과·기존 skip 6개, 모바일 61개·타입·린트·mock 가드·OpenAPI 대조가 통과했습니다. 기존 브라우저 스위트는 실제 합성 PG의 공개 DTO를 쓰는 로컬 API 대역과 Chromium에서 인증 1개·고객 4개가 35.2초에 통과했습니다. 수신거부 문구·질문 유지·재방문·375px 가로 넘침을 확인하고 캡처를 직접 읽었습니다. 브라우저의 인증·API는 대역이며 실제 모델·Agent 수신 trace·운영 전달/배포는 미검증입니다.


### F014 질문 종료 묶음과 사실 입력 대기 (2026-10-19)

test/unit/agents/test_manager_terminal_batch.py는 LangChain/Deep Agents 실제 그래프에서 종료 질문과 같은 묶음의 후속 도구를 검사합니다. 종료 영수증 없는 권한 거절과 독립 오류는 유지하며, 동기/비동기 경로의 실행 생략 응답·호출 ID·성공 오인·추가 모델/쓰기 없음·durable END를 확인합니다. 기존 운영 runner와 도메인·어휘 계약을 포함한 108개가 통과했습니다. 도메인은 사실 입력 대기만 waiting_for_facts로 분리하며 실제 실패·취소·완료는 숨기지 않습니다.

test/integration/test_manager_native_execution_read_model_pg.py에 실제 질문 커밋 뒤 점주 HTTP 상세/목록의 waiting_for_facts·retry NONE·미완료 검사를 추가했습니다. native 알림·현재 권한·운영 종료 복구를 포함한 관련 PG 51개가 445.101초에 오류·skip 없이 통과했습니다. 기존의 11개 PG 기록은 그 시점의 이력입니다.

docs/release/plan71/runs/r5-reminders-20261019/native-terminal-mutations-v1.json의 변이 9개를 모두 본문 실패로 검출했습니다. 기준선·복원 뒤 각각 15개 통과이며 보호 소스 611개·적용 SQL 불변을 확인했습니다. N2 실제 trace 51건은 질문·앱 게시와 함께 종료 오류를 드러냈고, N3 실제 trace 78건은 일반 답변/재확인 경로로 끝났습니다. 둘을 수정 후 F014 전체 인수로 합산하지 않습니다. 별도 N4에서 실제 모델·도구 정의·수신 trace·DB·화면·답변 재개를 검토하며 전체 게이트도 남습니다.


#### N4 실제 모델과 모바일 답변 재개 후속 근거

native-notify-flow-review-v1.json은 초기 모델 9회와 재개 6회, 수신 trace 61+38건을 같은 Case·질문·응답·원장·화면에 연결합니다. 모바일 질문/답변 저장은 인증 1개·고객 1개가 37.5초에, 실제 재개 결과 재방문은 인증 1개·고객 1개가 28.4초에 통과했습니다. 인증·onboarding과 사실은 합성이며 API/RLS·제품 runtime·모델·선택된 sink는 실제입니다. 기존 scheduler tick은 수동으로 제한 실행했고 상시 운영 worker 인수가 아닙니다.

정상 질문 중지의 cancelled를 tool_failure로 분류하는 자동 coverage 경고는 native-cancel-coverage-diagnostic-v1.json의 미결입니다. 실제 모델은 질문을 단독 호출했으며 같은 묶음 재현은 결정론 그래프/변이와 구분합니다. 누계 비용 원장은 7990원/10000원이고 합성 미래 예약은 점주 takeover API로 닫았습니다. 전체 게이트와 전체 F014/R5·R3/R4·앞선 실제 인수는 완료로 표시하지 않습니다.

### 실제 Agent와 3D 매니저 대화 연결 (2026-10-23)

새 `test/integration/test_margin_task_activation_pg.py`는 접수된 F05 읽기·제안 업무가 서명된 접수 시각과 같은 매장·Case로 한 번만 실행되는지 검사합니다. 정상 접수와 누락 복구, app/RLS 주체, 외부 outbox 없음이 대상입니다. 도메인 `test/unit/domain/test_manager_agent_followup.py`와 재개 입력 `test/unit/infrastructure/test_manager_confirmation_source.py`는 외부 효과 제한과 확인받은 업무 버전 보존을 검사합니다.

실제 DeepSeek 합성 업무 한 건의 메시지→조회·계산→결과 저장→검증용 점주 확인→완료→3D 표시를 확인했습니다. 모델 19회·비용 기록 185원, 수신 trace 이벤트 130개를 DB·모델 입력/응답·점주 API·화면과 대조했습니다. 점주 확인을 검증자가 공개 UI에서 수행했으므로 완전 자율 운영 인수는 아닙니다. 실제/대역 경계와 실패·복구는 [구현 및 검증 기록](docs/release/plan71/runs/manager-avatar-live-20261023/implementation.md)을 따릅니다.

웹 전체 4,369개·브라우저 핵심 흐름 6개·build·정적 검사를 통과했습니다. 전체 표준 게이트는 첫 실패로 종료했고, 이후 하네스에서 드러난 계약·문서 연결을 보완한 관련 286개가 통과했습니다. 이 수를 전체 표준 게이트 완료로 합산하지 않습니다.

### B2C 업무 흐름의 채팅·GUI 공통 저장과 실행 (2026-10-25)

예약·모의 실행·독립 worker의 후속 인수는 [별도 실행 근거](docs/release/plan71/runs/b2c-workflow-background-20261025/acceptance.md)를 따릅니다. 이 문단의 이전 수동 실행 근거를 자동 예약의 통과로 세지 않습니다. `test_store_workflow_schedules_pg.py`는 활성 버전·달력 회차·중복 접수·권한 철회를, `test_store_workflow_trials_pg.py`는 합성 입력·별도 이력·외부 효과 부재를 검사합니다. `test_store_workflow_worker_pg.py`와 controller 검사는 선택 범위·lease·현재 프로세스·중지·재시작·실제 factory 조립을 검사합니다. 실제 실행의 인수에는 브라우저 종료 후 예약 실행, 수신 trace와 DB·API·화면 결과 대조가 추가로 필요합니다.

모델에는 시험 영수증과 실행 서버 상태를 전달합니다. 상세 시험 노드 출력은 DB와 API에 보존합니다. 실제 실패에서 나온 `worker` 신원 키 오탐과 중첩 깊이 초과를 보안 회귀로 검사하며, 개인정보 판정이나 최대 깊이를 완화하지 않습니다. 정적·대역 검사의 통과와 실모델 인수는 위 별도 근거에서 구분합니다.

`test/unit/domain/test_store_workflow.py`, `test/unit/agents/test_store_workflow_graph.py`와 `test/integration/test_store_workflow*_pg.py`는 정의·배치 버전, DAG 검사, 매장 격리, 충돌·재시도, 원래 실행 버전 보존과 실제 계산·저장을 검사합니다. `test_manager_workflow_commands_pg.py`는 기존 매니저의 원문·현재 권한·lease와 공통 저장 서비스를 연결합니다. 도구의 완료 답변은 실제 run 결과 저장 뒤에만 발행합니다.

웹의 `ManagerConversationSurface.workflow-prepare.test.tsx`와 `e2e/workflow-studio/first-send.spec.ts`는 빈 화면의 자연어 첫 요청에서도 초안 저장 영수증을 받은 뒤 같은 업무 ID·버전으로 전송하는지 검사합니다. 실패·응답 유실은 입력과 명령 ID를 보존하며, 중복 클릭·다른 매장으로 이동·기존 Task 대상은 별도로 검사합니다. 최종 HTTP 대역 브라우저 5개가 통과했습니다. 실제 API의 GUI 배치 저장과 모델 실행 결과 화면 대조는 별도 증거입니다.

실제 공급자 모델 5회에서 초안 저장, 수동 마진 실행, 저장 내용의 후속 확인을 관찰했습니다. 합성 매출 100,000원·직접 원재료비 30,000원의 마진 70,000원·70%를 DB·API·화면과 대조했습니다. 원래 저작 run은 초안을 저장했지만 평가 호출 한도로 최종 답변을 보내지 못했습니다. 후속 성공을 그 실패의 성공으로 바꾸지 않습니다. 수신 trace·모델 입력/출력·비용과 실제/대역 경계는 [구현 기록](docs/release/plan71/runs/b2c-workflow-live-20261025/implementation.md)과 [인수 대조](docs/release/plan71/runs/b2c-workflow-live-20261025/acceptance.md)를 따릅니다.

전체 v11은 17,294개 통과·21개 실패였습니다. 후속으로 누락 API의 기존 기능 플래그를 연결하고, 오래된 대역·trace sink 시험 환경·수집 시각에 의존한 인증 검사·QA 목록·타입 검사 범위를 보완했습니다. 과거 R5의 수신 미확인 원본 2개는 성공으로 바꾸지 않고 정확한 실패를 검출하는 음성 회귀로 유지합니다. 새 0373과 `test_staff_invitation_wage_erasure_pg.py`는 실제 직원 삭제 시 초대에 남던 임금 사본만 정리하며, 감사 행·다른 직원/테넌트·미수락 조건과 롤백을 검증합니다. 이 보완의 관련 PG 17개가 통과했습니다.

최종 전체 판정은 위 구현 기록의 입력 고정·`verify:full` 결과를 따릅니다. 수동 마진 경로 외 자동 예약 소비자, 별도 trial, 발주·결제·외부 발송, 온보딩·운영 배포와 기존 PLAN71의 미결 인수는 완료로 합산하지 않습니다.

### PLAN76 P1 Agent Server factory (2026-11-03)

`test/unit/agents/test_server_graph_factories.py`는 신뢰된 공급자·인증 범위·현재 권위와 기존 5개 builder의 도구 schema·지시문·middleware·권한·하위 Agent 조립을 대조합니다. 공급자 없는 기동 거절, 기존 포트의 UUID 자료형과 서버 주입 saver에 기존 manager serializer가 자동 적용되지 않는 차이도 회귀로 유지합니다.

`test/integration/agents/test_plan76_local_server.py`는 명시적인 loopback 합성 Agent Server에서만 실행합니다. `STOREOS_P1_SERVER_URL=http://127.0.0.1:20276`가 없으면 8개를 건너뛰며, 기본 전체 검사에서 서버 실행 인수로 합산하지 않습니다. 실제 API·queue·checkpoint·SSE와 고정 응답 모델·대역 업무 포트를 구분합니다. 5개 schema, 조회, 승인 대기·재개·반복 재개, dossier 고정 입력 거절, replay 표 재사용 거절, 모델 실패·복구와 중지 후 도구 호출 차단을 로컬 trace·저장 상태와 대조합니다.

근거와 남은 P2·P3·P4·P7 범위는 [P1 검증 기록](docs/release/plan76/p1/REPORT_p1_20261103.md)을 따릅니다. 실제 모델·업무 DB·운영 배포·개인정보 저장/보존 인수나 기존 PLAN71 완료를 뜻하지 않습니다.
