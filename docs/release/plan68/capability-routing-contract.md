# PLAN68 세 업무의 현재 실행 결속

2026-10-04 구현 상태다. 실제 조회 도구와 bounded 의도·계획 후보 모델은 존재한다. `mgr01`은 catalog에 등록됐으나 outer run admission은 닫혀 있다. 이 표는 출시 준비나 실제 자동 처리 증거가 아니다.

| 업무 | 실제 조회 경로 | 정확 도구·범주·위험 | 사업 capability와 효과 소유자 | 현재 실행 결속 |
|---|---|---|---|---|
| F03 근무 공백 | 현재 권한·entitlement 확인 후 schedule cycle/current draft/latest response 집계 | `manager_schedule_context` / read / R0 | `peo01`이 preparation·확정·직원 발신 소유 | `mgr01` staged, 직원 ID·개인 응답 사유·확정 도구 미포함 |
| F05 마진 조사 | 기존 `PostgresFinanceService.margins`의 계산·자료 completeness·source freshness·watermark | `manager_margin_evidence` / read / R0, `manager_margin_compute` / domain / R2 | `mon02` 계산 재사용, 인간 observation 작성 경로 자동 호출 없음 | `mgr01` staged, 숫자 없음은 unknown, stale 자료는 complete 불가 |
| F06 지원사업 | 명시한 수집원 health·현재 tenant/global catalog 수·store dossier 상태 집계 | `manager_grant_context` / read / R0 | `mon03` patrol·매칭·dossier lifecycle 소유 | `mgr01` staged, source gap/stale/empty 구분, 적격 판정은 not_evaluated |

모든 도구의 인자 schema는 빈 closed object다. feature·store·기간은 모델 인자로 다시 선택하지 않고 frozen identity의 `manager_feature_id`/`manager_business_date`에서 읽는다. tenant scope, actor/caller, 현재 membership·store·유료 기능을 자료 조회 전에 확인한다. 실행기는 mgr01 context·동일 identity·feature·현재 kernel의 EXECUTE_SYNC 결정이 있어야 source에 도달한다.

`build_agent_kernel_tools(app_factory)`는 실제 주입 연결로 source 하나를 만들고 등록부와 실행기에 같은 객체를 공급한다. 기본 opt-in flag 또는 연결이 없으면 manager 도구를 광고하지 않는다. 관측은 tenant/store를 포함한 hash와 sanitized provenance를 반환하지만 정규화 사건·Decision 권한 증거를 대신하지 않는다.

모델 purpose는 `manager_intake`, 데이터등급은 confidential, 정책은 `manager-dc-v1`/DCM-009다. bounded 해석 모델은 명시적 ToolStrategy와 기존 ModelGateway를 사용한다. 실제 source projection→normalized basis/private 입력 준비→후보→정본 draft/Decision writer 연결은 아직 남아 있다.

메시지 해석은 이제 actual private claim/source/hash·store aliases를 읽는 input source와 per-model-turn 재검증 hook이 있다. [메시지 입력 증분](manager-message-input-implementation-20261004.md)을 따른다. 실제 run 생성·workload planning의 normalized source preparation·canonical 결과 게시·lease 소비자 연결은 계속 미완이다.

2026-10-04 `manager.intake.v1`·`manager.staffing.v1`·`manager.margin.v1`·`manager.grants.v1`은 runtime-owned registry와 실제 model prompt에 연결했다. frozen instruction·feature tools를 검증한다. Decision의 runtime ref는 mgr01, business ref는 각 peo01/mon02/mon03로 분리해 Python/DB에서 확인한다. [판단 실행·업무 담당 분리](manager-business-instructions-implementation-20261004.md)를 따른다.

다음 묶음은 mgr01 runtime artifact/profile·active sensor·graph selector·source message run 생산자·lease 소비자를 기존 LangGraph runtime 안에 연결한다. 실제 artifact/profile·producer/consumer admission은 여전히 미완이다. `manager_schedule_compute`도 아직 등록하지 않았다. 현재 도구·instruction 이름이 있다는 이유로 `outer_graph`나 자동 집행을 열지 않는다.

전체 목표에는 지속 책임/wakeup·새 사실·승인·중지·완료·선제 보고·개선·Muse UI/3D MyPAISO·voice 및 LOCAL/PILOT/EXPAND 인수가 계속 포함된다.

