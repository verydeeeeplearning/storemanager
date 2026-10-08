# PLAN_70 Phase 3 PG 묶음 실행 결과

상태: 완료 (D-52 `22ed4d60`, D-54 `09b2af74`, D-04 `584c0026`, Python 묶음 PG 재실행 85 passed)

## 0. 사전 확인 (docker, DB, skip 수)

- `docker ps`: `storeos-plan68-db-20261003` Up 39 minutes (healthy). 시작 HEAD `2b36bbd0`, 작업 트리는 미추적 3개(`.ignore`, `docs/biz/...`, `tmp/`)만 있었습니다.
- 환경 변수: 공통 지침의 `STOREOS_TEST_ADMIN_DSN`, `STOREOS_TEST_APP_DSN`, `STOREOS_TEST_SANDBOX_CONTROL_DSN`, `PYTHONUTF8=1`.
- 기준선: `pytest test/integration/test_dossier_case_pg.py -rs` 결과 `5 passed`, skip 0건(DB 연결 정상).

## 1. D-52 운영 dossier 취소 경로 PG 시험

- 커밋: `22ed4d60` (`test(plan70): D-52 ...`, 파일 1개 `test/integration/test_dossier_case_pg.py` +380줄, 제품 코드 수정 없음). 커밋 끝 줄의 공저자 표기는 시스템이 지정한 `Claude Sonnet 5.5`로 썼습니다(공통 지침에는 `Opus 5.5`로 적혀 있었습니다).
- 제품 결함: 없음. 새 시험 4개 함수(파라미터 포함 6건)는 처음부터 초록이었습니다(특성화 시험).
- 추가한 시험(모두 `@pytest.mark.security`, `test/integration/test_dossier_case_pg.py`):
  1. `test_cancelling_a_researching_case_closes_its_job_and_rejects_later_reservations[queued|running]`
  2. `test_cancel_after_the_job_completed_keeps_the_result_and_still_cancels_the_case`
  3. `test_cancel_before_completion_makes_the_worker_lose_and_leaves_no_result`
  4. `test_concurrent_cancel_and_complete_leave_exactly_one_terminal_job_state[cancel|complete]`
- 준비 헬퍼 `_researching_case`는 운영과 같은 결속 경로(`DossierResearchProducer` + `PostgresDossierJobLink`)로 `dossier_researching` 케이스를 만듭니다. 보고서의 'helpers를 `test/builders.py`로 옮기기'는 하지 않았습니다. 생산자가 모델 요청을 직접 만들고 예약 요청은 `build_agent_model_request`로 만들 수 있어서 `test_deep_agent_jobs_pg.py`의 `_specialist/_request/_lease_parent`가 필요하지 않았습니다. 공용 파일과 다른 담당의 파일을 건드리지 않았습니다.
- 시험 작성 중 확인한 사실(보고서에 없던 것):
  - 링크 어댑터의 시계를 실제 현재 시각으로 두면 서비스 시계(`_NOW`, 2026-07-14)와 어긋나 도메인이 `dossier time cannot move backwards`로 취소를 422(`invalid_grant_data`)로 거절합니다. 시험 준비에서 같은 시계를 쓰게 했습니다(제품 결함이 아니라 시험 시계 불일치).
  - 예산 예약은 run에 얼린 정책의 `budget_caps`가 있어야 허용됩니다(`make_run_context`의 기본 정책에는 상한이 없어 `model budget policy mismatch`). 시험 준비에서 정책에 상한을 줬습니다.
  - 경쟁 시험은 대기열 순서가 결정적이었습니다. cancel을 먼저 대기시키면 cancelled(complete는 `DeepAgentCancelled('Deep Agent completion lost its lease')`), complete를 먼저 대기시키면 completed가 3회 반복에서 매번 같았습니다. 단언은 순서와 무관하게 썼습니다.
  - 첫 실행에서 경쟁 시험이 멈췄습니다(`with ThreadPoolExecutor` 종료가 잠금을 기다리는 스레드를 기다림). 잠금 해제를 `finally`로 옮겨 고쳤습니다. 이 과정에서 잠금을 쥔 백엔드를 `pg_terminate_backend`로 끊어 멈춘 실행을 풀었습니다(시험용 DB).
