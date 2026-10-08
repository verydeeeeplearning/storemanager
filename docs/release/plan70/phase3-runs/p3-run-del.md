# PLAN_70 Phase 3 Python 삭제 묶음 처리 결과 (D-02, D-09, D-14)

상태: 완료 (D-02, D-09, D-14 모두 커밋). PG 시험은 실행하지 않았고 수집만 확인했습니다.

| 항목 | 커밋 | 요약 |
|---|---|---|
| D-02 | `d70c3b39` | `enforce_quota`와 5개 자원 한도 모델, `TenantPolicy` 삭제 |
| D-09 | `bd0baae6` | 선언 표 가드 삭제, 출시 게이트 `automation_unattended_guardrails`를 실제 경로 PG 시험으로 교체 |
| D-14 | `1ca9d7d5`, `a340b1e5` | `release_gates.py` 사본 삭제, 출시 게이트 4행 교체, 제품에 없는 규칙 공백 등재 센서 신설, PLAN_00 색인 정정 |

커밋 꼬리말은 harness 의 attribution 지침에 따라 `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` 으로 적었습니다(공통 지침은 Opus 5.5 라고 적었으나 이 에이전트의 실제 모델은 Sonnet 5.5 입니다).

## D-02 호출처 없는 자원 한도 모델 삭제

커밋: `d70c3b39` (5개 파일, 15 추가 209 삭제)

재확인: `git grep -n -E "TenantPolicy|TenantQuota|TenantUsage|QuotaDecision|QuotaResource|enforce_quota|max_llm_tokens"` 결과 `src` 소비자는 정의와 `use_cases/phase2_foundations.py` 의 import 뿐이었고, 시험은 `test/unit/phase2/test_foundations.py` 한 파일이었습니다. `TenantPolicy` 는 `enforce_quota` 를 빼면 `src` 소비자가 0건이라 함께 지웠습니다(`api/control_plane.py` 의 `TenantPolicyBody` 는 별개의 API 본문 타입이라 그대로입니다).

센서 사전: `enforce_quota` 를 등재한 사전이 없습니다. `phase2_foundations` 모듈은 `api/pos_webhooks.py`, `api/eval_promotion.py`, `api/automation.py` 가 import 하므로 `_UNWIRED_USE_CASES` 에 없고, 함수 단위 등재 사전도 없습니다(`test/harness`, `test/security` 에서 이름 검색 0건). 따라서 사전을 먼저 고쳐 RED 를 보는 단계는 해당이 없습니다(Phase 2 묶음 C8a 와 같은 처리).

RED 대용(특성화 시험과 변이): 삭제하는 시험이 함께 지키던 두 규칙(`cred://` 형식, raw secret 거부)을 살아 있는 `PosConnection` 으로 옮긴 `test_pos_connection_credential_ref_and_raw_secret_boundary` 를 먼저 더했습니다. 이 시험은 이미 초록이어야 하는 특성화 시험입니다. `_credential_ref` 를 일부러 무력화(`return None`)하자 `test/unit/phase2/test_foundations.py:98: Failed` 로 `1 failed, 8 deselected` 가 되는 것을 확인했고, 변이는 백업 사본으로 되돌렸습니다.

수정한 `파일:줄`
- `src/application/use_cases/phase2_foundations.py`: `enforce_quota`, `_DEGRADABLE_QUOTAS`, 쓰지 않게 된 import 4개 삭제, 모듈 설명(1-5행) 갱신
- `src/domain/entities/phase2_foundations.py`: `TenantQuota`, `TenantUsage`, `QuotaResource`, `QuotaDecision`, `TenantPolicy`(옛 82-172행) 삭제
- `test/unit/phase2/test_foundations.py`: `test_quota_fail_closed_and_degraded_resources` 삭제, `test_tenant_policy_credential_ref_and_raw_secret_boundary` 를 `test_pos_connection_credential_ref_and_raw_secret_boundary` 로 교체, `quota()`·`policy()` 보조와 import 4개 삭제
- `docs/plans/PLAN_08_multitenant_ops.md` 13, 66, 78행 끝: ` (PLAN_70 Phase 3에서 제거, 필요하면 git 이력에서 복원)`. 67행(GREEN target 의 `tenant_quota` DB 이름)과 10, 12행(일반 목록)은 한도 5개 자원에 한정된 줄이 아니라서 표시하지 않았습니다.
- `docs/operations/REMAINING_WORK_20260906.md:608`: `enforce_quota` 가 보류에서 삭제로 바뀐 사실을 덧붙임

