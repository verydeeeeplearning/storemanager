# 새 서울 시험 환경안과 비용 추정

기준일: 2026-11-04 · 요청: 새 서울 시험 환경안·견적 준비 · 자원 생성·비용 집행 미승인

2026-11-05 후속 구현: [staging Terraform root](../../../../infra/terraform/envs/staging/README.md)를 추가했습니다. 아래의 root 미구현 설명은 11월 4일 견적 시점 기록입니다. 현재 코드·검사 결과는 [후속 구현 기록](../p6-staging/REPORT_staging_20261105.md)을 따릅니다. 실제 자원·인증·migration/adapter 인수와 비용 승인은 여전히 미완료입니다. 아래 단가는 11월 4일 확인값이며 새 청구 견적을 조회한 것이 아닙니다.

## 1. 제안

서울 업무 API·DB와 시드니 LangSmith Dedicated를 연결하는 **2시간 합성 자료 시험**을 먼저 제안합니다. 계산한 비용은 **약 $2.88**이며 시험 예산 제안은 **$5**입니다. 실제 생성·기동·삭제 시각, 네트워크·로그·빌드 사용량에 따라 달라지는 추정입니다. $5는 아직 승인되지 않았으며 강제 청구 상한도 아닙니다. 이전 $0.20 승인은 로컬 실모델 8회 한도이며 Cloud 자원 비용에 적용하지 않습니다.

이전 GCP 프로젝트는 [운영 기록](../../../operations/GCP_ENVIRONMENT_STATUS.md)의 삭제 요청 상태를 유지합니다. 새 프로젝트를 사용하며 이름·ID·billing account는 미지정입니다. 이번에는 공개 가격표만 읽었고 GCP 프로젝트 API에 접촉하지 않았습니다. D62-12를 해제하거나 기존 계정을 복구하지 않습니다.

## 2. 구성과 업무 범위

| 구성 | 제안 | 연결·역할 |
|---|---|---|
| 서울 API | Cloud Run, `asia-northeast3`, 2 vCPU·2 GiB, min 0·max 1 | 현재 사용자 인증, 모델·도구 API, 기억 API, job/result·Case 조회를 제공합니다. API에는 app DSN만 주고 tenant 열거용 service DSN을 금지합니다. |
| 서울 dispatcher | Cloud Run Job, 2 vCPU·2 GiB, 동시 실행 1 | 처음에는 수동으로 최대 60 pass, pass당 timeout 30초를 가정합니다. app DSN과 전용 열거 service DSN을 가지며 모델 공급자 key는 갖지 않습니다. 상시 cron은 활성화하지 않습니다. |
| 업무 DB | Cloud SQL PostgreSQL 16 Enterprise, ZONAL, `db-custom-1-3840` | 1 vCPU·3.75 GiB, SSD 20 GiB, 사용 backup 10 GiB 가정입니다. migration·app RLS·service 역할을 따로 인수합니다. 공개 평문 DSN을 사용하지 않습니다. |
| 결과 Storage·이미지 | 서울 GCS와 Artifact Registry | 기존 GCS adapter, append-only dossier object와 읽기 권한·해시 대조를 확인합니다. Registry는 2 GiB를 가정합니다. |
| Agent 실행 | 기존 APAC workspace의 **새 Dedicated Small 1개** | manager·patrol·concierge·dossier·replay 5개 graph 선언을 유지합니다. 서울 API로 모델·도구를 실행하고 내장 DB checkpoint는 기존 결정대로 둡니다. 서울 업무 DB·모델 key를 Native에 넣지 않습니다. |
| 웹 | 후속 Vercel Pro, BFF `icn1` | Front는 `web/` 하나이며 LangSmith에 배포되지 않습니다. 1차 API·Agent 기술 인수 후 별도 preview와 환경 pin을 연결합니다. 기존 GCP web을 함께 배포하지 않습니다. |

1차는 실제 로컬에서 확인한 예약 patrol과 dossier 정상/중지 경로를 Cloud에 올려 검증하는 범위입니다. 합성 사실을 넣으며 실제 수집 서비스·Knowledge Plane VM은 포함하지 않습니다. 지원금 실제 발굴·매니저 production 실행·concierge 승인 재개·replay는 이 시험만으로 인수할 수 없습니다. 전체 5개 graph·64개 기능과 공통 기반의 범위는 유지합니다.

