# Phase 6 후속 확인과 원천 사건 준비

현재는 `codex/plan70-phase6`의 별도 worktree에서 Phase 6 백엔드를 구현하고 있습니다. 아래 준비 기록에 이어 실제 도구 adapter와 0186 migration을 작성했습니다. 단위 시험과 정적 검사는 실행했지만 PG, migration 적용, 브라우저 시험은 실행하지 않았습니다. Phase 6 완료 기록이 아닙니다. 기존 primary checkout과 공용 runtime·API·도구 등록부는 이 담당자가 수정하지 않습니다.

## 읽은 정본과 재사용 경계

- PLAN_70의 6절과 자율형 매니저 SPEC의 2절, 4절, 5절, 6절을 읽었습니다. 접수, 다음 확인 등록, 업무 완료는 다른 증거입니다. 모델의 완료 문장이나 시간 경과로 완료를 만들지 않습니다.
- `CompletionContract.unmet`과 `transition_manager_case`가 정본 완료 판정입니다. 사람이 확인해야 하는 계약에는 실제 확인 기록이 필요합니다. 새 완료 도구는 모델이 facts나 attestation을 직접 주는 인자를 받지 않습니다. 서버가 접수된 검토의 계약과 현재 근거를 읽습니다.
- `reschedule_manager_case_recheck`는 monitoring 상태를 유지하며 다음 확인과 run/evidence 연결만 갱신합니다. 새 도메인은 300초~366일 범위를 먼저 확인한 뒤 이 함수를 씁니다. 실제 등록은 같은 트랜잭션의 active commitment와 Case projection이 함께 증명합니다.
- 기존 `PostgresManagerCaseControlCoordinator`는 Case 잠금 뒤 approval, run, outbox의 현재 상태를 보고 중지·인계를 수행합니다. 새 도구가 이를 우회하는 UPDATE를 만들지 않습니다. 새 목적을 추가할 때 CHECK와 `cancel_wakeups_when_case_leaves_monitoring`의 목적 목록을 함께 바꾸고 PG로 중지 뒤 active 0건을 확인해야 합니다.
- 원천 입력은 기존 `is_supported_receipt_source`를 먼저 확인합니다. 미지원은 `unsupported_source`로 격리하며 대상 조회·run 생성에 들어가지 않습니다. 기존 source target reader의 F05 매장·영업일과 F03 정확한 회신·수신자 결속을 유지합니다. 사람이 맡았거나 중지·인계된 업무에는 새 run을 만들지 않습니다.

## 신규 파일과 다음 결선

`manager_agent_followup.py` 도메인은 매장·agent 소유·active Case admission, 다음 확인 범위, 정본 완료 판정, source 지원 검사를 둡니다. `ManagerAgentCaseToolsPort`는 다음 확인, 결과 기록, 완료, 점주 질문, 인계를 선언합니다. `ManagerAgentCaseWakeupsPort`는 due commitment와 source receipt를 공통 manager wake/run으로 연결하는 계약입니다. 접수자와 정책, 모델 도구 호출 ID, 현재 Case CAS는 서버 context와 저장소가 소유합니다.

예약 run의 키는 commitment ID와 실제 due occurrence입니다. receipt run은 receipt ID와 대상 Case ID입니다. claim generation을 키로 쓰지 않습니다. 새 입력 문맥은 accepted review, 현재 Case, 새 원천으로 조립하고, 이미 만료된 옛 대화 원문을 다시 읽는 경로로 만들지 않습니다. 새 callback은 메시지뿐 아니라 Case owner/lifecycle, active promise, input expiry와 현재 접수자·서비스 주체를 매 모델·도구 전 확인해야 합니다.

준비 당시 `case_agent_followup`은 독립 상수였습니다. Phase 6 구현에서는 coordinator가 정본 `WAKEUP_PURPOSES`에 등록했고, 이 담당자가 작성한 0186이 DB CHECK와 기존 Case·commitment trigger를 함께 확장합니다. 마감 점검과 원천 receipt producer·run binding은 깨우기 입력 담당자가 0187에서 구현합니다. 없는 출처를 지원한다고 표시하지 않습니다.

