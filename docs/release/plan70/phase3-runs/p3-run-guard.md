# PLAN_70 Phase 3.2 Python 센서·가드 묶음 결과

작성 시작: 2026-10-08. 항목별로 마칠 때마다 갱신합니다.

## 1. D-57 판정 문장 식별번호 가림

- 커밋: `ac5c807d` `fix(plan70): D-57 판정 모델이 쓴 문장의 식별번호를 체크포인트에 싣기 전에 가린다`
- 재사용한 기존 함수(새 규칙 없음): `src/domain/services/observability.py`의 `redact_sensitive_text`(구간 가림: 하이픈 표기 전화, 메일, 주민번호, `sk-` 키)와 `src/domain/services/safe_model_data.py`의 `contains_sensitive_identity_data`(감지). `IdentityOutputGuard`(`middleware/guardrails.py`)는 사업자번호만 가리고 deep agent 미들웨어 전용이라 쓰지 않았습니다.
- 도메인 서비스에 둘 수 있는지: 둘 수 있고 두었습니다. `src/domain/services/checkpoint_safety.py`의 `mask_identity_in_model_text(value: str) -> str`입니다. 입력과 출력이 문자열뿐인 순수 규칙이고, 도메인끼리만 import합니다(`test_clean_arch_boundaries` 통과). Phase 5 기억 쓰기는 이 함수를 그대로 import해 쓰면 됩니다. 함수 이름이 `checkpoint_safety` 모듈에 있어 어색하면 Phase 5에서 `safe_model_data.py`로 옮길 수 있습니다만, 그 모듈은 `entities/redacted_summary.py`가 import하고 `observability.py`는 `interfaces/ports`를 import하므로 순환 위험이 있어 지금은 옮기지 않았습니다(측정하지는 않았습니다).
- 동작: 구간 가림을 먼저 적용하고, 가린 결과를 감지 함수로 다시 확인해 남아 있으면 문장 전체를 `[REDACTED]`로 바꿉니다. 감지를 앞세우지 않은 이유는 구간 가림이 감지 함수가 모르는 일반 전화(`02-1234-5678`)도 가리기 때문입니다(변이 M3가 `landline` 시험으로 잡힘). 문자열이 아니면 `ValueError`입니다.
- 적용 위치: `src/infrastructure/agents/work_engine.py`의 `_verdict_dict`(새 함수 없음). 대상 키는 `rationale`에 더해 `signal`입니다. 지시는 `rationale`이었으나 `standard_judge.py:88`의 `signal`(M1 확인 요청 문구)도 모델이 쓴 자유 문장으로 같은 상태에 영속되므로 같은 가드를 걸었습니다(범위 확대 1건, 되돌리려면 `_MODEL_AUTHORED_PROJECTION_TEXT`에서 `"signal"`을 뺍니다). 나머지 투사 키는 구조화 값이라 건드리지 않습니다.
- RED(수정 전): `test_work_engine_checkpoint_safety.py`에 T5 2건(rationale, signal), T7 1건이 실패했고 T6 2건(깨끗한 문장 그대로, 양성 대조)과 투사 불변 시험은 통과했습니다. 핵심 출력: `AssertionError: assert '010-1234-5678' not in '냉장고 온도 점검 사...678 로 확인하세요.'`, `assert '사진이 없습니다. 연락처 01012345678 확인' == '[REDACTED]'`, `3 failed, 10 passed`. 단위 시험은 함수가 없어 수집 단계 `ImportError: cannot import name 'mask_identity_in_model_text'`.
- GREEN 시험(이 파일들): `test/security/test_work_engine_checkpoint_safety.py` T5 (판정 결과 유지 단언 포함, 저장소 바이트 스캔과 양성 대조), T6, T7, 투사 불변. `test/unit/domain/test_checkpoint_safety.py`에 단위 시험(깨끗한 문장 불변, 구간 가림 5종 phone/email/national_id/api_key/landline, 통째 가림 3종 하이픈 없는 전화/사업자번호/Bearer, 멱등, 비문자열 거부).
- 변이 6종, 모두 시험이 빨개졌고 원복했습니다: M1 엔진이 가림 건너뜀(3건 실패), M2 재확인 제거(4건), M3 감지 우선 반환 추가(1건, landline), M4 구간 가림 제거(7건), M5 `signal` 키 누락(1건), M6 결과 반전(15건). 변이 도구는 `scratchpad/plan70/p3_mutate.py`.
- 확인: `ruff check`, `ruff format --check` 대상 4파일 통과, `mypy` 697개 파일 통과. `pytest`: 위 두 시험 파일, `test_work_engine_authority`, `test_work_engine_cutover_guard`, e2e `test_work_engine_*`(three_patterns, manual_judge, unevaluated_gates, tick_live, live), harness(`work_engine_context_gaps`, `the_judge_is_wired`, `donor_reachability`, `security_gate_scope`, `clean_arch_boundaries`, `declared_surface_has_a_runtime_path`), `test/unit/domain` 전체, `test_safe_model_data`. 마지막 묶음 1601 passed, 1 xfailed. `test_security_gate_scope.py::test_the_baseline_has_not_drifted_far_behind_reality`가 한 번 실패했으나 다른 담당이 보안 시험 파일(`test_automation_unattended_guardrails.py`)을 지우는 중이던 순간이었고, 이후 세 번 재실행해 모두 통과했습니다.
- **알려진 공백(계좌번호)**: 두 기존 함수 모두 은행 계좌번호 모양(`110-123-456789` 등 3-3-6, 4-3-6, 숫자만 12자리)을 감지도 가리지도 못합니다(측정함, `scratchpad/plan70/p3_measure_d57.py`). 새 규칙을 만들지 않기로 했으므로 `test_bank_account_number_is_masked`를 `xfail(strict=True)`로 등재했습니다. 계좌번호 규칙이 생기면 XPASS로 빨개집니다. 사용자에게 알릴 사항: 계좌번호까지 막으려면 별도 결정과 규칙(예: `safe_model_data`에 계좌 모양 추가)이 필요합니다.
- PG 재실행 필요: 없음(PG 시험 파일을 바꾸지 않았습니다). 영향 PG 시험 `test/integration/test_work_engine_gate_outcome_pg.py`, `test/integration/test_automation_creates_a_bound_run_pg.py`는 `_verdict_dict`를 지나므로 PG 묶음이 다음에 돌릴 때 함께 확인하면 좋습니다(필수 아님).
- 계획서에 반영할 내용: Phase 3.2 표 D-57 완료. 도메인 서비스 `mask_identity_in_model_text`가 Phase 5 기억 쓰기의 재사용 대상. 남은 공백: 계좌번호(xfail 등재), deep agent 메시지 상태(D-01 잔여 2, 다 성격)는 그대로.
- 남은 문제: 없음(위 계좌번호 공백은 의도된 등재).

