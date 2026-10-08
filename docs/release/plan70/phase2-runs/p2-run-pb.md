# PLAN_70 Phase 2 실행 기록 PB (묶음 C7a, C1c, C3, C6, C7b)

작성 시작: 2026-10-07. 묶음을 마칠 때마다 이 파일을 갱신한다.

## 진행 상태

| 묶음 | 상태 | 커밋 |
|---|---|---|
| C7a | 완료 | `486f4220` |
| C1c | 완료 | `24eedb10` |
| C3 | 완료 | `e6781502` |
| C6 | 완료 | `20cc0c8d` |
| C7b | 완료 | `2d3d42e5` |
| 종합 실행 | 완료 | 3 failed(기준선), 7778 passed |

## 묶음 C7a
- 커밋: `486f4220` (3개 파일, 502 추가 1 삭제). 삭제는 없고 시험만 추가했습니다.
- 센서 변경 없음 (RED 단계 생략). 시험 추가 묶음이라 특성 시험이 현재 코드에서 통과해야 하고, 대신 아래 변이 확인으로 시험이 실제로 실패하는지 쟀습니다.
- 기존 시험이 단언하던 것: `test_privilege_escalation.py`는 `context.py`의 `ingest_untrusted`가 untrusted 주입 6종으로 role과 tenant를 바꾸지 못하고, `spawn_subagent`가 부모의 actor와 tenant를 그대로 전파하고 부모 메시지를 상속하지 않으며, `build_context`가 identity와 actor의 tenant 불일치를 거부하는지 쟀습니다. `test_identity.py`는 `RuntimeIdentity` 필드가 모두 채워지는지와 subagent로 identity가 전파되는지 쟀습니다. 둘 다 `src/` 호출처가 0건인 모듈만 대상으로 했습니다.
- 운영 경로 조사 결과
  - 불변식 1(호출자 입력이 actor, tenant를 바꾸지 못한다)의 운영 경로는 `RunContextResolver.resolve`(`src/application/run_context.py:82-122`)와 run 생성 경계 `PostgresRunStateStore.create`(`src/infrastructure/kernel/run_state_store.py:309-370`, 검증은 `_validate_snapshot_bundle` 138-208)입니다. identity와 policy는 `graph_runs` 행에서만 복원되며, 입구는 `run_id, scope, lease_owner, run_version, model_call_id`만 받습니다.
  - 불변식 2(하위 에이전트가 부모 권한을 넘지 못한다)는 운영 경로에 하위 에이전트 개념이 있어 잴 수 있었습니다. MON-03 조사 job(Deep Agents)이 부모 run의 문맥을 `RunContextResolver.resolve`로 복원하고 `_verify_frozen_authority`로 tenant, 핀, 모델, capability를 대조합니다(`src/infrastructure/agents/dossier_graph_seam.py:163-186` 검증, 226-250 호출, 조립은 `src/infrastructure/composition/runtime.py:2058-2075`). 자식 에이전트는 `tools=[]`로 서고(`dossier_graph_seam.py:244`) 모델 호출은 부모 ctx의 identity, policy, 예산으로 게이트웨이를 지납니다(`src/infrastructure/agents/model_seam.py:157-175`). DB 쪽에는 `0033_deep_agent_jobs.sql:95-129`의 `enforce_deep_agent_parent_freeze` 트리거가 있습니다.
- 추가한 시험
  - `test/security/test_run_context_authority.py` (`pytestmark = [pytest.mark.security]`, 31건). 불변식 1은 자유 텍스트 필드(`lease_owner`, `model_call_id`)에 담은 적대적 문자열 4종이 identity와 policy로 새지 않는 것, 다른 tenant의 scope가 identity를 바꾸지 않는 것, `resolve`와 `resolve_reference`의 입구에 identity를 실을 매개변수가 없는 것, 생성 경계가 인증 scope와 다른 tenant의 identity나 policy를 거부하는 것(양성 대조 포함), 도구 인자에 실은 actor, tenant 주장과 다른 tenant의 identity가 든 도구 호출이 `DENY`되는 것을 잽니다. 불변식 2는 job이 부모와 다른 tenant, 핀 8종, capability를 주장하면 모델과 저장소를 세우기 전에 거부되는 것, worker가 주입받은 scope로만 부모를 읽는 것, 맞는 job이 부모의 복원된 identity, policy, 예산으로 서고 도구를 받지 않는 것, 자식의 모델 호출이 부모의 identity, policy, 예산으로만 게이트웨이에 가는 것, 하위 작업 수 상한(`max_subagents`)과 위험 등급 상한이 호출자 입력이 아니라 얼어붙은 정책과 capability 정의에서 오는 것을 잽니다.
  - `test/integration/test_run_context_resolver.py`에 PG 시험 2건(보안 표시)을 추가했습니다. 다른 tenant의 scope로는 run 문맥을 복원하지 못하는 것(RLS, `KeyError`)과 얼어붙은 identity의 tenant를 superuser도 바꾸지 못하는 것(`enforce_graph_run_snapshot_immutability` 트리거)입니다.
  - `TESTING.md` P3 Identity 행에 새 시험 파일을 추가했습니다.
