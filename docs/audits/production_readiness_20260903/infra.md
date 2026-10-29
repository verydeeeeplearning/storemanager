> 2026-10-29 정리: 종료 고객과 폐쇄 환경의 식별정보를 제거했습니다. 아래 내용은 작성 당시의 기록입니다.

# 프로덕션 운영 감사 · retired-project

감사 방식: Terraform 전수 정독 + 라이브 gcloud / Monitoring REST / Secret Manager REST 조회.
읽기 전용을 유지했다. 파일을 고치지 않았고 상태를 바꾸는 명령을 실행하지 않았다.

## 0. 한 줄 결론

"아직 한 번도 기동한 적이 없다"는 정확하지 않다. Terraform apply 는 이미 여러 번 돌았고
(state serial 19, 자원 152개), Cloud SQL 과 GCE 가 24시간 과금 중이다. 그런데 선언된 자원
19개가 실재하지 않고, 그중에는 Cloud Scheduler 7개 전부와 알림 파이프라인의 유일한
소비자가 포함된다. 이 시스템은 요청을 하나도 처리하지 않으면서 돈을 쓰고, 자기가 고장 났다는
사실을 아무에게도 알리지 못한다.

핵심은 설계 결함이 아니다. 알림 파이프라인·표류 감지·카나리 배포·부재 감시는 전부 옳게
설계돼 있고, 각 모듈 주석은 자기가 밟을 함정까지 미리 적어 두었다. 문제는 그 장치들이
켜지지 않았다는 것이며, "선언했다"와 "작동한다" 사이를 재는 절차가 없다는 것이다.

---

# 관측 · 오류가 사람에게 도달하는가

### [치명적] 알림 토픽에 구독자가 0이다 · 발생한 알림이 전부 폐기되고 있다

- 근거
  - gcloud pubsub topics list-subscriptions storeos-ops-alerts --project=retired-project -> "Listed 0 items."
  - gcloud pubsub subscriptions list --project=retired-project -> 프로젝트 전체에 storeos-ops-alerts-dead-letter-hold 하나뿐이고, 그것은 죽은편지 토픽에 붙어 있다.
  - 선언 위치: infra/terraform/modules/ops/main.tf:101-130 (google_pubsub_subscription "alerts"). 적용되지 않았다.
  - Monitoring REST timeSeries 조회: logging.googleapis.com/user/storeos/job_failed 가 9건 기록돼 있다. 알림 정책 임계는 900초 창에서 0 초과(modules/observability/main.tf:67-75)이므로 이미 발화했다.
- 지금 상태: 알림 정책 5개와 채널 1개가 활성이다. 채널은 storeos-ops-alerts 토픽으로 발행한다. 그 토픽에는 구독자가 없다. Pub/Sub 은 구독자 없는 토픽의 메시지를 즉시 버린다. 죽은편지 경로도 존재하지 않는 구독에 붙어 있으므로 작동하지 않는다(num_undelivered_messages = 0).
- 프로덕션에서 무엇이 터지나: 이미 터졌다. Job 9종이 전부 실패했고 알림이 발화했으나 아무 기록도 남지 않았다. 앞으로도 5xx 폭증·tick 실패·outbox 최종 실패가 같은 경로로 사라진다. 대시보드는 정상으로 보이고, 알림 0건과 문제 0건이 구별되지 않는다.
- 역설: modules/observability/main.tf:146 이 "구독이 없으면 토픽은 메시지를 버린다"고 직접 적어 두었다. 실패 양식을 알고 있었는데 그 자원이 적용되지 않았고, 적용 여부를 확인하는 절차가 없었다.
- 고치는 법: module.ops 대상으로 apply 를 다시 돌려 구독을 만든다. 재발 방지로, 배포 후 게이트에서 topics list-subscriptions 결과가 1 이상인지 검사한다.

### [높음] tick 부재 알림이 구조적으로 발화할 수 없다

- 근거
  - 선언: infra/terraform/modules/observability/main.tf:219-246 (condition_absent, absence_duration = "900s").
  - 라이브: logging.googleapis.com/user/storeos/tick_completed 의 timeSeries 0개 (Monitoring REST, 2026-09-01~09-03 구간).
  - 공식 문서 https://docs.cloud.google.com/monitoring/alerts/metric-absence (2026-09-03 조회) 원문: "The condition won't be met when the subsystem that writes metric data has never written a data point."
- 지금 상태: 지표에 데이터가 한 번도 들어온 적이 없으므로 시계열이 존재하지 않고, 부재 조건은 감시할 대상 자체가 없다.
- 프로덕션에서 무엇이 터지나: 가장 중요한 순간에 침묵한다. 최초 기동에서 tick 이 한 번도 성공하지 못하면 이 알림은 발화하지 않는다. 즉 "루프가 처음부터 돌지 않는다"를 못 잡고 "돌다가 멈췄다"만 잡는다. 지금이 정확히 그 상태다.
- 모듈 자신이 이 함정을 알고 있었다. modules/observability/main.tf:3-7 이 "발화 0건과 한가함이 같은 그림이다"라며 부재 감시를 도입했는데, 부재 감시 자체가 같은 함정을 한 단계 안쪽에 갖고 있다.
- 고치는 법: cloudscheduler.googleapis.com/job/attempt_count 나 worker 요청 수를 함께 감시하면 "스케줄러가 아예 없다"와 "쳤는데 실패한다"가 구분된다. 또는 배포 후 게이트에서 tick 을 1회 강제 실행해 시계열을 만든다.

### [높음] Cloud SQL 과 GCE 를 감시하는 알림이 하나도 없다

