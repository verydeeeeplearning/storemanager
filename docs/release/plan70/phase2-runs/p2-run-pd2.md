# PLAN_70 Phase 2 실행 기록 pd2 (인프라 묶음 P-b ~ B7p, 고아 정리)

상태: 완료 (종합 시험 결과는 아래)

## 묶음 P-b
- 커밋: `0fa0aa6a` (시험 2파일만 수정, 삭제 없음)
- 목적: B6i가 `make_openai_provider` 를 지우기 전에, 이를 쓰던 게이트웨이 시험 5개를 운영 텍스트 provider(`make_deepseek_provider`)로 옮겼습니다.
- 고친 시험: `test/unit/model/test_model_sampling_envelope.py` 2개(샘플링 envelope 전달, 예약 키 주입 차단), `test_model_usage_measurement.py` 3개(provider 사용량 반환, 게이트웨이 사용량 전달, 허용 예산 초과 차단). 가짜 client 를 `chat.completions.create` 모양에서 `ChatDeepSeek` 모양(`invoke`, `usage_metadata`)으로 바꾸고 모델 이름과 provider 허용 목록을 `deepseek` 로 맞췄습니다. 함수 하나(`test_openai_provider_returns_text_and_usage`)는 `test_deepseek_provider_returns_text_and_usage` 로 이름을 바꿨습니다. 시험 함수 수는 그대로입니다.
- 센서 변경 없음 (RED 단계 생략). 보안 표시 시험 삭제 0개.
- 실행한 명령과 결과: `ruff check`, `ruff format --check` 통과, `mypy` 전체 704 files 이슈 없음, `pytest test/unit/model` 187 passed, 센서 17개 파일과 비전 시험 포함 묶음 335 passed, 2 failed(기준선 실패 `test_env_key_parity`, `test_security_gate_scope`), 2 skipped.
- 유지로 바뀐 항목: 없음. 남은 문제: 없음.

## B6i
- 커밋: `bc5b4352`
- 재확인: `git grep -nw make_openai_provider` 결과는 정의, `test_openai_provider.py` 2곳, 과거 감사 문서(`docs/audits`), Phase 2 문서뿐이었습니다. `DEFAULT_MODEL` 은 openai_provider 모듈 안에서만 `make_openai_provider` 기본값으로 쓰였고 다른 모듈의 같은 이름(`deepseek_provider.py`, `okf/embedding.py`, `composition/runtime.py`)과는 별개입니다.
- 지운 것: `src/infrastructure/model/openai_provider.py` 의 `make_openai_provider`, `DEFAULT_MODEL`, 모듈 머리말의 텍스트 provider 설명(남는 구성에 맞게 고쳐 씀). `test/unit/model/test_openai_provider.py` 의 `test_provider_calls_injected_client_no_network`, `test_provider_forwards_sampling_options`(2개)와 보조 대역 클래스 6개, 쓰지 않게 된 import.
- 남긴 것: DeepSeek provider 와 임베딩이 쓰는 `_to_messages`, `_completion_options`, `_coerce_usage_counter`, `_to_vision_messages`, 수동 스모크와 composition 이 쓰는 `make_openai_vision_provider` 와 도우미 4개.
- 센서 변경 없음 (RED 단계 생략). 보안 표시 시험 삭제 0개. 샘플링 옵션 전달 보증은 P-b 에서 옮긴 시험이 DeepSeek provider 로 계속 잽니다.
- 실행한 명령과 결과: `ruff check`, `ruff format --check`(src/infrastructure/model, test/unit/model) 통과, `mypy` 전체 704 files 이슈 없음, 센서 17개 파일과 `test/unit/model`, `test/unit/okf`, 비전 시험 2개: 405 passed, 2 failed(기준선 실패 2건), 2 skipped.
- 유지로 바뀐 항목: 없음. 남은 문제: 없음.