## 2. D-13 Outbox·Checkpointer 포트 적합 확인과 Checkpointer 포트 삭제

- 커밋: `e12b4207` `fix(plan70): D-13 포트 어댑터 센서가 이름 언급만으로 Outbox를 어댑터로 세지 않게 하고 소비자 없는 Checkpointer 포트를 지운다`
- **지시와 다르게 한 점(중요)**: 지시는 `Outbox`, `Checkpointer`에 `TYPE_CHECKING` 아래 mypy 적합 확인을 두라는 것이었습니다. `Checkpointer`는 같은 항목에서 지우므로 확인이 필요 없습니다. `Outbox`는 운영 구현 `OutboxService.enqueue`가 포트와 시그니처가 맞지 않아(D-55) 적합 확인 함수를 쓰면 mypy가 빨개집니다(`PolicyProviderPort` 때와 같은 사정입니다). 그래서 확인 함수는 두지 않았습니다. 대신 센서를 바꿔 `Outbox`는 그 확인 함수가 생길 때까지 '어댑터 없음'으로 읽히게 하고 `_PORTS_WITHOUT_AN_ADAPTER`에 측정 사실로 등재했습니다(보고서 권고 (iii)과 같습니다). D-55가 고쳐져 확인 함수가 생기는 날 등재가 낡아 빨개지므로 그때 등재를 지우면 됩니다.
- 센서 변경(`test/harness/test_declared_surface_has_a_runtime_path.py`): `_PORTS_NEEDING_A_TYPE_CHECKED_PROOF = frozenset({"Outbox"})`에 오른 포트는 이름 언급이 아니라 `VisionDriver` 선례 모양(`if TYPE_CHECKING:` 아래 `def f(adapter: Impl) -> Port: return adapter`)이 있어야 어댑터로 셉니다. 스캔은 `_type_checked_proofs_in(source)`이며 런타임 코드, `...` 본문, `else` 갈래, 주석, docstring, import는 증거로 세지 않습니다. 목록을 넓히지 않은 이유는 모든 포트에 요구하면 구조적 타이핑 포트 28개가 소음이 되기 때문입니다(보고서 실측).
- 센서 등재 사전을 목표 상태로 먼저 고친 RED: `Outbox`를 `_PORTS_WITHOUT_AN_ADAPTER`에 등재하자 옛 센서에서 `AssertionError: 등재된 포트에 이미 어댑터가 붙었다: ['Outbox']`(`test_the_adapterless_port_register_does_not_outlive_the_problem`, `1 failed, 10 passed`)로 실패했습니다. 증명 규칙을 더한 센서에 `Checkpointer`를 올리자 `infrastructure 구현이 없는 포트가 새로 생겼다: ['Checkpointer']`(`test_no_new_port_is_declared_without_an_adapter`)로 그 미탐을 잡았습니다. 그 뒤 포트를 지우고 목록에서 뺐습니다.
- `Checkpointer` 삭제(소비자 0): `src/domain/interfaces/ports/state_runtime.py`(클래스와 데코레이터), `src/domain/interfaces/ports/__init__.py`(import와 `__all__` 2곳), `test/unit/domain/test_runtime_contracts.py`(이름 1줄), `src/infrastructure/kernel/run_state_store.py` 머리말의 'Checkpointer 구현' 문구. `PostgresRunStateStore.checkpoint` 메서드는 포트와 무관한 자기 메서드라 그대로 둡니다.
- 사유 대조 시험: `test_every_adapterless_port_reason_cites_files_that_exist`(보고서 '판단 없이 먼저 해도 되는 부분'). `_PORTS_WITHOUT_AN_ADAPTER` 사유가 지목한 `.py` 파일이 `src`·`test`에 있는지 확인하며 `PolicyProviderPort`와 `Outbox` 사유에서 파일명이 실제로 뽑히는 양성 대조를 둡니다. 현재 초록이었고(보고서 예상과 같음) 변이 S4(사유가 `workerx.py`를 지목)로 빨개지는 것을 확인했습니다.
- 증명 스캔 시험: `test_the_type_checked_proof_scan_reads_the_vision_precedent`(레포의 `VisionEvaluator`는 증명 있음, `ImageSanitizerPort`는 구현이 있어도 증명 없음), `test_the_type_checked_proof_scan_counts_only_the_vision_shape`(7개 모양), `test_ports_that_need_a_proof_are_declared_ports`(포트를 지우면 목록에서도 지우게 함).
- 변이 6종 모두 빨개졌습니다: S1 목록에서 `Outbox` 제거, S3 증명 규칙을 센서에서 끔, S2a `TYPE_CHECKING` 가드 확인 제거, S2b `else` 갈래 포함, S2c 인자 반환 확인 제거, S4 사유가 없는 파일 지목.
- 확인: `ruff check`, `ruff format --check`, `mypy` 697개 파일 통과. `pytest`: 센서 파일, `test/unit/domain` 전체, `test/unit/kernel` 전체, `test_harness_selfcheck`, `test_clean_arch_boundaries` 합 1677 passed, 1 xfailed(xfailed는 D-57 계좌번호 등재). 센서 파일 한 번 실행에 약 25초가 걸립니다(기존 use case 그래프 스캔 때문이고 이번 변경 전에도 같았습니다).
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: Phase 3.2 표 D-13 완료. 단 '`Outbox`에 mypy 적합 확인을 둔다'는 문구는 '센서가 `Outbox`를 이름만으로 어댑터로 세지 않고 `_PORTS_WITHOUT_AN_ADAPTER`에 등재했다. 적합 확인 함수는 D-55(PLAN_70 4.14)가 시그니처를 맞출 때 둔다'로 고쳐야 정확합니다. 센서의 등재 사전은 이제 3개(`LaborerOutsourcingPort`, `PolicyProviderPort`, `Outbox`)입니다.
- 남은 문제: 이름 일치로 통과하는 나머지 포트 약 28개(텍스트 전용 언급)는 보고서 판단대로 건드리지 않았습니다.