점주 질문과 지시 충돌은 approval로 위장하지 않습니다. private 질문과 판단 대기 표시, 충돌하는 업무의 실행 보류를 함께 설계해야 합니다. 이미 승인된 외부 발송의 취소 가능 여부는 기존 control coordinator의 결과를 그대로 표시합니다.

## 소유 검증

신규 도메인 모듈이 없는 상태에서 단위 시험이 수집 실패하는 RED를 확인했습니다. 정본 함수를 재사용한 GREEN은 10건 통과입니다. 소유 정적 검사와 다음 추가 검증은 아래에 기록합니다. PG나 웹 전체 게이트는 아직 실행하지 않았습니다.

기존 Case recheck 시험을 함께 실행한 결과는 14건 통과입니다. 소유 ruff와 mypy 소스 2개도 통과했습니다. 기존 공유 도메인·migration·runtime·API·등록부는 수정하지 않았습니다.

## 2026-10-09 포트 초안 보관

Phase 5 전체 검증 전에 coordinator의 지시로 구현체가 없는 포트 초안을 소스에서 분리했습니다. `src/domain/interfaces/ports/manager_agent_followup.py`의 3,377바이트를 [보관된 초안](contracts/manager_agent_followup.py)에 그대로 복사하고, 두 파일의 SHA-256이 `263d6a852031db81b556525d68c40ec6f1857d051a1d26b34c6022d0957fc516`으로 같은 것을 확인한 뒤 원래 소스 초안만 제거했습니다. 현재 소비자는 없으며 기존 Phase 6 도메인 준비와 단위 시험은 그대로 두었습니다.

항상 실행되는 adapter 센서는 구현체가 없는 두 Protocol을 올바르게 거부했습니다. 센서를 완화하거나 임시 예외를 만들지 않았습니다. Phase 5 검증이 끝나면 실제 adapter를 구현하는 작업에서 원래 포트 경로에 이 초안을 복원합니다. 깨우기 담당자와 원래 포트 경로 및 현재 권한 검사 인터페이스를 공유했습니다. 이번 이동에서 DB나 시험은 실행하지 않았습니다.

## 2026-10-09 worktree 구현

보관했던 포트 초안을 원래 소스 경로에 같은 바이트로 복원한 뒤 실제 도구와 읽기 계약을 추가했습니다. 구현 파일은 도메인·포트 `manager_agent_followup.py`, application `manager_agent_followups.py`, persistence `manager_agent_followups.py`와 `manager_agent_case_notes.py`, migration `0186_plan70_manager_agent_followups.sql`입니다. 중앙 포트 재수출과 조립, runner, HTTP·웹 결선은 coordinator 소유입니다.

다섯 도구는 실제 매장과 접수자, 현재 membership·역할, 서비스 credential·epoch, 원천 hash·입력 보존기한, 현재 Case 소유·버전, graph run lease·버전·중지를 같은 트랜잭션에서 확인합니다. Case 잠금 뒤 commitment와 run을 잠그는 기존 control 순서를 유지합니다. SQL의 immutable receipt에는 정확한 run·도구 호출 ID, Case의 전후 버전, 결과 참조와 lease 주체를 묶습니다. 감사에는 참조만 남기며 개인 본문은 마스킹한 private note에 별도 보존합니다. 멱등 비교는 원 인자의 hash로 하므로 서로 다른 개인정보가 같은 마스킹 결과가 되어도 호출 ID를 재사용할 수 없습니다.

이미 사람이 접수한 CHECK는 원 검토의 due 시각과 hash를 유지해 같은 트랜잭션의 callback으로 monitoring·commitment를 등록합니다. 재승인을 요구하지 않습니다. 이 callback을 못 거친 기존 접수는 최대 100건의 metadata 조회 후 원 접수자의 현재 권한으로 다시 검증하는 recovery가 인수합니다. 원래 due가 접수 시각보다 미래였고 현재 승인 원천이 보존돼 있으면 300초보다 짧았던 예약과 이미 지난 due도 그대로 인수합니다. 새로운 `schedule_check`만 monitoring과 300초~366일 범위를 요구합니다. 등록할 due는 승인 원천의 보존기한 안이어야 합니다.