## B7e
- 커밋: `146e3925`
- 재확인: 이름 8개를 `git grep -nw` 로 다시 찾았고 정의, 해당 시험 파일, 계획 문서 외의 참조는 없었습니다. 기업마당 직접 라우트(`BizinfoDriver`)와 `run_grants_ingest.py` 는 건드리지 않았습니다.
- 지운 것: `drivers/bizinfo.py` 의 `BizinfoDataGoKrDriver`, `_normalize_datagokr_page`, `_DATAGOKR_HOST`, `_DATAGOKR_PATH`, `DATAGOKR_BIZINFO_URL`, `_DATAGOKR_DAILY_QUOTA`(102줄). `composition/parts.py` 의 `build_datagokr_grant_driver`, `_DATAGOKR_CRED_REF`. 시험 파일 `test/integration/test_datagokr_grant_driver.py`(시험 5개, 보안 표시 0개).
- `.env.example`: `DATA_GO_KR_API_KEY` 키와 설명 주석을 지웠습니다(dg 명세 C-04가 '그 함수가 지워지는 커밋에서 함께 지운다'고 적었고, a2 명세 2.8은 권장). `e2e/qa/harness.ts` 의 `BLOCKED_ENV` 항목은 방어용 차단 목록이라 남겼습니다(dg 명세).
- 문서: 제거 표기를 `REMAINING_WORK_20260906.md` ext-pub-3 제목, `WORKLIST_remaining_phase1.md` E3, `PLAN_00_index.md` PLAN_04 행에 덧붙였습니다.
- 센서 변경 없음 (RED 단계 생략).
- 실행한 명령과 결과: `ruff check`, `ruff format --check` 통과, `mypy` 전체 704 files 이슈 없음, 센서 17개 파일과 `test/unit/drivers`, `test_composition.py`, `test_demo_env_contract.py`, `test/unit/deploy`: 885 passed, 2 failed(기준선 실패 2건), 2 skipped. bizinfo 관련 시험 6개 파일 26 passed, 1 skipped. `test_env_key_parity` 의 실패 내용이 기준선과 같은 `MANAGER_RESPONSIBILITIES_ENABLED` 미문서 하나임을 확인했습니다.
- 유지로 바뀐 항목: 없음. 남은 문제: 없음.

## B7f
- 커밋: `3d7debb9`
- 지운 것: `drivers/pos_sales.py` 의 `TossPlaceSalesDriver`, `CodefCardSalesDriver`, `_DEFAULT_POS_QUOTA`, 쓰지 않게 된 import 4개와 모듈 머리말(매퍼 중심으로 고쳐 씀). `composition/parts.py` 의 `build_pos_sales_driver`, `_TOSSPLACE_CRED_REF`, `_CODEF_CRED_REF`. 시험 파일 `test/integration/test_pos_sales_driver.py`(7개), `test/unit/drivers/test_pos_sales_transport_precision.py`(7개). 보안 표시 0개.
- 남긴 것: 웹훅 인입이 쓰는 매퍼 `map_tossplace_sales`, `map_codef_card_sales` 와 호스트 상수(`TOSSPLACE_HOST`, `CODEF_HOST`는 `test_egress_allowlist.py` 가 씀).
- 주석 정정: `drivers/notify.py` 마지막 주석, `test/unit/drivers/test_notify.py` 머리말.
- `.env.example`: `TOSSPLACE_ACCESS_TOKEN`, `CODEF_ACCESS_TOKEN` 키와 설명 주석을 지웠습니다. `e2e/qa/harness.ts` 는 남겼습니다.
- 문서: 제거 표기 `REMAINING_WORK_20260906.md` ext-pos-1, ext-pos-4 제목, `PLAN_10_pos_integration.md`(상태 줄, GREEN target 줄), `PLAN_69_smb_work_packages.md` 199행. `PLAN_61` 3041행의 시험 이름 인용은 과거 시험 결과 기록이라 고치지 않았습니다.
- 센서 변경 없음 (RED 단계 생략).
- 실행한 명령과 결과: `ruff check`, `ruff format --check` 통과, `mypy` 전체 704 files 이슈 없음, 센서 17개 파일과 `test/unit/drivers`, `test_composition.py`, POS 웹훅 단위 시험 2개, egress, 서명 봉투, `test_demo_env_contract.py`: 437 passed, 2 failed(기준선 실패 2건), 2 skipped. PG(55468) `test_pos_webhook_api_pg.py`, `test_pos_reconciliation_pg.py`: 19 passed.
- 유지로 바뀐 항목: 없음. 남은 문제(고아 정리에서 판단): `DriverRequest.exact_json_numbers`(`drivers/base.py`, `credential_transport.py`)는 지운 드라이버 둘만 True 로 설정했습니다. 이 필드를 직접 재던 시험(`test_pos_sales_transport_precision.py`)도 같이 사라졌습니다.

