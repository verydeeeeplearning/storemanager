# 전체 기능 기획 원문 대응표

작성일: 2026-10-10

[제품화 계획](adlc-engine-product-completion-20261010.md)의 71개 검토 단위에 기존 제품 기능·모듈·계획 작업·화면을 연결합니다. 기존 ID는 유지합니다. 관리번호 view-*는 이 문서 안의 탐색 키이며 새로운 capability나 구현 작업 번호가 아닙니다.

원문 대응 165개는 아래 제품·모듈·계획 작업·화면 표의 집계입니다. PLAN67 공개 체험은 별도 소유 기능으로 71개 검토 단위에 포함하며, 165개 기계 추출 집계에는 포함하지 않습니다.

| 원문 묶음 | 항목 수 | 해석 |
|---|---:|---|
| 핵심 사용자 업무 F01~F10 | 10 | 제품 포트폴리오 |
| SPEC 모듈 | 16 | 기능 구성 요소; F와 중복 |
| SMB / PLUS | 12 / 5 | 확장 목표; 상세 기능과 중복 |
| PLAN66 | 45 | 상용화·기반·인수 작업 |
| PLAN68 | 49 | 매니저 기반·경험·검증 작업; PLAN70의 최신 구조 우선 |
| PLAN69 | 12 | 국내 업무 패키지 작업 |
| 기존 공통 화면 | 16 | 기능의 진입/조회 표면; 옛 경로 재생성 요구가 아님 |
| R68 / SEAM | 21 / 8 | 요구와 통합 인수 |
| 글로벌 / 국내 연동 후보 | 17 / 12 | 후보 등록 항목; 독립 지원 연동 수가 아님 |

위 수를 더해 고유 기능 수나 구현률로 표시하지 않습니다. PLAN66 기록 시점은 2026-09-11T13:57:44.087321+09:00, PLAN68은 2026-10-06T13:38:31.360188+00:00입니다. legacy status는 그 시점의 과제 기록입니다. 현재 후보와 전체 제품의 검증 결과가 아닙니다.

## 핵심 업무

| 기존 ID | 기능·작업 | 문서 위치 | 기록 상태 | 대응 관리번호 |
|---|---|---|---|---|
| F01 | 통합 예외 브리핑·위임 정책 | [원문](<../../docs/specs/내가게매니저_Agentic_기능_사용자경험_상세기획_v1.0.md>) 433행 | 기획 범위·현재 후보 별도 확인 | view-001, view-014 |
| F02 | 오픈·마감 운영관제 | [원문](<../../docs/specs/내가게매니저_Agentic_기능_사용자경험_상세기획_v1.0.md>) 434행 | 기획 범위·현재 후보 별도 확인 | view-015, view-016, view-022 |
| F03 | 근무표·결원 코디네이터 | [원문](<../../docs/specs/내가게매니저_Agentic_기능_사용자경험_상세기획_v1.0.md>) 435행 | 기획 범위·현재 후보 별도 확인 | view-018, view-019, view-022, view-033 |
| F04 | 출퇴근·급여 준비 클로저 | [원문](<../../docs/specs/내가게매니저_Agentic_기능_사용자경험_상세기획_v1.0.md>) 436행 | 기획 범위·현재 후보 별도 확인 | view-020, view-021 |
| F05 | 일일 정산·마진 가드 | [원문](<../../docs/specs/내가게매니저_Agentic_기능_사용자경험_상세기획_v1.0.md>) 437행 | 기획 범위·현재 후보 별도 확인 | view-024, view-025 |
| F06 | 지원사업·행정 dossier 매니저 | [원문](<../../docs/specs/내가게매니저_Agentic_기능_사용자경험_상세기획_v1.0.md>) 438행 | 기획 범위·현재 후보 별도 확인 | view-030, view-031 |
| F07 | 재고·발주 코디네이터 | [원문](<../../docs/specs/내가게매니저_Agentic_기능_사용자경험_상세기획_v1.0.md>) 439행 | 기획 범위·현재 후보 별도 확인 | view-032, view-033, view-034 |
| F08 | 고객 문의·불만 회복 매니저 | [원문](<../../docs/specs/내가게매니저_Agentic_기능_사용자경험_상세기획_v1.0.md>) 440행 | 기획 범위·현재 후보 별도 확인 | view-035, view-037 |
| F09 | 매장 Incident Commander | [원문](<../../docs/specs/내가게매니저_Agentic_기능_사용자경험_상세기획_v1.0.md>) 441행 | 기획 범위·현재 후보 별도 확인 | view-017 |
| F10 | 한산 시간 매출·캠페인 운영자 | [원문](<../../docs/specs/내가게매니저_Agentic_기능_사용자경험_상세기획_v1.0.md>) 442행 | 기획 범위·현재 후보 별도 확인 | view-033, view-038, view-040 |

## SPEC 모듈

| 기존 ID | 기능·작업 | 문서 위치 | 기록 상태 | 대응 관리번호 |
|---|---|---|---|---|
| EXE-01 | 매뉴얼 디지털화 + 사진 인증 | [원문](<../../docs/specs/내가게매니저_제품SPEC_v1.0.md>) 1229행 | 기획 범위·현재 후보 별도 확인 | view-015, view-016, view-045 |
| MON-03 | 지원금 헌터 | [원문](<../../docs/specs/내가게매니저_제품SPEC_v1.0.md>) 1111행 | 기획 범위·현재 후보 별도 확인 | view-030, view-031 |
| PEO-01 | AI 스케줄러 | [원문](<../../docs/specs/내가게매니저_제품SPEC_v1.0.md>) 1040행 | 기획 범위·현재 후보 별도 확인 | view-018 |
| MON-02 | 직접 원재료비 기준 상품 마진 | [원문](<../../docs/specs/내가게매니저_제품SPEC_v1.0.md>) 1110행 | 기획 범위·현재 후보 별도 확인 | view-025, view-028 |
| PEO-02 | 출퇴근·근태 (PLAN_35) | [원문](<../../docs/specs/내가게매니저_제품SPEC_v1.0.md>) 1041행 | 기획 범위·현재 후보 별도 확인 | view-015, view-020 |
| PEO-03 | 직원 관리 앱 | [원문](<../../docs/specs/내가게매니저_제품SPEC_v1.0.md>) 1042행 | 기획 범위·현재 후보 별도 확인 | view-022 |
| LAB-01 | 노무 계산기 (PLAN_36, W0.5 게이트) | [원문](<../../docs/specs/내가게매니저_제품SPEC_v1.0.md>) 1043행 | 기획 범위·현재 후보 별도 확인 | view-021 |
| MON-01 | 세무 보조 | [원문](<../../docs/specs/내가게매니저_제품SPEC_v1.0.md>) 1109행 | 기획 범위·현재 후보 별도 확인 | view-027, view-028 |
| GRO-01 | 리뷰 자동화 | [원문](<../../docs/specs/내가게매니저_제품SPEC_v1.0.md>) 1165행 | 기획 범위·현재 후보 별도 확인 | view-037 |
| GRO-02 | SNS 콘텐츠 | [원문](<../../docs/specs/내가게매니저_제품SPEC_v1.0.md>) 1166행 | 기획 범위·현재 후보 별도 확인 | view-039 |
| GRO-03 | 단골 캠페인 preview | [원문](<../../docs/specs/내가게매니저_제품SPEC_v1.0.md>) 1167행 | 기획 범위·현재 후보 별도 확인 | view-038 |
| INT-01 | 지점 모니터링 | [원문](<../../docs/specs/내가게매니저_제품SPEC_v1.0.md>) 1196행 | 기획 범위·현재 후보 별도 확인 | view-014, view-044 |
| INT-02 | POS 수요·인력 예측 | [원문](<../../docs/specs/내가게매니저_제품SPEC_v1.0.md>) 1197행 | 기획 범위·현재 후보 별도 확인 | view-033 |
| INT-03 | 상권 분석 + 로드맵 | [원문](<../../docs/specs/내가게매니저_제품SPEC_v1.0.md>) 1198행 | 기획 범위·현재 후보 별도 확인 | view-042, view-043 |
| EXE-02 | 발주 추천 | [원문](<../../docs/specs/내가게매니저_제품SPEC_v1.0.md>) 1230행 | 기획 범위·현재 후보 별도 확인 | view-034 |
| EXE-03 | 프랜차이즈 로드맵 | [원문](<../../docs/specs/내가게매니저_제품SPEC_v1.0.md>) 1231행 | 기획 범위·현재 후보 별도 확인 | view-043 |