`record_result`는 관찰을 저장하며 완료를 주장하지 않습니다. READ_ONLY Case 또는 현재 서명된 native task/check가 F03·F05·F06의 읽기 평가만 요구할 때 정본 detected→assessing→planned→executing 전이를 실제 사건으로 기록합니다. 후자의 조건은 승인 계약에 required_internal_writes·required_external_receipts·required_approvals가 모두 없을 때입니다. 이 판단은 현재 서버 snapshot에서 도출하며 모델 인자에 넣지 않습니다. 기존 Case의 PROPOSAL_ONLY 값과 서명 snapshot을 바꾸지 않고, 미래 예약·approval·outbox도 만들지 않습니다. detected에서 결과 사건까지 필요한 최대 네 버전 증가를 하나의 정확한 receipt로 증명합니다. 효과 의무가 있는 업무에는 이 허용을 적용하지 않습니다.

`complete_case`는 현재 접수 계약과 실제 workload 조회 결과를 읽고 정본 `CompletionContract`로 판정합니다. 모델 summary를 완료 사실로 쓰지 않습니다. 사람이 확인해야 하는 계약은 coordinator의 실제 0188 attestation reader를 같은 cursor에서 소비합니다. 확인은 정확한 접수 snapshot·계약 hash·현재 Case 버전과 접수자에 묶이며, 이전 버전의 확인이나 부정·만료 확인으로 완료할 수 없습니다. 접수된 완료 계약이 없는 정보성 deadline Case는 이 도구로 완료하지 않습니다.

`ask_owner`는 private 질문과 `decision/provide_facts` 대기를 만들고 정본 control의 approval·run·outbox 취소를 함께 수행합니다. `handover`도 같은 경계를 사용합니다. 이 상태는 사람이 실제 인수했다는 ACK가 아닙니다. framework 한도 인계는 model_calls·repeated_tool_calls·no_progress_turns 세 원인만 받으며, 실제 운영 Case와 현재 권한이 없으면 새 업무를 만들지 않습니다. 성공한 terminal mutation의 receipt 조회는 정확한 자기 run lease의 END 정리에만 쓰며 다음 모델·도구 권한을 되살리지 않습니다.

private note와 receipt의 보존기한은 실행 입력의 짧은 TTL과 구분합니다. 승인 업무 또는 정보성 원천의 `operational_expires_at`과 명시한 기록 보존기간 중 짧은 값을 사용합니다. 경량 `PostgresManagerAgentCaseNotes(conn_factory)`가 유일한 읽기 구현이며 쓰기 adapter도 이를 상속합니다. `read_note(note_id, access, *, store_id)`와 `pending_questions(access, *, store_id, limit=50)`는 원 접수자의 현재 역할·매장, note↔receipt↔Case의 정확한 결과 참조·버전, 양쪽 TTL을 Case 잠금 후 다시 확인합니다. pending은 현재 `needs_takeover/decision/provide_facts` 질문만 반환합니다. API DTO에는 note_id·case_id·store_id·kind·result_ref·body·created_at만 있고 actor·run·checkpoint는 없습니다.

server-only `own_run_stop`은 현재 DB의 자기 중지·run version +1 증거로만 반환합니다. runner는 이를 이용해 질문·인계가 만든 중지의 END를 cancelled로 정리할 수 있으며 producer context나 도구 이름에서 중지를 추측하지 않습니다.

due worker가 시도 한도를 소진했을 때 쓰는 `handover_due_in_transaction(cur, access, case, reason_code)`도 준비했습니다. caller는 정확한 접수 Case·active commitment·ATTENTION claim CAS와 원 접수자의 scope를 같은 cursor에서 잠근 상태로 호출합니다. 이 메서드는 `attempt_limit`만 받으며 현재 승인 원천과 Case 버전을 다시 확인한 뒤 실제 서비스 주체로 정본 취소와 needs_takeover 사건을 기록합니다. 다른 트랜잭션, 새 run 참조, 사람의 확인을 만들지 않습니다. 실제 due claim과 이 callback의 결선·PG 시험은 깨우기 입력 담당자와 coordinator가 맡습니다.

## 실제 확인과 남은 게이트