- 변이(보고서의 3개 + 추가 2개, 모두 적용 후 원본으로 복구하고 `cmp`로 바이트 동일 확인, `git diff --stat -- src/` 빈 결과):
  | 변이 | 내용 | 결과 |
  |---|---|---|
  | M1 | `grants.py` `if row["deep_agent_job_id"] is not None:` → `if False:` | 5 실패, 1 통과. 실패: 시험 1 두 변형(`assert 'queued' == 'cancelled'`, `assert 'running' == 'cancelled'`), 시험 3, 경쟁 2건. 통과한 것은 시험 2(완료 뒤 취소는 분기를 지나지 않아 통과가 맞음) |
  | M2 | 취소 UPDATE의 `AND status IN ('queued','running')` 제거 | 2 실패: 시험 2, 경쟁[complete]. 원인 `InsufficientPrivilege: deep agent terminal job is immutable`(DB 트리거) |
  | M3 | 보고서 그대로 `deep_agent_jobs.py complete`의 `status='running'` 조건만 제거 | **6개 모두 통과. 시험이 빨개지지 않음.** 취소가 `lease_owner`와 `lease_expires_at`도 NULL로 만들어 그 두 조건이 따로 완료를 거절하기 때문(방어가 겹쳐 있음) |
  | M3c | `complete`의 자격 검사 전체(`if cur.fetchone() is None: raise DeepAgentCancelled`)를 끔 | 2 실패: 시험 3, 경쟁[cancel]. 원인 `CheckViolation: deep agent result requires a running job`(DB 트리거 `enforce_deep_agent_result_insert`가 마지막 방어) |
  | M4 | cancelled 이벤트 삽입 블록(`if cur.fetchone() is not None:`)을 끔 | 4 실패: 시험 1 두 변형, 시험 3, 경쟁[cancel] |
  - 보고서의 변이 3은 시험 3을 빨갛게 만들지 못합니다. 따라서 시험 3의 감도 증거는 M3c입니다. 방어가 `status`, `lease_owner`, `lease_expires_at`, DB 트리거 네 겹이라는 점을 계획서/보고서에 반영할 수 있습니다.
- 실행한 명령과 결과(모두 PG 환경 변수 적용):
  - `pytest test/integration/test_dossier_case_pg.py -rs`: 11 passed(기존 5 + 신규 6), skip 0
  - `pytest test_dossier_case_pg, test_deep_agent_jobs_pg, test_dossier_runner_pg, test_dossier_producer_pg, test_grants_entitlements_pg, test/e2e/test_grant_dossier_completion`: 32 passed, skip 0, 1.2분
  - `pytest test/harness/test_security_gate_scope.py`: 5 passed
  - `ruff check`, `ruff format --check`(바뀐 파일): 통과. `mypy` 전체: 697 source files 이슈 없음
- PG 재실행 필요 목록: 없음(이 항목은 PG 묶음이 직접 실행했습니다).
- 남은 문제 / 관찰:
  - `PostgresGrantService.attach_dossier_artifact`(`grants.py`)는 호출처가 0건입니다(보고서 관찰 그대로). 호출처가 생기면 케이스 단위 경쟁(취소 후 `attach_artifact`는 도메인 `IllegalTransition`)을 추가로 재야 합니다.
  - 변이 중 `deep_agent_jobs.py` 복구 때 한 번 `cp: Permission denied`가 났습니다(다른 프로세스가 잠깐 파일을 열고 있었던 것으로 보임). 재시도로 복구했고 `cmp`로 원본과 같음을 확인했습니다.

## 2. D-54 spans_for_documents 테넌트 조건 PG 시험

