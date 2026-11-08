# PLAN76 서울 시험 환경 구성 코드 검증

기준일: 2026-11-05 · 상태: 구성·패키징 구현과 묶음 전체 게이트 통과, 실제 Cloud/컨테이너 인수 미완료 · W 미커밋

후속 사용자 지시로 Docker를 켜 실제 빌드·격리 기동을 진행했습니다. 이 문서의 daemon 부재·`26b923…` hash는 당시 이력이며 최신 ABI 수정과 결과는 [실제 이미지 기록](../p6-image/REPORT_images_20261105.md)을 따릅니다. 실제 운영/Cloud 인수는 여전히 미완료입니다.

## 1. 구현 범위

사용자가 남은 구현 설명 뒤 “좋아 구현진행하자”라고 지시해 서울 시험 환경 구성 코드부터 구현했습니다. [staging root와 운영 설명](../../../../infra/terraform/envs/staging/README.md)을 추가했습니다. 실제 프로젝트·결제 계정은 미지정이며 D62-12·자원·배포·비용 승인 경계는 유지합니다. 실제 GCP provider plan/apply, 프로젝트 API, LangSmith 새 자원, 커밋·푸시는 실행하지 않았습니다. 공개 공식 문서와 provider registry만 조회했습니다.

production의 기존 모듈·state 주소·workflow 활성화는 바꾸지 않았습니다. 두 번째 환경 정의에 따른 T3 검토를 README와 [PLAN62](../../../plans/PLAN_62_production_platform_v2.md)에 기록했습니다. 기존 복합 모듈의 KP VM·구 웹·상시 Job/Scheduler·NAT와 고정 production label을 시험 환경에 함께 가져오지 않도록 root를 분리했습니다. 코드 존재와 실제 자원 존재를 구분합니다.

## 2. 구성과 준비 경로

| 단계 | 코드의 동작 | 실행 조건 |
|---|---|---|
| 기본 | Google 자원·API·Job의 생성 계획은 0이며 원격 실행 OFF | `provision=false`, runtime/migration/execution OFF |
| 기반 구성 | 서울 VPC·subnet, private-only PG16 Enterprise·SSD 20 GiB, GCS·Registry·3개 서비스 계정·Secret 컨테이너 | 새 ID·number, GCP 접촉/생성/비용 참조와 2시간 안의 trial 종료 시각 |
| migration | 같은 immutable image의 수동 migration Job만 준비 | `migration_enabled`, image digest와 관리자/app/LAB Secret version |
| API·dispatcher | API 서비스와 한 차례 수동 dispatcher Job 정의 | 인증·DB·adapter 검토 참조, 같은 image·SERVICE_VERSION·숫자로 고정한 Secret versions |
| 원격 실행 | API는 dispatch OFF, 별도 dispatcher만 dispatch 역할 | 별도 실행·모델 예산 검토 참조와 실제 APAC Dedicated URL |

마이그레이션 작업을 API 인수 뒤에만 만들게 하면 DB를 준비할 정상 경로가 없어집니다. 이를 피하려고 `migration_enabled`를 API 배포와 분리했고, 인증/API 검토 참조가 없어도 승인된 기반·이미지·DB 자격으로 schema 준비를 먼저 할 수 있는 plan을 검사했습니다. Job 정의가 Job 실행을 뜻하지 않습니다. `runtime.enabled`는 실제 adapter 인수의 증명도 아닙니다. 참조 문자열의 내용과 실제 결과는 적용 전에 별도로 확인해야 합니다.

Secret은 컨테이너와 역할별 접근만 선언하며 값을 Terraform에 넣지 않습니다. API에는 tenant 열거 service DSN을 주지 않고 dispatcher에는 모델 key를 주지 않습니다. migration은 별도 관리자/app/LAB 자격만 받습니다. tool schema는 Secret volume 파일, artifact manifest는 Secret version을 통해 전달합니다. 일반 env로 production 가드·원격 dispatch·자동 tracing을 약화시키는 override도 검사했습니다.

DB 공개 IP는 OFF, TLS는 ENCRYPTED_ONLY, disk 자동 증설은 OFF입니다. GCS 공개 접근은 차단하고 균일 IAM·versioning을 사용합니다. SQL의 Terraform/API 삭제 보호, 서비스·Job 삭제 보호는 기본 ON이며 cleanup 참조 없이 해제할 수 없습니다. GCS의 강제 내용 삭제는 계속 OFF입니다.

