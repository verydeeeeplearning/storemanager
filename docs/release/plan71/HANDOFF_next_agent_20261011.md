> 2026-10-29 정리: 종료 고객과 폐쇄 환경의 식별정보를 제거했습니다. 아래 내용은 작성 당시의 기록입니다.

# PLAN70·PLAN71 공통 인수인계 (2026-10-11)

이 문서는 2026-10-10~11 세션의 병렬 구현 결과를 정리한 최신 인계입니다. 모든 Agent가 이 문서를 먼저 읽습니다. [중지 인계 (2026-10-10 06:30)](HANDOFF_next_agent_20261010_stopped.md)와 [이전 공통 인계](HANDOFF_current.md)는 이력으로 남깁니다. 처음 작성은 문서 정리 흐름 p8f(PLAN70 8.6)가 했고, 이후 통합 담당이 후보 m30·m31 결과와 중지 상태를 반영했습니다.

**현재 상태 (2026-10-12): PLAN70 Phase 8의 남은 작업을 마쳤습니다.** 사용자가 2026-10-12에 PLAN70 남은 작업 진행을 지시하고 결정 7건에 답했습니다([결정 기록](decisions/user-decisions-20261012-plan70-remaining.md)). 8.7 질문 패널 흡수(q87, q87b), 보류 표 제거(p8h, p8h2), 보안 후속(p8h3)을 병합했고 최종 후보는 m34입니다. W(`C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저`)에 미커밋 상태로 있으며 commit과 push는 하지 않았습니다. 결과와 남은 일은 2.1절, 5.2절, 7절에 있습니다.

## 1. 먼저 읽을 것

1. [AGENTS.md](../../../AGENTS.md): 라우터입니다. 작업별로 열 문서를 고릅니다.
2. 이 문서.
3. [PLAN_70](../../plans/PLAN_70_autonomous_manager_agent.md) Phase 8 절, [PLAN_71](../../plans/PLAN_71_adlc_engine_product_completion.md) §4·§7.
4. [사용자 결정 대기 목록](decisions/pending-user-decisions-20261011.md): 흐름마다 보수적으로 구현한 지점이 모여 있습니다.
5. [연동 백로그](backlog/integration-backlog-20261010.md): 외부 연동 37개 후보의 단계와 순서입니다.

## 2. 현재 상태

### 2.1 PLAN70

| 단계 | 상태 | 근거 |
|---|---|---|
| Phase 1~7 | 완료 | PLAN_70 §7. Phase 7의 반복 책임·직원 연락·아침 점검·목표 진척은 후보 m19까지 병합했습니다 |
| Phase 8 8.1~8.3 | 완료 (옛 단계 표 17개 DROP 0275~0279, 보류 5개 표 DROP 0290~0292, 보안 후속 0293) | [p8d 보고서](stream-reports/stream-p8d-20261011.md), [p8h](stream-reports/stream-p8h-20261012.md), [p8h2](stream-reports/stream-p8h2-20261012.md), [p8h3](stream-reports/stream-p8h3-20261012.md). 보안 검토 2회([0290·0291](stream-reports/security-review-0290-0291-20261012.md), [0293](stream-reports/security-review-0293-20261012.md))의 결함을 모두 고쳤습니다 |
| Phase 8 8.4 | 완료 (코드·시험·플래그, 보류 표에 얽힌 SQL 함수·트리거·시드 포함) | p8a, p8c, p8c2, p8c3, p8h 보고서 |
| Phase 8 8.5 | 완료 (OpenAPI 재생성, BFF·웹 정리) | p8a, p8e, p8e2 보고서 |
| Phase 8 8.6 | 완료 (이 문서를 포함한 문서·센서 정리) | 흐름 p8f의 보고서 |
| Phase 8 8.7 질문 패널 흡수 | 완료 (2026-10-12) | 매니저 읽기 도구 `manager_store_query`(q87)와 질문 패널 제거, '매니저에게 물어보기' 입구(q87b). 운영 배포 선행 조건 3건은 [배포 인계 7절](../../operations/GCP_ENVIRONMENT_STATUS.md)에 있습니다 |
| Phase 8 품질 게이트 | 완료 (m34) | 매니저 Playwright 전체 25 passed(migration 0275~0293을 적용한 새 개발 DB). `verify:full`의 모든 단계 통과(5.2절 m34 행). PLAN70은 완료 상태입니다 |

사용자 결정에 따라 완료 조건의 '중간 산출물 표 19개 제거'는 '지금 지울 수 있는 17개를 먼저 제거하고, 보류 5개 표는 대체 경로가 생긴 뒤 제거'로 바뀌었고, 보류 5개 표는 2026-10-12 결정으로 모두 지웠습니다. `agent_wakeup_claims`는 native 공유 표로 인정해 제거 목록에서 뺐습니다.

### 2.2 PLAN71 핵심 과제

| 과제 | 상태 | 비고 |
|---|---|---|
| C00, C01 | accepted | C01 기록은 [c01-claude-same-candidate-20261010.md](runs/c01-claude-same-candidate-20261010.md) |
| C02 | local_verified | 71개 연결 대장과 슬롯 142개의 authored/executed 구분 |
| C03 | local_verified | 합성 전송 대역까지입니다. 실제 LangSmith 수신은 확인하지 못했습니다 |
| C04 | local_verified | native 매니저 root, 비용 1회, 재전송이 업무를 다시 실행하지 않음. dossier 연결은 남았습니다 |
| C05 | local_verified | SDK 평가와 승격 판정의 로컬 범위. 운영 호출자 연결은 열지 않았습니다 |
| C06 | local_verified | view-016, view-003 실행 사례와 oracle |
| C07 | implementing | m31에서 1단계를 병합했습니다. 읽기 전용 replay 조립, 서명된 일회용 신원 검사, 의미 parity 비교(한 사례), 닫힌 Agent Server 진입점 초안(`langgraph.eval.json`)이 있고, 효과 0과 위조 신원 거부를 로컬 PG로 확인했습니다. Agent Server 패키지(`langgraph-cli[inmem]`) 설치, Engine 계정, Cloud 데이터 경계는 외부 조건·사용자 결정으로 남았습니다([c07 보고서](stream-reports/stream-c07-20261011.md)) |
| C08 | local_verified | sink 선택 `STOREOS_TRACE_SINK`, LangSmith 연결, 전환·복귀. 실제 수신은 확인하지 못했습니다 |
| C09 | implementing | Phase 8 위 표와 같습니다 |
| C10 | not_started | 기능·연결·업종·출시 증거 통합 |
| C11 | local_verified | 외부 조건 확인. 공공데이터 4개 API는 라이브 시험을 통과했습니다 |

상태 단어는 [실행 대장](implementation-status.json)의 `status_contract`를 따릅니다. 로컬 대역이나 합성 자료의 통과를 실제 provider 통과로 올리지 않았습니다.

### 2.3 기능 64개