- 커밋: `09b2af74` (`test(plan70): D-54 ...`, 파일 1개 `test/integration/test_document_revision_lifecycle_pg.py` +93줄, 제품 코드 수정 없음).
- 제품 결함: 없음. 새 시험 2개는 처음부터 초록이었습니다(특성화 시험). 선택 시험 C(`PostgresGroundingRepository.spans_for_documents`)는 보고서가 '운영 호출처가 없어 우선순위 낮음'이라 적어서 넣지 않았습니다.
- 추가한 시험(모두 `@pytest.mark.security`) 와 보조 함수 `_tenant_b_cites_the_same_document`(테넌트 B 멤버십, `_plan(DB_TENANT_B)` 심기, 같은 내용 문서, `link_source`로 같은 0쪽 인용. 같은 `doc_id`가 아니면 시험이 공허해지므로 `old_b[1].digest == old[1].digest`를 단언):
  1. `test_another_tenants_identical_citation_is_never_flagged`: A의 `reviews`는 `fridge_temp` 1건, B의 `reviews`는 `()`, `standard_revision_reviews`는 `{A: 1}`뿐.
  2. `test_spans_for_documents_never_returns_another_tenants_rows_even_for_that_tenants_track`: `_RevisionTransaction(cur, {"old_track_id": <B의 track>, "submitted_store_id": None}, {})`를 admin 연결에서 직접 불러 `tenant_id=B`(대조)는 B의 `fridge_temp` 0쪽 1건, `tenant_id=A`는 `()`.
- 시험 작성 중 확인한 사실: `PostgresDocumentRevisions.reviews`는 list가 아니라 tuple을 돌려줍니다(처음에 `== []`로 써서 한 번 실패, 시험 쪽 수정).
- 변이(적용 후 `cp`로 원본 복구, `cmp`로 바이트 동일 확인):
  | 변이 | 내용 | 결과 |
  |---|---|---|
  | M1 | `spans_for_documents` SQL에서 `s.tenant_id=%s`(와 인자)만 제거 | 시험 2만 실패(`foreign`이 `()`가 아님). 시험 1은 통과. 보고서 예측과 같음 |
  | M2 | `s.tenant_id=%s`와 `s.track_id=%s`를 둘 다 제거 | 시험 1과 2 모두 실패. 1은 `ForeignKeyViolation: standard_revision_reviews ... not present in operation_template_items`(B의 항목을 A 이름으로 열려다 FK에서 막힘), 2는 대조 단언이 1건이 아니라 3건 |
  | M3 | `_document`의 `j.tenant_id=%s`(와 인자) 제거 | **18개 모두 통과. 기존 `test_failed_or_foreign_document_cannot_be_attached`가 빨개지지 않음.** `okf_ingest_jobs`에 `tenant_isolation` RLS(`0011_okf_ingest.sql:37-39`, FORCE)가 있고 app 역할 연결에서는 RLS가 먼저 다른 테넌트 행을 거르기 때문 |
  - M3 해석: `_document`의 테넌트 조건은 app 경로에서는 RLS가 가려서 시험이 감지하지 못합니다. 이 조건이 유일한 방어가 되는 곳은 service-role로 도는 `drain_document_revisions`의 `_document` 호출(`document_revisions.py:617-618`)인데, 그 호출의 `row["old_track_id"]`는 `document_revision_requests` 행에서 오고 제출 때 app 경로가 검증합니다. 이 경로의 조건을 재는 시험은 이번 범위에 넣지 않았습니다(보고서 처리안 밖). 필요하면 별도 항목입니다.
- 실행한 명령과 결과: `pytest test/integration/test_document_revision_lifecycle_pg.py test/harness/test_distribution_engine_gaps.py test/unit/domain/test_document_revision_provenance.py test/unit/domain/test_runtime_contracts.py test/harness/test_security_gate_scope.py -rs` 79 passed, skip 0. `ruff check`, `ruff format --check` 통과. `mypy` 전체 697 source files 이슈 없음.
- PG 재실행 필요 목록: 없음.

## 3. D-04 출처 검증 쓰기 거절 PG 시험과 new_source_receipt 정리

