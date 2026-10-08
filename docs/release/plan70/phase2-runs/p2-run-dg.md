# PLAN_70 Phase 2 실행 기록: 플래그·scripts·시험 지원 (DG)

상태: 완료 (묶음 1~9와 고아 정리 2 모두 커밋함, 묶음 10은 P2-Q10에 따라 하지 않음)

## 절 목록

- 묶음 1: 완료 (`4030a0c5`)
- 묶음 2: 완료 (`2503c739`)
- 묶음 3: 완료 (`b34d78dc`)
- 묶음 4: 완료 (`fa8b8c38`)
- 묶음 5: 완료 (`c8456644`)
- 묶음 6: 완료 (`80104042`)
- 묶음 7: 완료 (`39cb3b47`)
- 묶음 8: 완료 (`58024d95`)
- 묶음 9: 완료 (`2c06ec23`)
- 고아 정리 2: 완료 (`45829abd`)
- 종합 시험 결과: 완료 (3 failed 기준선, 7527 passed)
- 항목별 처리 요약, 후속: 완료

## 묶음 1 (명세 1.1, 1.3)
- 커밋: `4030a0c5`
- 재확인: 6개 이름(`INNER_AGENT_MAX_TOOL_CALLS`, `DEEP_AGENT_MAX_TOOL_CALLS`, `KP_GRAPH_STORAGE`, `KP_EMBEDDING_ENDPOINT`, `KP_RERANK_ENDPOINT`, `KP_PARSER_BACKEND`)을 `git grep`으로 다시 찾았습니다. `src`, `scripts`, `web`, `deploy`, `infra`, `.github`에는 읽는 곳이 없었고, 남은 언급은 `.env.example`, `backend-deploy.yml`의 `INNER_AGENT_MAX_TOOL_CALLS`, 센서 등재, `PLAN_64` 문장뿐이었습니다. 1.3(확신 낮음)은 이 재검색 결과 참조가 없어 지웠습니다.
- 지운 것: `.env.example`의 6개 키 줄과 `KP_*` 3개 앞 설명 주석 3줄. `backend-deploy.yml` 798행 `runtime_env`에서 `|INNER_AGENT_MAX_TOOL_CALLS=3`만 지웠고 `INNER_AGENT_MAX_TURNS=4`는 남은 것을 확인했습니다.
- 옮긴 것: `DEEP_AGENT_MAX_MODEL_CALLS` 정정 주석 3줄이 `DEEP_AGENT_MAX_TOOL_CALLS` 줄이 사라지면 엉뚱한 키 앞에 걸리게 되어 `MAX_MODEL_CALLS` 줄 위로 옮겼습니다.
- 고친 센서: `test/harness/test_env_key_parity.py`의 `_DEAD_DOCUMENTED_KEYS_AWAITING_HUMAN_DECISION`을 빈 `set[str]`로 바꾸고 docstring을 고쳤습니다. 집합은 다음 고아 키를 위해 남겼습니다.
- 문서: `PLAN_64_agent_ready_remediation.md` 285행 끝에 제거 표기를 덧붙였습니다.
- RED: 센서 등재를 비우고 워크플로 키만 지운 상태에서 `test_no_new_documented_key_goes_unread`가 6개 키를 모두 고아로 보고하며 실패했습니다. 그 뒤 `.env.example`을 고쳐 해소했습니다.
- 실행한 명령과 결과: `ruff check`, `ruff format --check` 통과(E501 한 건을 고침), `mypy` 699 files 이슈 없음, `pytest test/harness/test_env_key_parity.py test/unit/deploy/test_backend_deploy_workflow.py test/unit/deploy/test_github_variable_coverage.py` 46 passed, 1 failed. 실패 1건은 기준선인 `test_src_env_reads_are_documented_in_env_example`이고 메시지는 `MANAGER_RESPONSIBILITIES_ENABLED` 하나뿐입니다.
- 보류 유지: 1.2(`SOFT_MEMORY_RETENTION_MAX_AGE_SECONDS`), 1.4(`STOREOS_RUN_CHECKPOINTER_SETUP`, D-33). 보안 표시 시험 삭제 0개.
- 유지로 바뀐 항목: 없음. 남은 문제: 없음.