- application 새 모듈이 없을 때 collection 오류로 RED를 확인했습니다. 질문 reader의 새 계약은 실제 10 failed(0.82초)에서 10 passed(0.62초)로 바뀌었습니다. 첫 질문 fixture는 detected에서 바로 takeover로 바꿔 정본 전이 오류가 났고, fixture에 실제 assessing 전이를 넣은 뒤 제품 RED를 측정했습니다.
- 같은 마스킹 결과를 만드는 다른 개인정보 인자의 재사용은 1 failed(0.82초)에서 1 passed(0.50초)로 확인했습니다. native assessment 계약은 1 failed·3 passed(0.93초)에서 4 passed(0.64초)로 확인했습니다.
- due callback이 없을 때 1 failed(1.76초)를 확인한 뒤 정본 control과 같은 cursor의 전이를 구현해 1 passed(0.63초)를 확인했습니다. 중간 fixture는 기존 `run:1`을 빈 참조로 가정해 실패했으며, 참조가 없는 실제 조건으로 fixture를 고쳤습니다.
- 소유 domain·application·adapter·note reader 단위 시험 최종 묶음은 **50 passed(1.30초)**입니다. 소유 10파일의 ruff·format 확인과 소스 5파일의 mypy도 통과했습니다.
- 항상 실행되는 adapter 센서의 첫 단일 실행은 ManagerActivityReadPort만 인식하지 못해 1 failed(5.96초)였습니다. 활동 담당자가 실제 adapter의 중앙 포트 반환 구조 적합성을 mypy로 증명한 뒤 같은 센서는 **1 passed(5.22초)**입니다. 예외를 추가하지 않았습니다.
- `test/integration/test_manager_agent_followups_pg.py`의 **14건을 collect-only로 확인(0.77초)**했습니다. 실제 CHECK의 짧은 due·중복·다음 확인·결과·완료·질문, lease·접수자·서비스·입력 TTL 상실, public run_refs 없는 실제 중지·인계를 작성했습니다. 실제 TASK는 finance API의 원가·판매→정확한 원천 receipt→서비스 run→네 단계 결과 기록→완료를 검사합니다. 사람이 필요한 계약에는 실제 0188 human confirmation의 성공과 확인 없는 실패를 모두 작성했습니다. terminal receipt는 질문의 현재 자기 중지 True와 완료의 False도 확인하도록 작성했습니다.

PG 14건은 실행한 통과 숫자가 아닙니다. coordinator가 별도 PostgreSQL 환경에서 순차 실행해야 합니다. 같은 실행에서 0186·0187·0188 전체 migration, 현재 권한과 각 trigger, 실제 source·lease·Case 결속을 확인해야 합니다. runner·도구 정책·질문 API와 브라우저까지 이어지는 결선 및 최종 Phase 6 게이트도 남아 있습니다. primary checkout의 Phase 5 PG 작업을 방해하지 않도록 이 담당자는 DB·브라우저·commit을 실행하지 않았습니다.

## 2026-10-09 조립 검토 finding 4와 hard-exit 복구

0186의 pending CHECK 조회가 접수자의 여러 역할 중 우선순위가 높은 역할을 고르고, owner·hq_admin의 membership이 다른 매장에 묶여 있으면 누락하는 틈을 고쳤습니다. 이제 immutable 원 producer의 acting_for_role을 읽고 그 역할의 현재 active membership만 인정합니다. owner·hq_admin은 정본 테넌트 전체 범위를 유지하고 store_manager는 실제 해당 매장에만 한정합니다. snapshot·link·명령·producer·Case도 같은 원 결속으로 조회합니다. activation callback도 원 역할을 다시 확인하며, recovery의 현재 access가 조회된 역할·접수자·매장·테넌트와 다르면 등록하지 않습니다. 더 강한 역할로 다시 시도하지 않습니다.

이 수리는 실제 단위 RED 4 failed·2 passed(0.94초)에서 GREEN 6 passed(1.15초)로 확인했습니다. 실제 owner/HQ의 다른 매장 membership, store_manager 범위 제한, 여러 현재 역할, 원 역할 철회 뒤 owner fallback 거절의 PG 5건을 `test_manager_agent_check_recovery_pg.py`에 작성했습니다. collect-only 5건(0.63초)만 확인했으며 PG는 실행하지 않았습니다. 첫 수집의 잘못된 processing 모듈 import도 정본 경로로 고쳤습니다.

