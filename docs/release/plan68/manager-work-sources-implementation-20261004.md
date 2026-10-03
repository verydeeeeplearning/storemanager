# PLAN68 세 업무의 실제 자료·도구 연결 — 2026-10-04

Muse 시각 설계와 3D 마이파이소 방향은 DESIGN/PLAN68B에 반영돼 있다. 이번 구현은 그 화면에서 사용할 판단의 기반인 근무·마진·지원사업의 **실제 자료 조회 경로**다. 전체 48개 작업과 SMB/PLUS·Seamless·LOCAL/PILOT/EXPAND 목표를 유지하며, 새 화면과 실제 message consumer는 아직 인수하지 않았다.

## 구현 범위

- stdlib workload catalog로 F03→peo01, F05→mon02, F06→mon03의 업무 소유권과 네 도구를 고정했다. mgr01 catalog는 manager_intake/confidential/R2, typed_model/bounded_inner_agent staged 상태다. outer_graph와 실제 run admission은 아직 닫혀 있다. [현재 실행 결속](capability-routing-contract.md)을 따른다.
- Postgres source reader가 tenant/store·on-behalf caller·owner/admin/manager·현재 membership·기능 entitlement를 검증한다. 기간이 필요한 업무에서 명시한 날짜가 없으면 unknown/input:date로 반환하며 오늘로 대체하지 않는다. actor가 쓸 수 있는 연결과 기존 tenant session을 재사용한다.
- 근무는 해당 매장의 cycle·정확한 current draft version·최신 직원 응답의 수/버전 합계/수정 시각을 읽는다. 직원 ID·개인 가능 시간·개인 사유를 반환하지 않는다. 기존 peo01 확정/preparation 경로는 소유권을 유지한다.
- 마진은 기존 PostgresFinanceService.margins의 정본 계산을 재사용한다. 자료·완전성·계산 범위·금지 주장과 source watermark/수집 시각/신선도를 보존한다. 숫자가 없으면 unknown, 오래되거나 미래인 관측은 stale이다. margin_snapshots 등 인간 기록을 작성하지 않는다. 관측 hash에는 tenant/store와 실제 provenance가 포함된다.
- 지원사업은 명시한 수집원 health와 현재 tenant/global 공고 수·해당 매장 dossier 상태를 읽는다. 수집원 누락은 unknown, 중단/미래 시각은 stale, 정상 수집 후 공고 0은 별도 결과다. 적격은 not_evaluated이며 기존 mon03 수집·매칭·dossier를 복제하지 않는다.
- `manager_schedule_context`, `manager_margin_evidence`, `manager_grant_context`는 read/R0이고 `manager_margin_compute`는 정본 계산의 domain/R2 projection이다. 인자는 빈 closed object이며 feature/store/date는 frozen identity가 공급한다. 실행기는 mgr01·동일 identity·feature·kernel 실행 결정을 확인하고 sanitized 관측만 반환한다. 후보 계획/Decision authority나 효과 성공은 반환하지 않는다.
- actual app_factory로 만든 source 한 개를 canonical registry와 execution에 같이 주입했다. 연결 또는 opt-in flag가 없으면 새 도구를 광고하지 않는다. 다른 run-producing 호출자는 source를 명시 공급하거나 None으로 닫아야 한다. mgr01 runtime profile/actual producer를 아직 만들지 않았다.

## 검증과 한계

- 주입 연결만 있고 환경 DSN이 없는 경로에서 광고가 빈 목록이 되는 반례를 RED로 확인하고 동일 source 객체의 네 도구 광고/실행 연결을 GREEN으로 만들었다.
- 오래된 실제 매출/원가 자료가 complete로 표시되던 반례를 RED로 확인했다. 같은 금액에 수집 시각을 갱신하면 stale→complete와 관측 hash 변경이 발생하는 PG 회귀를 추가했다.
- 실제 synthetic PG의 새 source 및 기존 finance/schedule/grant entitlement 묶음: **38 passed, 0 failed, 0 skipped**, session91196 terminal0. [XML](evidence/manager-work-sources-pg-final.xml). 앞선 묶음의 fixture count 행 접근 KeyError는 이름 기반 접근으로 수정하고 같은 전체 묶음을 재실행했다.
- 도구·capability·실 composition·기존 authorization 회귀: **86 passed, 0 failed, 0 skipped**, session99667 terminal0. [XML](evidence/manager-work-tools-unit-final.xml). 기존 pool shutdown 경고가 있었지만 process는 exit0으로 종료했다.
- Ruff source/변경 test 통과, format618파일 통과, mypy668파일 통과. OpenAPI TypeScript 계약은 current이며 이번 증분은 web 파일을 바꾸지 않았다. 이전 UI E2E를 새 Muse 화면 인수로 세지 않는다.
- 독립 리뷰: architecture CLEAR / security APPROVE, source/tool 범위 issue0. 전체 mgr01 producer/consumer/outer_graph readiness는 WATCH다. [검토](evidence/manager-work-sources-independent-review.md).
- 넓은 harness·기존 모델/privacy/runtime 묶음: **729 passed, 8 failed, 2 skipped**, session70477 terminal1. 한 실패는 SPEC의 staged 설명이 decision mode 값 안에 들어간 문서 오류였다. 설명은 아래 문단에 유지하고 표의 enum 값만 바로잡았다. 나머지 7개는 기존에 삭제된 고객 문서를 참조하는 실패이며 복원하거나 검사에서 제외하지 않았다. [XML](evidence/manager-work-source-harness.xml).
- 최종 SPEC/catalog·architecture·생태계·security scope·새 도구/DI 경계: **48 passed, 0 failed, 0 skipped**, session51268 terminal0. 위 자체 문서 오류가 해소됐음을 검증했다. [XML](evidence/manager-work-sources-final-boundary.xml). 테스트 묶음이 겹치므로 숫자를 합산하지 않는다.
- 전체 `verify:full`은 기존 문서/tmp 생성기의 lint182건에서 중단했다. 후속 전체 backend/web/build/security 단계는 실행되지 않았고 전체 gate가 통과했다고 기록하지 않는다. [로그](evidence/manager-work-source-full-gate.log).

최종 source hash와 별도 harness 결과는 [증거 snapshot](evidence/manager-work-sources-candidate.json)을 따른다. 외부 모델·실제 고객·외부 메시지·배포는 호출하지 않았다. 기존 사용자 변경 및 종료한 고객 문서 삭제를 보존한다.

모든 pytest/검증 handle은 종료했다. 후속 PG는 전용 synthetic `storeos-plan68-db-20261003`/127.0.0.1:55468만 사용하고 fixture DROP/TRUNCATE 때문에 직렬 실행한다. UI 연구 갤러리의 8796 helper는 별도 산출물로 유지한다.

## 이어갈 구현

현재 staged 계약에 맞는 실제 runtime artifact/profile·active sensor·graph selector를 공급한다. 현재 message/generation/input snapshot의 actual run producer와 lease consumer를 기존 LangGraph runtime에 연결하고, validated model candidate를 정본 private draft/preview/initial Decision/publication writer에 저장한다. current source/authority/privacy preparation과 hard-exit/restart 회복을 실제 production caller까지 인수한 뒤 intake를 판단한다.

그 뒤 책임/wakeup·새 사실·승인·중지·완료·선제 보고·개선·Muse UI/3D MyPAISO·voice와 전체 확장 인수를 이어간다. GCP·시크릿·Kakao·LAB 보류 및 LOCAL/PILOT/EXPAND 미완 상태는 유지한다. 이번 부분 구현을 K04나 전체 계획 완료로 올리지 않으며 native goal은 ACTIVE다.