## 묶음 2 (명세 1.6)
- 커밋: `2503c739`
- 재확인: `PROACTIVE_ALLOW_TENANT_WIDE`는 `src/infrastructure/composition/runtime.py`의 읽기 한 곳, `.env.example`, `PLAN_64` 설계 기록뿐이었습니다. `allow_tenant_wide` 매개변수를 넘기는 곳은 시험뿐이고, 워커 기본값은 `False`입니다(`create_automation_run.py:153`).
- 지운 것: `runtime.py`의 `allow_tenant_wide=` 키워드와 위 주석 2줄, `.env.example`의 `PROACTIVE_ALLOW_TENANT_WIDE` 줄.
- 유지: 게이트 매개변수(`run_factory.py`, `create_automation_run.py`)와 이를 True/False로 넘기는 시험은 그대로 둡니다. `PLAN_64` 설계 기록 문장도 고치지 않았습니다.
- 센서 변경 없음. RED는 `runtime.py` 읽기만 먼저 지운 상태에서 `test_no_new_documented_key_goes_unread`가 이 키를 고아로 보고하며 실패하는 것으로 확인한 뒤 `.env.example`을 고쳤습니다.
- 실행한 명령과 결과: `ruff check`, `ruff format --check`(`runtime.py`) 통과, `mypy` 699 files 이슈 없음. `pytest test/unit/application/test_create_automation_run.py test/harness/test_env_key_parity.py` 29 passed, 1 failed(기준선 실패 1건, 메시지는 `MANAGER_RESPONSIBILITIES_ENABLED` 하나뿐). `pytest test/harness/test_documented_defaults_match_the_code.py test/unit/test_composition.py test/security` 559 passed, 122 skipped(PG 환경 변수 없음). PG(55468) `test_automation_creates_a_bound_run_pg.py`, `test_automation_to_graph_run_pg.py` 14 passed.
- 보안 표시 시험 삭제 0개. 유지로 바뀐 항목: 없음. 남은 문제: 없음.