이번 세션에서 진행한 기능은 F002, F003, F005, F006, F007, F017, F019, F022, F025, F027, F029, F030, F031, F034, F037, F038, F039, F040, F042, F049, F050, F051, F056, F057입니다. 후보 m31에서 F001, F008, F014, F024, F053을 더 진행했습니다(4절). 기능별 현재 단계와 증거는 실행 대장의 `feature_tasks`에 있습니다. 다만 m30·m31에서 진행한 기능과 C07은 아직 실행 대장과 `TESTING.md`에 반영하지 않았습니다. 각 흐름 보고서의 '실행 대장 갱신 제안' 절을 보고 반영해야 합니다(7절 2번). 모든 기능이 accepted가 되려면 해당 기능의 C·D 단계와 필요한 공급자·사람 조건이 필요하므로, 현재 accepted인 기능은 없습니다.

## 3. 이번 세션의 병합 기록

후보 번호 mNN은 W(`C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저`)의 미커밋 후보입니다. 흐름은 후보의 복사본 작업 트리(`C:/Users/aquap/.codex/worktrees/p71-<흐름>`)와 전용 PG DB(`storeos_p71_<흐름>`)에서 구현했고, 통합 담당이 3-way 병합으로 W에 합쳤습니다. 흐름과 후보의 대응은 각 후보의 변경 파일 목록(`changed_from_base`)과 흐름의 병합 목록을 대조해 확인했습니다. 서로 다른 후보의 통과 수를 합산하지 않습니다.

| 후보 | 기준 | 병합한 흐름 | 파일 수 | manifest digest (앞 16자) |
|---|---|---|---|---|
| m19 | m15 | p7h, f040, f038, f017 (앞선 기록은 [m6~m15 병합 기록](runs/p71-parallel-merge-m6-m15-20261010.md)) | 별도 기록 | 별도 기록 |
| m20 | m19 | c02, c03, f006, f022, f031, f042, flake1 | 516 | `c8c34bac93a0fd1d` |
| m21 | m20 | c04, c05, c06, p7g, p8a | 600 | `ba8c09dfcf16dbb5` |
| m22 | m21 | c04b, c08, f030c, f040b, l1import, l2conn, loop, mset, p7gfix, p7r | 734 | `9dfbe560e733a9cf` |
| m23 | m22 | 파일 5개 수정 (m22 검증 중 고친 평가 시험 등) | 737 | `2ef46617e71abfcf` |
| m24 | m23 | ctp, dm1, dm2, l3bill, l5social, l6data, p8c | 957 | `3a0db7ad77db00e3` |
| m25 | m24 | dmw, p8c2 | 1005 | `5ea456aedd028f5c` |
| m26 | m25 | l7tax | 1044 | `a46069996f680503` |
| m27 | m26 | p8c3, p8e | 1050 | `9fc42f627bc5fd6f` |
| m28 | m27 | p8e2 | manifest 없음 | 없음 |
| m29 | m28 | p8d (옛 표 17개 DROP) | 1081 | `3d0f505dc4b77d6d` |
| m30 | m29 | 문서 흐름 p8f(문서 65개 복사, 코드 변경 없음) | 1080 | `0dc9eacce385ce3b` |
| m31 | m30 | hb, f008, f014, f024, f053(보안 수정 포함), f001, dshadow, c07, 통합 담당 수정 1건 | 1154 | `471faa89a682157b` |
| m32 | m31 | q87, p8h | 1167 | `c3a6a487751a3e09` |
| m33 | m32 | p8h2, 통합 담당 수정(0291 배타 잠금) | 1172 | `e1016ce1784f2565` |
| m34 | m33 | q87b, p8h3(보안 후속 수정 포함), 통합 담당 수정(인용 색인 숫자, `TESTING.md`) | 1208 | `af75acf042793512` |

m28은 별도 manifest를 남기지 않았습니다. m29 manifest의 `base`가 m27이고 변경 목록에 p8e2와 p8d의 파일이 모두 들어 있어서, m28을 m27에 p8e2를 더한 중간 후보로 판단했습니다. 전체 digest와 파일별 hash는 W의 `tmp/p71-base-mNN-manifest.json`에 있습니다. 이 저장소에는 m22(전체 게이트 기준), m29, m30, m31(현재 최종 후보)의 manifest를 [runs/p71-candidate-m22-manifest.json](runs/p71-candidate-m22-manifest.json), [runs/p71-candidate-m29-manifest.json](runs/p71-candidate-m29-manifest.json), [runs/p71-candidate-m30-manifest.json](runs/p71-candidate-m30-manifest.json), [runs/p71-candidate-m31-manifest.json](runs/p71-candidate-m31-manifest.json)로 복사했습니다. m30의 파일 수가 m29보다 1개 적은 이유는 확인하지 않았습니다. m30은 `docs/`를 제외하고 세므로 p8f의 문서 복사는 파일 수에 들어가지 않습니다. digest는 `tmp/`와 `docs/`를 제외한 파일의 hash입니다.

## 4. 흐름별 결과

흐름마다 보고서(설계, RED·GREEN 명령과 결과, 미완료·위험, 통합 시 주의)가 [stream-reports/](stream-reports/)에 있습니다. 파일 이름은 `stream-<흐름>-<날짜>.md`입니다.