- 변이 확인(운영 코드를 잠시 바꿔 시험 실패를 확인하고 `git restore`로 되돌림, 이후 `git status`로 깨끗함을 확인)
  - M1 `resolve`가 호출자 scope의 tenant를 identity에 덮어씀: `test_a_scope_naming_another_tenant_does_not_rewrite_the_frozen_tenant` 1건 실패.
  - M2 `model_call_id`가 `actor_id`를 덮어씀: `test_free_text_claim_fields_never_reach_identity_or_policy` 4건 실패.
  - M3 `resolve`에 `tenant_id` 매개변수 추가: 입구 매개변수 시험 1건 실패.
  - M4 `_validate_snapshot_bundle`의 tenant 대조 제거: 생성 거부 시험 3건 실패. M4b identity만 대조하게 바꿈: `policy-of-b` 1건 실패.
  - M5 `_verify_frozen_authority`의 tenant 대조 제거: `tenant_id` 시험 1건과 worker scope 시험 1건 실패.
  - M6c 자식이 권위 대조를 건너뜀: 거부 시험 12건 실패. M6a 자식이 예산을 10억으로 넓힘: 자식 조립 시험 1건 실패. M6b 자식이 도구를 받음: 같은 시험 1건 실패.
  - M7 `max_subagents`를 정책이 아니라 기본값으로 복원: 상한 시험 1건 실패.
  - M8 도구 인자 스키마 검증을 건너뜀: `identity` 인자 시험 1건 실패(나머지 3종 인자는 sanitizer가 한 번 더 막아서 통과). M9 게이트웨이의 identity와 policy tenant 대조 제거: 다른 tenant 도구 호출 시험 1건 실패.
  - PG 시험은 운영 코드가 아니라 연결을 RLS 우회 역할(admin)로 바꿔 다른 tenant 시험이 `DID NOT RAISE KeyError`로 실패하는 것을 확인했습니다(임시 파일은 삭제함).
- 실행한 명령과 결과
  - `ruff check`, `ruff format --check`(새 시험 2개 파일): 통과
  - `mypy` 전체: 746 files 이슈 없음
  - `pytest test_run_context_authority.py test_run_context.py`: 48 passed
  - PG `test_run_context_resolver.py`: 5 passed (기존 3건과 새 2건)
  - `pytest` SENS 9개 파일: 95 passed
  - `test_security_gate_scope.py`: 기준선 표류 1건 실패(기준선 실패, 새 실패 아님)
- 발견(수정하지 않음)
  - `max_subagents`를 집행하는 코드가 없습니다. `RunContextResolver`가 `policy.autonomy_limits`에서 `RuntimeControlKnobs.max_subagents`를 복원하지만(`run_context.py:167`) 이 값을 읽는 `src/` 코드는 없고, 정책 제공자만 3으로 채웁니다(`static_policy_provider.py:152`, `postgres_policy_provider.py:397`). C7a 시험은 상한이 정책에서 오는 것까지만 재고 집행은 재지 못합니다. 하위 작업 수를 실제로 막는 규칙이 필요한지는 제품 판단입니다.
  - 저장소 대역은 scope를 무시하므로 resolver 자체는 scope와 identity의 tenant 불일치를 거부하지 않습니다. 실제 거부는 PG의 RLS(`KeyError`)가 합니다. 그래서 PG 시험을 함께 추가했습니다.
  - `deep_agent_jobs`에는 store 열이 없고 `_PARENT_PINS`에도 store가 없어서, 자식의 매장은 부모 ctx의 identity에서만 정해집니다(자식 도구가 없어 별도 행위는 불가). 시험은 자식 ctx의 identity가 부모와 같음을 잽니다.
- 유지로 바뀐 항목: 없음. 남은 문제: 없음. 삭제 대상 `context.py`와 보안 시험 3개는 C7b에서 지웁니다.

