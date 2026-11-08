# PLAN76 공통 인계: Agent 실행을 LangSmith Cloud 배포로 전환

작성일: 2026-11-01 · 갱신일: 2026-11-06 · 상태: 사용자 지시로 Cloud 배포 중단·GCP 실행 서비스 정리, 로컬 전체 검사 통과·Cloud 운영 미인수

> **최신: GCP 실행 자원 정리 (2026-11-06):** 사용자가 현재 GCP에서 실행되는 자원을 제거하도록 지시했습니다. [정리 결과](p6-nonlabor/REPORT_gcp_cleanup_20261106.md)를 먼저 읽습니다. 새 시험 프로젝트 `storeos-p76n-261105-70fc55`는 00:45 KST에 종료 여유 시간 감시가 결제 해제·프로젝트 삭제를 요청했고, 사용자 요청 뒤에도 `billingEnabled=false`, `DELETE_REQUESTED`를 재확인했습니다. 영구 삭제 완료는 미확인입니다. 이어 현재 로그인 계정에서 남아 있던 별도 `acp-demo-2026`의 Cloud Run 4개(worker·gateway·console·identity)를 설정/IAM 암호화 백업 뒤 삭제하고 `acp-dev-reseed` 예약을 PAUSED로 바꿨습니다. 두 활성 실행 환경의 Cloud Run 서비스·실행 VM·실행 SQL·진행 중 Job·worker pool·활성 예약이 없음을 조회했습니다. 중지 VM `aci-sandbox-vm`, 중지 SQL `acp-dev-db`와 저장 데이터는 보존했습니다. API가 꺼진 프로젝트의 API를 켜지 않았고 비용이 0이라고 인수하지 않습니다. 새 Cloud 생성·배포는 중단 상태입니다.

이번 묶음은 실제 Cloud migration Job 1개가 성공했으나 인증·공개 API·Dedicated·Agent 업무 인수는 완료하지 못했습니다. 새 Dedicated와 실제 모델 호출은 0회입니다. API/Native 로컬 이미지의 실행 해시는 `f4a0fef3…`로 같으며 Native의 SDK 설치 환경은 API와 다릅니다. 최종 전체 검사는 **2026-11-05 23:41:06 KST** exit 0이고 소스/설정 10,345개·Markdown 738개가 실행 전후 같습니다. 백엔드 `12937 passed, 5087 skipped, 1 xfailed, 342 warnings, 79 subtests passed in 1792.81s`, 보안 `1125 passed, 1052 skipped, 15848 deselected, 1 warning in 150.95s`, 웹 4,682 passed·6 skipped입니다. [고정 입력](p6-nonlabor/evidence/full-gate.json)을 따릅니다. 결과 설명과 정리 기록은 검사 종료 뒤 갱신했습니다. 아래 진행 중 문단과 이전 LAB 차단·배포 준비는 이력이며 Cloud 재생성 지시가 아닙니다.

> **진행 중: 노무 제외 새 Cloud 시험 (2026-11-05):** 사용자가 노무를 제외하고 Cloud 작업을 직접 진행하도록 지시했습니다. [현재 범위와 검증](p6-nonlabor/REPORT_trial_20261105.md)을 먼저 읽습니다. 기본 full의 노무 서명 조건은 유지하고, 만료가 2시간 이내인 `nonlabor-cloud-trial`에서 workspace·매장 초안 등록/조회·DB 및 서버 배포만 검증합니다. 근태·근무표·노무·결제·지도 확정·Agent 업무 실행은 닫으며 전체 운영 인수와 구분합니다. 기존 2시간·$5 시험 범위로 새 프로젝트를 사용하고 이번 자원만 정리합니다. 이전 삭제 요청 프로젝트·state·시험 창을 복구하거나 재사용하지 않습니다. 실제 ID·시각은 `tmp/plan76-nonlabor-20261105/approved-trial.json`과 해당 실행 기록을 따릅니다. 새 full gate는 `p6-nonlabor/evidence/full-gate.json`을 확인하고 running이면 고정 소스·문서를 바꾸지 않습니다. 아래 21:44 통과와 LAB 차단은 이 범위 변경 전 이력입니다.

> **최종 로컬 검사 종료 (2026-11-05 21:44:18 KST):** `pnpm run verify:full` exit 0, 입력 고정 passed입니다. 코드·설정 10,341개와 Markdown 737개가 검사 전후 같으며 Next 생성 타입도 변하지 않았습니다. 백엔드 `12927 passed, 5086 skipped, 1 xfailed, 342 warnings, 79 subtests passed in 1201.78s`, 별도 보안 `1125 passed, 1052 skipped, 15837 deselected, 1 warning in 79.09s`, 웹 4,682 passed·6 skipped, Node 14개·직원 화면 61개, 정적 검사·타입·OpenAPI·웹 빌드가 통과했습니다. [전체 원본](p6-redeploy/evidence/full-gate.json), [로그](p6-redeploy/evidence/full-gate.log), [최종 재조회](p6-redeploy/evidence/closeout.json)를 확인합니다. 실제 PG 9개·Terraform mock 18개와 일반 검사 skip을 구분합니다. 첫 중단·웹 시간 초과 원본도 보존했고, 마지막 전체 실행에서는 수정한 동일 15개 웹 검사가 포함돼 통과했습니다. 검사 종료 뒤 결과 설명만 갱신했습니다. 실제 Cloud 재배포·Agent 업무와 운영 모니터링은 미인수입니다.

> **최신 Cloud 재배포 준비 (2026-11-05):** 먼저 [후속 수정·실제 검증](p6-redeploy/REPORT_redeployment_20261105.md), [최종 전체 검사](p6-redeploy/evidence/full-gate.json), [이미지](p6-redeploy/evidence/images.json), [오프라인 준비 점검](p6-redeploy/evidence/preflight.json)을 읽습니다. 공개 API가 금지된 일반 service DSN을 요구하던 가입 연결을 전용 `workspace_bootstrap` 로그인으로 분리했습니다. API·migration의 Secret 전달과 생성 도구·기존 수동 production 경로도 맞췄습니다. dispatcher에는 가입 DSN을 주지 않습니다. tenant·actor RLS, 정확한 사용자 ID 조회, 역할 상속·전역 열거 거절과 소속 `UPDATE(id)`만 허용하는 행 잠금을 실제 PG16에서 검증했습니다. 기존 SQL 327개는 보존하고 0388을 추가했습니다. 실제 PG **9개**, 서울 Terraform mock **18개**, 관련 배포·운영 조립·Secret 검사와 정적 검사가 통과했습니다. 실제 이미지의 운영 migration 두 번은 SQL 328개와 가입 로그인 활성화 뒤 노무 검토 keyring 누락에서 exit 1로 중단됐습니다. 보호 조건 음성 검증이며 운영 인수 성공이 아닙니다.

최신 API 이미지는 `b92dcfbf…`, 인입은 `f5acd06e…`, 둘의 실행 해시는 현재 코드와 같은 `7b99800a…`입니다. 이전 DB 수정 이미지·manifest와 섞지 않습니다. Next 생성 타입을 최종 빌드 형태로 먼저 만든 뒤 전체 검사 입력을 고정합니다. `full-gate.json`의 실행 상태를 확인하고 running이면 소스·문서를 바꾸지 않습니다. 서명은 아직 없으며 [독립 검토 요청 자료](p6-redeploy/README_lab01_review.md)를 준비했습니다. 현재 manifest·가입 Secret·새 대상/인증/adapter 설정도 미준비입니다. 새 Cloud 자원·접촉·배포·유료 모델·Git 커밋/푸시는 하지 않았습니다. 종료된 시험 프로젝트의 복구·재결제·state 재사용·시험 창 초기화는 하지 않습니다. 아래 문단은 각 이전 묶음의 이력입니다.

이번 묶음의 전체 검사 이력도 구분합니다. 첫 준비의 호스트 메모리 부족 뒤 종료 결과를 잃은 세션은 [interrupted](p6-redeploy/evidence/full-gate-interrupted.json)입니다. 다음 실행은 백엔드 `12927 passed, 5086 skipped, 1 xfailed, 342 warnings, 79 subtests passed in 1363.81s` 뒤 웹 1개 시간 초과로 exit 1이며 소스/문서 고정은 지켰습니다. [원본](p6-redeploy/evidence/full-gate-web-timeout.json)을 보존했습니다. `web/lib/removed-dead-symbols.test.ts`의 반복 소스 읽기를 한 번으로 줄여 같은 15개 검사를 유지했고 단독 검사·lint·타입을 확인했습니다. 최신 전체 결과는 `full-gate.json`을 따릅니다. 실패 실행을 전체 통과로 표시하거나 뒤의 빌드·보안 검사가 실행됐다고 세지 않습니다.

> **최신 DB·매장 등록 수정 종료 (2026-11-05):** 먼저 [수정·실제 검증](p6-db-onboarding/REPORT_db_onboarding_20261105.md), [전체 검사 원본](p6-db-onboarding/evidence/full-gate.json), [생성 타입 대조](p6-db-onboarding/evidence/generated-type-refresh.json), [최종 재조회](p6-db-onboarding/evidence/closeout.json)를 읽습니다. superuser·RLS 우회 권한이 없는 관리자와 실제 PG16의 새 DB에서 migration 327개 전부와 재실행 추가 0개, 실제 신규 가입→매장 생성/조회와 타 tenant 거절, 기억 정리 함수의 권한·실패 집계, 숨겨진 옛 데이터의 삭제 거부와 DDL/권한 rollback을 확인했습니다. 원본 324개는 보존하고 호환 실행 해시를 별도로 기록합니다. 실제 PG 7개와 기존 PG 온보딩 회귀 78개, fixture 화면 29개가 통과했습니다. API 이미지는 `fcef6567…`, 인입 이미지는 `44d09f78…`이며, 실제 실행 해시는 둘 다 현재 코드의 `61b15cb0…`입니다. 인입 기본 기동은 네트워크 차단 상태에서 DSN 미설정을 코드 2로 거절했습니다. 이전 이미지·manifest를 섞지 않습니다.