| 후보 | 흐름 | 결과 |
|---|---|---|
| m20 | c02 | P71-C02: 설계 71개와 대장·작업표 연결 검사, 슬롯 142개의 design_only/authored/executed 구분, 미지원 업무의 허위 접수 0 |
| m20 | c03 | P71-C03: LangSmith 전송 계약(`TraceRouteBindingV1`, `TraceProjectionV1`), 명시 Client 기반 exporter, 전송 직전 방어. 합성 대역만 사용 |
| m20 | f006 | P71-F006: 충돌 질문 플래그가 무효이던 결함 수리 (migration 0230) |
| m20 | f022 | P71-F022: 직원이 `/work`에서 본인 할 일을 완료로 기록하는 경로 |
| m20 | f031 | P71-F031: 지원사업 준비실의 모든 전이가 동의·공고 버전·보존 기한·마감을 다시 확인 |
| m20 | f042 | P71-F042: 입지 브리프·시나리오에 자료 기준일과 출처 표시 |
| m20 | flake1 | `StaffSchedule.acknowledgement` 시험의 간헐 실패 조사. 실패가 확인된 파일 하나의 대기 상한만 올림 |
| m21 | c04 | P71-C04: 거절·child·retry·resume·outbox·종결이 같은 trace에 연결, 비용 요청당 1회 |
| m21 | c05 | P71-C05: 평가 실행 계약, SDK `evaluate` 한 비교 arm, 승격 판정 연결(`GateMetricMappingV1`) |
| m21 | c06 | P71-C06: 실제 접수·실행·상태 검사 runner와 oracle (view-016 점검 사진, view-003 반복 책임) |
| m21 | p7g | 매니저 Playwright 흐름 작성 (반복 책임, 직원 연락 승인) |
| m21 | p8a | Phase 8 묶음 B0(공유 심볼 5개를 native 소유 모듈로 추출)과 A(route 8개 제거, 플래그 2개 삭제) |
| m22 | c04b | native 매니저 span을 `metrics-only-v1`(payload mode `none`)로 전송, `actor_id` 비전송 고정, 결정론 갈래 root |
| m22 | c08 | P71-C08: `STOREOS_TRACE_SINK`(`langfuse` 기본, `langsmith`, `none`), 이중 전송 0, 전환·복귀 |
| m22 | f030c | P71-F030: 점주가 공고 원문을 보고 '요건 확인'을 기록하는 API와 버튼 (migration 0246) |
| m22 | f040b | P71-F040: 단위가 섞인 매장의 캠페인 계획을 점주 확인 조건으로 허용 (0249, 0250) |
| m22 | l1import | P71-F050·F051: 매출 파일 가져오기 계약과 원천별 의미·대사 (0254~0256) |
| m22 | l2conn | P71-F049: 설정 화면의 공급자 연결 추가·수정·해제 경로 (0257) |
| m22 | loop | 사용자 결정 D2-4: 무한 반복 전수 조사와 상한 보강 |
| m22 | mset | 아침 점검 켜기·시각·월 비용 한도를 점주가 설정 화면에서 정함 (0252, 0253) |
| m22 | p7gfix | m21 매니저 Playwright 실패 3건 수정 |
| m22 | p7r | 반복 업무 회차 완료 정의 고정 (자식 Case가 resolved이면 회차 완료) |
| m24 | ctp | 연락 준비 도구가 대상 예약 확인 약속을 같은 트랜잭션에서 후속 약속으로 대체 |
| m24 | dm1 | Decision 모델 포트·어댑터(`DecisionModelPort`, `DecisionModelGateway`)와 평가 채점 연결, 라이브 확인 스크립트 |
| m24 | dm2 | 런타임 Decision 소비자 2건(근거 대조, 점주 질문 분류)의 소비자 포트와 대역 |
| m24 | l3bill | F056·F057: 자사 구독 결제 모의 경로·`BILLING_PROVIDER_MODE=test` 시나리오, 반복 청구 로컬 실행 절차 |
| m24 | l5social | F037·F039: Google 리뷰 답글 포트, Meta 게시 포트, OAuth 토큰 보관 포트 계약 |
| m24 | l6data | data.go.kr 4개 원천(K-Startup, 소진공 상가, 국토부 실거래가, 기상청 단기예보) 포트·드라이버 계약 |
| m24 | p8c | Phase 8 묶음 C: 옛 단계 src 모듈 40개, 플래그 4개와 보조 설정 9개, 시험 59개 파일 제거. `MANAGER_AGENT_ENABLED`는 끄기 스위치로 유지 |
| m25 | dmw | dm2의 두 소비자를 dm1 포트에 연결. `STOREOS_DECISION_MODE=off|shadow|on`(기본 `shadow`) |
| m25 | p8c2 | 사용자 결정 A안: 옛 직원 연락 준비 경로와 조건부 옛 모듈 제거. 직원 연락은 native 경로만 남김 |
| m26 | l7tax | F027 세무 전달 CSV, F034 이카운트 발주 파일, F050 이카운트 재고 가져오기 매핑, F029 전자세금계산서 포트 (0273) |
| m27 | p8c3 | 옛 접수 fixture에 묶인 시험 2개를 native로 이전. 새 키로 다시 기각해도 처음 기각에 수렴하도록 `dismiss`를 고침 |
| m27 | p8e | 호출처가 없는 웹 심볼 13개와 죽은 분기 `intent_dismissed` 제거 |
| m28 | p8e2 | 10번 route `action-receipts`와 BFF, BFF 3개(`briefing`, `cases` 목록, `cases/[caseId]/events`), `[surface]` 키 `owner` 제거 |
| m29 | p8d | Phase 8 묶음 D: 옛 단계 표 17개 DROP (0275~0279), 행이 있으면 거부 |
| m30 | p8f | PLAN70 8.6 문서·센서 정리. 이 인계 문서와 `decisions/`, `c09/`, `backlog/`, `runs/`, 흐름 보고서 36개를 만들었습니다 |
| m31 | hb | PLAN70 정리: 하트비트 지연 판단이 native 후속 약속(`case_agent_followup`)도 셉니다 (0280). 인계에 적었던 'case_monitoring_recheck만 센다'는 서술은 부정확했습니다. 0172가 이미 `responsibility_round`를 세고 있었고, 실제로 빠진 목적은 `case_agent_followup` 하나였습니다 |
| m31 | f008 | P71-F008: 기억을 정정·삭제한 뒤 다음 실행의 `<manager_memory>`에 옛 값이 남지 않음, 같은 점주의 다른 매장·다른 사업자 기억이 섞이지 않음을 PG 시험 4개로 고정. 결함은 없었고, 변이로 시험의 검출력을 확인 |
| m31 | f014 | P71-F014: 사건 12건의 브리핑 순서·묶음·억제 건수 정답 시험, 알림 전달 단계 저장(0282)과 DTO 필드 2개. 열람·도달을 기록하는 운영 호출처는 아직 없습니다 |
| m31 | f024 | P71-F024: 정산 예정·입금 원장(0284~0285), 서울 영업일 경계 순수 함수, 입금 확인 전 금지 주장 계약. API `POST /v1/finance/settlement-entries`, `GET /v1/finance/settlement-reconciliation`. 웹 화면은 없습니다 |
| m31 | f053 | P71-F053: 매니저 문서 검색 도구 `manager_document_search`(쪽 단위 인용 `doc:{doc_id}@{digest12}#p{n}`), 문서 파기 뒤 기준 항목의 출처 철회 기록(0287). 파기 뒤 기준 항목의 출처가 연쇄 삭제되고 재승인 대기가 사라지던 결함을 고쳤습니다 |
| m31 | f053 보안 수정 | 병합 뒤 보안 검토에서 0287의 결함을 찾았습니다. 두 문서가 모두 파기된 개정 요청 행을 같은 테넌트의 staff와 다른 매장 관리자가 읽을 수 있었습니다. 고친 뒤 72개 음성 시험으로 고정했습니다(RED 9 failed). 삭제 판정은 양성 증거만 쓰고, 함수 소유자를 전용 비로그인 역할 `document_source_witness`로 고정했습니다 |
| m31 | f001 | P71-F001: 지원 업무와 미지원 업무가 섞인 요청의 접수 계약(PG 6), view-001.edge(응답 유실 뒤 재전송) 평가 실행기. 결함은 없었습니다 |
| m31 | dshadow | Decisions API 그림자 기록 집계(포트·PG reader·`scripts/ops/decision_shadow_report.py`). 월 예산 원장이 Decision 호출을 판정 모델 이름으로 적던 결함을 고쳤습니다(`gpt-6-luna`로 기록) |
| m31 | c07 | P71-C07 1단계(2.2절 표 참조) |
| m31 | 통합 담당 | 계약 소비 센서(`web/lib/contract-coverage.test.ts`)가 f014의 새 필드를 화면이 읽지 않는다고 발화했습니다. 미표시 예산을 올리지 않고, 알림함 카드에 '알림 전달' 줄과 라벨 표 `DELIVERY_STAGE_LABEL`을 추가했습니다. 백엔드 enum과 라벨의 대조 시험도 추가했습니다 |
| m32 | q87 | PLAN70 8.7 1단계: 매니저 읽기 도구 `manager_store_query`. 질문 패널 use case를 재사용하고 범위는 서버가 멤버십으로 정함. 도구 payload의 `name` 키가 모델 전송 PII 검사에 막히는 함정을 찾아 `store_name`으로 고정 |
| m32 | p8h | 판단 원장 표 4개, 함수 16개, 접수 트리거 5개 제거(0290~0291). `agent_manager_work_evidence`는 운영 코드가 읽어 멈춤 |
| m33 | p8h2 | `agent_manager_work_evidence` 제거(0292). 표를 읽던 경로만 지우고 `business_date`는 native 선언을 원천으로 유지 |
| m34 | q87b | PLAN70 8.7 2단계: 질문 패널의 웹·BFF·API·분류기·플래그 제거, '매니저에게 물어보기' 입구 |
| m34 | p8h3 | 보안 후속(0293): writer 조회 함수 5개·정책·권한 회수, 책임 접수 표 2개 제거, `app` 역할 RLS 음성 시험 15개. 0293 검토 결함 3건(해제 경로, `pg_temp`, 시험)도 고침 |
| 해당 없음 | c09 | 제거 manifest 작성(코드 변경 없음). [c09/c09-removal-manifest-m19.md](c09/c09-removal-manifest-m19.md) |