## B7g
- 커밋: `ccbea56d`
- 지운 것: `src/infrastructure/drivers/nts_business.py` 전체(201줄, `NtsBusinessDriver`, `NTS_HOST` 등), `composition/parts.py` 의 `build_nts_business_driver`, `_NTS_CRED_REF`. 시험 파일 `test/integration/test_nts_business_fetch.py`(6개), `test/unit/drivers/test_nts_business_mapper.py`(5개). 보안 표시 0개.
- 남긴 것: 도메인 DTO `BusinessRegistrationCheck`(`driver_data.py`)와 계약 sentinel(`test_runtime_contracts.py`)은 PLAN_48 D5(존치 결정)에 따라 그대로 뒀습니다. 이제 이 DTO를 쓰는 코드는 `src/` 에 없고 계약 시험만 이름을 확인합니다.
- `.env.example`: `NTS_SERVICE_KEY` 키와 설명 주석을 지웠습니다. `e2e/qa/harness.ts` 는 남겼습니다.
- 문서: 제거 표기 `REMAINING_WORK_20260906.md` ext-pub-2, `PLAN_46_donor_activation.md`(2곳), `PLAN_48_verification_removal.md` D5 존치 줄, `PLAN_69_smb_work_packages.md`(159, 161, 173, 213행).
- 센서 변경 없음 (RED 단계 생략).
- 실행한 명령과 결과: `ruff check`, `ruff format --check` 통과, `mypy` 전체 703 files 이슈 없음, 센서 17개 파일과 `test/unit/drivers`, `test_composition.py`, `test_runtime_contracts.py`, egress 시험: 440 passed, 2 failed(기준선 실패 2건), 2 skipped.
- 유지로 바뀐 항목: 없음. 남은 문제: 없음.

## B7h
- 커밋: `1211e08d`
- 지운 것: `src/infrastructure/drivers/region.py`(`map_region_item`), `weather.py`(`map_weather_items`), 도메인 DTO `RegionData`, `WeatherData`(`domain/value_objects/driver_data.py`)와 모듈 머리말의 이름 나열. 시험 파일 `test_region_mapper.py`(2개), `test_weather_mapper.py`(2개). 보안 표시 0개. 이 커밋은 C13에서 넘겨받은 '`RegionData`, `WeatherData` 는 드라이버와 같은 커밋에서 지운다'는 항목을 처리했습니다.
- 계약 문서(P2-Q5): 제품 SPEC §4.6 Driver tools 코드 블록 뒤에 개정 문단 1개를 두었습니다(원문 유지, 명세의 606-607행은 이후 개정 문단들이 앞에 들어와 실제로는 618-619행이었습니다). `PLAN_02_drivers.md` 35, 111, 112행에 제거 표기. `TESTING.md` P4 행은 삭제한 시험 파일 경로를 빼고 삭제 사실을 적었습니다.
- 센서 변경 없음 (RED 단계 생략).
- 실행한 명령과 결과: `ruff check`, `ruff format --check` 통과, `mypy` 전체 701 files 이슈 없음, 센서 17개 파일과 `test/unit/drivers`, `test_composition.py`, `test/unit/domain`: 1907 passed, 2 failed(기준선 실패 2건), 2 skipped.
- 유지로 바뀐 항목: 없음. 남은 문제: 제품 SPEC 의 `law_ref_fetch` 설명(법제처 조문 조회 도구)은 B6h 에서 `LawRefDriver` 를 지웠으나 개정 문단이 없습니다(SPEC 620, 1051, 1102행). 이 묶음에서는 건드리지 않았고 사람이 판단할 항목에 적습니다.

