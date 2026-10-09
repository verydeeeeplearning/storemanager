# Phase 6 후속 확인과 원천 사건 준비

현재는 Phase 5 검증 중의 독립 준비입니다. Phase 5나 Phase 6 완료 기록이 아닙니다. migration, 운영 adapter, 공용 runtime·API·도구 등록부는 아직 바꾸지 않습니다. Phase 5 접수 수리는 0184·0185를 사용했고, coordinator가 Phase 6 후속 확인 migration으로 0186을 예약했습니다. 아직 작성하지 않았습니다.

## 읽은 정본과 재사용 경계

- PLAN_70의 6절과 자율형 매니저 SPEC의 2절, 4절, 5절, 6절을 읽었습니다. 접수, 다음 확인 등록, 업무 완료는 다른 증거입니다. 모델의 완료 문장이나 시간 경과로 완료를 만들지 않습니다.
- `CompletionContract.unmet`과 `transition_manager_case`가 정본 완료 판정입니다. 사람이 확인해야 하는 계약에는 실제 확인 기록이 필요합니다. 새 완료 도구는 모델이 facts나 attestation을 직접 주는 인자를 받지 않습니다. 서버가 접수된 검토의 계약과 현재 근거를 읽습니다.
- `reschedule_manager_case_recheck`는 monitoring 상태를 유지하며 다음 확인과 run/evidence 연결만 갱신합니다. 새 도메인은 300초~366일 범위를 먼저 확인한 뒤 이 함수를 씁니다. 실제 등록은 같은 트랜잭션의 active commitment와 Case projection이 함께 증명합니다.
- 기존 `PostgresManagerCaseControlCoordinator`는 Case 잠금 뒤 approval, run, outbox의 현재 상태를 보고 중지·인계를 수행합니다. 새 도구가 이를 우회하는 UPDATE를 만들지 않습니다. 새 목적을 추가할 때 CHECK와 `cancel_wakeups_when_case_leaves_monitoring`의 목적 목록을 함께 바꾸고 PG로 중지 뒤 active 0건을 확인해야 합니다.
- 원천 입력은 기존 `is_supported_receipt_source`를 먼저 확인합니다. 미지원은 `unsupported_source`로 격리하며 대상 조회·run 생성에 들어가지 않습니다. 기존 source target reader의 F05 매장·영업일과 F03 정확한 회신·수신자 결속을 유지합니다. 사람이 맡았거나 중지·인계된 업무에는 새 run을 만들지 않습니다.

## 신규 파일과 다음 결선

`manager_agent_followup.py` 도메인은 매장·agent 소유·active Case admission, 다음 확인 범위, 정본 완료 판정, source 지원 검사를 둡니다. `ManagerAgentCaseToolsPort`는 다음 확인, 결과 기록, 완료, 점주 질문, 인계를 선언합니다. `ManagerAgentCaseWakeupsPort`는 due commitment와 source receipt를 공통 manager wake/run으로 연결하는 계약입니다. 접수자와 정책, 모델 도구 호출 ID, 현재 Case CAS는 서버 context와 저장소가 소유합니다.

예약 run의 키는 commitment ID와 실제 due occurrence입니다. receipt run은 receipt ID와 대상 Case ID입니다. claim generation을 키로 쓰지 않습니다. 새 입력 문맥은 accepted review, 현재 Case, 새 원천으로 조립하고, 이미 만료된 옛 대화 원문을 다시 읽는 경로로 만들지 않습니다. 새 callback은 메시지뿐 아니라 Case owner/lifecycle, active promise, input expiry와 현재 접수자·서비스 주체를 매 모델·도구 전 확인해야 합니다.

`case_agent_followup`은 준비 파일의 상수이며 아직 기존 닫힌 `WAKEUP_PURPOSES`나 DB CHECK에 등록하지 않았습니다. 등록과 기존 공용 Case trigger의 새 stage 허용은 Phase 6 migration 작업 때 함께 합니다. 마감 점검의 새 receipt source와 직원 연락 결과 source도 실제 producer를 만든 뒤 같은 단일 지원 목록에 등록해야 합니다. 없는 출처를 지원한다고 표시하지 않습니다.

점주 질문과 지시 충돌은 approval로 위장하지 않습니다. private 질문과 판단 대기 표시, 충돌하는 업무의 실행 보류를 함께 설계해야 합니다. 이미 승인된 외부 발송의 취소 가능 여부는 기존 control coordinator의 결과를 그대로 표시합니다.

## 소유 검증

신규 도메인 모듈이 없는 상태에서 단위 시험이 수집 실패하는 RED를 확인했습니다. 정본 함수를 재사용한 GREEN은 10건 통과입니다. 소유 정적 검사와 다음 추가 검증은 아래에 기록합니다. PG나 웹 전체 게이트는 아직 실행하지 않았습니다.

기존 Case recheck 시험을 함께 실행한 결과는 14건 통과입니다. 소유 ruff와 mypy 소스 2개도 통과했습니다. 기존 공유 도메인·migration·runtime·API·등록부는 수정하지 않았습니다.

## 2026-10-09 포트 초안 보관

Phase 5 전체 검증 전에 coordinator의 지시로 구현체가 없는 포트 초안을 소스에서 분리했습니다. `src/domain/interfaces/ports/manager_agent_followup.py`의 3,377바이트를 [보관된 초안](contracts/manager_agent_followup.py)에 그대로 복사하고, 두 파일의 SHA-256이 `263d6a852031db81b556525d68c40ec6f1857d051a1d26b34c6022d0957fc516`으로 같은 것을 확인한 뒤 원래 소스 초안만 제거했습니다. 현재 소비자는 없으며 기존 Phase 6 도메인 준비와 단위 시험은 그대로 두었습니다.

항상 실행되는 adapter 센서는 구현체가 없는 두 Protocol을 올바르게 거부했습니다. 센서를 완화하거나 임시 예외를 만들지 않았습니다. Phase 5 검증이 끝나면 실제 adapter를 구현하는 작업에서 원래 포트 경로에 이 초안을 복원합니다. 깨우기 담당자와 원래 포트 경로 및 현재 권한 검사 인터페이스를 공유했습니다. 이번 이동에서 DB나 시험은 실행하지 않았습니다.