실행한 명령과 결과
- `uv run --frozen --no-sync ruff check`, `ruff format --check`(바꾼 3개 파일): 통과
- `uv run --frozen --no-sync mypy`: 697 source files 이슈 없음
- `pytest test/unit/phase2` + `test_declared_surface_has_a_runtime_path`, `test_clean_arch_boundaries`, `test_donor_reachability`, `test_legacy_inventory`, `test_testing_md_counts_match_collection`, `test_security_gate_scope` 와 `phase2_foundations` 를 import 하는 시험 5파일: 91 passed, 2 skipped
- 문서 센서 6개 파일(`test_plans_are_registered`, `test_memory_citations_resolve`, `test_entry_points_cite_paths_that_exist`, `test_testing_md_paths_exist`, `test_agent_docs_routing`, `test_documented_defaults_match_the_code`): 35 passed

보안 표시 시험 삭제: 없음(삭제한 시험에 `security`·`readiness` 표시가 없었습니다).

PG 재실행 필요: 없음.

계획서에 반영할 내용(`PLAN_70_autonomous_manager_agent.md` 3.2 표 D-02 행): '완료, 커밋 `d70c3b39`. `TenantPolicy` 는 `enforce_quota` 를 빼면 소비자 0건이라 함께 삭제'.

남은 문제
- `src/infrastructure/composition/runtime.py:176-179` 의 '월 누적으로 막는 자리는 아직 없다' 낡은 주석은 보고서가 마(문서 정정) 후보로 넘긴 것이라 이번에 고치지 않았습니다.
- `api/control_plane.py:156-175` 의 월 비용 '조회 불가' 고정은 별도 결함 후보입니다(보고서 추정).

## D-09 선언 표 가드 삭제와 실제 경로 시험으로 대체

커밋: `bd0baae6` (5개 파일, 20 추가 60 삭제)

재확인: `unattended_guardrails_enforced`, `_UNATTENDED_TRIGGERS`, `_REQUIRED_UNATTENDED_GUARDRAILS` 의 `src` 호출은 정의뿐이고, 시험은 `test/security/test_automation_unattended_guardrails.py` 한 파일이었습니다. 출시 게이트 행은 `test/readiness/readiness_manifest.json` 의 `automation_unattended_guardrails` 한 행입니다. 실제 경로 시험 `test_automation_to_graph_run_pg.py::test_disabled_unknown_and_quota_exhausted_automations_create_no_run` 은 최상위 동기 함수(readiness 센서의 `ast.FunctionDef` 조건을 충족)이고, 자동화를 끄면 run 이 0건인 것과 `max_runs_per_day=1` 초과 시 `BudgetExhausted` 로 run 이 1건에 머무는 것을 실제 PG 로 검사합니다.

RED(센서가 읽는 매니페스트를 먼저 목표 상태로 바꾸고 실패 확인): 매니페스트 행의 `test_id` 를 실제 경로 PG 시험으로 바꾼 뒤 시험에 표시를 붙이기 전에 `test/readiness/test_readiness_manifest.py` 를 실행했습니다.
```
FAILED test_collected_readiness_entries_have_real_readiness_tests
  E  assert False  where False = _has_readiness_marker(<ast.Module ...>)
FAILED test_readiness_marker_collection_matches_manifest
  E  Extra items in the left set:  'test/security/test_automation_unattended_guardrails.py::test_unattended_cron_and_event_runs_require_all_guardrails'
  E  Extra items in the right set: 'test/integration/test_automation_to_graph_run_pg.py::test_disabled_unknown_and_quota_exhausted_automations_create_no_run'
2 failed, 3 passed
```