## B7i
- 커밋: `8ffe7625`
- 지운 것: `drivers/notify.py` 의 `KakaoNotifyDriver`, `_sanitize_kakao_param`, `_KAKAO_INJECTION_TOKENS`, `_message_topic` 과 쓰지 않게 된 import 2개. 모듈 머리말에 삭제 사실을 적었습니다. `kakao_alimtalk_send`(NotImplementedError)와 도메인 채널 정책은 남겼습니다.
- 지운 보안 표시 시험 11함수(P2-Q1, 수집 15건): `test_kakao_channel_policy.py` 6개(`test_non_pilot_topic_is_refused_before_send_is_even_attempted`, `test_a_message_without_a_topic_cannot_use_kakao`, `test_the_former_pilot_topic_is_now_refused_too`, `test_the_gate_does_not_leak_the_api_key`, `test_a_non_kakao_channel_is_not_this_driver_s_business`, `test_the_kakao_driver_still_has_no_production_wiring`), `test_kakao_template_injection.py` 5개(`test_unapproved_template_rejected`, `test_approved_template_renders_sanitized_params`, `test_param_injection_chars_rejected`(파라미터 5), `test_render_rejects_injection_in_params`, `test_api_key_never_exposed`). 채널 정책 자체는 `test/unit/domain/test_notification_channel_policy.py` 가 계속 고정합니다. `test_security_gate_scope.py` 기준선 상수는 고치지 않았습니다.
- 고친 센서: `test/harness/test_excluded_scope.py` 의 `test_kakao_guard_stands_before_the_raise` 삭제. 이 시험이 인용하던 메모리 슬러그 `red-gate-hides-defects` 가 1건 줄어 `docs/agents/memory-index.md` 의 인용 수(56에서 55, 총 871에서 870)를 고쳤습니다(센서 `test_memory_citations_resolve` 가 새로 실패해서 확인).
- 주석 정정: 도메인 `notification_channel_policy.py`(드라이버를 지우지 않았다는 문장과 고정 시험 경로), `test_plan40_flag_deploy_wiring.py`, `test_notification_channel_policy.py` 머리말.
- 문서: 제거 표기 `PLAN_00_index.md` 72행, `PLAN_07_phase2.md` 20행, `PLAN_09_kakao_channel.md` 48행, `PLAN_60_production_transition.md` 표 2행, `PLAN_69_smb_work_packages.md` 173행, `REMAINING_WORK_20260906.md` ext-kakao-1. `docs/research` 의 옛 인용은 과거 기록이라 고치지 않았습니다.
- 실행한 명령과 결과: `ruff check`, `ruff format --check` 통과, `mypy` 전체 701 files 이슈 없음, 센서 17개 파일과 `test/unit/drivers`, `test_notification_channel_policy.py`, 알림 채널 보안 시험 2개, `test/unit/deploy`: 822 passed, 2 failed(기준선 실패 2건), 2 skipped.
- 유지로 바뀐 항목: 없음. 남은 문제: 도메인 `require_channel_allowed` 는 `src/` 호출자가 0건이 되었고 도메인 시험만 부릅니다(명세가 남기라고 함).

## B7k
- 커밋: `6881f410`
- 재확인: `classify_changed_paths` 일대의 이름은 정의, 해당 시험, PLAN_62 계획 줄, `domain/ops/repo_paths.py` 머리말 외에 참조가 없었고 `.github/workflows` 호출도 없었습니다.
- 지운 것: `src/infrastructure/deploy/auto_deploy.py` 전체(`classify_changed_paths`, `DeployMode`, `DeployDecision`, `_is_manual`, 경로 분류 상수 4개), 시험 파일 `test/unit/deploy/test_conditional_deploy_classifier.py`(13개, 보안 표시 0개, `[[슬러그]]` 인용 0).
- 남긴 것: `domain/ops/repo_paths.py` 는 `domain/ops/remediation.py` 가 계속 쓰므로 남기고 머리말 표에서 지운 사용처만 표시했습니다.
- 문서: 제거 표기 `PLAN_62_production_platform_v2.md` 650, 654행(체크된 `[x]` 줄이라 체크는 그대로 두고 표기만 덧붙임), `.infra/spec.md` W10 제목과 825행.
- 센서 변경 없음 (RED 단계 생략).
- 실행한 명령과 결과: `ruff check`, `ruff format --check` 통과, `mypy` 전체 700 files 이슈 없음, 센서 17개 파일과 `test/unit/deploy`, `test_app.py`, `test_deploy_surface.py`, `test/unit/domain`: 2086 passed, 2 failed(기준선 실패 2건), 2 skipped.
- 유지로 바뀐 항목: 없음. 남은 문제: 없음.