## 5. 검증 증거와 로그 위치

### 5.1 위치

- 통합 담당의 후보별 로그: `C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/tmp/p71-mNN-*.log` (단위·harness, PG, 웹, 평가 PG, `verify-full`, 센서). 같은 폴더의 `tmp/p71-base-mNN-manifest.json`이 후보 manifest입니다. `tmp/`는 git에 올라가지 않으므로 정리 전에 필요한 로그를 복사합니다.
- 흐름별 로그: scratchpad(`C:/Users/aquap/AppData/Local/Temp/claude/C--Users-aquap-Desktop---------/2260707d-6b80-414f-9dee-74b5e8e68e76/scratchpad/`)의 `<흐름>-out-<이름>.txt`입니다. 이 폴더는 세션 임시 폴더라 사라질 수 있습니다. 명령, exit code, passed/failed 수는 각 흐름 보고서에 옮겨 적었습니다.
- Decisions API 라이브 확인: [runs/dm1-live-check-20261010.md](runs/dm1-live-check-20261010.md), [runs/dm1-live-split-20261010.log](runs/dm1-live-split-20261010.log). 공공데이터 라이브 확인도 같은 문서의 마지막 절에 있습니다.

### 5.2 후보별 대표 결과 (로그 마지막 줄을 그대로 옮김)

| 후보 | 단위·harness | PG | 웹 vitest | 그 밖 |
|---|---|---|---|---|
| m20 | 2 failed, 8595 passed (`p71-m20-unit-harness.log`) | 1112 passed (`p71-m20-pg.log`) | `VITEST_EXIT=1` | 평가 PG 3 passed |
| m21 | 8683 passed | 1239 passed, 3 errors (`p71-m21-pg.log`) | `VITEST_EXIT=0` | `TSC_EXIT=2`, 평가 PG 파일별 통과 |
| m22 | 9093 passed | 1 failed, 1399 passed (`p71-m22-pg.log`) | `VITEST_EXIT=0` | `verify-full`: m22 exit 2, m22b 4 failed, m22c `VERIFY_FULL_EXIT=0` (웹 3935 passed) |
| m23 | `p71-m23-golden-fix.log` 34 passed | | | |
| m24 | 3015 passed (`p71-m24-unit.log`), harness 1 failed 897 passed (`p71-m24-harness.log`), `m24b` 6 failed 9511 passed | m24b 3 failed, 295 passed. 실패 3개는 `test_outer_retry_fairness_pg.py`이고 `p71-m24-fair2.log`에서 3 passed | web 101 passed | mypy, ruff 통과 |
| m25 | 9496 passed | 141 passed | 3964 passed | 평가 PG 파일별 5 passed |
| m26 | 9613 passed | 30 passed | 3999 passed | |
| m27 | | 44 passed | 3970 passed | |
| m28 | harness 1722 passed, 2 skipped | 9 passed | 3977 passed | |
| m29 | 9615 passed, 4 skipped, 1 xfailed (`p71-m29-unit-harness.log`) | 227 passed (`p71-m29-pg.log`, 표 DROP·governance·격리·native 매니저·직원 연락·L7·tick·결정 권한 20파일) | 미실행(m28 이후 웹 변경 없음) | mypy·ruff·format 통과. 매니저 Playwright 25 passed (`plan71-claude-browser-m29all-20261011-070842.log`, migration 0275~0279를 적용한 새 개발 DB) |
| m30 | harness와 readiness manifest 922 passed, 2 skipped (`p71-m29-docs-harness.log`) | 미실행 PG 8파일 39 passed, 1 error (`p71-m30-pg-unrun.log`) | | 평가 DB `decision_judge` 5, `manager_admission` 3, `responsibility_rounds` 4 passed, `manual_check` 5 errors. 오류 2건은 모두 fixture 준비 단계의 `out of shared memory`였고 m31에서 통과. 일반 웹 Playwright 2개 spec: 50 passed 1 failed, `owner-briefing` 3회 반복 13 passed (`p71-m30-web-e2e*.log`) |
| m31 | 9892 passed, 4 skipped, 1 xfailed (`p71-m31-unit-harness.log`) | 457 passed (`p71-m31-pg.log`, m31에서 바뀐 범위와 거버넌스·격리·RLS 34파일) | 3979 passed, 6 skipped (`p71-m31-vitest.log`) | mypy(860 files)·ruff·format·tsc·lint 통과. 평가 DB `manual_check` 5 passed, `manager_admission` 7 passed. 매니저 Playwright 25 passed (`plan71-claude-browser-m31all-*.log`, migration 0275~0287을 적용한 새 개발 DB) |
| m32 | q87 단위 85 passed, harness 925 passed (`q87w-r1`) | p8h 원장·native 22파일 통과(실행 겹침과 `out of shared memory`로 난 오류 7파일은 단독 재실행 `p8hw-r3`에서 통과) | | |
| m33 | harness 932 passed (`p8h2w-r1`) | p8h2 11파일 통과(`test_legacy_stage_tables_dropped_pg`는 잠금 표 부족 오류 뒤 단독 재실행 14 passed) | | |
| m34 | 단위 8904 passed, harness 929 passed와 인용 색인 수정 뒤 관련 3파일 15 passed, 이어서 harness 933 passed (`q87bw-r1`, `p8h3w-r1`) | q87b 7파일, p8h3 16파일, 0293 수정 뒤 6파일 모두 통과 | 3957 passed, 6 skipped | mypy(793 files)·ruff·format·tsc·lint·폰트·OpenAPI 통과. 매니저 Playwright 25 passed (`tmp/plan71-claude-browser-m34-20261012-052115.log`, migration 0275~0293을 적용한 새 개발 DB). `verify:full`: 정적 검사와 `pytest test` 10969 passed 뒤 typecheck가 Playwright 개발 서버의 잘린 `.next/dev/types` 생성 파일로 exit 2(`tmp/p71-m34-verify-full.log`). 생성 파일만 지우고 남은 단계를 이어 실행해 exit 0(웹 단위 3957 passed, web build, `pytest -m security` 1026 passed, `tmp/p71-m34-verify-full-rest.log`) |