기존 production Terraform root는 바로 apply할 수 없습니다. KP VM·구 Cloud Run web·여러 job·sandbox·Identity Platform을 함께 생성하는 구성입니다. Cloud SQL 모듈의 삭제 보호도 하드코딩돼 있어 2시간 정리 계획과 대조해야 합니다. 새 staging root 또는 명시적 overlay는 **아직 구현하지 않았습니다.** [구성 JSON](../../../../deploy/langsmith/staging-plan.json)은 계산·검토 입력이며 적용 가능한 Terraform plan이 아닙니다.

공개 API는 현재 Identity Platform/Supabase 검증 계약에 맞는 **새 시험용 issuer·audience·test 계정**을 구성해야 합니다. 제품 auth verifier 구현이 존재한다는 것과 새 프로젝트 인증이 준비됐다는 것은 다릅니다. 기존 운영 인증 host·고객 key를 임의 재사용하지 않습니다. GCS·Cloud SQL·결제 adapter는 현재 구현을 사용하되 환경별 설정과 자격을 인수합니다. 외부 결제·메일·문자 발송은 차단하며 실운영 공급자 효과를 발생시키지 않습니다.

## 3. 비용 가정과 계산

할인·무료 크레딧을 차감하지 않은 USD 기준입니다. FX·세금·모델 추론·기존 Plus 구독료·Vercel·KP VM은 제외합니다. 지역 선택이 없는 기본 가격표 대신 **Seoul 선택 상태의 공식 표**를 읽었습니다. [Cloud SQL Seoul](evidence/pricing/plan76-cloudsql-seoul-20261104.md)과 [Cloud Run Seoul](evidence/pricing/plan76-cloudrun-seoul-20261104.md)을 보존합니다.

| 항목 | 단가 또는 가정 | 2시간 시험 | 월 유지 가정 |
|---|---|---:|---:|
| Dedicated Small 1개 | $0.5335/시간 | $1.0670 | $384.1200 |
| Cloud SQL·SSD·backup | CPU $0.0537/시간, RAM $0.0091/GiB·시간, SSD $0.00030274/GiB·시간, backup $0.000142466/GiB·시간 | $0.1906 | $68.6192 |
| Cloud Run API | active CPU $0.0000336/vCPU·초, RAM $0.0000035/GiB·초 | $0.5342 | $8.0136 |
| dispatcher Job | CPU $0.0000216/vCPU·초, RAM $0.0000024/GiB·초 | $0.0864 | $5.1840 |
| Registry | 2 GiB × $0.000136986/GiB·시간 | $0.0005 | $0.1973 |
| 기타 예비액 | build·GCS·로그·네트워크·secret 사용량 등, 확정 SKU 합계가 아닌 가정 | $1.0000 | $10.0000 |
| **합계** | 2시간 뒤 새 시험 자원을 정리 / 월은 720시간 | **$2.8788** | **$476.1341** |

시험 API는 2시간 내내 active인 경우를 계산했습니다. dispatcher는 60 × 30초 = 0.5시간입니다. 월 API와 dispatcher는 각각 active 30시간을 가정했습니다. 따라서 월 추정은 24시간 부하 시험 견적이 아닙니다. Cloud SQL·Dedicated는 일을 하지 않아도 유지 시간에 따라 과금될 수 있습니다. 생성 대기·정리 지연·삭제 후 backup/로그 보관분은 실제 청구에서 달라질 수 있습니다.

