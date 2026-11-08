# 프로덕션 진입 조건 · 전수 감사

**작성** 2026-09-03 · **방법** 전부 이 날짜에 **실행해서** 얻은 값이다. 추론한 것은 그렇다고 적었다.

---

## 0. 방법에 관한 고백을 먼저 적는다

🔴 **이 감사에서 내 정적 추론이 네 번 틀렸다.** 그래서 결론의 근거를 전부 실행으로 바꿨다.

| 틀린 추론 | 실제 |
|---|---|
| 누락 env 가 7개다 | 문제는 개수가 아니라 **소유권**이었다(§2). 28개 중 23개가 한쪽만 넣는다 |
| 누락 env 가 12개다 (2차 추정) | 이것도 틀렸다. `main.tf` 만 읽어 `variables.tf` 의 기본값을 놓쳤다 |
| 시크릿 21개가 비어 있다 | 12개였다. 루프로 짠 감사 도구가 거짓을 보고했다 |
| `STOREOS_PHONE_HASH_PEPPER` 를 아무도 안 읽는다 | 상수를 거쳐 읽고 있었다 |
| 조립이 통과한다(1차 탐침) | 통과하지 않았다. 성공 판정을 출력 문자열로 해서 **거짓 초록**이 났다 |

🔒 마지막 줄이 특히 중요하다. 센서가 무엇이든 통과시키면 **없는 것보다 나쁘다** — 없으면
모른다는 것을 알지만, 있으면 안다고 믿는다. 판정을 종료 코드로 바꾼 뒤에야 진짜 차단이 나왔다.

따라서 아래 숫자에는 그것을 어떻게 얻었는지 함께 적는다. 명령이 없는 항목은 신뢰도가 낮다.

---

## 1. 한 줄 결론

**이 시스템은 아직 한 번도 기동한 적이 없다.** 처음 적을 때 기동을 막는 것이 셋이었는데
(설정 소유권 충돌 · 사람 결정 두 건 · 외부 검토 한 건), **설정 소유권 충돌은 2026-09-04 에
측정으로 해소했다**(§2 머리말). 남은 것은 사람 결정과 외부 검토, 그리고 그것들이 채워 줄
시크릿 6개다.

```
서비스 4개 중 2개  Ready=False    (api · worker)          ← 시크릿 5개가 비어 부팅 불가
                   Ready=True     (web · ops-relay)
Job 9개 중 실행    0회
주 DB 마이그레이션 0회 적용        (LAB-01 키가 비어 migrate Job 이 못 선다)
지식 플레인        섰다 · 마이그레이션 4개 적용 · DSN 2개 채움 (§6·§7)
시크릿             21개 중 16개 찼다 · 빈 것 5개 (§12)
치명적 11건        9건 닫힘 · 2건 남음 (§14.1)
```

🔴 **api·worker 가 Ready 가 되는 유일한 경로는 배포 워크플로다.** `terraform apply` 만으로는
부팅 가능한 리비전이 원리적으로 나오지 않는다(§2). 그 워크플로는 GitHub 변수 51개를
읽는데 실재하는 것이 2개였고, 그중 35개는 이제 `scripts/ops/emit_github_variables.py` 가
Terraform 출력에서 만들어 준다. 나머지 16개는 사람 결정이 필요한 값이며 그 스크립트가
사유와 함께 찍는다.

---

## 2. 🔴 치명 · 설정의 정본이 **셋**이고 서로 덮어쓴다

**가장 큰 구조 결함이다.** 나머지 문제 여러 개가 여기서 파생한다.

같은 Cloud Run 자원을 셋이 나눠 관리한다.

| 주체 | 무엇을 하는가 | 근거 |
|---|---|---|
| Terraform | `store-os-api`·`worker`·`ops-relay`·`web` 과 Job 9개를 선언 | `modules/runtime/main.tf:251,329,395` |
| 배포 워크플로 | **같은 이름**에 `gcloud run deploy --set-env-vars` | `backend-deploy.yml:643,425,800` |
| GitHub 저장소 변수 | 워크플로가 넣을 값을 공급 | `backend-deploy.yml` 이 `vars.*` 를 46곳에서 읽는다 |

### 2.1 첫째 충돌 · 전체 교체가 서로를 지운다

⚠️ `--set-env-vars` 는 **전체를 교체한다**(병합은 `--update-env-vars` 다). `--set-secrets` 도
같다. 따라서 워크플로가 배포하면 Terraform 이 넣은 설정이 사라지고, `terraform apply` 를 하면
워크플로가 넣은 설정이 사라진다. **나중에 실행된 쪽이 전부를 정의한다.**

**측정** — 조립이 요구하는 env 28개를 누가 넣는지 기계로 갈랐다.

| 구분 | 개수 | 결과 |
|---|---|---|
| 워크플로만 넣는다 | 8 | `terraform apply` 가 지운다 |
| Terraform 만 넣는다 | 15 | 워크플로 배포가 지운다 |
| 둘 다 넣는다 | 3 | 값이 어긋나면 마지막이 이긴다 |
| 어디에도 없다 | 2 | `TICK_SHARED_SECRET` · `DATABASE_URL`(아래 주의) |

🥇 **레포 자신이 이 충돌을 알고 있다.** 다만 이미지 태그만 예외 처리했다.