## 묶음 3 (명세 1.5)
- 커밋: `b34d78dc`
- 재확인: 커넥터 플래그 7개 이름과 `PLAN40_CONNECTOR_FLAGS`, `PLAN40_ENABLED_CONNECTOR_FLAGS`를 `git grep`으로 다시 찾았습니다. 소비하는 코드는 없었고 어휘, 합집합, 배포 렌더러, 웹 목록, 배포 정의 3종, 시험, 문서에만 있었습니다.
- 지운 것: `feature_flags.py`의 `PLAN40_CONNECTOR_FLAGS`와 합집합 2곳과 `__all__` 항목. `plan40_deploy_env.py`의 `connectors` 인자, `CONNECTOR_ENV_VAR`, 두 번째 변수 읽기, `_select`의 `tier`·`foreign` 분기. `backend-deploy.yml`의 job env 한 줄과 필수 변수 목록 항목. `bootstrap-production.sh`의 허용 목록, 필수 목록, 형식 검사(반복문을 단일 검사로 바꿈), 발행 here-doc 줄. `production.env.example`의 변수와 설명. `emit_github_variables.py`의 UNDERIVABLE 항목. `web/lib/feature-flags.ts`의 7줄과 주석. `.env.example`의 7줄(머리 주석도 고침).
- 지운 시험 함수 4개: `test_no_outbound_connector_is_open_in_the_reviewed_posture`, `test_a_connector_cannot_ride_in_the_product_list`, `test_a_product_flag_cannot_ride_in_the_connector_list`, `test_connector_flags_stay_off`. 보안 표시 시험은 없습니다.
- 옮긴 것: `test_connector_flags_stay_off`의 제품 플래그 반복문을 `test_every_product_flag_is_on_locally`로 옮겼습니다.
- 새 시험: `test_a_retired_connector_flag_name_is_unknown`, `test_flag_snapshot_is_fail_closed_and_ignores_retired_connector_names`, 웹 '폐기한 커넥터 플래그 이름은 어휘 밖이다'.
- 고친 센서·시험: `test_plan40_flag_deploy_wiring.py`, `test_plan40_feature_flags.py`, `test_gcp_production_bootstrap.py`, `test_local_dev_api_guard.py`, `test_plan40_connector_boundaries.py`(`WRITE_FLAGS`와 `.env.example` 기본값 단언만 지우고 함수 이름은 `readiness_manifest.json`의 `test_id`가 가리키므로 유지), `web/lib/feature-flags.test.ts`.
- 문서: `PLAN_49` M6.1 변수 행, `REMAINING_WORK_20260906.md`의 ext-flag-1과 web-wire-3 제목 줄에 제거 표기를 덧붙였습니다. `PLAN_40` 채택 기록과 과거 감사 문서는 고치지 않았습니다.
- RED: 시험을 목표 상태로 먼저 고친 뒤 파이썬 15개 실패(wiring 13, feature_flags 1, gcp bootstrap 1)와 vitest 2개 실패를 확인하고 코드를 고쳤습니다.
- 실행한 명령과 결과: `ruff check`, `ruff format --check`(바꾼 py 8개) 통과, `mypy` 699 files 이슈 없음, `bash -n deploy/gcp/bootstrap-production.sh` 통과. `pytest test/unit/deploy test/readiness` 473 passed. 묶음 시험 8개 파일 94 passed, 1 failed(기준선 실패 1건, 메시지는 `MANAGER_RESPONSIBILITIES_ENABLED` 하나뿐). 경로·도달성 센서 6개 파일 52 passed, 2 skipped. `vitest run lib/feature-flags.test.ts` 10 passed. `pnpm run typecheck` 오류 0, `pnpm --dir web lint` 오류 0(경고 33건은 기존).
- 확인 명령의 `git grep`(문서 제외) 결과는 0건이 아니라 4건입니다. `plan40_deploy_env.py` 머리말의 폐기 설명 1건과 새 시험의 '남아 있지 않다' 단언 3건이며 모두 의도한 것입니다.
- GitHub 환경 변수 `PLAN40_ENABLED_CONNECTOR_FLAGS`의 값은 레포 밖이라 건드리지 않았습니다. 코드가 필수 목록에서 뺐으므로 남아 있어도 배포를 막지 않습니다.
- 유지로 바뀐 항목: 없음. 남은 문제: 없음.

## 묶음 4 (명세 5.1, 5.2, 5.3)
- 커밋: `fa8b8c38`
- 재확인: `PRODUCT_SURFACES`, `NARROW_EXTRA_SURFACES`, `NARROW_WIDTHS`, `DEMO_STORES`, `returnToStaffInspectionList`를 `git grep -w`로 다시 찾았습니다. 앞 세 이름이 든 `e2e/fixtures/surfaces.ts`는 웹 묶음 W1이 이미 지워서 **이미 없음**입니다(5.1은 별도 작업 없음). 나머지 둘은 정의 한 곳 외에 참조가 없었습니다.
- 지운 것: `e2e/demo/harness.ts`의 `DEMO_STORES`와 설명 주석, 뒤 빈 줄. `e2e/hq/hq03-execution-steps.ts`의 `returnToStaffInspectionList` 함수 5줄.
- 센서 변경 없음(RED 단계 생략). 보안 표시 시험 삭제 0개.
- 실행한 명령과 결과: `pnpm run typecheck:e2e` 오류 0. `pytest test/harness/test_operation_authoring_surface_gap.py test/unit/test_live_e2e_harness_contract.py` 45 passed. `git grep -w`로 5개 이름을 문서와 `archive/reference`를 빼고 찾으면 0건입니다.
- 유지로 바뀐 항목: 없음. 남은 문제: 없음.