- 커밋: `584c0026` (`fix(plan70): D-04 ...`, 파일 5개 +108/-50).
- 제품 결함: 없음(보고서대로 쓰기와 읽기 모두 이미 출처를 검증함). 새 PG 시험은 처음부터 초록이었습니다(특성화 시험).
- 추가한 시험: `test/integration/test_manager_source_inbox_pg.py::test_the_writer_refuses_an_unsupported_source_and_stores_nothing`(`@pytest.mark.security`). `seed_tenants`, `pg_admin`, `app_conn_factory`만 쓰고 이 파일의 무거운 `env` 픽스처는 쓰지 않습니다. 지원 출처 `finance.sales`가 같은 호출 구성으로 1행 저장되는 대조를 먼저 두고, `pos.sales`와 `finance.unknown_table`은 `InvalidValue("this source does not publish manager receipts")`이며 행이 늘지 않음을 admin 연결로 셉니다.
- 변이(적용 후 `cp` 복구, `cmp`로 바이트 동일 확인):
  | 변이 | 내용 | 결과 |
  |---|---|---|
  | M1 | `insert_source_receipt`의 `if not is_supported_receipt_source(source):`를 `if False:`로 | 실패 `Failed: DID NOT RAISE InvalidValue` |
  | M3 | 같은 조건을 `if is_supported_receipt_source(source):`로 뒤집음 | 실패. 대조 쓰기(`finance.sales`)가 `InvalidValue`로 거절됨 |
  - 검사를 INSERT 뒤로 옮기는 변이는 시험하지 않았습니다. 그 변이는 호출자 트랜잭션이 롤백되므로 관찰 가능한 동작이 같아 시험이 초록으로 남을 것입니다(시험은 '거절되고 행이 남지 않는다'는 결과를 고정하고 검사 순서는 고정하지 않음).
- `new_source_receipt` 정리:
  - 삭제 전 `git grep -n -w new_source_receipt -- ':!archive/reference'` 결과: `src/domain/entities/source_event_receipt.py:122`(정의), 시험 3파일 `test/unit/application/test_consume_manager_source_events.py:20,38`, `test/unit/domain/test_manager_event_mapping.py:16,54`, `test/unit/domain/test_source_event_receipt.py:22,49`. 나머지는 `docs/release/plan68·plan70` 아래 기록 문서뿐이었고 기록이라 고치지 않았습니다. 삭제 뒤 `git grep -w new_source_receipt -- src test scripts web`은 0건입니다.
  - 3파일의 `_receipt` 보조가 `SourceEventReceipt` 생성자를 직접 부릅니다(호출 시그니처는 그대로). 생성자는 저장된 행을 읽어야 해서 출처를 검사하지 않는다는 사실을 `is_supported_receipt_source` 설명에 남겼습니다.
  - 삭제된 단언: `test_source_event_receipt.py::test_only_supported_human_finance_and_staff_writers_create_receipts`의 '팩토리가 `pos.sales`에 `InvalidValue`' 2줄. 같은 거절을 이제 위 PG 시험이 쓰기 함수로 잽니다. 이 시험은 보안 표시가 없고, 지운 시험 함수는 없습니다. 주의: 이 단언은 PG 없이 도는 기본 실행에서는 더 이상 없습니다. 쓰기 쪽 거절은 PG 환경(CI의 `STOREOS_REQUIRE_PG=1`)에서만 시험됩니다. 가짜 커서를 쓰는 단위 시험으로 옮길 수 있으나 이번 범위에 넣지 않았습니다.
- 실행한 명령과 결과:
  - `ruff check`, `ruff format --check`(바뀐 5개 파일) 통과, `mypy` 전체 698 source files 이슈 없음
  - 단위+하네스 5파일(`test_source_event_receipt`, `test_manager_event_mapping`, `test_consume_manager_source_events`, `test_clean_arch_boundaries`, `test_security_gate_scope`): 50 passed
  - PG 6파일(`test_manager_source_inbox_pg`, `test_margin_entry_manager_events_pg`, `test_schedule_reply_receipts_pg`, `test_manager_source_event_tick_e2e_pg`, `test_manager_source_claim_commit_wait_pg`, `test_schedule_reply_source_events_pg`): 52 passed, skip 0, 9분 51초
