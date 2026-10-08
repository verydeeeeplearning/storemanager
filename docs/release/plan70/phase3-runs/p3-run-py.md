# PLAN70 Phase 3 Python 묶음 실행 결과

> 상태: 9개 항목 모두 완료. PG 시험은 실행하지 않았다(환경 변수 없음, 해당 시험은 skip).

## 1. D-01 (work_engine checkpoint 안전 신호)

- 커밋: `143b967b` fix(plan70): D-01 업무 엔진 observe 노드가 체크포인트에 실는 관측을 살균 가드로 거른다
- RED 시험: `test/security/test_work_engine_checkpoint_safety.py` 신설(`pytestmark = security`, T1~T4, T3은 잘못된 값 4종 매개변수). 수정 전 실행: `6 failed, 1 passed`. T1은 `DID NOT RAISE ValueError`, T2는 `Left contains 1 more item: {'memo': '010-1234-5678'}`로 실패했고, T4(양성 대조)만 통과했습니다.
- 수정: `src/infrastructure/agents/work_engine.py` import 1줄(`checkpoint_ref`, `checkpoint_safe_signals`)과 `_observe`의 반환 두 줄(`:330-331` 부근). 새 함수 없음(보안 게이트 기준선의 함수 수 불변).
- 함께 고친 픽스처(허용 키 밖 신호 `count`, `reading_c`를 `row_count`로): `test/security/test_work_engine_authority.py`, `test/e2e/test_work_engine_three_patterns.py`, `test/e2e/test_work_engine_live.py`. live 시험은 `STORE_OS_LIVE_TESTS=1`이 있어야 도는 실제 모델 호출 시험이라 실행하지 않았습니다. 판정 입력은 파일 안 `_PROMPT` 문자열("관측: 냉장고 온도 9도")이고 `reading_c` 신호를 읽는 코드가 없어서 판정 입력은 달라지지 않습니다(코드 읽기로 확인, 실행 안 함).
- 변이 확인: `checkpoint_ref`에서 `contains_sensitive_identity_data` 검사를 지우자 T1이 실패했습니다(`1 failed, 6 passed`). `_observe`의 `checkpoint_safe_signals` 호출을 지우자 6건이 실패했습니다(`6 failed, 1 passed`). 둘 다 되돌렸고 `git diff`로 `checkpoint_safety.py` 변경 없음을 확인했습니다.
- 실행한 명령과 결과: `ruff check`, `ruff format --check`(바꾼 5개 파일 통과), `mypy`(697개 파일 오류 없음), pytest(PG 환경 변수 없음) 영향 시험 16개 파일 `113 passed, 18 skipped`. 포함: `test_checkpoint_safety.py`, `test_work_engine_checkpoint_safety.py`, `test_work_engine_authority.py`, `test_work_engine_cutover_guard.py`, `test_work_engine_three_patterns.py`, `test_work_engine_manual_judge.py`, `test_work_engine_unevaluated_gates.py`, `test_work_engine_tick_live.py`, `test_work_engine_live.py`, `test_work_engine_context_gaps.py`, `test_the_judge_is_wired.py`, `test_donor_reachability.py`, `test_security_gate_scope.py`, `test_standard_check_judge.py`, PG 시험 2개(skip).
- PG 재실행 필요: `test/integration/test_work_engine_gate_outcome_pg.py`, `test/integration/test_automation_creates_a_bound_run_pg.py`(둘 다 이번 실행에서 skip).
- 계획서에 반영할 내용: D-01 해소(범위: 업무 엔진 `_observe`의 관측 영속). 잔여는 보고서대로 '바'(판정 문장 `verdicts[].projection.rationale`)와 '다'(deep agent 메시지 상태)로 남습니다. 새 보안 시험 7건(매개변수 포함 시 T3이 4건)이 더해져 보안 게이트 기준선은 하한이라 안전합니다(`test_security_gate_scope.py` 통과).
- 남은 문제: 없음. 커밋 꼬리말 참고: 공통 지침은 `Claude Opus 5.5`로 적으라고 했지만 시스템 지시의 귀속 줄이 `Claude Sonnet 5.5 <noreply@anthropic.com>`이어서(실제 실행 모델과도 일치) 그쪽을 썼습니다. 주 세션이 통일하려면 이후 커밋 메시지에서 맞춰 주십시오.

