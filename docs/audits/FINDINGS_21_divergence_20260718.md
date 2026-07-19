# #21 발산 조사 — 확정 발견 38건 (2026-07-18)

**출처**: 진단 `REPO_DIAGNOSIS_20260718.md` #21(api 판정 로직 domain 추출) 잔여 후보 16건에 대한
병렬 조사. 에이전트 126개 · 도구호출 3,024회. 각 주장은 **도달가능성**·**소비처/사실관계**
두 렌즈로 독립 반증을 거쳤고, 반증된 17건은 제외했다.

**왜 이 문서가 있나**: 5개 배치를 돌린 결과 #21은 리팩터링 작업이 아니라 **결함 발굴 작업**이었다.
"같은 규칙이 여러 곳에 구현돼 있다"는 지점마다 실제 결함이 나왔다(정정 액션 3건, 승인 timeout
4중 구현, 케이스 소유자 6곳 3갈래 → growth auditor 500). 이 문서는 그 렌즈를 잔여 후보 전체에
적용한 결과다.

## 등급 기준
- **A (11건)** — 점주·직원에게 **지금 잘못된 정보가 보이거나** 실제 비용/급여에 영향. 우선 수정.
- **B (5건)** — 표류 씨앗. 오늘은 값이 우연히 일치하지만 한쪽만 고치면 조용히 갈라진다.
- **C (22건)** — 계약 위생·테스트 공백·도달 불가 화석. 추출 작업과 함께 정리.

## 🔬 조사 이후 정정 (구현하며 드러난 것)

### F07 수기 이행확인서 — **조사가 진단한 것보다 원인이 깊다**
조사는 "생산자가 `state:` 접두를 쓰는데 도메인은 `attestation:`를 찾아 못 만난다"로
진단했다. 접두 불일치는 실재하고 고쳤다. 그러나 **테스트를 돌려보니 확인서 ref가
케이스에 도달조차 하지 않았다**:

```
evidence_refs = ['input:f07:proposal:beans', 'user:…', 'state:order_proposal_exports:…']
```

근본 원인은 `manager_case_projector._transition_path`다. `export_order_proposal`이
케이스를 이미 `EXECUTING`으로 올려놨고, `attest_manual_order`가 다시 `EXECUTING`을
목표로 하면 경로가 `()`가 되어 **증거 병합 루프가 아예 돌지 않는다**. 즉 F07만의 문제가
아니라 **"이미 목표 상태인 케이스에 실은 증거는 조용히 버려진다"**는 일반 결함이다.

수정 방향이 셋인데 **전부 설계 결정을 요구해 착수하지 않았다**:
1. **증거 전용 연산 추가**(`attach_case_evidence`) — `0051_manager_cases.sql`의
   `restrict_manager_case_update` 트리거가 `executing → executing`을 막으므로
   **보안 트리거를 완화하는 마이그레이션**이 필요하다. append-only·상태머신 강제를
   건드리는 변경이라 신중해야 한다.
2. **`record_manual_case_result`로 갈아타기** — 도메인에 이미 있는 전용 API이고
   `human_attestation_ref`를 타입 인자로 받는다. 다만 `MONITORING`으로 전이하므로
   **케이스 lifecycle 의미가 바뀌고** 프로젝터에 새 경로가 필요하다.
3. **모델 자체 재검토** — CSV를 내보낸 것(`export`)이 `EXECUTING`을 차지하는 게
   맞는가? 실제 "발주를 했다"는 순간은 수기 확인서다. export가 EXECUTING을 차지하지
   않으면 경로가 비지 않아 문제가 자연히 사라진다. **의미상 가장 옳아 보이나**
   제품 결정이다.

**교훈**: 에이전트 조사는 코드를 읽어 정확한 것을 말했지만 **실행하지 않았다**.
남은 A등급 항목도 착수 시 반드시 테스트로 재현부터 할 것.

### 재고 정책 부재 3갈래 — **발산은 실재하나 조사가 피해를 과장했다**
조사는 "조용한 오분류"라 했으나 **경고는 소비처가 있다**. `internal_operations.py:316`이
`severity=(ATTENTION if version.get("warnings") else INFO)`로 케이스 심각도를 올리므로
점주는 "주의" 신호를 받는다. 다만 **왜** 주의인지(단위 미상)는 표시되지 않는다 —
`policy_missing`·`unit_conversion_unavailable` 문자열 자체는 `web/`·`test/` 어디에서도
읽지 않는다.

발산 자체는 확인했다. 같은 SKU에 대해 읽기는 `blocked`, 생성은 201+영속화,
개정은 422다. 생성 경로만 `unit = "ea"`를 지어낸다(`InventoryPosition`에 `unit` 필드가
없어 실제 단위를 버리는 게 아니라 **없는 것을 만든다**).

**착수하지 않은 이유**: 세 경로 중 무엇이 옳은지가 제품 결정이다.
- 2:1로 "못 한다"가 우세하나, 생성 허용은 **온보딩 경로**일 수 있다(단위 정책을 아직
  설정하지 않은 신규 매장도 추천을 받게 하려는 의도). `legacy_unpacked_recommendation`
  이라는 이름과 경고 부착이 의도적 degraded 경로임을 시사한다.
- 지어낸 단위를 없애려면 "단위 미상"을 표현해야 하는데 스키마가 막는다 —
  `0056_f07_inventory_proposals.sql:14` `unit text NOT NULL CHECK (btrim(unit) <> '')`.
  즉 **마이그레이션 없이는 정직한 표현이 불가능**하다.
- 어느 쪽이든 `legacy_unpacked_recommendation` 경로를 고정한 테스트가 **0개**라
  현재 동작이 의도인지 미완성인지 코드만으로는 판정할 수 없다.

## ⚠️ 사람 판단이 필요한 항목 (에이전트가 임의로 결정하지 않음)
1. **급여 영향 라벨** — `unscheduled` 근태에 "급여 영향 없음"을 표시하는데 `run_payroll`은 그 시간을
   실제로 지급한다. 라벨을 사실에 맞추는 것은 버그 수정이지만, **LAB-01 노무사 독립 검수 대상 표면**이다
   (AGENTS.md: 코딩 에이전트가 사인오프를 대신할 수 없음). 수정하되 검수 항목으로 올린다.
2. **문의 라우팅 비대칭** — 점장이 올린 본사 문의를 읽을 수 있는 주체가 `hq_admin`뿐인데, 단일매장
   테넌트에는 hq_admin 멤버가 없을 수 있다. 또 `hq_admin`이 보낸 문의의 수신자 `platform`은
   **읽을 주체가 아예 없다**. python판과 RLS판이 서로 일치하므로 구현 드리프트가 아니라
   **설계 의도 확인이 필요**하다.
3. **결원 코디네이션 상태머신** — `reopened` 영구 래치·`responses[-1]` 전역 최신 1건 규칙은
   점주 화면의 의미를 바꾸는 제품 결정이다. 무엇이 옳은 표시인지 확인 후 수정한다.

---

# 확정 발견 (등급순)

### [A] vacancy_detail의 'reopened'가 selection_proposed를 영구 덮어쓴다 (재공고→재충원 정상 흐름이 전부 오분류)

- **대상**: `schedules::vacancy_self_status (src/infrastructure/api/schedules.py:2876)`
- **유형**: duplicate_rule_drift · **도달성**: live
- **해로운 방향**: 조용한 오분류. 철회는 원래 '재공고 후 다시 채우기' 위한 기능인데, 한 번이라도 철회가 발생한 결원은 성공적으로 재충원되고 승인 대기 중이어도 매니저 화면에 영구히 '재공고 필요'로 보인다. 매니저가 이미 채워진 자리를 다시 돌리거나(중복 contact_bundle=비용 발생), 승인 대기 중인 selection을 놓친다. 500은 아니고 UI 버튼도 막히지 않는다 — 순수 오정보다.
- **근거**:

  src/infrastructure/api/schedules.py:2834-2837 — `if selections: state='selection_proposed'` 다음 줄에 `if withdrawals: state='reopened'`가 무조건 실행된다. withdrawals는 by_kind.get('withdrawal')로 vacancy 전체·전 직원 대상이며 시각 비교가 없다. 반면 같은 규칙의 propose_vacancy_selection(2294-2306)은 `AND created_at>%s`로 '해당 응답 이후의 철회'만 차단하고, vacancy_self_status(2944)는 시간순 fold로 판정한다. 결과: 직원B가 available→철회(t1,t2) 후 직원C가 available(t3), 매니저가 C로 selection 제안(t4)하면 — propose는 C의 아티팩트만 보므로 정상 통과 — coordination_state는 여전히 'reopened'다. 기존 통합테스트(test/integration/test_schedule_api_pg.py:845)는 철회가 selection '이후'에 오는 순서만 검증해 이 래치를 통과시킨다.

### [A] vacancy_detail의 responses[-1]가 staff를 구분하지 않아 타인의 후행 'unavailable'이 지원자를 지운다

- **대상**: `schedules::vacancy_self_status (src/infrastructure/api/schedules.py:2876)`
- **유형**: duplicate_rule_drift · **도달성**: live
- **해로운 방향**: 조용한 오분류(under-report). 직원B가 '가능'으로 응답한 뒤 직원C가 '불가능'으로 응답하면 coordination_state가 'detected'로 되돌아간다. 매니저는 아무도 지원하지 않은 것으로 보고 selection 제안을 하지 않는다 — 실제로는 B가 수락하고 대기 중이다. 결원이 미충원 상태로 남는다.
- **근거**:

  src/infrastructure/api/schedules.py:2832 — `if responses and responses[-1]['payload'].get('response')=='available'`. responses는 2798-2802의 `ORDER BY created_at,id` 결과를 by_kind로 담은 것이라 전 직원 응답이 한 리스트에 섞여 있고, [-1]은 '시간상 마지막 1건'일 뿐 '지원자가 있는가'가 아니다. 같은 규칙을 vacancy_self_status(2917-2925)는 `AND subject_staff_id=%s`로 per-staff 분리해 판정하고, create_vacancy_approval_preview(2373-2381)는 `DISTINCT ON (subject_staff_id)`로 분리한다. 즉 5개 구현 중 vacancy_detail만 staff 축을 잃었다.