## 3. D-55 Outbox 시그니처 불일치 xfail(strict)

- 커밋: `a4c4926e` `test(plan70): D-55 업무 엔진 act 경로에 운영 OutboxService를 꽂으면 TypeError가 난다는 사실을 xfail(strict)로 고정한다`
- 고치지 않았습니다. 시험은 `test/harness/test_work_engine_context_gaps.py`(알려진 공백을 등재하는 파일, 승인 행을 만드는 쪽이 없다는 등재가 이미 있는 자리)에 더했습니다.
- `test_the_production_outbox_service_fits_the_act_path`: `@pytest.mark.xfail(strict=True, raises=TypeError, reason="D-55: Outbox 포트와 OutboxService 시그니처 불일치, PLAN_70 4.14에서 수정")`. 실제 `OutboxService`를 DB 없이 psycopg 연결 대역(INSERT를 기록)으로 만들어 승인 참조가 있는 채로 엔진을 `act`까지 돌립니다. `raises=TypeError`는 지시에 없던 추가이며, 다른 이유의 실패(예: 설정 오류)가 xfail에 가려지지 않게 합니다. reason 문구는 지시 그대로입니다.
- 실제 실패(`--runxfail`로 확인): `TypeError: OutboxService.enqueue() takes 1 positional argument but 3 were given`, 위치 `src/infrastructure/agents/work_engine.py:468`(act 노드). 결과: `5 passed, 1 xfailed`.
- 양성 대조 `test_the_outbox_fit_check_really_reaches_the_act_path`: 포트 모양 대역이면 같은 조립이 `act`까지 가서 적재 1건(`effects == [job_id]`)을 남깁니다. 이 대조가 없으면 xfail이 'act에 못 닿아서' 실패해도 같은 모양입니다.
- 변이 3종(`scratchpad/plan70/p3_mut_d55.json`): F1 `act` 호출을 운영 시그니처로 고침(수정 시뮬레이션)이면 xfail 시험이 XPASS(strict)로 빨개집니다(고쳐지는 날 빨개짐 확인), 이때 양성 대조도 빨개지므로 고치는 사람은 두 시험을 함께 갱신해야 합니다. F2 다른 예외면 `raises=TypeError` 때문에 빨개집니다. F3 `act`가 적재하지 않으면 두 시험이 빨개집니다.
- 확인: `ruff check`, `ruff format --check` 통과. `pytest`: 이 파일과 `test_work_engine_three_patterns`, `test_work_engine_authority`, `test_the_judge_is_wired`, `test_legacy_inventory` 합 40 passed, 2 skipped(`test_legacy_inventory.py`의 기존 skip), 1 xfailed.
- 사고 기록: 변이 도구가 변이 F1을 적용한 뒤 `write_bytes`로 원복하다가 Windows `OSError: [Errno 22]`로 실패해 `work_engine.py`가 약 수 초 동안 변이된 상태로 남았습니다. `git restore --source=HEAD --worktree`로 즉시 되돌렸고(`git diff`가 변이 한 줄뿐임을 확인한 뒤), 도구에 재시도와 git 복원 대체를 넣었습니다. 그 사이 다른 담당이 `work_engine.py`를 import하는 시험을 돌렸다면 실패했을 수 있습니다(발생 여부는 확인하지 못했습니다).
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: D-55는 '고치지 않고 xfail로 고정'. PLAN_70 4.14가 시그니처를 맞추는 날 (1) 이 시험의 xfail 표시 삭제, (2) 양성 대조를 새 시그니처에 맞게 갱신, (3) `Outbox` 적합 확인 함수(`if TYPE_CHECKING:` 아래, 어댑터를 인자로 받아 `Outbox`로 돌려줌)를 어댑터 옆에 추가하고 `test_declared_surface_has_a_runtime_path.py`의 `_PORTS_WITHOUT_AN_ADAPTER["Outbox"]` 등재를 지웁니다. (3)에서 확인 함수를 추가하면 등재가 낡았다는 센서 실패가 나므로 지우는 순서를 놓치지 않습니다. 확인 함수 없이 시그니처만 맞추면 센서는 계속 `Outbox`를 어댑터 없음으로 읽습니다(의도된 동작).
- 남은 문제: 없음.