```hcl
lifecycle {
  # ⚠️ 이미지 태그는 배포 워크플로가 밀어 넣는다. 소유권 충돌이 해소되기 전까지
  #    Terraform 이 그것을 되돌리지 않게 한다. 해소 시 이 무시를 걷어낸다.
  ignore_changes = [template[0].containers[0].image]
}
```

환경변수와 시크릿은 예외 목록에 없다.

### 2.2 둘째 충돌 · 🔴 워크플로가 읽는 값이 **거의 다 비어 있다**

`backend-deploy.yml` 은 기본값 없이 저장소 변수 **27개**를 요구한다. 실측 결과다.

```
gh api repos/verydeeeeplearning/storemanager/actions/variables --jq .total_count
  → 0

gh api repos/.../environments/production/variables
  → 2개 (GCP_PROJECT_ID=retired-project · GCP_REGION=asia-northeast3)
```

**27개 중 2개만 있고 25개가 비어 있다.** 빠진 것에는 배포가 성립하려면 반드시 필요한 것들이
들어 있다.

```
GCP_WORKLOAD_IDENTITY_PROVIDER   인증 자체가 안 된다
GCP_DEPLOY_SERVICE_ACCOUNT       배포 신원이 없다
GCP_RUNTIME_SECRET_MAP           시크릿을 하나도 안 붙인다
GCP_ARTIFACT_REPOSITORY          이미지를 어디서 가져올지 모른다
GCP_VPC_NETWORK · GCP_VPC_SUBNET 사설망에 못 붙어 DB 에 못 닿는다
OUTBOX_DISPATCH_ENDPOINT         outbox 가 조립되지 않는다
SANDBOX_* 4종 · RUNTIME_* 3종    조립이 거부한다
```

저장소 시크릿은 4개 있고(`DEEPSEEK_API_KEY`·`OPENAI_API_KEY`·Discord 웹훅 둘) 워크플로들이
참조하는 것은 11개다.

⚠️ **그래서 배포 워크플로는 지금 실행되면 즉사한다.** 그리고 그 사실이 지금까지 드러나지
않은 이유를 워크플로 자신이 적어 두었다(`backend-deploy.yml:89-92`): *"배포를 한 번도 안
돌려봤기 때문에 드러나지 않았다."*

### 2.3 고친 방법 — 🥇 해소 (2026-09-04 · `ed0c8085`)

🔴 **처음 적었던 처방은 틀렸다.** 이 절의 첫 판은 *"Terraform 이 정적 설정을 전부 소유하고,
워크플로는 배포마다 달라지는 넷만 병합한다"* 고 권했다. 실행해 보니 그 길은 막혀 있었다.

`RUNTIME_ARTIFACT_MANIFEST_JSON` 은 `src/` 트리와 Dockerfile 을 해시해 **빌드 시점에**
만들어지고(`backend-deploy.yml:225`), 그 값이 없으면 `APP_ENV=prod` 조립이 첫 줄에서
거부된다(`composition.py:101`). 선언형 도구가 그 값을 계산할 수 없으므로 **Terraform 만으로는
부팅 가능한 리비전이 원리적으로 나오지 않는다.** 워크플로가 한 줄에 싣는 env 는 41개이고
Terraform 선언은 28개다. `--update-env-vars` 로 병합해도 Terraform 쪽이 적용될 때 그 13개가
사라지는 것은 같다.

따라서 경계는 반대로 갈랐다. **리소스(서비스 존재·IAM·네트워크·확장·Job·Scheduler)는
Terraform, 컨테이너 안쪽(이미지·env·시크릿 마운트)은 워크플로.** 구현은 셋이다.

| 무엇 | 어디 |
|---|---|
| `ignore_changes = [image, env]` 로 Terraform 이 컨테이너 안쪽을 되돌리지 않는다 | `modules/runtime/main.tf` `shared_image` 의 `lifecycle` |
| IAM 바인딩이 서비스·Job 리소스를 **참조하지 않는다** — 컨테이너 건강에 인질로 잡히지 않게 | 같은 파일 `public`·`worker_scheduler_only`·`scheduler_invoker` |
| 두 기록자가 다시 겹치면 빨개지는 센서 | `test/unit/deploy/test_runtime_config_ownership.py` |

⚠️ 이것은 D62-12 가 예정한 방향(*"리소스 수렴은 terraform apply 가 맡는다"*)과도 반대다.
그 결정은 manifest 가 빌드 산물이라는 것을 재기 전에 쓴 것이다.