## 묶음 5 (명세 5.4, 5.5)
- 커밋: `c8456644`
- 재확인: `PACKAGE_PREFIX`, `composition_relative_paths`를 `git grep -w`로 다시 찾았습니다. 정의 한 곳 외에 참조가 없었습니다. 이 모듈을 import하는 시험 17개 파일은 다른 함수만 가져옵니다.
- 지운 것: `test/support/composition_source.py`의 `PACKAGE_PREFIX` 상수와 주석, `composition_relative_paths` 함수. `PACKAGE`, `ROOT`, `composition_files`의 최소 3개 검사는 그대로입니다.
- 센서 변경 없음(RED 단계 생략). 보안 표시 시험 삭제 0개.
- 실행한 명령과 결과: `ruff check`, `ruff format --check` 통과, `mypy` 699 files 이슈 없음. `pytest test/harness/test_agent_container_wiring.py test_agent_run_producer_wiring.py test_readiness_gate_reachability.py test_legacy_inventory.py` 38 passed, 2 skipped. `composition_source`를 import하는 시험 17개 파일 136 passed, 2 skipped.
- 유지로 바뀐 항목: 없음. 남은 문제: 없음.

## 묶음 6 (명세 6.1, 8.6)
- 커밋: `80104042`
- 재확인: `capture_surface`, `terraform_gate`를 `git grep`으로 다시 찾았습니다. 자기 머리말, `scripts/README.md`, 계획 문서 외 참조는 없었고 `package.json`, 워크플로, Dockerfile, `infra`, `test`, `e2e`에는 0건이었습니다. `infra-drift.yml`의 `validate` 잡이 `terraform_gate.sh`와 같은 검사(fmt, 모듈별 init·validate, prod 환경 validate)를 실행하는 것을 다시 확인했습니다.
- 지운 것: `scripts/dev/capture_surface.mjs`, `scripts/checks/terraform_gate.sh`.
- 고친 문서: `scripts/README.md` dev/ 절 개수 (4)에서 (3)으로, `capture_surface.mjs` 행 삭제. `PLAN_62_production_platform_v2.md`의 `terraform_gate.sh` 3곳(산출물 1, 게이트 2) 끝에 제거 표기와 대체 잡 이름을 덧붙였습니다. `REMAINING_WORK_20260906.md` 495행은 `ls` 출력 인용이라 고치지 않았습니다.
- 센서 변경 없음(RED 단계 생략). 보안 표시 시험 삭제 0개.
- 실행한 명령과 결과: `pytest test/harness/test_scripts_are_runnable.py test/unit/deploy/test_terraform_layout.py test_infra_drift_gate.py test/harness/test_entry_points_cite_paths_that_exist.py test_merge_gate_claims_match_reality.py test_testing_md_paths_exist.py` 68 passed. `git grep`(문서, `archive/reference` 제외) 0건. Python 변경이 없어 ruff와 mypy는 실행하지 않았습니다.
- 유지로 바뀐 항목: 없음. 남은 문제: 없음.