## 4. D-45 labor_calcs 공백 등재 센서

- 커밋: `b670c836` `test(plan70): D-45 lab01 센서와 도구가 쓰는 코드 없는 labor_calcs를 읽는다는 사실을 공백 등재 센서로 고정한다`. (이 항목 중 만든 D-13 후속 정리 커밋 `bbacc60b`는 아래 '사고(인용 정리)'를 보세요.)
- 고치지 않았습니다(선택지 D). 새 파일 `test/harness/test_sensor_tables_have_a_writer.py`(PG 불필요, 19개, 약 5초).
- 재확인(HEAD): `labor_calcs` 읽는 곳은 `capability_sensors.py:164` `_SPECS["lab01"]`와 `tool_execution.py:511` `_review_labor_calculation`의 `repo.query("labor_calcs", ...)` 둘입니다. 이름이 나오는 비마이그레이션 파일은 그 둘과 허용 표 목록 `persistence/supabase_repo.py:35`뿐이고, `src`·`scripts`에 이 표에 쓰는 코드는 0건입니다.
- 측정(`scratchpad/plan70/p3_measure_d45.py`): 센서 `_SPECS` 5개 표와 `tool_execution.py`의 `query` 호출 12개 표 중 쓰는 코드가 없는 표는 `labor_calcs` 하나입니다(나머지 11개는 `src` 또는 `scripts`에 쓰는 코드가 있음). 그래서 일반 규칙('센서·도구가 읽는 표에는 쓰는 코드가 있어야 한다')으로 만들어도 등재는 `labor_calcs` 하나입니다.
- 센서 구성: (1) 읽는 표 수집(AST: `_SPECS` 첫 원소, `<x>.query("<표>")` 호출과 감싼 함수 이름), (2) 쓰는 코드 감지(AST: `insert/upsert/update("<표>")` 호출, docstring이 아닌 문자열의 `INSERT INTO`·`UPDATE <표>`, 마이그레이션 밖 `.sql`), (3) `_TABLES_READ_WITHOUT_A_WRITER` 등재(사유: lab01을 켜거나 접을 때 해결), (4) 등재 없이 새 표 발생 시 실패, 쓰는 코드가 생기거나 읽기가 사라지면 등재 낡음 실패, 사유가 지목한 `.py` 파일 실재 대조, (5) 사실 고정 시험(쓰는 코드 0건, 읽는 곳 정확히 둘, 이름이 나오는 파일 정확히 셋).
- RED(등재 없이 실행): `AssertionError: 쓰는 코드가 없는 표를 읽는다: ['labor_calcs']`(`test_no_new_table_is_read_without_a_writer`, `1 failed`).
- 양성 대조: 읽는 표 수집이 `_SPECS` 5개와 도구의 `_review_labor_calculation`을 찾는지, 쓰는 코드 감지가 실제 쓰기(`receive_manual_photo`, `confirm_schedule`, `record_attendance`)를 찾는지, 쓰기 감지 13가지 모양(호출 3, SQL 3, 읽기 2, docstring 2, 주석 1, 비슷한 이름의 표 2)을 매개변수 시험으로 확인합니다.
- 변이 확인: R1 등재 제거(RED, 2건 실패), R2 호출 쓰기 감지 끔(5건 실패), R5 docstring도 코드로 셈(2건), R6 SQL 표 이름 경계 제거(1건), R7 읽는 곳 기대값 축소(1건)가 모두 빨개졌습니다. 또 `scripts/`에 임시로 `repo.insert("labor_calcs", ...)` 파일을 두면 등재 낡음 시험과 사실 고정 시험 2건이 빨개졌고 임시 파일은 지웠습니다(`git status`로 확인).
- 최적화: 처음 구현은 쓰는 코드를 표마다 전체 파일을 다시 파싱해 53초가 걸렸습니다. 결과를 캐시하고 표 이름이 없는 파일을 파싱 전에 거르게 해 4~6초로 줄였습니다.
- 확인: `ruff check`, `ruff format --check` 통과. 영향 시험(`test_capability_sensors`, `test_tool_execution`, `test_trace_ref_opacity`)은 `src`를 바꾸지 않아 다시 돌리지 않았습니다.
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: Phase 3.2 표 D-45는 '공백 등재 센서 완료, 코드 변경 없음'. lab01 처분(켜기: 센서와 도구를 `payslips`로 이전하고 노무사 검수 범위 확인, 접기: 표와 의존 폐기)은 그 결정 때 이 센서의 등재를 지운다. 이 센서는 일반 규칙이라 이후 새 센서나 도구가 쓰는 코드 없는 표를 읽을 때도 막습니다.
- 사고(인용 정리): D-13 시험 설명(`bbacc60b` 이전)과 이 센서 머리말에 `[[슬러그]]` 인용을 하나씩 넣었다가 지시(새 인용 금지)를 확인하고 뺐습니다. D-13 쪽은 이미 커밋된 뒤여서 별도 커밋 `bbacc60b`(`test(plan70): D-13 새로 더한 시험 설명에서 [[슬러그]] 인용을 지운다`)로 정리했고, 이 센서는 커밋 전에 뺐습니다. `test_memory_citations_resolve` 통과를 확인했습니다.
- 남은 문제: 없음.