## 묶음 C1c
- 커밋: `24eedb10` (11개 파일, 13 추가 319 삭제). 사용자 결정(선행 결정 D4)에 따라 지웠습니다.
- 센서 변경 없음 (RED 단계 생략). 이 묶음의 이름은 어느 센서 사전에도 등재되어 있지 않습니다.
- 재확인: 12개 이름(`match_grants`, `GrantMatch`, `URGENT_WINDOW_DAYS`, 동의·파기 상태 모델 8개, `has_exact_case_correlation`)을 `git grep -nw`로 다시 찾았고 `src/`, `scripts/`, `web/`에서 정의, `__all__`, 해당 시험, 주석 1곳(`web/lib/customer-intake.ts`) 밖의 참조는 없었습니다. `infrastructure/governance/*.py`는 `ConsentEventType`, `GovernanceConflict`, `counts_for_statuses`, `normalize_kinds`, `require_transition`, `validate_digest`, `validate_reference`, 두 허용 목록만 import 합니다.
- 지운 심볼
  - `src/domain/services/grant_match.py`: `match_grants`, `GrantMatch`, `URGENT_WINDOW_DAYS`. `is_eligible`, `explain_eligibility`, `days_to_deadline`, `parse_apply_end`는 남겼고 모듈 docstring을 고쳤습니다.
  - `src/domain/services/governance.py`: `ConsentStatus`, `PurgeItemStatus`, `PurgeSourceLayer`, `ConsentEvent`, `ConsentProjection`, `fold_consent_events`, `validate_consent_transition`, `sha256_text`와 `__all__` 항목, 미사용이 된 `datetime`, `sha256` import. docstring에 제거 사실과 대체 경로(SQL 뷰 `current_consent_records`, 0125)를 적었습니다.
  - `src/domain/entities/customer_case.py`: `has_exact_case_correlation`과 `__all__` 항목.
- 지운 시험 7개: `test_exact_correlation_cannot_compare_cross_tenant_customer_data`(보안 표시, `test/security/test_customer_case_scope.py`), `test_exact_refs_correlate_but_fuzzy_subject_does_not_merge_cases`(`test_customer_case.py`), `test_consent_projection_replays_grant_revoke_regrant_in_order`, `test_consent_projection_rejects_mixed_subject_purpose_channel`(`test_governance.py`), `test_match_grants_applies_headcount_axis`, `test_match_grants_fail_closed_when_headcount_unknown`(`test_grant_match_headcount.py`), `test_match_grants_filters_ineligible_and_labels_urgency`(`test/unit/mon/test_grant_match.py`). 보조 `_event`와 상수 `OTHER_CASE_ID`, 미사용 import도 정리했습니다. 직원수 축의 fail-closed는 `is_eligible` 시험이 계속 잽니다.
- 정확 참조 묶음 규칙의 SQL 쪽 보증 확인(명세 L4): 사용자 결정에 따라 지웠지만 확인했습니다. `has_exact_case_correlation`은 `src/`에서 호출되지 않았고, 실제로 사례를 하나로 묶는 경로는 `src/infrastructure/persistence/customer_case_repository.py:452-514`의 `create`가 `external_message_id` 정확 일치(제약 `customer_case_external_message_exact_unique`)로 중복을 하나로 돌려주는 것입니다. `sourceRef`, `customerSubjectRef`, 주문 참조로 묶는 경로는 없었습니다. 따라서 삭제한 함수가 재던 '출처, 고객, 주문 참조 일치 묶음'은 운영 어디에도 없던 규칙이고, 그 보안 시험이 지키던 '다른 tenant 두 사례를 비교하면 거부'는 운영 코드에 대응물이 없습니다.
- 주석 수정: `web/lib/customer-intake.ts:80-81`(주석 2줄만, 코드 변경 없음). 수정 직전에 다시 읽었고 이 파일은 웹 담당의 작업 목록에 없었습니다. 기존 주석은 '같은 `sourceRef`가 두 번 오면 백엔드가 묶는다(`has_exact_case_correlation`)'라고 적었으나 사실이 아니어서, 실제 기준(`external_message_id` 정확 일치, 손 등록은 보내지 않음)으로 고쳤습니다.
- 문서: `PLAN_04:78,156`에 줄 끝 제거 표기, `WORKLIST_api_domain_extraction.md:37`의 표 칸 안에서 `URGENT_WINDOW_DAYS` 옆에 제거 표기. `docs/release/plan68/evidence/` 의 과거 시험 보고서가 삭제한 시험 이름을 담고 있으나 과거 증거라 고치지 않습니다.
- 실행한 명령과 결과
  - `ruff check`, `ruff format --check`(바꾼 py 8개): 통과
  - `mypy` 전체: 746 files 이슈 없음
  - `pytest` 5개 시험 파일: 41 passed
  - `pytest` SENS 9개 파일와 `test_contract_enum_label_parity.py`, `test_plan68_verification_inventory.py`: 154 passed
  - `pytest test/unit/domain test/unit/customer test/unit/mon test/unit/application test/unit/api`: 2583 passed
  - PG `test_grant_match_api_pg.py`, `test_governance_*_pg.py` 3개, `test_customer_case_api_pg.py`: 50 passed
  - vitest `lib/customer-intake.test.ts`: 12 passed. `eslint lib/customer-intake.ts`: 통과(주석만 바꿨으므로 전체 `typecheck`는 실행하지 않았습니다)