### [A] 가용 응답 자격의 정본이 read=frozen snapshot / write=live 재랭킹으로 갈라져, 연락받은 직원이 '가능' 버튼을 누르지 못한다

- **대상**: `schedules::vacancy_self_status (src/infrastructure/api/schedules.py:2876)`
- **유형**: affordance_enforcement_divergence · **도달성**: live
- **해로운 방향**: 사용자 가시 결함 양방향. (b)가 더 나쁘다 — 서버가 '근무 가능하세요?'라고 연락(contact_bundle, 비용 지출)해 놓고 앱에서는 수락 버튼이 회색으로 죽어 있다. 직원은 '불가능/질문 있음'만 누를 수 있어 결원이 채워지지 않고, 원인 표시도 없다. (a)는 눌리는 버튼이 422로 거절되는 경우다.
- **근거**:

  vacancy_self_status는 candidate_snapshot 아티팩트(2893-2913)에서 `candidate.get('eligible') is True`로 available 옵션을 정한다(2954-2959). 반면 submit_vacancy_response(2052-2057)·propose_vacancy_selection(2307-2312)·create_vacancy_approval_preview(2369-2372)는 전부 self._rank_candidates로 라이브 재계산한다. 스냅샷은 detect_vacancies(1921)에서만 생성되고 그 뒤 갱신되지 않는데, 자격 입력값인 availability는 put_availability(969-988, _self_access — 직원 본인이 쓴다)로 언제든 바뀌고 has_committed_overlap/labor_violation_codes도 이후 배정으로 바뀐다. 양방향 모두 도달: (a) 스냅샷 eligible=True인데 라이브 ineligible → mobile/app/index.tsx:1176-1186이 '가능' 버튼을 활성화하지만 서버는 InvalidValue('candidate failed full constraint revalidation')→translate(3051)에서 422. (b) 라이브 eligible=True라서 매니저가 approval-preview로 연락까지 보냈는데 스냅샷 eligible=False → responseOptions에 'available'이 없어 앱이 '가능' 버튼을 비활성화한다. 서버는 그 응답을 받아줬을 것이다.

### [A] responses[-1]가 vacancy 전역 최신 응답 1건만 봐서, 다른 staff의 무관한 'unavailable'이 후보의 available을 지운다

- **대상**: `schedules.py::PostgresScheduleService.vacancy_detail (coordination_state 순차 덮어쓰기 분류 블록, src/infrastructure/api/schedules.py:2825-2840)`
- **유형**: duplicate_rule_drift · **도달성**: live
- **해로운 방향**: 조용한 오분류 + 사용자간 간섭. staff B가 'available'로 응답한 뒤 아무 staff C가 'unavailable'을 넣으면 점주 화면의 coordination_state가 candidate_available → detected로 되돌아간다. 그런데 B의 /me는 여전히 'available'이고 propose_vacancy_selection(B)도 그대로 성공한다. 같은 사실에서 점주 뷰와 직원 뷰가 정반대를 말한다.
- **근거**:

  schedules.py:2832 `if responses and responses[-1]["payload"].get("response") == "available"`. `responses = by_kind.get("candidate_response", [])`(2820)는 artifact_rows(`ORDER BY created_at,id`, 2800)에서 채워지므로 responses[-1]은 **모든 staff를 통틀어** 가장 늦은 응답이다. per-staff 스코프가 없다. 반면 vacancy_self_status는 쿼리(2917-2924)에서 `AND subject_staff_id=%s`로 자기 것만 접는다. 도달 가능성: submit_vacancy_response(2033-2057)는 _self_access(2051)만 적용하고 — staff 역할 + store 일치 + active/employed 멤버십 — 자격 검사(2056)는 `if body.response == "available"`로만 걸린다. 즉 후보가 아닌 아무 재직 staff나 같은 매장의 아무 vacancy에 'unavailable'/'question'을 넣을 수 있다. migration 0063_f03_coordination_contracts.sql에도 staff별 응답 1건 제약이 없다(UNIQUE는 (tenant_id, idempotency_key)뿐).

### [A] `if withdrawals:`가 recency·staff 스코프 없이 영구 reopened를 강제해, 재응답과 대기 중인 selection_proposal을 둘 다 가린다

- **대상**: `schedules.py::PostgresScheduleService.vacancy_detail (coordination_state 순차 덮어쓰기 분류 블록, src/infrastructure/api/schedules.py:2825-2840)`
- **유형**: duplicate_rule_drift · **도달성**: live
- **해로운 방향**: 점주 읽기모델이 사실과 반대로 '다시 사람을 구해라'라고 말한다. 실제로는 (a) B가 근무 가능하거나 (b) R3/A1 승인 대기 중인 selection_proposal이 살아 있다. 점주가 stale한 reopened를 보고 중복 contact_bundle(승인-아웃박스 비용 발생 항목)을 다시 만들거나 중복 선정 제안을 시도하게 된다.
- **근거**:

  schedules.py:2836-2837 `if withdrawals: state = "reopened"` — 어느 staff의 철회든, 언제 일어났든, 무조건. 2834의 `if selections: state="selection_proposed"` 뒤에 오므로 선정 제안을 덮어쓴다. 나머지 4개 구현은 전부 per-staff + recency-aware다(위 duplicate 표: 2294-2306, 2373-2389, 2944-2946, 2105-2113). 도달 경로 (a) 재응답: B가 available→철회→다시 available. submit_vacancy_response에 상태 가드가 없고 DB 유니크 제약도 없어 막히지 않는다. self=available(+withdraw_response 액션 제공), detail=reopened. (b) 가려진 제안: B 철회 후 점주가 C에게 접촉→C available→propose_vacancy_selection(C) 성공. 2294-2306의 철회 필터가 `subject_staff_id=body.candidate_id`로 스코프돼 있어 B의 철회는 C 선정을 막지 않기 때문이다. 그런데 detail은 여전히 reopened. 회귀 커버리지 없음: test/integration/test_schedule_api_pg.py:795-845는 응답→선정→철회 순서(양쪽이 일치하는 정렬)만 고정하고 위 두 순서는 검증하지 않는다.

### [A] 'policy 없음' 규칙이 api 3곳에서 3가지 엄격도로 갈라진다 — 읽기는 차단, 생성은 허용+영속화, 개정은 422

- **대상**: `internal_operations::PostgresInternalOperationsService.inventory_status (순수 분류 루프 L597–673)`
- **유형**: duplicate_rule_drift · **도달성**: live
- **해로운 방향**: 조용한 오분류 + 사용 불가 객체 생성. store_manager가 orders 화면에서 SKU X를 '차단'으로 보고 있는 동안 POST /v1/ops/order-recommendations는 같은 SKU X에 대해 201을 반환하고, unit을 임의로 "ea"로 고정한 수량을 proposal로 영속화한다. 즉 단위 의미를 모르는 수량이 발주 제안으로 DB에 남는다. 500은 아니다.
- **근거**:

  internal_operations.py:606 `if policy is None:` → :612-613 status="blocked" + [policy_missing, unit_conversion_unavailable] (추천 미산출). 같은 조건이 :830-846에서는 차단 대신 legacy `recommend_order()`를 호출해 실수량을 만들고 :908-975에서 orders(status='recommended')와 order_proposal_versions(version 1)을 실제로 INSERT한다 — status 필드조차 없다. 세 번째로 :1099-1101은 같은 조건을 `raise InvalidValue(...)`로 하드 거부하고 :1763-1764 _translate가 422로 매핑한다. 라우트는 셋 다 등록돼 있고(:1902 GET /v1/inventory/status, :1908 POST /v1/ops/order-recommendations, create_order_proposal_version) 가드는 각각 _READ_ROLES/_WRITE_ROLES로 store_manager 이상이면 전부 통과한다.

### [A] F07 수기 이행확인서가 도메인의 MANUAL_ATTESTED 분기를 영원히 못 켠다 — 케이스가 '실행 안 됨'으로 표시된다

- **대상**: `internal_operations.py::PostgresInternalOperationsService.get_order_proposal (순수 꼬리 블록 L1457-1481, 실제 본문 L1450-1481)`
- **유형**: duplicate_rule_drift · **도달성**: live
- **해로운 방향**: 조용한 오분류. 점주가 전화로 실제 발주를 마치고 수기확인서를 등록해도 web이 렌더링하는 매니저 케이스 표면(web/components/ManagerCaseDetailSurface.tsx:179 detail.execution_status, web/components/ManagerBriefingSurface.tsx:47 item.execution_status)에 '실행 안 됨(not_executed)'이 뜬다. 도메인에는 정확히 이 상황을 위한 MANUAL_ATTESTED가 이미 있는데 닿지 못한다. 500이 아니라 무음 실패라 더 나쁘다 — 중복 발주를 유도한다.
- **근거**:

  internal_operations.py:1318이 evidence_ref를 f"state:manual_order_attestations:{id}" 로 만들어 L1333 evidence_refs=(attestation_ref,)로 케이스에 싣는다. 그런데 manager_case_decisions.py:60 _ATTESTATION_PREFIX = "attestation:" 이고 L87은 ref.startswith(_ATTESTATION_PREFIX)로만 판정한다. 'state:...' 는 이 접두를 만족하지 않는다. 따라서 EXECUTING + 수기확인서 케이스는 L65~L100의 모든 분기를 빠져나가 L101 ExecutionStatus.NOT_EXECUTED/StatusBasis.INTERNAL_STATE로 떨어진다. src/ 전체에서 'attestation:' 접두를 생산하는 곳은 incidents.py:812 단 하나이며 F07이 아니다(test/integration/test_manager_case_api_pg.py:318이 manual-result 커맨드로 직접 넣어주는 경로만 이 분기를 켠다).