## 5. D-42 센서 (PolicySnapshot 레벨 필드 부재, autonomy_state 읽기 0건)

- 커밋: `22bb62af` `test(plan70): D-42 승급 승인이 판정에 쓰이지 않는다는 현재 사실을 센서로 고정한다`. 새 파일 `test/harness/test_autonomy_promotion_is_not_read.py`(22개, 약 1초, PG 불필요). 화면 문구는 다른 담당이 고칩니다(`45ededc8`).
- 재확인(HEAD): `PolicySnapshot`(`src/domain/interfaces/ports/policy.py`)의 레벨 관련 필드는 숫자 한도 `autonomy_limits` 하나뿐이고 `autonomy_level`은 없습니다. `parts._autonomy_for`(`composition/parts.py:2788`)가 `ctx.policy.autonomy_level`을 읽으므로 항상 기본값입니다. 호출은 `composition/runtime.py:2466` 한 곳이고 기본값은 `AutonomyLevel.L3`입니다. `src`에서 `autonomy_state`가 나오는 곳은 `api/eval_promotion.py`의 쓰기 2건(1662, 1714행의 `INSERT INTO autonomy_state`)과 `persistence/supabase_repo.py:32` 허용 표 목록 1건이고 읽는 코드는 0건입니다.
- 두 시험 묶음(둘 다 지금 통과, 신규 시험 파일이므로 RED 대신 특성화 시험이고 변이로 감도를 확인함):
  - 판정 쪽: (a) `PolicySnapshot`에 레벨 필드가 없음(`autonomy`나 `level`이 든 필드는 `autonomy_limits`뿐), (b) `_autonomy_for`가 한도 0, 한도 여럿, 다른 정책 필드 등 어떤 스냅샷에도 기본값을 돌려주고 기본값을 L2로 바꾸면 따라감, (c) 양성 대조: 정책이 `autonomy_level="L1"`을 실으면 L1을 돌려줌(채우는 쪽이 없는 것이지 함수가 입력을 무시하는 것이 아님), (d) 운영 조립이 `_autonomy_for(ctx, default=AutonomyLevel.L3)`를 정확히 한 곳에서 호출.
  - 저장 쪽: (e) `src`(`.py`와 마이그레이션 밖 `.sql`) 안 코드에서 `autonomy_state`를 읽는 모양(`query/select/get/fetch` 호출, `FROM`/`JOIN`)이 0건, (f) 쓰는 모양 전부를 정확한 집합으로 고정(`eval_promotion.py` 쓰기 2, `supabase_repo.py` 이름 1). 이 둘로 스캔이 눈을 떴는지와 새 사용을 동시에 봅니다. 읽기 감지 모양 13가지(호출, SQL, docstring, 주석, 비슷한 이름의 표 `autonomy_states`)를 매개변수 시험으로 확인.
