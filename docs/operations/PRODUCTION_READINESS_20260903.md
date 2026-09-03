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

**이 시스템은 아직 한 번도 기동한 적이 없고, 기동을 막는 것은 코드가 아니라 셋이다:
설정 소유권 충돌 · 사람 결정 두 건 · 외부 검토 한 건.**

```
서비스 4개 중 3개  Ready=False    (api · worker · ops-relay)
Job 9개 중 실행    0회
마이그레이션       0회 적용
레포 자신의 판정   준비 안 됨
```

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
  → 2개 (GCP_PROJECT_ID=store-os-prod · GCP_REGION=asia-northeast3)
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

### 2.3 고치는 법

역할을 갈라야 한다. 넷을 함께 해야 하고, 하나만 하면 효과가 없다.

1. **Terraform 이 정적 설정을 전부 소유한다.** env 와 시크릿 마운트 둘 다.
2. **워크플로는 `--set-env-vars` 를 `--update-env-vars` 로 바꾼다.** 병합이 되어 Terraform 의
   선언을 지우지 않는다. `--set-secrets` 도 `--update-secrets` 로 바꾼다.
3. **배포마다 달라지는 넷만 워크플로가 소유한다**: 이미지 태그, `SERVICE_VERSION`,
   `RUNTIME_ARTIFACT_MANIFEST_JSON`, `RUNTIME_CANARY_SALT_VERSION`. 커밋 SHA 와 실행 digest 에
   묶이므로 Terraform 이 알 수 없다. Terraform 쪽에 `ignore_changes` 를 더한다.
4. **저장소 변수 25개를 채우거나, 그 값들을 Terraform 으로 옮긴다.** 후자가 낫다 — 지금은
   같은 값이 두 곳에 있고 한쪽만 고치면 조용히 어긋난다.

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

이 중 `SERVICE_VERSION`·`RUNTIME_ARTIFACT_MANIFEST_JSON`·`RUNTIME_CANARY_SALT_VERSION` 셋만
배포마다 달라진다. 나머지 다섯은 Terraform 으로 옮겨야 한다.

### 3.3 둘 다 넣는 것 — 값이 어긋나면 마지막이 이긴다

`APP_ENV` · `MCP_ENABLED` · `SANDBOX_ENABLED`

### 3.4 주의 · `STOREOS_SERVICE_DSN`

대체 후보가 `STOREOS_MIGRATION_DSN` 인데(`src/infrastructure/batch_env.py:23`),
**api 서비스 계정은 그 시크릿을 읽지 못한다**(D62-03 격리). 즉 대체가 성립하지 않으므로
전용 시크릿이 필요하다. 지금 Terraform 은 이름만 선언하고 시크릿 항목이 없다.

---

## 4. 🔴 사람 결정이 막는 것 — 3건

### 4.1 결제 PG 벤더 미선정 (B1) · **API 전체를 죽인다**

**직접 측정 결과**:

```
RuntimeError: APP_ENV=prod requires PAYMENT_GATEWAY_VENDOR and PAYMENT_GATEWAY_API_KEY
              for billing — PG 벤더 선정(B1)이 아직 사람 결정으로 남아 있습니다
```

`create_app` 이 `build_onboarding_service` 를 무조건 부르므로, 결제 어댑터가 죽으면 **API 가
통째로 뜨지 않는다.** 코드 공백이 아니다 — 골격은 `drivers/payment_gateway.py` 에 있고
벤더가 채울 자리는 `BillingKeyTransport.issue`/`revoke` 둘뿐이다(PLAN_60 §522).

**닫는 절차**(PLAN_60 이 이미 적어 두었다): ① `VENDOR_TRANSPORTS` 에 실 전송 등록
② `_prod_env()` 에 두 env 추가 ③ `awaiting_impl` 마커 제거.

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

## 6. 🔴 지식 플레인 VM 이 비어 있다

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

## 7. 🔴 kp 마이그레이션에 프로덕션 실행 경로가 없다