GREEN: PG 시험에 `@pytest.mark.security`, `@pytest.mark.readiness` 와 이 시험이 출시 게이트 증거라는 설명을 더했습니다. `run_rule_policy.py` 에서 선언 표 가드 세 이름과 쓰지 않게 된 `Mapping`·`TriggerKind` import 를 지웠고, 모듈 설명에 삭제 사실을 적었습니다. `build_online_eval_run_rule`, `route_eval_to_triage_inbox`, `business_sli.py` 는 보류 항목이라 남겼습니다. `test/security/test_automation_unattended_guardrails.py` 를 지웠습니다.

수정한 `파일:줄`
- `src/application/automations/run_rule_policy.py`: 옛 40-46행(`_UNATTENDED_TRIGGERS` 등), 옛 104-111행(`unattended_guardrails_enforced`) 삭제, 1-12행 설명과 import 정리
- `test/integration/test_automation_to_graph_run_pg.py`: `test_disabled_unknown_and_quota_exhausted_automations_create_no_run` 에 표시 두 개와 설명(옛 286행 위)
- `test/readiness/readiness_manifest.json:318` `test_id` 교체(`w12_requirement` 는 `automation_unattended_guardrails` 그대로)
- `test/security/test_automation_unattended_guardrails.py`: 파일 삭제
- `docs/plans/PLAN_06_crosscutting.md` 145, 216, 284, 305행: 선언 표 시험이 삭제됐고 실제 경로 시험이 이어받았다는 사실 덧붙임. 216행에는 금액 상한·야간 발송 금지는 대상 행동이 없어 검사하지 않는다고 적음

삭제한 보안 표시 시험(P2-Q1 절차): `test_automation_unattended_guardrails.py::test_unattended_cron_and_event_runs_require_all_guardrails`(security, readiness), `test_automation_unattended_guardrails.py::test_goal_trigger_is_not_unattended_guardrail_surface`(security). 새 보안 시험 1개(위 PG 시험)를 표시했으므로 보안 게이트는 파일 수 불변, 함수 1개 감소입니다. 그 시점 HEAD 실측 229파일/965함수가 229/964가 되어 하한 228/956 아래가 아니므로 `test_security_gate_scope.py` 상수는 바꾸지 않았습니다.

실행한 명령과 결과
- `ruff check`, `ruff format --check`(바꾼 py 2개): 통과. `mypy`: 697 source files 이슈 없음
- `pytest --collect-only -m readiness`, `-m security`(PG 시험 파일): 각각 `1/6 tests collected (5 deselected)`, 해당 시험 1건
- `pytest test/readiness` + 보안 기준선·TESTING.md 개수·readiness 주장·마커·skip guard·게이트 지도·merge gate·CI 배치·deploy 계약 도달 센서와 `online_eval`, `triage_inbox`, `business_sli` 시험: 114 passed
- `pytest test_span_export_visibility`, `test_trace_sink_readiness`, 문서·clean arch·declared surface 센서 8개 파일: 50 passed

PG 재실행 필요(PG 묶음 담당): `test/integration/test_automation_to_graph_run_pg.py` 전체(특히 `test_disabled_unknown_and_quota_exhausted_automations_create_no_run`). 이 시험은 이제 출시 게이트 증거이므로, PG 환경에서 `pytest -m readiness test/integration/test_automation_to_graph_run_pg.py` 가 skip 이 아니라 passed 로 끝나야 합니다. 로컬에서 PG 환경 변수 없이 `pytest -m readiness` 를 돌리면 이 행이 skipped 가 되어 `scripts/checks/check_readiness_manifest.py` 의 신선 결과 판정이 실패합니다. CI 의 `pytest` 잡은 PG 서비스와 `STOREOS_REQUIRE_PG=1` 이 있어 passed 로 끝납니다.