- 읽기가 생기는 날의 안내(시험 설명에 적음): 기존 `autonomy_state` 행 비우기 또는 재승인, 행이 없을 때 기본값 L3에서 L2로의 결정, `escalated`를 소비하는 하류 처리, 이 센서를 '승인한 레벨이 판정에 쓰인다'는 인수 시험으로 교체.
- 변이: M1 `PolicySnapshot`에 `autonomy_level` 필드 추가는 (a)만 빨개짐(필드가 있어도 값이 None이면 기본값이 나오므로 (b)는 통과하는 것이 맞음), M2 `_autonomy_for`가 입력을 읽지 않으면 (c)만 빨개짐, M3 운영 호출의 기본값을 L2로 바꾸면 (d)만 빨개짐. `src`에 임시로 `repo.query("autonomy_state")` 파일을 두면 (e)와 (f)가 빨개졌고 임시 파일은 지웠습니다(`git status`로 확인). 변이 중 `policy.py`, `parts.py`, `runtime.py`는 변이 도구가 원복했고 `git status`가 깨끗함을 확인했습니다.
- 확인: `ruff check`, `ruff format --check` 통과, `pytest` 이 파일 22 passed. 같은 묶음으로 `test_memory_citations_resolve`, `test_promotion_surface_is_ungated`, `test_clean_arch_boundaries` 포함 40 passed.
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: Phase 3.2 표 D-42의 코드 쪽 센서 완료. 읽기를 연결하는 결정(선택지 1)이 나면 이 파일의 (a), (b), (d), (e), (f)를 인수 시험으로 바꿉니다. 선택지 1을 고르지 않으면 이 센서가 그대로 유지돼도 됩니다.
- 남은 문제: 없음. 같은 파일을 쓰는 `dead-code-inventory-20261007.md:697`의 '정책 스냅샷에서 온다' 문구 정정은 문서 묶음의 몫입니다(이 담당 범위 밖).