각 후보의 실패와 오류는 로그의 `FAILED`·`ERROR` 줄로 확인한 이름입니다. m20 단위 실패 2개는 `test_manager_agent_case_notes.py`였고 m21 단위·harness 로그에서 나타나지 않습니다. m21 PG 오류 3개는 `test_manager_staff_contact_native_pg.py`, `test_manual_check_submission_pg.py`, `test_outbox_retry.py`의 시험이었고 `p71-m21-pg-rerun.log`는 6 passed입니다. m22 PG 실패 1개는 `test_golden_trajectory_runtime_pg.py`였고 `p71-m23-golden-fix.log`는 34 passed입니다. m22b `verify-full`의 실패 4개(`test_korea_timezone_single_source.py`, `test_readiness_manifest.py`, `test_manager_removed_routes.py`, `test_worker_image_carries_executable_bundle.py`)는 m22c에서 exit 0입니다. m24 harness 실패 1개(`test_web_label_tables_are_registered.py`)와 m24b의 `test_plan68_verification_inventory.py` 6개, `test_outer_retry_fairness_pg.py` 3개는 `p71-m24-fair2.log`(3 passed)와 m25 단위·harness 로그(9496 passed)에서 닫힙니다. 후속 로그에 같은 이름이 없다는 것은 이 문서를 쓰며 확인했지만, 후보마다 전체 재실행을 한 것은 아닙니다. 실행하지 않은 시험은 통과로 적지 않았습니다.

### 5.3 실행하지 못했거나 미실행인 검증

- `pnpm run verify:full`은 m23 이후 실행하지 않았습니다. 사용자가 실행 시간이 길다는 이유로 전체 실행을 멈추라고 지시했기 때문입니다. m31은 단위·harness 전체, 바뀐 범위의 PG, 웹 vitest 전체, 매니저 Playwright 전체로 확인했습니다.
- 일반 웹 Playwright(`e2e/tests/`)는 수정한 2개 spec(`owner-briefing.spec.ts`, `readable-surfaces.spec.ts`)만 m30에서 실행했습니다. 첫 실행에서 `owner-briefing`의 '승인 검토' 클릭 뒤 이동이 5초 안에 끝나지 않아 1건이 실패했습니다. 링크 주소는 `/notifications/approvals`로 맞았고, 같은 시점에 Turbopack dev 서버가 'module factory is not available' 오류를 냈습니다. 같은 spec을 3회 반복 실행했을 때는 13 passed였고 이 오류가 0건이었습니다. 실행에는 로컬 대조 값 `E2E_MOCK=1 E2E_TEST_SECRET=local-only E2E_USER_EMAIL=e2e@local.test`가 필요합니다(`docs/agents/e2e-control.md`). 나머지 `e2e/tests/` spec은 실행하지 않았습니다.
- 이전 인계에 적었던 미실행 PG 9파일은 m30에서 8파일을 실행했고 39 passed, 1 error였습니다. 오류 1건(`test_outer_run_retry_pg.py`의 crash 사례)은 PG 잠금 표 부족이었고 m31 PG 묶음에서 통과했습니다. `test_tick_runtime.py`는 m29 PG 묶음에 들어 있었습니다.
- 승인된 평가 DB(`storeos_plan71_eval_w`)의 `test_feature_eval_*` 4개 파일은 m30·m31에서 모두 통과했습니다(5.2절). 이름이 다른 DB에서는 fixture 단계에서 `PermissionDenied`로 중단됩니다.
- 실제 LangSmith 수신, 실제 provider 호출, 결제사 호출, 카카오·Google·Meta 연동은 하지 않았습니다. Decisions API와 공공데이터 4개 API만 라이브로 확인했습니다. Agent Server 서버 실행(C07)도 하지 않았습니다.

## 6. 사용자 결정

원문은 아래 문서에 있습니다. 사용자가 대화에서 지시한 내용을 통합 담당이 기록했습니다.

| 날짜 | 기록 | 요약 |
|---|---|---|
| 2026-10-10 | [1차](decisions/user-decisions-20261010-batch1.md) | 권고안으로 7건 진행: 지원사업 요건은 점주 확인 기록 먼저(F030·F031), 회차 완료는 자식 Case resolved(F002·F005), 아침 점검은 법적·동의 근거 전까지 꺼짐(09:30 KST), 미지원 업무 요청은 텍스트 안내만(F001), native 관측은 `metrics-only-v1`로 사용량·불투명 참조만 전송, 동시 지시 충돌은 거절 후 다시 말하기(F006), 단위 혼합 캠페인은 점주 확인 조건으로 허용(F040) |
| 2026-10-10 | [2차](decisions/user-decisions-20261010-batch2.md) | 전략: 애플리케이션 완성 우선, 고객 데이터는 아직 쓰지 않음, 사용자 기준 값은 설정 화면으로, 속도·비용 때문에 Decisions API를 적극 사용. D2-1 LangSmith SaaS 먼저·이후 self-host 이전, D2-2 평가·분류·라우팅은 Decisions API, D2-3 OpenAI 키 있음, D2-4 예산은 작업별·무한 루프 방지, D2-5 공공데이터 키는 라이브 확인, D2-6 연동·제휴·결제·Google·Meta는 목록화 후 조금씩 구현, D2-7 로컬 배포(GCP 보류 유지), D2-8 카카오는 따로 묶어 추후, D2-9 고객 파일럿 보류, D2-10 아침 점검 켜기·시각·월 비용 한도는 점주가 설정 |
| 2026-10-10~11 | [C09 결정](c09/c09-user-decisions-20261010.md) | 등급 4 route 묶음 A~D 제거 승인, E 유지, F는 대조 뒤 결정. DB는 17개 먼저 제거, 보류 5개는 대체 경로 뒤, `agent_wakeup_claims` 제외. 옛 직원 연락 준비 경로는 A안(코드와 시험 함께 제거). 10번 route `action-receipts`와 BFF `briefing`, `cases`, `cases/[caseId]/events` 제거, `cases/[caseId]` 유지, `[surface]` 키는 `owner`만 제거(`hq` 유지), `MANAGER_AGENT_ENABLED`는 끄기 스위치로 유지(기본 켜짐) |
| 2026-10-10 | 연락 준비 도구의 약속 처리 | 권고에 따라 도구가 예약 확인 약속을 후속 약속으로 대체 (ctp) |
| 2026-10-12 | [PLAN70 남은 작업](decisions/user-decisions-20261012-plan70-remaining.md) | 결정 대기 1번과 2번을 권고안대로 확정했습니다. 8.7 조회 도구는 질문 패널과 같은 매장 범위를 씁니다(흐름 q87). 보류 표 5개는 지웁니다(흐름 p8h, migration 0290부터). 최종 후보에서 `verify:full`을 1회 실행합니다 |