- 참고: 단위+하네스를 처음 돌렸을 때 `test_security_gate_scope`가 '225개로 줄었다(기준 228)'로 한 번 실패했습니다. 다른 담당이 D-09, D-14로 보안 표시 시험 파일을 지우고 기준선 상수를 낮추는 도중(작업 트리 미커밋 변경)이었고, 몇 분 뒤 다시 돌리자 5 passed였습니다. 제 변경과 무관합니다.
- PG 재실행 필요 목록: 없음.
- 계획서에 반영할 내용(PLAN_70은 고치지 않았습니다):
  - 3.0 표/3.2 표: D-04는 '다'에서 '가'로 바뀌어 완료(커밋 `584c0026`)로 적을 수 있습니다. 내용은 쓰기 쪽 시험 1개 추가와 시험 전용 팩토리 삭제입니다.
  - 6.2에 추가할 문장(보고서 제안 그대로): '깨우기 use case는 원천 영수증을 대상 업무에 연결하기 전에 `is_supported_receipt_source`로 출처를 검사하고, 미지원 출처는 run을 만들지 않고 영수증을 `unsupported_source`로 격리합니다. 쓰기 쪽 `insert_source_receipt`의 미지원 출처 거절도 시험으로 고정합니다.' 이제 뒷 문장은 `test_the_writer_refuses_an_unsupported_source_and_stores_nothing`이 고정합니다. 읽기 쪽 격리는 쓰기 경로를 거치지 않고 들어온 행에 대한 두 번째 방어이므로 Phase 6의 깨우기 use case가 `consume_manager_source_events`를 대체해도 유지해야 합니다.
  - 보안 시험 함수는 D-52(4개 함수, 파라미터 포함 6건), D-54(2개), D-04(1개)로 모두 7개 함수가 늘었습니다. 보안 기준선(`test_security_gate_scope.py`)은 하한이라 올리지 않았습니다. 기여 파일 수는 D-54가 `test_document_revision_lifecycle_pg.py`(커밋 전에는 보안 표시 0건)를 새로 더해 +1입니다. 나머지 두 파일은 이미 보안 표시가 있었습니다(`test_manager_source_inbox_pg.py`는 보안 관련 줄이 3건 있었으나 마커 여부는 따로 확인하지 않았습니다).
- 남은 문제: 없음.

## 4. Python 묶음의 PG 재실행 필요 목록

- 근거: `p3-run-py.md`의 상태가 '9개 항목 모두 완료'였고 '## PG 재실행 필요'에 10개 파일이 적혀 있어 실행했습니다. 같은 실행에 `p3-run-del.md`(D-09)가 'PG 재실행 필요(PG 묶음 담당)'로 적은 파일 1개와 `p3-run-guard.md`가 언급한 파일(Python 목록과 겹침)을 함께 넣었습니다. 그 두 파일은 완료 표시를 기다리지 않았습니다.
- 실행: `pytest <11개 파일> -rs --tb=short`(PG 환경 변수 적용, 한 프로세스), 소요 3분 30초, 결과 **85 passed, skip 0**. 수집 개수의 합이 85로 같아 빠진 시험이 없습니다.
- 파일별 시험 수(모두 통과):
  | 출처 | 파일 | 시험 수 |
  |---|---|---|
  | py D-01 | `test/integration/test_work_engine_gate_outcome_pg.py` | 2 |
  | py D-01 | `test/integration/test_automation_creates_a_bound_run_pg.py` | 8 |
  | py D-33 | `test/integration/test_tick_runtime.py` | 18 |
  | py D-33 | `test/integration/test_graph_checkpointer_durable.py` | 4 |
  | py D-33 | `test/security/test_checkpoint_tenant_isolation.py` | 9 |
  | py D-33 | `test/security/test_checkpoint_retention_pg.py` | 1 |
  | py D-51 | `test/integration/test_hq_author_order_pg.py` | 10 |
  | py D-51 | `test/integration/test_manager_recurring_preview_pg.py` | 4 |
  | py D-51 | `test/integration/test_operation_effective_declaration_pg.py` | 15 |
  | py D-51 | `test/integration/test_run_queue_claim_limit_pg.py` | 8 |
  | del D-09 | `test/integration/test_automation_to_graph_run_pg.py` | 6 |