## 공통: 변경 파일, 실행한 시험, PG 재실행 필요, 미해결

### 커밋 (시간순)

| 항목 | 커밋 | 종류 |
|---|---|---|
| D-57 | `ac5c807d` | fix |
| D-13 | `e12b4207` | fix |
| D-55 | `a4c4926e` | test |
| D-13 후속(새 `[[슬러그]]` 인용 제거) | `bbacc60b` | test |
| D-45 | `b670c836` | test |
| D-42 센서 | `22bb62af` | test |

### 변경 파일 (이 담당)

- `src/domain/services/checkpoint_safety.py`(`mask_identity_in_model_text` 추가), `src/infrastructure/agents/work_engine.py`(`_verdict_dict`가 `rationale`, `signal`을 가림)
- `src/domain/interfaces/ports/state_runtime.py`, `src/domain/interfaces/ports/__init__.py`(Checkpointer 포트와 재수출 삭제), `src/infrastructure/kernel/run_state_store.py`(머리말 문구)
- 시험: `test/security/test_work_engine_checkpoint_safety.py`, `test/unit/domain/test_checkpoint_safety.py`, `test/unit/domain/test_runtime_contracts.py`, `test/harness/test_declared_surface_has_a_runtime_path.py`, `test/harness/test_work_engine_context_gaps.py`, 새 파일 `test/harness/test_sensor_tables_have_a_writer.py`, 새 파일 `test/harness/test_autonomy_promotion_is_not_read.py`
- 변이 도구와 측정 스크립트(레포 밖): `scratchpad/plan70/p3_mutate.py`, `p3_mut_d57.json`, `p3_mut_d13.json`, `p3_mut_d55.json`, `p3_mut_d45.json`, `p3_mut_d42.json`, `p3_measure_d57.py`, `p3_measure_d45.py`

### 실행한 확인