`provision=false`는 이미 생성한 환경의 일시중지가 아닙니다. 상태가 있는 환경에서는 삭제 plan을 만들 수 있습니다. 기본/실행/삭제 의미와 실제 plan을 확인해야 합니다. trial 만료·수동 실행 60회 가정·Job parallelism은 전역 청구 상한이나 자동 삭제가 아닙니다. retained backup·객체 버전/soft delete·image·로그·Secret의 잔여 보관과 과금은 실제 정리 때 확인합니다.

## 3. 패키징과 실행 신원

기존 API Dockerfile에는 `run_agent_dispatcher.py`가 없었습니다. 공유 API/dispatcher 이미지에 진입점을 추가하고, 해당 파일 bytes를 `EXECUTABLE_BUNDLE_FILES`에 포함했습니다. 별도 OKF 이미지도 같은 입력을 갖도록 보완했습니다. 현재 필수 파일은 10개이며 dispatcher bytes 변경 시 실제 digest 계약이 바뀌는 회귀를 추가했습니다.

이 변경으로 실행 코드 해시가 달라집니다. 이전 [P6-C 실모델 기록](../p6c-live/REPORT_live_20261104.md)의 manifest를 새 이미지에 그대로 재사용하면 안 됩니다. 새 image digest·SERVICE_VERSION·runtime/tool schema manifest와 DB의 frozen identity를 다시 결속해야 합니다. 이전 run을 새 코드로 임의 재실행하지 않습니다. API와 두 Job은 같은 image digest를 사용하며 mutable tag는 허용하지 않습니다.

Docker daemon은 `dockerDesktopLinuxEngine` pipe 부재로 사용할 수 없었습니다. 실제 image build·컨테이너 기동은 하지 못했습니다. Dockerfile의 COPY 범위와 공통 hash 입력 검사는 통과했지만 이를 컨테이너 실행 확인이라고 보고하지 않습니다. 호스트의 실제 dispatcher 진입점을 OFF 상태로 실행해 코드 2·명시적 거절 로그를 확인했습니다. 이는 실제 Agent 업무 실행 trace가 아닙니다.

`.dockerignore`에는 trial의 `tmp`·Terraform provider cache/state/plan·실제 tfvars를 추가로 제외했습니다. 이미지 context에 로컬 운영 자료가 섞이지 않도록 한 조치이며 실제 Docker build의 내용 검사를 대신하지 않습니다.

## 4. 검사와 증거

Terraform CLI 1.15.8과 Google provider 6.50.0을 사용했습니다. 기존 production provider lock과 호환되는 버전을 새 root에서 고정했고 root Python·pnpm lock이나 공유 `.venv`는 바꾸지 않았습니다. P2 독립 Python 환경을 재사용했습니다.

- backend를 끄고 readonly lock 초기화, `terraform fmt -check`, `validate`가 통과했습니다.
- Google mock provider의 **plan 16개**가 통과했습니다. 기본 OFF, 승인/대상/기한 누락, private TLS·크기, Secret 분리·숫자 version, migration 선행, 승인 전 실행 차단, cleanup과 승인된 실행 역할 분리를 확인했습니다. 존재하지 않는 credential 경로를 지정했습니다. 실제 provider apply·프로젝트 자원 검증은 아닙니다.
- 패키징·runtime hash·Terraform 구조·비용 구성 관련 최종 단위 **41 passed·1 skipped**입니다. skip은 호스트의 symlink 생성 조건입니다. 배포·runtime·아키텍처 경계의 확장 회귀도 **731 passed·1 skipped**로 통과했고, 이후 image context 제외의 추가 국소 검사를 포함한 결과가 앞의 41개입니다.
- 격리 PG 16.15에서 실행 신원 JSON의 rolling-write·등록/승격·automation/canary 계약 **3 passed**입니다. 이 검사는 pg_admin으로 실제 trigger·JSON 쓰기 계약을 확인했으며 app 역할의 RLS/Agent 경로 인수를 대신하지 않습니다. 평가 DB는 종료했습니다.
- 호스트 dispatcher OFF와 미승인 Cloud 준비 검사 `--require-ready`는 각각 의도한 **exit 2**였습니다. Terraform root 구현 flag만 true이며 프로젝트·인증·adapter·비용 준비까지 true로 바꾸지 않았습니다.
- [전용 CI](../../../../.github/workflows/plan76-staging.yml)는 read-only 권한, backend OFF, mock plan만 작성했습니다. Google auth·OIDC 발급·real plan/apply는 없고 실제 원격 CI 실행은 하지 않았습니다. checkout/setup action은 commit SHA, Terraform은 1.15.8로 고정했습니다.

