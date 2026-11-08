# PLAN76 서울 Cloud DB 시험

기준일: 2026-11-05 · 상태: 실제 Cloud DB 부분 검증·수정 전체 게이트 통과, 운영 인수·영구 삭제 미완료

## 1. 사용자 승인과 범위

사용자가 **2시간 시험·$5 예산**으로 진행하도록 승인했습니다. 서울 DB·API와 새 Dedicated의 시험 생성·배포·검증 및 이번에 만든 시험 자원 정리가 대상입니다. $5는 강제 청구 상한이 아니며 세금·환율·모델 비용은 별도입니다. 이 승인에 새 모델 요청은 포함하지 않았습니다. 상시 운영 환경을 만드는 승인이 아닙니다.

GCP 조회에서 열린 결제 계정 1개를 확인했습니다. 새 프로젝트는 `storeos-p76-stg-261105-7abde5`, 프로젝트 번호는 `286512413338`입니다. 이전 프로젝트·기존 Supabase·무료 P0 배포는 변경하지 않습니다. D62-12의 예외는 이 새 시험 프로젝트의 조회·생성·시험·정리에 한정합니다.

시험 창은 **2026-11-05 14:04:52~16:04:52 KST**입니다. 종료 시각은 자동 삭제 장치가 아니므로 현재 작업에서 실제 정리와 재조회를 이어갑니다. 원본 승인·대상·시각은 W의 무시된 `tmp/plan76-cloud-trial-20261105/approved-trial.json`에 기록했습니다. 비밀 값은 이 문서·Terraform 입력·증거에 넣지 않습니다.