### [A] unscheduled 근태 예외에 '급여 영향 없음'을 표시하지만 run_payroll은 그 시간을 실제로 지급한다

- **대상**: `src/infrastructure/api/operations.py::_attendance_exception_envelope (+ 모듈 상수 _ATTENDANCE_EXCEPTION_TYPE, L1972-1979)`
- **유형**: duplicate_rule_drift · **도달성**: live
- **해로운 방향**: 과소경고(under-warn) — 노무·급여라는 법적 민감 표면에서 점주에게 '이 예외는 돈이 안 나간다'고 단정하는데 실제로는 BASE(+야간·휴일 가산)가 지급된다. 500도 버튼 거부도 아니고 **조용한 오분류**라 점주가 예외를 검토 없이 넘기게 만든다. LAB-01 정확성 게이트(노무사 독립 검수 대상)의 취지와 정면으로 어긋난다.
- **근거**:

  operations.py:2018 `"payroll_impact": row["status"] != "unscheduled"` → unscheduled만 False. 이 값이 web/lib/labor-correction-types.ts:85 `payrollImpact`로 파싱돼 web/components/LaborCorrectionSection.tsx:139에서 `'급여 영향 없음'`으로 렌더된다.
  
  그런데 실제 급여 산식은 정반대다. operations.py:1510-1516의 worked_shifts 질의는 `SELECT ... FROM work_sessions ... AND actual_in IS NOT NULL AND actual_out IS NOT NULL` 로, **planned_start 유무를 전혀 보지 않는다**. 그리고 labor_payroll.py:142-145 `for shift in inp.worked_shifts: worked = shift.worked_hours; regular_hours += worked` → BASE 급여에 그대로 산입되고, _night_hours·_holiday_pay_for_shift 가산까지 탄다.
  
  도달 경로 실증: operations.py:660-668에서 planned_start/planned_end가 없으면 `planned = None`, L686 `record = classify(session)` → attendance_classifier.py:52-54 `if planned is None: return _record(AttendanceStatus.UNSCHEDULED)` (worked_hours = session.actual_worked_hours, >0). L700-717에서 status='unscheduled'로 attendance_records INSERT. 같은 work_sessions 행은 actual_in·actual_out이 모두 채워져 있으므로(L695 UPDATE actual_out) 급여 질의에 반드시 포함된다. 즉 '스케줄 없이 나와서 일한 날'이라는 흔한 케이스가 그대로 이 경로다.
  
  반대 방향 검증: sick_leave·record_missing은 True로 뜨지만 actual_out이 없어 worked_shifts에서 빠지므로 과다경고(안전 방향)다. 잘못된 방향은 unscheduled 하나뿐이다.
  
  테스트·스펙 부재 확인: `grep -rn unscheduled test/ docs/specs docs/plans/PLAN_40*.md` → attendance_classifier 단위 테스트 1건뿐. payroll_impact 규칙을 고정한 테스트도, 이를 규정한 스펙도 없다. web/lib/labor-e2e.ts 픽스처에도 unscheduled 행이 없어 E2E로도 안 잡힌다.

### [A] 일일 예외 판정이 sick_leave·unscheduled를 조용히 탈락시켜 점주에게 "예외 없음"으로 보고한다

- **대상**: `operations.py::_daily_operation_envelope (src/infrastructure/api/operations.py:2411-2559)`
- **유형**: duplicate_rule_drift · **도달성**: live
- **해로운 방향**: 조용한 과소보고. 병가 직원이 있는 날 /v1/operations/daily-status는 `owner_exceptions: []`·`manager_notification_required: false`를 반환하고(2543-2544행), 동시에 `normal_summary.on_time_attendance`(2547행)는 status=='on_time'만 세므로 그 행은 예외에도 정상 요약에도 안 들어간다 — 사영의 양쪽에서 동시에 사라진다. 반면 /v1/attendance/exceptions는 같은 행을 급여영향 예외로 띄우고 웹 LaborCorrectionSection이 '병가' 라벨로 렌더한다. 한 테넌트·한 날짜에 대해 두 표면이 서로 모순된 답을 준다. 500이나 노출된-거부 버튼은 아니고, 점주가 확인해야 할 사실이 EXE-01 표면에서만 증발하는 유형이다.
- **근거**:

  operations.py:2467-2472의 `attendance_exception_kinds`는 4키(record_missing/confirmed_absence/late/early_leave)뿐이고, 2480행 `if str(row["status"]) in attendance_exception_kinds`가 나머지를 필터링한다. 공급 SQL(operations.py:1420-1439)에는 status 조건이 없어 7개 상태가 전부 도달한다 — PEO-02측 SQL(836행 `status <> 'on_time'`)과 달리 사전 필터가 없다.
  
  도달 경로를 코드로 확인했다: (1) sick_leave — `AttendanceSessionBody.sick_leave`(operations.py:126, alias sickLeave)가 live write body 필드이고, submit_attendance(536-555행, _WRITE_ROLES=owner/hq_admin/store_manager) → submit_work_session(record_attendance.py:75) → classify(attendance_classifier.py:58 `if session.sick_leave:`) → attendance_records.status='sick_leave'. (2) unscheduled — clock_in(559-620행)에서 committed shift가 없으면 planned_start/end가 None으로 삽입되고, clock_out(697-717행)이 classify → `if planned is None: UNSCHEDULED`(classifier:52) → status='unscheduled'. 두 경로 모두 프로덕션 엔드포인트다.
  
  같은 행을 다른 두 구현은 예외로 취급한다: _ATTENDANCE_EXCEPTION_TYPE(1976-1978행)은 sick_leave→'sick_leave', unscheduled→'unmatched'로 매핑하고 payroll_impact는 `row["status"] != "unscheduled"`(2018행)라 sick_leave는 급여 영향 예외로 표시된다. attendance_notice.py:47-51은 두 상태 모두 점주 알림 문안을 만든다.

### [A] 발신 매핑의 치역 'platform'을 읽을 수 있는 주체가 어느 구현에도 없다

- **대상**: `internal_operations::_inquiry_target`
- **유형**: unpaired_fields · **도달성**: live
- **해로운 방향**: 조용한 유실. 오류도 빈 상태도 없이 스레드가 기록되고, 작성자에게는 자기 목록에 정상으로 보이므로 접수된 것처럼 읽힌다. 실제로는 어떤 인박스에도 도달하지 않는다.
- **근거**:

  internal_operations.py:1620이 hq_admin→'platform'을 기록한다(0018 SQL:107-117도 동일 허용). 그런데 수신함 매핑 어느 쪽도 'platform'을 인정하지 않는다: python판(1600-1605)의 절은 'store_manager'·'hq_admin' 두 값뿐이고, RLS inquiry_self_read(0018:43-73)도 같은 두 값뿐이다. 'platform'은 ProductRole에도 없다(product_actions.py:12 = owner|hq_admin|store_manager|staff|auditor). 별도 플랫폼 수신함 라우트도 없다 — /v1/inquiries는 2099·2112 두 개가 전부다. 즉 hq_admin이 보낸 문의는 actor_id 자기참조로만 보이고 수신자가 존재하지 않는다.

### [A] owner는 hq_admin으로 보내지만 store_manager 앞으로 온 것만 읽는다 — 점장의 본사 에스컬레이션이 점주에게 안 보임

- **대상**: `internal_operations::_inquiry_target`
- **유형**: unpaired_fields · **도달성**: live
- **해로운 방향**: 조용한 유실(hq_admin 부재 테넌트에서). 점장은 본사 문의를 올렸다고 인지하지만 어떤 인박스에도 뜨지 않는다. hq_admin이 있는 테넌트에서는 정상 동작하므로 파일럿 규모에서만 드러난다.
- **근거**:

  발신: _inquiry_target(1618-1619)에서 store_manager→'hq_admin', owner→'hq_admin'. 수신: list_inquiries(1600-1601)에서 owner|store_manager에게 주는 절은 `OR to_role='store_manager'`뿐이다. 따라서 점장이 올린 스레드(to_role='hq_admin')는 owner의 두 조건(actor_id=self, to_role='store_manager') 어디에도 걸리지 않는다. 읽을 수 있는 유일한 주체는 role='hq_admin' 멤버인데(1602-1603, SQL 61-71), _store_access:370이 hq_admin을 테넌트 전역 역할로 두므로 단일매장 점주 운영 테넌트에는 hq_admin 멤버십이 없을 수 있다. authz.py:83-86이 `role=%s AND status='active'`로 조회하므로 다른 역할이 hq_admin 자격을 대신 얻을 수도 없다. 다만 python판과 RLS판이 이 점에서 서로 일치하므로 구현 드리프트가 아니라 설계 자체의 비대칭이다 — 의도 확인 필요.

### [B] 같은 신선도 규칙이 11곳(+런타임 1곳)에 흩어져 결측→stale 정책이 3갈래로 갈라졌다