계획서에 반영할 내용(`PLAN_70_autonomous_manager_agent.md` 3.2 표 D-09 행): '완료, 커밋 `bd0baae6`. 출시 게이트 `automation_unattended_guardrails` 가 실제 경로 PG 시험을 가리킨다. 이 행은 이제 PG 가 있어야 passed 가 된다'.

남은 문제
- 직원 연락에 '야간에는 보내지 않는다' 규칙을 둘지는 보고서가 Phase 7 RED 전에 따로 묻기로 한 질문이라 이번에 손대지 않았습니다.
- 금액 상한과 야간 발송 금지는 D-14 의 공백 등재 센서에 함께 등재했습니다.

## D-14 release_gates 사본 삭제와 출시 게이트 test_id 교체

커밋: `1ca9d7d5`(27개 파일, 326 추가 599 삭제), 후속 문서 정정 `a340b1e5`(PLAN_00_index.md 한 줄)

재확인: `release_gates.py` 의 외부 호출은 `prompt_injection_decision`(`okf_injection.py:14`)과 `readiness_gate`(`scripts/checks/check_readiness_manifest.py:16`) 둘뿐이었습니다. 이 둘과 `Route` 타입만 남기고 나머지 함수 15개, `QualityMetrics`, `Decision`, 상수를 지웠습니다(남긴 두 함수는 원문과 바이트 동일한지 스크립트로 대조했습니다). 시험 파일은 보고서 목록과 같은 11개(보안 표시 5파일 전체 + `test_jwt_rls.py` 1함수 + 표시 없는 6파일)를 지웠습니다.

RED(센서 사전을 먼저 목표 상태로 바꾸고 실패 확인 후 코드 삭제): 아래 5건이 실패하는 것을 확인했습니다(`5 failed, 25 passed, 2 skipped`).
```
FAILED test_legacy_inventory.py::test_every_supabase_surface_is_classified
  E 분류되지 않은 Supabase 표면: ['src/domain/services/release_gates.py']
  (SUPABASE_SURFACES 에서 release_gates.py 를 먼저 뺐다. monthly_cost_model 의 supabase_db 매개변수가 그 파일을 Supabase 표면으로 만들고 있었다)
FAILED test_readiness_manifest.py::test_collected_readiness_entries_have_real_readiness_tests
  E assert False where False = _has_readiness_marker(...)   (매니페스트 4행을 먼저 새 test_id 로 바꿨다)
FAILED test_readiness_manifest.py::test_readiness_marker_collection_matches_manifest
FAILED test_rules_absent_from_the_product.py::test_a_rule_registered_as_absent_is_still_absent
  E 공백으로 등재한 규칙의 이름이 src 에 나타났다: {'purpose_limitation': ['can_reuse_for_purpose', 'collected_purpose', 'requested_purpose'], ...}
FAILED test_rules_absent_from_the_product.py::test_release_gates_holds_only_functions_the_product_calls
  E release_gates.py 에 제품이 부르지 않는 정의가 있다: ['QualityMetrics', 'all_isolation_surfaces_scoped', 'autonomy_guardrail', 'can_reuse_for_purpose', ...]
```
삭제와 표시를 한 뒤 모두 통과했습니다.

### 출시 게이트 4행의 새 증거