- 유지로 바뀐 항목: 없음.
- 남은 문제: 다른 매니페스트(`p2-manifest-routes.md:316`)는 `fold_consent_events` 등을 '공유라서 지우지 않는 것'으로 적었으나, 실제 `src/infrastructure/governance` 3개 파일은 그 이름들을 import 하지 않아서 지웠습니다. 라우트 명세 쪽 문장을 고쳐야 하는지는 호출 쪽에서 확인이 필요합니다. C8b가 `customer_cases.py`의 `intake_review_issue` 등을 지울 때 `test_customer_case_scope.py`의 import와 시험 2개를 함께 정리해야 합니다(남은 보안 시험은 이 시점에 3개).

## 묶음 C3
- 커밋: `e6781502` (12개 파일, 101 추가 433 삭제)
- RED: 센서 `test_declared_surface_has_a_runtime_path.py`의 `_UNWIRED_USE_CASES`에서 `register_staff`, `improve_scheduling` 두 항목을 먼저 지우고 실행해 `test_no_new_use_case_is_left_without_a_caller`가 실패(1 failed, 11 passed)하는 것을 확인한 뒤 코드를 지웠습니다.
- 재확인: 6개 이름(`register_staff`, `improve_scheduling`, `SchedulingTelemetry`, `rule_constraint_satisfied_grade`, `schedule_draft_event`, `_coerce_employment`)의 `src/` 참조는 정의 파일 밖에 없었고, 시험 참조는 아래 3개 파일뿐이었습니다. D-11 확인: 제품 경로 `src/infrastructure/api/invitations.py:485-492`가 도메인 `StaffRegistration`을 DB 트랜잭션 앞에서 만들고 요청 모델 `selfConsentRef`가 `min_length=1`(207행)이라 동의 필수 규칙은 운영 경로에도 있습니다. 행 INSERT도 같은 파일의 `_insert_staff`(599-630행)입니다.
- 지운 파일: `src/application/use_cases/register_staff.py`, `src/application/use_cases/improve_scheduling.py`.
- 지운 시험 5개(보안 표시 1개)
  - `test/security/test_staff_consent.py::test_valid_employee_with_consent_is_registered` (보안 표시)
  - `test/e2e/test_peo01_loop.py`의 `test_rule_constraint_dimension_is_binary_fail_on_violation`, `test_telemetry_not_null_contract`, `test_no_proposal_when_insufficient_samples`
  - `test/integration/test_peo01_real_repo.py::test_register_staff_persists_on_real_pg`
- 옮긴 것(보안 시험 동의 이관): `test_staff_consent.py`의 남은 4개를 `StaffRegistration` 직접 호출로 바꿔 같은 예외(`ConsentRequired`, `ThirdPartyDataRejected`, `InvalidValue`)를 단언합니다. `test_is_minor_flag_persisted_and_projected`는 행 dict 단언이 사라져 `test_is_minor_flag_is_projected_to_the_profile`로 이름을 바꿨고 보안 표시를 유지합니다. 이 시험이 유효한 등록을 만들어 보므로 거부 시험들의 양성 대조 역할도 합니다. 보안 시험 수는 5개에서 4개입니다.
- 새 파일: `test/support/staff_seed.py`(`staff_row`). 시험이 `staff` 행을 시드할 때 쓰는 행 생성기로, 행 모양은 `_insert_staff`와 같고 게이트는 `StaffRegistration`으로 통과시킵니다. `test_peo01_loop.py::test_peo01_full_loop`(telemetry와 Learn 단계 제거)와 `test_peo01_real_repo.py::test_peo01_confirm_persists_shifts_and_audit_on_real_pg`가 `register_staff` 호출 대신 `repo.insert("staff", staff_row(...), scope)`를 씁니다.
- 고친 센서: REG `_UNWIRED_USE_CASES` 두 항목, 설명 문장, 분류 건수(① 2에서 1, ④ 3에서 2).
- use case 모듈 수: 44개에서 42개(`ls`로 센 값). 하한 `>= 40`은 낮추지 않았습니다.
- 문서: `PLAN_05` 79, 101, 103, 107, 148행(103행은 등급 3 표기 ` (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)`), `PLAN_64:320`, `PLAN_48:97`, `SPEC_화면_배선.md:390`, `REMAINING_WORK_20260906.md`의 제거 목록 두 곳에 2026-10-07 PLAN_70 제거 사실을 덧붙였습니다. `TESTING.md`는 남는 파일만 인용하므로 변경이 없습니다. `docs/audits/`, `docs/reviews/`의 `register_staff` 인용은 과거 기록이라 고치지 않았습니다.
- 커밋 방법(공유 문서): `SPEC_화면_배선.md`와 `REMAINING_WORK_20260906.md`는 웹 담당의 미커밋 수정이 이미 들어 있었습니다(각각 2줄, 1줄 추가). `git commit -- <경로>`는 그 수정까지 함께 커밋하므로, 임시 인덱스로 HEAD 내용에 이 묶음의 줄만 적용해 커밋을 만들고(`git commit-tree`, `update-ref`의 compare-and-swap) 실제 인덱스는 `git reset -q -- <경로>`로 맞췄습니다. 결과 커밋에는 이 묶음의 줄만 들어갔고 웹 담당의 줄은 작업 트리에 미커밋으로 남아 있습니다. 도구는 `scratchpad/plan70/pb/pcommit.py`입니다.
- 실행한 명령과 결과
  - `ruff check`, `ruff format --check`(`src`, `test/harness`, 바꾼 시험 파일, `test/support`): 통과
  - `mypy` 전체: 744 files 이슈 없음
  - `pytest test_staff_consent.py test_peo01_loop.py test/unit/peo test_confirm_schedule.py test_generate_schedule.py test_schedule_input.py`: 48 passed
  - PG `test_peo01_real_repo.py`: 1 passed
  - `pytest` SENS 9개 파일: 95 passed