- **대상**: `grants.py::_freshness (src/infrastructure/api/grants.py:514)`
- **유형**: duplicate_rule_drift · **도달성**: live
- **해로운 방향**: 일관성 없는 stale 신호. 같은 '출처 결측' 사실이 operations 표면에서는 stale 배지로, finance·growth 표면에서는 정상으로 보인다. 조용한 오분류(500 아님).
- **근거**:

  grants.py:529 `stale_after is None or now > stale_after` / operations.py:2113 `bool(missing) or as_of > stale_after` / operations.py:2577 `bool(missing_fields) or effective_observed_at > as_of or as_of > stale_after` / manager.py:209 `stale_reason is not None or now > stale_after` 는 FAIL-CLOSED. 반면 finance.py:311 `now > stale_after` 와 growth.py:521 `now > deadline` 는 missing_fields를 **파라미터로 받아 DTO에 실어보내면서도 is_stale 계산에서 무시**한다. 나머지 5곳(manager.py:197, operations.py:1919, operation_sessions.py:362, schedules.py:766)은 missing 개념 자체가 없다. TTL 리터럴도 15분·5분·24시간·14일·3650일·row.ttl_days로 6종 분산. worklist는 4곳이라 했으나 실제로는 growth.py·schedules.py를 빠뜨린 11곳이다.

### [B] 시계 역전(미래 observed_at) 검사가 11곳 중 1곳에만 있다

- **대상**: `grants.py::_freshness (src/infrastructure/api/grants.py:514)`
- **유형**: duplicate_rule_drift · **도달성**: live
- **해로운 방향**: POS·직원 단말의 시계 오차나 조작된 observed_at이 들어오면 영구히 '신선한' 데이터로 표시된다. operations 표면만 이를 잡아낸다.
- **근거**:

  operations.py:2577만 `effective_observed_at > as_of` 로 미래 타임스탬프를 stale로 처리한다. 나머지 10곳은 관측 시각이 now보다 미래여도 `now > stale_after`가 false이므로 무조건 '신선'으로 판정한다. growth.py:508·finance.py:297은 tz-aware 여부만 검증하고 미래 여부는 보지 않는다.

### [B] opportunity의 preparation_allowed가 create_dossier의 적격성 게이트를 빠뜨려, 같은 공고에 대해 두 엔드포인트가 상반된 판정을 반환한다

- **대상**: `grants.py::PostgresGrantService.opportunity (준비 게이팅 L1087–1095) + PostgresGrantService.create_dossier (동일 게이트 L1385–1394)`
- **유형**: affordance_enforcement_divergence · **도달성**: live
- **해로운 방향**: 느슨한 쪽이 UI 노출 측이다. preparation_allowed를 준비 버튼의 게이트로 읽는 순간(필드명이 그렇게 읽히도록 돼 있다) 타 지역·타 업종 공고에 '준비 시작'이 활성화되고, 누르면 422 invalid_grant_data만 돌아온다 — 정정 액션 사례와 동일한 '서버가 거부할 버튼' 패턴이다. 지금 당장의 피해는 API 소비자(모바일웹·향후 상세 화면·외부 클라이언트)가 preparation_allowed를 신뢰해 사전 점검을 생략하는 것이고, 반대 방향(허용해야 할 것을 막음)은 아니다.
- **근거**:

  grants.py:1087-1095 (opportunity)는 사유 목록에 freshness·deadline·confidence만 모으고 explain_eligibility를 전혀 호출하지 않는다. 반면 grants.py:1384-1394 (create_dossier)는 `assessment = explain_eligibility(self._profile(dict(store)), grant)` 후 `if (assessment.status != "pass" or ...): raise InvalidValue("grant is not eligible for dossier preparation")`로 차단한다. 픽스처로 구체 확인: test/integration/test_grant_match_api_pg.py:50의 `wrong-region`(id 61000000-0000-0000-0000-000000000002)은 region=부산 / store A region=서울(L38) → 적격성 fail, 그러나 confidence=0.95·ttl=2·extracted_at=_NOW(신선)·apply_end=20260721(now=20260714 이후)라서 opportunity의 5개 사유가 모두 불성립 → preparation_allowed=True가 나온다. 같은 행에 대해 목록 엔드포인트는 draft_allowed=False를 반환하며 이는 같은 파일 L126이 assert하고 있다(`items["wrong-region"]["draft_allowed"] is False`). 구조적 원인: create_grant_router의 opportunity 라우트에는 store_id 파라미터가 없어 적격성을 계산할 수단이 없는데 필드명은 쓰기측 전제조건을 단언한다. 도달성 판정: 라우트는 등록돼 있고(create_grant_router), web/app/api/grants/opportunities/[opportunityId]/route.ts가 BFF로 프록시하며, 필드는 web/lib/api/generated.ts:300에 타입까지 노출돼 있다. 문서화된 클라이언트 흐름 자체가 GET opportunity → source_version 취득 → POST dossiers다(test/integration/test_dossier_case_pg.py:102-107). 즉 owner/store_manager 토큰으로 오늘 그대로 재현되는 계약 모순이다. 다만 web/ 전수 검색 결과 preparation_allowed를 렌더링하는 컴포넌트는 아직 없다(live-feature-types.ts는 draft_allowed만 소비) — 따라서 '지금 눌리는 버튼'은 없고, 계약 수준에서 live다.

### [B] recommend_campaign이 만든 create_plan 액션이 후속 라우트에서 422로 거부될 수 있다

- **대상**: `growth.py::_campaign_audience_snapshot (배제사유 분류 블록) + growth.py::campaign_opportunity 동일 블록`
- **유형**: affordance_enforcement_divergence · **도달성**: live
- **해로운 방향**: 눌러도 거부되는 버튼. 422 invalid_input('campaign audience has no currently eligible subjects')이며 사용자에게는 왜 추천이 났는데 계획을 못 만드는지 설명이 없다. 500은 아니다.
- **근거**:

  growth.py:1531 `available_actions=("create_plan",) if decision.outcome == "recommend_campaign" else ()`. 이 액션의 소비처인 create_campaign_plan은 growth.py:1708에서 outcome을 재확인해 통과시킨 뒤 growth.py:1748에서 `_campaign_audience_snapshot`을 호출하는데, 그 안의 판정 범위(세그먼트 멤버 + min_visits + 캠페인 실 cap)가 액션을 켠 판정 범위(매장 전체 + cap 1)와 다르다. 두 판정 사이에 원자성도 없다(1272는 별도 트랜잭션, 1748은 POST 시점의 다른 트랜잭션). 서버 라우트 자체는 존재한다: web/app/api/growth/campaign-opportunities/[opportunityId]/plans/route.ts → POST /v1/growth/campaign-opportunities/{id}/plans.

### [B] grant TTL 신선도가 date판(런타임 도구)과 datetime판(API 표면)으로 갈라져, UI가 만료로 표시한 공고에 대해 에이전트가 계속 초안을 만든다

- **대상**: `source_evidence_rollup — src/infrastructure/api/grants.py::PostgresGrantService._source_evidence (L621-658, worklist said "L~1100대" — 잘못됨; L1053/1125/1334는 호출부다) + src/infrastructure/api/operations.py::_daily_source_evidence (L2566-2593)`
- **유형**: duplicate_rule_drift · **도달성**: live
- **해로운 방향**: extracted_at의 시각이 t인 행은 API가 D+ttl일 t시부터 stale로 보고, 런타임 도구는 D+ttl+1일 00시까지 fresh로 본다 — 매 공고마다 최대 (24h − t) 길이의 창이 생긴다. 그 창에서 점주 화면은 '준비 차단 · source_stale_or_unversioned'를 보여주는데 에이전트 tick은 같은 공고로 grant_applications 초안을 계속 적재한다. 즉 UI가 금지라고 표시한 데이터로 백엔드가 산출물을 만드는 역방향 affordance 불일치이고, 만료 공고 기반 지원서 초안이라 사용자에게 실질 피해가 있다.
- **근거**:

  src/infrastructure/api/grants.py:526-529 는 `stale_after = observed + timedelta(days=ttl)` / `now > stale_after`로 **시각 단위** 판정한다. 같은 grants_catalog 행에 대해 src/infrastructure/runtime/tool_execution.py:555 는 `self.today() > extracted_date + timedelta(days=ttl)`로 **날짜 단위** 판정하고, 도메인 정본 src/domain/value_objects/grant_source.py:88 도 `(today - extracted_at).days > ttl_days`로 날짜 단위다. 도달성: `draft_grant_match`는 tool_execution.py:266 핸들러 맵에 등록돼 있고 L49 LOCAL_SYNC_TOOL_NAMES 허용목록에 있으므로 live다. 소비 경로도 확인했다 — grants.py:974-975 는 stale이면 draft_reasons에 'source_stale_or_unversioned'를 넣고, grants.py:1118 `preparation_allowed=not reasons`로 표면을 차단하며, web/lib/live-feature-types.ts:215-216 이 이를 `status · stale` / `준비 차단`으로 렌더한다. 반면 tool_execution.py:526 은 `GrantCandidate(stale=self._grant_is_stale(catalog))`를 match_and_draft에 넘기고, can_generate_draft(grant_source.py:95)는 stale=False이므로 초안을 생성한다.

### [C] draft 임계 0.6이 3곳에 하드코딩돼 있고 도메인 정본 can_generate_draft 호출은 반환값이 버려져 공회전한다

- **대상**: `grants.py::PostgresGrantService.opportunity (준비 게이팅 L1087–1095) + PostgresGrantService.create_dossier (동일 게이트 L1385–1394)`
- **유형**: duplicate_rule_drift · **도달성**: live
- **해로운 방향**: 현재 네 값이 모두 0.6으로 일치하므로 오작동은 없다. 위험 방향은 미래 드리프트다 — 도메인 임계를 조정해도 세 infra 사이트는 따라오지 않아 '읽기에선 준비 가능인데 쓰기에서 거부' 또는 그 역이 조용히 생긴다. 승인 timeout 사례(같은 판독 규칙 4곳, UI 노출 측만 느슨)와 같은 형태의 씨앗이다.
- **근거**:

  리터럴 전수 검색 결과 0.6은 src/infrastructure/api/grants.py:977, :1092, :1390 세 곳에 하드코딩돼 있고, 정본은 src/domain/value_objects/grant_source.py:20 `DRAFT_CONFIDENCE_THRESHOLD = 0.6`이다. L976-978은 `if not can_generate_draft(confidence=grant.confidence, stale=stale): if grant.confidence < 0.6: draft_reasons.append(...)` 형태라 바깥 가드가 무의미하다 — stale은 이미 L974-975에서 사유로 잡히므로 이 블록은 `if grant.confidence < 0.6:` 한 줄과 완전히 동치다. 도메인 헬퍼를 부르는 유일한 사이트인데 판정 근거로는 쓰지 않는다. opportunity(L1092)·create_dossier(L1390)는 헬퍼를 import조차 하지 않는다. SQL·TypeScript에는 재구현이 없음을 확인했다(마이그레이션의 confidence는 컬럼/CHECK뿐, 0.8 임계는 vision 전용).