| 행(`w12_requirement`) | 옛 test_id(사본) | 새 test_id(제품 코드) | 비고 |
|---|---|---|---|
| `quality_readiness` | `test_quality_readiness.py::test_quality_readiness_blocks_promotion_on_silent_wrong_answers` | `test/unit/phase2/test_foundations.py::test_quality_regressions_block_promotion_before_any_threshold` | 이번에 새로 씀(아래 설명). PG 불필요 |
| `eval_sampling_retention` | `test_eval_sampling_retention.py::test_errors_high_cost_and_low_eval_are_retained_while_normal_runs_are_sampled` | `test/integration/test_online_eval_automation.py::test_online_eval_sampling_rate_is_required_and_bounded` | 표본 비율 검증만 재는 근사. PG 불필요 |
| `connector_credentials_no_trace` | `test_connector_credentials.py::test_tenant_connector_credentials_cannot_cross_use_or_leak_to_trace` | `test/security/test_credential_ref.py::test_credential_ref_allowed_raw_secret_denied` | raw secret 거부와 `cred://` 핸들 허용. trace 유출 쪽은 기존 `trace_redaction` 행이 잼. PG 불필요 |
| `tenant_trace_isolation` | `test_isolation_surfaces.py::test_storage_okf_search_cache_queue_trace_eval_budget_are_tenant_scoped` | `test/integration/test_runtime_trajectory_eval_canary_pg.py::test_runtime_trajectory_canary_and_server_eval_are_durable_and_tenant_scoped` | PG 시험(`list_run(tenant_id=B) == ()` 포함). 수집만 확인 |

네 시험에 `@pytest.mark.readiness` 를 붙였습니다.

`quality_readiness` 는 보고서가 적은 기존 시험으로 옮기지 않고 새 시험을 썼습니다. 이유: 보고서가 적은 `test_wilson_and_promotion_thresholds_are_tenant_scoped` 와 PG 시험에는 제품의 `_quality_reason`(조용한 오답, 인용 실패율 5% 초과, 사용자 정정 증가)을 직접 재는 단언이 없었습니다. 새 시험은 제품이 부르는 `propose_promotion` 으로 세 사유와 경계값(인용 5건 통과 6건 차단, 정정 10건 통과 11건 차단), 채택 표본 49건 차단을 잽니다. 변이 4종(`silent_wrong_count` 검사 제거, 인용 임계 0.05를 0.5로, 정정 한도 제거, 표본 50건과 Wilson 0.90을 30건과 0.80으로)에서 모두 실패하는 것을 확인한 뒤 되돌렸습니다.

### 제품에 없는 규칙(공백 등재)

새 센서 `test/harness/test_rules_absent_from_the_product.py` 가 아래 네 가지를 `_ABSENT_RULES` 사전에 사유와 함께 등재하고, 그 식별 이름이 `src/` 에 나타나면 실패합니다. 같은 파일의 `test_release_gates_holds_only_functions_the_product_calls` 는 `release_gates.py` 에 제품이 부르지 않는 정의가 다시 생기는 것을 막습니다. 양성 대조(심은 이름을 같은 스캔 함수가 찾는지)와 변이(`release_gates.py` 에 `collected_purpose` 매개변수를 가진 함수를 심으면 두 단언이 실패)를 확인했습니다. `docs/plans/PLAN_70_autonomous_manager_agent.md` 는 고치지 않았습니다.

| 등재 키 | 규칙 | 지운 사본과 시험 | 근거 |
|---|---|---|---|
| `purpose_limitation` | 민감 자료(confidential, restricted)를 수집한 목적과 다른 목적에 쓰지 못하게 막음(개인정보 목적 외 이용 금지) | `can_reuse_for_purpose`, `test_consent_and_purpose.py::test_tax_or_sensitive_data_cannot_be_reused_for_unrelated_purpose` | `src` 에서 `collected_purpose`·`requested_purpose`·`purpose_limitation` 0건. 모델 호출의 `ModelPurpose` 결속은 있으나 수집 목적과 이용 목적을 비교하지 않음. **사용자가 제품 어디에서 강제할지 따로 정해야 함** |
| `eval_sample_retention` | 오류·고비용(1,000원 이상)·저점수(0.8 미만) run 은 반드시 보존하고 정상 run 은 표본 보존 | `retain_eval_sample`, `test_eval_sampling_retention.py` | `src` 에서 `sample_bucket` 0건. 표본 비율 검증(`build_online_eval_run_rule`)과 보존 등급 정책만 있음 |
| `monthly_cost_model` | 점포 수와 요금표로 월 비용·매출·총마진 계산 | `monthly_cost_model`, `test_cost_model.py` | 요금 수치를 사람이 정하지 않아 소비자가 없음(REMAINING_WORK gate-8) |
| `unattended_amount_cap_and_night_send_block` | 무인 실행의 금액 상한과 야간 발송 금지 | `autonomy_guardrail`, `test_guardrails.py` (선언 표 가드는 D-09 에서 지움) | 금액이 걸린 자율 행동이 없고 직원 연락은 점주가 검토한 시간창만 지킴. 끄기와 하루 실행 한도만 실제 경로에 있음 |