- 유지로 바뀐 항목: 없음. 남은 문제: 없음. `confirm_schedule`은 명세대로 보류(D-03과 같은 이유로 `PLAN_68C`가 시험을 검증 명령에 넣음)라 남겼습니다.

## 묶음 C6
- 커밋: `20cc0c8d` (30개 파일, 55 추가 760 삭제)
- RED: 센서 `test_declared_surface_has_a_runtime_path.py`에서 `_PORTS_WITHOUT_AN_ADAPTER["ApprovalGate"]` 항목 삭제, 양성 대조 `"ApprovalGate" in ports`를 `"StateRepository" in ports`로 교체, `test_the_adapterless_port_reasons_still_hold` 함수 삭제를 먼저 하고 실행해 `test_no_new_port_is_declared_without_an_adapter`가 실패(1 failed, 10 passed)하는 것을 확인한 뒤 코드를 지웠습니다.
- 재확인: 15개 이름과 모듈 경로를 `git grep`으로 다시 찾았고 정의 파일, 포트 재수출, 삭제 대상 시험, 센서 문자열, 주석과 문서 외의 참조는 없었습니다. 명세가 적지 않은 새 의존 하나를 발견했습니다. `test_runtime_contracts.py::test_port_aliases_are_real_types`가 `ports.ApprovalGate.stage`와 `.approve` 힌트를 모두 쓰므로(명세는 895-898행의 `approve` 구간만 적었습니다) 두 구간을 모두 지우고 `DeliveryResult` 단언은 남겼습니다.
- 지운 파일 6개: `src/application/tools/__init__.py`, `commit.py`, `propose.py`(`approve_request`, `reject_request`, `propose_write`), `src/application/notify_boundary.py`(`PolicyBoundNotifyPort`), `src/application/privileged.py`(`PrivilegedActionRequest`, `PrivilegedActionDenied`, `authorize_privileged_action`), `src/infrastructure/runtime/id_gen.py`(`UuidIdGen`).
- 지운 포트: `ApprovalGate`, `IdGen`(`state_runtime.py` 정의, `ports/__init__.py`의 import와 `__all__` 각 2줄, 쓰이지 않게 된 `ApprovalRequestId`, `CommitResult`, `Actor`, `PendingWrite` import와 빈 `TYPE_CHECKING` 블록). `rbac.py`, `entities/write.py`의 `ADMIN_ROLES`, `PendingWrite`, `ApprovalRequest`, `InMemoryApprovalGate`, `fake_approval_gate`는 명세대로 남겼습니다.
- 지운 시험 9개(보안 표시 2개)
  - `test/security/test_privileged_actions.py`(파일째, 보안 표시 2개): `test_r3_r4_action_requires_dry_run_approval_audit_and_compensation`, `test_privileged_action_without_idempotency_is_denied`
  - `test/unit/application/test_approval_model.py::test_agent_creates_request_admin_commits`
  - `test/unit/runtime/test_id_gen_port_adapter.py`(파일째 3개): `test_the_adapter_returns_a_distinct_uuid_each_time`, `test_the_injected_generator_decides_the_pending_write_id`, `test_omitting_the_generator_keeps_the_previous_behaviour`
  - `test/unit/application/test_notify_boundary.py`(파일째 3개): `test_r3_notify_is_enqueued_not_delivered`, `test_r2_notify_executes_sync_and_records_result`, `test_confirm_schedule_can_queue_notify_boundary_without_direct_delivery`
  - 명세의 기대 감소는 10개였으나 C4가 `test_notify_boundary.py`의 `test_notify_missing_uses_same_boundary_for_each_target` 1개를 먼저 지워서 9개입니다.
