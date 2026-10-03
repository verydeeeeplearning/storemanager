# PLAN68 bounded 의도·초기 계획 모델 경계 — 2026-10-04

전체 48개 기반 작업과 SMB/PLUS·Seamless 목표를 유지한다. 이번 증분은 실제 LangChain/ModelGateway를 통한 **구조화 의도·다음 행동 후보 생성**이다. mgr01 catalog/실 reader/worker/정본 게시 연결과 새 화면은 아직 미완이며 intake는 계속 비활성 상태다.

## 구현

- `ManagerIntelligencePort` 및 stdlib domain input/output DTO를 추가했다. 입력은 source conversation/message/owner/generation, scope, immutable target token mapping·basis·normalized fact·pure tool options·expected result·시간/보존/PII labels를 전체 digest로 묶는다. 모델 payload에는 owner/conversation/private content ref를 넣지 않는다. 원문 text는 개인 대화 데이터이며 일반 공개 입력으로 취급하지 않는다.
- 실제 `create_agent`와 명시적 `ToolStrategy(handle_errors=False)`로 질문/업무/책임/변경/중지 및 최대20 item을 분류하고, read/compute/missing input/wait/recheck/escalation/completion **후보**를 만든다. Framework의 structured_response만 소비하며 모델 텍스트를 JSON으로 긁거나 자체 실행 루프를 만들지 않는다. [공식 structured output](https://docs.langchain.com/oss/python/langchain/structured-output), [공식 agent](https://docs.langchain.com/oss/python/langchain/agents)을 확인했다.
- supplied frozen RunContext의 mgr01/on-behalf human role·actor/caller·tenant/store·message/generation/stage/input digest·lease/version을 대조한다. 매 model turn 입력/expiry/basis를 재검증하고 최대4 model calls 및 기존 token/cost/step 상한을 적용한다. current membership/source readers와 actual run context는 후속 생산 조립에서 공급해야 하며 임의 caller가 만든 DTO 자체가 인가 증거는 아니다.
- 모델의 대상은 server token mapping으로 해석한다. 만든 대상/근거/result refs, read/compute 종류에 맞지 않는 tool, non-tool payload, 비유한/과대 arguments, 모호한 기한과 잘못된 wait/recheck shape를 거절한다. 실제 tool registry/schema 검증·domain preparation/집행은 정본 writer/기존 gateway의 별도 책임이다. 후보가 실제 도구 실행이나 접수·완료 증거는 아니다.
- `manager_intake` 목적과 별도 `manager-dc-v1`/`DCM-009` confidential 정책을 추가했다. contract/metrics_only/redacted projection만 허용하고 raw transfer는 false다. 다른 목적·trace·근거, 선언된 credentials/tax/staff-photo/national-id는 provider0으로 거절한다. old dc1/static-dc는 새 row를 자동 획득하지 않는다. 실제 개인 이름/미분류 원문의 준비·pseudonymization과 파기는 K15 통합 인수로 남는다.
- private graph는 SDK tracing을 끄고 상속된 runnable callbacks/tags/metadata를 별도 Context로 끊는다. trace는 기존 ModelGateway 경계만 소유한다. `callbacks=[]`만으로는 부족함을 실제 inherited-handler 반례로 확인했다.
- 공통 model seam의 요청에 resolver가 공급한 lease_owner/run_version을 실어 PostgreSQL budget ledger의 current claim 검사에 전달했다. 실제 ledger에서 정상 claim은 provider1, stale version은 추가 provider0이다. 기존 defaults 및 다른 DCM row의 의미는 유지한다.
- opt-in composition builder를 공개했지만 actual context/privacy profile은 runtime caller가 공급해야 한다. mon03/default privacy를 빌리지 않으며 builder가 source/run/worker/readiness를 만들지 않는다. mgr01 catalog admission이 아직 없으므로 실제 임의 manager run을 생성하도록 열지 않았다.

## 실제 반례·검증

[source snapshot](evidence/manager-intelligence-candidate.json)과 [독립 리뷰](evidence/manager-intelligence-independent-review.md)를 따른다. 테스트 묶음은 겹치므로 숫자를 합산하지 않는다.

- 최종 boundary session9085: **180 passed/0skip**, [XML](evidence/manager-intelligence-boundary-final.xml). 새 functional24·private security11, 기존 model/contract/DI와 architecture/framework/trace/security-scope 검사를 포함한다.
- 기존 Agent·budget·usage·assistant classifier session42251: **853 passed/0skip**, [XML](evidence/manager-intelligence-agent-regression.xml). 마지막 restricted-category/scope delta는 최종180에서 별도 검증했다.
- 실 PG budget session93679: **19 passed/0skip**, [XML](evidence/manager-intelligence-budget-pg.xml). 실제 mgr01 실행 증거가 아니라 공통 model request→ledger claim 접합의 증거다.
- Ruff1687파일·mypy613파일·OpenAPI drift 검사 통과. 웹 계약은 바뀌지 않아 이전 UI E2E를 새 화면 인수로 재사용하지 않는다.
- 전체 harness: **684passed/8failed/2skip**. 한 실패는 오래된 security 하한 drift로, 실제171files/682ASTfunctions를 측정해 하한을 올리고 최종180에서 재검증했다. 7개는 기존에 삭제한 고객 문서 citation/index 실패이며 삭제를 복원하거나 검사를 제외하지 않았다. AST 함수 수와 parametrized pytest case 수는 다르다. [측정](evidence/manager-security-scope-refreeze.json).
- 전체 verify는 기존 문서/tmp 생성기 lint182건에서 중단했다. [로그](evidence/manager-intelligence-full-gate.log). 전체 backend/build/security와 출시 gate는 미통과다.
- 설치본 LC1.3.15/core1.5.4/LangGraph1.2.11의 API를 확인했고 외부 모델/실 고객/배포 호출은 하지 않았다. 제어된 provider의 L1 회귀는 실제 모델 L2 판단 품질을 증명하지 않는다.

두 review lane의 마지막 scoped 결과는 CLEAR/APPROVE이고 전체 mgr01 생산 readiness는 WATCH다. 모든 시험 handle은 terminal이며 후속 PG는 전용 synthetic55468 DB에서만 직렬 실행한다.

## 다음 구현

K01 routing contract를 실제 mgr01 catalog/runtime artifact/profile·read tool schemas/registry/policy·actual workload source sensors·graph selector에 연결한다. 그 profile로 실제 source message/generation/input hash에서 run을 얼리고, 해석 후보→immutable draft/preview→초기 계획 run→기존 canonical Decision/publication writer를 연결한다. 실제 message lease consumer/재시작·hard-exit 복구와 production composition caller까지 인수한 뒤 intake를 판정한다.

K05/K06 책임/wakeup, K07 원천 producer, lifecycle/dispatch/완료/보고/개선·Muse UI/3D MyPAISO/voice 및 LOCAL/PILOT/EXPAND는 계속 남아 있다. 모든 외부 GCP·Kakao·LAB·시크릿 보류와 사용자 변경/문서 삭제를 보존한다. 개별 component와 local test를 K04/PLAN68 전체 완료로 올리지 않는다.