- 근거: Monitoring REST alertPolicies 전수 조회 결과 5개다 — api_5xx, tick_failed, outbox_dead_letter, job_failed, "tick_completed 신호 없음". 전부 Cloud Run 로그 기반이다.
- 감시하지 않는 실패 유형

  | 실패 유형 | 지금 신호 | 결과 |
  |---|---|---|
  | Cloud SQL CPU·메모리 포화 | 없음 | api 지연 후 5xx 로만 간접 인지 |
  | Cloud SQL 커넥션 고갈 | 없음 | 확장 항목이 발생해도 직접 신호 없음 |
  | Cloud SQL 디스크 포화 | 없음 | 자동 확장이 무한이라 대신 비용이 샌다 |
  | Cloud SQL 인스턴스 다운 | 없음 | 업타임 체크도 미생성 |
  | GCE 지식 플레인 다운 | 없음 | 지식 검색이 조용히 빈 결과를 낸다 |
  | web 표면 장애 | 없음 | 사용자만 안다 |
  | ops-relay 장애 | 없음 | 알림 소비자가 죽어도 알 수 없다 |
  | 배포 실패·리비전 준비 실패 | 없음 | 지금 실증되고 있다 |

- 프로덕션에서 무엇이 터지나: 데이터 평면 장애가 항상 애플리케이션 5xx 로 번역돼 도달한다. 원인 층과 증상 층이 달라 진단이 매번 처음부터 시작된다. web 은 5xx 지표조차 없어 완전한 사각지대다.
- 고치는 법: Cloud SQL 4종(database/cpu/utilization, database/memory/utilization, database/disk/utilization, database/postgresql/num_backends), GCE 2종(instance/uptime, 디스크 사용률), web 5xx 지표를 추가한다. 업타임 체크는 api 와 web 양쪽에 세운다.

### [높음] 배포 실패가 사람에게 도달하지 않는다 · 지금 실증되고 있다

- 근거: gcloud run services describe store-os-api -> reason: SecretsAccessCheckFailed. 최종 배포 2026-09-03T10:44 이후 알림 기록 없음.
- 시크릿 실측 (Secret Manager REST versions 전수 조회)

  | 상태 | 항목 |
  |---|---|
  | 버전 없음 9종 | kp-app-database-url · lab01-trusted-reviewer-keys · langfuse-secret-key · mcp-manifest-json · sandbox-control-endpoint · storeos-scoped-credentials-json · supabase-publishable-key · supabase-service-role-key · supabase-url |
  | 버전 있음 13종 | 나머지 |

  docs/operations/REMAINING_WORK_20260903.md:14 는 "시크릿 15개 비어 있음"이라 적었으나 그 뒤 값이 채워져 현재는 9개다.
- 프로덕션에서 무엇이 터지나: 리비전이 준비 실패하면 Cloud Run 은 직전 정상 리비전을 계속 서빙한다. 정상 가동 중이라면 배포가 실패해도 사용자에게는 아무 변화가 없고, 새 코드가 나가지 않은 것을 아무도 모른다. 배포 성공으로 착각한 채 다음 작업이 그 위에 쌓인다.
- 고치는 법: 워크플로가 update-traffic 뒤에 리비전 Ready 조건을 검사하고 실패 시 job 을 실패시킨다.

---

# 누락 자원 · 선언과 실재의 차이

### [치명적] 선언된 자원 19개가 실재하지 않는다 · Cloud Scheduler 7개 전부 포함

