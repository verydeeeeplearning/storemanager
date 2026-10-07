# HQ 구현 착수 지점 — PLAN_66 보강 이후

2026-09-10 **첫 HQ 구현에 착수하기 전의 매핑**을 보존한 문서다. 아래 “기존 연결의 공백”과 “첫 구현 묶음”은 당시 출발점이다. 현재 첫 수기 작성·검토·v1 발행은 실제 브라우저/DB로 검증했고, 수신함 UI는 통합했다. 최신 범위는 [HQ·지원 검증 기록](hq-support-verification-20260910.md)과 [구현 상태 원장](implementation-status.json)을 따른다. 정본은 PLAN_66 §6.9, `src/domain/interfaces/ports/work_plan.py`, PLAN_61의 상속·버전 계약이다.

## 기존 연결의 공백

| 단계 | 재사용할 코드 | 필요한 연결 |
|---|---|---|
| 수기 작성 | WorkPlan, OperationItemDefinition | 저장되는 초안, 작성·검토 API/화면 |
| 발행 | distribute_declaration (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원), PostgresStandardsWriter | 첫 버전 발행, 단일 트랜잭션, 본문 digest 충돌 검사, 제품 caller |
| 매장 적용 | resolve_work_plan, PostgresWorkPlanRepository | 본사/매장 층위와 override를 보여주는 preview |
| 수신·도달 | declaration_distributions 및 targets | 본사/매장 수신함, 직원 권한과 실제 확인자 기록 |
| 수행 | 기존 operation session API | 본사 선언을 기준으로 세션 생성·버전 고정 |
| 개정 | flag_revised_standards, cancel_open_sessions | 영향 검토, 기존 기준 유지/취소·대체 관계, reason_ref 저장 |

기존 `operation_sessions.py`의 create_template는 매장 템플릿을 바로 저장한다. 이 화면에 폼만 추가하면 본사 선언 작성·검토·발행을 대체하지 못한다. `operation_templates`의 발효일이 적용을 결정하므로 초안을 그 표에 바로 저장하지 않는다.

## 첫 구현 묶음

본사 수기 초안 → 같은 DTO의 검토 preview → 빈 tenant의 브랜드 버전 1 발행 → 두 매장의 저장 버전/digest·유효 기준 조회를 먼저 연결한다. 항목 이름·역할·기한·증빙·필수 여부·개인정보 분류·기준 문장은 기존 도메인 검증을 사용한다.

발행은 tenant/업무 종류 잠금 아래 선언 저장·배포 기록·세션 처리 전체가 한 DB 트랜잭션을 사용해야 한다. 현재 use case의 팩토리별 트랜잭션을 그대로 조립하면 중간 실패에서 선언만 발효할 수 있다. base version·검토한 본문 digest·발효 시각을 함께 검증한다.

브랜드 기준은 전 매장 상속이며 수신 목록은 통지 대상이다. 매장 기준이 있으면 그 기준이 우선한다. 기존 업종 기본값도 매장 선언이므로 preview에 이 우선순위를 드러낸다. 부분 매장 적용 모델을 임의로 새로 만들지 않는다.

새 API/초안 어댑터·마이그레이션, composition 등록, `/ops/standards` 작성·검토 표면과 BFF가 필요하다. 기존 직원 세션의 매장 전용 템플릿 조회는 뒤이어 선언 resolver와 pinned version을 수용하도록 연결한다.

## 검증 순서

1. 실제 PostgreSQL HTTP: 본사 초안 작성→발행→두 매장 조회. 매장/tenant 경계, 같은 키 재전송·다른 본문 충돌, 예약 발효, 중간 실패 전체 롤백을 검증한다.
2. HQ-02 수신함과 mark_reached를 연결한다. 도달과 실제 업무 수행은 별도 상태이며 직원 확인자 근거가 필요하다.
3. HQ-03의 keep은 이전 snapshot을 유지한다. switch는 취소·새 세션 관계와 영향 목록, reason_ref를 저장한다.
4. HQ-04 브라우저 흐름은 계정·매장만 준비하고 초안부터 두 직원 수행까지 UI로 진행한다. 기존 API 선행 생성 E2E를 이 인수 증거로 사용하지 않는다.

독립 매핑 과정에서 테스트를 실행하거나 파일을 구현하지 않았다. 위 수직 흐름은 HQ-01~04 전체를 한 번에 완료했다는 주장으로 사용하지 않는다.

