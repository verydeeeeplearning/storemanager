# PLAN_40 — Agentic Manager 채택·Disposition 기록

| 항목 | 내용 |
|---|---|
| `doc_status` | Applied |
| `adoption_date` | 2026-07-14 |
| 결정 근거 | 사용자 구현 지시 + `drafts/plan_40_agentic_handoff/PLAN_40*` 7문서 (해당 draft는 owning PLAN에 흡수 완료 후 2026-08-07 레포 정리에서 삭제. 원문은 git 히스토리 `d1fbef4` 이전 커밋에서 복구 가능하며, 채택된 결정 자체는 본 문서 §1 이하가 정본이다) |
| 실행 소유권 | 기존 owning PLAN + PLAN_41~43; 이 문서는 결정 이력만 소유 |
| 첫 구현 RED | `test/unit/domain/test_capability_catalog.py` |

## 1. G0 제품 권한 경계

다섯 충돌은 Draft 권고의 보수적 안으로 채택한다. 이 결정은 hosted credential, 법률 검토,
LAB-01 전문가 서명 또는 production rollout 완료를 뜻하지 않는다.

| 범위 | 채택 결정 | 강제 표면 |
|---|---|---|
| F07 실제 주문 | L4 자동발주 금지. 하나의 immutable 주문 payload에 대한 exact `ApprovalContract A2` 뒤에만 `execute_approved_order` 허용 | SPEC, PLAN_18, phase2 operation tests; runtime/tool 미배선 유지 (`execute_approved_order` 는 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| F10 캠페인 발송 | 캠페인별 immutable audience+payload `A1`; 무승인 dispatch 금지 | SPEC, PLAN_14, growth tests; production API는 preview-only |
| F02 직원 메시지 | internal in-app task=`R2/A0`, external staff notify=`R3/A1` | `notify_in_app`과 `notify_send_staff`를 별도 tool로 유지 |
| F04 출근 기록 없음 | `record_missing`(기록 누락·확인 필요). `confirmed_absence`는 사람 확인 이후에만 사용 | enum, classifier, notice, payroll, migration 0050 |
| F05 마진 | canonical 사용자 명칭=`직접 원재료비 기준 상품 마진`; `net_margin_*`는 저장/API 호환 alias | MON-02 domain/API/UI/golden test |

## 2. G1 disposition

| 기능 | disposition | owning contract |
|---|---|---|
| F01 | `ABSORB_EXISTING_PLAN` | PLAN_23/07/08/27/39 |
| F02 | `ABSORB_EXISTING_PLAN` | PLAN_03/37 |
| F03 | `ABSORB_EXISTING_PLAN` | PLAN_05/35 |
| F04 | `ABSORB_EXISTING_PLAN` | PLAN_35/36/23 |
| F05-A | `ABSORB_EXISTING_PLAN` | PLAN_05B/10 |
| F05-B | `NEW_WORKSTREAM` | PLAN_41 Settlement Reconciliation |
| F06 | `ABSORB_EXISTING_PLAN` | PLAN_04/39 M5 |
| F07 | `ABSORB_EXISTING_PLAN + LATER_CONNECTOR_GATED` | PLAN_18/10/16 |
| F08 review | `ABSORB_EXISTING_PLAN` | PLAN_12 |
| F08 customer case | `NEW_WORKSTREAM` | PLAN_42 Customer Case Lifecycle |
| F09 | `NEW_WORKSTREAM` | PLAN_43 Store Incident Lifecycle (`inc01`) |
| F10 | `ABSORB_EXISTING_PLAN + LATER_CONNECTOR_GATED` | PLAN_14/16/10/05B |

공통 delta는 PLAN_28/39(capability catalog), PLAN_07/27/33/34(proactive run),
PLAN_23(ManagerCase/briefing), PLAN_08/27(delegation), PLAN_27(aggregate effect)에 흡수한다.

## 3. 동결한 구현 표면

- API namespace: `/v1/manager`; 기존 `/v1/approvals`가 승인 authority를 계속 소유한다.
- migration: `0050_plan40_g0_attendance_semantics.sql` 적용 후
  `0051_manager_cases.sql`로 case/event/link 영속화를 추가했다. 이후 번호는 착수 직전 재확인한다.
- feature flags: `MANAGER_SPINE`, `F01_BRIEFING`, `F08_CUSTOMER_CASES`,
  `F09_INCIDENTS`, `F10_CAMPAIGN_OPPORTUNITIES`.
- connector flags는 read/write를 분리한다:
  `CONNECTOR_GOOGLE_REVIEW_READ`, `CONNECTOR_GOOGLE_REVIEW_REPLY_WRITE`,
  `CONNECTOR_KAKAO_CAMPAIGN_WRITE`, `CONNECTOR_SUPPLIER_ORDER_WRITE`,
  `CONNECTOR_INCIDENT_CONTACT_WRITE`.
- 외부 write flag는 credential/vendor/legal/readiness/승인/outbox/receipt 증거 전까지 off다.

## 4. 기준선과 첫 실행 순서

2026-07-14 Wave 0 직전 관련 baseline:

```text
pytest -q test/unit/phase2/test_operations.py test/unit/phase2/test_growth.py \
  test/unit/peo02 test/unit/mon test/unit/lab01/test_labor_payroll.py
91 passed
pytest -m awaiting_impl --collect-only -q
0 selected
```

실행 순서는 PLAN_40F의 `WP0 → WP1 → WP2 → WP3`를 유지한다. hosted rollout과 LAB-01 독립
서명은 기존 blocking gate로 병렬 유지하며 구현 에이전트가 임의 해제하지 않는다.

## 5. 2026-07-17 구현 증거와 현재 포인터

| WP | 로컬 구현 상태 | 대표 증거 | 다음 경계 |
|---|---|---|---|
| WP0 | GREEN | F07 exact A2, F10 exact A1, F04 absence 의미 분리, F05 직접 원재료비 기준 마진 | 외부 write flag는 계속 off |
| WP1 | GREEN | canonical catalog **12종**(`CAPABILITY_CATALOG`), unknown/non-runnable fail-closed, model purpose·artifact·sensor·readiness·risk parity | 새 capability는 catalog parity 없이 실행 불가 |
| WP2 | GREEN | server-only service principal, frozen runtime identity/policy, quota·audit·event dedupe 원자 run 생성 | 공개 trigger/actor/capability 선택 endpoint 없음 |
| WP3-A | GREEN | `ManagerCase`/`CaseEvent`/completion contract, authority matrix, execution projection, PG CAS·dedupe·FORCE RLS·append-only links | *(통과)* briefing/API·delegation freeze 연결 완료 |
| WP3-B | **GREEN (local)** | `/v1/manager` **GET 8 + POST 10**(briefing·case 조회 + acknowledge/assign/reopen/manual-result/revise-plan/resume-monitoring/stop/takeover·delegation policy 생성/활성화), F02 version-frozen operation session lifecycle, delegation versioned policy CAS·replay·precedence·RLS, frozen v3 snapshot 게이트, `e2e/tests/owner-briefing.spec.ts` 5시나리오 | *(잔여 증거 없음)* |

**현재 단일 구현 포인터는 WP4**(F02/F04/F06 제품화 lane)다. 활성 RED 0개, clean full run
2290 passed / 0 failed(2026-07-17).

> ✅ **WP3 대표 RED 공백 해소(2026-07-17)**: PLAN_40C §173·PLAN_40F §266이 지정한
> `e2e/tests/owner-briefing.spec.ts`를 작성했다(F01-P1 수용 기준 4종 + `/hq` smoke, 계획서
> `e2e/specs/owner-briefing.md`). E2E 배선 공백 2건도 함께 닫았다 — 테스트 세션 accessToken
> (`E2E_MOCK=1`+비prod에서만) + 서버측 briefing fixture 훅(`web/lib/manager-briefing-e2e.ts`,
> `isE2EMockEnabled` 게이트·vitest 센서 등록). WP3-B 표면 전환에 맞춰 owner-approval·
> phase2-surfaces·capability-flows 단언도 갱신(커버 의도는 음성 guardrail로 보존).
> 웹 E2E 전체 **17 passed**.

**정정(2026-07-17)** — 이전 판의 아래 서술은 코드와 어긋나 폐기한다:
- ~~"`/v1/manager` read-only briefing"~~ → read-only가 아니다(POST 10개, 위 표 참조).
- ~~"F02 live read model"~~ → read model을 넘어 version-frozen session lifecycle이다.
- ~~"PLAN_43 incident는 기존 blocking input 전에는 착수하지 않는다"~~ → 이미 구현·배선됐다
  (도메인·API·repository·signal worker·web 표면·테스트 GREEN, `build_incident_service`).
  남은 blocking은 **사람의 reviewed runbook·forbidden-action 안전 검토**와 외부 연락
  connector flag이지 착수 금지가 아니다.
- ~~"PLAN_42 customer case는 common spine GREEN 이후 활성화한다"~~ → 이미 활성화·구현됐다
  (`build_customer_case_service` 배선, web `reviews` 표면).

PLAN_41 settlement는 여전히 blocking input(settlement provider/source contract + golden
statement) 전에는 착수하지 않는다.