## 2. D-07 후속 (okf_search 특성화 시험)

- 커밋: `7d435234` test(plan70): D-07 okf_search 도구 경로가 injection 필터를 끝까지 지나는지 특성화 시험을 더한다
- 시험: `test/unit/kernel/test_tool_execution.py`의 `test_okf_search_tool_drops_quarantined_and_blocked_concepts_before_the_agent_sees_them`. 특성화 시험이라 추가 즉시 초록입니다(RED 없음). `injection_policy`가 allow, quarantine, block인 결과 3개를 주고 `hits == ["Allowed concept"]`, `blocked_count == 2`를 단언합니다. 세 결과는 도구 쪽 화이트리스트(sensitivity, review_status, trust_level, source_type)를 모두 통과하는 값이라 도메인 필터만 둘을 걸러냅니다.
- 변이 확인: `tool_execution.py`의 `retrieval.retrieve(...)`를 어댑터 `search` 직접 호출(`RetrievalResult(..., blocked_count=0)`)로 바꾸자 이 시험만 빨개졌습니다(`AssertionError: ['Allowed con...cked concept'] == ['Allowed concept']`, `1 failed, 8 passed`). 변이는 되돌렸고 `git diff`로 `tool_execution.py` 변경 없음을 확인했습니다.
- 실행한 명령과 결과: `ruff check`, `ruff format --check` 통과. pytest `test_tool_execution.py`, `test_okf_retrieval_wiring.py`, `test_okf_search_injection.py` 합계 `15 passed`.
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: D-07 처리안 1 완료. 처리안 2(`safe_for_agent` 래퍼와 보안 표시 시험 삭제, P2-Q1 범위)와 처리안 3(`age_adapter` 해시 불가 값)은 하지 않았습니다.
- 남은 문제: 없음.

## 3. D-33 (값 1 시작 시점 거부)

- 커밋: `1b4abebc` fix(plan70): D-33 STOREOS_RUN_CHECKPOINTER_SETUP 값이 켜진 채로는 /tick 서빙 런타임이 기동하지 못하게 한다
- RED 시험(`test/unit/test_checkpointer_setup.py`에 추가, PG 불필요): `test_serving_runtime_refuses_to_start_when_setup_flag_is_on`(값 `1`, `true`, `on`, `ON`), `test_serving_runtime_start_follows_the_real_setup_predicate`(값 7종, 정본 술어 `cp._run_setup_default()` 대조), `test_explicit_setup_with_tenant_binding_is_still_rejected`(고정용). 수정 전 실행: `7 failed, 11 passed`. 실패는 모두 `Failed: DID NOT RAISE RuntimeError`이고, 꺼진 값 대조 3건과 고정용 시험은 통과했습니다.
- 수정: `src/infrastructure/runtime/checkpointer.py`에 `reject_setup_flag_in_serving_process()` 추가(`_run_setup_default()` 바로 아래)와 `build_graph_checkpointer` 독스트링·`_run_setup_default` 주석 정정. `src/infrastructure/composition/runtime.py`의 `build_tick_runtime`에서 `parts.manager_staged_admission()` 바로 뒤, DSN 확인보다 앞에 호출(함수 안 import). `.env.example`의 `STOREOS_RUN_CHECKPOINTER_SETUP` 주석을 '서빙 프로세스는 기동 거부, DDL은 `scripts/db/setup_storeos_checkpointer.py`만'으로 정정(파일이 CRLF라 줄 끝을 보존했습니다).
- 실행한 명령과 결과: `ruff check`, `ruff format --check` 통과, `mypy` 697개 파일 오류 없음. pytest(PG 환경 변수 없음) `test_checkpointer_setup.py`, `test_checkpointer_degrade.py`, `test_manager_staged_admission.py`, `test_env_key_parity.py`, `test_clean_arch_boundaries.py`, `test_composition_patch_targets_are_real.py`, `test_checkpoint_tenant_isolation.py`, `test_tick_runtime.py`, `test_graph_checkpointer_durable.py`, `test_checkpoint_retention_pg.py`: `67 passed, 26 skipped, 1 failed`. 실패 1건은 기준선 `test_src_env_reads_are_documented_in_env_example`(`MANAGER_RESPONSIBILITIES_ENABLED` 미문서)이며 D-05a에서 다룹니다.
- PG 재실행 필요: `test/integration/test_tick_runtime.py`(`build_tick_runtime` 조립 경로), `test/integration/test_graph_checkpointer_durable.py`, `test/security/test_checkpoint_tenant_isolation.py`의 PG 시험, `test/security/test_checkpoint_retention_pg.py`(전부 이번에 skip).
- 계획서에 반영할 내용: D-33 해소(값 1을 허용하지 않고 `build_tick_runtime` 시작 시점에 거부). 스위치 자체를 지우는 방안(`_run_setup_default` 삭제)은 하지 않았습니다(Phase 2 명세가 별도 결정으로 남김).
- 남은 문제: 없음. `scripts/dev/run_manager_demo.py`, D-25의 시드가 `build_tick_runtime`을 프로세스 안에서 부르므로 개발자 셸에 이 스위치가 1로 남아 있으면 그 스크립트도 기동에서 거부됩니다(의도된 동작).