### 결정 대기 4건 (2026-10-11 질문, 사용자가 답하지 않고 닫음)

통합 담당이 아래 4건을 권고안과 함께 질문했습니다. 사용자는 답하지 않고 질문을 닫은 뒤 작업 중지를 지시했습니다. 그 뒤 2026-10-12에 1번과 2번을 권고안대로 확정했습니다(위 표의 2026-10-12 행). 3번과 4번은 아직 결정되지 않았고, 권고안을 결정으로 기록하지 않았습니다.

| 번호 | 질문 | 권고안 | 결정 전 영향 |
|---|---|---|---|
| 1 | 8.7: 매니저 조회 도구가 여러 매장을 읽을지 | 질문 패널과 같게. owner·hq_admin은 멤버십 범위의 모든 매장, store_manager는 자기 매장만 읽고, 범위는 서버가 정하며 모델 인자로 넓히지 못함 | 8.7 조회 도구를 만들지 못합니다 |
| 2 | 보류 5개 표를 지울지 | 지운다. 접수 링크 표 2개의 `decision_id` 외래 키와 옛 결정 참조를 끊는 migration을 쓰고, 시드·0건 단언·트리거를 정리한 뒤 DROP | Phase 8 8.3 후속이 열린 채로 남습니다 |
| 3 | 문서 파기 뒤 남는 출처 철회 기록(`standard_source_withdrawals`의 doc_id, digest, 쪽 번호)을 매장·테넌트 파기 대상에 넣을지 | 넣는다. 문서 하나를 지울 때는 기록을 남기고, 매장·테넌트 전체 파기 때 함께 지움 | 지금은 추가만 하고 지우는 경로가 없습니다 |
| 4 | run이 없는 점주 질문 경로의 Decisions API 호출을 추적에 어떻게 남길지 | `audit_log` 유지. 사용량 요약은 운영 스크립트로 봄 | 지금 상태 그대로입니다. LangSmith·Langfuse에는 보이지 않습니다 |

이 밖에 m31 흐름 보고서가 남긴 결정 항목이 있습니다. f014는 '열람'으로 기록할 화면 동작, 시한이 임박한 비긴급 항목을 상한에서 보호할지, 반복 알림 상한을 남겼습니다. c07은 기억 조회 도구 `memory_query`를 replay에 허용할지를, f008은 store_manager·직원 실행에 기억을 붙일지를 남겼습니다. 앞선 세션에서 남은 결정은 다음과 같습니다. 결제 상태가 UNKNOWN인 청구를 수동으로 닫는 경로, 요금제 변경의 재승인 경로, `scripts/dev/manager_demo_gateway.py` 정리입니다.

그 밖에 흐름이 현재 동작을 기본값으로 둔 결정 대기 항목은 [pending-user-decisions-20261011.md](decisions/pending-user-decisions-20261011.md)에 있습니다. 위 결정으로 이미 답이 난 항목도 원문 그대로 남아 있으니, 항목마다 1차·2차·C09 결정과 대조합니다.

Decisions API 사용 메모는 [decisions/decisions-api-notes.md](decisions/decisions-api-notes.md)입니다.

## 7. 남은 일

우선순위 순서입니다.

1. **PLAN70 완료 (2026-10-12)**: 최종 후보 m34에서 매니저 Playwright와 `verify:full`의 모든 단계가 통과했습니다(5.2절). commit과 push는 사용자가 요청할 때만 합니다. 6절의 결정 대기 3번(출처 철회 기록 파기 범위)과 4번(run 없는 Decision 추적)은 아직 결정되지 않았습니다. 운영 배포 선행 조건 3건은 [배포 인계 7절](../../operations/GCP_ENVIRONMENT_STATUS.md)에 있습니다.
2. **문서 반영 (통합 담당, W)**: m30·m31 결과를 실행 대장(`implementation-status.json`), `TESTING.md`, PLAN_70 진척 절, `scripts/README.md`에 반영합니다. 반영할 내용은 각 흐름 보고서의 '실행 대장 갱신 제안'과 '통합 시 주의' 절에 있습니다. 예를 들어 `TESTING.md`에는 dshadow·f001의 새 시험 파일을, `scripts/README.md`에는 `scripts/ops/decision_shadow_report.py`를 더합니다. C07은 `implementing`으로, F024는 A단계에서 B단계(부분)로 올립니다. 이 문서의 7절 5번에 있던 하트비트 항목은 hb가 해결했습니다.
3. **m31 흐름의 후속**: f024 정산 화면과 매장 단위 영업일 마감 시각 설정, f053 `GET /v1/operations/standard-revisions/withdrawn-sources`의 BFF와 목록 화면, 기존 테넌트 `tenant_policies.allowed_tools`에 `manager_document_search` 보강, c07 요청 표 사용 이력의 PG 구현(현재 메모리 구현만 있음)이 남았습니다. 0287은 배포된 적이 없지만, 0287 이전 본문이 이미 적용된 개발 DB는 checksum 불일치로 migration이 멈춥니다. 그런 DB는 초기화하거나 0287 기록을 지운 뒤 다시 적용합니다. 또한 0287은 migration 실행 역할이 `document_source_witness`를 GRANT할 수 있어야 하므로, 배포 환경에서 이 권한을 확인해야 합니다.
4. **준비해 둔 다음 묶음**: m31 기준 작업 트리 8개와 전용 DB를 만들어 두었고, 하위 에이전트는 실행하지 않았습니다. 공통 추가 규칙은 scratchpad의 `stream-preamble-m31.md`에 있습니다(scratchpad는 세션 임시 폴더라 사라질 수 있습니다). 작업 트리를 다시 만들 때는 W의 그때 후보에서 만듭니다.

   | 흐름 | 작업 트리 | 과제 | migration 번호 |
   |---|---|---|---|
   | f026 | `p71-f026` | F026 월 비용 장부와 근거 있는 이상 비용 규칙. 월 경계는 f024의 영업일 함수를 공유 | 미배정 |
   | f028 | `p71-f028` | F028 세금 응답의 확정 표현 가드, 검수 전 계산을 거절하는 ruleset 계약 | 미배정 |
   | f033 | `p71-f033` | F033 수요 예측의 입력 신선도·표본 수, backtest 기준 | 미배정 |
   | f036 | `p71-f036` | F036 수기 예약 원장, 취소 뒤 안내 차단 | 미배정 |
   | f054 | `p71-f054` | F054 의무 문서 항목의 최소 계약 | 미배정 |
   | f058 | `p71-f058` | F058 플랫폼 문의 알림과 재오픈 경로 | 미배정 |
   | f013 | `p71-f013` | F013 서버 상태에서 아바타 상태로의 매핑, 2D 표시 | 없음 |
   | q87 | `p71-q87` | PLAN70 8.7 조회 도구 parity. 6절 결정 대기 1번이 정해진 뒤에만 시작 | 없음 |