최종 `pnpm run verify:full` 명령은 **exit 0**, 최종 기록은 **2026-11-05 18:15:31 KST**입니다. 백엔드 `12906 passed, 5084 skipped, 1 xfailed, 342 warnings, 79 subtests passed in 2347.24s`와 보안 `1125 passed, 1052 skipped, 15814 deselected, 1 warning in 186.44s`, 웹 4,682 passed·6 skipped, Node 14개·모바일 61개, 정적 검사·타입·OpenAPI·웹 빌드가 통과했습니다. 실제 PG 검증과 일반 suite의 skip을 구분합니다.

**입력 고정의 엄격한 판정은 failed로 보존했습니다.** Next 16.2.10 빌드가 생성 파일 `web/next-env.d.ts`의 한 줄을 `.next/dev/types/routes.d.ts`에서 `.next/types/routes.d.ts`로 바꿨습니다. 나머지 소스·설정 10,336개와 Markdown 735개는 검사 전후 같습니다. 생성 파일의 전후 해시를 정확히 대조했고, 최종 빌드 형태에서 전체 웹·모바일·E2E 타입 검사를 다시 실행해 exit 0을 확인했습니다. 이후 소스 10,337개 전부가 빌드 종료 시점의 `source_after`와 같으며 실행 해시·두 이미지도 같습니다. 표준 명령 성공을 모든 고정 입력 통과로 확대하지 않습니다. 다음 묶음은 브라우저 검사 뒤 최종 빌드 타입을 먼저 만든 후 고정합니다. 문서 결과 정리는 종료 뒤에 했습니다.

첫 전체 검사의 옛 표 잔존 참조는 해시 고정 설치 이력 JSON으로 분리했고, 두 번째 검사의 인입 모듈 COPY 누락도 보완했습니다. 관련 규약·배포 단위와 최종 표준 명령에서 다시 확인했습니다. 실제 실행 SQL 327개는 분리 전후 같고 JSON의 Git LF 변환도 검증했습니다. 기존 DB pool 종료 로깅 오류와 웹 lint·테스트 DOM 경고는 기록에 남깁니다. 검사 프로세스·합성 PG 컨테이너는 종료했고 Docker 엔진과 로컬 이미지는 유지합니다. 공유 환경·root lock·기본 P0는 변경하지 않았으며 W의 미커밋 구현입니다.

Cloud 재생성·배포·새 유료 모델·Git 커밋/푸시는 하지 않았습니다. `0386`의 서비스 권한은 migration 계정에 부여했으므로 별도 DB 서비스 계정을 쓰는 운영 환경에서는 검증한 신원에 역할을 명시적으로 연결해야 합니다. 검토 서명 미준비, 운영 manifest·인증·adapter, 실제 Cloud 계정·DB와 API/Dedicated·사용자 결과·P7 및 PLAN71 잔여는 유지합니다. 새 Agent 업무·운영 모니터링 인수가 아닙니다. 아래 Cloud 묶음의 '다음 구현'은 이 로컬 수정 이전의 이력입니다. 종료된 시험 프로젝트를 복구하거나 결제를 다시 연결하지 않습니다.

> **최신 서울 Cloud 시험 묶음 종료 (2026-11-05):** 전체 `pnpm run verify:full`은 **2026-11-05 15:36:44 KST**에 exit 0으로 끝났습니다. 소스·설정 **10,329개**(staging README 포함), Markdown **734개**가 검사 전후 같았습니다. 백엔드: `12897 passed, 5077 skipped, 1 xfailed, 342 warnings, 79 subtests passed in 2082.42s (0:34:42)`. 보안: `1125 passed, 1052 skipped, 15798 deselected, 1 warning in 129.94s (0:02:09)`. 웹은 4682 passed·6 skipped입니다. 정적 검사·타입·Node·모바일·OpenAPI·웹 빌드도 통과했습니다. 일반 검사에서는 Docker opt-in·실모델 key/live flag를 제거하고 DB/KP는 loopback 9번 포트로 차단했습니다. 별도 실제 Docker 2개와 Cloud 진단 4회를 일반 suite의 skip과 구분합니다. Cloud 운영 인수는 미완료입니다.

**2026-11-05 14:49:58 KST**에 시험 결제 연결을 해제하고 프로젝트 삭제를 요청했습니다. SQL·Cloud Run 서비스/Job·Registry·Secret의 잔여는 각각 0개, 자동 백업 1개 제거 후 0개, 버킷도 0개였습니다. 상태 버킷의 이전 version까지 제거했습니다. 승인된 2시간 안에 이 조치를 마쳤으며 Dedicated와 새 모델 요청은 0회입니다. 실제 청구 확정액은 조회하지 못했습니다. **Terraform destroy는 성공이 아닙니다.** SQL API 잔여가 0인 상태에서도 서비스 네트워크 연결 삭제가 producer 사용 중(code 9)으로 거절됐습니다. 삭제된 프로젝트의 영구 삭제와 내부 네트워크 정리 완료는 미확인입니다. 프로젝트는 `DELETE_REQUESTED`, 결제는 `billingEnabled=false`로 재조회했습니다. 프로젝트 복구·재결제·이전 state 재사용은 하지 않습니다. 기존 프로젝트·무료 P0는 변경하지 않았고 Docker 엔진·로컬 이미지는 남겼습니다.

먼저 [실제 시험](p6-cloud/REPORT_trial_20261105.md), [고정 입력](p6-cloud/evidence/full-gate.json), [최종 재조회](p6-cloud/evidence/closeout.json)를 읽습니다. 운영 인수는 미완료입니다. 다음 구현은 관리형 PG에서 0156의 함수 소유권 이전과 tenant 초기화 RLS를 보완하고 전체 migration·두 tenant 정상 저장/격리·재시작을 확인하는 것입니다. 노무 검토 서명도 아직 없으며 운영 manifest·인증·adapter·API/Dedicated·배포된 Agent/사용자 결과·P7과 PLAN71 잔여를 유지합니다. 최신 코드 hash fea02c…는 migration script 수정으로 바뀌었으므로 이전 c53dc0… manifest/run과 섞지 않습니다. 새 GCP 생성·배포는 종료된 시험을 중복 생성하거나 기간을 초기화하는 방식으로 재개하지 않습니다. 아래 생성/정리 중 문단은 각 시점의 이력입니다.

> **승인된 서울 Cloud 시험 (2026-11-05):** 사용자가 **2시간·$5 예산의 시험 생성·배포·검증과 새 시험 자원 정리**를 승인했습니다. [현재 시험 기록](p6-cloud/REPORT_trial_20261105.md)을 먼저 읽습니다. 새 프로젝트 `storeos-p76-stg-261105-7abde5`(번호 `286512413338`)에만 D62-12의 조회·생성·정리 예외를 적용합니다. **시험 창은 14:04:52~16:04:52 KST**이며 무시된 `tmp/plan76-cloud-trial-20261105/approved-trial.json`과 실행 로그를 확인합니다. 실제 기반 apply는 IAM 순서 오류를 수정한 뒤 완료했고 현재 시험 자원을 정리 중입니다. 로컬 소스·문서를 고정해 전체 검사를 진행하므로 p6-cloud/evidence/full-gate.json과 scratch 실행 로그를 먼저 확인하고 고정 소스를 바꾸지 않습니다. 새 모델 요청·상시 운영 생성·기존 프로젝트/P0 변경은 승인에 포함하지 않았습니다. 아래의 GCP 미승인 문구는 이 새 시험의 예외 이전 기록이며 다른 환경의 제한은 유지합니다.

로컬 실제 image→TLS PG16에서 migration 324개·app 권한·두 tenant의 매장 RLS·재실행 추가 적용 0개를 확인했습니다. 운영 migration 전체는 LAB-01 검토 서명에서 멈췄고 사용자는 서명 자료가 아직 없다고 답했습니다. 운영 API도 배포 manifest/version 누락에서 중단됐습니다. 전체 운영 인수는 미완료이며 Dedicated는 API가 준비된 뒤 생성합니다. 시험을 중복 생성하거나 진행 상태를 읽지 않은 채 종료 시각을 넘기지 않습니다. 실제 자원 정리·과금 연결 해제·최종 재조회 결과는 종료 뒤 이 문단을 갱신합니다. 최신 코드 hash는 fea02c…이며 API/worker 이미지를 다시 빌드했습니다. Cloud Job 4회 중 마지막 읽기 전용 연결은 통과했으나 migration은 155개 뒤 0156 소유권 권한과 tenant 초기화 RLS에서 중단됐습니다. app 갱신의 superuser 의존과 IAM 순서·카탈로그 설정을 수정했고 Terraform mock 18개·관련 단위 41개·Docker 2개가 통과했습니다. Cloud 두 tenant 정상 저장·전체 migration·API·Dedicated·Agent 업무는 미인수입니다.

> **최신 실제 image 묶음 종료 (2026-11-05):** 최종 전체 `pnpm run verify:full`은 **2026-11-05 13:53:02 KST**에 exit 0으로 끝났습니다. 소스·설정 **10,329개**, Markdown **733개**가 검사 전후 같았습니다. 백엔드: `12891 passed, 5077 skipped, 1 xfailed, 342 warnings, 79 subtests passed in 2058.45s (0:34:18)`. 보안: `1125 passed, 1052 skipped, 15792 deselected, 1 warning in 115.53s (0:01:55)`. 웹은 4682 passed·6 skipped입니다. 정적 검사·타입·Node·모바일·OpenAPI·웹 빌드도 통과했습니다. 일반 전체 검사에서 Docker opt-in/key/live flag를 제거했고 DB/KP는 loopback 9번 포트로 차단했습니다. 실제 Docker 검사 2개는 별도 검증이며 건너뛴 항목을 실행 통과로 세지 않습니다.