- 실행 시점의 작업 트리: HEAD `b670c836`(D-45 등 다른 담당 커밋 포함), 미커밋은 다른 담당의 `test/unit/deploy/test_recurring_worker_packaging.py` 1개뿐이었습니다.
- 실패: 없음. 시험을 고치거나 되돌린 것도 없습니다.
- 한계: Python 묶음은 '완료' 이후에도 작업 트리에서 계속 고치는 경우가 있어(D-01 후속으로 `work_engine.py`, `checkpoint_safety.py`가 미커밋 상태였던 시점이 있었음) 위 85건은 실행 시점의 HEAD와 작업 트리 기준입니다. 그 뒤 바뀐 PG 시험 파일이 있으면 다시 돌려야 합니다.

## 5. 계획서에 반영할 내용

PLAN_70은 고치지 않았습니다. 주 세션이 반영할 내용입니다.

1. 3.2 표 D-52: 완료, 커밋 `22ed4d60`. 운영 취소 경로(`grants.py` `cancel_dossier`)의 job 결속 분기를 PG 시험 4개 함수(파라미터 포함 6건)로 고정. 제품 결함 없음. 방어가 겹쳐 있음(`complete`는 `status`, `lease_owner`, `lease_expires_at` 세 조건과 DB 트리거 `deep agent result requires a running job`이 각각 거절)을 시험 주석이 아니라 변이 표(M3 통과, M3c 실패)로 확인했습니다.
2. 3.2 표 D-54: 완료, 커밋 `09b2af74`. `_RevisionTransaction.spans_for_documents`의 테넌트 조건을 시험 2개로 고정. 공개 경로 시험은 안쪽 벽(`s.tenant_id`)을 못 재고 직접 호출 시험만 잰다는 점이 변이 M1로 확인됨. 남은 공백: `_document`의 `j.tenant_id`는 app 경로에서 RLS가 가려 기존 시험이 못 재고(M3 통과), service-role로 도는 `drain_document_revisions` 경로에서만 유일한 방어가 됨. 별도 항목으로 등재할지 결정이 필요합니다.
3. 3.2 표 D-04: 완료, 커밋 `584c0026`. 위 3절의 '계획서에 반영할 내용' 그대로(분류 다에서 가로, 6.2 문장 보강, 읽기 쪽 격리는 Phase 6 이후에도 유지).
4. 보안 시험 함수 +7(D-52 4, D-54 2, D-04 1), 기여 파일 +1(D-54). 보안 게이트 기준선은 하한이라 올리지 않음. 다른 담당의 D-09, D-14가 보안 표시 시험을 지우면서 기준선 상수를 낮추는 중이라 최종 값은 주 세션이 `test_security_gate_scope.py`의 실측으로 확인해야 합니다.
5. PG 재실행: Python 묶음의 목록 10개 파일 + D-09의 1개 파일, 85건 모두 통과(4절).
6. Phase 3 PG 시험 소요 참고: `test_manager_source_event_tick_e2e_pg.py` 등 매니저 e2e 6파일은 합쳐 약 10분(52건)이라 PG 묶음의 대표 실행 시간이 깁니다.

## 상태

완료. 항목 3개 모두 커밋했고(`22ed4d60`, `09b2af74`, `584c0026`), 되돌림과 보류는 없습니다. 이 묶음이 만든 변이 파일은 모두 원본과 바이트 동일하게 복구했습니다(`cmp`, `git diff --quiet` 확인).