## 묶음 7 (명세 6.3, 확신 낮음)
- 커밋: `39cb3b47`
- 재확인: `tenant_a`, `tenant_b`, `fake_state_repo`는 흔한 이름이라 `git grep`으로는 히트가 많았습니다. 그래서 `test/` 전체를 AST로 훑어 함수 인자, `usefixtures`, `getfixturevalue`, `parametrize`로 소비하는 곳을 찾았습니다. 소비자는 `test/harness/test_harness_selfcheck.py`의 시험 2개(`test_fixtures_wire`, `test_tenant_isolation_invariant`)뿐이었습니다. `conftest.py`의 `seed_tenants` 딕셔너리 키 `tenant_a`, `tenant_b`는 이름만 같은 다른 값입니다. 참조가 없어 지웠습니다.
- 지운 것: `test/conftest.py`의 fixture 3개와 쓰지 않게 된 `InMemoryStateRepository` import.
- 고친 센서: `test_harness_selfcheck.py`의 시험 2개를 지역 값으로 바꿨습니다. `test_fixtures_wire`는 `actor.tenant_id` 단언을 하나 더했고, `fake_state_repo`의 `isinstance` 단언은 지웠습니다(새 객체의 `isinstance`는 항상 참이고 `InMemoryStateRepository`는 격리 시험이 계속 씁니다). 불변식 단언은 그대로입니다. 센서가 약해졌는지 사람이 한 번 볼 곳입니다.
- RED는 성립하지 않았습니다(고친 시험이 변경 전후 모두 통과하는 리팩터링).
- 실행한 명령과 결과: `ruff check`, `ruff format --check` 통과, `mypy` 699 files 이슈 없음, `pytest test/harness/test_harness_selfcheck.py` 9 passed, `pytest test/harness` 전체 713 passed, 3 failed(기준선 실패 3건), 2 skipped.
- 보안 표시 시험 삭제 0개. 유지로 바뀐 항목: 없음. 남은 문제: 없음.

## 묶음 8 (명세 4.1, 조건부 4.2·4.3)
- 커밋: `58024d95`
- 재확인: `src/application/agents/dtos/__init__.py`는 0바이트 파일이고 같은 디렉터리에 다른 파일이 없었습니다. `agents/dtos`, `agents.dtos`를 `git grep`으로 다시 찾으면 센서 `_PACKAGE_MARKERS` 한 줄뿐이었습니다.
- 조건부 4.2 `src/application/tools/__init__.py`: **이미 없음**. 멤버 `commit.py`, `propose.py`를 지운 C6 커밋 `20cc0c8d`가 함께 지웠습니다. 조건부 4.3 `src/domain/events/__init__.py`: **이미 없음**. C5 커밋 `296412ff`가 이벤트 3모듈과 함께 지웠습니다. 두 항목 모두 `git ls-files`에 남은 파일이 없습니다.
- 지운 것: `src/application/agents/dtos/__init__.py`. 고친 센서: `test/harness/test_donor_reachability.py`의 `_PACKAGE_MARKERS`에서 `src.application.agents.dtos.__init__` 한 줄.
- RED: 등재 줄만 먼저 지우고 파일을 남긴 상태에서 `test_unreachable_donor_modules_match_the_intended_list`가 실패하는 것을 확인했습니다.
- 실행한 명령과 결과: `ruff check`(센서와 `src/application`), `ruff format --check`(센서) 통과, `mypy` 698 files 이슈 없음. `pytest test_donor_reachability.py test_clean_arch_boundaries.py test_declared_surface_has_a_runtime_path.py test_legacy_inventory.py` 44 passed, 2 skipped.
- 참고: 로컬에 `dtos/__pycache__`만 남은 디렉터리가 있습니다. 추적되지 않는 캐시라서 지우지 않았습니다(명세도 지울 대상이 아니라고 적었습니다).
- 보안 표시 시험 삭제 0개. 유지로 바뀐 항목: 없음. 남은 문제: 없음.

