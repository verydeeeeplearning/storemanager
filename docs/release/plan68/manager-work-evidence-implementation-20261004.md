# PLAN68 실제 업무 근거와 계획 입력 — 2026-10-04

private classification에서 선택한 질문/단발 업무를 실제 근무·마진·지원금 reader와 연결했다. 읽은 값을 비공개 versioned evidence로 저장하고 실제 자료를 다시 비교한 뒤 bounded 계획 입력을 만든다. **actual plan-run admission·초안/Decision/게시·메시지 완료·새 UI는 미연결**이다.

## 구현

- typed interpretation에 optional business_date(calendar date)를 추가했다. due_at은 업무 기한이며 조회 날짜로 복사하지 않는다. 실제 ToolStrategy 출력에서 매핑하고 지시는 상대 날짜의 Asia/Seoul 기준과 불명확한 날짜 null을 명시한다. legacy snapshot은 new null을 직렬화하지 않고 missing field를 None으로 읽어 기존 payload 의미를 보존한다.
- forward0148은0147 insert guard를 복사해 기존 private claim/run/profile/target/typed item 검사를 보존하며 optional date 검사를 추가한다. 기존0147을 고치지 않았다. 새 agent_manager_work_evidence는 current committed classification/message generation에 연결된 private immutable snapshot이다.
- ManagerWorkEvidenceSnapshot/Port와 actual PostgresManagerWorkEvidence는 interpretation의 current get/fence를 재사용한다. 명확한 단일 store·지원 workload의 question/task만 actual owner reader를 부른다. unsupported/responsibility/change/stop은 다른 owner의 몫으로 None을 반환한다. 대상/ambiguity/date 누락을 임의 매장·오늘·0·정상으로 바꾸지 않는다.
- 마진은 기존 finance.margins 계산, 근무는 버전/응답 집계, 지원금은 source health/catalog/dossier 집계다. snapshot은 실제 scope/date/complete JSON의 hash와 관측 시각·유한 expiry를 저장한다. 동일 자료는 기존 evidence를 재사용하고 변경된 자료는 다음 evidence version을 만든다.
- prepare는 source read를 긴 write TX로 감싸지 않는다. read 이후 private source/권한/run/classification을 짧은 commit TX에서 다시 fence한다. planning_input은 actual workload projection을 재조회해 비교하고 private row/source binding·expiry·latest version을 검증한다. 오래된 근거는 새 버전 준비를 요구한다.
- plan input의 as_of는 evidence.observed_at이다. message basis와 actual evidence basis에 각각 한 bounded fact를 연결한다. 전체 source refs/watermark list는 immutable snapshot/hash에 유지하며 model summary에서는 제외한다. 숫자를 자르거나 독립 근거 refs를 지어내지 않는다. 과도한 summary는 거절한다.
- actual source값→bounded LangChain ToolStrategy plan 후보까지 controlled provider로 연결했다. 계획 옵션은 실제 frozen policy의 R0 read/R2 compute와 compiled workload toolset을 모두 만족해야 한다. mgr tool의 기존 closed empty schema에 맞춰 nonempty arguments도 거절해 store/date override를 막는다.
- typed interpretation consumer에 supplied work-evidence owner를 선택적으로 주입해 저장된 item별 근거를 준비한다. parts/runtime/root DI 및 port sentinel을 추가했다. default production caller·artifact/admission은 계속 닫혀 있다. 이 저장은 source.fact_changed event·human margin observation·accepted job·Decision·effect가 아니다.

## 검증·한계