5. **DROP 행 검사**: migration 0275와 0279는 17개 표에 행이 있으면 `ERRCODE 55000`으로 거부합니다. 옛 단계 행이 남은 개발 DB(`storeos_dev`, E2E 보존 DB)는 `pg_dump`로 보존한 뒤 비우고 적용합니다. 운영 DB의 행 수는 확인하지 못했습니다.
6. **보류 5개 표 제거 (완료, 2026-10-12)**: 0290~0292로 지웠고 보안 후속 0293을 더했습니다. 남은 후속 후보는 쓰는 코드가 없는 `agent_responsibilities`·`agent_responsibility_commands`, 호출처 없는 함수 3개(`manager_reassign_value_hash`, `require_manager_reassign_current`, `require_intent_family_fence`), 모든 DB가 0293을 적용한 뒤의 `DROP ROLE manager_decision_writer`입니다([p8h3 보고서](stream-reports/stream-p8h3-20261012.md) 미완료·위험). 0291~0293은 대상 표에 행이 있으면 멈추므로, 행이 있는 개발 DB는 각 보고서의 '개발 DB 적용 영향' 절대로 보존한 뒤 비웁니다.
7. **8.7 질문 패널 흡수 (완료, 2026-10-12)**: q87과 q87b로 끝냈습니다. 남은 일은 운영 배포 선행 조건 3건(GitHub 변수에서 `ASSISTANT_CONVERSATION` 제거, 매니저 대화 운영 개방, 기존 테넌트 `allowed_tools`에 `manager_store_query`·`manager_document_search` 보강)과 후속 정리 후보(`DecisionThresholds`의 intent 필드, `"assistant_query"` 목적, 어댑터 없는 포트 2개, 최종 답변 숫자와 도구 결과의 대조 센서)입니다([q87b 보고서](stream-reports/stream-q87b-20261012.md) 8~9절).
8. **작은 정리**: 하트비트 항목은 hb(0280)가 해결했습니다. `scripts/dev/manager_demo_gateway.py`의 옛 단계 응답 정리 여부(사용자 결정). `domain/services/manager_contact_delivery.py`, `manager_contact_preview.py`, 정책 도구 `schedule_vacancy_inquire` 등 도메인 잔재. `docs/qa/*.json`은 D-26 정책에 따라 고치지 않고, 필요하면 날짜가 붙은 새 측정 파일로 대체합니다.
9. **PLAN71 핵심 과제**: C07 2단계(Agent Server 패키지 설치 결정 뒤 서버 실행과 미확인 가정 확인), C10(통합 증거), C03·C08의 실제 LangSmith 수신 확인(사용자가 `.env`에 키를 넣은 뒤), C04의 dossier 연결, C05의 `GOLDEN_EVAL_RUNTIME_ENABLED` 시점, C06 view-003.edge 처리.
10. **기능 64개의 B~D 단계**: [기능 작업표](feature-work-packages.md)와 실행 대장을 따릅니다. 이번에 진행한 기능도 브라우저 확인과 실제 provider 조건이 남아 있습니다.
11. **연동**: [연동 백로그](backlog/integration-backlog-20261010.md)의 순서를 따릅니다. 이번 세션에서 로컬 계약까지 닫은 것은 파일 가져오기(L1), 연결 설정(L2), 자사 구독 결제 모의(L3), Google·Meta 게시 포트(L5), 공공데이터(L6, 라이브 확인 포함), 세무·이카운트·전자세금계산서 포트(L7)입니다. 카카오 기능은 따로 묶어 추후 구현하고, GCP 배포와 고객 파일럿은 보류입니다.
12. **Decisions API 확대**: dm2가 대역으로 만든 소비자 2건은 dmw로 연결했고 기본값은 `shadow`입니다. `on`으로 올리기 전에 임계값을 자기 앱의 라벨 예시로 정합니다. 그림자 기간이 지나면 `uv run --frozen --no-sync python -m scripts.ops.decision_shadow_report --tenant-id <테넌트 UUID> --days 7`로 일치율을 봅니다(사용법은 [dshadow 보고서](stream-reports/stream-dshadow-20261011.md) 7.1절). 이 스크립트는 기준 숫자를 내놓지 않으며, 임계값은 사용자가 정합니다.

## 8. 실행 방법

### 8.1 환경

- Windows, Git Bash. Python은 항상 `uv run --frozen --no-sync`로 실행합니다(맨 python 금지).
- PG 서버는 `127.0.0.1:55468`입니다. 작업 트리마다 전용 DB `storeos_p71_<이름>`을 씁니다. 다음 DB에는 연결하지 않습니다: `storeos_dev_plan68_e2e`, `storeos_dev_plan70_e2e*`(Playwright 전용), hosted DB.
- 이 저장소에서 쓰는 가상환경은 W의 `.venv`입니다. 다른 작업 트리에서는 `UV_PROJECT_ENVIRONMENT`로 가리킵니다. 웹은 `node_modules`가 W로 연결된 junction이므로 설치하지 않습니다.

```bash
cd "<작업 트리>"
export UV_PROJECT_ENVIRONMENT="C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/.venv" PYTHONUTF8=1
export STOREOS_REQUIRE_PG=1 \
  STOREOS_TEST_ADMIN_DSN='postgresql://postgres:postgres@127.0.0.1:55468/storeos_p71_<이름>' \
  STOREOS_TEST_APP_DSN='postgresql://app:app@127.0.0.1:55468/storeos_p71_<이름>' \
  STOREOS_TEST_SANDBOX_CONTROL_DSN='postgresql://sandbox_control:sandbox_control@127.0.0.1:55468/storeos_p71_<이름>'
uv run --frozen --no-sync pytest <파일> --tb=short; echo EXIT=$?
```

- `pytest`에 `-q`를 붙이지 않습니다(`pyproject.toml`의 `addopts`가 이미 줍니다). 파이프로 exit code를 잃지 않도록 `; echo EXIT=$?`로 따로 확인합니다.
- 같은 DB를 쓰는 PG 시험은 advisory lock 때문에 한 세션씩 순서대로 실행합니다.
- 단위·harness는 PG 없이 돌립니다. DSN을 닫힌 포트(`127.0.0.1:1`)로 두고 `STOREOS_REQUIRE_PG`를 지웁니다. 센서는 `uv run --frozen --no-sync pytest test/harness`입니다.
- 승인된 평가 DB 시험(`test_feature_eval_*`)은 `storeos_plan71_eval_<이름>` DB를 만들고 `STOREOS_FEATURE_EVAL_DATABASE`와 DSN 3개를 그 DB로 지정한 뒤 파일마다 별도 pytest 세션으로 실행합니다.
- 웹은 `web/`에서 `pnpm exec vitest run <파일>`, `pnpm --dir web run typecheck`, `pnpm run lint`, `node scripts/build-font-subsets.mjs --check`입니다. OpenAPI 타입은 `uv run --frozen --no-sync python scripts/tools/generate_openapi_types.py`로 재생성하고 `--check`로 확인합니다(`pnpm api:check`는 시스템 python을 써서 거짓 차이를 보고합니다).
- 키 값은 문서에 적지 않습니다. 사용하는 환경 변수 이름은 `LANGSMITH_API_KEY`, `LANGSMITH_ENDPOINT`, `LANGSMITH_WORKSPACE_ID`, `OPENAI_API_KEY`, `BIZINFO_CRTFC_KEY`, `LAW_OC`, `DATA_GO_KR_API_KEY`이고, 메인 저장소의 `.env`에 사용자가 넣습니다. 라이브 확인은 [run_with_main_env.py.txt](runs/tools/run_with_main_env.py.txt)처럼 값을 출력하지 않고 환경에 올리는 방식으로 합니다.