먼저 [실제 image 검증](p6-image/REPORT_images_20261105.md), [고정 입력](p6-image/evidence/full-gate.json), [최종 재조회](p6-image/evidence/closeout.json)를 읽습니다. API/dispatcher와 별도 인입 image를 실제 빌드했고, SQLite/glibc ABI 실패를 수정해 합성 dev API health·Docker healthy·공통 source hash와 기본 OFF 거절을 확인했습니다. dev readyz의 checked 목록은 비어 있고 prod 미구성은 거절됐으므로 운영 준비나 Agent 업무 인수가 아닙니다. 두 이미지의 SDK 환경도 서로 다릅니다. 검증 컨테이너는 정리했고 Docker 엔진·local 이미지는 유지합니다. GCP/registry push·배포·새 유료 모델·커밋/푸시는 하지 않았습니다. 새 코드 hash c53dc0…와 이전 manifest를 섞지 않습니다. 아래 준비/과거 통과는 각 시점 기록이며 Cloud·prod 설정·실제 업무·P7 및 PLAN71 잔여는 유지합니다.

> **실제 image 검증 이력 (2026-11-05):** 사용자 지시로 Docker를 켜고 API/dispatcher와 별도 인입 이미지를 실제 빌드했습니다. 첫 API 기동은 old base glibc 2.43과 SQLite 3.54.1의 ABI 차이로 실패했습니다. base를 glibc 2.44 계열의 immutable digest로 갱신하고 SQLite pin·build-time import/SELECT 검사를 추가했습니다. [실제 이미지 검증](p6-image/REPORT_images_20261105.md)을 먼저 읽습니다. 수정 API의 격리 Docker 검사 2개가 통과했고, 두 이미지의 코드 hash는 `c53dc0…`로 일치합니다. source hash와 실제 SDK 의존성 환경의 동등성은 구분합니다.

API는 무자격·무DB 합성 dev 기동, checked 목록이 빈 health/ready 응답과 dispatcher OFF만 확인했습니다. 운영 설정이 없는 prod는 거절됐으며 운영 시작 인수가 아닙니다. 인입 기본 진입점도 DSN 미설정으로 거절됐습니다. 기본 실행 OFF·GCP 접촉/생성·배포/비용·새 모델·커밋/푸시 경계는 유지합니다. 새 코드의 전체 게이트는 별도 기록하며 아래 staging 통과를 대체 근거로 쓰지 않습니다. 검증 컨테이너만 정리했고 Docker와 로컬 이미지는 유지했습니다.

> **최신 서울 시험 구성 묶음 종료 (2026-11-05):** 최종 전체 `pnpm run verify:full`은 **2026-11-05 10:59:45 KST**에 exit 0으로 끝났습니다. 소스·설정 **10,328개**, Markdown **732개**가 검사 전후 같았습니다. 백엔드: `12891 passed, 5075 skipped, 1 xfailed, 342 warnings, 79 subtests passed in 1834.14s (0:30:34)`. 보안: `1125 passed, 1052 skipped, 15790 deselected, 1 warning in 108.20s (0:01:48)`. 웹 단위는 4682 passed·6 skipped입니다. 정적 검사·타입·OpenAPI·Node·모바일·웹 빌드도 통과했습니다. 일반 전체 검사에서 DB/KP는 loopback 9번 포트로 차단했고 key/live flag를 제거했습니다. 실제 PG 계약 3개와 Terraform mock 16개는 별도 검사입니다.

[구현·검증 기록](p6-staging/REPORT_staging_20261105.md), [고정 입력](p6-staging/evidence/full-gate.json), [최종 재조회](p6-staging/evidence/closeout.json)를 먼저 확인합니다. 두 Dockerfile과 `.dockerignore`까지 새 고정 범위에 포함했습니다. staging root/패키징은 코드로 준비됐으나 실제 image build는 Docker daemon 부재로 미검증입니다. 새 project/billing·인증·Secret 값·DB/adapter 준비, 실제 Terraform plan/배포·Cloud·Agent 인수는 남습니다. 실행 OFF·D62-12·비용/생성/배포 경계, PLAN71 미결을 유지하며 GCP 프로젝트 API·새 유료 모델·커밋/푸시는 실행하지 않았습니다. 아래 검사 준비·P6-C·중지/재개 수치는 각 시점의 이력입니다.

> **서울 시험 구성 구현 이력 (2026-11-05):** 사용자의 후속 구현 지시로 [staging root](../../../infra/terraform/envs/staging/README.md)·권한/Secret 분리·manual migration/dispatcher Job·전용 mock CI를 추가했습니다. migration을 API 이전에 준비할 수 있게 단계를 분리했고 dispatcher 진입점을 이미지와 실행 digest에 포함했습니다. 먼저 [구현·검증 기록](p6-staging/REPORT_staging_20261105.md)을 읽습니다. Terraform mock plan 16개, 국소 41 passed·1 skipped, 확장 회귀 731 passed·1 skipped, 실제 PG 계약 3개가 통과했습니다. 새 묶음 전체 게이트는 이 변경을 고정한 뒤 별도로 실행합니다. 아래 P6-C 통과 수치를 새 코드의 통과로 대신 쓰지 않습니다.

실제 project/billing·auth·Secret 값·adapter·image build·배포·Agent 업무/Cloud 인수는 남습니다. Docker daemon은 사용할 수 없어 실제 image build/기동을 확인하지 못했습니다. 기본 실행 OFF·D62-12·비용/생성/배포 승인 경계를 유지하며 GCP 프로젝트 API·실제 Terraform provider plan/apply·새 모델 호출·커밋/푸시는 하지 않았습니다. staging root 코드 flag만 true로 바꿨고 미승인 Cloud `--require-ready`는 여전히 exit 2입니다. root Python/pnpm lock과 공유 `.venv`는 변경하지 않았습니다.

> **최신 P6-C 묶음 종료 (2026-11-05):** 최종 전체 `pnpm run verify:full`은 **2026-11-05 09:25:44 KST**에 exit 0으로 끝났습니다. 소스·설정 **10,313개**, Markdown **731개**가 검사 전후 같았습니다. 백엔드: `12883 passed, 5075 skipped, 1 xfailed, 342 warnings, 79 subtests passed in 1078.96s (0:17:58)`. 보안: `1125 passed, 1052 skipped, 15782 deselected, 1 warning in 123.47s (0:02:03)`. 웹 단위는 4682 passed·6 skipped입니다. 타입·린트·포맷·웹/모바일 타입·Node 검사·모바일 시험·OpenAPI·웹 빌드도 전체 명령에서 통과했습니다. DB/KP는 loopback 9번 포트로 명시적으로 차단했고 유료 key·live flag는 제거했습니다. 실제 PG 62개와 실모델 원본 6회는 검증 기록의 별도 실행이며 이번 일반 전체 검사에서 재실행하지 않았습니다.

먼저 [실모델·회귀 검증](p6c-live/REPORT_live_20261104.md), [최종 고정 입력](p6c-live/evidence/full-gate.json), [최종 재조회](p6c-live/evidence/closeout.json)를 읽습니다. 검사 프로세스와 평가 서버는 종료 상태입니다. 성공 전 2차례 실패와 사용자 중지는 이력으로 보존하며, 아래 재개·중지 문단의 미완료 표시는 해당 시점 기록입니다. source bundle은 P6-B2 기준의 증분입니다. 실모델 뒤 기본 조립/SDK retry 수정은 회귀 검증 범위이며 Cloud 실모델 인수가 아닙니다. 새 서울 시험 환경·Dedicated 자원·배포·비용 집행은 미승인이고 새 GCP 접촉·실모델 호출·커밋·푸시는 하지 않았습니다. 다음은 [새 서울 시험안](p6c-live/PLAN_seoul_staging_20261104.md)의 project/billing·staging root·auth·adapter 준비와 승인 경계 확인입니다. 원격 플래그 OFF, PLAN71 미결·전체 제품 인수 잔여를 유지합니다.

> **재개 이력 (2026-11-05):** 사용자가 “계속 작업진행하자”라고 지시했습니다. 아래 11월 4일 중지 상태를 해제하고 남은 검증을 재개합니다. 기존 검증 프로세스와 20290·20390·20489 listener가 없음을 확인했습니다. 중지 전 고정 소스와 비교한 차이는 예정했던 재조회 시험의 DSN fallback 수정 1개뿐이며 HEAD는 같습니다. 실패한 규칙 검사를 먼저 확인한 뒤 전체 `verify:full`에서 harness까지 완료합니다. 추가 유료 모델 요청·Cloud 자원 생성·GCP 접촉·배포·커밋·푸시는 승인 범위에 추가되지 않았습니다.

DSN 규칙 재검사는 2 passed·실모델 시험 4 skipped입니다. 전체 검사 2차의 gateway 규칙 실패는 기존 전송 계층의 SDK 공개 예외 import 2개를 명시하고, client 생성은 계속 막는 별도 센서로 보완했습니다. 관련 경계/provider 37개와 전체 harness 1,051 passed·2 skipped가 통과했습니다. `awaiting_impl` 수집은 0개입니다. 마지막 전체 게이트가 남아 있으며 그 결과가 최신 코드의 묶음 종료 근거입니다. 두 실패 기록은 [1차](p6c-live/evidence/full-gate-attempt1.json)·[2차](p6c-live/evidence/full-gate-attempt2.json)에 보존합니다.

> **사용자 중지 checkpoint (2026-11-04):** 사용자가 “일단 중지해보자 나중에 할께”라고 지시했습니다. 진행 중이던 `pytest test/harness -x`의 소유 프로세스 트리를 종료했습니다. 로그상 41% 이후 부분 진행 상태이며 전체 통과가 아닙니다. 검증 서버 20290·20390과 독립 PG 20489는 종료돼 있고 해당 포트의 listener가 없습니다. 자동 재개하지 않습니다.

전체 `verify:full` 1차는 473 passed·35 skipped 뒤 새 재조회 시험의 DSN fallback 규칙 위반으로 실패했습니다. 입력 소스 10,313개·문서 731개는 전후 동일했습니다. 해당 시험을 conftest와 같은 기본 DSN으로 수정했고 lint/format은 통과했으나, 사용자 중지 때문에 harness 재검사·최종 전체 게이트는 끝내지 못했습니다. [실패 고정 입력](p6c-live/evidence/full-gate-attempt1.json), [중지 기록](p6c-live/evidence/pause.json)을 따릅니다. 최종 성공 closeout/source bundle은 만들지 않았습니다. 재개 지시가 오면 현재 소스·실행 프로세스부터 확인하고 harness 재검사와 최종 전체 게이트를 이어갑니다. 실모델을 검증 숫자 때문에 다시 호출하지 않습니다.