## 4. D-39 (GRAPH_RECURSION_LIMIT 배포 정의 삭제)

- 커밋: `3a9832a6` fix(plan70): D-39 읽는 코드가 없는 GRAPH_RECURSION_LIMIT을 배포 정의와 .env.example에서 지운다
- RED 센서: `test/unit/deploy/test_deploy_runtime_env_has_a_reader.py` 신설(3건: 탐침 양성·음성 대조, 키마다 읽는 곳, 등재 낡음 검사). 배포 `runtime_env`에 직접 적힌 키 44개마다 `src/`·`scripts/` Python의 **문자열 상수**로 읽는 곳이 있는지 AST로 셉니다(주석·독스트링은 읽는 곳이 아님, 스캔 697개 파일). 보고서가 43개라 적은 키는 실측 44개였습니다.
- 수정 전 실행(등재 없이): `1 failed, 2 passed`, 실패 메시지는 `GRAPH_RECURSION_LIMIT, SOFT_MEMORY_RETENTION_MAX_AGE_SECONDS`. 센서가 다른 키에서도 실패했으므로 지시대로 센서 범위를 줄이지 않고 아래 키를 사유와 함께 등재했습니다.
  - **센서가 함께 잡은 다른 키: `SOFT_MEMORY_RETENTION_MAX_AGE_SECONDS`** (읽는 코드 0건). `_AWAITING_DECISION`에 사유 'D-43: soft memory 보존 청소 훅 구현체가 보류 중이다(결정 6). PLAN_44 Phase 3에서 읽는 코드가 사라졌다. `test_backend_deploy_workflow.py`가 이 값을 단언하므로 D-43 결정 전에는 지우지 않는다'로 등재. 등재가 낡으면(읽는 코드가 생기거나 워크플로에서 키가 빠지면) 실패하는 짝 시험 `test_the_awaiting_decision_register_is_not_stale`을 뒀습니다. 이 키의 `.env.example:283` 항목도 같은 처지(배포가 이름을 써서 기존 센서가 고아로 못 잡음)이므로 D-43 처리 때 함께 지워야 합니다.
  - 그 밖의 42개 키는 모두 읽는 곳이 있습니다(`APP_ENV`, `STOREOS_DB_POOL_MAX` 등).