### [C] 수신동의 규제 센서가 소스 문자열 매칭이라 campaign_opportunity 사본을 전혀 보지 못하고, 추출 시 깨진다

- **대상**: `growth.py::_campaign_audience_snapshot (배제사유 분류 블록) + growth.py::campaign_opportunity 동일 블록`
- **유형**: guard_vocabulary_gap · **도달성**: live
- **해로운 방향**: 규제 커버리지 착시. 개인정보·수신동의 게이트가 '테스트로 강제된다'고 보이지만 실제로는 5개 구현 중 2개의 소스 텍스트만 본다. 추출 작업의 직접적 차단 요인이기도 하다.
- **근거**:

  test/security/test_campaign_consent_recheck.py는 `inspect.getsource(PostgresGrowthService._active_customer_rows)`와 `inspect.getsource(PostgresGrowthService._campaign_audience_snapshot)`에 대한 substring assert다: "consent.status='granted'", 'bool(row["opted_out"])', 'int(row["sends_in_period"]) >= frequency_cap' 등. (a) campaign_opportunity의 사본은 감시 범위 밖이며 그 사본은 `>= _F10_FREQUENCY_CAP`이라 문자열도 애초에 안 맞는다. (b) 판정을 도메인으로 옮기면 해당 문자열이 함수 본문에서 사라져 이 보안 테스트가 실패한다 — 규제 규칙이 실제로 약해지지 않았는데도 실패한다.

### [C] 미배정 점장 sentinel ref가 두 철자로 기록된다 (role:store-manager vs 정본 role:store_manager)

- **대상**: `src/infrastructure/api/customer_cases.py::_manager_projection (worklist row 9, key incidents_manager_projection)`
- **유형**: duplicate_rule_drift · **도달성**: live
- **해로운 방향**: 오늘은 무해에 가깝다 — owner_ref를 join·필터·권한판정에 쓰는 곳이 없다. 마이그레이션(0051_manager_cases.sql:28, 0055_customer_cases.sql:28)은 공백 아님만 검사하고, web/은 CustomerCaseDTO.ownerRef를 문자열로 렌더만 한다(generated.ts:237). 그러나 manager_cases 테이블에 같은 개념이 두 철자로 축적되고 있으므로, 향후 '미배정 케이스' 필터나 재배정 배치를 정본 상수로 작성하면 사건(F09) 케이스만 조용히 누락된다. 지금 고쳐야 값싼 부류.
- **근거**:

  case_ownership.py:36이 정본 상수를 선언한다: `UNASSIGNED_STORE_MANAGER_REF = "role:store_manager"`(밑줄). operation_session_case_projection.py:79와 operations.py:324는 밑줄 형태를 쓴다. 그런데 incident_case_projection.py:80은 상수를 쓰지 않고 `owner_ref="role:store-manager"`(하이픈)을 하드코딩한다. `grep -rn "UNASSIGNED_STORE_MANAGER_REF"` 결과 이 상수는 case_ownership.py 자기 파일(36·56) 밖에서 **아무도 import하지 않는다**. 테스트 3곳(test/unit/domain/test_manager_case_projection.py:36, test/unit/infrastructure/test_manager_case_projector.py:40, test/e2e/test_plan40_local_feature_loops.py:139)이 하이픈 형태를 그대로 고정하고 있어 발산이 센서에 걸리지 않는다.

### [C] withdraw_vacancy_response에 '이미 철회됨' 검사가 없어 철회를 반복 접수한다

- **대상**: `schedules::vacancy_self_status (src/infrastructure/api/schedules.py:2876)`
- **유형**: duplicate_rule_drift · **도달성**: live
- **해로운 방향**: 서버가 UI보다 느슨한 방향. 중복 withdrawal 아티팩트가 쌓이고 매번 _case_projector.transition(...CaseLifecycle.ASSESSING)(2133-2144)이 재실행돼 manager_case lifecycle이 흔들린다. 각 중복 철회는 위 finding 1의 'reopened' 래치도 다시 건다. 500은 없다.
- **근거**:

  src/infrastructure/api/schedules.py:2105-2113은 본인 최신 candidate_response만 조회해 'available'인지 본다. 그 응답이 이미 철회됐는지(후행 withdrawal)를 보지 않는다. 같은 사실을 propose_vacancy_selection(2294-2306)은 `artifact_kind='withdrawal' AND created_at>%s`로 확인하고, vacancy_self_status(2944-2946)는 response_state='withdrawn'으로 보고하며 그때 withdraw_response 액션을 빼버린다(2961-2962). 즉 5개 중 철회 엔드포인트 자신만 자기 상태를 모른다. 가드는 _self_access(855-870)뿐이라 인증된 직원이 idempotency_key만 바꿔 직접 호출하면 통과한다. 앱은 availableActions로 게이트하므로 출하된 모바일 UI 경로로는 나오지 않는다.

### [C] 이의 검토 판정 범위 불일치: detail은 전체 objection, self는 최신 objection 1건만

- **대상**: `schedules.py::PostgresScheduleService.vacancy_detail (coordination_state 순차 덮어쓰기 분류 블록, src/infrastructure/api/schedules.py:2825-2840)`
- **유형**: duplicate_rule_drift · **도달성**: live
- **해로운 방향**: 안전한 방향(점주에게는 잔여 검토가 계속 보임)이고 VacancySelfStatusDTO가 구조적으로 'latest' 뷰라 의도된 차이일 여지가 크다. 다만 직원은 자기 이의가 다 처리된 줄 알게 된다. 우선순위 낮음 — F1/F2 fold 통합 시 자연히 정리된다.
- **근거**:

  detail(2838-2839)은 `any(str(objection["id"]) not in reviewed_ids ...)`로 **모든** 이의가 검토돼야 fairness_review_required를 벗어난다. self(2969-2973)는 `latest_objection` 1건만 보고 pending/reviewed를 정한다. staff가 objection1, objection2를 내고 점주가 objection2만 검토하면 self='reviewed', detail='fairness_review_required'. 참고로 review_vacancy_fairness:2233이 `subject_staff_id=str(objection["subject_staff_id"])`(이의 제기자)로 넣어주기 때문에 self의 per-actor 필터가 fairness_review를 제대로 집어올린다 — 이 짝은 올바르게 설계돼 있다. 또 detail의 `str(review["payload"].get("objection_id"))`는 objection_id 누락 시 문자열 "None"을 reviewed_ids에 넣지만, 2235가 항상 채우므로 도달 불가.

### [C] 공백만 있는 trace_id가 '중복' 오류로 잘못 진단된다 (두 규칙이 한 메시지로 붕괴)

- **대상**: `eval_promotion.py::PostgresEvalPromotionService._attested_candidates`
- **유형**: other · **도달성**: live
- **해로운 방향**: 사용자 가시 피해는 없다 — _translate(L2000-2001)가 InvalidValue를 detail='invalid_eval_input' 고정 문자열의 422로 뭉개므로 잘못된 문구는 클라이언트에 도달하지 않고 서버측 chained traceback에만 남는다. 피해는 운영 진단 방향에 한정된다(관리자가 '중복 trace_id'를 찾느라 실제 원인인 공백 traceId를 놓친다). 보안·정합성 영향 없음.
- **근거**:

  eval_promotion.py:472-473: `if not trace_id.strip() or trace_id in trace_ids: raise InvalidValue("attestation candidate trace ids must be unique")` — 서로 다른 두 규칙(공백 불가 / 중복 불가)이 하나의 조건과 하나의 메시지로 합쳐져 있다. 도달 가능하다: DTO(L1798)가 traceId에 min_length=1만 걸므로 `" "`(공백 1글자)는 pydantic을 통과하고(len==1), 라우트(L2043)가 model_dump()로 그대로 넘긴 뒤 L472의 `.strip()`이 빈 문자열이 되어 이 raise에 도달한다. 첫 후보에서 발생하면 trace_ids는 아직 빈 set이므로 '중복'은 명백히 사실이 아니다.

### [C] 결속 검사 3개 분기 전부 네거티브 테스트 0 — 삭제해도 스위트가 green

- **대상**: `src/infrastructure/api/eval_promotion.py::PostgresEvalPromotionService.propose — runtime_identity ↔ candidate_bundle 결속 검사 (_BUNDLE_FIELDS 9개 + model_name + policy triple), 본문 1120–1140행`
- **유형**: other · **도달성**: live
- **해로운 방향**: 클라이언트가 제어하는 값에 대한 fail-closed 게이트인데 회귀 센서가 없다. 결속 블록을 통째로 지우거나 _BUNDLE_FIELDS에서 executable_digest 한 개를 떨어뜨려도 pytest가 전부 통과한다 → 평가되지 않은 아티팩트로의 승격이 조용히 열린다. 진단 #21이 잡아온 다른 3건과 달리 이건 지금 깨진 게 아니라 '깨져도 안 보이는' 상태다.
- **근거**:

  eval_promotion.py:1124/1128/1138 세 개의 `raise InvalidValue` 문구를 src/·test/ 전수 grep하면 히트가 src 정의부 3줄뿐이다(테스트 인용 0). 통합 테스트 헬퍼 test/integration/test_eval_promotion_api_pg.py:288 `_promotion_context(bundle)`은 runtime의 9개 필드를 `**bundle`로, policySnapshot의 policyVersion/toolRegistryVersion/modelPolicyVersion(307-309)을 같은 `bundle[...]`에서 채운다. 즉 모든 호출이 정의상 결속을 만족해 거부 경로에 절대 들어가지 않는다. 필드 리스트 상수(_BUNDLE_FIELDS·_REPLAY_VERSION_FIELDS·_REQUIRED_IDENTITY_VERSIONS)도 test/ 전수 grep에서 히트 0이라 동기화 sentinel도 없다(test/unit/domain/test_runtime_contracts.py에 해당 항목 없음).