## SMB와 추가 가치

| 기존 ID | 기능·작업 | 문서 위치 | 기록 상태 | 대응 관리번호 |
|---|---|---|---|---|
| SMB-01 | 사업 이해와 자료 연동 | [원문](<../../docs/design/agent-manager-smb-expansion.md>) | unverified | view-049, view-050, view-052, view-053, view-054 |
| SMB-02 | 성장 계획 | [원문](<../../docs/design/agent-manager-smb-expansion.md>) | unverified | view-002, view-041 |
| SMB-03 | 이메일·일정·뉴스 업무 정리 | [원문](<../../docs/design/agent-manager-smb-expansion.md>) | unverified | view-010, view-029 |
| SMB-04 | 광고·콘텐츠·캠페인 | [원문](<../../docs/design/agent-manager-smb-expansion.md>) | unverified | view-039, view-040 |
| SMB-05 | 월간 재무·이상 비용 점검 | [원문](<../../docs/design/agent-manager-smb-expansion.md>) | unverified | view-024, view-026, view-027, view-029 |
| SMB-06 | 선제 제안과 준비 | [원문](<../../docs/design/agent-manager-smb-expansion.md>) | unverified | view-003, view-014, view-030, view-036 |
| SMB-07 | 지속 대화·목표·활동 추적 | [원문](<../../docs/design/agent-manager-smb-expansion.md>) | unverified | view-001, view-002, view-007 |
| SMB-08 | 결과물과 작업 공간 | [원문](<../../docs/design/agent-manager-smb-expansion.md>) | unverified | view-005, view-011, view-027, view-031, view-053, view-054, view-060 |
| SMB-09 | 앱 밖 지속 수행 | [원문](<../../docs/design/agent-manager-smb-expansion.md>) | unverified | view-003, view-004 |
| SMB-10 | 기억·개인화·개선 | [원문](<../../docs/design/agent-manager-smb-expansion.md>) | unverified | view-008, view-009 |
| SMB-11 | 승인·활동·연결 제어 | [원문](<../../docs/design/agent-manager-smb-expansion.md>) | unverified | view-006, view-007, view-049, view-055, view-070 |
| SMB-12 | 스마트폰 대화·음성 접근 | [원문](<../../docs/design/agent-manager-smb-expansion.md>) | unverified | view-012 |
| PLUS-01 | 수익과 현장 여건을 함께 고려 | [원문](<../../docs/design/agent-manager-smb-expansion.md>) | unverified | view-024, view-026, view-032, view-034, view-040, view-041 |
| PLUS-02 | 현장 업무와 사람의 조율 | [원문](<../../docs/design/agent-manager-smb-expansion.md>) | unverified | view-019, view-023, view-029, view-032, view-034, view-035, view-036 |
| PLUS-03 | 본사와 여러 매장 운영 | [원문](<../../docs/design/agent-manager-smb-expansion.md>) | unverified | view-044, view-046 |
| PLUS-04 | 국내 운영 정보 활용 | [원문](<../../docs/design/agent-manager-smb-expansion.md>) | unverified | view-024, view-027, view-030, view-049, view-050, view-051 |
| PLUS-05 | 성과를 확인하는 개선 | [원문](<../../docs/design/agent-manager-smb-expansion.md>) | unverified | view-009, view-037 |

## PLAN66 상용화 작업