> **최신 P6-C:** 사용자가 실모델 검증을 $0.20·최대 8요청·응답 2,048토큰·자동 retry 0으로 승인했습니다. 실제 DeepSeek 요청은 실패 입력 1회를 포함해 6회이며 입력 16,940·출력 2,678토큰입니다. 가격 기반 추정은 cache 반영 $0.00584952, 모두 cache miss로 계산하면 $0.0082956입니다. 실제 로컬 Native/API/PG에서 예약·dossier 정상/중지를 trace·Storage·Case HTTP와 대조했습니다. 입력 누락 fixture 실패, field key 안내 보완, DTO 문자열 기대값 수정 뒤 **같은 결과 재조회**를 구분합니다. [실모델 검증](p6c-live/REPORT_live_20261104.md)을 먼저 읽습니다.

새 서울 환경 질문에 사용자는 **환경안·견적 준비**를 선택했습니다. [서울 시험안](p6c-live/PLAN_seoul_staging_20261104.md)은 2시간 약 $2.88·예산 제안 $5, 단일 staging 월 유지 약 $476.14입니다. FX·세금·모델·기존 Plus·Vercel·KP VM은 제외한 시나리오이며 Cloud 비용 집행 승인은 없습니다. project/billing/API/Dedicated 대상은 null, staging Terraform root도 미구현입니다. GCP 프로젝트 API 접촉·자원 생성·배포·커밋·푸시는 하지 않았고 D62-12는 유지합니다. 기존 무료 P0 READY만 GET으로 확인했으며 변경하지 않았습니다.

API는 app DSN만 쓰고 tenant 열거 service DSN·dispatch 역할을 거절하도록 수정했습니다. dispatcher CLI는 전용 service DSN을 사용하며 provider/key를 만들지 않습니다. 기본 SDK retry도 0으로 맞춰 기존 명시적 retry adapter가 소유합니다. 이 두 기본 환경 수정은 실모델 실행 뒤 이루어졌으므로 최종 Cloud 환경 조립을 실모델 인수했다고 표시하지 않습니다. 영향 단위 75개·실제 PG 62개·타입 1,071개 소스·OpenAPI가 통과했습니다. 이번 묶음 전체 검사 결과는 P6-C 기록에 별도로 남깁니다. 기존 P6-B2 통과 수치를 최신 코드의 통과 근거로 쓰지 않습니다.

원격 기본 플래그 OFF입니다. 예약은 stale/absent 자료를 확인 불가로 설명했지만 사람에게 복구·재조회를 요청했으므로 사업 목표 달성·자동 복구 인수는 아닙니다. 중지 model 종료 callback 1개 누락은 root/RPC/PG로 대조했으며 정상 종료로 세지 않습니다. Cloud 암호화·TTL·tenant 반례·backup/삭제/복귀·배포된 사용자 화면, manager production admission·실제 승인/replay 소유자·장시간/만료/철회 복구·P7은 남습니다. 아래 P6-B2 이하 문단은 각 시점의 이력입니다.

> **P6-B2 이력:** 사용자의 예약/dossier·운영 전역 조립 지시로 실제 automation principal·graph run, dossier parent/job/lease/result owner를 API·CLI 기본 factory와 Native bootstrap에 연결했습니다. 먼저 [전역 조립 검증](p6b2-assembly/REPORT_assembly_20261104.md)과 [조립 계약](p6b2-assembly/ASSEMBLY_global_20261104.md)을 읽습니다. 실제 예약 Native 1개와 dossier 정상·중지 2개가 통과했습니다. 정상 초안은 append-only Storage의 bytes·digest·기존 Case HTTP 조회와 대조했습니다. 중지는 실제 PG 취소·결과/초안 0개를 확인했습니다. 모델은 합성 대역이며 유료 호출과 배포는 하지 않았습니다.

관련 실제 PG의 고유 62개 경로, 단위·구조 101개, 타입 1,069개 소스가 통과했습니다. 기존 worker 회귀의 Storage 대역 계약 1건은 실제 파일 Storage로 바꾼 뒤 재검사가 통과했습니다. OpenAPI 생성 타입도 갱신했습니다. 최종 전체 `verify:full`은 2026-11-04 15:31:10 KST에 exit 0, 소스 10,303개·문서 727개 전후 동일로 끝났습니다. 백엔드 12,861 passed·5,071 skipped·1 xfailed·79 subtests, 웹 4,682 passed·6 skipped, Node 14개·모바일 61개, 보안 1,125 passed·1,052 skipped입니다. 웹 린트 35 warnings와 백엔드 342 warnings를 기록했습니다. Native/API 검증 서버와 독립 PG는 종료했고 현재 실행 중인 검사는 없습니다. [고정 입력·종료 기록](p6b2-assembly/evidence/full-gate.json)과 [최종 재조회](p6b2-assembly/evidence/closeout.json)를 확인합니다. 최종 결과 문서 갱신은 전체 검사 종료 뒤에 했습니다.

기본 플래그는 OFF입니다. 전역 조립 코드와 운영 활성화를 구분합니다. 실제 승인 재개·replay 소유자·생산 capability·실모델/도구·장시간/만료·철회 정리·Cloud 저장/복구·Terraform 구 web·배포/복귀·P7 인수는 남습니다. 매니저의 dev admission을 production으로 바꾸지 않았습니다. 서비스 계정을 사람 owner로 바꾸거나 이미 로컬에서 자식을 만든 부모를 원격에서 재실행하지 않습니다. 중지 Native의 model span 종료 callback 하나는 누락되어 있으며 root/RPC/PG를 연결해 관측 한계를 기록했습니다.

아래 매니저·P6-A·P5 내용은 이전 묶음의 이력입니다. 현재 구현과 다음 작업은 위 P6-B2 기록을 우선합니다.

> **P6-B 매니저 단계 이력:** 사용자의 남은 작업 진행 지시로 매니저의 실제 PG source·현재 회원 grant·원격 lease·게시/terminal/result receipt를 P3/P5에 연결했습니다. [매니저 PG 검증](p6b-manager/REPORT_manager_postgres_20261104.md)과 [조립 계약](p6b-manager/ASSEMBLY_manager_20261104.md)에 당시 근거가 있습니다. 실제 독립 PG/RLS·Native/HTTP·별도 CLI worker의 정상/중지 2개 시나리오와 실제 PG·영향 회귀 77개가 통과했습니다. 정상 답변은 실제 사용자 대화 API와 DB 본문이 같았고, 중지는 도구/답변 0개·cancelled를 확인했습니다. 모델 응답·지원금 업무 저장은 대역입니다. 해당 묶음의 전체 verify:full은 2026-11-04 11:11:43 대한민국 표준시에 exit 0, 소스 10,286개 전후 동일로 끝났습니다. 당시 검증 서버와 독립 PG를 종료했습니다. 당시 미연결이었던 전역 조립의 후속 상태는 위 P6-B2 기록을 따릅니다.

정상 Native trace 17 spans는 모두 종료 수신했습니다. 중지는 9개 시작 중 model 하위 callback 1개의 종료 수신이 빠졌습니다. Native root 중지·서울 RPC 모델 응답/전달 차단·실제 PG 취소를 연결해 대조했고, 누락을 닫힌 span으로 계산하지 않았습니다. 자세한 ID와 관측 제한은 검증 기록을 따릅니다.

실제 매니저 조립 factory는 명시적 scoped binding입니다. 현재 운영 principal 목록의 해석과 API/CLI 전역 연결, 실제 승인 재개, 예약/dossier 소유자, 생산 capability·모델/도구 인수, 장시간·만료 복구, Cloud/배포 인수는 남습니다. `mgr01` dev 한정 admission을 production으로 바꾸지 않았습니다. 기존 local tick은 원격 run의 lease를 회수·종료하지 않습니다. 실행 완료 영수증의 재조회·재접수는 Native를 다시 호출하지 않습니다.

> **P6-A 기준:** 독립적인 웹 배포 준비를 구현했습니다. [P6 준비 검증](p6/REPORT_p6_preparation_20261104.md)과 [배포·인수 절차](p6/RUNBOOK_deployment_20261104.md)를 따릅니다. Vercel `web/`·서울 `icn1`·환경별 pin·빌드 전 검사, Git 자동 배포와 기존 Cloud Run web 배포 job OFF를 구현했습니다. P6-A 전체 `pnpm run verify:full`은 exit 0, 소스 10,276개 전후 동일이었습니다. 이번 매니저 변경의 최종 검사 근거와 구분합니다.

대상 pin은 모두 null이라 실제 Vercel 빌드는 차단됩니다. CI는 작성만 했으며 원격 실행하지 않았습니다. Terraform web 선언은 동결 잔여입니다. D62-12·배포·비용 승인 경계, 기본 OFF, lock·공유 환경과 P0 배포는 유지합니다. 이번 매니저 로컬 검증은 새 실모델·Cloud Native 인수가 아닙니다.

매니저 묶음 종료 당시 다음 구현은 실제 예약/dossier의 parent/job/lease/result 소유자와 전역 조립이었습니다. 후속 구현은 위 P6-B2 기록을 따릅니다. 가짜 claim이나 임의 owner 기본값으로 남은 소유자와 승인 경계를 채우지 않습니다.

아래 P5 수치는 이전 단계의 근거입니다. P6의 현재 검사 상태는 위 P6 검증 기록을 따릅니다.

> **P5 기준:** 사용자의 다음 작업 지시로 P5 로컬 구현을 진행했습니다. 먼저 [P5 검증 기록](p5/REPORT_p5_20261104.md)과 [필수 조립 계약](p5/ASSEMBLY_contract_20261104.md)을 읽습니다. 예약/백그라운드 접수·대사·읽기 전용 표·canonical 결과 반영 adapter와 한 차례 worker를 구현했습니다. 기존 scheduler·Native 실행 큐·게시/초안 저장을 재사용합니다. 실제 로컬 시나리오 12개와 Native run 12개·126 spans·256 events를 입력·영수증·저장 결과와 대조했습니다. 승인 관찰의 시험 기대값 실패와 수정도 기록했습니다.