2026-10-04 실제 interpret private policy/no-delegation·producer/restore·final tick guard·checkpoint/typed consumer DI를 연결했다. [최신 해석 증분](manager-interpretation-implementation-20261004.md)의 actual artifact/default production caller·후속 plan/게시/settlement 연결 전에는 outer admission을 열지 않는다.

2026-10-04 actual workload reader→private versioned evidence→source reread/bounded plan input·business_date/due_at 분리·frozen R0/R2/empty args까지 구현했다. [최신 실제 업무 근거](manager-work-evidence-implementation-20261004.md)의 controlled planning context를 actual run/admission으로 해석하지 않는다.

2026-10-04 successful completed readonly source handoff와 actual task preview/source-bound plan producer request/after-freeze policy guard를 구현했다. [현재 계획 인계](manager-plan-handoff-implementation-20261004.md)의 actual factory rejection과 consumer/durability/writer WATCH를 유지한다.

2026-10-04 후속으로 [계획 소비·개인 후보 저장](manager-plan-consumer-implementation-20261004.md)을 구현했다. frozen request→완료된 원 해석/current source/evidence→동일 input/preview/policy 재구성과 typed plan consumer·forward0149 immutable private cache를 연결했다. plan tick 분기는 실제 typed consumer 공급을 요구하고 기본 caller/admission은 계속 닫혀 있다. 실제 초기 Decision/검토 게시/메시지 settlement가 다음 연결이다. 이전 문서의 consumer 미완 상태는 이 증분으로 부분 해소되며 출시/자동 집행 인수는 아니다.

2026-10-04 최신 [최초 판단·개인 검토 게시](manager-plan-publication-implementation-20261004.md)는 mgr01 manifest metadata/pure tool pins와 실제 저장 후보→INTENT_DRAFT Decision/audit→기존 atomic draft/answer/message-DONE 연결을 구현했다. transaction 내 현재 전체 항목/source/latest evidence/policy/claim을 확인한다. actual metadata availability는 execution admission/readiness/active traffic 허용이 아니며 staged guard를 유지한다. 다음은 실제 human confirm의 manager-work-evidence/검토 TTL, multi/mixed item worker와 기본 caller/sensor다.

2026-10-04 후속 [실제 계획의 사용자 확정·검토 수명](manager-plan-acceptance-implementation-20261004.md)은 current private work evidence/projection을 실제 confirm에 연결해 receipt/snapshot/Case/선택된 metadata 판단을 만든다. 입력/검토 TTL은 명시한 source freshness와 본문/대화 만료에 결속하고 processing lease와 분리했다. successful completed/closed lease의 정상 terminal version 증가는 readonly review provenance로 유지한다. 실제 factory/readiness/active traffic/기본 worker·dispatch는 여전히 닫혀 있으며 default caller/source sensor와 multi/mixed item·답변·복구가 다음 연결이다.

2026-10-04 [worker 첫 패스·실행 전달](manager-message-worker-first-pass-20261004.md)을 추가했다. explicit current message renew와 metadata-only request window/hash를 고정하고 canonical allocation/link gap을 재전달한다. 이미 linked이면 allocation0이다. 첫 반환은 interpretation_requested이며 기존 runtime/model/DONE 권한을 대신하지 않는다. 실제 completed 해석/항목 계획/답변·혼합 항목/default caller/sensors/admission은 계속 후속이다.

2026-10-04: worker continuation은 frozen private link의 completed interpretation을 참조로 복원해 지원 TASK의 canonical plan run을 요청한다. `plans_requested`/`items_pending`은 접수·dispatch·DONE 권한이 아니다. 질문·미지원·controls를 생략하지 않고 pending으로 남긴다. mgr01 actual factory admission은 여전히 거절하며 계획 결과·최종 mixed response·publication/default caller/sensor 인수가 남아 있다.

2026-10-04: all-task settlement은 actual completed child/candidate/current projection을 검증해 정제 검토 답변과 private draft/initial Decision/DONE을 함께 저장한다. message COMPLETED는 업무 접수·실행·완료 admission이 아니다. failed child는 explicit durable failure, mixed pending은 부분 게시하지 않는다. 실제 mgr01 factory/default consumer 활성화는 여전히 후속 gate다.