| 기존 ID | 기능·작업 | 문서 위치 | 기록 상태 | 대응 관리번호 |
|---|---|---|---|---|
| QA-01 | JUnit nodeid 정규화와 집계를 분리. 매개변수 결과를 순서 독립적으로 합산하고 비통과 증거 보존 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 365행 | complete | view-071 |
| QA-02 | 9관점 발견을 코드 결함·제품 공백·운영 미입증으로 등재. gap 센서와 release claim의 의미 연결 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 366행 | complete | view-071 |
| QA-03 | HQ 인수 시험과 배포/장애/과금 시험을 출시 증거 목록에 연결 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 367행 | pending | view-071 |
| RUN-01 | fresh / completed / approval interrupt / 재개 가능한 일반 pending / 종결해야 할 오류를 명시적으로 분기. 현재 설치본의 durable resume 사용 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 381행 | complete | view-065 |
| RUN-02 | 승인 요청의 durable 존재가 확인되기 전 waiting_approval로 주차하지 않음. staging 실패는 기존 큐에서 재처리되거나 내구 재시도 상태로 표현 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 382행 | complete | view-065 |
| RUN-03 | 정체 탐지·재시도 상한·운영 회복 절차. 오래된 run이 반복 claim되어 다른 매장을 막는지 측정 후 필요한 최소 조정 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 383행 | in_progress | view-065 |
| POS-01 | 숫자 파싱 결과에 정상값/누락/오류를 보존. 비객체 행·NaN/Infinity·bool·범위 초과·금액 정밀도 처리 명시. 행 수와 선언 합계 대사 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 401행 | complete | view-051 |
| POS-02 | 이벤트 ID·발생 시각·연결 범위를 인증하는 버전된 봉투 계약. 안정적인 원천 행 키 정책 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 402행 | in_progress | view-051 |
| POS-03 | 격리/검토 필요 상태와 실제 집계 eligibility 연결. provider/source vocabulary 단일화. 지원 업체·버전별 취소/반품·음수 의미를 D66-02와 연결 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 403행 | in_progress | view-051 |
| POS-04 | 권한 있는 backfill·정정·대사. 원본/정정 관계·이벤트 감사·진행 상태 제공 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 404행 | in_progress | view-051 |
| IAM-01 | 기존 멤버십의 종료·역할 변경 API와 명부 UI. 자기 권한 초과·다른 매장·마지막 관리자 제거 규칙 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 422행 | complete | view-047, view-048 |
| IAM-02 | 기존 JWT·캐시·승인 대기·outbox에서 현재 소속 재검증을 관통. user-scope 로그인/토큰 갱신 시 `subject`로 DB의 단일·명확한 active 멤버십을 provider claim에 동기화하고 `requiresTokenRefresh`를 반환한다. 역할 변경 writer는 같은 grant를 가리키는 `users` claim projection만 갱신하며 tenant↔store 자동 변환은 하지 않는다 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 423행 | in_progress | view-048, view-068 |
| IAM-03 | Owner=tenant 전 매장, 매장 지정=매니저/직원, Group·가게 양도 보류라는 확정 계약을 허용 매장 표·시험에 반영. 마지막 관리자 보호와 초대 범위 확인 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 424행 | complete | view-048 |
| BIL-01 | 유료 기능 목록과 서버 enforcement 연결. 역할/tenant/store 권한과 별개로 결제 자격·유예·보존 조회 정책 평가 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 440행 | complete | view-056 |
| BIL-02 | 등록·재등록·교체·취소의 revision/operation 전이. 외부 호출 전 작업 식별·현재 버전 기록, 응답 후 조건부 확정 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 441행 | complete | view-056 |
| BIL-03 | 기존 PaymentGatewayPort를 확장해 최초·반복 charge와 결과 조회/대사를 구현. 청구 의도·기준 revision·주기·provider 참조를 durable 기록 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 442행 | in_progress | view-057 |
| BIL-04 | 계약 단가·매장 수 산정 기준·유효기간·해지/폐점 효력일·부가세/청구서·유예·환불/크레딧의 합의된 정책 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 443행 | in_progress | view-057 |
| BUD-01 | tenant·KST 월 단위 예약/정산 경계. 여러 매장 run·대화·포함하기로 한 인입 비용에 같은 admission 적용 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 463행 | complete | view-066 |
| BUD-02 | runless 응답 비용의 사전 durable 기록과 정산 재시도/대사. 응답 후 DB 실패를 잃지 않음 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 464행 | complete | view-066 |
| BUD-03 | 예산 추정 원장과 실제 비용·수금·도입/지원 노동 원가를 구분해 계약별 원가표 구성 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 465행 | in_progress | view-066 |
| DEP-01 | bootstrap과 Terraform 자원 소유권·최초 이미지·런타임 manifest 공급 순서 정의 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 483행 | in_progress | view-069 |
| DEP-02 | API·worker·필수 Job을 같은 실행 bundle/digest·SERVICE_VERSION·manifest로 후보 배포. Scheduler와 tick smoke는 worker URL | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 484행 | in_progress | view-069 |
| DEP-03 | 웹 후보→승격→활성 확인의 실패/취소 finalizer. 기존 트래픽 상태 복원 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 485행 | in_progress | view-069 |
| DEP-04 | 외부 필수 서비스·인증 전환·Secret 회전·권한·배포 변수의 실제 가용성 증거 수집 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 486행 | pending | view-069 |
| OBS-01 | 자체 호스팅 project key 공급 계약을 Terraform·bootstrap·Secret allowlist·런북에 일관 반영 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 506행 | in_progress | view-067 |
| OBS-02 | OSS 버전·image digest·web/worker·DB·분석 저장소·queue·object storage·네트워크·초기 프로젝트를 배포 선언으로 구성 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 507행 | in_progress | view-067 |
| OBS-03 | 합성 trace를 보내 실제 프로젝트 조회까지 확인하는 후보 검증과 실패 관측 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 508행 | in_progress | view-067 |
| OBS-04 | 키 회전·retention·권한·자체 스택 백업·업그레이드·장애 런북 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 509행 | in_progress | view-067 |
| HQ-01 | 기존 WorkPlan/템플릿을 쓰는 본사 저작·초안·검토·version 생성 화면/API. 매장 override와 유효 기준 preview | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 525행 | in_progress | view-045 |
| HQ-02 | 배포·수신·도달·개정 재검토 경로 연결. 적용 범위와 수신 목록을 명확히 구분 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 526행 | in_progress | view-045, view-053 |
| HQ-03 | 세션 생성·담당 배정·진행 중 버전 keep/switch·매장 예외·새 버전 복귀를 운영 가능한 흐름으로 제공 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 527행 | in_progress | view-046 |
| HQ-04 | HQ 작성→두 매장 별도 직원 수신/수행→HQ 결과·미도달·재검토까지 웹 관통 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 528행 | in_progress | view-046 |
| IMP-01 | 연결별 상태·자격증명 ref·원천 계약 버전·연결 검증·회전 상태를 안전한 관리 경로로 제공 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 548행 | pending | view-049 |
| IMP-02 | 매장·직원·메뉴·원가·POS alias의 검증 가능한 import preview와 mapping version | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 549행 | pending | view-050 |
| IMP-03 | 승인된 import의 제한된 배치 실행·진행·부분 실패·재실행·취소·대사 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 550행 | pending | view-050 |
| IMP-04 | 지원 커넥터·수기/제안/자동 실행 수준의 제품 표시와 도입 인계서 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 551행 | pending | view-049, view-052 |
| SUP-01 | /support의 실제 수신 역할·보여주는 목적지·문의 본문·상태·사건번호 정합성 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 592행 | in_progress | view-058 |
| SUP-02 | 접수→배정→답변→고객 확인→종결 또는 검증 가능한 외부 지원 연동 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 593행 | in_progress | view-058 |
| SUP-03 | 고객사 운영 인계서·서비스 중단/재개·정체 작업 조사·제한된 운영 회복 절차 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 594행 | in_progress | view-059 |
| GOV-01 | 승인된 문안 version과 동의 사건 이력. 현재 상태 projection과 불변 변경 사건 구분 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 612행 | in_progress | view-048, view-068 |
| GOV-02 | 매장/tenant별 데이터 목록·반출·인계·부분 이탈의 권한 있는 요청 흐름 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 613행 | in_progress | view-060 |
| GOV-03 | 보존 예외·법적 보존·원본/파생/색인/트레이스/백업의 파기·복원 후 재삭제 조정 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 614행 | in_progress | view-061 |
| REL-01 | 동일 후보 버전의 실제 배포·다역할·다매장·원천 인입·승인·과금·지원·관측 리허설과 파일럿 규모 사전 부하 측정 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 646행 | pending | view-071 |
| REL-02 | 격리 환경에서 SQL·KP·Langfuse·object 자료·키 참조·run 버전의 복원 리허설 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 647행 | pending | view-071 |
| REL-03 | 본사 1곳·대표 매장 2~3곳 유료 파일럿 운영 후 반복 도입·공통 업그레이드·정식 확대 판정 | [원문](<../../docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md>) 648행 | pending | view-071 |