P5 최종 `pnpm run verify:full`은 2026-11-04 01:32:32 KST에 exit 0으로 끝났고 소스 10,217개는 전후 동일했습니다. 커널 12838 passed, 5038 skipped, 1 xfailed, 342 warnings, 79 subtests passed in 1365.62s (0:22:45). 보안 재검사 1121 passed, 1044 skipped, 15712 deselected, 1 warning in 109.08s (0:01:49). 웹 4,682 passed · 6 skipped, 모바일 61개·mock 6개·정적 검사·타입·OpenAPI·빌드도 통과했습니다. [게이트](p5/evidence/full-gate.json), [로그](p5/evidence/checks/full-gate.log)가 정본입니다. 진행 중인 검사는 없고 평가 서버 2개도 종료했습니다.

P5는 **실제 운영 소유자 조립을 아직 연결하지 않았습니다.** `DispatchBindings`의 queue 신원·P3 실행 source/권한·매니저 게시/terminal·dossier parent/job/lease/result 소유자를 실제 구현으로 조립해야 합니다. service principal을 owner로 가정하거나 가짜 parent run·lease로 채우지 않습니다. 합성 원천·lease·업무 저장 대역의 성공을 운영 인수로 세지 않습니다. 기본 CLI는 bindings가 없으면 코드 2로 종료합니다.

`AGENT_REMOTE_DISPATCH`는 기본 OFF입니다. source 후보 채택은 P3 CAS, 실행은 Native가 소유합니다. 응답 불명은 기존 operation과 metadata로 대사하며 accepted start/resume를 다시 생성하지 않습니다. 결과는 thread·consumed operation·현재 버전을 대조하고 원래 소유자의 같은 반영 키로 대사합니다. Native success와 실제 pending interrupt가 함께 올 수 있으므로 상태 문자열만으로 완료하지 않습니다. 공개 사용자 JWT 검증은 유지하고 background 조회에만 짧은 read 표를 사용합니다.

다음은 실제 운영 소유자 조립과 P6의 외부 배포·인수 잔여입니다. `0382`는 작성만 했으며 실제 PG/RLS/동시성·공정성, cron 활성화·24시간 실행·실모델·Cloud 내구성/저장·운영 감시는 미인수입니다. P6의 GCP/Dedicated/Vercel 조건과 비용·운영 활성화는 구체화한 뒤 기존 승인 경계를 따릅니다. 이 인계는 새 배포나 유료 호출을 자동 실행하는 지시가 아닙니다.

기존 `/tick`과 local 실행, P2 H8 저장·P3 접수/중지/재개·P4 서울 모델/도구 계약을 유지합니다. [P4 기록](p4/REPORT_p4_20261103.md), [P4 조립](p4/ASSEMBLY_contract_20261103.md), [P3 조립](p3/ASSEMBLY_contract_20261103.md), [P2 기록](p2/REPORT_p2_20261103.md)을 함께 따릅니다. `AGENT_REMOTE_STORE`·`AGENT_REMOTE_EXECUTION`·`AGENT_REMOTE_PORTS`도 기본 OFF입니다. inmem 0.33.6은 평문 checkpoint serializer이므로 로컬은 계속 `disable_persistence=True`를 사용합니다. Cloud Postgres 암호화/삭제를 인수하지 않았습니다.

실제 코드는 W의 미커밋 상태입니다. HEAD는 `c87dc5a99ac2b3d7e78eb6ff5e8bd5374ffac0c5`, 브랜치는 `codex/plan71-handoff-20261017`입니다. root lock과 공유 `.venv`를 바꾸지 않고 P2 독립 환경을 재사용했습니다. 무료 P0 배포는 수정하지 않았습니다. 커밋·푸시·새 배포·실모델 호출·GCP·Engine은 실행하지 않았고 PLAN71 R3-B·R4·R5 미결도 유지합니다.

이 문서는 공통 인계 하나를 유지합니다. 아래 §5 이후 P0 명세는 이력입니다. 배포 생성 반복 지시로 읽지 않습니다. 이전 단계의 정확한 근거는 각 검증 기록을 따릅니다.

## 0. 먼저 읽을 문서

다음 순서로 읽습니다. 1번과 2번은 반드시 전체를 읽고, 나머지는 필요한 절만 읽어도 됩니다.

1. 이 문서
2. [PLAN_76](../../plans/PLAN_76_langsmith_agent_platform_migration.md): P0 체크리스트와 품질 게이트의 정본입니다. 체크박스는 이 파일에서 표시합니다.
3. [전체 설계 v1](<C:/Users/aquap/Desktop/내 가게 매니저/docs/research/managed-deep-agents-self-evolving-20261031/ARCHITECTURE_v1.md>)의 §6(상태와 데이터 소유), §7(신원·권한), §15(확인할 사항), §16(결정 기록). 설계 문서는 Desktop 기본 폴더에 있습니다.
4. W의 `AGENTS.md`와 `docs/HARNESS_PROTOCOL.md`: 저장소 공통 규칙(TDD 순서, 품질 게이트, 자가검증)입니다.
5. 참고 구현 2개: `src/infrastructure/evaluation/agent_server.py`(Agent Server 사용자 정의 인증 처리기의 실제 예)와 `test/integration/test_replay_agent_server_live_pg.py`(시험에서 로컬 Agent Server를 실행하는 방법). P0 코드는 이 두 파일을 import하지 않고 방식만 참고합니다.

## 1. 현재 상태

| 항목 | 상태 |
|---|---|
| 설계 문서 `ARCHITECTURE_v1.md` | H1~H3, H5~H9 결정을 반영했습니다. H8은 §16.5에 기록했으며 Desktop 기본 폴더의 미커밋 상태입니다. |
| `PLAN_76` | Accepted, P6 웹 배포 준비 1차·비DB 전체 게이트 exit 0, 소스 10,276개 동일. 운영 소유자·Terraform 구 web·PG/Cloud·배포/복귀 인수 미완료. W 미커밋입니다. |
| `PLAN_00_index.md` §1.1 등재 | PLAN_76 행을 추가했습니다. W 미커밋입니다. |
| P0 코드 | 독립 probe·인증·측정·무료 배포 경계·Cloud 조회 검사를 구현했습니다. 실제 Store OS Agent 이전은 P1 이후입니다. |
| LangSmith 계정 | 인증 API에서 Plus·무료 한도 1개와 생성 전 사용 0개·trace 여력을 확인했습니다. 키는 Windows 사용자 환경 변수에서 읽습니다. |
| 시험 배포·클라우드 자원 | 무료 APAC Small `30397c7a-433a-4300-be7a-6627f2859672` 1개만 만들었습니다. GCP·Dedicated·Engine은 없습니다. |
| 커밋·푸시 | 하지 않았습니다. |

다음은 P6 준비 기록을 확인하고 실제 매니저 lease·게시/terminal 소유자부터 연결하는 일입니다. 예약/dossier·PG/Cloud·배포/복귀도 인수해야 합니다. [P1 기록](p1/REPORT_p1_20261103.md)은 이전 단계 근거로 유지합니다. §6의 배포 생성은 이미 진행한 이력이며 자동 반복하지 않습니다. P1·P2의 로컬 구현을 실제 제품 전체 인수로 표시하지 않습니다.

## 2. 확정된 결정 요약

| 번호 | 결정 | 구현에 주는 영향 |
|---|---|---|
| 범위 | LLM Agent 전체(manager, patrol, concierge, dossier, replay)를 Agent Server 배포 하나의 여러 graph로 옮깁니다. work engine과 업무 흐름 실행기는 Store OS에 남습니다. | P0는 이 전환의 전제만 확인합니다. |
| H1 | LangSmith Cloud 배포, GCP APAC(`australia-southeast1`, 시드니) | 배포 지역은 가입한 URL로 정해집니다. 주소는 `https://apac.smith.langchain.com`, API는 `https://apac.api.smith.langchain.com`입니다. |
| H2 | 도구의 실제 처리는 서울의 Store OS 도구 API(HTTP)가 합니다. | P0 probe graph에는 도구가 없습니다. |
| H3 | LangSmith Plus. 가입·좌석·결제는 사용자가 합니다. | Plus에는 작은 Serverless 배포 1개가 포함됩니다. |
| H5 | trace는 내용을 보내되 한국 개인정보를 가립니다. 가림 반례 통과(P7) 전에는 합성 자료만 넣습니다. | P0 입력은 모두 합성 자료입니다. |
| H6 | 시드니 저장(trace, thread·run 기록, run 입력, checkpoint 상태)은 D62-11의 적용 범위입니다. | checkpoint는 가릴 수 없으므로 저장 암호화를 적용합니다(방식은 P2). |
| H7 | checkpoint는 Cloud 배포의 내장 DB에 둡니다. tenant 격리는 DB RLS 대신 인증 처리기와 반례 시험으로 강제하고, 보존 기한은 checkpointer TTL로 처리합니다. staging과 production은 Dedicated입니다. | P0의 핵심 확인 대상입니다. 사용자 정의 checkpointer, conformance 검사, GCP 시험 DB는 만들지 않습니다. |
| H8 | 서울 Store OS API(HTTP) 경유로 결정했습니다(2026-11-03). checkpoint는 H7을 유지합니다. | 일반 파일 store와 보호된 매니저 기억 API를 나누고 기존 승인·검색·정정·철회를 유지합니다. Agent Server 내장 store는 끕니다(`disable_store`). |
| H9 | 웹(Next.js·BFF)은 Vercel Pro(함수 리전 서울 `icn1`)에 배포합니다. api, worker, 업무 DB는 현재 계획(PLAN_62)대로 GCP 서울입니다. | P0와 관계없습니다. P6 전에 PLAN_62의 web 구성을 고칩니다. |
| H4 | 미결. GitHub 동기화 방식. P8 전에 정합니다. | P0 시험 배포는 `langgraph deploy`로 GitHub 없이 만듭니다. |
| 루프 A | 자동화 수준 2, 실제 모델 실험은 건별 비용 승인 | P0와 관계없습니다. |