- 수정: `.github/workflows/backend-deploy.yml:797`에서 `|GRAPH_RECURSION_LIMIT=50`만 삭제(구분자 정상, `tr '|' '\n' | grep -c`로 0건 확인), `.env.example`의 `GRAPH_RECURSION_LIMIT` 줄 삭제와 `AGENT_RECURSION_LIMIT` 주석에 '배포 정의에는 싣지 않아 운영 값은 코드 기본값(60)' 추가. 두 파일 모두 CRLF라 줄 끝을 보존했습니다. 이름을 `AGENT_RECURSION_LIMIT`으로 바꾸지 않았습니다(운영 한도 60 유지).
- 실행한 명령과 결과: `ruff check`, `ruff format --check` 새 파일 통과. pytest 11개 파일(`test_deploy_runtime_env_has_a_reader`, `test_env_key_parity`, `test_runtime_config_ownership`, `test_backend_deploy_workflow`, `test_deploy_covers_prod_requirements`, `test_runtime_definition_parity`, `test_runtime_secret_parity`, `test_plan40_flag_deploy_wiring`, `test_github_variable_coverage`, `test_workflow_env_parity`, `test_checkpointer_deploy_setup`): `99 passed, 1 failed`. 실패 1건은 기준선(`MANAGER_RESPONSIBILITIES_ENABLED` 미문서, D-05a가 닫음)입니다. `mypy` 697개 파일 오류 없음.
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: D-39 해소. 새 센서가 등재 사전 1건(`SOFT_MEMORY_RETENTION_MAX_AGE_SECONDS`, D-43)을 갖습니다. `${PLAN40_RUNTIME_ENV}`가 펼치는 키는 센서 범위 밖입니다(`plan40_deploy_env` 모듈이 생성하는 키).
- 남은 문제: 없음.

## 5. D-05a (MANAGER_RESPONSIBILITIES_ENABLED .env.example)

- 커밋: `b78b36ea` fix(plan70): D-05a MANAGER_RESPONSIBILITIES_ENABLED를 .env.example에 문서화한다
- RED: 기준선 실패 `test/harness/test_env_key_parity.py::test_src_env_reads_are_documented_in_env_example`가 D-33, D-39 실행 중 이미 같은 메시지로 실패했습니다(`src/가 읽지만 .env.example에 미문서된 env 키: ['MANAGER_RESPONSIBILITIES_ENABLED']`).
- 수정: `.env.example`에 `MANAGER_RECHECK_MAX_ROUNDS=` 다음 4줄(주석 3줄 + `MANAGER_RESPONSIBILITIES_ENABLED=false`). 주석은 읽는 코드를 읽고 썼습니다: `parts.py:1192`(책임 접수 저장소가 반복 업무 의도를 책임으로 접수하는 스위치), `runtime.py:1447`(꺼지면 회차 claim 단계와 consumer를 만들지 않음, K06 단계 = `MANAGER_WAKEUPS_ENABLED` 필요), `manager_intent_acceptance_repository.py:415,504`. CRLF 보존.
- 실행한 결과: `test_env_key_parity.py` 19건 모두 통과(`19 passed`). 이로써 기준선 실패 하나가 닫혔습니다.
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: Phase 3 작업 '`.env.example`에 `MANAGER_RESPONSIBILITIES_ENABLED=false`' 완료. 코드 차단은 하지 않았습니다(배포 정의에 이 키가 없어 운영 기본값은 꺼짐).
- 남은 문제: 없음.

## 6. D-51 (encoding="utf-8" 7곳)