- calendar date 출력은 기존 extra-forbid에서 RED였고 typed field 추가 후 GREEN이다. frozen toolset 없음/잘못된 R4와 모델의 foreign store arguments도 DID NOT RAISE로 RED를 재현한 뒤 거절하도록 구현했다.
- 최초 source/legacy 묶음은21passed/4failed였다. 한 basis에 여러 facts를 붙여 unique-ref 계약을 위반했다. 실제 basis당 bounded aggregate 하나로 수정했다. fake evidence refs·숫자 clipping으로 우회하지 않았다.
- **최종 related PG44 passed/0skip**, session52791 terminal0. [XML](evidence/manager-work-evidence-pg-final.xml). actual finance70%→50% 자료 변경·snapshot version/hash·source revalidation, 날짜/대상/판매 누락, grant gap/not_evaluated, current revocation·read 후 revocation의 저장0·raw SQL store rebinding·기존 checkpoint/profile/producer를 검증했다.
- **기존 대화/검토 API PG13 passed/0skip**, session4642 terminal0. [XML](evidence/manager-work-evidence-api-pg.xml). private append/replay/recreation/result visibility·intent get/confirm/current owner/command fences가 유지됐다.
- **최종 단위/ports/model/privacy/DI/tick/donor/cleanarch111 passed/0skip**. [XML](evidence/manager-work-evidence-unit-final.xml). 서로 다른 범위를 합산해 전체 통과로 표현하지 않는다.
- 실제 source→framework plan 사례는 **명시적으로 controlled planning context를 쓴 L1 component**다. actual factory-produced mgr plan run/manifest/consumer/Decision readiness가 아니다. 실제 outer factory는 mgr01 not enabled를 계속 거절한다.
- 넓은 harness773passed/7failed/2skip, session23625 terminal1. [XML](evidence/manager-work-evidence-harness.xml). 기존 삭제된 고객 문서 citation5/scan1/PLAN66 reference1이다. 이 broad 진단 이후 최종 binding/as_of/empty-args 수리는 위 PG44/unit111/static에서 검증했다. 사용자 삭제를 복원하거나 테스트를 제외하지 않았다.
- source/related tests Ruff·format631·mypy680·root OpenAPI current 통과. web 파일은 바꾸지 않았다. 초기 scope protocol의 frozen/settable mypy 차이는 기존 GucTenantScope를 TenantScope로 명시 cast했고 tool tuple 타입을 지정했다. formatter 실패는 파일을 포맷한 뒤 독립 check의 terminal0을 확인했다.
- verify:full은 기존 docs/tmp lint182에서 중단했다. [로그](evidence/manager-work-evidence-full-gate.log). 후속 전체 backend/web/build/security는 실행되지 않았다. 전체 LOCAL/PILOT/EXPAND는 미통과다.
- 읽기 전용 독립 검토: 최종 architecture CLEAR/security APPROVE issues0. private cache/source binding·actual reread·true as_of·closed tool args를 재확인했다. [검토](evidence/manager-work-evidence-independent-review.md). 전체 mgr runtime/worker/publication readiness는 WATCH다.

PG는 전용 synthetic127.0.0.1:55468/storeos_plan68_intake에서 직렬 실행했다. 모든 test handle terminal. real customer/live model/외부 발신/deploy를 호출하지 않았다. [현재 source/check snapshot](evidence/manager-work-evidence-candidate.json)을 기준으로 이어간다.

## 다음

prepared planning input과 actual frozen plan run을 결속한다. item scope/feature/calendar date/source hash·draft/preview/policy를 공통 allocator/run factory에서 한 후보로 고정하고 canonical initial Decision/private publication으로 연결한다. completed interpretation의 후속 plan 소비는 현재 private claim/expired source/changed authority를 계속 검증해야 한다. question/unsupported 응답·item-level 실패/보류·message settlement·hard-exit/reclaim·actual API/default tick caller·artifact/active sensor를 함께 인수한 뒤 admission을 판단한다.

책임/wakeup/source/lifecycle/dispatch/중지/완료/보고/개선·Muse UI/3D MyPAISO·voice·전체48/SMB12/PLUS5/Seamless/LOCAL/PILOT/EXPAND 및 기존 GCP/시크릿/Kakao/LAB 보류를 유지한다. task 상태2complete/6in_progress/1verification/39pending, native goal ACTIVE다. 이 component를 K04/전체 완료로 올리지 않는다.
