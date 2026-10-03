# PLAN68 판단 실행·업무 담당 분리 및 실제 지시 — 2026-10-04

actual mgr01 producer를 잇는 과정에서 발견한 **기존 판단 기록과 사업 업무의 capability 동일성 충돌**을 수정했다. 매니저가 mon02 계산을 조사해도 그 판단의 producer는 mgr01이어야 한다. 이번 증분은 이 기록 계약과 실제 model instruction/tool 경계이며 run admission·producer/consumer/전체 출시 완료는 아니다.

## 변경

- ManagerNextAction의 capability_ref를 실제 runtime으로 유지하고 mgr01만 explicit business_capability_ref(peo01/mon02/mon03)를 갖게 했다. private Intent와 Case의 업무 담당은 business owner를 비교하며 실제 graph_runs.capability·producer version·artifact/model/policy 검증은 runtime을 따른다. mon02를 agent graph로 바꾸거나 peo01 확정 권한을 매니저에게 주지 않는다.
- legacy non-manager payload는 새 null 필드를 넣지 않는다. codec·digest와 publication binding에서도 생략해 기존 immutable payload/요청 hash가 의미 없는 null 때문에 바뀌지 않게 했다. 기존 field/data를 재작성하지 않는다.
- mgr producer는 frozen plan feature·instruction ref·manager-dc-v1과 업무 담당이 일치해야 한다. Case feature route·primary capability도 비교한다. canonical business owner가 없는 mgr 책임 결정은 K05 owner 연결 전까지 닫혀 있다.
- forward migration0146이 DB에서도 producer/runtime cap·mgr/non-manager shape·subject/business owner·feature/instruction/private profile을 강제한다. 0144의 private revision/policy/basis/preview/actor/audit 검사를 보존하고 business owner 비교만 분리했다. 기존 migrations를 수정하지 않았다.
- 네 compiled instruction `manager.intake.v1`/`manager.staffing.v1`/`manager.margin.v1`/`manager.grants.v1`을 actual LangChain create_agent prompt에 연결했다. frozen instruction ref가 맞아야 호출한다. 근무 확정/직원 연락, 마진의 영업이익 오인, 공고 수집 공백/적격/신청 혼동을 각 지시에서 구분한다.
- plan tool options와 actual kernel advertisement는 명시한 업무의 도구로 좁힌다. F05는 evidence/compute 둘이고 다른 업무/일반 MCP·effect 도구는 포함하지 않는다. 업무가 명시되지 않으면 mgr kernel 도구0이다. 모호한 대상과 label은 지시가 아닌 데이터다.

## 검증과 제한

- 새 business-owner 계약 test는 constructor의 미지원 인자로 RED였고 구현 후 GREEN이다. wrong business owner, non-manager raw business metadata, wrong workload instruction은 DB에서 거절한다.
- 초기0146 SQL의 CASE expression 구문 오류는 별도 required_business 변수로 수정했다. 시험 fixture가 frozen graph identity/policy를 UPDATE하려던 경우도 기존 immutable trigger가 거절했다. guard를 끄지 않고 새 synthetic producer row를 INSERT하는 fixture로 고쳤다.
- 실제 synthetic PG의 새 구조·기존 Decision/private publication/acceptance/message source: **79 passed, 0 failed, 0 skipped**, session79542 terminal0. [XML](evidence/manager-business-instructions-pg-final.xml). 앞선 legacy65와 profile5는 중간 증거이며 최종79와 합산하지 않는다.
- source/model/domain/ports/DI/tool 관련 단위 묶음: **148 passed, 0 failed, 0 skipped**. [XML](evidence/manager-business-capability-unit.xml). 범위가 겹치는 다른 검사를 더해 총계를 만들지 않는다.
- 넓은 harness/관련 묶음은 **832 passed, 8 failed, 2 skipped**, session83685 terminal1이었다. 기존 deleted-doc 실패7개에 더해 persistence→agents instruction import를 donor-only-door 센서가 잡았다. registry를 runtime 소유로 옮기고 두 소비자의 import를 바꿨다. guard를 완화하지 않았다. [XML](evidence/manager-business-instructions-harness.xml).
- 이동 후 donor/clean-arch와 위 관련 경계 전체는 **161 passed, 0 failed, 0 skipped**, terminal0이다. [XML](evidence/manager-business-instructions-boundary-final.xml). scoped 리뷰도 이동 후 CLEAR/APPROVE를 재확인했다. PG79는 이동 전 동일 동작의 증거이며 이동 자체는 최종161·static에서 확인했다.
- 새 SQL positive는 하위 DB 구조 시험이며 synthetic completed producer row를 쓴다. 실제 mgr01 artifact나 실행 근거를 증명하지 않는다. public repository는 여전히 staged mgr01을 not enabled로 거절하는 별도 test를 유지한다.
- source Ruff/format624/mypy672 통과, OpenAPI TypeScript current이며 web 파일은 바꾸지 않았다. 초기 mypy tuple shape 오류는 tuple[str, ...]로 수정했다.
- 독립 architecture CLEAR / security APPROVE, scoped issues0. [검토](evidence/manager-business-instructions-independent-review.md). 전체 runtime artifact/profile/run producer/consumer/publication readiness는 WATCH다.
- 전체 verify:full은 기존 문서/tmp 생성기의 lint182건에서 중단했다. 후속 full backend/web/build/security는 실행되지 않았다. [로그](evidence/manager-business-instructions-full-gate.log). 별도 harness 결과·최종 source hash는 [snapshot](evidence/manager-business-instructions-candidate.json)을 따른다.

실 고객·live model·외부 발신·배포를 호출하지 않았다. 모든 PG는 전용 synthetic127.0.0.1:55468에서 직렬로 실행한다. 종료한 고객 문서 삭제와 사용자 변경을 보존한다.

모든 시험 handle은 종료했다. 후속 작업은 이 checkpoint와 snapshot부터 이어가며 이전 시험을 running으로 오인하거나 다시 시작하지 않는다.

## 다음

현재 input digest·business/runtime 분리·compiled instruction을 실제 mgr01 runtime artifact/profile·run producer·active sensor/graph selector와 연결한다. actual normalized workload planning basis, candidate→private draft/preview/Decision/publication, recoverable message lease consumer·hard-exit/restart·production caller를 인수한 뒤 admission을 판단한다. 일반 질문/미지원 요청을 임의 업무로 변환하지 않으며 지속 책임·변경·중지도 해당 owner 연결을 따른다.

전체48 기반 작업과 SMB12/PLUS5/Seamless·Muse UI/3D MyPAISO·voice·LOCAL/PILOT/EXPAND 목표를 유지한다. native goal ACTIVE와 GCP·시크릿·Kakao·LAB 보류도 유지한다. 이 계약 증분을 K04나 전체 계획 완료로 올리지 않는다.