- 커밋: `84b336f8` fix(plan70): D-51 인코딩 없는 텍스트 읽기·쓰기 7곳에 encoding="utf-8"을 더하고 AST 센서로 막는다
- RED 센서: `test/harness/test_text_io_names_its_encoding.py` 신설(3건). `git ls-files -z --cached --others --exclude-standard`로 `test`, `scripts`, `src`의 Python 1,894개를 AST로 검사합니다(규칙 R1 `read_text`, R2 `write_text`, R3 내장 `open`·`io.open`, R4 파일 열기 모양의 `.open`, R5 `os.fdopen`·`TextIOWrapper`·`os.popen`·텍스트 모드 임시 파일). 수정 전 실행: `1 failed, 2 passed`, 위반 7건이 보고서와 정확히 같은 자리였습니다(`test_hq_author_order_pg.py:127`, `test_manager_recurring_preview_pg.py:198`, `test_operation_effective_declaration_pg.py:39`, `test_run_queue_claim_limit_pg.py:127`, `test_approved_action_start.py:12`, `test_manager_contact_preview_time.py:19`, `test_manager_recurring_review.py:40`).
  - 탐침 대조 시험: 검출해야 하는 13개 모양(`(Path(__file__).parent / "x").read_text()` 포함)과 검출하면 안 되는 19개 모양(`ledger.open(record)`, `Image.open(BytesIO)`, `OperationSession.open(...)`, `read_bytes()` 포함)을 확인합니다.
  - 초기 구현에서 `_session().open(now=...)` 같은 메서드 호출 11건이 내장 `open`으로 오탐됐고(수신자가 호출 결과라서), 내장 `open`을 `ast.Name`일 때와 `io.open`으로 한정해 고쳤습니다.
  - 공백 등재 시험 `test_the_subprocess_register_matches_the_measurement`: `text=True`이면서 `encoding`이 없는 subprocess 호출 **17건(16개 파일)**을 파일별로 고정했습니다(보고서의 15+2와 일치: 시험 14개 파일 15건 + `scripts/ops/propose_fix.py`, `scripts/ops/put_secrets.py`). 새 위반이 늘면 실패, 고쳐서 줄면 등재가 낡았다고 실패합니다. 이유: 부모에만 `encoding`을 주면 자식 출력 인코딩과 어긋나므로 `PYTHONUTF8=1`과 함께 고쳐야 합니다.
- cp949 재현: `PYTHONUTF8=0`에서 `test_manager_recurring_review.py`, `test_approved_action_start.py`, `test_manager_contact_preview_time.py`를 돌리면 수정 전 `3 failed, 36 passed`(`UnicodeDecodeError: 'cp949' codec can't decode byte 0x80 in position 1475`). 보고서의 '65건 실패'는 재현하지 못했고 이 세 파일에서는 3건이었습니다(나머지 62건이 어디서 나왔는지는 확인하지 못했습니다).
- 수정: 7곳에 `encoding="utf-8"` 추가(`ruff format`으로 줄 바꿈 정리).
- 실행한 명령과 결과: `ruff check`, `ruff format --check` 8개 파일 통과, `mypy` 697개 파일 오류 없음. `PYTHONUTF8=0`에서 단위 시험 3개 + 새 센서 `42 passed`. `PYTHONUTF8=1`에서 위 + PG 시험 4개 파일 `42 passed, 37 skipped`. `pytest test/harness` 전체 1회(새 파일이 목록·인벤토리 센서에 걸리는지 확인): `718 passed, 2 skipped, 1 failed`, 실패 1건은 기준선 `test_tracked_binary_assets_stay_bounded`.
- **PG 재실행 필요**: `test/integration/test_hq_author_order_pg.py`, `test/integration/test_manager_recurring_preview_pg.py`, `test/integration/test_operation_effective_declaration_pg.py`, `test/integration/test_run_queue_claim_limit_pg.py`(모두 이번에 skip).
- 계획서에 반영할 내용: D-51 해소(7곳). 새 센서가 `test`, `scripts`, `src`의 모든 새 Python 파일에 `encoding`을 요구합니다. 다른 실행 담당이 인코딩 없는 `read_text()`·`write_text()`·`open()`을 새로 쓰면 이 센서가 빨개집니다(예외 목록 없음). subprocess `text=True` 17건은 등재 상태로 남았고 `PYTHONUTF8=1` 동반 수정이 후속 일입니다.
- 남은 문제: 없음.

## 7. D-19 (ADMIN_ROLES 한 곳으로)