- 고친 센서: REG(`ApprovalGate` 항목, 양성 대조, 함수 1개 삭제, 독스트링의 어댑터 없는 포트 수 3개에서 2개, 이후 경과 기록), `test_harness_selfcheck.py`(이름 목록), `test_runtime_contracts.py`(위 함수). 어댑터 없는 포트는 `InquiryPort`, `LaborerOutsourcingPort`만 남았습니다(`InquiryPort`는 C12 몫).
- 주석 5곳: `search_seam.py`, `tracing_tools.py`, `test_trace_ref_opacity.py`, `test_search_envelope.py`, `test_tracing_tool_executor.py`의 `notify_boundary.py` 인용을 삭제 사실에 맞게 고쳤습니다. `test_trace_ref_opacity.py`의 `PRODUCTION_REF_SHAPES`에서 `payload:notify:` 참조 모양은 만들던 코드가 사라졌지만 도메인 판별식과 DB CHECK가 허용하는 계층 모양의 대조용으로 남기고 사유를 적었습니다(이 시험의 파라미터 수와 보안 표시 시험 수는 변하지 않습니다).
- 개정 문단('> **2026-10-07 PLAN_70 개정.**', 사용자 결정 P2-Q5): 제품 SPEC의 run 상태 표 옆(`ApprovalGate`가 이제 역할 이름이며 실제 소유자는 `product_approvals.py`와 `kernel/approval_resume.py`)과 R3/R4 `MUST` 문장 옆(dry-run과 compensation 조건은 현재 구현이 강제하지 않는 설계 목표), `PLAN_01` 포트 코드 블록 옆, `PLAN_27` 상태 표 옆에 두었습니다. 원문 문장은 지우지 않았습니다.
- 제거 표기와 목록 정리: `PLAN_01`(263, 264, 270 앞줄, 270, 278행), `PLAN_26`(26, 100, 202, 248행), `PLAN_31:157`, `PLAN_51:1221`, `PLAN_64`(235, 241, 390행), `PLAN_66:218`, `TESTING.md`(400, 481행의 인용 삭제, 행 라벨에서 'privileged actions' 삭제), `TECH_SPEC.md`(98행 목록에서 `tools/`, `privileged`, `notify_boundary` 삭제, 394행에서 `privileged_actions` 삭제). `docs/audits/`와 `docs/proposals/`, `docs/research/`의 옛 인용은 과거 기록이라 고치지 않았습니다.
- 사용자 결정 반영 확인
  - D2(승인 도구 표면 접기): 제품 승인 `api/product_approvals.py`가 존재하고(REG의 함수가 지키던 사실) 본 묶음이 건드리지 않았습니다. `PendingWrite`, `WriteState`, `test_write_path.py`는 이제 시험에서만 남습니다(후속 후보).
  - D4(R3/R4 dry-run 필수 규칙): 운영 경로에 `dry_run` 필수 규칙은 없고 `compensation_ref`는 선택입니다. SPEC 개정 문단에 이 사실을 적었습니다.
- 실행한 명령과 결과
  - `ruff check`, `ruff format --check`(`src`, `test` 전체): 통과
  - `mypy` 전체: 738 files 이슈 없음
  - `pytest test/harness`(전체), `test_runtime_contracts.py`, `test_rbac_matrix.py`, `test_trace_ref_opacity.py`, `test_search_envelope.py`, `test_tracing_tool_executor.py`: 825 passed, 3 failed, 2 skipped. 3건은 기준선 실패(`test_env_key_parity`, `test_security_gate_scope` 표류, `test_tracked_binary_assets`)입니다.
  - `pnpm run verify:full`은 공통 지침상 실행하지 않았습니다.
- use case 모듈 수: 42개(이 묶음은 `use_cases/`를 건드리지 않음). 하한 `>= 40`은 낮추지 않았습니다.
- 유지로 바뀐 항목: 없음. 남은 문제: 없음. 빈 디렉터리 `src/application/tools/`에는 추적되지 않는 `__pycache__`만 남았습니다.