`recover_terminal_receipt(current_claim_context)`는 업무 완료가 commit된 직후 프로세스가 종료된 경우의 종료 정리에만 씁니다. 현재 새 lease·run version·상태·expiry·no-stop과 동일 frozen identity를 확인하고, 현재 원천·접수자·서비스 주체·보존기한 및 정확한 자기 Case receipt chain을 기존 finalize-only guard로 확인합니다. producer version이 현재 claim보다 작아야 하며 저장된 after_version·lifecycle과 현재 Case가 정확히 같아야 합니다. action의 정본 종료 상태도 대조합니다. 기존 `terminal_receipt(producer_context)`의 원 pin과 자기 stop+1 경계는 그대로이며 옛 lease가 새 claim을 빌릴 수 없습니다.

반환 DTO의 arguments_sha256·result_lifecycle은 실제 receipt의 args_sha256·result_case에서 읽는 서버 전용 값입니다. 모델·도구 실행이나 Case 재기록을 허용하지 않습니다. 깨우기 입력 담당자는 saved checkpoint의 정확한 단일 도구 호출 ID·이름·닫힌 인자 hash와 대조한 뒤 설치본 LangGraph의 tools-node 상태 갱신으로 이미 저장된 결과만 복원하는 runner를 구현했습니다. 현재 자기 중지를 만드는 ask_owner/handover는 새 no-stop claim 복구가 아닌 기존 outer cancellation 경로를 유지합니다. 그 담당자가 실제 hard-exit 경계의 PG 2건을 별도로 작성했으며 이 담당자는 중복 작성하거나 실행하지 않았습니다.

recovery action/lifecycle 불일치는 실제 RED 1 failed(0.78초)에서 GREEN 12 passed(0.54초)로 확인했습니다. 첫 단위 fixture의 principal 대역 누락은 제품 실패로 합산하지 않았습니다. 소유 최종 단위 묶음은 **68 passed(0.74초)**이고 mypy 소스 5개가 통과했습니다. 소유 13파일의 ruff·format도 통과했습니다. 원 역할 PG 5건과 기존 followup PG 14건의 최종 합동 수집은 **19 collected(0.91초)**입니다. own_run_stop과 새 recovery의 PG 경로는 구현·작성 상태이며 실제 DB 실행 통과를 주장하지 않습니다.

Phase 7의 읽기 검토는 [별도 메모](../phase7-runs/p7-readonly-mapping-20261009.md)에 보관했습니다. 그 검토에서 Phase 7 소스·DB·브라우저를 바꾸거나 시험을 실행하지 않았습니다.

## 2026-10-09 첫 실제 PG cohort와 CHECK 조회 수리

조정 담당자의 첫 실제 Phase 6 PG cohort는 **21 failed·27 passed·41 errors(225.35초)**로 끝났습니다. 원 로그는 primary의 `tmp/plan70-p6-pg-cohort-20261009.log`입니다. 이 숫자는 수리 뒤 통과 숫자로 바꾸지 않습니다.

CHECK fixture의 공통 오류는 `activate_accepted_check_in_transaction`의 signed private command 조회가 0행을 반환한 것입니다. 실제 snapshot/link/command/producer writer와 JSON·컬럼 조인은 일치했습니다. 원인은 조회 전에 tenant/actor/role JWT만 적용하고, 정본 metadata 권한 결속을 하지 않은 데 있습니다. 0140의 accepted snapshot SELECT RLS는 `app.manager_repository_scope_allowed`를 호출하며, 0139의 해당 함수는 현재 active membership에 결속된 `app.manager_principal_kind='human'`과 `app.manager_membership_ref`가 없으면 false를 반환합니다. CHECK 복구의 새 transaction과 직접 activation fixture에는 그 결속이 없었습니다.

같은 cursor에서 원 접수자의 현재 exact-role membership을 `FOR SHARE`로 고르고, 기존 `PostgresManagerRepositoryAccess.bind_in_transaction`으로 먼저 결속하도록 고쳤습니다. 그 뒤 기존 private signed snapshot 조회와 현재 매장·Case·TTL·원 producer 역할 검사를 그대로 수행합니다. owner/HQ의 tenant-wide 규칙은 유지하고 store manager는 현재 허용된 매장 membership만 고릅니다. 역할 철회나 다른 매장에서는 private 조회와 Case 쓰기 전에 거부합니다. 서명한 짧은 due와 accepted_at도 바꾸지 않습니다.