## 다음 세션 연결에서 확인한 구체적 제약

아래는 HQ02 수신함 통합 직후 확인한 구현 출발점이다. 2026-09-10 현재 1·2·4·6의 첫 세션 연결을 구현했고 3의 기존 중복 키에서 다른 선언을 성공으로 재전송하던 동작도 거절하도록 고쳤다. 최신 구현·실패·제한은 [세션 연결 검증 기록](hq03-runtime-verification-20260910.md)을 따른다. 현재 기준 GET·웹 caller, 5의 keep/switch 관계와 두 직원 수행 검증은 남아 있다. 후속 검토에서 확인한 depends_on 실행 순서 결함은 별도 수리 중이다.

1. `src/infrastructure/api/operation_sessions.py`의 `_load_template`는 실제 매장 ID로 템플릿을 찾는다. `schedule_session`도 이 경로를 호출하므로 nullable store scope인 본사 선언을 그대로 소비하지 못한다. 선언 resolver로 **해당 매장과 시각에 실제 유효한 기준**을 찾고, 그 선언의 ID/version/SHA를 그대로 고정해야 한다.
2. `OperationSession.schedule`은 `OperationTemplate.store_id`를 세션 매장으로 복사한다. 브랜드 선언의 매장 ID를 임의로 바꿔 기존 OperationTemplate로 재계산하면 canonical hash가 달라진다. WorkPlan과 기존 OperationTemplate가 함께 만족하는 읽기 계약과 별도의 실행 매장 입력을 검토한다. WorkPlan이 이미 operation_session의 항목 타입을 가져오므로 반대 방향의 직접 import는 순환 의존이 된다. `operation_kind`의 문자열/Enum 정규화도 명시해야 한다.
3. DB 마이그레이션 `0097_work_plan_scope.sql`은 세션→템플릿 FK에서 store ID를 이미 제거했다. **이 FK를 또 만드는 작업은 필요하지 않다.** 반면 `0062`의 세션 유일성 및 현재 도메인/API의 중복 키는 template ID를 포함하지 않는다. 브랜드 v1과 매장 override v1을 같은 매장/업무/운영일에 대체할 때 충돌한다. SQL·도메인·기존 재전송 계약을 함께 검토하고, 명시적인 switch 없이 진행 중 세션이 바뀌거나 중복 활성 세션이 생기지 않게 해야 한다.
4. `_template_snapshot`와 세션 항목 매핑은 WorkPlan의 기준 본문·항목 의존성·추가 옵션을 모두 보존하지 않는다. 발행한 본문과 실제 직원이 수행할 때 읽는 본문이 일치하도록 snapshot 저장과 읽기 DTO를 함께 바꾼다. 이전 snapshot은 기존 형식으로 읽을 수 있어야 한다.
5. `src/infrastructure/persistence/operation_session_versions.py`의 기존 취소 어댑터는 `reason_ref`를 인자로 받지만 취소 사유와 대체 세션 관계를 저장하지 않는다. 기존 세션 ID/version·유효 기준 SHA·실행 매장 목록을 검토 결과에 고정하고, 동일 트랜잭션에서 취소/새 세션/관계/사유를 기록해야 한다. 검토 이후 진행·제출·권한 회수가 발생하면 오래된 영향 목록으로 실행하지 않는다.
6. HQ02의 배포 후 item/gate 추가 차단은 **배포가 존재하는 선언**을 보호한다. 배포 없이 세션에 바로 고정된 과거 매장 선언도 변경 불가해야 하므로, HQ03은 실행 pin과 본문 확정 경계를 별도로 검증한다. 이미 발행된 내용을 수정하지 않고 새 version으로 돌아가는 원칙을 유지한다.

첫 검증은 브랜드 v1 기반 두 매장 세션이 서로 다른 실제 매장/담당자를 가지면서 동일한 선언 SHA를 고정하는 경우다. 이후 매장 override v1 ↔ 브랜드 v1, keep/switch, 예약 시각, 이미 제출한 항목, 영향 검토 뒤 늦은 제출·담당자 이동·동시 switch를 순서대로 검증한다. HQ04의 전체 웹 인수에서는 이 세션을 API seed로 넣지 않고 실제 화면에서 생성·배정·수행한다.