## 3. 지켜야 할 경계

- 커밋, 푸시, 배포 생성, 배포 삭제, 외부 게시는 사용자 승인 뒤에만 합니다. 승인은 작업마다 따로 받습니다.
- 비용이 드는 작업(시험 배포 생성, Dedicated 배포, Engine, 실제 모델 호출)은 먼저 추정 비용을 보고하고 승인받습니다. P0 probe graph는 모델을 호출하지 않습니다.
- LangSmith 가입·결제·좌석과 API 키 발급은 사용자가 합니다. API 키와 시험 토큰은 셸 환경 변수나 배포 secret으로만 다루며, 파일·문서·커밋·측정 기록·로그에 쓰지 않습니다.
- GCP 자원을 만들지 않습니다. D62-12(GCP 접촉 보류)는 해제되지 않았습니다.
- Cloud 배포에는 합성 자료만 넣습니다. 실제 매장·사람 자료와 `actor_id`를 넣지 않습니다.
- P0 코드는 `src/`와 `test/`를 import하지 않습니다. P1의 승인된 builder 보완은 별도 범위입니다. `executable_digest`가 `src/` 전체를 대상으로 하므로, 실행 중인 전체 검사의 고정 소스는 바꾸지 않습니다.
- 공유 가상 환경(`.venv`)과 `uv.lock`을 바꾸지 않습니다. W의 `.venv`는 Desktop 기본 폴더 `.venv`로 연결된 junction이므로, 패키지를 설치하면 두 폴더의 환경이 함께 바뀝니다.
- W에는 다른 Agent의 미커밋 변경이 많습니다. `git checkout`, `git stash`, `git reset`, `git clean`으로 작업 트리를 바꾸지 않고, 다른 Agent의 변경을 되돌리지 않습니다. 공유 문서(`PLAN_00_index.md`, `AGENTS.md` 등)는 고치기 직전에 다시 읽습니다.
- 작업을 시작하기 전에 W 전체 검사가 실행 중인지 확인합니다. 기준은 [PLAN71 인계](../plan71/HANDOFF_next_agent_20261019.md)입니다. 검사가 실행 중이면 그 검사의 고정 입력을 바꾸지 않습니다.
- 로컬 시험에서 LangSmith 자동 추적을 켜지 않습니다. 로컬 서버 시험은 §5.3의 환경 변수로 추적을 끕니다.
- 한국어 문서는 '~입니다' 설명체로 쓰고 줄표를 쓰지 않습니다. 숫자는 아라비아 숫자로 씁니다. 실행하지 않은 숫자를 기록하지 않습니다.

## 4. 작업 환경

| 항목 | 값 |
|---|---|
| 구현 위치(W) | `C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저` |
| W 브랜치 | `codex/plan71-handoff-20261017`. PLAN76 전용 브랜치는 아직 없으며, 커밋할 때 브랜치를 새로 만들지 사용자에게 묻습니다. |
| 설계 문서 위치 | Desktop 기본 폴더 `C:/Users/aquap/Desktop/내 가게 매니저`. 코드는 이 폴더에서 고치지 않습니다. |
| Python 실행 | 항상 `uv run --frozen ...`으로 실행합니다. 맨 `python`은 다른 인터프리터일 수 있습니다. |
| langgraph CLI | `.venv/Scripts/langgraph.exe`. Git Bash에서는 cp949 인코딩 오류가 나므로 `PYTHONIOENCODING=utf-8`을 함께 설정합니다. |
| 파일 목록 | 한글 경로가 많으므로 프로그램으로 읽을 때는 `git ls-files -z`를 씁니다. |

설치본 버전(2026-11-01 `uv run --frozen`으로 확인):

| 패키지 | 버전 |
|---|---|
| langgraph | 1.2.11 |
| langgraph-sdk | 0.4.2 |
| langgraph-api | 0.13.3 |
| langgraph-runtime-inmem | 0.33.6 |
| langgraph-cli | 0.4.33 |
| langsmith | 0.10.18 |
| pytest / pytest-asyncio / pytest-cov | 9.1.1 / 1.4.0 / 설치됨 |

## 5. 바로 시작할 작업: P0-C(계정 없이 가능)

PLAN_76의 0-C(RED, GREEN, REFACTOR)와 0-D.1(로컬 Agent Server 반례)을 이 절의 명세로 구현합니다. TDD 순서를 지킵니다. 먼저 시험을 쓰고 실패를 확인한 뒤 구현합니다.

### 5.1 파일 배치

```text
deploy/langsmith/p0_probe/
  langgraph.json        # graph 1개, 인증 처리기, checkpointer TTL
  conftest.py           # 이 폴더를 sys.path에 추가해 tests가 모듈을 import하게 합니다
  auth.py               # 사용자 정의 인증 처리기(tenant 격리)
  probe_graph.py        # 합성 입력 전용 측정 graph
  summarize.py          # 측정 요약(중앙값, 95백분위, cold start 분리)
  run_probe.py          # 서버에 run을 보내고 측정 기록을 JSON으로 저장하는 명령
  README.md             # 목적, 실행 명령, 합성 자료 전용이라는 사실
  tests/
    test_auth.py
    test_probe_graph.py
    test_summarize.py
    test_local_server.py
```

pytest 설정(`pyproject.toml`)은 `testpaths = ["test"]`입니다. 따라서 이 시험은 기본 `pytest` 실행이나 CI에서 수집되지 않으며, 경로를 지정해 실행합니다. 루트의 `addopts`(`-q --strict-markers --durations=10`)와 `asyncio_mode = "auto"`는 그대로 적용됩니다. 마커는 `pyproject.toml`에 등록된 것만 씁니다(예: `integration`, `security`). 테스트 폴더에는 `__init__.py`를 두지 않습니다. pytest 기본 import 방식에서는 `conftest.py`가 있는 폴더가 `sys.path`에 추가되므로, `import auth`처럼 모듈 이름으로 import할 수 있습니다.

### 5.2 RED: 시험 명세

**`tests/test_auth.py`** 인증 처리기의 함수를 직접 호출해 확인합니다. `Auth`의 데코레이터는 등록한 함수를 그대로 돌려주므로 `await authenticate(...)`처럼 부를 수 있습니다. `ctx`는 `SimpleNamespace(user=SimpleNamespace(identity=..., tenant_id=...))`로 만듭니다.

1. 토큰 표 환경 변수(`P0_PROBE_TENANT_TOKENS`)가 없거나, JSON이 아니거나, 비어 있으면 모든 인증이 401로 거절됩니다.
2. `Authorization` 헤더가 없거나, `Bearer` 형식이 아니거나, 표에 없는 토큰이면 401로 거절됩니다. 응답 내용으로 거절 사유를 구분할 수 없어야 합니다.
3. 표에 있는 토큰이면 `identity`와 `tenant_id`를 가진 사용자를 돌려줍니다. tenant 값이 빈 문자열이면 401입니다.
4. thread 생성 처리기는 요청 metadata의 `tenant_id`를 요청자의 tenant로 덮어쓰고, 같은 tenant 필터(`{"tenant_id": <tenant>}`)를 돌려줍니다.
5. thread 읽기, 수정, 검색, 삭제, run 생성 처리기는 같은 tenant 필터를 돌려줍니다.
6. 등록하지 않은 자원과 행동(store, cron, assistant 생성·수정·삭제)은 기본 처리기가 403으로 거절합니다.

**`tests/test_probe_graph.py`** graph를 `InMemorySaver`로 compile해 실행합니다.

1. 입력에 `synthetic: true`가 없거나 값이 `True`가 아니면 실행이 예외로 거절됩니다.
2. `steps`가 정수가 아니거나 1~50 밖이면 거절됩니다. `bool`도 정수로 받지 않습니다.
3. `steps=5`이면 결과 `report`에 `steps`, `durations_ms`(5개), `started_at`, `finished_at`이 들어 있습니다.
4. 같은 thread에서 두 번째 run을 실행해도 `durations_ms`가 그 run의 단계 수만큼만 나옵니다. 앞 run의 시각 기록이 섞이면 안 됩니다.
5. 한 run이 끝난 뒤 저장된 checkpoint 수가 `steps` 이상입니다. 이 시험이 각 단계가 별도 superstep으로 실행되고 checkpoint가 저장된다는 것을 보장합니다.

**`tests/test_summarize.py`**

1. 표본이 20개보다 적으면 `ValueError`로 요약을 거절합니다. 한 번 잰 시간을 측정으로 쓰지 않기 위해서입니다.
2. 음수, NaN, 무한대 표본은 거절합니다.
3. 1부터 20까지의 표본에서 중앙값은 10.5이고, 95백분위(nearest-rank 방식, 순위 `ceil(0.95 × n)`)는 19입니다.
4. run 목록에서 첫 run(cold start)을 따로 분리하고, 나머지로 요약합니다.

**`tests/test_local_server.py`**(마커 `integration`, `security`) 로컬 Agent Server를 subprocess로 실행해 실제 필터 적용을 확인합니다. 실행 방법은 §5.3의 패턴을 따릅니다.

1. 토큰 없음, 모르는 토큰은 401입니다.
2. tenant A가 만든 thread를 tenant B가 조회, 상태 조회, run 생성, 검색, 삭제하면 모두 거절됩니다(403 또는 404). 검색 결과에 A의 thread가 없어야 합니다.
3. B의 삭제 시도 뒤에도 A는 자기 thread를 그대로 조회할 수 있습니다.
4. A의 정상 run은 측정 기록을 돌려줍니다. `synthetic` 표지가 없는 run은 실패합니다.
5. TTL 삭제는 이 시험에 넣지 않습니다. 설치된 inmem 런타임이 TTL 정리를 구현하지 않기 때문입니다(§8).

### 5.3 GREEN: 구현 명세

**`langgraph.json`** 아래 내용은 설치된 CLI의 `langgraph validate`로 유효함을 확인했습니다(2026-11-01, 임시 폴더). `default_ttl`과 `sweep_interval_minutes`의 단위는 분입니다(CLI schema 설명 기준).