## B7l
- 커밋: `4fdc1af6`
- RED: `test/unit/deploy/test_deploy_contract_reach.py` 의 `UNWIRED` 에서 이름 3개를 먼저 지우고 실행해 `test_unwired_deploy_contracts_stay_registered_until_they_are_wired` 가 실패(1 failed, 2 passed)하는 것을 확인한 뒤 함수를 지웠습니다.
- 지운 것: `deploy/contracts.py` 의 `OutboxRelay`, `DeployGate`, `deploy_allowed`, `discord_is_notify_only`, `webhook_secret_env_only`. 나머지 계약 함수와 manifest 시험은 남겼습니다.
- 지운 시험(보안 표시 0개): `test_ci_contract.py` 파일째(3개), `test_tick_driver.py` 의 `test_outbox_no_duplicate_dispatch_on_reclaim` 1개와 `OutboxRelay` import.
- 문서: `TESTING.md` Phase 3, 5행에서 삭제한 시험 경로를 빼고 삭제 사실을 적었습니다(경로 존재 센서). `PLAN_34_production_runtime_deployment.md` 479, 481행 표기, `PLAN_44_test_triage.md` A9 목록 뒤에 개정 문단 1개(P2-Q5).
- 실행한 명령과 결과: `ruff check`, `ruff format --check` 통과, `mypy` 전체 700 files 이슈 없음, 센서 17개 파일과 `test/unit/deploy`, `test_app.py`, `test_deploy_surface.py`: 560 passed, 2 failed(기준선 실패 2건), 2 skipped. PG(55468) `test_tick_driver.py`, `test_graceful_drain.py`: 6 passed.
- 유지로 바뀐 항목: 없음. 남은 문제: 없음.

## B7m
- 커밋: `f67a3979`
- RED 대용: 어댑터를 먼저 지운 상태에서 ARCH-4 센서가 `StandardRevisionReviewPort` 를 새 위반으로 잡는 것(1 failed, 10 passed)을 확인했습니다. 구현은 있으므로(`document_revisions.py` 의 `_RevisionTransaction.open_reviews`) 등재하지 않고 명세대로 `if TYPE_CHECKING:` 적합 확인 함수를 `_RevisionTransaction` 옆에 두었습니다. 이 확인이 공허하지 않음을 뮤테이션으로 확인했습니다(`open_reviews` 이름을 임시로 바꾸자 mypy 가 2건을 냈고 되돌린 뒤 0건).
- 지운 것: `declaration_distributions.py` 의 `PostgresStandardRevisionReviews`, `_INSERT_REVIEW`, 쓰지 않게 된 import 2개와 모듈 머리말 정정. 시험 파일 `test/integration/test_standard_revision_review.py`(5개, 보안 표시 0개). 같은 보증(변경된 인용만 지목, 반복 실행 수렴)은 운영 구현을 재는 `test_document_revision_lifecycle_pg.py` 의 `test_revision_only_flags_changed_cited_page_and_repeated_worker_is_quiet` 가 잽니다.
- 옮긴 것: 보조 `_plan`, `_item` 을 `test_document_revision_lifecycle_pg.py` 로 옮겼습니다(그 파일이 유일한 사용처).
- 문서: `docs/release/plan66/tasks/T1_document_revision_recheck.md` 57, 100행에 제거 표기와 운영 구현이 `_RevisionTransaction` 이라는 사실을 적었습니다.
- 실행한 명령과 결과: `ruff check`, `ruff format --check` 통과, `mypy` 전체 700 files 이슈 없음, 센서 17개 파일과 `test/unit/domain`: 1647 passed, 2 failed(기준선 실패 2건), 2 skipped. PG(55468) `test_document_revision_lifecycle_pg.py`, `test_declaration_inbox_pg.py`, `test_declaration_distribution_authority.py`: 40 passed.
- 유지로 바뀐 항목: 없음. 남은 문제: 없음.

