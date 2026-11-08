# PLAN76 서울 시험 환경 구성

이 root는 새 프로젝트에 구성할 합성 자료 시험 환경입니다. 기본 `provision=false`이며 자원 생성·GCP 접촉·비용 집행 승인을 담고 있지 않습니다. 프로젝트·결제 계정은 아직 미지정이고 D62-12도 유지합니다. 로컬에서는 backend를 끈 초기화, 문법 검증, **mock provider의 plan 검사**만 합니다. 실제 provider의 plan도 프로젝트 API를 조회할 수 있으므로 승인 전에는 실행하지 않습니다.

## T3 환경 분리 검토

환경 정의가 2개가 되어 `.infra/spec.md` D-005-R1의 T3 재검토 조건을 확인했습니다. Terraform 채택 자체는 기존 결정입니다. production의 9개 모듈과 state 주소를 유지하며 새 시험 root를 별도로 둡니다. 기존 `data`는 KP VM, `runtime`은 구 web·여러 Job/Scheduler, `network`는 NAT, `storage`·`secrets`는 production label을 함께 만듭니다. 이 조합을 그대로 재사용하면 첫 시험 범위와 비용 가정을 넘습니다. 그래서 최소 자원을 이 root에 선언하고 provider 버전·크기/지역 계약은 기존 lock과 `deploy/langsmith/staging-plan.json`을 공유합니다. production 모듈의 광범위한 조건 분기나 state 이동은 이번에 추가하지 않았습니다. 향후 환경이 더 늘면 공통 최소 모듈 추출을 검토합니다.

state는 승인된 별도 GCS 버킷의 `plan76/staging` prefix에 둡니다. 버킷 생성·접근 권한·versioning과 운영 state와의 분리는 실제 적용 전에 확인해야 합니다. `init -backend=false`는 이 준비를 인수했다는 뜻이 아닙니다.

## 포함 범위와 순서

1. **기반 구성:** 승인된 새 project ID·number, 비용 참조, trial ID와 2시간 안의 종료 시각을 지정한 뒤 `provision=true`로 구성합니다. 서울 VPC·Direct VPC subnet, private-only PostgreSQL 16 Enterprise 1 vCPU/3.75 GiB·SSD 20 GiB, 결과 GCS, Registry, 역할별 계정과 Secret 컨테이너를 선언합니다. NAT·KP VM·구 웹·Scheduler·LangSmith 자원은 만들지 않습니다. 이 문서는 실제 apply 지시가 아닙니다.
2. **DB 준비:** 새 DB 관리자·app·tenant 열거 역할과 권한을 승인된 초기화 절차로 만들고 DSN을 Secret Manager에 넣습니다. 값은 Terraform에 넣지 않습니다. 이미지 build/push 후 `runtime.migration_enabled=true`, 해당 image digest와 마이그레이션용 Secret version을 지정하면 migration Job만 먼저 만들 수 있습니다. 수동 실행 결과와 RLS·schema를 확인합니다. API/auth의 완료 표시가 없어서 migration 경로 자체를 사용할 수 없게 하는 순환 조건은 두지 않았습니다.
3. **API·dispatcher 배포:** 신규 시험 인증 프로젝트/issuer·사용자·회원, GCS·모델 정책·artifact/tool schema manifest와 기타 app adapter를 실제로 준비합니다. auth·migration·adapter 검토 참조, 동일한 digest image, `SERVICE_VERSION`, numeric secret versions를 제공한 뒤에만 `runtime.enabled=true`가 허용됩니다. API와 dispatcher는 기본 실행 OFF이며 Job 생성이 Job 실행을 뜻하지 않습니다.
4. **원격 실행:** 새 APAC Dedicated URL, 실제 실행 인수와 모델 예산 참조를 확인한 뒤에만 `runtime.execution_enabled`를 검토합니다. Terraform의 참조 문자열 검사는 증빙의 내용 검증을 대신하지 않습니다. 실제 모델 요청 수·토큰·금액은 tenant/run 정책과 별도 승인으로 제한해야 합니다. 이 root의 timeout은 모델 비용의 강제 상한이 아닙니다.

API에는 app DSN·가입 전용 `STOREOS_WORKSPACE_PROVISIONING_DSN`·모델 key·서명 key·내부 token을 각 버전 참조로 줍니다. 가입 전용 DSN은 `workspace_bootstrap` 로그인만 허용하며 전역 사용자·tenant 열거 권한과 역할 상속이 없습니다. migration에도 이 DSN을 전달해 0388 적용 뒤 로그인과 SCRAM 비밀번호를 설정합니다. dispatcher에는 별도 tenant 열거 DSN을 주며 가입 DSN과 모델 key를 주지 않습니다. migration에는 관리자 DSN·app DSN·가입 DSN·기존 LAB 검증 key 참조를 줍니다. API에 일반 service DSN이나 dispatcher에 모델 key를 주는 override는 허용하지 않습니다. 모델 tool schema는 Secret volume의 파일로, runtime artifact manifest는 버전 참조로 전달합니다. 실제 schema/executable digest의 일치는 런타임이 확인하며 이 문서만으로 인수하지 않습니다.