- 커밋: `91de2bcc` fix(plan70): D-19 ADMIN_ROLES를 도메인 write.py 한 곳에서만 정의한다
- RED 시험: `test/security/test_rbac_matrix.py`에 `test_admin_roles_has_a_single_source`(보안 시험 추가). `rbac.ADMIN_ROLES is write.ADMIN_ROLES`와, 모든 `Role`에 대해 그 집합이 `commit` 권한을 정하는 양성 대조. 수정 전 실행: `1 failed, 1 passed`(값은 같지만 다른 `frozenset` 객체).
- 수정: `src/application/rbac.py:14`의 리터럴을 `from src.domain.entities.write import ADMIN_ROLES`로 교체(application이 domain을 import하는 방향). `_REF`와 `LaborerHandoff`는 하지 않았습니다.
- 실행한 명령과 결과: `ruff check`, `ruff format --check` 통과, `mypy` 697개 파일 오류 없음, pytest `test_rbac_matrix.py`, `test_write_path.py`, `test_clean_arch_boundaries.py`, `test_security_gate_scope.py` `24 passed`.
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: D-19 잔여 3건 중 `ADMIN_ROLES` 해소. `_REF`(선택, 가치 낮음)와 `LaborerHandoff`(계약 대기, 노무 사인오프 후 D-13과 함께)는 남았습니다. `rbac.py` 자체를 지우기로 정하면 이 import도 함께 사라집니다.
- 남은 문제: 없음.

## 8. D-49 (read_subagent_report.py 사본 정렬)

- 커밋: `380aaf92` fix(plan70): D-49 보고서 회수 도구의 레포 사본을 홈 사본과 맞추고 새 기능 시험 3건을 더한다
- RED 시험(`test/unit/test_read_subagent_report.py`에 3건 추가): `test_writes_lists_only_write_tool_calls_with_path_and_length`, `test_write_content_returns_the_last_matching_write`, `test_write_content_without_a_match_exits_with_code_5`. 수정 전 실행: `3 failed, 5 passed`, 실패는 모두 `SystemExit: 2`(argparse가 모르는 옵션 거부).
- 수정: `scripts/tools/read_subagent_report.py`에 홈 사본의 5가지(stderr UTF-8, `write_calls`, `--writes`/`--write-content`, `main`의 Write 분기, 사용법)를 옮겼습니다. 사용법은 `uv run python scripts/tools/read_subagent_report.py`로 통일하고 머리말에 '정본은 이 파일, 홈 사본은 복사본'을 적었습니다. 홈 사본과 `diff`(줄바꿈 제거)하면 머리말 문단과 한 줄 차이뿐입니다. 그 한 줄: `--write-content ""`(빈 문자열)이 홈 사본에서는 거짓 값이라 조용히 기본 목록으로 넘어가므로 조건을 `args.write_content is not None`으로 바꿨습니다(홈 사본에는 이 개선이 없습니다). `scripts/README.md:122`의 설명을 갱신했습니다. 홈 사본은 읽기만 했습니다. 줄바꿈은 LF입니다.
- 실행한 명령과 결과: `ruff check`, `ruff format --check` 통과, `mypy` 697개 파일 오류 없음, pytest `test_read_subagent_report.py` `8 passed`, 추가로 `test_scripts_are_runnable`, `test_text_io_names_its_encoding`, `test_memory_citations_resolve` 포함 `54 passed`. 도구 `--help` 실행 확인.
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: D-49 해소(선택지 1). 홈 사본(`~/.claude/tools`)은 아직 위 한 줄 개선이 없으므로 사용자가 원하면 레포 사본을 홈으로 복사하면 됩니다(전역 지침이 홈 경로를 가리킵니다).
- 남은 문제: 없음.

## 9. D-25 (시드 /tick 호출)