### [C] 정본 계약과 동일한 필드명(execution_status/status_basis)에 두 enum 어느 쪽에도 없는 값을 실어 보낸다

- **대상**: `internal_operations.py::PostgresInternalOperationsService.get_order_proposal (순수 꼬리 블록 L1457-1481, 실제 본문 L1450-1481)`
- **유형**: guard_vocabulary_gap · **도달성**: live
- **해로운 방향**: 오늘 이 응답을 렌더링하는 web 컴포넌트는 없다(web/app·components·lib 전수 grep에서 /api/order-proposals fetch 0건 — BFF 라우트만 존재). 따라서 화면 결함은 아직 없다. 그러나 HTTP 표면은 살아 있고, 누구든 이 응답을 manager-types.ts의 타입 가드나 live-feature-types.ts의 view()에 연결하는 순간 'manual_tracking'이 ExecutionStatus로 오인되거나 타입 가드가 조용히 통과시킨다. 진단 #21이 반복해서 잡아낸 '리터럴 중복 → 엄격도 발산'의 전형이다.
- **근거**:

  value_objects/manager.py:31-46 ExecutionStatus에 manual_tracking/proposal_ready/legacy_unversioned는 없다. L56-62 StatusBasis는 전부 대문자(MANUAL_ATTESTATION)인데 후보는 소문자 'manual_attestation'을 내보내고 proposal_only/legacy_unversioned는 아예 없는 값이다. 라우트 GET /v1/order-proposals/{proposal_id}(internal_operations.py:1959)는 response_model이 없어 검증 0이며, web/app/api/order-proposals/[...operation]/route.ts:13이 proxyManagerGet으로 그대로 프록시한다. manager-bff.ts의 proxyManager는 content-type/크기만 보고 본문 어휘를 검증하지 않는다(L744-770). 한편 web/lib/manager-types.ts:27-28은 같은 필드명을 canonical enum으로 타이핑한다.

### [C] DB가 이미 강제하는 status_basis를 읽지 않고 Python이 재계산한다 (짝 없는 저장 필드)

- **대상**: `internal_operations.py::PostgresInternalOperationsService.get_order_proposal (순수 꼬리 블록 L1457-1481, 실제 본문 L1450-1481)`
- **유형**: unpaired_fields · **도달성**: live
- **해로운 방향**: 즉시 해는 없으나 발산 예비 경로다. Python 리터럴을 고치면 응답 최상위와 attestation row 내부가 조용히 어긋난다 — DB CHECK는 여전히 'manual_attestation'을 강제하므로 마이그레이션 없이는 한쪽만 바뀐다.
- **근거**:

  migrations/0056:122-123이 manual_order_attestations.status_basis를 DEFAULT 'manual_attestation' + CHECK 단일값으로 저장한다. src/ 어디에도 이 컬럼을 이름으로 SELECT하거나 row['status_basis']로 읽는 코드가 없다(grep 0건). 대신 L1313과 L1470이 같은 문자열을 Python에서 다시 만든다. 아이러니하게 get_order_proposal의 SELECT *(L1444)는 이 컬럼을 attestation row 안에 담아 반환하므로, 한 응답 본문에 저장값과 재계산값이 동시에 들어 있고 리터럴이 우연히 일치해 오늘은 같아 보인다.

### [C] 'frozen budget cap'과 offer 유효창은 같은 요청 안에서 클라이언트가 함께 보내는 값이라 자기참조 검사다

- **대상**: `growth::CampaignPlanBody.preview_is_exact_and_non_dispatching`
- **유형**: unpaired_fields · **도달성**: live
- **해로운 방향**: 조용한 오분류·증거오염. 점주가 임의의 budget_cap_krw와 임의 유효창을 보내면 4대 게이트를 모두 통과하고, 그 payload가 preview_hash로 불변 서명돼 campaign_plan_versions에 남는다. 발송 API가 생겨 offer_facts.budget_cap_krw를 지출 권위로 읽으면 상한이 자기신고값이 된다.
- **근거**:

  게이트 (1)은 body.scheduled_at을 body.offer.valid_from/valid_until과 비교하고, 게이트 (3)은 body.expected_cost_krw를 body.offer.budget_cap_krw와 비교한다 — 세 값 모두 CampaignPlanBody/CampaignOfferFactsDTO의 클라이언트 입력이다(growth.py:261-296). 실제로 서버 저장분에 앵커된 재검증은 create_campaign_plan:1736-1746의 margin/inventory뿐이고, 그것은 opportunity['facts']를 읽는다. 그런데도 오류문구는 'exceeds the frozen budget cap'이다. budget_available=True 역시 1355·1394에서 하드코딩된다. 라우트는 마운트돼 있고(growth.py:2496-2510) 가드는 _WRITE_ROLES(owner·hq_admin·store_manager)뿐이다.

### [C] opportunity의 business_date·candidate_window가 계획의 scheduled_at을 전혀 구속하지 않는다

- **대상**: `growth::CampaignPlanBody.preview_is_exact_and_non_dispatching`
- **유형**: unpaired_fields · **도달성**: live
- **해로운 방향**: 이중. (a) 한 달 전 수요·마진·재고 사실로 산정된 기회가 오늘의 할인 계획을 정당화한다(점주는 수동으로 실제 발송한다). (b) attest_manual_campaign_result:1856-1857의 `performed_at < scheduled_at` 가드가 scheduled_at 백데이트로 무력화돼, 사후에 '계획된 캠페인'을 지어내고 결과를 증명할 수 있다.
- **근거**:

  campaign_opportunities는 business_date(0061 SQL:13)와 candidate_window(:14)를 갖고 UI는 '후보 시간 14:00-17:00'을 그대로 노출한다(web/lib/live-feature-types.ts:237). create_campaign_plan(growth.py:1658-1760)은 opportunity를 id로만 조회해 outcome=='recommend_campaign'만 확인하고, business_date를 scheduled_at과도 now와도 비교하지 않는다. DTO 게이트도 scheduled_at을 now와 비교하지 않으므로 과거 시각도 통과한다. 즉 한 달 전 business_date의 기회에, 과거로 백데이트한 scheduled_at으로 계획을 만들 수 있다.

### [C] BFF가 status를 필수로 요구하는데 공개 계약(OpenAPI/generated.ts)과 서버는 선택값이다

- **대상**: `growth::CampaignPlanBody.preview_is_exact_and_non_dispatching`
- **유형**: affordance_enforcement_divergence · **도달성**: live
- **해로운 방향**: 공개 타입을 그대로 따른 클라이언트가 status를 생략하면 서버가 받아줄 요청이 프록시에서 400으로 거절된다. 사용자에게는 '표시된 필드만 입력해 주세요'라는, 원인과 무관한 문구가 뜬다. 현재 레포 내 UI가 이 body를 만들지 않아 실사용 노출은 없지만 라우트는 열려 있다.
- **근거**:

  web/lib/manager-bff.ts:533-537의 shape() required 맵에 `status: literal('preview','adopted','held')`가 들어 있다. shape()(:269-279)는 required 키 부재 시 false를 반환한다. 반면 서버는 `status: Literal[...] = 'preview'`(growth.py:269)로 기본값이 있고, 생성 타입도 `"status"?:`로 선택 표기다(web/lib/api/generated.ts:215). 실패 시 proxyFeaturePost(web/lib/manager-feature-route.ts:29-31)가 400 'invalid_feature_mutation'과 '요청 항목 또는 형식이 올바르지 않습니다.'를 돌려준다. web/lib/contract-parity.test.ts·manager-types.ts에 CampaignPlan 항목이 전혀 없어 이 request 계약은 표류 감시 밖이다(grep 결과 0건). 유일한 테스트(manager-bff.test.ts:285)는 status를 명시해 보내므로 divergence를 못 잡는다.

### [C] 두 versions_available 클로저의 차이는 의도적이다 — 단, _evaluate_canary 쪽 사본은 죽어 있다