## PLAN68 기반·경험·검증 작업

| 기존 ID | 기능·작업 | 문서 위치 | 기록 상태 | 대응 관리번호 |
|---|---|---|---|---|
| P68-C01 | 현재 상태와 근거 기준선 | [원문](<../../docs/plans/PLAN_68_agent_first_manager.md>) 219행 | complete | view-071 |
| P68-C02 | 제품 계약 개정과 결정 대장 | [원문](<../../docs/plans/PLAN_68_agent_first_manager.md>) 231행 | complete | view-071 |
| P68-C03 | 기존 계획과 인수 경계 정리 | [원문](<../../docs/plans/PLAN_68_agent_first_manager.md>) 243행 | in_progress | view-071 |
| P68-C04 | 증거 대사와 구현 인계 | [원문](<../../docs/plans/PLAN_68_agent_first_manager.md>) 254행 | pending | view-071 |
| P68-K01 | — 도메인·포트·이벤트 계약 (M0) | [원문](<../../docs/plans/PLAN_68A_agent_manager_contracts.md>) 321행 | in_progress | view-068 |
| P68-K02 | — 저장·연결·RLS migration (M1) | [원문](<../../docs/plans/PLAN_68A_agent_manager_contracts.md>) 335행 | in_progress | view-068 |
| P68-K03 | — 지속 대화 repository·API·cursor (M1) | [원문](<../../docs/plans/PLAN_68A_agent_manager_contracts.md>) 347행 | in_progress | view-001 |
| P68-K04 | — intent→검토·책임·Case 멱등 접수 (M1) | [원문](<../../docs/plans/PLAN_68A_agent_manager_contracts.md>) 360행 | in_progress | view-001 |
| P68-K05 | — wakeup 원장·next_check 단일 소유 (M2) | [원문](<../../docs/plans/PLAN_68A_agent_manager_contracts.md>) 378행 | in_progress | view-003, view-004 |
| P68-K06 | — due worker atomic claim·중단 복구 (M2) | [원문](<../../docs/plans/PLAN_68A_agent_manager_contracts.md>) 389행 | in_progress | view-003, view-004, view-065 |
| P68-K07 | — source event 정규화·inbox (M2) | [원문](<../../docs/plans/PLAN_68A_agent_manager_contracts.md>) 404행 | in_progress | view-004 |
| P68-K08 | — 동시 지시·우선순위·충돌·CAS (M2) | [원문](<../../docs/plans/PLAN_68A_agent_manager_contracts.md>) 419행 | in_progress | view-006 |
| P68-K09 | — 승인 preview·payload/version 결속 (M3) | [원문](<../../docs/plans/PLAN_68A_agent_manager_contracts.md>) 434행 | in_progress | view-006 |
| P68-K10 | — 중지·재개·인계 (M3) | [원문](<../../docs/plans/PLAN_68A_agent_manager_contracts.md>) 446행 | pending | view-006 |
| P68-K11 | — 증거 투영·완료 권위 (M3) | [원문](<../../docs/plans/PLAN_68A_agent_manager_contracts.md>) 459행 | pending | view-005 |
| P68-K12 | — 선제 보고 집계·인앱 게시 (M4) | [원문](<../../docs/plans/PLAN_68A_agent_manager_contracts.md>) 471행 | pending | view-014 |
| P68-K13 | — 채널 도달·결과 추상화 (M4) | [원문](<../../docs/plans/PLAN_68A_agent_manager_contracts.md>) 483행 | pending | view-014, view-019 |
| P68-K14 | — 유형별 개선 제안·적용·철회·영향 재검토 (M4) | [원문](<../../docs/plans/PLAN_68A_agent_manager_contracts.md>) 495행 | pending | view-009 |
| P68-K15 | — 메모리 privacy·retention·purge (M4) | [원문](<../../docs/plans/PLAN_68A_agent_manager_contracts.md>) 509행 | pending | view-008, view-061 |
| P68-K16 | — 음성 경계·어댑터·예산 (M5) | [원문](<../../docs/plans/PLAN_68A_agent_manager_contracts.md>) 523행 | pending | view-012 |
| P68-K17 | — 관측·예산·평가 통합 (M6) | [원문](<../../docs/plans/PLAN_68A_agent_manager_contracts.md>) 534행 | pending | view-066, view-067 |
| P68-K18 | — 플래그·호환·schema rollback (M6) | [원문](<../../docs/plans/PLAN_68A_agent_manager_contracts.md>) 547행 | pending | view-069 |
| P68-Q01 | 기준선·요구사항·RED·환경 인벤토리 | [원문](<../../docs/plans/PLAN_68C_agent_manager_verification.md>) 162행 | in_progress | view-071 |
| P68-Q02 | 대화 영속·RLS·개인정보·인증·멱등 계약 | [원문](<../../docs/plans/PLAN_68C_agent_manager_verification.md>) 189행 | in_progress | view-001 |
| P68-Q03 | wake·크래시 복구·중복·경합 검증 | [원문](<../../docs/plans/PLAN_68C_agent_manager_verification.md>) 222행 | in_progress | view-004 |
| P68-Q04 | 실제 사용자 여정·근거·승인·직원 이견 | [원문](<../../docs/plans/PLAN_68C_agent_manager_verification.md>) 256행 | pending | view-071 |
| P68-Q05 | 개선 품질·적용·철회 평가 | [원문](<../../docs/plans/PLAN_68C_agent_manager_verification.md>) 312행 | pending | view-009 |
| P68-Q06 | 보존·파기·반환·보고 도달 | [원문](<../../docs/plans/PLAN_68C_agent_manager_verification.md>) 365행 | pending | view-061 |
| P68-Q07 | 음성·모바일·접근성·단절 검증 | [원문](<../../docs/plans/PLAN_68C_agent_manager_verification.md>) 393행 | pending | view-012 |
| P68-Q08 | 성능·예산·관측·readiness | [원문](<../../docs/plans/PLAN_68C_agent_manager_verification.md>) 424행 | pending | view-066 |
| P68-Q09 | 마이그레이션·단계 배포·롤백·진행 업무 | [원문](<../../docs/plans/PLAN_68C_agent_manager_verification.md>) 457행 | pending | view-069 |
| P68-Q10 | 운영 리허설·현장 기준선·파일럿 판정 | [원문](<../../docs/plans/PLAN_68C_agent_manager_verification.md>) 493행 | pending | view-063 |
| P68-U01 | — 화면·상태·개념 계약과 SPEC 차이 확정 | [원문](<../../docs/plans/PLAN_68B_agent_manager_experience.md>) 116행 | verification | view-001 |
| P68-U02 | — 점주 Agent-first 셸과 경로 gate | [원문](<../../docs/plans/PLAN_68B_agent_manager_experience.md>) 126행 | in_progress | view-001 |
| P68-U03 | — 지속 대화·재방문·커서 이력 | [원문](<../../docs/plans/PLAN_68B_agent_manager_experience.md>) 137행 | in_progress | view-001 |
| P68-U04 | — 텍스트 맡김·의도 검토·수정·모호성 | [원문](<../../docs/plans/PLAN_68B_agent_manager_experience.md>) 151행 | in_progress | view-001 |
| P68-U05 | — 업무·지속 책임 상세, 다음 확인, 중지와 인계 | [원문](<../../docs/plans/PLAN_68B_agent_manager_experience.md>) 163행 | in_progress | view-002, view-007 |
| P68-U06 | — 정확한 승인 버전·변경 비교·거절 | [원문](<../../docs/plans/PLAN_68B_agent_manager_experience.md>) 176행 | in_progress | view-006 |
| P68-U07 | — 본사·점주 충돌, 직원 이견과 개인정보 | [원문](<../../docs/plans/PLAN_68B_agent_manager_experience.md>) 187행 | in_progress | view-006, view-022 |
| P68-U08 | — 근무 공백 수직 연결 | [원문](<../../docs/plans/PLAN_68B_agent_manager_experience.md>) 199행 | in_progress | view-019 |
| P68-U09 | — 마진 조사·자료 공백·원천 근거 | [원문](<../../docs/plans/PLAN_68B_agent_manager_experience.md>) 209행 | pending | view-025 |
| P68-U10 | — 지원사업 지속 책임·dossier 범위 | [원문](<../../docs/plans/PLAN_68B_agent_manager_experience.md>) 223행 | pending | view-030 |
| P68-U11 | — 기억 확인·정정·개선 적용·철회 | [원문](<../../docs/plans/PLAN_68B_agent_manager_experience.md>) 234행 | pending | view-008, view-009 |
| P68-U12 | — 선제 브리핑·주의 배분·전달 상태 | [원문](<../../docs/plans/PLAN_68B_agent_manager_experience.md>) 245행 | pending | view-007, view-014 |
| P68-U13 | — 실제 PTT 녹음·권한·취소·fallback | [원문](<../../docs/plans/PLAN_68B_agent_manager_experience.md>) 258행 | pending | view-012 |
| P68-U14 | — 전사 수정·대상 구분·서버 접수 확인 | [원문](<../../docs/plans/PLAN_68B_agent_manager_experience.md>) 268행 | pending | view-012 |
| P68-U15 | — 역할·기기·기존 딥링크·fallback rollout | [원문](<../../docs/plans/PLAN_68B_agent_manager_experience.md>) 277행 | pending | view-069 |
| P68-U16 | — 첫 가치·연결 상태·우리 가게 제어 | [원문](<../../docs/plans/PLAN_68B_agent_manager_experience.md>) 288행 | pending | view-052 |
| P68-U17 | — 마이파이소 실시간 3D 매니저 아바타 | [원문](<../../docs/plans/PLAN_68B_agent_manager_experience.md>) 299행 | pending | view-013 |