VPC와 Cloud Run은 같은 새 프로젝트에 둡니다. [공식 Direct VPC 가이드](https://docs.cloud.google.com/run/docs/configuring/vpc-direct-vpc)의 기본 Cloud Run Service Agent 권한을 전제로 하며 Shared VPC용 추가 IAM을 자동 부여하지 않습니다. 조직 정책이나 기존 설정이 기본 역할을 바꿨다면 실제 적용 전에 별도 권한 검토가 필요합니다.

`IDENTITY_PLATFORM_PROJECT_ID`는 새 프로젝트로 고정합니다. 기존 고객 issuer/key를 재사용하지 않습니다. 검토된 runtime을 켜면 실제 API 서비스 계정에 `firebaseauth.users.update` 한 권한을 가진 사용자 정의 역할을 연결합니다. 가입 후 tenant claim 동기화에 쓰며 사용자 목록·생성·삭제 권한은 포함하지 않습니다. 기본 기반 구성에는 이 역할과 연결을 만들지 않습니다. Identity Platform 초기화는 되돌릴 수 없고 provider가 반환한 client API key가 state에 들어갈 수 있어 이 trial root에서 계정 초기화·OAuth 공급자·인증 사용자를 자동 생성하지 않습니다. 별도 승인된 인증 준비와 실제 JWT 음성 반례 검증이 남습니다. 결제·메시지 등 외부 효과는 이번 합성 시험의 범위 밖입니다. 필요한 app adapter 설정이 준비됐다는 사실도 배포 전에 확인해야 하며 임의 stub으로 production 검사를 우회하지 않습니다.

2026-11-05 실제 시험에서 Cloud SQL의 postgres가 superuser가 아님을 확인했습니다. 관리자에게만 `cloudsql.pg_authid_select_role=postgres`를 설정하고 비밀번호 형식을 SCRAM으로 고정했습니다. API/app에는 카탈로그 조회를 허용하지 않습니다. Storage IAM도 실제 계정 리소스를 참조해 생성 순서를 보장합니다. 당시 Cloud migration은 0156 소유권 이전과 tenant 초기화 RLS에서 중단됐고 시험 프로젝트는 결제 해제·삭제 요청으로 종료했습니다. 이후 실제 로컬 PG16의 제한된 관리자와 새 이미지에서 migration 328개와 가입 전용 로그인·매장 등록을 검증했습니다. 운영 모드의 노무 검토 서명 누락 거절도 확인했습니다. 새 Cloud 환경의 전체 migration·인증·API·Dedicated·Agent 업무는 아직 인수하지 않았습니다. [후속 준비와 검증](../../../../docs/release/plan76/p6-redeploy/REPORT_redeployment_20261105.md)과 [이전 실제 시험](../../../../docs/release/plan76/p6-cloud/REPORT_trial_20261105.md)을 함께 봅니다.

## 로컬 검증

설치된 Terraform과 Google provider 6.50.0을 사용합니다. `TF_DATA_DIR`는 저장소의 무시된 scratch 경로를 지정합니다. 실제 자격증명이 없어도 다음 mock 검사는 실행할 수 있습니다.

```powershell
terraform -chdir=infra/terraform/envs/staging init -backend=false -input=false
terraform -chdir=infra/terraform/envs/staging validate
terraform -chdir=infra/terraform/envs/staging test
```

모든 `.tftest.hcl` run은 `mock_provider "google"`와 `command = plan`입니다. 실제 Cloud 구성·통신·사용자 흐름의 인수가 아닙니다. Secret **값**, `.tfstate`, 실제 `.tfvars`와 provider cache를 커밋하지 않습니다. 예시는 `terraform.tfvars.example`에 있으며 모든 실행 switch가 꺼져 있습니다.

## 종료·정리

trial 종료 시각은 검토·대사 정보이며 자동 삭제 작업이 아닙니다. API min 0/max 1, Job task/parallelism 1과 retry 0을 선언합니다. Job의 parallelism은 한 execution 안의 제한이며 서로 다른 수동 execution을 전역으로 제한하지 않습니다. 첫 시험의 최대 60회 수동 실행과 종료 시각은 담당자가 별도 통제해야 합니다.

`provision`은 자원 선언 여부이며 일시중지 버튼이 아닙니다. 이미 만든 환경에서 이를 false로 바꾸면 삭제 plan이 생길 수 있으므로 실행 중지에는 해당 실행 flag와 Job 접수 중단을 사용하고, 실제 제거는 승인된 plan을 따릅니다.

SQL의 Terraform/API 삭제 보호와 서비스·Job 삭제 보호는 기본 ON, GCS 강제 삭제는 OFF입니다. 정리 참조를 승인받고 `allow_cleanup`을 바꾸는 별도 검토가 필요하며 이 코드가 destroy를 자동 실행하지 않습니다. retained backup·PITR·GCS의 현재/이전/soft-deleted 객체·이미지·로그·Secret 보존과 과금을 실제 ID별로 확인해야 합니다. 기존 무료 P0와 production state는 정리 대상이 아닙니다. trial 2시간 비용 추정과 $5 제안은 청구 상한이 아니며 승인은 별도입니다.