- 커밋: `92c82fdf` fix(plan70): D-25 시연 시드가 api 앱의 /tick(404) 대신 프로세스 안에서 tick 런타임을 돌리게 한다
- RED 1, 정적 센서(`test/unit/deploy/test_tick_moved_to_worker.py`에 3건 추가, PG 불필요): `test_no_caller_aims_tick_at_the_api_surface`, `test_the_stale_tick_callers_register_is_not_stale`, `test_the_caller_probe_is_not_blind`. `scripts/**/*.py`는 AST로 `urllib.request.Request`의 URL이 `API_BASE`·`API_PORT`로 만들어져 `/tick`을 가리키는 호출을, `e2e/**/*.ts`는 정규식 `${..API_PORT}/tick`을 찾습니다. 수정 전 실행(등재 없이): `1 failed, 9 passed`, 위반 2건 `scripts/seed/seed_franchise_demo.py:[2313]`, `e2e/live/tests/08-schedule-and-payroll.spec.ts:[215]`. 라이브 e2e 1건은 `_KNOWN_STALE_TICK_CALLERS`에 'D-56: 로컬 worker 진입점이 필요' 사유로 등재했습니다(범위 밖).
- RED 2, 동작(`test/unit/test_demo_seed_failure_is_loud.py`에 6건 추가): 주입 지점 `_build_tick_runner`를 가짜로 바꾸고 `urllib.request.urlopen`에는 호출되면 실패하는 스파이를 걸어 (a) `{"errors": []}`, (b) `errors` 키 없음, (c) `golden:` 접두사 오류만, (d) 골든 외 오류 1건(`API_FAILURES` 1건), (e) 런타임 `None`, (f) 실행 중 예외를 확인합니다. 수정 전 실행: `6 failed, 14 passed`, 실패 원인은 모두 `AttributeError: ... has no attribute '_build_tick_runner'`(주입 지점이 없음).
- 수정: `scripts/seed/seed_franchise_demo.py`에서 `_tick_request`(HTTP 호출)를 지우고 `_build_tick_runner`(`build_tick_runtime(worker_id="seed-tick")`)를 추가, `_tick_once`가 결과의 `errors` 중 `golden:` 외 오류와 런타임 없음·예외를 `API_FAILURES`에 올리도록 바꿨고, `_non_golden_tick_errors`는 결과 딕셔너리를 읽습니다. 독스트링은 현재 사실로 고쳤고 기존 `red-gate-hides-defects` 인용 1건은 그대로 두었습니다(인용 수 불변).
- 실행한 명령과 결과: `ruff check`, `ruff format --check` 바꾼 3개 파일 통과, `mypy` 697개 파일 오류 없음, pytest 10개 파일 `81 passed`(`test_demo_seed_failure_is_loud`, `test_demo_seed_uses_the_product_path`, `test_demo_seed_business_date`, `test_tick_moved_to_worker`, `test_agent_store_writer`, `test_goal_ref_parity`, `test_policy_vocabulary_parity`, `test_text_io_names_its_encoding`, `test_memory_citations_resolve`, `test_clean_arch_boundaries`) + `test_criteria_have_no_product_writer`, `test_live_e2e_harness_contract` `44 passed`.
- **실행하지 않은 것**: 시드 스크립트 자체(어떤 DB에도 실행하지 않음), 라이브 e2e(D-56). 시드 프로세스에서 `build_tick_runtime`이 dev API와 같은 manifest·모델 설정으로 실제로 도는지는 확인하지 못했습니다(앞 단계 `trigger_agent_run`이 `enable_local_run_producer()`와 `DATABASE_URL`·`STOREOS_SERVICE_DSN` 기본값을 채우는 구조를 읽고 판단한 추정). 사용자가 로컬 시드를 한 번 돌려 봐야 확정됩니다.
- PG 재실행 필요: 없음(시드는 PG를 쓰지만 새 시험은 모두 PG 불필요).
- 계획서에 반영할 내용: D-25 해소(시드). 새로 등재된 D-56(라이브 e2e `runTick`, 로컬 worker 진입점 필요)은 '바'로 남았습니다. D-33의 거부와 상호작용: 개발자 셸에 `STOREOS_RUN_CHECKPOINTER_SETUP=1`이 남아 있으면 시드의 tick 조립도 기동에서 거부됩니다.
- 남은 문제: `scripts/dev/run_manager_demo.py:57,271`의 안내 문구 '일반 dev API의 /tick'은 여전히 낡았습니다(문구만, '마' 성격, 이번 범위 밖). 다른 담당이 D-01 커밋 `143b967b` 이후 `src/domain/services/checkpoint_safety.py`, `src/infrastructure/agents/work_engine.py`, `test/security/test_work_engine_checkpoint_safety.py`, `test/unit/domain/test_checkpoint_safety.py`를 작업 트리에서 고치는 중입니다(제 변경 아님, 건드리지 않았습니다). 제가 마지막으로 돌린 통합 실행(102건)은 그 미커밋 상태를 포함해 통과했습니다.