## 묶음 9 (명세 8.5, 확신 낮음)
- 커밋: `2c06ec23`
- 재확인: `qa_collect_artifacts`를 `git grep`으로 다시 찾았습니다. 실행 경로(`package.json`, 워크플로, Dockerfile, `test/`, Python import)에는 0건이고, 언급은 `scripts/README.md` 색인, `e2e/qa` 주석 2곳, 과거 QA 문서(`docs/qa/matrix-frontend.md`, `report-20260824.md`)뿐이었습니다. 이 도구가 쓰던 `docs/qa/screen-states.json`, `a11y-findings.json`을 읽는 코드나 센서도 없습니다. 실행 경로 참조가 없어 지웠습니다.
- 지운 것: `scripts/e2e/qa_collect_artifacts.py`.
- 고친 것: `scripts/README.md` e2e/ 절 개수 (5)에서 (4)로와 행 삭제. `e2e/qa/a11y/axe.spec.ts:68`, `e2e/qa/frontend/smoke.spec.ts:158`의 주석 문장을 '합산 도구는 폐기했다(2026-10, 필요하면 git 이력에서 복원)'로 바꿨습니다(동작 변화 없음). `docs/qa/*` 과거 보고는 고치지 않았습니다.
- 남은 문제(사람이 판단): 명세 11절 질문('`e2e:qa`를 다시 실행하는가')은 이 실행에서 확인하지 못했습니다. `e2e:qa`를 다시 돌려 요약이 필요해지면 git 이력에서 복원합니다. `e2e:qa`는 계속 테스트마다 관측 파일을 쓰지만 합산 수단이 없습니다.
- 센서 변경 없음(RED 단계 생략). 실행한 명령과 결과: `pnpm run typecheck:e2e` 오류 0, `pytest test/harness/test_scripts_are_runnable.py test_entry_points_cite_paths_that_exist.py test_merge_gate_claims_match_reality.py test/unit/test_live_e2e_harness_contract.py` 87 passed, `git grep`(문서, `archive/reference` 제외) 0건. Python 변경이 없어 ruff와 mypy는 실행하지 않았습니다.
- 보안 표시 시험 삭제 0개. 유지로 바뀐 항목: 없음.

## 고아 정리 2
- 커밋: `45829abd`
- 재확인: `ActorRole`, `Autonomy`, `AutonomyDecision`, `ExecutionKind`, `ActorId`를 `src`, `test`, `scripts`, `web`, `e2e`, 문서에서 `git grep -w`와 AST로 다시 찾았습니다. 정의(`enums.py`, `ids.py`)와 자기 시험(`test/unit/agents/domain/test_actor.py`) 외 참조가 없었습니다. 함수 인자, `usefixtures`, 재수출, `__all__` 소비도 없었습니다. `src/domain/value_objects/enums.py`의 `AutonomyLevel`, `Role`은 이름만 비슷한 다른 활성 타입이라 건드리지 않았습니다.
- 지운 것: `src/domain/agents/value_objects/enums.py`의 `ActorRole`, `ExecutionKind`, `AutonomyDecision`, `Autonomy`와 보조 상수 `_CAN_APPROVE`, `_AUTONOMY_POLICY`. `ids.py`의 `ActorId`. `test/unit/agents/domain/test_actor.py` 파일 전체(시험 22개: `TestActorId` 4, `TestActorRole` 5, `TestAutonomyPolicy` 13, parametrize 포함). 보안 표시 시험은 없습니다.
- 남긴 것: `enums.py`의 `JudgmentType`, `CriterionSource`, `Verdict`, `DispositionReason`, `DeliveryStatus`(운영 코드가 사용), `ids.py`의 `StoreId`, `CaseId`, `_validate`.
- 센서 사전 변경 없음: `enums.py`, `ids.py`는 다른 클래스가 운영 코드로 도달하므로 도달성 센서가 모듈 단위로 잡지 않았습니다. 계약 문서(SPEC, PLAN_27, PLAN_28, PLAN_44, PLAN_61)와 다른 계획 문서는 이 다섯 이름을 들지 않아 개정 문단이 필요 없었습니다.
- 발견: 삭제 파일을 스테이지하기 전에는 `test_memory_citations_resolve.py`가 추적 목록에 남은 삭제 파일을 읽으려다 5건 실패합니다. 삭제를 스테이지한 뒤 8 passed입니다(이 레포 센서의 동작이며 결함은 아닙니다). 이후 묶음에서도 삭제 파일이 있으면 스테이지 뒤에 이 센서를 실행해야 합니다.
- 연쇄 후보 확인: 이번 삭제로 새로 소비자가 없어진 이름은 찾지 못했습니다(`InvalidIdentifierError`, `_validate`는 `StoreId`, `CaseId`가 씁니다). 앞 고아 정리가 남긴 `DriverRequest.exact_json_numbers`(범용 전송 옵션), `require_channel_allowed`, `KAKAO_CHANNEL`, `BusinessRegistrationCheck`는 이 묶음 범위가 아니라 건드리지 않았습니다.
- 실행한 명령과 결과: `ruff check`(`src/domain`, `test/unit/agents`), `ruff format --check`(`src/domain/agents`, `test/unit/agents`) 통과(삭제 뒤 끝 빈 줄 한 줄을 `ruff format`으로 정리), `mypy` 697 files 이슈 없음. 센서 17개 파일과 `test/unit/domain`, `test/unit/agents`, `test/integration/agents`(PG 환경 변수 없음) 2582 passed, 7 failed(기준선 2건과 삭제 미스테이지 상태의 `test_memory_citations_resolve` 5건), 20 skipped. `test_memory_citations_resolve`는 스테이지 뒤 8 passed. PG(55468) `test/integration/agents`, `test/unit/agents`, `test/unit/domain` 2479 passed, 2 skipped.
- 유지로 바뀐 항목: 없음. 남은 문제: 없음.