근거는 공식 [Cloud Run 가격](https://cloud.google.com/run/pricing), [Cloud SQL 가격](https://cloud.google.com/sql/pricing), [Artifact Registry 가격](https://cloud.google.com/artifact-registry/pricing), [LangSmith LSU 과금](https://docs.langchain.com/langsmith/billing)입니다. Dedicated는 무료 Serverless 1개 혜택과 다릅니다. 기존 무료 P0는 유지하며 교체·삭제하거나 무료 배포를 추가 생성하지 않습니다.

후속 Front용 [Vercel Pro](https://vercel.com/pricing)는 기본 월 $20와 추가 사용량을 별도로 봅니다. 이를 더한 단일 staging 시나리오는 월 약 **$496.14**입니다. 운영까지 staging·production Dedicated 2개를 상시 두면 **Dedicated만 월 $768.24**이며 서울 API·DB·Vercel·모델·운영 backup 등을 더해야 합니다. 현재 사용자의 Plus 결제는 이미 있는 구독이며 새 Dedicated 유지 비용을 없애지 않습니다.

Cloud Scheduler는 첫 시험에서 만들지 않습니다. 후속 도입 시 공식 단가는 job당 31일 $0.10이며 무료 3개는 billing account 전체에서 공유합니다. 정지된 job도 과금 대상이므로 무료를 전제하지 않습니다. [Scheduler 가격](https://cloud.google.com/scheduler/pricing)을 따릅니다.

오프라인 재계산은 `uv run --frozen --no-sync python scripts/checks/check_plan76_cloud_plan.py`로 합니다. [계산 결과](evidence/cloud-plan-check.json)는 `configuration_valid=true`, `network_calls=0`, `ready_to_provision=false`입니다. `--require-ready`는 미승인·미구성 상태에서 exit 2로 막힙니다. 이 검사는 배포나 청구 상한 장치가 아닙니다.

## 4. 실제 생성 전에 준비할 것

1. 새 project ID·billing account·담당자를 지정하고 D62-12 해제 범위, resource 생성, 최대 보유 시간과 정리·backup 보존 범위를 승인받습니다. 원화 금액은 적용 환율을 정한 뒤 별도로 계산합니다.
2. production과 분리된 staging Terraform root를 작성합니다. SQL private 연결·Cloud Run 실행 계정·IAM·GCS·Registry·Secret Manager와 migration 역할을 구분합니다. 구 web·KP VM·상시 scheduler가 끼어들지 않는 plan을 제시합니다.
3. API/dispatcher/Native의 secret 이름과 권한을 분리합니다. artifact manifest·tool schema manifest를 같은 executable digest로 고정하고 새 auth issuer·test 계정과 tenant/store를 만듭니다. 공개 API에는 service DSN을 주지 않습니다. schema와 GCS 결과 권한을 검증합니다.
4. 실제 생성·Dedicated 배포를 승인된 범위에서 진행합니다. 먼저 원격 플래그 OFF 상태의 health·인증·migration을 확인한 뒤 합성 tenant만 열어 예약→도구→PG receipt, dossier→Storage→Case API, 중지·중복 대사를 확인합니다. 실제 모델의 새 요청 한도는 별도 비용 승인과 journal로 정합니다.
5. 배포된 trace를 직접 조회해 입력·도구·응답·지연·사용량·DB/파일/화면을 대조합니다. checkpoint 암호화·TTL·tenant 음성 반례·삭제·복구와 재시작 뒤 기존 operation 대사를 확인합니다. 2시간 시험은 장기 보존·24시간 운영 검증을 대체하지 않습니다.

## 5. 정리·복귀와 남은 인수

시험 시작 전에 생성 자원의 ID·label과 종료 시각을 기록합니다. 장애 시 새 접수와 dispatcher를 끄고 accepted operation을 새로 만들지 않은 채 기존 상태를 조회합니다. 원격 진행 중인 업무를 local로 무조건 재실행하지 않습니다. 기존 P0 ID `30397c7a-433a-4300-be7a-6627f2859672`는 정리 대상에서 제외합니다.

정리 승인이 포함된 새 시험 자원만 삭제하며 SQL 삭제 보호·retained backup·object·image·로그·Secret 보존 정책을 실제 ID별로 확인해야 합니다. 삭제 요청, 실제 삭제, 남은 과금 자원을 구분해 재조회합니다. 이 문서는 아직 삭제 권한을 부여하지 않습니다. alerts-only 예산 경보는 청구를 강제 중단하지 않으므로 제한된 instance 수·실행 횟수·보유 시간과 종료 확인을 함께 둡니다. [Google 예산 문서](https://docs.cloud.google.com/billing/docs/how-to/budgets)의 경보와 지원 서비스별 spend cap을 혼동하지 않습니다.

현재 소유자·경보 수신자·새 환경은 미지정입니다. 운영 모니터링은 미작동 상태로 남깁니다. Cloud 암호화·삭제·복구, Vercel preview/사용자 화면, 전체 graph 소유자·production capability·만료/철회 복구, 수집 재개·재계획을 사람이 대신하지 않는 경험을 확인해야 제품 인수를 마칠 수 있습니다.