이전 시나리오는 2시간 약 $2.88, 단일 staging 월 유지 약 $476입니다. 11월 5일 [LangSmith 공식 요금](https://docs.langchain.com/langsmith/billing)에서 Dedicated Small의 최소 $0.5335/시간과 유휴 시에도 계속 과금되는 조건을 다시 확인했습니다. 이번 실제 청구 합계는 아직 확인하지 않았습니다.

## 2. 과금 전에 확인한 로컬 경로

검증한 API 이미지 `sha256:18c6450dd4470289c049ea0b710e876acfd11610d02756a38f95d59540f232ac`와 PostgreSQL 16.15 이미지를 별도 내부 Docker 네트워크에서 실행했습니다. 실제 고객 자격·자료·모델 키 없이 임시 DB와 비밀번호를 썼고, DB·네트워크·컨테이너는 검증 뒤 정리했습니다.

실제 TLS 1.3 연결, 마이그레이션 **324개**, app의 비관리자·NOBYPASSRLS·SCRAM 설정, 미지정 scope의 매장 0행, 두 합성 테넌트 간 매장 격리를 확인했습니다. 재실행은 **추가 적용 0개·기존 324개 건너뜀**이었습니다. 실행 코드 해시는 직전 이미지 검증과 같은 `c53dc024…`입니다.

운영 마이그레이션 전체는 `LAB-01 trusted reviewer keyring is invalid`로 종료됐습니다. 이미지 안에도 서명된 `2026-approval.json`이 없으며 사용자는 **아직 없다**고 답했습니다. schema와 app 역할이 먼저 만들어진 상태를 전체 운영 마이그레이션 성공으로 세지 않습니다. 노무 규칙을 승인 상태로 올리지 않았습니다.

실제 DB를 설정한 운영 API 시작도 `RUNTIME_ARTIFACT_MANIFEST_JSON and SERVICE_VERSION` 누락으로 중단됐습니다. 이는 첫 차단 지점이며 뒤의 인증·MCP·sandbox·outbox 등 운영 조건이 준비됐다는 뜻이 아닙니다. 이전의 DB 없는 dev health 성공과 구분합니다.

## 3. 실제 Cloud 적용과 관측

실제 Google provider 6.50.0의 생성 계획을 조회했습니다. 48개 생성 항목에는 서울 private-only PostgreSQL 16 1개, VPC·subnet·private service 연결, 역할별 계정, 저장소·이미지 저장소·값 없는 Secret 컨테이너가 포함됐습니다. API·Job·SQL 사용자 생성 항목은 0개이며 원격 실행은 꺼져 있습니다.

실제 Cloud SQL 16.15와 private Direct VPC 경로를 사용했습니다. API와 Dedicated는 생성하지 않았으며 새 모델 요청은 0회입니다. 별도 Cloud Run Job은 마이그레이션 계정·Secret version 1 두 개, task 1·retry 0·timeout 600초로 제한했습니다. 인터넷 NAT 없이 ALL_TRAFFIC을 VPC로 보냈고 모델 key는 주지 않았습니다. API 이미지는 새 시험 프로젝트의 비공개 Artifact Registry에만 push했습니다.

| 실제 실행 | 이미지·코드 | 결과와 처음 어긋난 지점 |
|---|---|---|
| `storeos-stg-db-qualification-qhr6p` | 이전 `18c645…` / `c53dc0…` | 종료 1. 관리자 카탈로그 조회 42501, migration 0개 |
| `storeos-stg-db-qualification-pvf5g` | 이전 `18c645…` / `c53dc0…` | 카탈로그 설정 후 종료 1. 기존 app ALTER ROLE 거절, migration 0개. 같은 실행의 지연 도착 로그를 다시 읽었으며 새 실행으로 세지 않습니다. |
| `storeos-stg-db-qualification-fh6cx` | 수정 `2c7d82…` / `fea02c…` | 계정 갱신 통과, migration 155개 뒤 `0156_manager_intent_families.sql`의 schema app 권한에서 중단. 합성 tenant 생성도 기존 soft-memory 초기화 trigger의 RLS에서 실패해 rollback됐습니다. |
| `storeos-stg-db-qualification-6l99h` | 수정 `2c7d82…` / `fea02c…` | 읽기 전용 점검 종료 0. PG 16.15·TLS 1.3·SCRAM·app의 5개 관리자 권한 false·비밀번호 카탈로그 접근 false·매장 RLS/FORCE RLS true·미지정 scope 0행을 대조했습니다. 전체 migration은 미완료입니다. |

마지막 0행은 빈 시험 DB의 조회 결과입니다. Cloud에서 두 tenant의 정상 저장·격리를 통과한 것으로 세지 않습니다. 앞 절의 로컬 superuser DB 324개·두 tenant 회귀와 구분합니다. 네 번 모두 모델·Agent 업무를 실행한 trace가 아니라 DB 배포·진단 실행입니다. 새 제품 Agent 판단·도구·사용자 결과의 인수는 하지 않았습니다.

실제 관측으로 세 곳을 수정했습니다.

1. Storage IAM이 계산한 이메일만 참조해 계정 생성보다 먼저 실행됐습니다. 실제 계정 리소스의 email을 참조해 생성 의존성을 연결했습니다. 실패 state에서 누락된 IAM 2개만 추가했고 SQL을 다시 만들지 않았습니다.
2. Cloud SQL 기본 관리자는 superuser가 아니어서 SCRAM 검증용 pg_authid를 읽지 못했습니다. [공식 사용자 가이드](https://docs.cloud.google.com/sql/docs/postgres/users)에 따라 postgres 관리자에게만 조회 flag를 설정하고 password_encryption을 SCRAM으로 고정했습니다. 실제 app의 카탈로그 접근 거절을 대조했습니다.
3. 기존 app 비밀번호 갱신에 NOSUPERUSER·NOBYPASSRLS 등의 변경을 함께 요청해 관리형 DB가 거절했습니다. 현재 5개 권한이 모두 꺼져 있는지 먼저 검사하고 LOGIN·비밀번호만 갱신합니다. 더 높은 권한이 발견되면 갱신 전에 중단하며, 변경 뒤 SCRAM과 권한을 다시 검증합니다. [PostgreSQL 16 ALTER ROLE 계약](https://www.postgresql.org/docs/16/sql-alterrole.html)을 대조했습니다.

수정 후 API 이미지는 `sha256:2c7d821d03efbf07ea1b65f71d1ce8a0d4ad4d1d4e2bb1f2a54155f6547f322e`, 별도 인입 이미지는 `sha256:ee81f64cc3e2ff16e558a5f6fb264cc525165195eac646ab5ca60e07f61d5432`입니다. 두 이미지의 코드 해시는 **`sha256:fea02c49fba06a219677c6e6f4a76a5e4f0e5ec1d360b10d2f940478e9be6763`**입니다. migration script가 실행 bundle에 포함되므로 이전 c53dc0… manifest를 재사용하지 않습니다. 새 API의 Docker 검사 2개는 34.70초에 통과했고 인입 기본 진입점은 DSN 미설정으로 종료 2였습니다. 실제 인입/RAG·모델 업무와 의존성 동등성은 미인수입니다.

새 Terraform mock 회귀는 최초 IAM 실패·카탈로그 실패를 각각 재현한 뒤 **18개 통과**였습니다. app 갱신/권한 상승 거절의 새 회귀 6개도 수정 전 실패를 확인했고, 수정 후 관련 단위 41개가 통과했습니다. 세 실패 원본·네 실행의 작업 정의·수신 로그·이미지·설정 버전을 보존합니다. Root lock·공유 가상 환경·Git HEAD는 바꾸지 않았습니다.

## 4. 남은 인수

관리형 관리자에서 0156의 함수 소유권 이전과 신규 tenant의 soft-memory 초기화 RLS를 먼저 보완하고, 전체 migration·실제 두 tenant의 정상 저장·격리·재시작을 다시 확인해야 합니다. 기존 적용 파일의 checksum을 임의로 바꾸거나 RLS·서명 가드를 꺼서 통과시키지 않습니다. 이어서 서명된 노무 규칙 검토 자료, 현재 이미지·배포 버전과 맞는 운영 manifest, 실제 인증·운영 adapter와 API 시작이 남아 있습니다. Dedicated는 연결할 API가 준비된 뒤 생성합니다. Cloud Agent 업무의 모델·도구·DB·파일·화면·trace 인수를 이번 DB 시험의 하위 통과 수로 대체하지 않습니다. 전체 5개 graph와 PLAN71·P7 잔여 범위는 유지합니다.


0156의 소유권 전환 대상 역할은 실제 조회에서 schema CREATE 권한이 false였습니다. [PostgreSQL의 소유권 전환 계약](https://www.postgresql.org/docs/16/sql-alterfunction.html)도 새 소유자에게 해당 권한을 요구합니다. 기존 SQL의 임시 권한 부여·회수와 적용 파일 checksum 보존을 함께 검토해야 합니다. [재현 입력과 기대 결과](evidence/checks/managed-pg-regression-cases.json)에 미해결 사례를 보존했습니다. 이는 추가 실행 통과 수가 아닌 후속 회귀 명세입니다.

## 5. 정리와 묶음 검사

**2026-11-05 14:49:58 KST**에 시험 결제 연결을 해제하고 프로젝트 삭제를 요청했습니다. SQL·Cloud Run 서비스/Job·Registry·Secret의 잔여는 각각 0개, 자동 백업 1개 제거 후 0개, 버킷도 0개였습니다. 상태 버킷의 이전 version까지 제거했습니다. 승인된 2시간 안에 이 조치를 마쳤으며 Dedicated와 새 모델 요청은 0회입니다. 실제 청구 확정액은 조회하지 못했습니다. **Terraform destroy는 성공이 아닙니다.** SQL API 잔여가 0인 상태에서도 서비스 네트워크 연결 삭제가 producer 사용 중(code 9)으로 거절됐습니다. 삭제된 프로젝트의 영구 삭제와 내부 네트워크 정리 완료는 미확인입니다. 프로젝트는 `DELETE_REQUESTED`, 결제는 `billingEnabled=false`로 재조회했습니다. 프로젝트 복구·재결제·이전 state 재사용은 하지 않습니다. 기존 프로젝트·무료 P0는 변경하지 않았고 Docker 엔진·로컬 이미지는 남겼습니다.

전체 `pnpm run verify:full`은 **2026-11-05 15:36:44 KST**에 exit 0으로 끝났습니다. 소스·설정 **10,329개**(staging README 포함), Markdown **734개**가 검사 전후 같았습니다. 백엔드: `12897 passed, 5077 skipped, 1 xfailed, 342 warnings, 79 subtests passed in 2082.42s (0:34:42)`. 보안: `1125 passed, 1052 skipped, 15798 deselected, 1 warning in 129.94s (0:02:09)`. 웹은 4682 passed·6 skipped입니다. 정적 검사·타입·Node·모바일·OpenAPI·웹 빌드도 통과했습니다. 일반 검사에서는 Docker opt-in·실모델 key/live flag를 제거하고 DB/KP는 loopback 9번 포트로 차단했습니다. 별도 실제 Docker 2개와 Cloud 진단 4회를 일반 suite의 skip과 구분합니다. Cloud 운영 인수는 미완료입니다.

[고정 입력·종료](evidence/full-gate.json), [전체 로그](evidence/checks/full-gate.log), [Cloud 읽기 전용 결과](evidence/checks/db-result-4.json), [정리 재조회](evidence/checks/cleanup-final.json), [기존 경고 비교](evidence/warning-review.json), [최종 재조회와 증분 bundle](evidence/closeout.json)을 보존합니다. 결과 문서는 전체 검사 종료 뒤에만 갱신했습니다. 이전 image 묶음 기준의 증분이며 전체 저장소 사본이 아닙니다.

관리형 DB의 0156/초기화 RLS 실패, 운영 API·Dedicated·실제 Agent 업무·Cloud 암호화/TTL/복구·사용자 화면 인수는 남아 있습니다. 일반 suite의 통과가 이 실제 실패를 해결했다는 뜻은 아닙니다.