이 lane은 `manager_agent_followups.py`의 권한 결속, 새 전용 단위 시험, 기존 CHECK 복구 PG의 fresh transaction 회귀만 수정했습니다. 조정 담당자가 수정 중인 followup PG의 `RunContextResolver` 호출 줄은 건드리지 않았습니다. 적용된 0186·0187·0188은 수정하지 않았으며 새 SQL도 필요하지 않습니다.

- 실제 RED: 새 권한 결속 시험 **6 failed·1 passed(1.18초)**입니다.
- 국소 GREEN: 새 결속·기존 복구·followup adapter 시험 **32 passed(0.76초)**입니다.
- domain까지 포함한 최종 관련 4파일: **49 passed(0.72초)**, exit 0입니다.
- mypy: 소유 adapter **1파일** 통과입니다. Ruff/format: 소유 변경 **3파일** 통과입니다.
- PG: owner/HQ/store manager가 actor JWT만 가진 새 transaction에서 RLS가 처음에는 닫혀 있고, activation이 정본 membership을 결속한 뒤에만 서명 CHECK를 읽고 등록하는 3건을 추가했습니다. 기존 복구 5건을 합쳐 **8 tests collected(0.62초)**만 확인했습니다. 실제 재실행은 조정 담당자가 단독으로 수행합니다.

이 수리 뒤 소유 source/test/docs를 다시 동결합니다. 담당자는 PG·DDL·브라우저·커밋을 실행하지 않았습니다.

## 2026-10-09 실제 deferred commit 진단과 0189 수리

통합 담당자에게 실행권이 넘어간 뒤 followup/recovery focus PG는 **5 failed·11 passed(112.88초)**로 끝났습니다. 로그는 primary의 `tmp/plan70-p6-followup-recovery-focus-20261009.log`입니다. 완료와 점주 질문은 `app.require_manager_agent_case_tool_commit`의 CheckViolation로 rollback됐고, service 철회 시험은 fixture가 정본 revocation epoch를 올리지 않아 실패했습니다.

통합 담당자는 실패 transaction의 `_audit` 지점에서 본문을 출력하지 않는 진단 PG를 단독 실행했습니다. **2 passed(11.45초)**이며 두 실제 mutation은 진단에서 rollback했습니다. complete_case와 ask_owner 모두 Case version과 event는 같았지만 JSON containment가 false였습니다. 다른 필드 이름은 정확히 `opened_at` 하나였고, graph lease/input/receipt/producer 조건은 모두 true였습니다. ask_owner의 실제 note도 존재했습니다. 이 결과는 제품이 완료됐다는 의미가 아니라 실패 조건을 좁힌 진단 증거입니다.

적용된 0186·0187·0188은 바꾸지 않았습니다. 새 forward migration `0189_plan70_agent_case_receipt_timestamps.sql`은 atomic commit 함수만 OR REPLACE합니다. 기존 Case/event/lease/input/producer/self-stop/note/약속 조건은 유지합니다. Case의 top-level timestamp 5개를 나머지 JSON 비교에서만 분리하고, 각 값은 timestamptz로 정확한 순간과 NULL을 대조합니다. timestamp 키의 누락, 필수 opened_at/updated_at의 null, 숫자·다른 JSON 타입, 명시한 시간대가 없는 문자열은 fail-closed로 거부합니다. receipt의 저장 bytes/hash와 기존 Case·검토 hash는 바꾸지 않습니다.

service 철회 fixture에는 정본 0069 transition 계약대로 `revocation_epoch=revocation_epoch+1`을 추가했습니다. 권한 가드나 실제 service 전이 함수를 바꾸지 않았습니다.