```json
{
  "python_version": "3.12",
  "dependencies": ["."],
  "graphs": {"probe": "./probe_graph.py:graph"},
  "auth": {"path": "./auth.py:auth", "disable_studio_auth": true},
  "checkpointer": {"ttl": {"strategy": "delete", "default_ttl": 60, "sweep_interval_minutes": 5}},
  "http": {"disable_store": true, "disable_mcp": true, "disable_a2a": true, "disable_ui": true, "disable_webhooks": true}
}
```

**`auth.py`** 기존 `src/infrastructure/evaluation/agent_server.py`와 같은 구조로 만듭니다. 아래는 구조를 보여 주는 예시이며, 시험을 먼저 쓴 뒤 시험에 맞춰 구현합니다.

```python
import hmac
import json
import os
from typing import Any, cast

from langgraph_sdk import Auth

TOKENS_ENV = "P0_PROBE_TENANT_TOKENS"  # {"<token>": "<tenant>"} JSON. 배포 secret으로만 설정합니다.
auth = Auth()


def _tenant_for(token: str) -> str | None:
    try:
        table = json.loads(os.environ.get(TOKENS_ENV, ""))
    except ValueError:
        return None
    if not isinstance(table, dict):
        return None
    for known, tenant in table.items():
        if (
            isinstance(known, str)
            and isinstance(tenant, str)
            and tenant
            and hmac.compare_digest(known.encode(), token.encode())
        ):
            return tenant
    return None


@auth.authenticate
async def authenticate(authorization: str | None) -> Auth.types.MinimalUserDict:
    scheme, _, token = (authorization or "").partition(" ")
    tenant = _tenant_for(token) if scheme.lower() == "bearer" and token else None
    if tenant is None:
        raise Auth.exceptions.HTTPException(status_code=401, detail="unauthorized")
    return cast(Auth.types.MinimalUserDict, {"identity": f"p0:{tenant}", "tenant_id": tenant})


@auth.on
async def deny_everything_else(ctx: Auth.types.AuthContext, value: Any) -> None:
    raise Auth.exceptions.HTTPException(status_code=403, detail="not exposed")


async def same_tenant(ctx: Auth.types.AuthContext, value: Any) -> dict[str, str]:
    scope = {"tenant_id": ctx.user.tenant_id}
    if isinstance(value, dict):
        value.setdefault("metadata", {}).update(scope)  # 요청이 보낸 tenant_id는 덮어씁니다.
    return scope


for _action in ("create", "read", "update", "search", "delete", "create_run"):
    getattr(auth.on.threads, _action)(same_tenant)
```

assistant 읽기·검색은 클라이언트가 graph를 찾는 데 필요할 수 있습니다. 로컬 서버 시험에서 run 생성이 assistant 조회 때문에 403이 되면, 기존 파일처럼 `auth.on.assistants`의 `read`, `search`에 빈 필터(`{}`)를 돌려주는 처리기를 등록합니다.

**`probe_graph.py`** 노드 3개로 구성합니다.

- `guard`: 합성 표지와 `steps`를 검사하고, 시각 기록을 새 목록(`[time.perf_counter()]`)으로 초기화합니다. 같은 thread의 이전 run 기록과 섞이지 않도록, 시각 목록에 `operator.add` 같은 누적 reducer를 쓰지 않고 매번 새 목록으로 바꿉니다.
- `step`: 완료 단계 수를 1 늘리고 현재 시각을 목록 끝에 더한 새 목록을 돌려줍니다. 조건부 간선으로 `steps`에 도달할 때까지 `step`으로 돌아갑니다. 따라서 단계마다 superstep이 1개 생기고 checkpoint가 저장됩니다.
- `report`: 인접한 시각의 차이로 `durations_ms`를 만들고, 시작·종료 시각(UTC ISO 형식)과 함께 `report`에 넣습니다. 이 값은 노드 실행과 superstep 사이의 checkpoint 저장을 함께 포함한 근사값이라는 점을 README에 적습니다.
- 시험에서 checkpointer를 넣을 수 있도록 `build_graph()`가 compile 전의 builder를 돌려주게 하고, 모듈 수준에는 `graph = build_graph().compile()`을 둡니다. Agent Server는 checkpointer 없이 compile된 graph에 자기 checkpointer를 넣습니다.

**`summarize.py`** `summarize(samples, *, minimum=20) -> dict`(count, median, p95)와 `split_cold_start(runs) -> tuple[first, rest]`를 둡니다. 95백분위는 nearest-rank 방식으로 계산하고, 방식을 docstring에 적습니다.

**`run_probe.py`** 인자는 `--url`, `--runs`(기본 20), `--steps`(기본 5), `--mode`(`new-thread` 또는 `same-thread`), `--out`(JSON 경로)입니다. 클라이언트 토큰은 환경 변수 `P0_PROBE_CLIENT_TOKEN`에서 읽습니다. 클라이언트는 `get_client(url=..., api_key=None, headers={"Authorization": f"Bearer {token}"})`로 만듭니다. `api_key=None`을 명시하지 않으면 셸의 `LANGSMITH_API_KEY`가 `x-api-key` 헤더로 함께 전송됩니다(설치본 `get_client`의 기본값). 각 run의 클라이언트 측 왕복 시간과 graph가 보고한 `durations_ms`를 기록하며, 출력 파일에 토큰, API 키, 요청 헤더를 쓰지 않습니다.

**로컬 서버 시험의 실행 패턴** `test/integration/test_replay_agent_server_live_pg.py`의 방식을 따릅니다. 요약하면 다음과 같습니다.

- 빈 포트를 `socket`으로 얻습니다.
- `sys.executable -c "from langgraph_cli.cli import cli; cli()" dev --config <langgraph.json> --no-reload --no-browser --host 127.0.0.1 --port <port>`를 `subprocess.Popen`으로 실행합니다. Windows에서는 `creationflags=subprocess.CREATE_NO_WINDOW`를 씁니다.
- 환경 변수에 `PYTHONUTF8=1`, `LANGGRAPH_CLI_NO_ANALYTICS=1`, `LANGSMITH_TRACING=false`, `LANGSMITH_TRACING_V2=false`, `LANGCHAIN_TRACING_V2=false`, `LANGCHAIN_TRACING=false`, `LANGSMITH_API_KEY=""`, `LANGCHAIN_API_KEY=""`, `LANGGRAPH_HOST_API_KEY=""`를 넣어 추적과 키 전송을 끕니다.
- 시험 토큰은 시험마다 `secrets.token_urlsafe(32)`로 만들고, `P0_PROBE_TENANT_TOKENS`에 JSON으로 넣습니다.
- `/ok`가 200을 돌려줄 때까지 기다리고(최대 45초), 실패하면 서버 로그 끝부분을 단언 메시지에 넣습니다. 시험이 끝나면 프로세스를 종료합니다.

### 5.4 실행 명령과 품질 게이트

모든 명령은 W 경로에서 실행합니다.

```bash
cd "C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저"
```

```bash
uv run --frozen pytest deploy/langsmith/p0_probe/tests --cov=deploy/langsmith/p0_probe --cov-report=term-missing
```

```bash
uv run --frozen ruff check deploy/langsmith/p0_probe && uv run --frozen ruff format --check deploy/langsmith/p0_probe
```

```bash
PYTHONIOENCODING=utf-8 .venv/Scripts/langgraph.exe validate -c deploy/langsmith/p0_probe/langgraph.json
```

```bash
grep -rnE "^\s*(from|import) (src|test)\b" deploy/langsmith/p0_probe || echo "no src/test import"
```

pytest 출력에서 `N passed` 줄이 보이지 않으면 종료 코드로 통과 여부를 판단하고, 그 사실을 보고에 적습니다. 커버리지는 새 코드 기준 80% 이상이어야 합니다(PLAN_76 품질 게이트). 끝나면 PLAN_76의 0-C 체크박스와 0-D.1을 표시하고, `Last Updated`와 Notes를 갱신합니다.

## 6. 계정이 준비된 뒤의 작업

### 6.1 0-A 계정·문서 확인

사용자가 APAC 조직, Plus 결제, API 키 설정을 마쳤다고 알려 주면 시작합니다. 아래 항목을 콘솔과 공식 문서로 확인해 `docs/release/plan76/p0/README.md`에 기록합니다. 공식 API는 문서와 설치본으로 직접 확인합니다(AGENTS.md 규약).

1. 배포 생성 화면에서 APAC 지역을 고를 수 있는지 확인합니다. 불가능하면 즉시 멈추고 보고합니다(H1 재논의).
2. 새 요금 체계의 배포 유형(Serverless, Dedicated)과 CLI `--deployment-type`(`dev`, `prod`)의 관계를 확인합니다.
3. 사용자 정의 인증을 둔 Cloud 배포에 요청할 때 `x-api-key`가 추가로 필요한지 확인합니다.
4. 배포에 secret을 넣는 방법을 확인합니다(콘솔의 환경 변수 설정, 또는 `langgraph.json`의 `env`가 가리키는 파일). `.env` 파일을 쓴다면 먼저 `.gitignore`에 포함되는지 확인하고, 그 파일을 커밋하지 않습니다.
5. `threads.create(ttl=...)`의 `ttl` 단위와, `checkpointer.ttl`의 `default_ttl`과 함께 쓸 때의 우선순위를 확인합니다.
6. `LANGGRAPH_AES_KEY`의 형식과 설정 시점을 확인합니다. 데이터를 쓰기 전에 설정해야 하는지가 핵심입니다.
7. 사용자 정의 암호화에서 tenant 문맥이 다른 요청의 복호화가 거절되는지 문서에 있는지 확인합니다.
8. 실행 시간 상한, workspace 멤버가 볼 수 있는 thread 범위, Dedicated 백업 보관 기간과 복구 절차를 확인합니다. 문서에 없으면 사용자가 LangChain에 보낼 질문 목록으로 정리합니다.

### 6.2 0-B 비용 추정과 승인