## B7n
- 커밋: `c2a942d4`
- 확인(RED 대용): 어댑터만 먼저 지운 상태에서 ARCH-4 센서가 `InFlightSessionPort` 를 새 위반으로 잡는 것(1 failed, 10 passed)을 확인한 뒤 포트를 지웠습니다. `test_runtime_contracts.py` 의 이름 확인만 먼저 지우는 것은 실패하지 않아(47 passed) RED 로 쓸 수 없었습니다. 센서 사전은 바꾸지 않았습니다.
- 지운 것: `persistence/operation_session_versions.py` 의 `PostgresInFlightSessions`, `_CANCEL`, `ConnFactory` 와 쓰지 않게 된 import 2개. `ports/work_plan.py` 의 `InFlightSessionPort`, `ports/__init__.py` 의 import 와 `__all__` 항목. `test_runtime_contracts.py` 의 이름 확인과 `cancel_open_sessions` 메서드 확인. 보안 표시 0개.
- 남긴 것: `_OPEN_LIFECYCLES` 는 `capture_session_impacts` 가 써서 남겼습니다(처음에 연쇄 삭제로 잘못 지웠다가 ruff F821 로 발견해 복원).
- 문서: `PLAN_66` 532행 개정 문단에 어댑터와 포트 삭제 사실을 덧붙였습니다.
- 실행한 명령과 결과: `ruff check`, `ruff format --check` 통과, `mypy` 전체 700 files 이슈 없음, 센서 17개 파일과 `test/unit/domain`, `test/unit/runtime`: 1836 passed, 2 failed(기준선 실패 2건), 3 skipped. PG(55468) `test_hq_replacement_publication_binding_pg.py`, `test_hq_session_switch_cases_pg.py`, `test_hq_session_switch_pg.py`: 43 passed.
- 유지로 바뀐 항목: 없음. 남은 문제: `DeclarationDistributionPort` 의 `record`, `known_targets`(고아 정리에서 판단).

## B7p
- 커밋: 없음 (이미 없음)
- 확인: `src/infrastructure/runtime/id_gen.py` 와 `test/unit/runtime/test_id_gen_port_adapter.py` 는 C6 이 `IdGen` 포트, `UuidIdGen`, `propose_write` 와 함께 이미 지웠습니다(`ls` 로 부재 확인). `git grep -nw UuidIdGen IdGen` 결과는 계획 문서의 제거 표기(`PLAN_64:237`, SPEC·PLAN_01·PLAN_27 의 개정 문단)와 센서 `test_declared_surface_has_a_runtime_path.py` 의 설명 주석뿐입니다. 문서 제거 표기도 이미 있어 추가로 고칠 것이 없습니다.
- 유지로 바뀐 항목: 없음. 남은 문제: 없음.

## 고아 정리
- 커밋: `2bebafb3`
- 방법: 항목마다 `git grep -nw` 로 `src`, `test`, `scripts`, `web`, `e2e` 의 참조를 다시 찾아, 정의, 재수출, 자기 시험, 계약 시험의 이름 확인 외에 참조가 없는 것만 지웠습니다. 센서 사전은 바꾸지 않았습니다(아래 Actor 값 객체만 센서가 새로 잡아 같은 커밋에서 처리).
- 지운 것
  - `ReviewJob`(`ports/eval_automation.py`): 재수출, `test_runtime_contracts.py` 의 이름·dataclass·필드·`policy_snapshot_ref` 타입 확인(SideEffectJob 확인은 남김). 계약 문서 개정 문단: 제품 SPEC, PLAN_27(4.5 뒤와 Task 6 Step 3 뒤 2곳), PLAN_28. `TESTING.md` 계약 표와 `TECH_SPEC.md` ports 표(eval_automation 9에서 8, 합계 70에서 69) 수정.
  - `domain/errors.ExecutorRequired`: 정의와 `__all__` 만 남아 있었습니다. PLAN_38 app-3 줄, `PLAN_44_agent_layer_removal.md` 758행 제거 표기.
  - `DeclarationDistributionPort.known_targets`, `PostgresDeclarationDistributions.known_targets`, `_KNOWN_TARGETS`, 계약 시험의 확인 1개. `record` 는 PG 시험 5곳이 어댑터로 부르고 `mark_reached` 는 `declaration_inbox.py` 가 쓰므로 남겼습니다.
  - `BillingPeriodChargeInput.to_recurring_charge_kwargs`: 호출처는 domain 시험 한 곳뿐이었고, 그 시험의 dict 단언을 같은 6개 필드의 직접 단언으로 바꿔 보증을 유지했습니다.
  - `ActorScopeViolationError`(`domain/agents/errors.py`): 정의만 남아 있었습니다.
  - `StoreOsContext.actor`: 운영 읽기 0. `test_runtime_actor.py`(3개)를 지우고 불변성 보증은 `store_id` 로 `test_namespaces.py` 의 `TestStoreOsContextIsImmutable` 로 옮겼습니다.
  - `Actor` 값 객체(`domain/agents/value_objects/actor.py`, 명세 밖의 연쇄): 위 필드가 사라지면서 소비자가 없어졌고, `test_donor_reachability.py::test_unreachable_donor_modules_match_the_intended_list` 가 '의도 목록에 없는 미도달 모듈'로 잡았습니다(1 failed). 등재하지 않고 같은 커밋에서 지웠으며, `test_actor.py` 의 `TestActor` 클래스(4개)를 함께 지웠습니다.