## 요약

| 항목 | 커밋 | 결과 |
|---|---|---|
| D-01 | `143b967b` | 완료 (T1~T4 + 변이 확인, 픽스처 3곳) |
| D-07 후속 | `7d435234` | 완료 (특성화 시험 1건 + 변이 확인) |
| D-33 | `1b4abebc` | 완료 (`build_tick_runtime` 시작 시점 거부) |
| D-39 | `3a9832a6` | 완료 (센서 + 등재 1건 `SOFT_MEMORY_RETENTION_MAX_AGE_SECONDS`) |
| D-05a | `b78b36ea` | 완료 (기준선 실패 `test_env_key_parity` 해소) |
| D-51 | `84b336f8` | 완료 (7곳 + AST 센서 + subprocess 17건 등재) |
| D-19 | `91de2bcc` | 완료 (`ADMIN_ROLES` 한 곳) |
| D-49 | `380aaf92` | 완료 (레포 사본 정렬 + 시험 3건) |
| D-25 | `92c82fdf` | 완료 (정적 센서 + 동작 시험 + 시드 수정, 시드 실행은 안 함) |

되돌린 항목, 보류 항목은 없습니다. 모든 항목에서 PG 환경 변수 없이 실행했습니다.

## 주 세션 전달 사항

- 인용 색인: D-51 커밋 `84b336f8`의 `test/harness/test_text_io_names_its_encoding.py` 머리말이 `ambient-state-makes-local-green-lie` 인용을 더해 `test_memory_citations_resolve.py` 2건이 실패하게 됐습니다. 색인(`docs/agents/memory-index.md`, 11에서 12, 합계 870에서 871)은 주 세션이 고칩니다. 저는 그 파일을 고치지 않았고, 이후 커밋에 `[[슬러그]]` 인용을 넣지 않습니다.
- 커밋 꼬리말은 시스템 지시의 `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`를 썼습니다(공통 지침은 Opus 5.5).
- `test/harness/test_text_io_names_its_encoding.py`(D-51)는 `test`, `scripts`, `src`의 새 Python 파일에 `encoding`을 요구합니다. 다른 담당이 인코딩 없는 `read_text()`·`write_text()`·`open()`을 새로 쓰면 빨개집니다.

## PG 재실행 필요

- D-01: `test/integration/test_work_engine_gate_outcome_pg.py`, `test/integration/test_automation_creates_a_bound_run_pg.py`
- D-33: `test/integration/test_tick_runtime.py`, `test/integration/test_graph_checkpointer_durable.py`, `test/security/test_checkpoint_tenant_isolation.py`(PG 시험), `test/security/test_checkpoint_retention_pg.py`
- D-51: `test/integration/test_hq_author_order_pg.py`, `test/integration/test_manager_recurring_preview_pg.py`, `test/integration/test_operation_effective_declaration_pg.py`, `test/integration/test_run_queue_claim_limit_pg.py`

## 등재 사전 후보 / 센서 범위 메모

- D-39 센서 `test_deploy_runtime_env_has_a_reader.py`: `_AWAITING_DECISION`에 `SOFT_MEMORY_RETENTION_MAX_AGE_SECONDS`(D-43). 센서 범위는 줄이지 않았습니다.
- D-51 센서 `test_text_io_names_its_encoding.py`: subprocess `text=True`이면서 `encoding`이 없는 17건(16개 파일)을 파일별로 등재(`_SUBPROCESS_TEXT_WITHOUT_ENCODING`). `PYTHONUTF8=1` 동반 수정이 후속 일입니다.
- D-25 센서 `test_tick_moved_to_worker.py`: `_KNOWN_STALE_TICK_CALLERS`에 `e2e/live/tests/08-schedule-and-payroll.spec.ts`(D-56).
- 세 등재 모두 낡으면 실패하는 짝 시험이 있습니다. TESTING.md 등 공용 문서는 고치지 않았습니다(보안 시험이 늘었다는 기록이 필요하면 D-01 7건, D-19 1건을 반영해 주십시오).