공개 요금 페이지를 다시 열어 현재 단가를 확인합니다. P0 비용(포함된 Serverless 1개, 예상 run 수와 trace 수)을 추정해 사용자에게 보고하고, 승인을 받은 뒤 시험 배포를 만듭니다. staging·production Dedicated의 월 비용도 같은 단가로 계산해 기록합니다. 설계 문서의 추정값(Dedicated S의 DB만 월 약 200달러)은 2026-11-01 단가 기준이므로, 다시 계산한 값과 다르면 새 값을 기록합니다.

### 6.3 0-D 시험 배포와 측정

```bash
export LANGSMITH_ENDPOINT=https://apac.api.smith.langchain.com
```

```bash
cd "C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/deploy/langsmith/p0_probe" && PYTHONIOENCODING=utf-8 ../../../.venv/Scripts/langgraph.exe deploy --name storeos-p0-probe --no-input
```

- `LANGSMITH_API_KEY`는 사용자가 셸에 설정합니다. 위 배포 명령은 비용 승인 뒤에만 실행합니다. `--deployment-type`은 6.1의 2번 결과에 따라 정하며, Serverless로 만들 수 없으면 콘솔에서 만든 뒤 `--deployment-id`로 갱신합니다.
- Docker가 없으면 CLI가 원격 빌드를 합니다(`--remote`). 어느 방식이었는지 기록합니다.
- 시험 토큰(`P0_PROBE_TENANT_TOKENS`)과 AES 키는 배포 secret으로만 넣습니다.
- 측정은 `run_probe.py`로 `new-thread`와 `same-thread`를 각각 20회 이상 실행하고, 결과를 `docs/release/plan76/p0/`에 JSON으로 저장합니다. 첫 실행은 cold start로 따로 기록합니다.
- tenant 격리 반례를 배포 URL로 다시 실행합니다(PLAN_76 0-D.4).
- TTL은 짧은 기한을 준 thread와 기본 기한 thread를 만들고, 정리 주기(`sweep_interval_minutes`)가 지난 뒤 조회해 삭제 여부를 기록합니다(0-D.5).
- AES 키를 설정한 상태에서 run과 상태 조회가 정상인지 확인합니다(0-D.6).
- Agent Server API로 run 입력과 상태가 어떻게 저장·반환되는지 기록하고(0-D.7), LangSmith UI에서 수신된 trace의 내용과 metadata를 확인합니다(0-D.8).

### 6.4 0-E 설치본 업그레이드 확인(별도 환경)

공유 `.venv`를 쓰지 않도록 scratch 경로에 별도 가상 환경을 만듭니다.

```bash
UV_PROJECT_ENVIRONMENT="<scratch>/venv-p0e" uv sync --frozen --group dev
```

```bash
uv pip install --python "<scratch>/venv-p0e/Scripts/python.exe" "langgraph-api>=0.18"
```

```bash
"<scratch>/venv-p0e/Scripts/python.exe" -m pytest test/unit/evaluation/test_replay_agent_server.py
```

`test/integration/test_replay_agent_server_live_pg.py`는 시험용 Postgres 환경이 필요합니다. 실행할 수 없으면 실행하지 못한 이유를 기록합니다. `uv.lock`은 바꾸지 않으며, 잠금 파일 변경은 P1에서 승인받습니다.

### 6.5 0-F 기록과 판단

`docs/release/plan76/p0/README.md`에 명령, 날짜, 측정값, 실제 비용, 확인하지 못한 항목과 이유를 기록합니다. 설계 문서 §15 각 항목을 '확인' 또는 '구체적 보류 사유'로 갱신합니다. 다음으로 결과를 사용자에게 보고하고, 판단을 요청합니다. APAC 배포가 불가능하면 H1을, tenant 격리나 보존 기한을 내장 DB에서 지킬 수 없으면 H7을 다시 논의합니다. 어느 경우에도 다른 구성으로 자동 전환하지 않습니다. 마지막으로 시험 배포를 계속 둘지 정리할지 묻고, 삭제는 승인 뒤에만 합니다.

## 7. 확인한 사실과 아직 모르는 것

**설치본과 공식 문서로 확인한 사실(2026-11-01)**

- `langgraph_sdk` 0.4.2의 `ThreadsCreate` 타입에 thread별 `ttl`(strategy `delete`, 정수 `ttl`)이 있고, `ThreadsClient.create`도 `ttl`을 받습니다. `ThreadsCreate.thread_id`의 타입은 UUID입니다. 따라서 기존 `{tenant}:{run}` 형식의 thread ID는 Agent Server에서 쓸 수 없고, tenant는 metadata로 구분합니다.
- `Auth.types`에 `ThreadsDelete`, `RunsCreate`, `StorePut` 등 행동별 타입이 있습니다. 기존 평가 서버는 `@auth.on` 기본 처리기로 등록하지 않은 행동을 403으로 거절합니다.
- CLI schema 기준으로 `checkpointer.ttl`은 `strategy`(`delete`, `keep_latest`), `default_ttl`(분), `sweep_interval_minutes`(분, 생략 시 약 5분), `sweep_limit`(기본 1000)을 받습니다. `encryption.path`로 사용자 정의 암호화를 설정합니다.
- 공식 문서 기준으로 Serverless는 여러 고객이 함께 쓰는 DB이고, Dedicated는 백업과 고가용성을 갖춘 전용 DB입니다. 배포 유형은 만든 뒤 바꿀 수 없습니다. 사용자 정의 암호화는 Agent Server 0.6.22 이상이 필요합니다.
- 기존 `src/infrastructure/runtime/checkpoint_retention.py`는 개인 입력이 담긴 checkpoint를 입력 기한에 삭제합니다(매니저 SPEC §2·§7.6). P2에서 TTL로 이 동작을 대체해야 합니다.

**아직 모르는 것(P0에서 확인)**

- 계정에서 APAC 배포를 실제로 만들 수 있는지
- CLI의 `dev`·`prod` 유형이 새 요금 체계의 Serverless·Dedicated와 어떻게 대응하는지
- 사용자 정의 인증 배포에 `x-api-key`가 추가로 필요한지
- thread별 TTL의 단위와 실제 삭제 동작, `LANGGRAPH_AES_KEY` 형식
- tenant별 사용자 정의 암호화가 다른 tenant 요청의 복호화를 막는지
- Dedicated 백업 보관 기간과 복구 절차
- 시드니 안의 run 시간(측정 전에는 수치를 주장하지 않습니다)

## 8. 함정

| 함정 | 결과 | 대응 |
|---|---|---|
| 설치된 `langgraph-runtime-inmem` 0.33.6의 `sweep_ttl`은 구현되지 않아 `(0, 0)`을 돌려줍니다. | `langgraph dev`에서는 TTL이 지나도 thread가 삭제되지 않아, 삭제 시험이 항상 실패하거나 잘못 해석됩니다. | TTL 삭제는 배포 환경에서만 확인합니다. |
| `get_client`는 `api_key`를 생략하면 환경 변수의 LangSmith API 키를 `x-api-key`로 보냅니다. | 사용자 API 키가 시험 서버로 전송되고, 인증 시험이 키 때문에 통과한 것처럼 보일 수 있습니다. | 시험과 `run_probe.py`에서 `api_key=None`을 명시합니다. |
| `@auth.on` 기본 처리기는 등록하지 않은 모든 행동을 받습니다. | 필요한 행동(예: thread 삭제, assistant 조회)을 등록하지 않으면 403이 되어, 격리 시험이 '거절됨'으로 잘못 통과합니다. | 반례 시험과 함께 같은 행동을 tenant A가 성공하는지도 확인합니다. |
| 같은 thread에서 run을 반복하면 state가 이어집니다. | 시각 목록에 누적 reducer를 쓰면 이전 run의 기록이 섞입니다. | `guard`에서 시각 목록을 새로 만듭니다(§5.3). |
| pytest `testpaths`가 `test`입니다. | `deploy/` 아래 시험은 기본 실행과 CI에서 수집되지 않습니다. | 경로를 지정해 실행하고, 실행한 명령을 보고에 적습니다. |
| W의 `.venv`는 Desktop `.venv` junction입니다. | 업그레이드가 두 폴더의 환경을 함께 바꿉니다. | 업그레이드 시험은 §6.4의 별도 환경에서만 합니다. |
| Git Bash에서 `langgraph.exe` 출력이 cp949 오류를 냅니다. | 명령이 실패한 것처럼 보입니다. | `PYTHONIOENCODING=utf-8`을 함께 설정합니다. |
| `PLAN_00_index.md` 레지스트리 센서(`test/harness/test_plans_are_registered.py`)는 계획서 머리말의 `**Status**`와 레지스트리 doc_status가 같아야 통과합니다. | 머리말이나 행만 고치면 센서가 실패합니다. 머리말에 '착수 대기', '미착수' 같은 말을 쓰면 완료 표시와 충돌로 잡힙니다. | 상태를 바꿀 때 두 곳을 함께 고치고 계획서 센서 6개 파일을 실행합니다(§9). |

## 9. P0 이후와 문서 갱신

- P0가 끝나면 P1 상세화(RED·GREEN·REFACTOR 수준)를 작성해 사용자 승인을 받은 뒤에만 착수합니다. H8은 P2 전에, H4는 P8 전에, 첫 대상 업무(설계 문서 옆 `REPORT.md` §12의 W1~W6)는 첫 Engine 실험 전에 사용자에게 묻습니다.
- PLAN_76이나 PLAN_00 행을 고친 뒤에는 다음 계획서 센서를 실행합니다.

```bash
uv run --frozen pytest -p no:cacheprovider test/harness/test_plans_are_registered.py test/harness/test_declared_surface_has_a_runtime_path.py test/harness/test_merge_gate_claims_match_reality.py test/harness/test_entry_points_cite_paths_that_exist.py test/harness/test_memory_citations_resolve.py test/harness/test_no_blocking_uniqueness.py
```

- 작업을 넘길 때는 이 문서를 갱신하거나 새 날짜의 인계 문서를 같은 폴더에 만들고, `AGENTS.md` 라우팅 표의 PLAN76 행을 새 문서로 바꿉니다.
- 사용자에게 보고할 때는 한 일, 실행한 명령과 결과, 확인하지 못한 것과 이유, 승인이 필요한 항목을 나눠 적습니다.