- 기존 domain·followup·CHECK 결속/복구·terminal 복구 국소 unit: **61 passed(0.84초)**, exit 0입니다.
- 실제 SQL 변경의 RED 증거는 위 focus PG와 precommit 진단입니다. 담당자가 SQL을 적용하거나 실행해 GREEN으로 주장하지 않습니다.
- 소유 adapter mypy 1파일과 변경 PG 시험의 Ruff/format 2파일은 통과했습니다.
- 신규 `test_manager_agent_case_tool_commit_pg.py`는 같은 opened_at 순간의 다른 UTC offset으로 완료·질문이 commit되는 2건과, 키 누락·null·숫자·naive 시간·다른 순간·resolved_at null·다른 Case JSON이 모두 rollback되는 8건을 작성했습니다. **10 tests collected(0.56초)**만 확인했습니다.

0189는 아직 이 담당자가 적용하지 않았습니다. 통합 담당자가 migration을 적용하고 새 10건 및 기존 followup/recovery를 실제로 실행해야 합니다. 소유 source/test/docs/0189는 이 기록 뒤 동결하며 PG·DB·브라우저·커밋은 계속 통합 담당자 단독입니다.

## 2026-10-09 0189 실제 적용 뒤 질문 목록 수리

통합 담당자가 0189를 적용한 focus PG90789는 **3 failed·23 passed(164.22초)**로 끝났습니다. 새 atomic commit PG 10건과 기존 완료·질문 저장은 통과했습니다. 0189도 이제 적용된 이력이므로 수정하지 않습니다. 남은 질문 시험은 실제 read_note와 자기 stop receipt 검사가 통과한 뒤 pending_questions가 빈 tuple을 반환하여 실패했습니다. recovery 모델 호출 기록 2건은 통합 담당자가 별도로 수리합니다.

질문 목록의 확정 원인은 다음 행동 코드였습니다. 정본 `NextActionKind.PROVIDE_FACTS.value`는 `PROVIDE_FACTS`이고 실제 `_action_json` writer도 그 값을 저장합니다. 그러나 pending candidate와 활동의 optional owner_question SQL은 소문자 `provide_facts`를 비교하고 있었습니다. 두 실제 adapter가 enum.value를 SQL parameter로 받도록 최소 수리했습니다. 역할·매장·현재 Case head/주의 상태·receipt·참조·양쪽 TTL 조건은 그대로입니다.

추가 metadata binding 가설도 실제 소스로 대조했습니다. 이 worktree의 `manager_cases` 정책은 0051의 tenant_isolation이며 Case lock은 SELECT FOR UPDATE만 수행합니다. note와 receipt는 현재 역할·매장 membership을 `manager_conversation_member`로 검사합니다. 이 query는 private accepted snapshot을 소비하지 않습니다. 따라서 별도 metadata binder는 증거가 없어 넣지 않기로 조정 담당자와 합의했습니다. 새 DDL/0190은 필요하지 않습니다.

- note candidate 단위는 실제 writer의 저장 JSON을 대조하도록 강화했습니다. **RED 1 failed·16 passed(0.77초) → GREEN 17 passed(0.46초)**입니다. 현재 head/역할/store/ref 변경과 Case lock 대기 중 두 TTL 만료 부정 대조도 포함합니다.
- activity candidate도 같은 실제 writer JSON을 소비하도록 검증했습니다. **RED 1 failed·5 passed(0.80초) → 함께 GREEN 23 passed(0.48초)**입니다.
- 최종 관련 note/activity adapter·application/API 국소 4파일: **39 passed·1 warning(0.65초)**, exit 0입니다. warning은 기존 test client 안내입니다.
- mypy 소스 2파일, Ruff/format 변경 5파일이 통과했습니다.
- 신규 `test_manager_agent_pending_questions_pg.py` **6 tests collected(0.55초)**만 확인했습니다. 원 owner/HQ/store manager의 fresh actor-only transaction에서 실제 writer 값, read_note와 pending 같은 note, 다른 원 행위자 거부, 현재 head 변경·역할 철회·자연 만료를 검증하도록 작성했습니다. 실제 실행은 아직 하지 않았습니다.

통합 담당자가 새 질문 PG와 기존 `test_manager_activity_pg.py`, followup/recovery를 순차 실행합니다. source/tests/docs를 이 기록 뒤 다시 동결하며 적용 0186~0189·PG·DB·브라우저·커밋을 이 담당자가 바꾸거나 실행하지 않습니다.