- 근거
  - state 인벤토리(gs://retired-state-bucket/envs/prod/default.tfstate, serial 19, 인스턴스 152개)에 google_cloud_scheduler_job 0건.
  - gcloud scheduler jobs list --project=retired-project --location=asia-northeast3 비어 있다. asia-northeast1, us-central1 도 비어 있다.

  | 자원 | 선언 | 실재 | 누락 | 선언 위치 |
  |---|---|---|---|---|
  | google_cloud_scheduler_job | 7 | 0 | 7 | modules/runtime/main.tf:474,502 |
  | google_cloud_run_v2_job_iam_member | 6 | 0 | 6 | modules/runtime/main.tf:460-468 |
  | google_cloud_run_v2_service_iam_member | 4 | 1 | 3 | modules/runtime/main.tf:367,377,386 · modules/ops/main.tf:93 |
  | google_monitoring_uptime_check_config | 1 | 0 | 1 | modules/observability/main.tf:251 |
  | google_monitoring_alert_policy | 6 | 5 | 1 | modules/observability/main.tf:273 (업타임) |
  | google_pubsub_subscription | 2 | 1 | 1 | modules/ops/main.tf:101 |

- 프로덕션에서 무엇이 터지나: 시크릿을 다 채우고 앱이 떠도 자율 루프는 영원히 돌지 않는다. /tick 을 칠 주체가 없고, 공고 인입·조사 워커·관측 투영·자동화 스케줄러·지식 인입·지식 파기 6종을 실행할 주체도 없다. 사용자에게는 오류가 아니라 침묵으로 보인다. Job 실행 이력 0회는 결과이지 원인이 아니다.
- 원인 추정: 누락 자원이 전부 Cloud Run 속성(.uri, .name)을 참조한다. Cloud Run 서비스가 SecretsAccessCheckFailed 로 준비 실패했으므로 apply 가 그 지점에서 멈추고 하류 자원이 만들어지지 않았다. 추정이며 apply 로그를 보지 못했다.
- 고치는 법: 시크릿을 채워 서비스가 준비 상태에 도달한 뒤 apply 를 완주시킨다. 그리고 완주 여부를 판정하는 게이트를 둔다. 배포 후 terraform plan -detailed-exitcode 가 0을 반환하는지 검사하면 부분 적용이 다음 배포까지 방치되지 않는다.

### [치명적] api 서비스에 invoker 바인딩이 없다 · 앱이 떠도 누구도 호출할 수 없다

- 근거
  - gcloud run services get-iam-policy store-os-api --region=asia-northeast3 --project=retired-project -> bindings: null
  - 같은 명령을 store-os-web 에 실행하면 allUsers / roles/run.invoker 가 나온다.
  - 선언 위치: modules/runtime/main.tf:367-375(api allUsers), :386-392(worker->tick SA), modules/ops/main.tf:93-99(relay->push SA).
- 지금 상태: 공개돼야 할 api 가 비공개이고 web 만 공개다. worker 와 ops-relay 의 호출자 바인딩도 없다.
- 프로덕션에서 무엇이 터지나: 시크릿을 채워 api 가 정상 기동해도 모든 요청이 403 이다. web(BFF)이 서버 사이드로 api 를 부를 때도 403 이다. 증상은 "앱이 안 뜬다"가 아니라 "떴는데 전부 403"이므로, 시크릿 문제를 다 고친 뒤에 새 문제로 나타난다.
- 고치는 법: 위 apply 완주로 해소된다. 다만 api 를 allUsers 로 여는 것 자체는 네트워크 절에서 재검토 대상이다.

---

# 장애 복구 · 백업과 복원

### [치명적] 지식 플레인 DB에 백업이 하나도 없다 · 프로비저닝 코드 부재와 겹쳐 복구 경로가 양방향으로 없다

- 근거
  - gcloud compute resource-policies list --project=retired-project -> "Listed 0 items."
  - gcloud compute snapshots list --project=retired-project -> "Listed 0 items."
  - gcloud compute disks describe storeos-kp-db-data --zone=asia-northeast3-a -> resourcePolicies 필드 자체가 없다. 크기 50GB, pd-ssd.
  - gcloud compute instances describe storeos-kp-db -> deletionProtection: false
  - Terraform 전수 grep(--include=*.tf, snapshot_schedule|resource_policy) -> 0건.
  - infra/terraform/modules/data/main.tf:91 주석이 "관리형이 아니므로 백업과 패치가 우리 몫이다"라고 적었으나, 그 몫을 수행하는 자원이 선언조차 되지 않았다.
- 코디네이터가 측정한 사실과 겹친다: VM 이 맨 Debian 12 이고 프로비저닝 코드가 없다. 두 사실을 합치면 지식 플레인은 코드로 재구축할 수도 없고 백업으로 복원할 수도 없다. 복구 경로가 양방향으로 존재하지 않는다.
- 프로덕션에서 무엇이 터지나: 영역 장애·디스크 손상·잘못된 instances delete 중 하나로 Apache AGE 그래프와 pgvector 임베딩, 법령 코퍼스 217조문이 영구 소실된다. 재구축은 MinerU 파싱과 임베딩 재실행을 요구하므로 비용과 시간이 모두 크다.
- 고치는 법: google_compute_resource_policy(일 1회 스냅숏, 보존 14일)를 선언해 google_compute_disk.knowledge_plane 에 resource_policies 로 붙인다. google_compute_instance.knowledge_plane 에 deletion_protection = true 를 추가한다. 세 줄 남짓이고 위험 감소가 크다. 프로비저닝은 별도 작업이다.

### [높음] Cloud SQL 의 API 수준 삭제 보호가 꺼져 있다

- 근거: infra/terraform/modules/data/main.tf:34 의 deletion_protection = true 는 Terraform 전용 가드이며 terraform destroy 만 막는다. 라이브 gcloud sql instances describe -> settings.deletionProtectionEnabled: false.
- 프로덕션에서 무엇이 터지나: gcloud sql instances delete store-os-primary 가 그대로 통과한다. 주석은 "운영 인스턴스를 실수로 지우는 것을 막는다"고 적었지만 그 방어는 Terraform 경로에만 있다. 콘솔이나 CLI 로 지우면 아무것도 막지 않는다.
- 고치는 법: settings 블록에 deletion_protection_enabled = true 를 추가한다. 이름이 비슷한 두 속성이 서로 다른 층을 막으며 둘 다 필요하다.

### [높음] Terraform state 버킷에 버전 관리가 없다

- 근거: gcloud storage buckets describe gs://retired-state-bucket --format=json(versioning,lifecycle,retentionPolicy,softDeletePolicy,iamConfiguration) -> null. 객체는 envs/prod/default.tfstate 하나(369KiB, serial 19).
- 원장과 어긋난다: .infra/ledger.yaml 이 tfstate_bucket: retired-state-bucket 에 "버전 관리 켬" 이라 적었으나 라이브 사실과 다르다.
- 프로덕션에서 무엇이 터지나: apply 중단·네트워크 단절·동시 실행 충돌 중 하나로 state 가 손상되면 되돌릴 판본이 없다. state 를 잃으면 자원 152개의 소유권을 잃고, 전부 terraform import 로 손수 되찾거나 이름을 바꿔 재생성해야 한다. 후자는 Cloud SQL 재생성을 뜻하므로 데이터 이전이 함께 필요하다.
- 고치는 법: 버킷에 객체 버전 관리를 켠다. 버킷은 Terraform 이 소유하지 않으므로(envs/prod/backend.tf:10-11 순환 회피) 수동 조치이며, 그 사실을 PLAN_62 의 수동 절차 목록에 넣는다.

### [높음] 복원 절차 문서가 없다

- 근거: docs/ 전체에서 "sql instances restore", "backup-run", "복구 훈련", "백업 복원" 검색 결과 0건이다. deploy/gcp/restore-production-snapshot.sh 는 Cloud Run 리비전과 Scheduler 설정을 되돌리는 것이고 데이터베이스 복구가 아니다.
- 프로덕션에서 무엇이 터지나: 복구를 처음 하는 시점이 실제 장애 시점이 된다. 그때 절차를 만들게 된다.
- 고치는 법: 백업에서 복원하는 절차를 문서로 만들고 한 번 실행해 본다. 데이터가 아직 없는 지금이 연습 비용이 가장 낮은 시점이다.

---

# 가용성

### [높음] Cloud SQL 이 단일 영역이다 · 영역 장애가 곧 전면 중단이다

- 근거: infra/terraform/modules/data/variables.tf:46-50 기본값 ZONAL. infra/terraform/envs/prod/main.tf:198-225 가 sql_availability_type 을 넘기지 않으므로 기본값이 적용된다. 라이브 gcloud sql instances describe -> availabilityType: ZONAL, gceZone: asia-northeast3-a, secondaryGceZone 없음.
- 지금 상태: 주 DB 와 지식 플레인 DB 가 같은 영역 asia-northeast3-a 에 있다. 이중화가 없다.
- 프로덕션에서 무엇이 터지나: 해당 영역 장애 시 두 DB 가 동시에 사라진다. Cloud SQL 은 백업에서 복원할 수 있으나 수십 분에서 수 시간이 걸리고, 그 사이 서비스는 완전히 멈춘다. 지식 플레인은 백업이 없어 복원 자체가 불가능하다.
- 고치는 법: sql_availability_type = REGIONAL 로 바꾼다. 대가는 비용 약 2배와 쓰기 지연 소폭 증가다. 파일럿 단계라면 ZONAL 유지도 정당하지만, 그 경우 "영역 장애 시 복구까지 N시간 걸린다"를 명시적으로 기록한 결정이어야 한다. 지금은 변수 기본값이 그 결정을 대신하고 있고 근거가 어디에도 없다(.infra/spec.md 에 REGIONAL·이중화·고가용 검색 결과 0건).

### [중간] 모든 서비스가 콜드 스타트를 사용자에게 노출한다

- 근거: modules/runtime/main.tf:267(api·worker), :339(web), modules/ops/main.tf:38(relay) 전부 min_instance_count = 0. 라이브 minScale: 0 확인.
- 프로덕션에서 무엇이 터지나: LangGraph·LangChain 을 적재하는 파이썬 컨테이너(2 vCPU / 2Gi)의 최초 요청은 수 초가 걸릴 가능성이 높다. 추정이며 실측하지 못했다. 트래픽이 드문 파일럿에서는 사실상 매 요청이 콜드 스타트다.
- 고치는 법: 실측이 먼저다. 사용자 체감을 해치면 api 만 min_instance_count = 1 로 올린다. worker 와 배치는 사용자 대기에 묶여 있지 않으므로 0을 유지해도 된다.

---

# 확장 · 인스턴스 상한과 DB 커넥션

### [치명적] 커넥션 상한을 최악 240 대 100 으로 초과 설계했다

- 근거
  - src/infrastructure/composition.py:2112 — max_size=env_int("STOREOS_DB_POOL_MAX", 10, minimum=1, maximum=100). 인스턴스당 기본 10.
  - modules/runtime/variables.tf:125 api 최대 10 인스턴스 · :136 worker 5 · modules/runtime/main.tf:39 api 동시성 20.
  - 등급: envs/prod/variables.tf:88 db-custom-1-3840 = 1 vCPU · 3840MB(3.75GB). 라이브 확인 tier: db-custom-1-3840.
  - 공식 문서 https://docs.cloud.google.com/sql/docs/postgres/flags (2026-09-03 조회): PostgreSQL max_connections 기본값은 메모리에 따르며 3.75GB 이상 6GB 미만 구간은 100 이다.
  - 라이브 databaseFlags 에 max_connections 없음. 기본값 100 이 그대로 적용된다.

  | 주체 | 최대 인스턴스 | 인스턴스당 커넥션 | 합 |
  |---|---|---|---|
  | api | 10 | 10 | 100 |
  | worker | 5 | 10 | 50 |
  | Job 9종 | 각 1 | 10 | 90 |
  | 합계 | | | 240 |

- 프로덕션에서 무엇이 터지나: api 하나만 상한까지 확장해도 100을 정확히 채우고, Postgres 가 예약하는 superuser 슬롯을 빼면 그 전에 고갈된다. 그 시점부터 worker 와 배치 Job 은 "FATAL: remaining connection slots are reserved" 로 붙지 못한다. 사용자 요청이 몰리는 순간에 자율 루프와 배치가 함께 죽는다. 커넥션 수를 감시하는 알림이 없으므로 api 5xx 가 올라온 뒤에야 간접적으로 보인다.
- 고치는 법: 셋 중 택일 또는 조합이다. (1) STOREOS_DB_POOL_MAX 를 낮춰 api 10x4 + worker 5x4 + job 9x2 = 78 처럼 100 아래로 맞춘다. 가장 싸고 즉시 가능하다. (2) database_flags 에 max_connections 를 명시하고 등급을 올린다. 3.75GB 에서 100을 크게 넘기면 메모리가 먼저 터진다. (3) 커넥션 풀러를 앞에 둔다. 근본 해법이지만 자원이 하나 늘어난다. 어느 쪽이든 num_backends 알림을 함께 세워야 한다. 상한을 조정해도 그 값이 맞는지 재는 수단이 없으면 같은 사고가 다시 온다.

---

# 배포 안전

### [치명적] 표류 감지 게이트가 변수 하나 때문에 한 번도 실행되지 않았다

- 근거
  - .github/workflows/infra-drift.yml:86 — drift 잡이 vars.GCP_PROJECT_ID 가 빈 문자열이 아닐 때만 실행되는 조건부다.
  - gh variable list --repo verydeeeeplearning/storemanager -> 출력이 비어 있다. 저장소 변수가 하나도 없다.
- 이것이 자원 19개 누락이 발견되지 않은 직접 원인이다. :118-129 의 terraform plan -detailed-exitcode 는 종료 코드 2를 표류로 판정해 실패시킨다. 누락 19개는 정확히 코드 2를 냈을 것이다. 게이트는 옳게 설계됐고 켜지지 않았을 뿐이다.
- 워크플로 자신이 이 사고를 예고했다. :11-19 가 "건너뛴 drift 는 drift 0 이 아니다... 그 초록은 표류가 없다가 아니라 아무도 보지 않았다다"라고 적었다.
- 고치는 법: 저장소 변수 GCP_PROJECT_ID·GCP_WORKLOAD_IDENTITY_PROVIDER·GCP_DEPLOY_SERVICE_ACCOUNT 를 설정한다. 이 하나가 표류 감지와 CI 배포를 동시에 살린다. 지금 상태에서 켜면 첫 실행이 즉시 실패할 것이고 그것이 정상이다.

### [치명적] 배포 파이프라인이 설계는 옳으나 한 번도 집행된 적이 없다

- 근거
  - .github/workflows/backend-deploy.yml:33,35,36 이 PROJECT_ID·WIF_PROVIDER·DEPLOY_SERVICE_ACCOUNT 를 전부 vars.GCP_* 에서 읽는다. 그 변수들이 비어 있으므로 워크플로는 인증 단계에 닿지 못한다. :127 의 사전 검사 반복문이 이 값들을 확인하고 빠르게 실패시킨다.
  - 독립 확인: gcloud run services list 의 LAST DEPLOYED BY 가 서비스 4종 전부 retired-operator@example.invalid 이다. 배포 서비스 계정 store-os-deploy@retired-project.iam.gserviceaccount.com 이 아니다.
- 지금 상태: 프로덕션에 올라간 모든 것이 작업자 개인 계정으로 손으로 올라갔다. 카나리도, 롤백 스냅숏도, digest 고정도, 동시성 잠금도 그 경로에는 없었다.
- 프로덕션에서 무엇이 터지나: 앞으로도 손으로 올리면 위 안전장치가 전부 우회된다. 잘못된 이미지를 즉시 100% 로 밀 수 있고 되돌릴 스냅숏이 없다.
- 고치는 법: 저장소 변수를 설정하고, 시크릿을 채워 재배포하는 시점부터는 CI 경로로만 올린다.

### [중간] 마이그레이션이 구 코드와 겹치는 구간을 검증하지 않는다

- 근거: 실행 순서를 확인했다.

  | 행 | 동작 |
  |---|---|
  | 435 | store-os-migrate 실행 (--wait) |
  | 453 | 체크포인터 스키마 설정 |
  | 472 | 런타임 baseline 프로비저닝 |
  | 654 | 후보 리비전 배포 (--no-traffic --tag) |
  | 712 | 트래픽 100% 전환 |
  | 810 | digest 계약 봉인 (contract_runtime_executable_digest.py) |

- 순서 자체는 안전하다. 스키마 변경이 새 코드가 트래픽을 받기 전에 끝나고, 각 단계가 set -euo pipefail 과 --wait 이므로 마이그레이션이 실패하면 배포가 그 자리에서 중단되고 트래픽은 전환되지 않는다. --max-retries 0 이 부분 적용 위 재적용을 막는다. 810행은 2차 스키마 변경이 아니라 전환 후 봉인 단계다.
- 남는 위험: 435행과 712행 사이에서 구 코드가 신 스키마 위에서 돈다. 따라서 모든 마이그레이션은 하위 호환이어야 하는데, 그것을 검증하는 단계가 없다. :999 가 "Database changes are forward-only; automatic schema-v1 rollback is disabled" 라고 선언한다. 즉 하위 호환을 깨는 마이그레이션은 자동 복구 경로가 없는 장애 구간을 만든다.
- 고치는 법: 마이그레이션 하위 호환 검사를 게이트로 추가하거나, 확장·수축 2단계 배포를 규약으로 못박는다.

---

# 네트워크 · 공개 표면

### [중간] 도메인·부하분산기·Cloud Armor 가 없고 인증 도메인이 localhost 다

- 근거: Terraform grep(domain_mapping|managed_ssl|security_policy|url_map|backend_service) -> 0건. infra/terraform/envs/prod/terraform.tfvars:28 auth_authorized_domains = ["localhost"].
- 프로덕션에서 무엇이 터지나: 사용자가 https://retired-deployment.invalid 로 접속한다. Identity Platform 은 localhost 만 리디렉트를 허용하므로 실제 배포 도메인에서 소셜 로그인이 거부된다. 앱을 띄워도 로그인이 안 된다. 그리고 WAF·속도 제한·IP 차단 수단이 전혀 없다.
- 고치는 법: 도메인 확정 후 google_cloud_run_domain_mapping 또는 외부 HTTPS 부하분산기 + google_compute_security_policy(Cloud Armor 속도 제한)를 세우고 auth_authorized_domains 를 갱신한다. 대가는 월 약 20달러 고정비다.

### [중간] 공개 표면의 요청 타임아웃이 900초다

- 근거: modules/runtime/main.tf:41 timeout_seconds = 900, :37 concurrency = 20, :35 INGRESS_TRAFFIC_ALL. 라이브 timeoutSeconds: 900, containerConcurrency: 20.
- 프로덕션에서 무엇이 터지나: 인스턴스 10개 x 동시성 20 = 최대 200개 요청이 각각 최대 15분을 점유할 수 있다. 앞단에 속도 제한이 없으므로 느린 요청을 다수 열어 두는 것만으로 자원이 고갈된다. 긴 타임아웃은 에이전트 실행 때문에 필요할 수 있으나, 그 필요는 특정 엔드포인트의 것이지 표면 전체의 것이 아니다.
- 고치는 법: 기본 타임아웃을 짧게(예: 60초) 두고 장시간 경로는 비동기 작업으로 분리한다. dossier-worker Job 이 이미 그 형태이므로 패턴은 있다.

### [중간] 지식 플레인 DB 가 Cloud Run 서브넷을 공유한다

- 근거: gcloud compute instances list -> storeos-kp-db 내부 IP 10.20.0.2. terraform.tfvars:15 subnet_cidr = 10.20.0.0/24 는 Cloud Run 직접 VPC 접속용이다. modules/data/main.tf:150 방화벽 source_ranges = [var.subnet_cidr].
- 프로덕션에서 무엇이 터지나: 두 가지다. 첫째, Cloud Run 직접 VPC 접속이 이 서브넷에서 IP 를 소비하므로 GCE 와 주소 공간을 나눠 쓴다. 지금은 여유가 있으나 인스턴스 상한을 올릴 때 제약이 된다. 둘째, 방화벽이 10.20.0.0/24 전체를 5432 로 열어 두므로 같은 서브넷에 서는 모든 워크로드가 지식 플레인 DB 에 접근할 수 있다. 대상은 태그로 좁혔지만 출발지는 좁히지 않았다.
- 고치는 법: 지식 플레인 DB 를 별도 서브넷으로 옮기고 방화벽 출발지를 Cloud Run 서브넷으로만 한정한다. 서브넷은 만든 뒤 대역을 바꿀 수 없으므로 지금이 가장 싼 시점이다.

---

# 비용 · 놀고 있을 때 새는 것

### [높음] 예산 알림이 없다 · 공개 LLM 표면에 지출 상한이 없다

- 근거: Terraform 전수 grep(--include=*.tf, billing_budget) -> 0건. gcloud billing projects describe retired-project -> billingEnabled: True, 계정 retired-billing-account.
- 프로덕션에서 무엇이 터지나: api 는 INGRESS_TRAFFIC_ALL 과 allUsers 로 설계됐고 요청 타임아웃이 900초이며 뒤에 DeepSeek 과 OpenAI 호출이 있다. 앞단에 Cloud Armor 도 속도 제한도 없다. 악의적이든 버그든 호출이 폭주하면 모델 비용이 상한 없이 늘어나고 그것을 알리는 장치가 없다.
- 고치는 법: google_billing_budget 을 선언하고 50%·90%·100% 임계에서 Pub/Sub 로 알린다. GCP 는 예산으로 지출을 차단하지 않지만, 도달 사실을 아는 것과 모르는 것의 차이가 크다.

### [중간] 디스크 자동 확장에 상한이 없고 시작 용량이 10GB 다

- 근거: 라이브 gcloud sql instances describe -> dataDiskSizeGb: 10, storageAutoResize: true, storageAutoResizeLimit: 0(무제한). modules/data/main.tf:50 이 disk_autoresize = true 만 적고 disk_size 와 disk_autoresize_limit 을 적지 않았다.
- 프로덕션에서 무엇이 터지나: 표 173개와 마이그레이션 106개가 들어가면 10GB 는 곧 찬다. 자동 확장은 늘리기만 하고 줄일 수 없다. 로그 폭주나 인입 버그로 디스크가 부풀면 그 비용이 영구 고정되고, 알림이 없어 확장 사실도 모른다.
- 고치는 법: disk_size 를 예상 규모(예: 50)로 명시하고 disk_autoresize_limit 을 상한(예: 200)으로 둔다. 디스크 사용률 알림을 함께 세운다.

### [중간] Artifact Registry 에 정리 정책이 없다

- 근거: gcloud artifacts repositories describe store-os -> cleanupPolicies 필드 없음, Repository Size: 3069.989MB, 이미지 11개. modules/registry/main.tf:3-14 에 cleanup_policy 블록이 없다.
- 프로덕션에서 무엇이 터지나: 배포마다 이미지가 쌓이고 지워지지 않는다. OKF 워커 이미지는 임베딩 모델을 구워 넣어 특히 크다. 3GB 는 아직 작으나 증가율에 상한이 없다.
- 고치는 법: cleanup_policies 로 태그 없는 이미지를 7일 뒤 삭제하고 최근 10개 판본을 유지한다. cleanup_policy_dry_run = true 로 먼저 확인한다.

### [중간] 기동하지 않은 채 상시 과금 중이다

요금은 서울 리전 공시가 기준 추정이며 실청구서를 확인하지 못했다.

  | 자원 | 상태 | 월 추정 |
  |---|---|---|
  | Cloud SQL db-custom-1-3840 + PD_SSD 10GB | RUNNABLE | 약 50~70달러 |
  | GCE e2-standard-2 + pd-ssd 70GB | RUNNING | 약 60달러 |
  | Cloud NAT 게이트웨이 | 트래픽 0 | 약 30~35달러 |
  | Artifact Registry 3.07GB | | 약 0.3달러 |
  | Cloud Run 4종 | 전부 min=0, 3종 실패 | 거의 0 |

- 고치는 법: 실기동 전까지 Cloud SQL 과 GCE 를 중지하는 방안이 있다. Cloud SQL 중지는 PITR 로그 연속성에 영향을 주므로 데이터가 들어간 뒤에는 권하지 않는다. 데이터가 없는 지금이 중지 비용이 가장 낮은 시점이다.

### [중간] Terraform 선언과 실제 배포 설정이 어긋난다 (cpu-throttling)

- 근거: 라이브 gcloud run services describe store-os-api -> run.googleapis.com/cpu-throttling: false. store-os-web 도 같다. Terraform modules/runtime/main.tf:280-318 에 이 설정이 없다.
- 프로덕션에서 무엇이 터지나: CPU 상시 할당은 요청 처리 중에만이 아니라 인스턴스 수명 전체에 과금한다. 2 vCPU x 2Gi 서비스에서 차이가 작지 않다. 그리고 modules/runtime/main.tf:3-13 이 인정한 소유권 충돌이 이 형태로 실재한다는 증거다.
- 고치는 법: 소유권을 Terraform 으로 모으면서 annotations 에 이 설정을 명시한다. 상시 할당이 필요한 근거가 있으면 적고, 없으면 끈다.

---

# 그 밖

### [중간] 원장의 GCP 주장을 검증하는 센서가 경계를 넘지 못한다

- 근거
  - .infra/ledger.yaml 이 tfstate_bucket 항목에 "버전 관리 켬" 이라 적었으나 라이브는 versioning: null 이다.
  - 같은 파일이 "apply 는 아직 0회다" 라고 적었으나 state serial 은 19 이고 자원 152개가 실재한다. 파일 수정 시각이 state 기록보다 이르므로 작성 시점에는 참이었을 수 있다. 지금은 낡았다.
  - managed_resources 가 cloud_scheduler_job: 7, observability: 18(업타임 1 포함)을 주장하지만 라이브는 각각 0과 12다.
  - 가드라고 적힌 test/unit/deploy/test_infra_spec_freshness.py 를 grep 했다. gcloud·subprocess·google.cloud·versioning·serial 전부 0건이다.
- 프로덕션에서 무엇이 터지나: 이 테스트는 원장과 레포를 대조할 뿐 GCP 를 보지 않는다. 따라서 "원장이 GCP 에 대해 거짓을 말하는 상태"를 원리적으로 잡을 수 없다. 원장은 verified_at: 2026-09-03, method: "레포 직접 조회 + gcloud 실행" 이라며 gcloud 검증을 주장하지만 그 주장을 유지시키는 자동 장치가 없다.
- 고치는 법: 원장의 gcp: 블록만이라도 라이브 조회와 대조하는 검사를 분리해 만든다. CI 에서 자격증명 없이 돌 수 없다면 수동 스크립트로 두고 실행 시각을 원장에 기록한다.

### [중간] 프로바이더 판본이 루트와 모듈에서 갈라져 있다

- 근거: infra/terraform/envs/prod/versions.tf:9 가 6.20 계열로 제약하고 설치본은 v6.50.0 이다. 그런데 infra/terraform/modules/*/.terraform/providers/.../google/8.1.0/ 가 7개 모듈 전부에 있다. 메이저 두 판본 차이다.
- 프로덕션에서 무엇이 터지나: 루트에서 apply 하는 한 문제가 되지 않는다. 다만 모듈 디렉터리에서 명령을 돌리면 다른 스키마로 판정한다. infra-drift.yml:65-73 이 모듈을 각각 init -backend=false 로 검증하므로 이 경로가 실제로 존재한다.
- 고치는 법: 모듈 디렉터리의 .terraform/ 과 .terraform.lock.hcl 을 정리하고 .gitignore 로 재발을 막는다. 모듈에는 required_providers 만 두고 설치는 루트가 한다.

### [중간] web 서비스에 환경변수가 0개이고 Terraform 선언이 불완전하다

- 근거: gcloud run services describe store-os-web 의 컨테이너 env 필드가 없다. modules/runtime/main.tf:329-362 이 env 와 vpc_access 를 전혀 선언하지 않는다.
- 프로덕션에서 무엇이 터지나: Next.js 앱이 백엔드 주소도 인증 설정도 없이 서 있다. 4종 중 유일하게 준비 상태이지만 정상이라는 뜻은 아니다. 소유권이 Terraform 으로 넘어오는 순간 web 은 지금 워크플로가 넣던 설정을 전부 잃는다.
- 고치는 법: web 의 env 와 필요한 시크릿 참조를 runtime 모듈에 선언한다. docs/operations/REMAINING_WORK_20260903.md:171-173 이 지적한 빌드 시점 NEXT_PUBLIC_SUPABASE_URL 결합도 함께 정리 대상이다.

---

# 봤고 문제 없다

- Cloud SQL 백업 설정 — modules/data/main.tf:58-67. 자동 백업 활성, 시점 복구 활성, 트랜잭션 로그 7일, 백업 14개 보존. 라이브에서 성공한 백업 1건(2026-09-03T10:13:42) 확인. 설정 자체는 온전하다.
- 데이터베이스 네트워크 격리 — modules/data/main.tf:52-56 ipv4_enabled = false, 사설 네트워크 전용, ssl_mode = ENCRYPTED_ONLY. 라이브 PRIMARY_ADDRESS 없음. 인터넷에서 도달할 수 없다.
- 자격증명 없는 DB 인증 — modules/data/main.tf:163-170 이 CLOUD_IAM_SERVICE_ACCOUNT 사용자를 만들고 암호를 두지 않는다. 회전 대상이 하나 줄어든다. 접미사 처리(:168)도 공식 요구사항에 맞다.
- 시크릿 참조 방식 — 서비스와 Job 이 값이 아니라 secret_key_ref 를 받는다(modules/runtime/main.tf:306-317, :438-449). 시크릿 본문이 state 에 들어가지 않는다. envs/prod/main.tf:121-183 의 접근자 지도가 런타임·마이그레이션·ops 를 분리한다.
- worker 비공개 유지 — modules/runtime/main.tf:52 INGRESS_TRAFFIC_INTERNAL_ONLY. 라이브 IAM 정책에 allUsers 없음.
- 마이그레이션 실행 순서 — 스키마 변경이 트래픽 전환보다 앞서고 실패 시 중단된다. --max-retries 0 도 옳다. 상세는 배포 안전 절에 있다.
- infra-drift.yml 이 terraform apply 를 실행하지 않는다 — fmt·validate·plan 뿐이다(전문 정독). 부분 적용 상태에서 자동 apply 가 도는 위험은 없다. -detailed-exitcode 종료 코드 0/1/2 를 옳게 분기한다. 다만 :122 가 -lock=false 로 plan 하므로 동시 apply 중에는 찢긴 상태를 읽을 수 있다. 낮은 심각도다.
- 배포 워크플로 설계 — 카나리(backend-deploy.yml:654-655, :712-715), 롤백 스냅숏(:508, :624-630, :990-993), WIF 인증(:331-332), 동시성 그룹(:6-8). 설계는 옳다. 다만 한 번도 집행된 적이 없다.
- Pub/Sub 죽은편지 설계 — modules/ops/main.tf:126-129 최대 10회 후 죽은편지, modules/observability/main.tf:147-154 7일 보관 구독. 설계는 옳으나 구독이 실재하지 않아 작동하지 않는다.
- API 활성화 목록 — envs/prod/main.tf:34-64. servicenetworking 누락으로 겪은 실패와 원인을 주석에 남겼고 목록에 포함돼 있다. disable_on_destroy = false 도 옳다.
- 배포 서비스 계정 권한 범위 — state 기준 프로젝트 수준 역할 3개(roles/run.admin·roles/cloudscheduler.admin·roles/serviceusage.serviceUsageConsumer). iam.serviceAccountUser 는 프로젝트가 아니라 개별 SA 8개로 좁혀 부여했다. 레지스트리 쓰기도 저장소 단위다. 과도하지 않다.
- Terraform 서식 — terraform fmt -check -recursive infra/terraform/ 출력 없음.

---

# 확인하지 못한 것

1. terraform plan 을 실행하지 않았다. 원격 backend 잠금을 잡아 다른 작업과 충돌할 위험이 있다고 판단했다. 따라서 "누락 19개"는 state 인벤토리와 라이브 조회를 대조해 산출한 값이며, plan 이 보고할 실제 차이와 다를 수 있다.
2. apply 실패 로그를 보지 못했다. 자원 19개가 왜 안 만들어졌는지에 대한 설명은 추정이다. 근거는 누락 자원이 전부 Cloud Run 속성을 참조한다는 의존 구조뿐이다. Cloud Logging 감사 로그로 확인할 수 있으나 하지 않았다.
3. 비용은 공시가 기준 추정이다. 실제 청구서를 조회하지 않았다.
4. 콜드 스타트 지연을 재지 못했다. api 가 기동하지 않아 측정 대상이 없었다.
5. api 엔드포인트에 실제 요청을 보내지 않았다. 서비스가 실패 상태이고 invoker 바인딩도 없어 의미 있는 응답을 얻을 수 없었다.
6. 지식 플레인 VM 내부를 보지 못했다. 프로비저닝 코드 부재는 코디네이터의 측정을 인용한 것이며 내가 직접 확인하지 않았다.
7. 복구 훈련 이력은 문서 부재만 확인했다. 문서가 없다는 것이 훈련이 없었다는 증명은 아니다.
8. 감사 중 시크릿 판본 수를 세는 셸 반복문이 Git Bash 에서 빈 값을 돌려주어 틀린 값을 두 번 냈다. REST 전수 조회로 바로잡았고 보고서의 9종 목록이 맞는 값이다. 도구가 조용히 틀린 자리였다.

---

# 우선순위

기동 전 · 순서대로

0. 저장소 변수 3개(GCP_PROJECT_ID·GCP_WORKLOAD_IDENTITY_PROVIDER·GCP_DEPLOY_SERVICE_ACCOUNT)를 설정한다. 이 하나가 표류 감지와 CI 배포를 함께 살리고 이후 모든 검증의 전제가 된다.
1. 시크릿 9종을 채운다. apply 를 완주시킨다. plan 이 "변경 없음"을 반환하는지 확인한다.
2. 알림 구독이 실재하는지 확인한다(topics list-subscriptions storeos-ops-alerts 가 1 이상).
3. 커넥션 상한을 100 아래로 맞춘다. STOREOS_DB_POOL_MAX 조정이 가장 싸다.
4. 지식 플레인 스냅숏 일정과 인스턴스 삭제 보호를 선언한다.
5. Cloud SQL deletion_protection_enabled = true 를 추가한다.
6. state 버킷 버전 관리를 켠다.

기동 직후

7. Cloud SQL·GCE·web 알림 7종을 추가한다. num_backends 는 3번 조정이 맞는지 재는 유일한 수단이다.
8. 예산 알림을 세운다.
9. tick 을 1회 강제 실행해 부재 감시가 성립하게 만든다.
10. 백업 복원 절차를 문서로 만들고 한 번 실행해 본다. 데이터가 없는 지금이 가장 안전한 연습 시점이다.

도메인 확정 후

11. 도메인 매핑 또는 부하분산기와 Cloud Armor 를 세우고 auth_authorized_domains 를 갱신한다. 이것이 없으면 로그인이 동작하지 않으므로 실사용자 개통의 전제 조건이다.

---

# 사용자 확인이 필요한 것

1. Cloud SQL 을 ZONAL 로 둔 것이 의도한 결정인가, 변수 기본값이 대신 정한 것인가. 근거가 어디에도 없다.
2. api 를 allUsers 로 공개하는 것이 최종 설계인가. 부하분산기를 두면 그 결정이 달라진다.