## 종합 시험 결과
- 명령: `PYTHONUTF8=1 uv run --frozen --no-sync pytest test/harness test/unit test/security`(PG 환경 변수 없음, 마지막 커밋 `45829abd` 기준, 작업 트리에 추적 파일 변경 없음).
- 결과: 3 failed, 7527 passed, 125 skipped, 1 warning(371초). 실패 3건은 모두 기준선입니다.
  - `test/harness/test_env_key_parity.py::test_src_env_reads_are_documented_in_env_example`: 실패 메시지는 기준선과 같은 키 `MANAGER_RESPONSIBILITIES_ENABLED` 하나뿐입니다(`src`가 읽지만 `.env.example`에 없음). 이 실행이 다룬 env 키(묶음 1, 2, 3)가 만든 새 실패는 없습니다. 같은 파일의 나머지 시험(`test_no_new_documented_key_goes_unread`, `test_the_dead_key_register_does_not_outlive_the_problem`)은 통과합니다.
  - `test/harness/test_security_gate_scope.py::test_the_baseline_has_not_drifted_far_behind_reality`: 기준선 표류. 이 실행은 보안 표시 시험을 지우지 않았고 기준선 상수도 고치지 않았습니다.
  - `test/harness/test_tracked_binary_assets_stay_bounded.py::test_tracked_binary_assets_do_not_grow_past_the_frozen_ceiling`: 기준선.
- 이 실행에서 따로 실행한 확인: 묶음마다 바뀐 파일의 `ruff check`/`ruff format --check`, `mypy` 전체(Python 변경 묶음 1, 2, 3, 5, 7, 8과 고아 정리 2: 699, 699, 699, 699, 699, 698, 697 files 이슈 없음), 웹 변경 묶음 3의 `pnpm run typecheck`와 `pnpm --dir web lint`(오류 0), e2e 변경 묶음 4, 9의 `pnpm run typecheck:e2e`(오류 0), PG(55468) 시험 묶음 2(14 passed)와 고아 정리 2(2479 passed).
- 센서 사전 변경 요약: `test_env_key_parity.py`의 `_DEAD_DOCUMENTED_KEYS_AWAITING_HUMAN_DECISION`을 비움(묶음 1), `test_donor_reachability.py`의 `_PACKAGE_MARKERS` 한 줄 삭제(묶음 8). `test_security_gate_scope.py` 기준선 상수는 고치지 않았습니다(P2-Q1).