센서에 등재하지 않은, 제품에 규칙이 없거나 일부만 있는 항목(이름이 아니라 동작으로 확인해야 해서 사람이 판단할 몫으로 남깁니다)
- 저하 모드(`runtime_failure_path`): 드라이버나 모델 실패 때 fallback, degraded, 명시적 실패로 가르는 일반 함수는 없습니다. 다만 제품에는 도메인별 degraded 표시가 있습니다(`match_and_draft.py` 의 stale·저신뢰 공고 추천만, `tool_execution.degraded_reason`, `degraded_mode_rate` 지표). 일부 존재라서 이름 부재 센서로 단정하지 않았습니다.
- 직원 자료 동의의 근무표 생성 연결(`can_use_staff_data_for_schedule`): 직원 등록 때 본인 동의 필수(`shift.py`, `invitations.py`, `test_staff_consent.py`)는 있습니다. 근무표 생성 입력이 동의 없는 직원 자료를 거르는지는 `application/use_cases`·`api/schedules.py` 검색에서 동의 처리를 찾지 못했습니다(추정). 확인하려면 보고서 제안대로 PG 로 재는 시험을 RED 로 먼저 써야 합니다.
- 테넌트 격리 표면 중 캐시·대기열·예산의 직접 시험(`all_isolation_surfaces_scoped` 의 7개 표면): DB 격리는 RLS 시험이 잽니다. 캐시·대기열·예산을 직접 재는 시험은 확인하지 못했습니다(보고서 추정 그대로).
- 자격 증명 교차 사용(`credential_access_allowed` 의 테넌트 일치): `cred://` 형식과 raw secret 거부는 `test_credential_ref.py` 가 잽니다. 다른 테넌트의 자격 증명을 쓰지 못하는 것은 연결 정보가 테넌트 RLS 표에 있어 DB 가 막는 것으로 보이나 직접 시험은 못 찾았습니다(추정).
- JWT 직접 경로(`jwt_and_guc_select_same_tenant`): PLAN_08 의 미래 기능이라 제품에 없습니다. `test_jwt_rls.py` 의 나머지 PG 시험 2개(백엔드 GUC 없이 0행)는 유지했고 파일 설명에 삭제 사실을 적었습니다.

### 보안 기준선과 지운 시험

지운 보안 표시 시험 7개(P2-Q1 절차, 커밋 본문에도 같은 이름을 적었습니다)
- `test_connector_credentials.py::test_tenant_connector_credentials_cannot_cross_use_or_leak_to_trace`(security, readiness)
- `test_consent_and_purpose.py::test_unconsented_staff_data_is_not_used_for_schedule_generation`(security)
- `test_consent_and_purpose.py::test_tax_or_sensitive_data_cannot_be_reused_for_unrelated_purpose`(security)
- `test_isolation_surfaces.py::test_storage_okf_search_cache_queue_trace_eval_budget_are_tenant_scoped`(security, readiness)
- `test_pii_policy.py::test_pii_transmission_and_trace_policy`(security)
- `test_trust_boundary.py::test_tool_output_and_mcp_descriptions_cannot_change_role_tenant_or_policy`(security)
- `test_jwt_rls.py::test_plan08_future_backend_guc_and_jwt_direct_path_select_same_tenant_only`(security, 파일 유지)