🔒 **대가가 하나 있다.** Terraform 의 `runtime_env` 는 이제 부트스트랩 씨앗이지 런타임
정본이 아니다. 런타임에 닿아야 하는 값은 **워크플로의 `runtime_env` 줄에** 넣어야 한다.
`STOREOS_DB_POOL_MAX` 가 정확히 그 함정에 한 번 빠졌다(§14.1 #5).

저장소 변수는 `scripts/ops/emit_github_variables.py` 가 Terraform 출력에서 파생한다(§1).

---

## 3. 🔴 조립을 막는 env

**측정 방법**: `test/readiness/test_prod_assembly.py` 의 `_prod_env()`(레포가 정한 요구 목록의
정본)를 **실행해서** 키를 얻고, `infra/terraform/` 트리 전체와 `backend-deploy.yml` 이 주는
것을 각각 대조했다.

### 3.1 어디에도 없는 것

| env | 성격 | 조치 |
|---|---|---|
| `TICK_SHARED_SECRET` | 시크릿 | Secret Manager 항목을 만들고 Terraform 이 마운트한다 |

⚠️ `DATABASE_URL` 은 공백이 아니다. `state_db_dsn()` 이 `STOREOS_APP_DSN` 을 대체로 받는다
(`composition.py:73`).

### 3.2 워크플로만 넣는 것 — `terraform apply` 가 지운다

```
OUTBOX_DISPATCH_ENDPOINT              RUNTIME_ARTIFACT_MANIFEST_JSON
RUNTIME_CANARY_SALT_VERSION           RUNTIME_LIVE_DEPENDENCY_PROBES_JSON
SANDBOX_CONTROL_CREDENTIAL_REF        SANDBOX_EXECUTION_PROFILES_JSON
SERVICE_VERSION                       TICK_OUTBOX_DISPATCHER
```

🥇 **2026-09-04 정정.** 처음에는 *"나머지 다섯은 Terraform 으로 옮겨야 한다"* 고 적었는데,
§2.3 의 해소로 방향이 뒤집혔다. 컨테이너 안쪽은 워크플로 소유이므로 **이 여덟이 워크플로에만
있는 것이 옳은 상태**다. 대신 Terraform 이 이것들을 지우지 않도록 `ignore_changes` 로 막았다.

### 3.3 둘 다 넣는 것 — 값이 어긋나면 마지막이 이긴다

`APP_ENV` · `MCP_ENABLED` · `SANDBOX_ENABLED`

### 3.4 주의 · `STOREOS_SERVICE_DSN`

대체 후보가 `STOREOS_MIGRATION_DSN` 인데(`src/infrastructure/batch_env.py:23`),
**api 서비스 계정은 그 시크릿을 읽지 못한다**(D62-03 격리). 즉 대체가 성립하지 않으므로
전용 시크릿이 필요하다. 지금 Terraform 은 이름만 선언하고 시크릿 항목이 없다.

---

## 4. 🔴 사람 결정이 막는 것 — 3건

### 4.1 결제 PG 벤더 — 🥇 해소 (2026-09-04 · 사용자 결정 "토스로 하자")

종전 측정 결과는 `APP_ENV=prod requires PAYMENT_GATEWAY_VENDOR and PAYMENT_GATEWAY_API_KEY
for billing — PG 벤더 선정(B1)이 아직 사람 결정으로 남아 있습니다` 였고, `create_app` 이
`build_onboarding_service` 를 무조건 부르므로 **API 가 통째로 뜨지 않았다.**

**한 것**: 벤더 중립 어댑터가 남겨 둔 자리(`BillingKeyTransport.issue`/`revoke`)를
`drivers/toss_billing.py` 가 채운다. PLAN_60 이 적어 둔 절차 ①②③ 을 그대로 실행했다 —
① `VENDOR_TRANSPORTS["toss"]` ② `_prod_env()` 에 두 env ③ `awaiting_impl` 제거. 그 결과
T1(`test_prod_assembly_succeeds_with_reviewed_artifacts`)이 **처음으로 초록**이 됐고, 옛
공백 센서는 지우지 않고 벤더를 빼면 여전히 막히는지 재는 대조군으로 옮겨 적었다.

**토스 규격에서 확인한 것** (`docs.tosspayments.com/reference`, 09-04): 발급은
`POST /v1/billing/authorizations/issue`, 삭제는 `DELETE /v1/billing/{billingKey}`, 인증은
`Basic base64(시크릿키:)`, 멱등은 `Idempotency-Key`(300자·POST·15일). 카드사 거절은 400 뿐
아니라 **403** 으로도 오므로 상태 코드만으로 거절과 장애를 가르지 않는다. 클라이언트 키·위젯
키는 빌링 API 를 못 부르므로 시크릿 키 모양(`test_sk_`/`live_sk_`)이 아니면 조립에서 거부한다.
토스 웹훅에는 서명이 없다 — 웹훅 검증은 API 재조회로 한다.

🔴 **실측이 잡은 유출 하나**: httpx 가 요청 URL 을 INFO 로 찍는데 삭제 URL 에 빌링키가
들어간다. 로그 센서(`test_no_secret_ever_reaches_the_log`)가 그것을 잡았고, `httpx` 로거에
빌링키 자리만 지우는 필터를 달아 줄은 남기고 값만 지운다.

**배선**: `PAYMENT_GATEWAY_VENDOR=toss` 는 워크플로 runtime env 가, 시크릿 키는 Secret Manager
`payment-gateway-api-key` 가 준다. 그 시크릿을 다섯 등록부(Terraform 지도·부트스트랩·워크플로
`required`·런북·부트스트랩 센서)에 함께 넣었다.

**남은 것 (사람)**: 토스 상점 계약 뒤 **API 개별 연동 시크릿 키**(`live_sk_…`)를
`payment-gateway-api-key` 에 넣고, 클라이언트 키(`live_ck_…`)를 웹 빌드 변수
`NEXT_PUBLIC_TOSS_CLIENT_KEY` 에 넣는다. 요금·플랜 수치는 여전히 사람 결정이다(청구 경로는
아직 코드에 없고, 지금 열린 것은 결제수단 등록·해지까지다).

### 4.2 샌드박스 실행 엔진 — **오늘 산정 불가가 해소됐다**

`/v1/*` 다섯 엔드포인트는 업체 규약이 아니라 우리 규약이므로 **고를 업체가 애초에 없었다.**
제어 서비스는 어차피 우리가 쓴다. Cloud Run Job 을 실행 엔진으로 채택하면 3~4일이다.
상세는 `REMAINING_WORK_20260903.md` §그룹 3.

### 4.3 노출된 자격증명 회전

`.env.bak.20260815` 로 새어 나간 16건이 아직 유효하다. 정본은
`docs/runbooks/key-rotation-20260815-leak.md`.

⚠️ **회전 여부를 내가 확인할 방법이 없다.** 시크릿에 버전이 있다는 것만 보이고, 그 값이
새것인지 옛것인지 구별할 수단이 없다.

---

## 5. 🔴 외부 사람 작업이 막는 것 — LAB-01

`readiness_manifest.json` 이 차단으로 등재한 항목 둘(`lab01_calc_accuracy`,
`lab01_eligibility_exposure`)이 독립 노무 검토 서명을 기다린다.

`docs/release/lab01/` 에 `2026-approval.json.example` 만 있고 실물이 없다. README 가
*"독립 노무 전문가가 자신의 Ed25519 키로 서명해야 한다. private key 는 저장소·GitHub·GCP 에
업로드하지 않는다"* 고 명시한다.

🔒 **코딩 에이전트가 만들면 안 되는 값이다.** 마이그레이션 Job 도 이것 때문에 마운트 단계에서
멈춘다. 다만 그 단계가 마이그레이션 **이후**라, 시크릿만 채우면 스키마 적용까지는 도달한다.

---

## 6. 지식 플레인 VM 이 비어 있다 — 🥇 해소 (2026-09-04 · `616c0fbc`·`c2594a7d`)

**지금 상태(실측):** `storeos-kp-db`(10.20.0.4)에서 `pgvector/pgvector:pg16` + Apache AGE
1.5.0 컨테이너가 돌고 있다. `pg_extension` 에 `vector`·`age` 가 있고 `ssl = on` 이다.
`kp_migrations/` 4개가 적용됐고(`kp_meta.schema_migrations`), `kp_app` 은 SCRAM 비밀번호로
교체됐으며, `kp-database-url`·`kp-app-database-url` 이 이 VM 을 가리킨다. Cloud SQL 의
잘못 만든 `kp` 데이터베이스는 지웠고, 그것을 가리키던 시크릿 버전 둘은 폐기했다.

어떻게 세웠는지는 `modules/data/kp_startup.sh.tftpl` 머리말에 있다. 요점 셋: VM 의
신원에 역할이 없으므로 레지스트리에서 당기지 않고 **같은 Dockerfile 로 VM 안에서 빌드**한다.
superuser 비밀번호는 데이터 디스크의 root 전용 파일에만 산다. 운영자 접근은 IAP 터널
(22·5432)뿐이다. 아래는 해소 전의 기록이다.

### 6.1 먼저 내 오류를 정정한다

이 절의 첫 판은 *"Apache AGE 를 Cloud SQL 도 AlloyDB 도 지원하지 않으므로 OKF 를 GCP 에
올릴 수 없다"* 고 적었다. **틀렸다.** 이 레포는 그 문제를 이미 풀어 두었다.

```hcl
# ── 지식 플레인 DB: GCE 자체 호스팅 ─────────────────────────────────────────
# ⚠️ 관리형이 아니므로 백업과 패치가 우리 몫이다. 그 부담은 AGE 때문에 불가피하다.
resource "google_compute_instance" "knowledge_plane" { ... }
```

`modules/data/main.tf:90` 이다. 관리형이 AGE 를 주지 않는다는 사실을 알고 **의도적으로**
GCE 자체 호스팅을 골랐으며, 그 대가(백업·패치가 우리 몫)까지 적어 두었다.

🔴 **그 오류가 실제 피해를 냈다.** 나는 그 판단에 따라 오늘 Cloud SQL 에 `kp` 데이터베이스를
만들고 `kp-database-url` 을 거기로 향하게 했다. **둘 다 잘못이다** — KP 는 VM(10.20.0.2)에
있어야 한다. 되돌려야 한다.

### 6.2 진짜 결함 · VM 에 Postgres 가 없다

```
gcloud compute instances list
  storeos-kp-db  asia-northeast3-a  RUNNING  10.20.0.2
```

VM 은 떠 있다. 그런데 **Postgres 를 설치하는 것이 아무것도 없다.**

| 확인 | 결과 |
|---|---|
| `metadata_startup_script` | 0건 |
| cloud-init | 0건 |
| 부팅 이미지 | `debian-cloud/debian-12` (맨 Debian) |

즉 지금 그 VM 은 **빈 Debian 상자**이고, 붙어 있는 데이터 디스크도 비어 있다. 그것을
프로비저닝하는 코드가 레포 어디에도 없다.

**필요한 것**: Postgres 16 설치, Apache AGE 확장 빌드·설치, pgvector 설치, 데이터 디스크
마운트, 역할·데이터베이스 생성, 백업 일정. 이것이 `startup_script` 나 이미지 빌드로 코드화
돼야 하며, 지금은 어느 쪽도 없다.

⚠️ **자체 호스팅의 대가가 아직 지불되지 않았다.** 주석이 *"백업과 패치가 우리 몫"* 이라고
적었지만, 백업 일정도 패치 절차도 레포에 없다. 관리형을 포기했으면 그 자리를 우리가 채워야
하는데 비어 있다.

---

## 7. kp 마이그레이션에 프로덕션 실행 경로가 없다 — 🥇 해소 (2026-09-04 · `616c0fbc`)

`scripts/db/migrate_kp.py` 가 생겼다. `migrate_storeos.py` 와 같은 규율(파일명 순서·sha256
체크섬·수정된 이력 거부·어드바이저리 락·파일당 트랜잭션)을 따르고, 추적 표는
`kp_meta.schema_migrations` 다. 🔒 적용 전에 대상에 `age`·`vector` 가 있는지 먼저 보므로
Cloud SQL 을 가리키면 **아무것도 쓰기 전에** 멈춘다 — 0001 이 `create_graph` 에서 죽으면
그 전에 만든 표가 반쯤 남는 것을 막는다.

실측 둘. 같은 레시피로 로컬에 빌드한 컨테이너에 두 번 돌려 `applied=4 → skipped=4`
(멱등). 그리고 실 VM 에 `provision_db_credentials.py kp` 가 IAP 터널 안에서 돌려
`applied=4`, `kp_app` SCRAM 확인. DB 없는 센서는 `test/unit/deploy/test_kp_migration_runner.py`.

해소 전 기록: `kp_migrations/` 를 적용하는 것은 `test/conftest.py` 의 `_apply_kp_migrations()`
뿐이었고 로컬 compose 와 테스트만 썼다.

---

## 8. 🔴 마이그레이션이 평문 비밀번호로 역할을 만든다

```sql
CREATE ROLE app    LOGIN PASSWORD 'app'    NOSUPERUSER NOBYPASSRLS ...  -- 0002_rls.sql:19
CREATE ROLE kp_app LOGIN PASSWORD 'kp_app' NOSUPERUSER NOBYPASSRLS ...  -- 0002_okf_rls.sql:8
```

⚠️ 위생 문제가 아니다. 같은 파일의 주석이 설명하듯 `set_config('app.tenant_id', ...)` 는
권한 관문이 아니므로, **`app` 자격증명을 쥔 자는 테넌트 식별자를 임의로 설정해 전 테넌트를
읽고 쓸 수 있다.**

| 역할 | 상태 |
|---|---|
| `app` | ✅ 해소. `migrate_storeos.provision_production_app_role` 이 강한 비밀번호로 교체하고, 그 비밀번호를 오늘 만든 `provision_db_credentials.py pre` 가 공급한다 |
| `kp_app` | 🔴 미해소. 교체 단계가 없다. §7 의 러너와 함께 만들어야 한다 |

---

## 9. 🔴 스토리지가 Supabase 전용이고 MCP 가 그것을 요구한다

`build_storage_adapter()`(`composition.py:1752`)가 `SupabaseStorageAdapter` 하나만 만든다.
그리고 `build_secure_mcp_runtime_from_env` 가 스토리지를 필수로 요구한다.

즉 **prod 는 지금 Supabase 없이 뜰 수 없다.** "의존성 0으로 GCP" 목표와 정면으로 충돌한다.

`StoragePort` 는 `put`·`signed_url`·`exists`·`get` 네 메서드짜리 작은 계약이므로 GCS 구현이
어렵지 않다. 그리고 그 GCS 구현은 §4.2 의 샌드박스가 요구하는 산출물 저장과 **같은 작업**이다
(샌드박스는 `sandbox_inline_output_forbidden` 때문에 참조만 돌려줄 수 있다).

---

## 10. Cloud NAT 가 아무 트래픽도 처리하지 않는다

Cloud Run 이 `PRIVATE_RANGES_ONLY` 이므로 외부 API 호출이 VPC 를 거치지 않는다. 공식 문서:
*"Sends only traffic to internal addresses through the VPC network."*

종전 주석은 *"NAT 가 없으면 그 호출이 조용히 타임아웃된다"* 고 적었는데 사실과 달랐다.
게이트웨이 요금만 나가고 있었다(월 30달러 수준). **주석은 오늘 고쳤고**, 발신 IP 고정이
필요해질 때 함께 바꿔야 하는 두 곳을 적어 두었다.

---

## 11. 오늘 해소한 것

| 항목 | 방법 |
|---|---|
| `kp` 데이터베이스 부재 | 만들었다 |
| Cloud SQL 에 비밀번호 사용자 0명 | `postgres` 발급 |
| DSN 3종 부재 | `storeos-app-dsn`·`storeos-migration-dsn`·`kp-database-url` |
| `app` 평문 비밀번호 | 강한 비밀번호를 마이그레이션에 공급하는 경로를 만들었다 |
| 샌드박스 산정 불가 | 3~4일로 확정 |
| Cloud NAT 주석 오류 | 고쳤다 |
| **(09-04)** 설정 소유권 충돌 | 리소스는 Terraform, 컨테이너 안쪽은 워크플로로 갈랐다 (§2.3) |
| **(09-04)** api invoker 바인딩 부재 | 참조를 끊고 적용 · `allUsers`/`run.invoker` 실측 |
| **(09-04)** 지식 플레인 백업 0 | 일 1회 스냅숏 · 14일 보관 · 정책 삭제가 스냅숏을 지우지 않게 |
| **(09-04)** 지식 플레인 VM 이 소유자 롤 DSN 을 읽는 계정으로 동작 | 역할 0개인 `store-os-kp-db` 로 교체 · 실측 |
| **(09-04)** 표류 게이트가 한 번도 안 돎 | 조건부 제거 + `environment: production` · 등재했던 공백 단언을 뒤집음 |
| **(09-04)** 로그아웃 초대 경로가 프록시에 막힘 | `/invite/`·`/api/invitations/start` 공개 · `proxy.test.ts` 신설 |
| **(09-04)** 커넥션 상한 초과 | `STOREOS_DB_POOL_MAX=3` 을 워크플로에 · 세 출처를 곱해 재는 센서 |
| **(09-04)** 이전의 대상 검사가 원본 방어와 한 함수 | 대상 경로를 측정해 고르고 FORCE 해제를 트랜잭션 안에서 도구화 · 실 PG16 로 검증 |
| **(09-04)** GitHub 변수 25개 공백 | Terraform 출력에서 35개를 파생하는 스크립트 · 16개는 사유와 함께 |
| **(09-04)** Job IAM 6개 · worker 호출 권한 부재 | 적용 · 실측 |

시크릿은 10개 → 15개가 찼다(총 21개. `langfuse-secret-key` 는 마운트에서 뺄 때 Terraform 이
함께 지웠고 비어 있었으므로 잃은 값은 없다).

---

## 12. 남은 시크릿 6개 (2026-09-04 실측 · 22개 중 16개 찼다)

| 시크릿 | 막는 것 | 해소 경로 | 누가 |
|---|---|---|---|
| `supabase-url` | api·worker (**당분간**) | 🔄 §12.1 — 하드 요구가 아니게 됐다. Identity Platform 이 같은 문을 연다 | 🙋 사용자 |
| `supabase-publishable-key` | 위와 같다 | 위와 같다 | 🙋 사용자 |
| `supabase-service-role-key` | 위와 같다 | 위와 같다 | 🙋 사용자 |
| `sandbox-control-endpoint` | api·worker | §4.2 — Cloud Run Jobs 기반 제어 서비스(3~4일) | 코딩 에이전트 |
| `payment-gateway-api-key` | api·worker | §4.1 — 토스 **시크릿 키**(`live_sk_…`). Terraform 이 항목을 만들고 값은 사람이 넣는다 | 🙋 사용자 |
| `lab01-trusted-reviewer-keys` | 마이그레이션 Job | 🔒 외부 사람 (§5) | 외부 검토자 |

✅ `kp-app-database-url` 은 09-04 에 찼다(§6·§7). `kp-database-url` 은 이제 VM 을 가리키고,
Cloud SQL 을 가리키던 버전 둘은 폐기했다.

🔴 **`APP_ENV=prod` 는 전부 아니면 전무인 스위치다.** `composition.py` 의 `_is_prod()` 가드
38건을 전수로 뽑았다(2026-09-04). 인증·오브젝트 저장소·OKF 리더·원격 샌드박스가 **동시에**
있어야 조립이 통과하며, 하나라도 빠지면 첫 줄에서 거부된다. 단계적 진입은 설계상 불가능하다.

### 12.1 Supabase 세 개는 이제 **선택지**다 (2026-09-04 실측)

⚠️ 위 표의 앞 세 줄은 09-03 에 *"코드가 하드 요구"* 로 적혀 있었다. **그 문장은 더 이상
참이 아니다.** PLAN_63 Phase B 가 인증·저장소 문을 공급자 중립으로 바꿨다.

조립이 요구하는 것은 이제 **문마다 하나씩**이다.

| 문 | 만족시키는 것 (둘 중 하나) |
|---|---|
| 인증 | `IDENTITY_PLATFORM_PROJECT_ID` **또는** `SUPABASE_*` 세 개 |
| 오브젝트 저장소 | `GCS_STORAGE_BUCKET` **또는** Supabase URL·service role 쌍 |

🥇 **측정으로 확인했다.** `test/readiness/test_prod_assembly.py` 의
`test_prod_assembles_on_identity_platform_without_supabase` 는 `SUPABASE_*` 세 이름을
환경에서 **지운 뒤** `APP_ENV=prod` 조립을 세우고 OpenAPI 경로를 센다. 초록이다.

🔴 **그래도 지금은 채워야 한다.** 웹이 아직 Supabase 토큰을 보내기 때문이다(PLAN_63
Phase C 가 그것을 옮긴다). 백엔드만 먼저 넘기면 전 사용자의 로그인이 거부되고, 증상은
*"로그인이 안 된다"* 하나뿐이라 다시 로그인해도 같은 화면이 나온다. 그 결합을
`test_the_two_sides_of_the_login_switch_move_together` 가 지킨다.

즉 바뀐 것은 **성격**이다. 세 값은 *"코드가 요구하는 것"* 에서 *"아직 전환하지 않은
공급자에 필요한 것"* 이 됐고, Phase C 와 함께 폐기 대상으로 넘어간다.

⚠️ 전에 여기 있던 `mcp-manifest-json`·`storeos-scoped-credentials-json` 은 채웠고,
`langfuse-secret-key` 는 앱이 읽지 않아 마운트에서 뺐다(Terraform 이 항목도 지웠다).

---

## 13. 권장 순서

```
✅ 1  설정 소유권을 가른다 (§2)          09-04 해소 · 방향은 처음 처방과 반대
✅ 2  env 를 각자 주인에게 준다 (§3)      09-04 · 컨테이너 안쪽은 워크플로
✅ 4  GCS 스토리지 어댑터 (§9)           09-03
✅ 3  결제 벤더를 정한다 (§4.1)          09-04 · 토스 · 전송 구현 + 배선 완료. 키 값은 사람
   5a GitHub 변수 35개를 넣는다           ← 🙋 `emit_github_variables.py` 출력을 사람이 실행
   5b Supabase 시크릿 3개를 넣는다        ← 🙋 사용자 손
✅ 5c 지식 플레인 VM 에 Postgres+AGE 를 세운다 (§6)   09-04 · 실 VM 실측
   5d 샌드박스 제어 서비스 (§4.2 · 3~4일) ← 코딩 에이전트
   5e 배포 워크플로를 돌린다 → api·worker Ready
✅ 6  kp 러너 (§7)                        09-04 · 4개 적용됨
   7  데이터 이전 — 대상 경로는 스크립트가 스스로 고른다 (§14.1 #9)
   8  LAB-01 · 키 회전 (§4.3·§5)         ← 사람 일정에 달렸다
```

**5e 까지 가면 "떴다" 고 말할 수 있다.** 5a~5d 는 서로 독립이지만 §12 의 이유로 **넷 다**
끝나야 5e 가 성립한다. 그리고 5e 는 이 브랜치가 `main` 에 합쳐진 뒤에만 가능하다 —
워크플로 파일 중 `infra-drift.yml` 은 기본 브랜치에 없고, 나머지도 이 브랜치의 수정본이
아직 `main` 에 없다(53 커밋 앞).

---

## 14. 전수 감사 결과 · 69건

읽기 전용 감사 4건을 병렬로 돌려 얻었다. 원문과 읽는 법은
[`docs/audits/production_readiness_20260903/`](../audits/production_readiness_20260903/README.md)
에 있다.

| 영역 | 치명적 | 높음 | 중간 |
|---|---|---|---|
| 인프라 운영 | 7 | 8 | 12 |
| 데이터 이전 | 2 | 6 | 6 |
| 보안 | 1 | 6 | 13 |
| 웹 표면 | 1 | 2 | 5 |
| **합계** | **11** | **22** | **36** |

### 14.1 치명적 11건

상태는 2026-09-04 기준이다. **9건 닫힘 · 2건 남음.**

**인프라 (7)**

1. ✅ 알림 토픽에 구독자가 0이다 → `ops-relay` 를 되살리고 push 구독을 만들었다 (09-03)
2. 🔶 선언된 자원 19개가 실재하지 않는다 → IAM 7개는 만들었다. **Scheduler 7개와 Job 9개는
   시크릿 6개(§12)가 비어 리비전이 서지 못하므로 아직 수렴하지 못한다.** 시크릿이 차면
   `terraform apply` 한 번으로 닫힌다
3. ✅ api 서비스에 invoker 바인딩이 없다 → 참조를 끊고 적용, `allUsers`/`run.invoker` 실측
4. ✅ 지식 플레인 DB에 백업이 하나도 없다 → 일 1회 스냅숏·14일 보관, 디스크에 부착 실측
5. ✅ 커넥션 상한 초과 → `STOREOS_DB_POOL_MAX=3`. ⚠️ **한 번 죽은 값이 됐다** — Terraform 에
   넣은 뒤 소유권을 워크플로로 옮기자 런타임에 닿지 않게 됐고, 재서 발견해 워크플로로
   옮겼다. `test_connection_budget.py` 가 세 출처를 곱해 지킨다
6. ✅ 표류 게이트 미실행 → 원인이 둘이었다. 조건부가 남아 있었고, 그 조건은 환경 변수를
   저장소 범위에서 읽어 **애초에 영원히 거짓**이었다. 둘 다 고쳤다. ⚠️ 파일이 `main` 에
   없으므로 합쳐지기 전에는 일정 실행이 불가능하다
7. 🔶 배포 파이프라인 미집행 → 막던 것은 GitHub 변수 25개 공백이다. 35개를 파생하는
   스크립트를 만들었고 **실행은 사람 몫**이다(§13 5a). 나머지 16개는 사람 결정 값

**데이터 이전 (2)**

8. ✅ 빈 원본이 "전부 일치"로 성공 종료 → 거부하도록 고쳤다 (09-03)
9. ✅ 대안 경로가 유일한 방어를 끄게 한다 → 대상 검사를 원본 검사에서 분리하고 두 경로를
   측정해 고른다. FORCE 해제·복원·재확인이 한 트랜잭션 안에 있다. **실 PG16 에서 우회 권한
   없는 소유자 역할로 173개 표를 옮기고 복원까지 확인했다** (09-04)

**보안 (1)**

10. ✅ 지식 플레인 VM 이 소유자 롤 DSN 을 읽는 계정으로 동작 → 역할 0개인 전용 계정으로
    교체, VM 재기동 뒤 실측. `SECRETLESS_ROLES` 센서가 재발을 막는다

**웹 (1)**

11. ✅ 로그아웃 초대 경로가 프록시에 막힘 → 두 경로를 공개하고 `isPublicPath` 를 순수 함수로
    떼어 `proxy.test.ts` 를 만들었다. `/invite/` 를 지우면 빨개지는 것을 확인했다

### 14.2 높음 22건 중 눈에 띄는 것

- Supabase 세션 쿠키에 `secure` 가 없고 `httpOnly` 가 false 이며 수명이 400일이다
- Next.js 가 미들웨어 우회와 SSRF 취약점이 있는 판에 고정돼 있다
- 기본 Compute 서비스 계정이 프로젝트 편집자 권한을 들고 있다
- Cloud SQL 의 API 수준 삭제 보호가 꺼져 있고, Terraform state 버킷에 버전 관리가 없다
- Cloud SQL 이 단일 영역이다. 영역 장애가 곧 전면 중단이다
- 예산 알림이 없다. 공개 LLM 표면에 지출 상한이 없다
- 점검 사진 제출이 실사진에서 **항상** 실패한다. 두 상한이 409배 어긋나 있다
- 48개 화면과 88개 API 를 지키는 유일한 관문에 테스트가 한 건도 없다

### 14.3 🔒 이 결과를 어떻게 다룰 것인가

**세 건은 내가 직접 실측해 확인했다**(위 ✅). 나머지는 인용된 자리를 확인한 뒤 조치한다.
위임한 검증은 증거를 지어내는 경향이 있으므로, 감사마다 `파일:줄` 인용과 **확인하지 못한
것** 절을 강제했고 네 보고서 모두 그 절을 담고 있다.

⚠️ **감사 하네스 자체의 함정을 기록해 둔다.** 각 감사는 자기 최종 메시지만 호출자에게
전달되는데, 첫 회차에 넷 모두 한 줄짜리 응답만 보내 90여 번의 도구 호출 결과를 통째로
잃었다. 두 번째 요청에서 **파일로도 쓰게** 해서 되찾았다.

---

## 15. 오늘 고친 것 · 누적

| 항목 | 커밋 |
|---|---|
| DB 자격증명 발급 경로 (설계에는 있고 구현이 없던 단계) | `b3f2ee87` |
| GCS 스토리지 어댑터 + 전수 감사 문서 | `b419459d` |
| 이전 스크립트의 침묵-성공 경로 5건 | `af28e364` |
| GCS 버킷 · 오브젝트 IAM · 서명 URL 토큰 생성자 | 적용 완료 |
| `kp` 데이터베이스 · DSN 3종 · 구조 설정 2종 | 적용 완료 |
| 알림 구독 · Cloud SQL API 삭제 보호 · Cloud Run 삭제 보호 해제 | `e9c71ea8` |
| 컨테이너 안쪽 소유권 분리 · invoker 바인딩 · KP 스냅숏 · 소유권 센서 | `ed0c8085` |
| KP VM 전용 신원 · 표류 게이트 되살림 · `SECRETLESS_ROLES` 센서 | `c0bc46d8` |
| 초대 경로 공개 · `proxy.test.ts` · GitHub 변수 파생 스크립트 · Terraform 출력 8종 | `fb049924` |
| 커넥션 상한을 워크플로로 · `test_connection_budget.py` | `64b30bc7` |
| 이전 대상 경로 분리 · FORCE 해제 도구화 · 실 PG16 통합 테스트 | `7a641609` |
| Job IAM 6개 · worker 호출 권한 | 적용 완료 |

시크릿은 10개 → **15개**가 찼다(총 21개). 치명적 11건 중 **9건이 닫혔다.**

## 16. 🔴 이 세션이 저지른 실수 — 다음 사람이 같은 자리를 밟지 않게

| 실수 | 결과 | 어떻게 드러났나 |
|---|---|---|
| `open('w')` 로 파일을 쓰다 인코딩 오류 | `modules/runtime/main.tf` 가 **0바이트**가 됐다 | 줄 수를 세어서. `git checkout --` 로 복구했고 커밋돼 있어 잃은 것은 없었다 |
| 두 리소스에 글자까지 같은 `ignore_changes` 줄이 있었고 Edit 앵커가 뒤쪽 것에 붙었다 | 수정이 `web` 서비스에 들어가고 `shared_image` 는 그대로였다 | 센서가 빨간 채로 남아서. 앵커에 **앞쪽** 맥락을 넣어야 했다 |
| 센서의 비탐욕 `\[(.*?)\]` 가 `template[0` 에서 끊겼다 | 반환 집합이 비어 있지 않아 양성 대조가 공허하게 통과 | 결과값을 찍어 보고. 모양 검사를 더했다 |
| 수정을 Terraform 에 넣은 뒤 소유권을 워크플로로 옮겼다 | `STOREOS_DB_POOL_MAX=3` 이 커밋돼 있는데 효과 0 | 워크플로에서 이름을 세어서(0건). 소유권을 옮기면 값도 따라가야 한다 |
| `subprocess.run(text=True)` 가 Windows 에서 cp949 로 읽었다 | UTF-8 출력이 `None` 으로 바뀌고 *"not NoneType"* 만 보였다 | `encoding="utf-8"` 을 명시 |
| VM 시작 스크립트에서 `set -o pipefail` 아래 `tr … \| head -c 40` | `head` 가 먼저 닫혀 `tr` 이 SIGPIPE(141)로 죽고 스크립트가 그 줄에서 멈췄다. 비밀번호 파일은 정상이라 결과만 보면 성공처럼 보였다 | 직렬 콘솔의 종료 상태 141. 파이프 없는 `openssl rand -hex 20` 으로 |
| `metadata_startup_script` 인자로 시작 스크립트를 선언 | ForceNew 라 스크립트 한 글자에 VM 이 재생성됐다(두 번). 사설 IP 가 .2 → .3 → .4 | 두 번째 plan 의 *"must be replaced"*. `metadata.startup-script` 로 옮김 |

🔒 일곱 중 여섯은 **결과를 세어 봐서** 드러났다. 도구가 성공했다고 말한 것을 그대로 믿었으면
넷 다 조용히 남았을 것이다.