## PLAN69 국내 업무 패키지

| 기존 ID | 기능·작업 | 문서 위치 | 기록 상태 | 대응 관리번호 |
|---|---|---|---|---|
| P69-D01 | 국내 사업 식별·영업일 경계·금액 의미·고객 측 연락 관계의 도메인 계약과 RED | [원문](<../../docs/plans/PLAN_69_smb_work_packages.md>) 80행 | pending | view-050 |
| P69-C01 | 국내 연동 확인 대장(공식 문서 확인과 제품 검증의 분리, 계약·인증·권한·결과 조회·해지 항목) | [원문](<../../docs/plans/PLAN_69_smb_work_packages.md>) 81행 | pending | view-049, view-070 |
| P69-I01 | 사업주 제공 운영 자료 입력(원본 보존, 형식별 파서 범위, 추출 오류 표시, 재업로드 중복 0건) | [원문](<../../docs/plans/PLAN_69_smb_work_packages.md>) 82행 | pending | view-050 |
| P69-W01 | 일 마감 정산·입금 차이 확인 수직 흐름(음식점, 이어서 온라인 판매자 1유형) | [원문](<../../docs/plans/PLAN_69_smb_work_packages.md>) 83행 | pending | view-024 |
| P69-W02 | 월 증빙 점검과 세무 담당자 전달 묶음(점검은 읽기 전용, 전달은 승인 경로) | [원문](<../../docs/plans/PLAN_69_smb_work_packages.md>) 84행 | pending | view-027 |
| P69-W03 | 문의·예약 후속 | [원문](<../../docs/plans/PLAN_69_smb_work_packages.md>) 85행 | pending | view-035, view-036 |
| P69-W04 | 견적·납품·고객 미수 원장 | [원문](<../../docs/plans/PLAN_69_smb_work_packages.md>) 86행 | pending | view-029 |
| P69-W05 | 재고·입고·납기와 품목 단위 버전 | [원문](<../../docs/plans/PLAN_69_smb_work_packages.md>) 87행 | pending | view-032, view-034 |
| P69-W06 | 지역 유입·재방문(목적별 발송 계약 포함) | [원문](<../../docs/plans/PLAN_69_smb_work_packages.md>) 88행 | pending | view-038, view-040 |
| P69-W07 | 직원 입사 준비·교육·현장 인수인계 | [원문](<../../docs/plans/PLAN_69_smb_work_packages.md>) 89행 | pending | view-023 |
| P69-G01 | 기업마당 매퍼의 지역·지원 대상·첨부·수정 시점 정규화 | [원문](<../../docs/plans/PLAN_69_smb_work_packages.md>) 90행 | pending | view-030 |
| P69-A01 | 국내화 인수 시나리오 10개와 업종 재현 인수 | [원문](<../../docs/plans/PLAN_69_smb_work_packages.md>) 91행 | pending | view-071 |