- 보안 표시 시험 삭제: 없음.
- 유지로 바뀐 항목: 없음. 지우지 않은 연쇄 후보는 아래 '사람이 판단할 항목'에 적었습니다.
- 실행한 명령과 결과: `ruff check src test`, `ruff format --check src test` 통과(1837 files), `mypy` 전체 699 files 이슈 없음, 센서 17개 파일과 `test/unit/domain`, `test/unit/billing`, `test/unit/agents`, `test/integration/agents`: 2620 passed, 2 failed(기준선 실패 2건), 20 skipped(PG 환경 변수 없음). PG(55468) `test/integration/agents`, `test/unit/agents`: 978 passed, 2 skipped. `test_work_plan_gate_visibility_pg.py`, `test_hq_publication_integrity_pg.py`, `test_billing_policy_pg.py`, `test/unit/billing`: 56 passed.

## 종합 시험 결과
- 실행: `PYTHONUTF8=1 uv run --frozen --no-sync pytest test/harness test/unit test/security`(PG 환경 변수 없음, 마지막 커밋 `2bebafb3` 기준). 결과 3 failed, 7551 passed, 125 skipped, 소요 6분 18초. 이전 실행(PD1 마지막, 7649 passed)보다 98개 줄었고 이는 이번 묶음이 지운 시험 수와 맞습니다.
- 실패 3건은 모두 기준선 실패입니다: `test_env_key_parity::test_src_env_reads_are_documented_in_env_example`(`MANAGER_RESPONSIBILITIES_ENABLED` 미문서, 이번 묶음이 키를 더하거나 빼도 같은 한 키), `test_security_gate_scope::test_the_baseline_has_not_drifted_far_behind_reality`(P2-Q1 에 따라 상수는 고치지 않음), `test_tracked_binary_assets_stay_bounded::test_tracked_binary_assets_do_not_grow_past_the_frozen_ceiling`. 이번 묶음이 새로 만든 실패는 0건입니다. skipped 125건은 PD1 종합 실행과 같은 수입니다.
- 정적 확인: `uv run ruff check src test scripts` 통과, `ruff format --check src test scripts` 1893 files already formatted, `uv run mypy` 699 source files 이슈 없음.
- 커밋 12개(실행 순서): P-b `0fa0aa6a`, B6i `bc5b4352`, B7e `146e3925`, B7f `3d7debb9`, B7g `ccbea56d`, B7h `1211e08d`, B7i `8ffe7625`, B7k `6881f410`, B7l `4fdc1af6`, B7m `f67a3979`, B7n `c2a942d4`, 고아 정리 `2bebafb3`. B7p 는 이미 없음(커밋 없음). 되돌린 묶음은 없습니다.
- 보안 표시 시험 삭제 기록(P2-Q1): B7i 11함수(수집 15건). `test_kakao_channel_policy.py` 6개(`test_non_pilot_topic_is_refused_before_send_is_even_attempted`, `test_a_message_without_a_topic_cannot_use_kakao`, `test_the_former_pilot_topic_is_now_refused_too`, `test_the_gate_does_not_leak_the_api_key`, `test_a_non_kakao_channel_is_not_this_driver_s_business`, `test_the_kakao_driver_still_has_no_production_wiring`), `test_kakao_template_injection.py` 5개(`test_unapproved_template_rejected`, `test_approved_template_renders_sanitized_params`, `test_param_injection_chars_rejected`, `test_render_rejects_injection_in_params`, `test_api_key_never_exposed`). 나머지 묶음은 보안 표시 시험 삭제가 없습니다. `test_security_gate_scope.py` 기준선 상수는 고치지 않았으므로 C14(S8) 재동결에서 PC, PD1, PD2 의 삭제를 모두 반영해 다시 측정해야 합니다.
- 센서 현재값: use case 모듈 수와 REG 사전은 이번에 바뀌지 않았습니다. 새로 건드린 센서는 `test_deploy_contract_reach.py` 의 `UNWIRED`(8개에서 5개), `test_excluded_scope.py`(시험 1개 삭제), `docs/agents/memory-index.md` 인용 수(`red-gate-hides-defects` 56에서 55, 총 871에서 870)입니다.
- 사용한 PG 시험 실행(55468, 한 번에 한 프로세스): B7f 19, B7l 6, B7m 40, B7n 43, 고아 정리 978과 56. 모두 통과했습니다.