- **대상**: `eval_promotion::versions_available (decide 클로저 1334-1351 / _evaluate_canary 클로저 1579-1599)`
- **유형**: other · **도달성**: unreachable
- **해로운 방향**: 무해(fail-closed 방향 유지). 상태 판정은 1530/1532가 더 엄격하게, 더 구체적인 에러 메시지로 이미 수행한다. 위험은 반대 방향의 오해다 — 읽는 사람이 두 클로저의 차이를 '엄격도 발산'으로 오독해 클로저 A를 B에 맞춰 느슨하게 만들면(candidate 분기에 "canary"/"active" 추가) decide가 이미 canary 중인 버전을 재승인 시도하게 되고, commit의 `AND status='candidate'` CAS(1357-1368)가 rowcount 0으로 잡아 EvalVersionUnavailable(409, test:1897이 검증) 대신 EvalPromotionConflict를 던지게 되어 계약된 에러 표면이 바뀐다.
- **근거**:

  diff 결과 두 클로저는 **정확히 한 conjunct만** 다르다. eval_promotion.py:1336 `candidate["status"] == "candidate"` vs :1581-1584 `candidate["status"] in {"canary", "active"}`. known_good 분기(1342-1350 / 1590-1598)는 바이트 동일. 이 차이는 **사고가 아니라 의도**다 — decide는 candidate→canary 전이 *직전*이라 'candidate'를, _evaluate_canary는 이미 canary 중이라 'canary'를 확인하는 것이 각 단계에 맞다. 그러나 클로저 B는 죽어 있다: 1516에서 lock=True로 뽑은 고정 dict를 1530 `if candidate["status"] != "canary": raise EvalPromotionConflict`, 1532 `if known_good["status"] != "known_good": raise EvalVersionUnavailable`가 이미 정확 일치로 가둔다. candidate/known_good은 _find_version이 반환한 `dict(row)`이고 1530~1632 사이 재조회·변형이 없다. 따라서 클로저 B 호출 시점에 두 conjunct는 항상 True이며 클로저 B ≡ `_artifact_available(...)`뿐이다. `"active"` 멤버는 100% 도달 불가.

### [C] model_versions.status='active'는 레포 전체에서 한 번도 쓰이지 않는 죽은 어휘 — 판독기 6곳이 쓰기 집합보다 넓다

- **대상**: `eval_promotion::versions_available (decide 클로저 1334-1351 / _evaluate_canary 클로저 1579-1599)`
- **유형**: guard_vocabulary_gap · **도달성**: unreachable
- **해로운 방향**: 현재 무해 — 판독 집합이 쓰기 집합보다 넓은(reader ⊋ writer) 방향이라 fail-safe다. 위험은 잠재적이다: 누군가 'active'를 쓰기 시작하면 세 갈래로 동시에 깨진다. (1) DB 단일-canary 불변식이 뚫린다(부분 인덱스가 status='canary'만 덮으므로 canary 1행 + active 1행 공존 가능) — 이때 canary.py:610 `len(candidates) > 1`이 ValueError를 던져 해당 capability의 run 생성 전체가 멈춘다. (2) run_factory.py:482·curation.py:166은 'active' 행을 baseline으로 못 봐 조용히 무시한다. (3) web/components/SurfaceClient.tsx:128이 `status === 'canary'`로만 거르므로 canary 표면에서 그 행이 사라지고 canaryTraffic이 0으로 표시된다(서버는 IN ('canary','active','known_good')로 내려보내는데 UI만 좁음).
- **근거**:

  쓰기 전수: register_model_version(eval_promotion.py:771-779)의 시그니처는 `status: Literal["candidate", "known_good"]`이고 docstring이 "Register only immutable candidate/rollback artifacts, never active traffic"라 명시한다. UPDATE는 :1357 'canary', :1648 'rolled_back', :1662 'known_good', :1687 'canary', :1718 'rolled_back', :1723 'known_good'뿐. 마이그레이션 backfill에도 model_versions를 'active'로 쓰는 문장이 없고, test/ INSERT도 전부 candidate/canary/known_good/rolled_back만 쓴다(test_dashboard_api_pg.py:185-187 등). 반면 판독기는 'active'를 routable로 취급한다: eval_promotion.py:1581, canary.py:273, canary.py:596, canary.py:609, composition.py:1904, dashboard.py:153. 동시에 run_factory.py:482, curation.py:166, runtime_eval.py:672는 'active'를 **빼고** 읽는다. 부분 유니크 인덱스 0019:75-77은 `WHERE status = 'canary'`라 'active'를 덮지 않는다.

### [C] matches 루프의 source_mode 재검사 분기는 도달 불가능한 죽은 코드다

- **대상**: `grants.py::PostgresGrantService.opportunity (준비 게이팅 L1087–1095) + PostgresGrantService.create_dossier (동일 게이트 L1385–1394)`
- **유형**: other · **도달성**: unreachable
- **해로운 방향**: 무해하지만 오해를 부른다. 소스 모드가 런타임에 검증되는 것처럼 읽혀, 추출 시 이 조건을 도메인 게이트로 옮기면 존재하지 않는 규칙을 도메인에 새기게 된다. 추출 범위에서 제외하고 삭제하는 것이 맞다.
- **근거**:

  grants.py:1026-1027 `if source_mode is not DataSourceMode.LIVE: raise InvalidValue("unexpected grant source mode")`. 그러나 _source_mode(grants.py:507-511)는 fixture/mock/sample이면 raise하고 그 외에는 무조건 DataSourceMode.LIVE를 반환한다 — 다른 값을 낼 경로가 없다. 게다가 이 검사는 L987에서 item을 이미 items에 append한 뒤에 실행되므로, 설령 도달하더라도 방어 순서가 뒤집혀 있다.

### [C] available_actions가 역할로 게이팅되지 않아 auditor에게 쓰기 액션이 내려간다

- **대상**: `growth.py::_campaign_audience_snapshot (배제사유 분류 블록) + growth.py::campaign_opportunity 동일 블록`
- **유형**: affordance_enforcement_divergence · **도달성**: latent_blocked_by_guard
- **해로운 방향**: 현재 UI 렌더링 경로가 없어 dead button은 아직 안 뜬다. 그러나 HTTP 응답 본문에는 auditor에게 create_plan이 실제로 내려간다 — 표면이 available_actions를 읽는 순간(또는 다른 클라이언트가 계약대로 소비하는 순간) 눌러도 403인 버튼이 된다. 계약 수준에서는 live.
- **근거**:

  growth.py:1180 campaign_opportunity는 `self._require_role(identity, _READ_ROLES)`이고 _READ_ROLES = {owner, hq_admin, store_manager, auditor}(growth.py:80). create_campaign_plan은 growth.py:1747 부근에서 `self._require_role(identity, _WRITE_ROLES)` = {owner, hq_admin, store_manager}(growth.py:81)라 auditor는 403 forbidden(main.py:376). 그런데 growth.py:1531의 available_actions는 role 조건이 전혀 없다. 같은 파일군의 올바른 패턴은 schedules.py:1575/1615 `("edit_draft",) if identity.role in _WRITE_ROLES else ()`. 다만 web/components/LiveFeatureSurface.tsx는 campaigns 표면에서 available_actions를 읽지 않는다(web/lib/live-feature-types.ts:227-240은 outcome·confidence·reasons만 매핑) — available_actions를 렌더하는 것은 ManagerCaseDetailSurface.tsx:79뿐이고 그건 F10 envelope가 아니라 매니저 케이스다.

### [C] grants 롤업이 스스로 계산한 missing_fields·completeness_ratio를 is_stale에 반영하지 않고, 파싱 불가 그룹은 evidence에서 통째로 사라진다

- **대상**: `source_evidence_rollup — src/infrastructure/api/grants.py::PostgresGrantService._source_evidence (L621-658, worklist said "L~1100대" — 잘못됨; L1053/1125/1334는 호출부다) + src/infrastructure/api/operations.py::_daily_source_evidence (L2566-2593)`
- **유형**: unpaired_fields · **도달성**: latent_blocked_by_guard
- **해로운 방향**: DB 제약이 없는 컬럼이라 레거시/수동 적재 행 하나만 들어와도, 신선도를 판독조차 못한 카탈로그가 web에서 stale 배지 없이 정상으로 렌더된다. 그룹 전체가 무효면 evidence 엔트리가 사라져 '오래됐다'가 아니라 '문제 없음'으로 읽히는 조용한 오분류다(mobile은 length===0을 unavailable로 분기해 이 함정을 피하고 있어, 두 클라이언트의 안전성이 갈린다).
- **근거**:

  src/infrastructure/api/grants.py:635-636 은 그룹 내 valid 행이 0이면 `continue`로 해당 source의 SourceEvidenceDTO를 아예 만들지 않는다. 일부만 무효인 경우 L651-654 에서 `completeness_ratio=len(valid)/len(group)`, `missing_fields=('catalog_freshness',)`를 채우면서도 L650 `is_stale=now > stale_after`는 최신 valid 행만 보므로 **is_stale=False + missing_fields 비어있지 않음**이라는 조합이 나온다. operations.py:2577 은 같은 상황을 `bool(missing_fields) or ...`로 stale 처리하므로 두 표면의 FreshnessDTO 어휘가 정반대다. 소비처 web/lib/live-feature-types.ts:63 은 is_stale만 보고 missing_fields·completeness_ratio를 읽지 않으며, `.some()`이므로 빈 배열은 false(fresh)로 접힌다. 도달성 판정: 스키마상 src/infrastructure/persistence/migrations/0005_mon03.sql:14-15 의 ttl_days·extracted_at은 NOT NULL도 CHECK도 없어 NULL이 표현 가능하지만, 유일한 생산 writer인 src/application/use_cases/ingest_grants.py:68-69 가 GRANT_SOURCES spec에서 항상 유효한 int/타임스탬프를 채운다(composition.py:761 ingest 배선도 이 경로만 쓴다). 따라서 코드 가드가 아니라 writer 규율에만 막혀 있는 latent다. 참고로 grants.py:1334 의 명시적 빈 튜플(`() if source is None else ...`) 경로는 같은 DTO에서 source_changed=True(L1141-1143)가 함께 나가고 web DossierView가 sourceChanged를 읽으므로 보완돼 있다.

### [C] vacancy_detail의 available_actions가 coordination_state와 무관하게 항상 3개를 내보내, detected 상태에서 서버가 반드시 거부할 액션을 노출한다