## 항목별 처리 요약
| 명세 항목 | 처리 |
|---|---|
| 1.1, 1.3 | 묶음 1에서 삭제(`4030a0c5`) |
| 1.6 | 묶음 2에서 삭제(`2503c739`) |
| 1.5 | 묶음 3에서 삭제(`b34d78dc`) |
| 5.1 | 이미 없음(웹 W1이 지움). 5.2, 5.3은 묶음 4(`fa8b8c38`) |
| 5.4, 5.5 | 묶음 5(`c8456644`) |
| 6.1, 8.6 | 묶음 6(`80104042`) |
| 6.3 | 묶음 7(`39cb3b47`), 소비자가 자기점검 2개뿐임을 AST로 확인하고 삭제 |
| 4.1 | 묶음 8(`58024d95`) |
| 4.2, 4.3 | 이미 없음(C6 `20cc0c8d`, C5 `296412ff`가 멤버 모듈과 함께 지움) |
| 8.5 | 묶음 9(`2c06ec23`), 실행 경로 참조가 없어 삭제 |
| 고아 정리 2 | `45829abd` |
| 1.8의 C-04 키 4개 행 | 이미 처리됨: 인프라 B7e~B7g가 `.env.example`의 `DATA_GO_KR_API_KEY`, `NTS_SERVICE_KEY`, `TOSSPLACE_ACCESS_TOKEN`, `CODEF_ACCESS_TOKEN`을 지웠음을 `git grep`으로 확인했습니다. `e2e/qa/harness.ts`의 `BLOCKED_ENV` 4개 항목은 방어용 차단 목록이라 남아 있습니다(명세와 같음) |
| 8.3 (묶음 10) | P2-Q10에 따라 하지 않음 |
| 보류 10개 | 하지 않음: 1.2, 1.4, 1.7, 6.2, 7.1, 8.1, 8.2, 8.7, 8.8, 1.8의 `DEEPSEEK_VISION_MODEL`(`.env.example`, `parts.py`, `test_vision_gateway_build.py`에 그대로 있음) |
| 유지로 바뀜 5개 | 하지 않음: 8.4, 1.8의 C-01, C-02, C-03, C-06 |

## 후속·사람이 판단할 것
- 묶음 9: 명세 11절의 질문('`e2e:qa`를 다시 실행하는가')에 대한 답은 받지 못했습니다. 합산 도구가 없어졌으므로 `e2e:qa`를 다시 돌릴 때 요약이 필요하면 `git show 2c06ec23^:scripts/e2e/qa_collect_artifacts.py`로 복원합니다.
- 묶음 3: GitHub 환경 변수 `PLAN40_ENABLED_CONNECTOR_FLAGS`의 값은 레포 밖에 있어 건드리지 않았습니다. 필수 목록에서 빠졌으므로 남아 있어도 배포를 막지 않습니다.
- 묶음 7: 자기점검 시험 2개를 고쳤습니다. 단언은 그대로이고 `fake_state_repo`의 항상 참인 `isinstance` 단언 하나만 뺐으며, 센서가 약해졌는지 사람이 한 번 볼 곳입니다.
- 이 실행은 새로 발견한 시험 공백이 없습니다. 삭제 파일을 스테이지하기 전에는 `test_memory_citations_resolve.py`가 5건 실패하므로(고아 정리 2 참조) 이후 삭제 묶음은 스테이지 뒤에 이 센서를 실행합니다.
- `test_plan40_connector_boundaries.py`의 함수 이름(`test_plan40_connector_writes_default_off_and_forbidden_routes_absent`)은 `readiness_manifest.json`의 `test_id`가 가리키므로 유지했지만, 이제 기본값 닫힘 검사는 하지 않습니다. 이름을 바꾸려면 매니페스트의 `test_id`와 `w12_requirement`를 함께 정해야 합니다.