- `uv run ruff check`, `ruff format --check`: 바꾼 파일 전부 통과. `uv run mypy`: 698개 파일 통과(마지막 실행).
- 마지막 합동 `pytest`(바꾼 파일 전부와 `test_security_gate_scope`, `test_memory_citations_resolve`, `test_clean_arch_boundaries`, `test_harness_selfcheck`, `test_security_skip_guard`): `204 passed, 2 xfailed`(xfail은 D-57 계좌번호와 D-55). 전체 스위트는 실행하지 않았습니다.
- 지시에 있는 보안 게이트 기준선 영향: 보안 표시 시험을 더했을 뿐(`test_work_engine_checkpoint_safety.py`의 6개 시험 추가) 지우지 않았습니다. 기준선은 하한이므로 올릴 필요 없음(`test_security_gate_scope` 통과). 단 새 보안 시험이 쌓여 10% 표류를 넘으면 그때 올립니다.

### PG 재실행 필요

없음. PG 시험 파일을 바꾸지 않았습니다. 다만 `_verdict_dict`를 지나는 PG 시험 `test/integration/test_work_engine_gate_outcome_pg.py`, `test/integration/test_automation_creates_a_bound_run_pg.py`는 PG 묶음이 다음에 돌릴 때 함께 확인하면 좋습니다(필수 아님).

### 지시와 다르게 한 점, 주 세션이 알아야 할 점

1. **D-13 `Outbox` 적합 확인 함수를 두지 않았습니다.** `OutboxService`가 포트를 만족하지 않아(D-55) 확인 함수를 쓰면 mypy가 깨집니다. 대신 센서가 `Outbox`를 이름만으로 어댑터로 세지 않게 하고 `_PORTS_WITHOUT_AN_ADAPTER`에 등재했습니다(보고서 권고 (iii)). 계획서 문구 '`Outbox`에 mypy 적합 확인을 둡니다'는 정정이 필요합니다.
2. **D-57 `signal`도 가렸습니다.** 지시는 `rationale`이었으나 같은 상태에 영속되는 모델 작성 문장 `signal`(M1 확인 요청 문구)도 같은 위험이라 함께 걸었습니다.
3. **D-57 계좌번호는 가려지지 않습니다.** 기존 감지·가림 함수가 계좌번호 모양을 모릅니다. 새 규칙을 만들지 않기로 했으므로 `xfail(strict)`로 등재했습니다. 계좌번호까지 막으려면 별도 결정이 필요합니다.
4. **D-55 xfail에 `raises=TypeError`를 더했습니다**(reason 문구는 지시 그대로).
5. 새 `[[슬러그]]` 인용은 넣지 않았습니다(실수로 두 번 넣었다가 뺐습니다. D-13 쪽은 이미 커밋돼 `bbacc60b`로 정리).
6. 커밋 꼬리말은 시스템 지침에 따라 `Co-Authored-By: Claude Sonnet 5.5`로 했습니다(지시서의 Opus 5.5 문구 대신. 이 브랜치의 다른 커밋도 같은 문구입니다).

### 작업 중 겪은 함정 (다음 담당 참고)

- Windows에서 Python `Path.write_text`는 `\n`을 CRLF로 바꿉니다. 바이트로 읽고 써야 `*.py text eol=lf` 규약과 LF 바이트 digest 시험이 안전합니다(한 번 CRLF로 썼다가 커밋 전에 LF로 되돌림).
- Bash heredoc 안의 Python 문자열에서 `\\b`가 `\x08`(백스페이스)로 변해 정규식이 조용히 깨졌습니다. 정규식이나 백슬래시가 든 코드는 heredoc 대신 Write 도구로 파일을 만든 뒤 실행합니다.
- `ruff E501`은 한글을 폭 2로 셉니다. 한글 docstring은 한 줄에 약 40자 안팎으로 접어야 합니다.
- 변이 도구의 `write_bytes` 원복이 Windows에서 한 번 `OSError`로 실패했습니다. 지금은 재시도와 `git restore` 대체가 들어 있습니다.
- 보안 게이트 기준선 시험 `test_the_baseline_has_not_drifted_far_behind_reality`는 다른 담당이 보안 시험 파일을 지우는 중에 한 번 실패했다가 이후 통과했습니다(주변 상태).