최초 RED는 staging root와 dispatcher image 진입점 부재 2건, 후속 RED는 실행 hash 누락과 두 번째 환경 재검토 2건입니다. 첫 Terraform 검사에서는 Storage location 대소문자와 list/tuple 기대값 2건을 계약에 맞게 고쳤습니다. 모두 구성/시험 실패이며 제품 Agent의 판단 실패로 분류하지 않습니다. [검사 로그](evidence/checks/)를 보존합니다.

최종 전체 `pnpm run verify:full`은 **2026-11-05 10:59:45 KST**에 exit 0으로 끝났습니다. 소스·설정 **10,328개**, Markdown **732개**가 검사 전후 같았습니다. 백엔드: `12891 passed, 5075 skipped, 1 xfailed, 342 warnings, 79 subtests passed in 1834.14s (0:30:34)`. 보안: `1125 passed, 1052 skipped, 15790 deselected, 1 warning in 108.20s (0:01:48)`. 웹 단위는 4682 passed·6 skipped입니다. 정적 검사·타입·OpenAPI·Node·모바일·웹 빌드도 통과했습니다. 일반 전체 검사에서 DB/KP는 loopback 9번 포트로 차단했고 key/live flag를 제거했습니다. 실제 PG 계약 3개와 Terraform mock 16개는 별도 검사입니다.

[고정 입력·종료 기록](evidence/full-gate.json), [전체 로그](evidence/checks/full-gate.log), [최종 재조회와 증분 bundle](evidence/closeout.json)을 확인합니다. 결과 문서만 검사 종료 뒤 갱신했고 코드 입력은 유지했습니다. 이번 고정 범위는 이전 P6-C에 두 Dockerfile과 `.dockerignore`를 추가했습니다. bundle은 P6-C 기준의 증분과 새 고정 범위의 파일을 담으며 전체 저장소 사본은 아닙니다.

`awaiting_impl` 수집은 0개였으며 실제 Cloud·image build·Agent 업무 trace의 미검증 범위를 완료로 바꾸지 않습니다.

[버전·검사 경계·실행 코드 해시](evidence/qualification.json)를 보존합니다. 현재 코드 해시는 `sha256:26b923540d6b2dc2650ff4570e63eab3922d3ff0d9f0c404d43aee21ec205e03`이며 실제 빌드된 image digest는 아닙니다. Node 14개·동결 모바일 61개가 통과했고 웹 린트의 기존 35 warnings도 기록했습니다. Python 종료의 pool 정리 16개·닫힌 logging stream 32개, JSDOM navigation 미지원 12개는 이전 P6-C와 유형·건수가 같습니다. [비교 기록](evidence/warning-review.json)을 따르며 해당 원인을 새로 규명하거나 해결했다고 표시하지 않습니다.

## 5. 실제 적용 전에 남은 항목

실제 project/billing·state 버킷/권한/versioning, Identity Platform 초기화·시험 사용자·JWT 음성 반례, DB 관리자/app/열거 역할, Secret 값·버전·artifact와 image 결속, API의 실제 adapter 설정과 startup, 수동 Job 실행, 새 Dedicated·Cloud checkpoint 암호화/TTL/격리·삭제/복구·trace/DB/화면 인수가 남습니다. Firebase 초기화는 되돌릴 수 없고 client API key가 state에 들어갈 수 있어 이 root가 자동 생성하지 않습니다. 같은 프로젝트 VPC의 기본 Cloud Run Service Agent 권한과 조직 정책도 실제 적용 전에 확인합니다.

운영 tracing은 자동 활성화하지 않았고 새 유료 모델 요청은 없습니다. 이전 실모델 6회를 새 코드/Cloud 인수로 바꾸어 기록하지 않습니다. Front Vercel 대상·운영 매니저 admission·실제 승인/replay 소유자·장시간/만료/철회 복구·P7 이후와 PLAN71 미결도 유지합니다. 운영 모니터 담당·경보 수신은 미구성입니다.

공식 근거: [Terraform provider mocks](https://developer.hashicorp.com/terraform/language/tests/mocking), [Google provider 6.50 Job](https://raw.githubusercontent.com/hashicorp/terraform-provider-google/v6.50.0/website/docs/r/cloud_run_v2_job.html.markdown), [Service](https://raw.githubusercontent.com/hashicorp/terraform-provider-google/v6.50.0/website/docs/r/cloud_run_v2_service.html.markdown), [Identity Platform config](https://raw.githubusercontent.com/hashicorp/terraform-provider-google/v6.50.0/website/docs/r/identity_platform_config.html.markdown), [Direct VPC](https://docs.cloud.google.com/run/docs/configuring/vpc-direct-vpc). 설치 schema의 `validate`·mock plan과 대조했으며 현재 Cloud의 실제 응답을 확인한 것은 아닙니다.