- **대상**: `schedules.py::PostgresScheduleService.vacancy_detail (coordination_state 순차 덮어쓰기 분류 블록, src/infrastructure/api/schedules.py:2825-2840)`
- **유형**: affordance_enforcement_divergence · **도달성**: latent_blocked_by_guard
- **해로운 방향**: 지금은 무해(소비처 없음). 그러나 F03 점주 표면이 붙는 순간 '눌러도 400으로 거부되는 버튼' 3건이 그대로 노출된다 — 정정 액션·승인 timeout 배치에서 이미 3건 발생한 것과 동일한 패턴.
- **근거**:

  schedules.py:2868-2872는 `("prepare_candidate_contact","review_fairness","propose_selection") if identity.role in _WRITE_ROLES else ()`로, coordination_state를 전혀 보지 않는다. 소비처 대조: `review_fairness` → POST /v1/vacancies/{id}/fairness-reviews는 review_vacancy_fairness:2219-2226에서 기존 objection이 없으면 InvalidValue("employee objection not found"). `propose_selection` → propose_vacancy_selection:2292-2293에서 최신 응답이 available인 후보가 없으면 InvalidValue("candidate has not accepted the vacancy"). 즉 state='detected'(응답·이의 0건)일 때 두 액션은 100% 거부된다. 다만 latent로 판정한다: web/·mobile/ 전 소스에서 이 envelope의 available_actions를 읽는 렌더러가 없다(web/app/api/vacancies/[[...operation]]/route.ts:18은 프록시만, mobile/app/index.tsx는 /me = VacancySelfStatusDTO만 소비). 현재 렌더러가 없어 버튼으로 뜨지는 않는다.

### [C] trace_id 유일성 규칙이 api에만 있고 도메인 집합 불변식에는 없다

- **대상**: `eval_promotion.py::PostgresEvalPromotionService._attested_candidates`
- **유형**: duplicate_rule_drift · **도달성**: latent_blocked_by_guard
- **해로운 방향**: 지금은 무해하다. 그러나 규칙이 바깥 층에만 있어서, build_eval_dataset을 쓰는 두 번째 호출부(배치 인입·CLI·PLAN_11 golden flywheel 승격 등)가 생기면 중복 trace_id가 조용히 통과한다. 그 경우 예외가 아니라 **같은 trace가 데이터셋에 2번 들어가 채점 가중치가 조용히 왜곡**된다 — 500이 아니라 무음 오분류 방향이라 더 나쁘다. EvalDataset의 external_sha256은 snapshot_bytes로만 계산되므로 candidates 중복은 digest에도 드러나지 않는다.
- **근거**:

  eval_promotion.py:463-474가 trace_ids set으로 중복을 거부하는 유일한 지점이다. 반면 같은 candidate 집합을 받는 도메인/애플리케이션 층은 유일성을 보지 않는다 — application/use_cases/phase2_foundations.py:349-355는 assert_tenant·capability 일치·promotable만 검사한 뒤 `sorted(candidates, key=lambda item: item.trace_id)`로 trace_id를 **정렬 키로 쓰면서도** 중복을 거르지 않고, domain/entities/phase2_foundations.py:467-478의 EvalDataset.__post_init__도 동일하게 누락한다. 저장층도 못 잡는다: 0043 SQL의 candidate_manifest CHECK(L8-10)은 array·non-empty만 본다. 전 레포 grep 결과 `trace_ids`/중복 판정은 eval_promotion.py:472 단 1곳(다른 히트는 무관한 테스트명). 도달성 판정: EvalDataset을 만드는 생성자는 build_eval_dataset(phase2_foundations.py:357) 하나뿐이고, 그 프로덕션 호출부는 eval_promotion.py:631 하나뿐이며 바로 앞 L603에서 _attested_candidates가 이미 중복을 거른다. 따라서 현재는 api 가드에 막힌 latent다.

### [C] 미지정 status fallback 'unmatched'가 정식 unscheduled 매핑값과 충돌해, 같은 라벨에 정반대 급여영향이 붙는다

- **대상**: `src/infrastructure/api/operations.py::_attendance_exception_envelope (+ 모듈 상수 _ATTENDANCE_EXCEPTION_TYPE, L1972-1979)`
- **유형**: other · **도달성**: latent_blocked_by_guard
- **해로운 방향**: 조용한 오분류(장래) — 방어벽이 DB 제약이 아니라 '쓰는 곳이 한 군데뿐'이라는 우연에 걸려 있다. 터지는 순간 예외도 로그도 없이 라벨과 급여 문구가 뒤섞인다.
- **근거**:

  operations.py:2009 `_ATTENDANCE_EXCEPTION_TYPE.get(str(row["status"]), "unmatched")` 의 fallback 값이 L1978 `"unscheduled": "unmatched"` 와 같은 문자열이다. 미지정 status X가 들어오면 type='unmatched'(화면 라벨 '예정 외 기록', LaborCorrectionSection.tsx:28)인데 payroll_impact는 L2018 `X != "unscheduled"` → **True**. 진짜 unscheduled 행은 같은 라벨에 payroll_impact=False. 즉 화면상 구별 불가능한 두 행이 정반대 급여 문구를 단다.
  
  도달 차단 근거(코드로 확인): (1) migrations/0007_peo02.sql:24-38 attendance_records에 status CHECK 제약이 **없다**(자유 텍스트). (2) 그러나 INSERT는 operations.py:700-717 한 곳뿐이고 값은 `record.status.value` — attendance_classifier.classify() 산출물이라 AttendanceStatus 7값으로 닫혀 있다. (3) 정정 승인은 원본을 바꾸지 않는다(`original_record_mutated=False`, L1955). (4) migrations/0050은 legacy 'absent'를 record_missing으로 이미 정규화했다.
  따라서 현재는 도달 불가. 다만 DB 제약이 없으므로 status가 하나라도 늘거나 외부 인입이 생기면 즉시 live로 바뀌며, 그때 아무 예외도 뜨지 않고 조용히 잘못 표시된다.

### [C] manual_check_incomplete 판정이 잘못된 status 어휘를 읽어 영구히 발화하지 않는다

- **대상**: `operations.py::_daily_operation_envelope (src/infrastructure/api/operations.py:2411-2559)`
- **유형**: guard_vocabulary_gap · **도달성**: unreachable
- **해로운 방향**: 3종 예외 중 1종이 죽은 코드다. 비전 평가가 사진을 FAIL/INVALID로 판정해도 점주의 일일 현황에는 절대 예외로 뜨지 않고, `manual_evidence_received: len(manual_checks)`(2548행)는 실패분까지 포함해 세므로 '증빙 N건 접수'로 정상처럼 보인다. 조용한 과소보고이며, 현재 소비처가 없어 사용자 가시 결함은 아직 아니지만 계약 필드로 이미 클라이언트에 프록시된다.
- **근거**:

  operations.py:2489 `if row["status"] in {"FAIL", "INVALID"}`가 manual_checks 행에 적용된다. 그러나 manual_checks.status의 유일한 writer는 receive_manual_photo.py:35 `"status": "received"`이고, 테이블은 append-only다 — migrations/0004_exe01.sql:4 `REVOKE UPDATE, DELETE ON manual_checks FROM app;`이고 0015_phase2_platform.sql:557-561의 authenticated GRANT 목록(tenant_memberships·consent_records·staff_tasks·inquiry_threads·notification_deliveries)에 manual_checks는 없다. 따라서 어떤 앱 경로로도 이 컬럼은 'received'에서 바뀌지 않는다.
  
  PASS/FAIL/INVALID는 다른 어휘다: manual_check_eval_result.py:18의 ManualCheckEvalResult가 소유하고, rendered_result_store.py:61이 run_id 키로 rendered_results 테이블에 저장한다. daily-status SQL(operations.py:1441-1449)은 manual_checks만 SELECT하고 rendered_results와 조인하지 않는다 — 두 테이블을 잇는 조인은 레포 전체에 없다.
  
  방증: 문자열 `manual_check_incomplete`는 레포 전체에서 생산 지점(2484행) 단 1회만 등장한다. 이를 단언하는 테스트도, 소비하는 web/·mobile/ 코드도 없다(web의 daily-status route.ts:11은 순수 프록시, mobile/lib/daily-operations.ts의 projectDailyOperations는 owner_exceptions를 아예 읽지 않는다). 참고로 동일 리터럴 집합이 detect_repeat_miss.py:42에도 있는데 그쪽은 ManualCheckEvaluatedEvent에 적용하므로 올바르다 — 2489행이 어휘를 잘못 고른 쪽이다.

### [C] quiet-hour 강제의 유일한 실경로는 파생시각, 발송경로(휴면)는 caller가 준 시각을 믿는다

- **대상**: `growth::CampaignPlanBody.preview_is_exact_and_non_dispatching`
- **유형**: duplicate_rule_drift · **도달성**: latent_blocked_by_guard
- **해로운 방향**: 지금은 무해(미배선). 카카오 친구톡이 배선되는 순간 정보통신망법 야간광고 금지에 대응하는 유일한 실발송 가드가 호출자 제공 정수를 신뢰하게 된다 — 호출자가 scheduled_at=23:00인 계획에 local_hour=14를 넘기면 야간 발송이 조용히 통과한다. 두 리터럴이 지금 우연히 같다는 사실이 표류를 감춘다.
- **근거**:

  growth.py:280-282는 `self.scheduled_at.astimezone(_STORE_TIMEZONE).hour` 로 서버가 시각을 파생한다. phase2_growth.py:191-209는 같은 [8,21) 리터럴을 쓰지만 `local_hour: int` 를 파라미터로 받고 `if not 0 <= local_hour <= 23` 범위검증만 한 뒤 그대로 게이트에 넣는다 — 실제 발송 callback(`send`)을 실행하는 쪽이 이쪽이다. 도달성: run_kakao_campaign은 src/ 어디에도 import되지 않는다(growth.py:25-32·internal_operations.py:22-25 확인). docs/specs/…v1.0.md:6805,6817이 '캠페인 dispatch API 없음 / quiet hours·kill switch 순수 규칙만 있음'이라고 명시하므로 휴면은 의도된 상태다.