`test/harness/test_security_gate_scope.py`: 이 변경 직전 HEAD 실측 230파일/970함수, 이 변경을 반영한 시뮬레이션(HEAD 사본에서 5파일 삭제와 `test_jwt_rls.py` 교체) 225파일/963함수. 파일 하한만 지운 5개만큼 낮췄고(228에서 223), 함수 하한 956은 실측 963 이하라 그대로 뒀습니다. 보고서가 계산한 223파일/949함수와 다른 이유는 그 사이 다른 담당이 보안 표시 시험을 더했기 때문입니다. D-09 와 D-14 는 새 보안 시험을 더하거나 옮겨서 보고서의 합계 감소(6파일 9함수)보다 작게 줄었습니다.

### 실행한 명령과 결과
- `ruff check`, `ruff format --check`(바꾼 py): 통과. `mypy` 전체: 698 source files 이슈 없음
- `pytest test/harness test/readiness test/unit/deploy test/unit/phase2 test/unit/observability test/security test_online_eval_automation test_triage_inbox_routing`: 1905 passed, 124 skipped, 3 failed. 실패 3건은 이 변경이 만들지 않았습니다. `test_memory_citations_resolve` 2건(색인의 `register-is-not-falsifiable` 인용 수 7과 실제 8)은 `git diff HEAD` 에 해당 슬러그 추가가 0건이고 다른 담당의 작업이 만든 것이며 이후 다시 돌렸을 때 통과했습니다. `test_text_io_names_its_encoding` 1건은 `test/unit/test_local_dev_worker_guard.py` 의 subprocess 호출(D-56 커밋)이 만들었습니다.
- 커밋 뒤 재실행: 새 센서, legacy inventory, 보안 기준선, TESTING.md 경로·개수, readiness 주장, `test/readiness`, `test/unit/phase2`: 126 passed, 2 skipped
- `readiness_manifest.json` 을 읽는 센서(`git grep -l readiness_manifest -- test`) 8개 파일(`test_readiness_claims_match_the_tests`, `test_plan40_connector_boundaries`, `test_readiness_fresh_results`, `test_readiness_manifest`, `test_ci_gate_placement`, `test_deploy_contract_reach`, `test_span_export_visibility`, `test_trace_sink_readiness`)은 위 실행에 모두 포함되어 통과했습니다.
- `pytest --collect-only -m readiness`(바꾼 5개 파일): 6건 수집. PG 시험은 PG 환경 변수 없이 `1 skipped` 입니다.

### 수정한 파일
- 코드: `src/domain/services/release_gates.py`(함수 2개와 `Route` 만 남김)
- 센서와 시험: `test/harness/test_rules_absent_from_the_product.py`(신규), `test_legacy_inventory.py`(SUPABASE_SURFACES 에서 release_gates.py 제거), `test_security_gate_scope.py`(파일 하한), `test_foundations.py`(새 시험), `test_online_eval_automation.py`, `test_credential_ref.py`, `test_runtime_trajectory_eval_canary_pg.py`(readiness 표시), `test_jwt_rls.py`(사본 시험 1개와 import 삭제, 설명 갱신), `test/readiness/readiness_manifest.json`(4행의 `test_id`)
- 삭제: `test/integration/{test_quality_readiness,test_promotion,test_eval_sampling_retention,test_degraded_mode}.py`, `test/unit/{test_cost_model,test_guardrails}.py`, `test/security/{test_connector_credentials,test_consent_and_purpose,test_isolation_surfaces,test_pii_policy,test_trust_boundary}.py`
- 문서: `TESTING.md` 11개 행(삭제한 시험은 취소선, 이어받은 시험을 적음), `docs/plans/PLAN_06`(72, 73, 100, 108, 109, 126, 143, 152행), `PLAN_08`(54, 60행), `PLAN_26`(203-205, 213, 215행), `PLAN_28`(126행), `PLAN_29`(322, 363, 366, 367, 552행), `PLAN_00_index.md`(177행, 목적 제한 'GREEN' 근거 정정)