## 묶음 C7b
- 커밋: `2d3d42e5` (25개 파일, 70 추가 638 삭제)
- RED: 시험 파일 3개를 먼저 지우고 `test_identity.py`, `test_subagent_runtime_manifest.py`를 고친 뒤 `pytest test/harness -k "cite or testing_md or entry_points or mirror"`를 돌렸습니다. `test_entry_points_cite_paths_that_exist`와 `test_testing_md_paths_exist`가 TESTING.md의 `test_privilege_escalation.py` 인용 때문에 실패(2 failed, 15 passed)하는 것을 확인한 뒤 코드와 문서를 고쳤습니다. 삭제 전 기준선은 관련 8개 시험 파일에서 123 passed였습니다.
- 재확인: 명세 이름 13개와 모듈 경로를 `git grep`으로 다시 찾았고, 정의 파일, 포트 재수출, 삭제 대상 시험, 주석과 문서 외의 참조는 없었습니다. 명세가 적지 않은 `budget.py` 언급 주석 4곳(`run_context.py`, `runtime_control.py`, `progress.py`, `test_progress.py`)을 추가로 찾아 고쳤습니다.
- 지운 코드: `src/application/context.py`, `src/domain/services/budget.py`, `subagent.py`의 `authorize_subagent_tool`과 `debit_parent_ledger`와 단독 보조 `_WRITE_CATEGORIES`, `_LEAF_MAX_TIER`, `_rank`, 포트 `BudgetLedger`(`state_runtime.py` 정의, `ports/__init__.py`의 import와 `__all__` 각 1줄). `subagent.py`는 `plan_memory_egress`와 두 타입 별칭(보류 항목)만 남기고 모듈 docstring과 import를 맞췄습니다.
- 지운 시험(함수 16개, 수집 23건, 보안 표시 3개)
  - `test/security/test_privilege_escalation.py`(파일째, 보안 표시 3개): `test_message_cannot_escalate_role_or_tenant`, `test_subagent_cannot_escalate_beyond_parent`, `test_identity_actor_mismatch_is_rejected`
  - `test/unit/domain/test_budget_evaluation.py`(파일째, 함수 6개, 수집 13건): `test_unset_limits_never_terminate`, `test_each_budget_axis_terminates_independently_at_the_limit`, `test_usage_below_the_limit_does_not_terminate`, `test_wall_clock_is_timed_out_and_outranks_budget_exhaustion`, `test_per_tool_timeout_degrades_or_fails_closed`, `test_model_usage_maps_onto_the_cost_and_clock_axes`
  - `test/unit/domain/test_budget_ledger_atomic.py`(파일째, 4건): `test_ledger_is_frozen`, `test_debit_returns_new_ledger_original_unchanged`, `test_sequential_debits_compose`, `test_debit_over_budget_raises`
  - `test_identity.py::test_runtime_identity_propagates_to_subagent`, `test_subagent_runtime_manifest.py::test_leaf_subagent_cannot_receive_write_tools`, `::test_subagent_budget_debits_parent_ledger`
- 고친 시험: `test_identity.py`(`_state()`를 없애고 `make_identity()`를 직접 호출, `test_runtime_identity_has_required_fields` 유지), `test_subagent_runtime_manifest.py`(두 시험과 import 제거, `plan_memory_egress` 시험 1건 유지), `test_runtime_contracts.py`(이름 목록과 `test_subagent_lifecycle_contracts_match_plan_27_task_7` 안의 `BudgetLedger` 단언 3곳만 제거, 함수는 유지).
- 주석: `model_seam.py`, `test_model_seam.py`(삭제된 `evaluate_budget`을 가리키던 문장을 삭제 사실에 맞게 고침), `run_context.py`(`_REQUIRED_BUDGET_CAPS` 앞 주석은 '지금도 누락 cap을 0으로 채우지 않는다'로 다시 씀), `runtime_control.py`, `progress.py`, `test_progress.py`.
- 개정 문단('> **2026-10-07 PLAN_70 개정.**', 사용자 결정 P2-Q5, 원문 문장은 삭제하지 않음)
  - 제품 SPEC 3곳: §3.3 subagents 항목(`parent budget ledger를 강제한다`는 현재 코드와 맞지 않음), §3.3.1 Status note 뒤(`context.py` 삭제, leaf R1 규칙은 코드가 강제하지 않는 설계 목표), `BudgetLedger` 코드 블록과 차감 문장 뒤.
  - `PLAN_44_agent_layer_removal.md` 2곳: 4행 표 뒤(`authorize_subagent_tool`은 '삭제'로 이미 처분됐으나 남아 있었음, `debit_parent_ledger`의 '존치'를 '삭제'로 정정, `plan_memory_egress`는 보류 유지), `subagent.py` 분할 표 뒤.
  - `PLAN_27` 2곳: Task 7 GREEN 표기 뒤, CS-1 첫 문단 뒤(CS-1~CS-5가 붙이려던 `evaluate_budget`, `BudgetUsage`, `BudgetLedger` 확장의 대상 코드 소멸). 그 밖에 `PLAN_01` Phase 3, Phase 4, `PLAN_25` Task 7 행, `PLAN_44_test_triage.md`의 '신설 센서' 절에 같은 사실을 표기하고, `TESTING.md`(73, 100, 398행)와 `TECH_SPEC.md`(98행 목록의 `context`)를 정리했습니다. `docs/research/`, `docs/audits/`, `PLAN_31`, `PLAN_38`, `PLAN_45` 등의 옛 인용은 과거 기록이라 고치지 않았습니다.
  - 각 문단은 삭제 내용과 대체 시험 경로(`test/security/test_run_context_authority.py`, `test/integration/test_run_context_resolver.py`의 PG 시험 2건)를 적었습니다.
- 사용자 결정 반영 확인
  - D1(보안 표시 시험 삭제 승인) 중 `test_privilege_escalation.py` 3개를 지웠습니다. 같은 불변식은 C7a가 운영 경로 시험으로 옮겨 두었습니다.
  - D3(`context.py` 삭제 전 두 보안 불변식의 시험 이전): C7a 커밋 `486f4220` 이후에만 진행했습니다.
  - D5(계약 문서 선행): SPEC, PLAN_27, PLAN_44를 코드 삭제와 같은 커밋에서 개정했습니다.