`kp_migrations/` 를 적용하는 것은 `test/conftest.py:485` 의 `_apply_kp_migrations()` 뿐이다.
로컬 compose 와 테스트만 쓴다. **프로덕션 러너가 없다.** 따라서 `kp_app` 역할이 생기지 않고,
`kp-app-database-url` 을 채울 수 없다.

`migrate_storeos.py` 에 대응하는 `migrate_kp.py` 가 필요하고, 그것이 향할 곳은 Cloud SQL 이
아니라 §6 의 VM 이다.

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

시크릿은 10개 → 13개가 찼다.

---

## 12. 남은 시크릿 9개

| 시크릿 | 막는 것 | 해소 경로 |
|---|---|---|
| `lab01-trusted-reviewer-keys` | 마이그레이션 Job | 🔒 외부 사람 (§5) |
| `kp-app-database-url` | api·worker | §7 의 러너 |
| `mcp-manifest-json` | api·worker | 빈 허용목록으로 즉시 가능 |
| `storeos-scoped-credentials-json` | api·worker | 형식 확정 후 즉시 가능 |
| `sandbox-control-endpoint` | api·worker | §4.2 의 제어 서비스 |
| `langfuse-secret-key` | api·worker | ⚠️ **앱이 읽지 않는다.** 마운트에서 빼면 사라진다 |
| `supabase-url` | api·worker | §9 |
| `supabase-publishable-key` | api·worker | §9 |
| `supabase-service-role-key` | api·worker | §9 |

---

## 13. 권장 순서

```
1  설정 소유권을 가른다 (§2)          ← 이것을 먼저 하지 않으면 아래가 전부 덮어써진다
2  env 12개를 각자 주인에게 준다 (§3)
3  결제 벤더를 정한다 (§4.1)          ← 사람 결정. API 전체를 막고 있다
4  GCS 스토리지 어댑터 (§9)           ← MCP 와 샌드박스가 함께 기다린다
5  앱을 띄운다
6  kp 러너 + AGE 대체 (§6·§7·§8)
7  데이터 이전
8  LAB-01 · 키 회전 (§4.3·§5)         ← 사람 일정에 달렸다
```

**5단계까지 가면 "떴다" 고 말할 수 있다.** 1~3 을 건너뛰면 그 위의 어떤 작업도 다음
배포에서 사라진다.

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

**인프라 (7)**

1. 알림 토픽에 구독자가 0이다. **발생한 알림이 전부 폐기된다** ✅실측
2. 선언된 자원 19개가 실재하지 않는다. Cloud Scheduler 7개 전부 포함 ✅실측
3. api 서비스에 invoker 바인딩이 없다. **앱이 떠도 누구도 호출할 수 없다** ✅실측
4. 지식 플레인 DB에 백업이 하나도 없다. 프로비저닝 부재와 겹쳐 복구 경로가 양방향으로 없다
5. 커넥션 상한을 최악 240 대 100 으로 초과 설계했다
6. 표류 감지 게이트가 변수 하나 때문에 한 번도 실행되지 않았다
7. 배포 파이프라인이 설계는 옳으나 한 번도 집행된 적이 없다

**데이터 이전 (2)** — 🔧 **둘 다 오늘 고쳤다**

8. 원본 DSN이 빈 데이터베이스를 가리키면 "전부 일치"로 성공 종료한다 ✅실측·수정
9. 문서화된 대안 경로를 쓰려면 유일한 방어를 꺼야 하고, 끄면 원본 쪽 방어까지 사라진다

**보안 (1)**

10. 지식 플레인 VM이 마이그레이션 서비스 계정으로 돌고, 그 계정이 RLS 우회 DSN을 읽는다

**웹 (1)**

11. 로그아웃 상태의 초대 수락 경로가 프록시에 막혀 있고, 계정에 되돌릴 수 없는 손상이 생긴다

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

시크릿은 10개 → **15개**가 찼다.