### 8.2 병렬 흐름과 병합

- 흐름 시작: 후보를 고정(`freeze_candidate.py`)하고 W의 복사본을 `p71-<이름>` 트리로 만듭니다. 도구 3개를 [runs/tools/](runs/tools/)에 `.py.txt`로 보존했습니다: `freeze_candidate.py.txt`(후보 manifest 생성), `merge_stream.py.txt`(스냅샷과 3-way 병합), `run_with_main_env.py.txt`.
- 병합: 통합 담당 한 명이 W에서 합니다. `docs/`는 병합 도구가 옮기지 않으므로 통합 담당이 직접 복사합니다. 생성 파일(`web/lib/api/generated.ts`, 폰트 서브셋)은 병합하지 않고 병합 뒤 재생성합니다.
- 삭제한 파일은 `git rm --cached`로 인덱스에서도 뺍니다. `test_memory_citations_resolve.py`는 `git ls-files -z`를 읽으므로, 인덱스에 남은 삭제 파일이 있으면 `FileNotFoundError`로 실패합니다. 새 파일은 `git add`가 필요합니다.
- 이미 있는 migration 파일은 고치지 않습니다. 예외는 이번 세션에서 만든 배포 전 파일 0287, 0291, 0293입니다. 세 파일 모두 보안 검토 결과를 반영하려고 본문을 직접 고쳤습니다. 따라서 이전 본문을 이미 적용한 개발 DB는 checksum 불일치로 migration이 멈추므로, 그런 DB는 새로 만들거나 해당 기록을 지운 뒤 다시 적용합니다. 현재 마지막 번호는 0293입니다(2026-10-12). 흐름에 배정했지만 쓰지 않은 번호(0258~0272, 0274, 0281, 0283, 0286, 0288, 0289 등)는 비어 있습니다. 새 SQL은 0294부터 새 파일로 만듭니다.
- 병합 뒤에는 보안에 민감한 변경(RLS 정책, SECURITY DEFINER 함수, 권한)을 따로 검토합니다. m31에서 이 검토로 0287의 권한 결함을 찾았습니다.
- `commit`, `push`, 배포는 사용자가 요청할 때만 합니다.

## 9. 주의할 함정

- 서로 다른 후보의 통과를 합산하지 않습니다. 후보를 바꾸면 영향받는 증거를 다시 얻습니다.
- `test/harness/test_security_gate_scope.py`의 기준선 상수(`_BASELINE_FILE_COUNT`, `_BASELINE_TEST_COUNT`)는 여러 흐름이 바꿨으므로 병합 뒤 `_contributors()`로 다시 잽니다.
- `docs/release/plan68/acceptance-matrix.json`은 `test_plan68_verification_inventory`가 읽는 정본입니다. 다른 흐름이 시험 이름을 바꾸면 node id 존재 여부를 다시 확인합니다.
- `[surface]` 키는 7개입니다(`hq`, `labor`, `monitoring`, `forecast`, `franchise`, `social`, `location`). 같은 이름의 정적 라우트를 새로 만들면 남은 표면이 도달 불가가 됩니다. `web/lib/surfaces.test.ts`의 섀도잉 센서가 막습니다.
- 옛 직원 연락 행(`manager_vacancy_contact_*`)이 DB에 남아 있으면 승인 처리·발송 인가·run 큐가 닫힌 채로 거부합니다. 옛 승인의 reject만 가능합니다.
- `MANAGER_AGENT_ENABLED`를 끄면 옛 경로로 돌아가지 않고 매니저 runtime을 조립하지 않습니다. 시연 환경(`scripts/dev/run_manager_demo.py`)은 이 값을 켭니다.
- AGENTS.md와 CLAUDE.md를 합친 크기는 20,000 bytes 이하여야 합니다(`test/harness/test_agent_docs_routing.py`). 설명이 길어지면 이 문서나 `docs/agents/`로 내립니다.
- 지원사업 표(`grant_dossier_*` 등)와 새 확인 표의 매장 반환·파기 분류는 아직 정하지 않았습니다.
- 공유 PG 서버(`max_locks_per_transaction` 64)에서 여러 흐름이 동시에 스키마를 지우고 다시 만들면 fixture 준비 단계에서 `psycopg.errors.OutOfMemory: out of shared memory`가 납니다. 이 오류는 시험 결함이 아닙니다. 부하가 줄었을 때 그 파일만 다시 실행합니다. 서버 설정은 바꾸지 않습니다.
- 흐름 작업 트리는 W HEAD에서 만든 git 작업 트리라 인덱스에 지워진 파일이 남습니다. 그래서 작업 트리에서는 `test_memory_citations_resolve.py` 5건이 `FileNotFoundError`로 실패합니다. W에서는 통과합니다.
- 서로 다른 모듈이 session 범위 `pg_migrated`를 덮어쓰는 시험 파일 둘을 한 pytest 세션에 넣으면 DB 점유 가드가 발화합니다. 평가 DB 시험은 파일마다 따로 실행합니다.
- 일반 웹 Playwright를 dev 서버를 새로 띄워 실행하면, 처음 컴파일하는 화면에서 Turbopack 오류와 함께 이동이 늦어질 수 있습니다(5.3절). 실패가 나면 같은 spec을 반복 실행해 재현되는지 확인합니다.
- dev 서버를 띄운 뒤에는 `web/.next/dev/types/validator.ts`와 `routes.d.ts`가 지운 route를 가리켜 `tsc`가 실패할 수 있습니다. 두 파일을 지우고 다시 실행합니다.
- 백엔드 DTO에 필드를 더하면 `web/lib/contract-coverage.test.ts`가 미표시 필드 수를 셉니다. 예산을 올리지 말고 화면이 읽게 하거나, 의도된 미표시라면 사유를 주석으로 남깁니다.

## 10. 문서 위치

| 내용 | 위치 |
|---|---|
| 이 인계와 통합 기록 | 이 문서, [m6~m15 병합 기록](runs/p71-parallel-merge-m6-m15-20261010.md) |
| 흐름별 보고서 | [stream-reports/](stream-reports/) |
| 사용자 결정 | [decisions/](decisions/) |
| 제거 manifest와 C09 결정 | [c09/](c09/) |
| 연동 백로그 | [backlog/](backlog/) |
| 후보 manifest, 라이브 확인 기록, 통합 도구 | [runs/](runs/) |
| 기능 A단계 조사 | [astage/](astage/) |
| PLAN70 Phase 8 사전 검토 | `docs/release/plan70/phase8-manifests/` |
| 실행 대장 | [implementation-status.json](implementation-status.json) |