## 기존 화면의 제품 기능

| 기존 ID | 기능·작업 | 문서 위치 | 기록 상태 | 대응 관리번호 |
|---|---|---|---|---|
| S1 | 로그인 / 매직링크 진입 | [원문](<../../docs/specs/SSOT_제품정의.md>) 132행 | 기획 범위·현재 후보 별도 확인 | view-047 |
| S2 | 빠른 동의 | [원문](<../../docs/specs/SSOT_제품정의.md>) 145행 | 기획 범위·현재 후보 별도 확인 | view-047 |
| S3 | 직원 오늘 할 일 (제품 루프 시작점 · §8.1 1순위) | [원문](<../../docs/specs/SSOT_제품정의.md>) 158행 | 기획 범위·현재 후보 별도 확인 | view-022 |
| S4 | 체크리스트 인라인 수행(S3 흡수) | [원문](<../../docs/specs/SSOT_제품정의.md>) 171행 | 기획 범위·현재 후보 별도 확인 | view-022 |
| S5 | 출퇴근 입력 | [원문](<../../docs/specs/SSOT_제품정의.md>) 184행 | 기획 범위·현재 후보 별도 확인 | view-020 |
| S6 | 점주 홈 | [원문](<../../docs/specs/SSOT_제품정의.md>) 197행 | 기획 범위·현재 후보 별도 확인 | view-014 |
| S7 | 본사 운영 대시보드 | [원문](<../../docs/specs/SSOT_제품정의.md>) 210행 | 기획 범위·현재 후보 별도 확인 | view-044 |
| S8 | 승인 Inbox (AI 실행의 신뢰 경계) | [원문](<../../docs/specs/SSOT_제품정의.md>) 223행 | 기획 범위·현재 후보 별도 확인 | view-006 |
| S9 | 고객/매장 온보딩 | [원문](<../../docs/specs/SSOT_제품정의.md>) 236행 | 기획 범위·현재 후보 별도 확인 | view-047 |
| S10 | 근무표 | [원문](<../../docs/specs/SSOT_제품정의.md>) 249행 | 기획 범위·현재 후보 별도 확인 | view-018 |
| S11 | 인건비 요약 | [원문](<../../docs/specs/SSOT_제품정의.md>) 262행 | 기획 범위·현재 후보 별도 확인 | view-021 |
| S12 | 마진 요약 | [원문](<../../docs/specs/SSOT_제품정의.md>) 275행 | 기획 범위·현재 후보 별도 확인 | view-025 |
| S13 | 지원사업 목록 | [원문](<../../docs/specs/SSOT_제품정의.md>) 288행 | 기획 범위·현재 후보 별도 확인 | view-030 |
| S14 | 문의하기 | [원문](<../../docs/specs/SSOT_제품정의.md>) 301행 | 기획 범위·현재 후보 별도 확인 | view-058 |
| S15 | 파일럿 리포트 | [원문](<../../docs/specs/SSOT_제품정의.md>) 314행 | 기획 범위·현재 후보 별도 확인 | view-063 |
| S16 | 내부 rollout 관리 | [원문](<../../docs/specs/SSOT_제품정의.md>) 327행 | 기획 범위·현재 후보 별도 확인 | view-064 |

## 매니저 요구와 기능 간 인수

| ID | 요구·시나리오 | 적용 |
|---|---|---|
| R68-01 | 재방문·재시작 후 같은 대화·업무·기한을 이어봄 | 관련 기능의 공통 인수; [요구 대장](../release/plan68/acceptance-matrix.json) |
| R68-02 | 질문/업무/책임을 구분, 모호한 변경은 대상 확인 | 관련 기능의 공통 인수; [요구 대장](../release/plan68/acceptance-matrix.json) |
| R68-03 | 영속 저장 전 접수 성공을 말하지 않음 | 관련 기능의 공통 인수; [요구 대장](../release/plan68/acceptance-matrix.json) |
| R68-04 | tenant·store·actor의 현재 권한으로 읽기/쓰기/재개 | 관련 기능의 공통 인수; [요구 대장](../release/plan68/acceptance-matrix.json) |
| R68-05 | 시각·응답·새 자료로 실제 재개, 같은 회차 중복 효과 없음 | 관련 기능의 공통 인수; [요구 대장](../release/plan68/acceptance-matrix.json) |
| R68-06 | 자료 부재·오래됨을 정상/완료로 표시하지 않음 | 관련 기능의 공통 인수; [요구 대장](../release/plan68/acceptance-matrix.json) |
| R68-07 | 승인 범위·내용·버전이 실행과 일치 | 관련 기능의 공통 인수; [요구 대장](../release/plan68/acceptance-matrix.json) |
| R68-08 | 전송과 완료 구분, 결과불명은 대사 후 판단 | 관련 기능의 공통 인수; [요구 대장](../release/plan68/acceptance-matrix.json) |
| R68-09 | 부모 책임 중지로 미실행 자식 행동도 차단 | 관련 기능의 공통 인수; [요구 대장](../release/plan68/acceptance-matrix.json) |
| R68-10 | 본사·점주 충돌·직원 이의를 보존, 개인 사유 최소화 | 관련 기능의 공통 인수; [요구 대장](../release/plan68/acceptance-matrix.json) |
| R68-11 | 같은 원인 보고 묶음, 기록/게시/도달/확인 구분 | 관련 기능의 공통 인수; [요구 대장](../release/plan68/acceptance-matrix.json) |
| R68-12 | 선호·사실·절차·권한 구분, 영향 업무 재검토·철회 | 관련 기능의 공통 인수; [요구 대장](../release/plan68/acceptance-matrix.json) |
| R68-13 | 음성 인식 정정 후 같은 intent·승인 경로 사용 | 관련 기능의 공통 인수; [요구 대장](../release/plan68/acceptance-matrix.json) |
| R68-14 | 녹음 취소·재전송·권한 거절·모바일 중단을 복구 | 관련 기능의 공통 인수; [요구 대장](../release/plan68/acceptance-matrix.json) |
| R68-15 | 근무·마진·지원사업을 동시에 맡기고 계속 수행 | 관련 기능의 공통 인수; [요구 대장](../release/plan68/acceptance-matrix.json) |
| R68-16 | 새 대화·기억·음성이 반환·파기·감사 경계에 포함 | 관련 기능의 공통 인수; [요구 대장](../release/plan68/acceptance-matrix.json) |
| R68-17 | 기존 기능·라우트 보존, 단계 전환·롤백으로 업무 유지 | 관련 기능의 공통 인수; [요구 대장](../release/plan68/acceptance-matrix.json) |
| R68-18 | 비용·재개 지연·미전달·정정·누락을 관측 | 관련 기능의 공통 인수; [요구 대장](../release/plan68/acceptance-matrix.json) |
| R68-19 | 모델이 실제 도구·근거로 다음 행동을 고르고 한도를 지킴 | 관련 기능의 공통 인수; [요구 대장](../release/plan68/acceptance-matrix.json) |
| R68-20 | 로컬·외부 서비스·파일럿 증거를 구별해 출시 주장 | 관련 기능의 공통 인수; [요구 대장](../release/plan68/acceptance-matrix.json) |
| R68-21 | 마이파이소 매니저를 실시간 3D 아바타로 표시하되 서버의 실제 상태만 반영하고, 3D를 쓸 수 없는 환경에서도 같은 이름·상태를 제공 | 관련 기능의 공통 인수; [요구 대장](../release/plan68/acceptance-matrix.json) |
| SEAM-01 | 기능 간 전환 | 기능 간 회귀; [확장 인수 대장](../release/plan68/expanded-acceptance-matrix.json) |
| SEAM-02 | 새 요청과 동시 업무 | 기능 간 회귀; [확장 인수 대장](../release/plan68/expanded-acceptance-matrix.json) |
| SEAM-03 | 계획→콘텐츠→실행 | 기능 간 회귀; [확장 인수 대장](../release/plan68/expanded-acceptance-matrix.json) |
| SEAM-04 | 자료 정정 | 기능 간 회귀; [확장 인수 대장](../release/plan68/expanded-acceptance-matrix.json) |
| SEAM-05 | 앱 종료 뒤 자료·응답 도착 | 기능 간 회귀; [확장 인수 대장](../release/plan68/expanded-acceptance-matrix.json) |
| SEAM-06 | 일시정지·중지 | 기능 간 회귀; [확장 인수 대장](../release/plan68/expanded-acceptance-matrix.json) |
| SEAM-07 | 연동 장애·복구 | 기능 간 회귀; [확장 인수 대장](../release/plan68/expanded-acceptance-matrix.json) |
| SEAM-08 | 사업 성과 | 기능 간 회귀; [확장 인수 대장](../release/plan68/expanded-acceptance-matrix.json) |