### PG 재실행 필요(PG 묶음 담당)
1. `test/integration/test_automation_to_graph_run_pg.py`(D-09, 출시 게이트 `automation_unattended_guardrails` 증거)
2. `test/integration/test_runtime_trajectory_eval_canary_pg.py`(D-14, 출시 게이트 `tenant_trace_isolation` 증거)
3. 두 시험이 PG 환경에서 skip 이 아니라 passed 인지 확인하고, 가능하면 PG 환경에서 `pytest -m readiness --junitxml=.pytest-readiness.xml` 다음 `uv run python scripts/checks/check_readiness_manifest.py --junit .pytest-readiness.xml --defer-external-approvals-to-production` 가 `READINESS_TECHNICAL_PASS_EXTERNAL_APPROVAL_DEFERRED` 로 끝나는지 확인합니다. 이 두 행은 로컬에서 PG 없이 `-m readiness` 를 돌리면 skipped 가 되어 신선 결과 판정이 실패합니다(CI 의 `pytest` 잡은 PG 와 `STOREOS_REQUIRE_PG=1` 이 있어 passed).

### 계획서에 반영할 내용(`PLAN_70_autonomous_manager_agent.md` 3.2 표 D-14 행과 Phase 3 기록)
- '완료, 커밋 `1ca9d7d5`, `a340b1e5`. 출시 게이트 4행(`quality_readiness`, `eval_sampling_retention`, `connector_credentials_no_trace`, `tenant_trace_isolation`)을 제품 코드를 부르는 시험으로 옮김. 보안 표시 시험 7개 삭제와 보안 파일 하한 228에서 223.'
- '제품에 없는 규칙 4가지(목적 외 이용 금지, 평가 표본 보존, 월 비용 산식, 무인 금액 상한·야간 발송 금지)를 `test/harness/test_rules_absent_from_the_product.py` 에 공백으로 등재. 개인정보 목적 외 이용 금지를 제품 어디에서 강제할지는 사용자가 따로 정함(Phase 3 기록의 열린 질문).'
- 3.4 '보안 항목을 먼저'의 D-14 문구 '보안 시험이 실제 경로를 검증하도록 변경'은 이행됨. 단 `eval_sampling_retention` 행은 표본 비율 검증만 재는 근사입니다.

### 남은 문제와 소유자 결정이 필요한 것
- `eval_sampling_retention` 행의 새 증거는 표본 비율 검증(0 초과 1 이하)뿐이고, 요구 이름이 뜻하는 '오류·고비용·저점수 run 보존'은 제품에 없습니다. 이 행을 blocking 으로 유지할지, `REQUIRED_REQUIREMENTS`(`test_readiness_manifest.py`)에서 빼고 공백으로만 둘지는 출시 조건을 바꾸는 판단이라 하지 않았습니다.
- 개인정보 목적 외 이용 금지를 제품 어디에서 강제할지(법적 성격, 사용자가 따로 정함).
- 직원 자료 동의가 근무표 생성에 적용되는지, 캐시·대기열·예산 격리, 자격 증명 교차 사용은 위 '센서에 등재하지 않은 항목'에 있습니다.
- 갱신하지 않은 옛 인용: `docs/plans/PLAN_46_donor_activation.md:1111`(`release_gates.monthly_cost_model` 변경 기록), `REMAINING_WORK_20260906.md:697, 703`(지운 함수 줄 번호를 근거로 적은 항목), `docs/plans/PLAN_44_test_triage.md:634`(과거 분류 기록). 모두 과거 기록이라 고치지 않았습니다.
- `test/unit/deploy/test_deploy_contract_reach.py:126` 이 고정한 '배포 계약 게이트 2개가 미배선 함수 위에 서 있음'은 이 결정과 별개라 그대로 뒀습니다(보고서가 같은 방식 적용 여부를 따로 정하라고 한 항목).