- 발견(수정하지 않음, 개정 문단에도 기록)
  - SPEC §3.3의 'MON-03 dossier는 parent budget ledger를 강제한다 (`MUST`)'는 코드로 지켜지지 않았습니다. 차감 함수는 호출처가 0건이었고, 지금은 child가 부모의 frozen 예산 한도를 그대로 복원해 쓸 뿐 부모 잔여 예산에서 child 사용량만큼 따로 차감하는 원장이 없습니다. 이를 구현할지는 제품 결정입니다(C7a에서 찾은 `max_subagents` 집행 코드 부재와 함께 열린 항목입니다).
  - PLAN_44가 '신설 센서'로 세운 `test_budget_evaluation.py` 13건은 호출자가 이미 없는 `evaluate_budget`을 지키던 시험이었습니다.
- 실행한 명령과 결과
  - `ruff check`, `ruff format --check`(`src`, `test` 전체): 통과
  - `mypy` 전체: 736 files 이슈 없음
  - `pytest test/harness` 전체와 `test_runtime_contracts.py`, `test_identity.py`, `test_subagent_runtime_manifest.py`, `test_model_seam.py`, `test_run_context.py`, `test_progress.py`, `test_run_context_authority.py`: 844 passed, 3 failed, 2 skipped. 3건은 기준선 실패(`test_env_key_parity`, `test_security_gate_scope` 표류, `test_tracked_binary_assets`)입니다.
  - PG(`127.0.0.1:55468`) `test/integration/test_run_context_resolver.py`: 5 passed
  - `pnpm run verify:full`은 공통 지침상 실행하지 않았습니다.
- use case 모듈 수: 42개(이 묶음은 `use_cases/`를 건드리지 않음). 하한 `>= 40`은 낮추지 않았습니다. `test_security_gate_scope.py`의 기준선 상수도 P2-Q1에 따라 바꾸지 않았습니다.
- 유지로 바뀐 항목: 없음. 남은 문제: 없음. 작업 트리에는 다른 에이전트의 미커밋 수정이 없어서(web 쪽 포함) `pcommit.py`의 `--full`로 25개 경로만 커밋했습니다.

## 종합 실행 결과
- 명령: `PYTHONUTF8=1 uv run --frozen --no-sync pytest test/harness test/unit test/security -p no:cacheprovider` (C7b 커밋 `2d3d42e5` 직후, PG 환경 변수 `STOREOS_TEST_*_DSN` 제거 상태, 한 번만 실행)
- 결과: 3 failed, 7778 passed, 130 skipped, 1 warning (424초). 종료 코드 1은 아래 기준선 실패 3건 때문입니다.
- 실패 3건은 모두 지시서가 정한 기준선 실패이며 새 실패는 없습니다.
  - `test/harness/test_env_key_parity.py::test_src_env_reads_are_documented_in_env_example`
  - `test/harness/test_security_gate_scope.py::test_the_baseline_has_not_drifted_far_behind_reality` (기준선 상수는 P2-Q1에 따라 Phase 2 끝까지 바꾸지 않았습니다)
  - `test/harness/test_tracked_binary_assets_stay_bounded.py::test_tracked_binary_assets_do_not_grow_past_the_frozen_ceiling`
- skipped 130건의 사유는 이 실행에서 확인하지 않았습니다(`-rs`를 쓰지 않았고, PG 환경 변수를 뺀 실행이라 PG 의존 시험이 포함됐을 가능성이 있습니다). 이번 작업에서 skip, xfail, 기준 완화를 새로 추가한 것은 없습니다.
- 묶음별 커밋: C7a `486f4220`, C1c `24eedb10`, C3 `e6781502`, C6 `20cc0c8d`, C7b `2d3d42e5`. 작업 트리에는 추적 파일 수정이 남아 있지 않고, 추적되지 않는 `.ignore`, `docs/biz/...`, `tmp/`는 건드리지 않았습니다.
- 사람이 판단할 열린 항목 모음
  - `max_subagents`를 집행하는 코드가 없습니다(C7a 발견).
  - 부모 잔여 예산에서 child 사용량을 따로 차감하는 원장이 없고, SPEC §3.3의 `parent budget ledger를 강제한다 (MUST)`와 어긋납니다(C7b 발견, SPEC에 개정 문단으로 표시).
  - `deep_agent_jobs`에 store 열이 없습니다(C7a 발견).
  - 매니페스트가 놓친 의존 두 곳: `fold_consent_events`를 '공유'로 적은 줄(C1c), `test_runtime_contracts.py::test_port_aliases_are_real_types`의 `ApprovalGate.stage` 사용(C6).