## PLAN70의 최신 개정

| 범위 | 현재 기록 | 이 계획에서의 처리 |
|---|---|---|
| Phase 1~4 | 완료 기록 | 정리·보안·실행 기반 재사용 |
| Phase 5 | 대화·기억·목표 제안/접수·프로필·조사 자식 완료 기록 | 기존 작업 반복 구현 없이 실제 판단 평가 연결 |
| Phase 6 6.1~6.9 | 별도 후보 구현·최신 집중 PG 5건 통과·전체 미결 | 예약/원천·결과/완료·질문/인계·활동·중지·반복행동의 같은 후보 전체 검증 |
| Phase 7 7.1~7.10 | 미착수 | 반복 회차·책임 제어·직원 연락·야간 보류·아침 점검·목표 진척 |
| Phase 8 8.1~8.7 | 미착수 | 구 질문 입구 흡수·옛 파이프라인 정리·공용 경계 보존·최종 검증 |

정본: [PLAN70](../plans/PLAN_70_autonomous_manager_agent.md), [최신 인계](../release/plan70/HANDOFF_next_agent_20261009_unresolved.md). 옛 PLAN68의 단계 파이프라인은 최신 구조로 대체됐습니다. 과거 작업 번호의 사용자 결과를 보존하고 옛 consumer를 재구현하지 않습니다.

## 미분할 요구

- 고객 불만·리뷰 회복과 절차 변경의 전체 계약
- 고객사 외부 서비스 접근권 정리
- 정기 의무 문서의 담당·만료·버전
- 성장 계획 전체 업무 계약
- 예약형·판매형·프로젝트형 시작 구성
- SMB-09·SMB-10·SMB-12·PLUS-03·PLUS-05의 요구별 후속 분할
- 이메일·일정·뉴스 전체 연결과 일반 결과물 작업 공간의 부분 작업 밖 범위

[PLAN69 후속 분할 후보](../plans/PLAN_69_smb_work_packages.md)의 빈 작업 목록을 완료로 해석하지 않습니다. 위 마지막 항목은 요구와 현재 작업 매핑의 차이에서 도출한 보완 제안입니다.

## 연동 검증 목록

연동은 제품 지원을 선언한 목록이 아닙니다. 현재 계정·API·계약·권한은 이번에 실행 검증하지 않았습니다. 각 후보에 읽기·이벤트·작성·게시·발송·지출·결과조회·해제의 실제 지원 범위를 따로 붙입니다.

### 글로벌 서비스 후보

| 서비스 | 근거 | 상태 |
|---|---|---|
| Asana | [확장 설계](agent-manager-smb-expansion.md) 34행 | 검증 후보 |
| Box | [확장 설계](agent-manager-smb-expansion.md) 34행 | 검증 후보 |
| Canva | [확장 설계](agent-manager-smb-expansion.md) 34행 | 검증 후보 |
| Dropbox | [확장 설계](agent-manager-smb-expansion.md) 34행 | 검증 후보 |
| Figma | [확장 설계](agent-manager-smb-expansion.md) 34행 | 검증 후보 |
| Granola | [확장 설계](agent-manager-smb-expansion.md) 34행 | 검증 후보 |
| HighLevel | [확장 설계](agent-manager-smb-expansion.md) 34행 | 검증 후보 |
| Intuit QuickBooks | [확장 설계](agent-manager-smb-expansion.md) 34행 | 검증 후보 |
| Klaviyo | [확장 설계](agent-manager-smb-expansion.md) 34행 | 검증 후보 |
| Lovable | [확장 설계](agent-manager-smb-expansion.md) 34행 | 검증 후보 |
| Notion | [확장 설계](agent-manager-smb-expansion.md) 34행 | 검증 후보 |
| Shopify | [확장 설계](agent-manager-smb-expansion.md) 34행 | 검증 후보 |
| Slack | [확장 설계](agent-manager-smb-expansion.md) 34행 | 검증 후보 |
| Stripe | [확장 설계](agent-manager-smb-expansion.md) 34행 | 검증 후보 |
| Zoom | [확장 설계](agent-manager-smb-expansion.md) 34행 | 검증 후보 |
| Facebook 사업 계정 | [확장 설계](agent-manager-smb-expansion.md) 34행 | 검증 후보 |
| Instagram 사업 계정 | [확장 설계](agent-manager-smb-expansion.md) 34행 | 검증 후보 |

### 국내 등록 항목