## 사람이 판단할 항목
1. 제품 SPEC 의 `law_ref_fetch`(법제처 조문 조회 도구) 설명(620, 1051, 1102행)에는 B6h 가 `LawRefDriver` 를 지운 사실의 개정 문단이 없습니다. B6h 커밋에서 빠졌고 이번 묶음에서는 건드리지 않았습니다. 운영 법령 수집은 `drivers/law.py` 의 `LawDriver` 입니다.
2. `.env.example` 에서 `DATA_GO_KR_API_KEY`, `TOSSPLACE_ACCESS_TOKEN`, `CODEF_ACCESS_TOKEN`, `NTS_SERVICE_KEY` 와 설명 주석을 지웠습니다(B7e, B7f, B7g). a2 명세 2.8 은 '권장, 사용자 판단'이라고 적었고 dg 명세 C-04 는 '코드가 지워지는 커밋에서 함께 지운다'고 적어 후자를 따랐습니다. 되돌리려면 해당 커밋의 `.env.example` 변경만 되돌리면 됩니다. `e2e/qa/harness.ts` 의 `BLOCKED_ENV` 항목은 방어용 차단 목록이라 남겼습니다.
3. 연쇄로 남은 후보(지우지 않음). (a) `DriverRequest.exact_json_numbers`(`drivers/base.py`, `credential_transport.py`)와 POST method/body 옵션은 만드는 드라이버(POS, CODEF, 국세청)가 모두 사라졌으나 범용 전송 옵션이라 남겼습니다. 이 옵션을 직접 재던 시험(`test_pos_sales_transport_precision.py`)은 B7f 로 사라졌습니다. (b) 도메인 `require_channel_allowed`, `KAKAO_CHANNEL` 은 `src/` 호출자가 0이나 도메인 시험이 고정합니다(명세가 남기라고 함). (c) `Actor` 값 객체를 지운 뒤 `ActorRole`, `Autonomy`, `AutonomyDecision`, `ExecutionKind`, `ActorId`(`domain/agents/value_objects/`)는 `src/` 소비자가 0이고 `test_actor.py` 의 자기 시험만 남았습니다. (d) `BusinessRegistrationCheck`(`driver_data.py`)는 국세청 드라이버가 사라져 `src/` 소비자가 0이고 계약 sentinel 만 확인합니다(PLAN_48 D5 존치 결정).
4. B7m: 지운 재승인 대기 어댑터의 시험 5개가 재던 보증 중 '다른 테넌트의 인용은 지목하지 않는다'(`test_another_tenants_citation_is_not_flagged`)에 대응하는 시험을 운영 구현 쪽(`test_document_revision_lifecycle_pg.py`)에서 찾지 못했습니다. 같은 파일의 시험이 '변경된 인용 쪽만 지목'과 '반복 실행 수렴'을 재고, 다른 테넌트에 대해서는 문서 첨부 거부(154~158행)와 원문 열람 격리(377~382행)를 잽니다. 그러나 두 번째 테넌트가 같은 문서·쪽을 인용하는 상황에서 그 항목이 재승인 대기로 올라오지 않는지(운영 쿼리 `spans_for_documents` 의 `tenant_id` 조건)를 직접 재는 시험은 찾지 못했습니다. 필요하면 운영 구현 기준으로 새로 만들어야 합니다.
5. B7n 이후 `DeclarationDistributionPort.record` 는 `src/` 호출자가 없고 PG 시험 5곳만 어댑터로 부릅니다(`mark_reached` 는 `declaration_inbox.py` 가 씀). 명세대로 남겼습니다.
6. C11 이 남긴 '사라진 권한 시험의 대체' 항목(역할 거부, 타 테넌트 거부 등을 `work_plan_authoring.py` 경로에서 재는 시험)은 이번 묶음에서도 새로 만들지 않았습니다.
7. P-a 에서 발견한 `AgeOKFAdapter._injection_policy` 의 비해시 값 `TypeError` 와 B6b (b)부(`decrypt_at_rest`, `read_source_document`), B5 `PolicyProviderPort` 시그니처 불일치, B6c 의 `init_chat_model` 직접 호출 금지 센서 부재는 PD1 기록의 항목 그대로 남아 있습니다.