| 기존 ID | 공급자·범위 | 기존 제품 검증 | 보류 |
|---|---|---|---|
| CONN-KR-01 | 네이버 스마트스토어: 커머스 API: 인증, 문의, 상품, 주문, 정산 | not_started | 별도 보류 표기 없음·제품 검증 필요 |
| CONN-KR-02 | 네이버 스마트플레이스: 솔루션 제휴 안내(예약·리뷰·업체 정보 권한은 미확인) | not_started | 별도 보류 표기 없음·제품 검증 필요 |
| CONN-KR-03 | 토스플레이스: 앱 설치 매장의 주문·결제·카탈로그 조회, 지원 이벤트, 제한된 쓰기 | not_started | 별도 보류 표기 없음·제품 검증 필요 |
| CONN-KR-04 | 카페24: OAuth 기반 상품·주문·회원 관리자 기능 | not_started | 별도 보류 표기 없음·제품 검증 필요 |
| CONN-KR-05 | 쿠팡: 판매자용 상품·주문·물류·반품 Open API | not_started | gcp_deploy_hold_ip_allowlist |
| CONN-KR-06 | 카카오 알림톡: 정보성 메시지, 승인 템플릿, 공식 딜러 경로 | not_started | kakao_external_hold |
| CONN-KR-07 | 카카오 상담톡: 사업용 상담 서비스 | not_started | kakao_external_hold |
| CONN-KR-08 | 카카오 브랜드 메시지: 광고 메시지용 대상·채널·딜러 요건 | not_started | kakao_external_hold |
| CONN-KR-09 | 팝빌: 전자문서, 홈택스수집, 계좌조회 등 개별 API 상품 | not_started | 별도 보류 표기 없음·제품 검증 필요 |
| CONN-KR-10 | 이카운트: 거래처·품목·영업·구매·생산·재고의 방향별 API | not_started | 별도 보류 표기 없음·제품 검증 필요 |
| CONN-KR-11 | 기업마당: 지원사업·행사정보 API와 신청 안내 | not_started | 별도 보류 표기 없음·제품 검증 필요 |
| CONN-KR-12 | 배달앱·다른 POS·예약툴·구인 서비스: 제품별 권한과 범용 API 계약 미확인 | not_started | 별도 보류 표기 없음·제품 검증 필요 |

원문: [확장 인수 대장](../release/plan68/expanded-acceptance-matrix.json). CONN-KR-12는 공급자 여러 곳을 묶은 후보이며, 다른 POS에는 SPEC의 페이히어·OKPOS 등 개별 조사 항목이 포함될 수 있습니다. API 미확인은 API 부재를 뜻하지 않습니다.

### 기존 공공·데이터 원천

| 원천 | 원문·현재 상태 |
|---|---|
| K-Startup | [제품 SPEC](<../../docs/specs/내가게매니저_제품SPEC_v1.0.md>) §13에 기록된 대상; 현재 제품 검증은 기능별 확인 |
| 소진공 상권 정보 | [제품 SPEC](<../../docs/specs/내가게매니저_제품SPEC_v1.0.md>) §13에 기록된 대상; 현재 제품 검증은 기능별 확인 |
| 기상청 날씨 | [제품 SPEC](<../../docs/specs/내가게매니저_제품SPEC_v1.0.md>) §13에 기록된 대상; 현재 제품 검증은 기능별 확인 |
| 법제처 법령 근거 | [제품 SPEC](<../../docs/specs/내가게매니저_제품SPEC_v1.0.md>) §13에 기록된 대상; 현재 제품 검증은 기능별 확인 |
| 국세청 사업자등록 진위·상태 | [제품 SPEC](<../../docs/specs/내가게매니저_제품SPEC_v1.0.md>) §13에 기록된 대상; 현재 제품 검증은 기능별 확인 |
| 국토교통부 실거래가 | [제품 SPEC](<../../docs/specs/내가게매니저_제품SPEC_v1.0.md>) §13에 기록된 대상; 현재 제품 검증은 기능별 확인 |
| CODEF | [제품 SPEC](<../../docs/specs/내가게매니저_제품SPEC_v1.0.md>) §13에 기록된 대상; 현재 제품 검증은 기능별 확인 |
| Google Business Profile 리뷰 | [제품 SPEC](<../../docs/specs/내가게매니저_제품SPEC_v1.0.md>) §13에 기록된 대상; 현재 제품 검증은 기능별 확인 |

기업마당·토스플레이스·카카오는 국내 표와 중복이므로 다시 합산하지 않습니다. 이메일·일정·뉴스의 구체 공급자는 요구만으로 만들어 넣지 않습니다. Custom connector 요청 검토는 전체 범위에 포함합니다.

## 업종과 연결 회귀

- 업종 1: 음식점·카페
- 업종 2: 예약형 서비스
- 업종 3: 온라인 판매
- 업종 4: 견적·프로젝트
- 업종 5: 도소매·소규모 제조
- 업종 6: 본사·다지점

- 연결 흐름 1: 예약·매출 부족→캠페인 준비·승인·실행→관찰
- 연결 흐름 2: 문의→견적→수주→납품→청구→입금
- 연결 흐름 3: 반복 불만→조치→답변→고객 확인→절차 변경
- 연결 흐름 4: 공급사 단가 상승→마진→선택지·승인→청구 대사
- 연결 흐름 5: 새 직원→안내·교육·장비·계정→누락 후속

- 국내화 사례 1: 야간 영업과 다음날 취소
- 국내화 사례 2: API와 Excel의 동일 거래
- 국내화 사례 3: 부분 입금
- 국내화 사례 4: 예약 변경 직전 취소
- 국내화 사례 5: 안내에 할인 홍보 추가
- 국내화 사례 6: 포장 단위 변경
- 국내화 사례 7: 직원 이동과 연결 해제
- 국내화 사례 8: 원본과 추출값 불일치
- 국내화 사례 9: 담당자에게 자료 전달
- 국내화 사례 10: 외부 실행 응답 유실

PLAN66의 AT-01~15와 G66 8개 게이트, PLAN68의 LOCAL/PILOT/EXPAND와 기존 readiness는 원문을 계속 소유자로 사용합니다. 이 대응표는 과거 기록을 새 통과 결과로 바꾸지 않습니다.

## 범위에서 되살리지 않을 항목

- AI 사진 판독: PLAN70 D-23/D-35의 사람 판정 결정 유지. 사진 증빙 자체는 포함.
- Expo 신규 제품·오프라인 큐·네이티브 푸시: 웹 제품 결정 유지.
- 지원사업 자동 제출·세무 신고 자동화·고위험 노무 확정: 사람/전문가 경계 유지.
- Group 소유·매장 양도·본사 공통 구매: 기존 보류/초기 제외 범위 유지.
- 서비스별 미검증 게시·발송·주문: 후보와 실제 지원을 구분.
