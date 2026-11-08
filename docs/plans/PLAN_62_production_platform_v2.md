# PLAN_62. Production Platform v2 (신규 GCP 프로젝트 · Terraform · 서비스 분리 · DevOps 자동화)

| 항목 | 내용 |
|---|---|
| 문서 | Production Level 전환 계획 (인프라·배포·운영 자동화) |
| 상태 | Draft. **Phase 0~6 Complete (2026-09-03) · 코드 81%. 잔여는 Phase 7 뿐이고 사람 결정 3건에 종속** (2026-09-05 정정) |
| 작성일 | 2026-09-03 |
| 기반 | `.infra/spec.md` v2(draft) · `PLAN_34` · `PLAN_60` · `docs/operations/HANDOFF_20260819_GCP배포.md` |
| 규약 | 전역 CLAUDE.md TDD 프로토콜 + Clean Architecture + `docs/HARNESS_PROTOCOL.md` |
| 선행 | 없음. 단, Phase 7은 사람 결정 3건에 종속 |

---

## 0. 30초 요약

**2026-11-04 H9 반영:** [PLAN76](PLAN_76_langsmith_agent_platform_migration.md)에 따라 점주·직원 웹과 BFF는 Vercel Pro, 함수 리전은 서울 `icn1`에 둡니다. 아래 Cloud Run web 구성은 이전 계획 이력입니다. W에 Vercel 설정·환경 격리 검사·검사 CI를 추가하고 기존 Cloud Run web 배포 job을 비활성화했습니다. Terraform web 선언·계정·출력은 아직 동결 상태로 남습니다. GCP 적용 전에 제외 범위와 실제 state 영향을 검토해야 하며 D62-12 접촉 보류는 유지합니다. 현재 범위는 [P6 배포 준비 절차](../release/plan76/p6/RUNBOOK_deployment_20261104.md)를 따릅니다. 실제 배포는 하지 않았습니다.

이 계획은 운영 환경을 GCP 프로젝트에 Terraform으로 세우고, 실행체를 api·worker·ops 세 서비스로 구분하며, 결함 자동 리포팅과 자동 대응까지 구현한다. **이 제품은 아직 한 번도 배포된 적이 없다**(G-15). 따라서 이것은 이관이 아니라 첫 구축이고, 되돌릴 구 환경도 옮길 트래픽도 없다.

**측정으로 확인한 두 가지 제약이 이 계획의 모양을 정한다.**

첫째, api 컨테이너는 지금 `APP_ENV=prod`에서 뜨지 않는다. `create_app()`이 `build_payment_gateway_adapter()`를 무조건 호출하는데 등록된 벤더 전송이 0건이라 `RuntimeError`로 죽는다. 반면 워커 진입점 4개는 `create_app`을 부르지 않고 전용 빌더만 부르므로 **오늘도 prod에서 실행할 수 있다**. 따라서 api를 제외한 전부를 벤더 결정 전에 구축하고 검증할 수 있다.

둘째, 실행 digest는 `src/` 트리 전체와 파일 8개를 해시한다(`deploy/api/Dockerfile` 자신을 포함한다). 따라서 api와 worker가 서로 다른 이미지를 쓰면 digest가 갈라지고 run 생성이 막힌다. **서비스는 분리하되 이미지는 공유해야 한다.**

---

## 1. 개요

### 1.1 목표

프로덕션에서 실제 트래픽을 받을 수 있는 수준으로 플랫폼을 끌어올린다. 구체적으로는 인프라를 코드로 선언하고, 사용자 요청 처리와 자율 실행 루프를 격리하며, 장애가 사람의 관찰 없이 원장에 기록되고 자동 대응 제안까지 이어지게 만든다.

### 1.2 사용자 결정 4건 (2026-09-03)

| 축 | 결정 | 이 계획에 미치는 영향 |
|---|---|---|
| 배포 잠금 해제 | **벤더 결정까지 미룬다** | Phase 7이 게이트가 된다. Phase 1~6은 벤더와 무관하게 진행한다 |
| Terraform 범위 | **별도 프로젝트에 신규 구축** | import를 하지 않는다. 2차 실측에서 import 대상 자체가 없음이 드러났다(G-15) |
| 모듈 분리 | **서비스 분리 (api / worker / ops)** | 배포 단위를 셋으로 구분한다. 단 api·worker는 이미지를 공유한다(§3 D62-03) |
| DevOps 범위 | **자동 대응까지 (T1+T2)** | `.infra/spec.md`의 W0~W10 전부 |

### 1.2.1 후속 결정 5건 (2026-09-03 2차)

| 질문 | 결정 | 영향 |
|---|---|---|
| 프로젝트 ID·결제 계정 | **CLI로 생성한다.** 이름은 `retired-project`, 결제 계정은 `retired-billing-account` | Phase 1의 차단이 해소된다. 남은 것은 명령 실행뿐이다 |
| 데이터베이스 | **가급적 Google 생태계** | 주 DB는 Cloud SQL로 간다. 단 지식 플레인 DB는 갈 수 없다(§3 D62-09) |
| 국외 이전 판단 | **고려하지 않는다** | Phase 6의 선행 조건이 사라진다. OPEN-04를 이 계획에서 닫는다 |
| GitHub 필수 체크 | **지금은 하지 않는다.** 배포 후 다음 단계로 미룬다 | 유료 플랜이라 기술적으로는 가능하나 의도적으로 미룬다 |
| CI 실행 | **credit 비용 때문에 잠시 멈춘다** | 🔴 배포 게이트도 함께 멈춘다. Phase 0~6의 1차 센서가 로컬 실행이 된다(§3 D62-10) |

### 1.3 성공 기준

- [ ] 신규 프로젝트의 모든 리소스가 Terraform 코드에서 파생되고, `terraform plan`이 CI에서 drift 0을 보고한다.
- [ ] `/tick`이 api 서비스가 아니라 worker 서비스에서 실행되고, api의 요청 지연이 자율 루프 부하와 무관해진다.
- [ ] 프로덕션에서 500이 발생하거나 `/tick`이 멈추면 15분 안에 GitHub Issue가 열리고 Discord에 알림이 도달한다.
- [ ] 동일 결함이 반복돼도 Issue는 1개이고, 재발 시 재오픈된다.
- [ ] 열린 Issue에 대해 자동 대응 실행체가 진단과 수정 PR을 제안하고, 사람이 리뷰와 머지만 한다.
- [ ] api·worker가 동일한 실행 digest를 계산한다.

### 1.4 하지 않을 것

- Kubernetes를 도입하지 않는다(`PLAN_34 §2`와 정합).
- 자동 머지, 자동 배포 승인, 자동 롤백을 하지 않는다(`.infra/spec.md` D-007·D-008).
- 매장 인시던트(`PLAN_43`)와 운영 결함 원장을 같은 테이블이나 채널에 두지 않는다.
- 도메인 계약(`src/domain/interfaces/ports/`)과 런타임 계약(PLAN_27/28/29)을 재정의하지 않는다.
- LAB-01 readiness 값을 코딩 에이전트가 바꾸지 않는다.

---

## 2. 확인된 사실 (2026-09-03 실측)

| ID | 항목 | 값 | 출처 |
|---|---|---|---|
| G-01 | 컨테이너화 | Dockerfile 4개. 멀티스테이지·digest 고정·non-root·Chainguard Wolfi·HEALTHCHECK 적용 완료 | `deploy/api/Dockerfile`, `deploy/web/Dockerfile` |
| G-02 | 배포 토폴로지 | Cloud Run 서비스 2 + Job 9 + Scheduler 7. Job은 api 이미지를 `--command`로 덮어쓴다 | `backend-deploy.yml:43-75` |
| G-03 | 관리 리소스 총계 | **49개** (서비스 2 + Job 9 + Scheduler 7 + SA 5 + Secret 21 + AR 1 + VPC 2 + WIF 2). IAM 바인딩 제외. ⚠ 워크플로가 **만들 것들의 정의**이고 실재하는 리소스가 아니다(G-15). 🔴 시크릿 수는 Phase 2에서 17에서 21로 정정했다. 종전 값은 2026-08-07 스펙의 추정치였다 | 워크플로·부트스트랩 집계 |
| G-04 | IaC | **0개.** 명령형 bash 전용 (`bootstrap-production.sh` 591줄 + `backend-deploy.yml` 1,024줄) | 레포 전역 |
| G-05 | 배포 게이트 | `deploy`는 `needs: gate`, `gate`는 `backend-tests.yml` 전체. 그 안의 `release-readiness`는 **2026-09-06 부터 초록이다**(G-06 참조). 종전 값은 *"지금 실패한다"* 였다 | `backend-deploy.yml:15-19` |
| G-06 | blocking 공백 | **2건.** `lab01_calc_accuracy`·`lab01_eligibility_exposure` 둘 다 외부 노무 전문가 서명 대기이고 코드 잔여가 아니다. 🔴 **2026-09-06 정정 — 종전 3건은 실물과 달랐다.** `prod_assembly_from_reviewed_artifacts` 를 *"벤더 결정 대기"* 로 적었으나 그 결정은 2026-09-04 에 토스페이먼츠로 끝났고 해당 테스트는 통과하고 있었다. 소유자 승인으로 매니페스트를 실물에 맞췄고, 그 결과 실패 집합이 정확히 LAB01 둘이 되어 기술 CI 의 외부승인 지연 허용이 성립한다 | `test_readiness_manifest.py:168` |
| G-07 | api 부팅 차단 | `create_app` → `build_onboarding_service` → `build_payment_gateway_adapter`가 prod에서 `RuntimeError`. `VENDOR_TRANSPORTS`가 빈 dict | `composition.py:966-1010`, `payment_gateway.py:218` |
| G-08 | 워커 진입점 | `build_dossier_worker`·`build_automation_scheduler`·`build_observation_projection_worker`·`ingest_bizinfo_grants`를 부른다. **`create_app`을 부르지 않는다** | `scripts/workers/*.py` |
| G-09 | 실행 digest 범위 | `src/` 트리 전체 + 파일 8개(`pyproject.toml`·`uv.lock`·`deploy/api/Dockerfile`·`scripts/db/*` 4·`scripts/checks/*` 1) | `executable_digest.py:20-32` |
| G-10 | APP_ENV 허용값 | `{dev, prod}` 뿐. staging 값이 없다 | `app_env.py:15` |
| G-11 | `/tick` 위치 | api 서비스의 HTTP 라우트. Cloud Scheduler가 분 단위로 호출한다 | `main.py:493`, `backend-deploy.yml:690` |
| G-12 | 시크릿 노출 | `.env.bak.20260815`이 추적 파일이고 현행 키 15개와 값이 같다 | `git ls-files`, HANDOFF §1.1 |
| G-13 | 코드 결합 | `composition.py` 6,030줄이 단일 조립 지점. `main.py` 841줄이 라우터 30개를 마운트 | `wc -l` |
| G-14 | GitHub 플랜 | **유료 플랜이다**(2026-09-03 사용자 확인). 워크플로 주석의 "private·무료" 서술은 낡았다. 다만 credit 비용 때문에 CI를 일시 중단한다 | 사용자 확인. `backend-deploy.yml:24-31`이 낡음 |
| G-15 | GCP 프로젝트 | **`retired-project`가 존재하지 않는다.** 계정의 프로젝트 6개는 전부 무관하다. 즉 배포된 적이 한 번도 없다 | `gcloud projects list` |
| G-16 | 결제 계정 | 3개 중 `retired-billing-account`(My Billing Account 1) 하나만 `OPEN=True` | `gcloud billing accounts list` |
| G-17 | 부트스트랩 전제 | 프로젝트를 **만들지 않는다.** 이미 있고 결제가 켜진 상태를 요구한다 | `bootstrap-production.sh:270-273` |
| G-18 | Cloud SQL 확장 | **Apache AGE를 지원하지 않는다.** pgvector는 지원한다(0.8.5) | Cloud SQL 공식 문서 2026-09-03 조회 |
| G-19 | 지식 플레인 의존 | `kp` DB가 `CREATE EXTENSION age`를 요구한다. `PLAN_32` Q4가 이미 self-host PG16을 결정해 뒀다 | `kp-db/initdb/01-init-extensions.sql:5`, `PLAN_32:68` |
| G-20 | 인증 결합 | Supabase Auth가 백엔드 3파일(JWKS 검증·디렉터리·워크스페이스 프로비저닝)과 웹 12파일에 걸쳐 있다 | `src/infrastructure/auth/supabase_jwt.py`, `web/lib/supabase/*` |

### 2.1 `.infra/` 문서가 낡은 3곳

`.infra/context.md`와 `spec.md`는 2026-08-07 기준이고 이후 다음 세 항목이 바뀌었다. Phase 0에서 정정한다.

| 낡은 진술 | 현재 사실 |
|---|---|
| "web 컨테이너 Dockerfile·배포 워크플로 없음" | `deploy/web/Dockerfile` + `web-deploy.yml` 존재 |
| "OKF 워커에 운영 Job 없음"(HANDOFF §1.2) | `store-os-okf-ingest`·`store-os-okf-purge` Job과 Scheduler 존재 |
| D-005 "리소스 십수 개 규모에 Terraform은 과하다" | 실측 45개. 같은 문서의 전환 트리거 `managed_resource_count > 40`에 도달 |

---

## 3. 아키텍처 결정

### D62-01 · 신규 GCP 프로젝트에 Terraform으로 구축한다 · 🔴 되돌림: 프로젝트 삭제 후 재구축

**채택** `retired-project`를 새로 만들고 모든 리소스를 Terraform으로 선언한다.

**🔒 초판의 전제 하나가 틀렸다.** 초판은 이 결정을 "기존 45개를 import할 것인가"의 대안으로 적었으나, 실측하면 그 45개는 **워크플로가 만들 것들의 정의일 뿐 실재하지 않는다**(G-15). 따라서 import 대상 자체가 없고, 이 결정은 선택이라기보다 유일한 경로다. 이름에 `v2`를 붙이지 않는 이유도 같다.

**근거** 사용자 결정이다. 그리고 이 선택은 `PLAN_00 §1.1`이 2026-08-19에 이미 내린 결정과 정합한다. 그 결정은 Supabase 콘솔 실셋업을 폐기하면서 "GCP 마이그레이션 때 다른 DB로 이전할 예정"이라고 적었다. 즉 데이터 이전은 새로 생긴 범위가 아니라 이미 예정돼 있던 작업이다.

**기각** 45개 전량 import. 2차 실측 전에는 "import 중 실수하면 운영 리소스를 재생성할 위험"이 기각 사유였는데, 지금은 더 단순하다. **import할 것이 없다.**

**대가** 없다. 초판에서는 "컷오버 기간에 프로젝트 두 개의 비용이 겹친다"라고 적었으나 그것은 구 프로젝트가 있다는 가정 위의 진술이었다. 실측하면 `retired-project`가 존재하지 않으므로(G-15) 겹칠 비용이 없다. Supabase 비용만 데이터 이전 완료까지 남는다.

### D62-02 · D-005(Terraform 기각)를 갱신한다 · 🟢 되돌림: 결정 문서 되돌림

**채택** `.infra/spec.md` D-005를 D-005-R1로 대체한다. 기각을 뒤집는 것이 아니라, 그 문서가 스스로 정한 전환 조건에 도달했음을 기록한다.

**근거** D-005의 기각 사유는 "리소스 십수 개 규모"였고 `ledger.yaml`의 `T2_to_T3` 트리거가 `managed_resource_count > 40`이면 `terraform_migration`을 해제한다고 적어 뒀다. 실측 45개다. 결정을 위반하는 것이 아니라 결정이 예고한 시점이 온 것이다.

**🔒 비양보** 기존 결정을 조용히 덮어쓰지 않는다. D-005 원문을 남기고 갱신 사유와 측정치를 함께 적는다. 6개월 뒤 같은 논의를 다시 하지 않기 위해서다.

### D62-03 · 서비스는 분리하되 api·worker는 이미지를 공유한다 · 🟡 되돌림: 이미지 분리 후 digest 계약 재설계

**채택** Cloud Run 서비스를 api·worker·ops·web 넷으로 구분한다. api와 worker는 **동일한 이미지**를 쓰고 진입점·서비스 계정·스케일 프로필만 다르게 한다. ops는 별도 이미지를 쓴다.

**H9 후속 변경:** web은 Vercel로 분리합니다. api·worker 공유 이미지 계약은 유지합니다. 위 Cloud Run web 결정은 이력이며 실제 Terraform 선언의 제외·인수는 P6 잔여입니다.

**근거** `compute_executable_digest`가 `src/` 트리 전체와 `deploy/api/Dockerfile` 자신을 해시한다(G-09). api용으로 라우터를 덜어낸 슬림 이미지를 만들면 digest가 갈라지고, 그 결과는 오류 메시지가 아니라 run 생성 거부다. 증상이 원인을 닮지 않는다.

ops는 다르다. `.infra/spec.md` D-003이 정한 대로 제품 런타임과 격리된 별도 아이덴티티·별도 시크릿을 쓰고, 실행 digest 계약에 참여하지 않는다. 따라서 별도 이미지가 옳다. 이슈 트래커 자격증명을 제품 서비스 계정에 주지 않는 것이 이 분리의 핵심이다.

**기각** api·worker 이미지 분리. digest 계약을 함께 재설계해야 하고, 그 계약은 `model_versions` 핀과 run 생성 경로에 걸쳐 있다.

**forward_constraint** `set_now:` 이미지 공유를 코드로 강제한다. 나중에 붙이면 이미 갈라진 뒤다.

### D62-04 · `/tick`을 worker 서비스로 이관한다 · 🟡 되돌림: 라우트 원복 + Scheduler 재배선

**채택** `/tick` 라우트를 api에서 걷어내고 worker 서비스에 둔다. Cloud Scheduler의 대상을 worker URL로 바꾼다.

**근거** 지금은 자율 실행 루프가 사용자 요청과 같은 프로세스·같은 스케일 그룹을 쓴다. 에이전트 tick 하나가 길어지면 대시보드 요청이 같은 인스턴스에서 대기하고, api의 `max=20` 확장이 두 부하에 함께 반응한다. 서비스 분리의 실질적 이득이 여기에 있다.

**⚠ 주의** `/tick`의 인증(OIDC 또는 HMAC), drain 가드, 멱등 계약을 그대로 옮긴다. 이관 과정에서 인증이 느슨해지면 자율 루프를 외부에서 발화시킬 수 있다.

### D62-05 · 벤더 결정 전까지 api를 제외하고 구축·검증한다 · 🟢 되돌림: 순서 변경

**채택** Phase 1~6에서 네트워크·아이덴티티·시크릿·워커·관측·ops를 전부 세우고 검증한다. api 서비스만 Phase 7로 미룬다.

**근거** G-08이 결정적이다. 워커 진입점 4개는 `create_app`을 부르지 않으므로 `APP_ENV=prod`에서 오늘도 실행된다. 따라서 데이터 계층, 워커, 관측, 결함 원장, 자동 대응까지 실제 prod 환경에서 관통 검증할 수 있다.

**기각** `APP_ENV=staging` 신설. 허용값이 `{dev, prod}` 둘뿐이고(G-10), 세 번째 값을 넣으면 prod 전용 fail-closed 가드 전체가 그 값에서 어떻게 동작하는지를 다시 정의해야 한다. 게이트를 넓히는 변경이라 이 계획의 범위를 벗어난다.

**기각** 더미 벤더 전송 등록. 조립은 성공하지만 `test_payment_adapter_is_the_first_code_gap`이 빨개지고 readiness 매니페스트가 출시 가능을 주장하게 된다. 그 테스트가 경고한 상태, 즉 게이트가 자기 반대를 증거로 쓰는 상태가 된다.

### D62-09 · 데이터 평면을 셋으로 나눈다 · 🟡 되돌림: 주 DB만 되돌리면 된다

🔴 **2026-09-03 · 인증 조항이 대체됐다.** 사용자 결정으로 Supabase Auth 도 GCP
Identity Platform 으로 옮긴다. 정본은 `PLAN_63` 이고 근거는 그 문서 §1 의 실측이다.
이 결정의 데이터베이스 조항(주 DB → Cloud SQL, 지식 플레인 DB → GCE)은 그대로 유효하다.

**채택** "가급적 Google 생태계" 결정을 다음 셋으로 분해한다.

| 대상 | 목적지 | 성격 |
|---|---|---|
| 주 DB (`storeos`) | **Cloud SQL for PostgreSQL** (asia-northeast3) | 관리형. pgvector 지원(G-18) |
| 지식 플레인 DB (`kp`) | **GCE 자체 호스팅 PG16 + AGE + pgvector** | 관리형 불가. Google 인프라이지만 관리형 서비스는 아니다 |
| 인증 (Supabase Auth) | **당분간 유지.** Identity Platform 이관은 별도 계획으로 분리한다 | 배포와 직교한다 |

**근거** Cloud SQL은 Apache AGE를 지원하지 않는다(G-18, 공식 문서 2026-09-03 조회). `kp` DB는 `CREATE EXTENSION age`를 요구하므로(G-19) Cloud SQL로 갈 수 없다. 이것은 새로 생긴 제약이 아니다. `PLAN_32` Q4가 2026-06-25에 같은 이유로 "self-host PG16(운영 Supabase와 분리된 전용 DB)"를 이미 결정했고, 그 결정이 지금도 유효함을 재확인한 것이다.

**인증을 분리하는 이유** Supabase Auth를 Identity Platform으로 옮기는 작업은 백엔드 3파일과 웹 12파일에 걸친다(G-20). 그런데 그 작업은 배포를 막지 않는다. Supabase Auth는 지금 동작하고, 옮기는 시점이 배포 전이든 후든 순서 제약이 없다. 배포 목표에 그것을 묶으면 목표가 커지기만 한다.

**⚠ 가정을 명시한다** 이 분리는 "Supabase를 계속 쓴다"가 아니라 "배포를 인증 이관에 종속시키지 않는다"다. `PLAN_00 §1.1`의 "다른 DB로 이전" 의도는 주 DB 이관으로 충족되고, 인증은 후속 계획이 소유한다. 이 판단이 틀렸다면 Phase 7에 인증 이관을 넣고 공수를 다시 잡아야 한다.

### D62-10 · CI 중단 기간에는 로컬 실행이 1차 센서다 · 🟢 되돌림: CI 재개

**채택** credit 비용으로 CI를 멈추는 동안 Phase별 품질 게이트를 로컬에서 실행하고 결과를 커밋 메시지가 아니라 Phase 완료 기록에 남긴다. GitHub 필수 체크 지정은 배포 이후로 미룬다.

**🔴 무엇이 위험한가** CI가 멈추면 `backend-deploy`의 게이트도 함께 멈춘다. 그리고 이 레포는 그 상태를 이미 한 번 겪었다. 2026-08-28 이후 Actions 분이 소진돼 CI가 실제로 돌지 않았고, readiness 게이트가 빨간 것을 **아무도 몰랐다**. 게이트가 죽어 있으면 그 게이트가 지키던 것도 함께 조용해진다.

**🔒 그러므로 규율로 대체하지 않는다.** 각 Phase의 완료 조건에 실행할 명령을 명시하고, 돌리지 않은 숫자를 기록하지 않는다. 적는 순간 그것은 측정이 아니라 주장이 되고, 다음 사람은 그것을 측정으로 읽는다.

### D62-11 · 국외 이전 판단을 이 계획에서 닫는다 · 🟢 되돌림: 재개방

**채택** 사용자 결정에 따라 개인정보보호법 국외 이전 판단(OPEN-04)을 고려하지 않는다. Phase 6의 선행 조건에서 제거한다.

**🔒 유지하는 것** 판단을 걷어내는 것이지 마스킹을 걷어내는 것이 아니다. `pii_policy: redacted_only`와 `test_report_redaction.py`는 그대로 둔다. 원문 로그와 PII를 이슈 본문에 싣지 않는 것은 법적 요건과 별개로 운영 위생이다.

### D62-12 · GCP 접촉을 보류하고 코드만 진행한다 (2026-09-03 사용자 결정) · 🟢 되돌림: 보류 해제

**채택** `gcloud`·`terraform apply`로 실제 자원을 만들거나 바꾸는 작업을 전부 멈춘다. 코드 작성·로컬 검증·테스트는 계속한다.

**보류하는 것** 프로젝트 생성, 결제 계정 연결, API 활성화, `terraform init`(원격 state 생성)과 `apply`, Secret Manager 항목 생성, 키 폐기·재발급, Cloud SQL·GCE 기동.

**진행하는 것** Terraform 코드 전체(`terraform validate -backend=false`로 검증), 서비스 분리와 `/tick` 이관, 구조화 로깅, 결함 원장과 자동 대응의 구현과 단위 검증.

**🔴 그래서 Phase 완료의 뜻이 둘로 갈린다.** 이 구별을 문서로만 두면 다음 사람이 "Phase 1 완료"를 "프로젝트가 생겼다"로 읽는다. 이 레포는 자기신고 진척이 한 칸 미끄러지는 것을 이미 여러 번 겪었다. 그래서 §8 진척표를 **코드**와 **적용** 두 열로 나눈다.

**🔒 키 회전도 함께 멈춘다.** `.env.bak.20260815`의 `git rm --cached`만 먼저 하고 싶어질 수 있는데, **하지 않는다.** 추적을 풀어도 히스토리에는 남으므로 노출 범위가 줄지 않는다. 줄어드는 것은 *눈에 띄는 정도*뿐이고, 그러면 진짜 조치(폐기·재발급)가 끝난 것처럼 보인다. `test/security/test_no_secret_files_tracked.py`의 예외 등재를 그대로 둔다.

### D62-06 · 관측 리소스도 Terraform으로 선언한다 · 🟢 되돌림: 선언형 JSON으로 환원

**채택** 알림 정책 5종, 로그 기반 지표 5종, 업타임 체크를 Terraform 리소스로 둔다. `.infra/spec.md` D-005가 정한 "선언형 JSON + 멱등 apply"를 대체한다.

**근거** D62-01로 Terraform이 이미 들어오므로, 관측 리소스만 별도 JSON 체계로 두면 선언 위치가 둘이 된다. drift 감지도 `terraform plan` 하나로 통합된다.

### D62-07 · 자동 대응은 propose-only를 유지한다 · 🟢 되돌림: 워크플로 권한 조정

**채택** `.infra/spec.md` D-007을 그대로 승계한다. 자동 대응 실행체는 진단 코멘트와 수정 PR까지만 만든다. 머지·배포 권한이 없고 main 직접 push를 금지한다. 이슈당 재시도 상한은 2회다.

**근거** 기존 CI 게이트가 이미 강력한 검증자이고, 레포 전반의 propose-only 철학(soft memory·approval outbox)과 같은 모양이다.

### D62-08 · 시크릿 회전을 Phase 2의 완료 조건으로 둔다 · 🟢 되돌림: 없음(되돌릴 이유가 없다)

**채택** 노출된 키 15개(G-12)를 전부 폐기하고 재발급한 뒤 신규 프로젝트의 Secret Manager에만 넣는다. `.env.bak.20260815`을 추적에서 제거한다.

**근거** 노출된 15개는 백업이 아니라 **지금 쓰는 키**다(G-12). 프로젝트를 새로 세우면서 그대로 옮기면 노출 상태가 그대로 운영으로 들어간다. 그리고 신규 Secret Manager를 채우는 순간이 회전의 자연스러운 시점이다. 그 시점을 놓치면 다음 기회는 사고가 난 뒤다.

---

## 4. 대상 아키텍처

### 4.1 배포 단위

| 서비스 | 이미지 | 진입점 | 서비스 계정 | 스케일 | 책임 |
|---|---|---|---|---|---|
| `api` | 공유(api-image) | `uvicorn src.infrastructure.api.main:app` | `api-runtime` | min=0 max=20 | 사용자 요청 처리. 테넌트 RLS 컨텍스트 표면 |
| `worker` | **공유(api-image)** | `/tick` 전용 앱 | `worker-runtime` | min=0 max=5 | 자율 실행 루프. outbox 발송 |
| `ops` | 전용(ops-image) | ops-relay | `ops-runtime` | min=0 max=2 | 결함 정규화·원장 기록·자동 대응. **제품 런타임과 격리** |
| `web` | Vercel Next.js build | `web/` | Vercel 환경별 설정 | 함수 `icn1` | 점주·직원 웹·BFF. 구 Cloud Run 선언은 동결 이력 |
| `sandbox-control` | **공유(api-image)** | `uvicorn src.infrastructure.api.sandbox_control_main:app` | `sandbox-control` | min=0 max=3 | 샌드박스 요청 원장·러너 Job 지휘. **내부 전용, 제품 시크릿 없음** |

Cloud Run Job 은 10개다. 이미 공유 이미지에 진입점만 덮어쓰는 방식이고, 이 계획이 바꿀
이유가 없다.

🔴 **2026-09-06 추가 (PLAN_65 Phase 4).** 서비스 하나와 Job 하나가 늘었고, 그와 함께
서비스 계정이 7종에서 **9종**이 됐다. 늘어난 둘은 `sandbox-control` 과 `sandbox-runner`
이며, 나눈 이유가 이 절의 다른 분리와 다르다.

- `sandbox-control` 은 원장을 적고 러너 Job 을 친다. 제품 시크릿을 **하나도** 받지
  않으며, 원장 DSN 도 제품 `app` 역할이 아니라 전용 역할 `sandbox_control` 의 것이다
  (마이그레이션 0107). 수신은 내부 전용이고 부르는 신원은 `api` 와 `worker` 뿐이다.
- `sandbox-runner` Job 안에서는 **신뢰할 수 없는 코드가 실제로 돈다.** 그래서 시크릿을
  하나도 주지 않는다 — 그 컨테이너의 env 는 실행된 코드가 전부 읽을 수 있으므로, 거기
  실린 시크릿은 그 코드에게 준 것과 같다.

⚠️ **메타데이터 서버까지 막지는 못했다.** Cloud Run 태스크 안에서 `169.254.169.254` 는
그대로 도달 가능하므로, 실행된 코드가 러너 서비스 계정의 토큰을 얻을 수 있다. 그래서
그 계정이 가진 권한을 **샌드박스 출력 버킷 쓰기 하나**로 좁혔고, 그 버킷에는 그 실행이
만든 것 외에 아무것도 없다. 제어 서비스가 바이트를 제품 버킷으로 옮긴 뒤에야 참조가
원장에 적힌다.

### 4.2 Terraform 레이아웃

```
infra/terraform/
├── modules/
│   ├── network/          VPC · subnet · Cloud NAT · 방화벽
│   ├── identity/         WIF pool·provider · SA 7종 · IAM 바인딩
│   ├── registry/         Artifact Registry
│   ├── secrets/          Secret Manager 17개 (값은 코드에 없다)
│   ├── data/             Cloud SQL(주 DB) · GCE PG16+AGE(지식 플레인 DB)
│   ├── runtime/          Cloud Run 서비스 4 · Job 9 · Scheduler 7
│   ├── observability/    로그 기반 지표 5 · 알림 정책 5 · 업타임 체크 · Pub/Sub
│   └── ops/              ops-relay 전용 리소스
└── envs/
    └── prod-v2/          main.tf · variables.tf · backend.tf (GCS state)
```

**🔒 시크릿 값은 Terraform 코드와 state에 두지 않는다.** Secret Manager의 *컨테이너*만 선언하고 값은 콘솔 또는 별도 경로로 주입한다. Terraform state는 값을 평문으로 담기 때문이다.

**2026-11-05 PLAN76 시험 환경 추가:** 실제 production root는 `envs/prod`이며 위 초기 트리의 `prod-v2`는 이력입니다. 새 `envs/staging`은 독립 GCS state prefix `plan76/staging`을 사용합니다. 환경 2개에 따른 T3 검토와 production 복합 모듈을 그대로 재사용하지 않은 이유는 [staging 구성 설명](../../infra/terraform/envs/staging/README.md)에 있습니다. production 모듈·state 주소는 바꾸지 않으며 새 시험 root는 API·manual migration/dispatcher Job·private SQL·GCS·Registry·Secret 컨테이너로 범위를 제한합니다. 실제 자원 생성·GCP 접촉·비용·운영 전환은 별도 승인과 인수 대상입니다.

### 4.3 결함 리포팅 흐름

```
 [api 예외] [tick 실패] [DLQ 적재] [엔드포인트 무응답] [CI 실패] [배포 실패]
      └────────┴──────────┴───────────────┴──────────────┘        │
                          ▼                                       │
             구조화 로그 (JSON · PII 마스킹)                        │
                          ▼                                       │
             로그 기반 지표 5종                                     │
                          ▼                                       │
             알림 정책 5종  ◀──────────────────────────────────────┘
                          ▼
                   Pub/Sub 토픽
                          ▼
              ops-relay (정규화 · fingerprint · 멱등)
                          ▼
        GitHub Issues (단일 원장)  ──▶  Discord 미러 (알림 전용)
                          ▼
              자동 대응 실행체 (propose-only)
                          ▼
              기존 CI 게이트  ──▶  사람 리뷰·머지
```

---

## 5. 구현 Phase

> 각 Phase는 RED → GREEN → REFACTOR를 따르고 품질 게이트를 통과해야 다음으로 넘어간다.
> 🔒 **Phase마다 전체 pytest를 돌리지 않는다**(`HARNESS_PROTOCOL §7`). 바뀐 디렉터리와 `test/harness/`를 돌리고, 계약을 바꿨을 때와 묶음 종료 시에만 전량 실행한다.

### Phase 0. 결정 등재와 문서 정정 (0.5일)

**목표** 낡은 사실 3곳을 고치고 사용자 결정 4건을 등재한다.

**RED**
- [ ] `test/unit/deploy/test_infra_spec_freshness.py`: `.infra/spec.md`가 주장하는 사실이 실제 워크플로와 일치하는지 센서. ① web 배포 워크플로 존재 ② OKF Job 2종 등재 ③ 관리 리소스 수가 ledger의 T3 트리거 값과 정합. **초기 상태는 실패다.**

**GREEN**
- [ ] `.infra/spec.md` §2 F-표와 §6 D-005를 갱신한다(D62-02).
- [ ] `.infra/ledger.yaml`의 `managed_resource_count` 실측치와 `spec_status`를 반영한다.
- [ ] `.infra/log.md`에 재개 이력과 사용자 결정 4건을 추가한다.
- [ ] `docs/operations/HANDOFF_20260819_GCP배포.md` §1.2를 해소 표시한다.
- [ ] `docs/plans/PLAN_00_index.md §1.1`에 PLAN_62를 등재한다.

**품질 게이트** `pytest test/unit/deploy test/harness` · `ruff check` · 문서 링크 무결성

---

### Phase 1. Terraform 골격과 신규 프로젝트 (2일)

**목표** `terraform apply`가 빈 프로젝트에서 성공하고 API 13종이 활성화된다.

**RED**
- [x] `test/unit/deploy/test_terraform_layout.py`: ① `infra/terraform/envs/prod-v2/backend.tf`가 원격 GCS state를 쓴다 ② 모듈 8개가 존재한다 ③ `.tf` 파일에 시크릿 값 패턴이 0건이다 ④ 하드코딩된 프로젝트 ID가 0건이다.

**GREEN**
- [x] 프로젝트를 만들고 결제 계정을 연결한다. 사용자 확인 결과 남은 것은 명령 실행뿐이다(G-15·G-16·G-17).
  ```
  gcloud projects create retired-project
  gcloud billing projects link retired-project --billing-account retired-billing-account
  ```
- [x] `infra/terraform/` 골격을 §4.2대로 만든다.
- [x] state용 GCS 버킷을 만든다(버전관리 켬, 균일 접근 제어).
- [x] API 13종을 활성화한다(기존 10 + `monitoring`·`clouderrorreporting`·`pubsub`).
- [x] `terraform fmt -check`·`terraform validate`를 로컬 게이트로 세운다. CI 등재는 재개 시점에 한다(D62-10).

**⚠ 이름을 `retired-project`로 두는 이유** 구 환경이 없으므로(G-15) `v2` 접미사를 붙일 대상이 없다. 그리고 `bootstrap-production.sh:4`가 이미 그 이름을 하드코딩하고 있어서, 다른 이름을 쓰면 부트스트랩과 Terraform이 서로 다른 프로젝트를 가리키게 된다.

**⚠ 정직한 한계** pytest는 Terraform의 *의미*를 검증하지 못한다. 파이썬 센서는 파일 구조와 금지 패턴만 본다. 실제 검증은 `terraform validate`와 `plan`이 하고, 그것을 CI 게이트로 세운다.

**품질 게이트** `terraform validate` 통과 · `pytest test/unit/deploy` · 프로젝트에 리소스 0개인 상태에서 `plan`이 수렴

**✅ 2026-09-03 완료 · 실측** `terraform validate` Success · `fmt -check` exit 0 ·
`pytest test/unit/deploy` 290 passed · 리소스 0개 프로젝트에서 `plan`이
**162 to add, 0 to change, 0 to destroy** 로 수렴했다.

⚠️ **소유 계정을 두 번 옮겼다.** `aquaphobian1` → `aquaphobian123` → `retired-operator`.
따라서 G-16 이 기록한 결제 계정은 더 이상 이 프로젝트의 것이 아니다. 현재 값은
`retired-billing-account` 이고 원장이 그것을 기록한다.

🔴 **`apply` 는 아직 돌리지 않았다.** Cloud Run 넷이 `:bootstrap` 태그 이미지를 가리키는데
Artifact Registry 는 같은 `apply` 가 만들므로 비어 있다. 그리고 Secret 22개는 컨테이너만
만들고 값을 넣지 않는다(의도된 설계다). 즉 지금 `apply` 하면 앞의 자원은 서고 Cloud Run
단계에서 멈춘다. 순서는 Phase 2 의 키 회전 뒤에 정한다.

---

### Phase 2. 아이덴티티·네트워크·데이터 평면과 키 회전 (2.5일)

**목표** 배포 주체가 keyless로 인증하고, 노출된 키 15개가 폐기되며, 워커가 붙을 데이터베이스가 선다.

**RED**
- [ ] `test/security/test_no_secret_files_tracked.py`의 `.env.bak.20260815` 예외 등재를 제거한다. **그 즉시 실패한다.**
- [ ] `test/unit/deploy/test_service_account_separation.py`: ops용 서비스 계정이 제품 시크릿에 바인딩되지 않는다(D62-03).

**GREEN**
- [ ] `modules/network`: VPC·subnet·Cloud NAT·방화벽.
- [ ] `modules/identity`: WIF pool·provider, 서비스 계정 7종, 최소권한 IAM.
- [ ] `modules/secrets`: Secret Manager 컨테이너 17개.
- [ ] `modules/data`: **Cloud SQL for PostgreSQL**(주 DB) + **GCE PG16+AGE+pgvector**(지식 플레인 DB). 둘로 나뉘는 이유는 D62-09에 있다.
- [ ] 마이그레이션과 체크포인터를 신규 주 DB에 적용한다(`migrate_storeos.py` · `setup_storeos_checkpointer.py`).
- [ ] 노출 키 15개를 전부 폐기하고 재발급해 신규 프로젝트에만 넣는다(D62-08).
- [ ] `git rm --cached .env.bak.20260815` 후 커밋한다.

**⚠ 체크포인터는 마이그레이션이 아니다.** 이 레포는 `storeos_live`·`storeos_dev`에서 같은 함정을 이미 두 번 겪었다. 마이그레이션이 전부 적용된 DB에 `checkpoints` 테이블이 없으면 `/tick`이 500이고, 화면은 "자동 처리 중 0"이라는 정상처럼 생긴 문장만 말한다.

**🔴 사람 작업** 키 폐기·재발급은 각 공급자 콘솔에서 사람이 한다. 코딩 에이전트가 대신하지 않는다.

**품질 게이트** `pytest -m security` · `terraform plan` drift 0 · WIF로 `gcloud auth`가 성공

---

### Phase 3. 서비스 분리: api / worker (2.5일)

**목표** `/tick`이 worker 서비스에서 실행되고, api와 worker의 실행 digest가 같다.

**RED**
- [x] `test/unit/deploy/test_executable_bundle_is_image_shared.py`: api와 worker의 Cloud Run 정의가 **동일한 이미지 참조**를 쓴다. 갈라지면 실패한다(D62-03).
- [x] `test/unit/deploy/test_tick_moved_to_worker.py`: ① api 앱에 `/tick` 라우트가 없다 ② worker 진입점이 그것을 소유한다 ③ Scheduler 대상이 worker URL이다 ④ 인증 메커니즘이 이관 전후로 동일하다.
- [x] `test/unit/deploy/test_runtime_definition_parity.py`: Terraform과 배포 워크플로의 리소스 **이름 집합**이 같다. 소유자가 둘인 동안 한쪽에만 리소스를 더하는 것을 막는다.

**GREEN**
- [x] worker용 진입점을 만든다: `src/infrastructure/api/worker_main.py`.
- [x] `/tick` 라우트와 인증·drain 가드를 이관한다.
- [x] `modules/runtime`에 서비스와 Job 9종을 선언한다.
- [x] Scheduler 7종을 선언하고 tick 대상을 worker로 지정한다.

**🔒 이관 시 유지할 것** OIDC 또는 HMAC 인증, drain 가드, `run_tick`의 멱등 계약. 셋 중 하나라도 느슨해지면 자율 루프를 외부에서 발화시킬 수 있다.

**품질 게이트** `pytest test/unit/deploy test/e2e test/harness` · 두 서비스가 같은 digest를 보고 · Scheduler가 worker를 호출해 tick 1회 성공

#### 실행 기록 (2026-09-03)

**서비스는 3종이지 4종이 아니다.** 계획서가 "서비스 4종"이라 적은 것은 모듈 경계를 가로지른 합계였다. `modules/runtime`이 api·worker·web 셋을 소유하고, 넷째인 ops-relay는 `modules/ops`가 Phase 5에서 소유한다. 한 모듈에 몰아 넣으면 ops 경계(D62-03)가 흐려진다.

**🔴 얇은 worker가 결제 벤더 결정 전에도 prod에서 뜬다.** `create_worker_app`은 `create_app`을 부르지 않는다. 이유는 부하 격리 하나가 아니라 둘이다. `create_app`은 제품 서비스 30여 개를 먼저 조립하고 그 안의 `build_onboarding_service`가 결제 게이트에서 죽는다. 따라서 worker를 얇게 유지하는 것이 **벤더 결정을 기다리는 동안 자율 루프 경로 전체를 실 운영 환경에서 검증할 수 있게** 한다. 이 성질은 편의가 아니라 계약이므로 `test_the_worker_does_not_assemble_the_product_app`이 고정한다.

**🔴 worker가 처음엔 요청 하드닝이 없었다.** 최초 구현은 예외 처리기와 접근 로그를 빠뜨려, `/tick`의 처리되지 않은 예외가 traceback을 응답에 실을 수 있었다. api에서만 쓰던 것을 `internal_surface.install_request_hardening`으로 꺼내 **양쪽이 같은 구현을 쓰게** 고쳤다. 인증기(`make_internal_authorizer`)도 같은 이유로 공유한다: 사본이 둘이면 한쪽만 느슨해져도 평상시에는 아무 증상이 없다.

**🔴 OIDC 청중을 함께 옮겨야 한다.** `--set-custom-audiences`가 api 서비스에 걸려 있었다. `/tick`만 옮기고 이것을 남기면 Scheduler 토큰의 청중이 worker와 맞지 않아 **401**이 되는데, 재시도 뒤 조용히 사라진다. Terraform의 worker 정의가 `custom_audiences = [var.tick_audience]`를 들고 간다.

**🥇 별도 이미지 예외는 우연이 아니었다.** OKF 인입·파기 Job 둘은 임베딩 모델을 구워 넣은 다른 이미지를 쓴다. 그런데 `deploy/local/ingest-worker/Dockerfile`이 `EXECUTABLE_BUNDLE_FILES` 9개를 **전부 복사한다.** 즉 이미지는 다르지만 실행 digest는 같다. 그래서 지켜야 할 진짜 불변식은 이미지의 동일성이 아니라 **해시 입력의 동일성**이고, 센서를 그 형태로 적었다.

**🔴 시크릿 목록을 지도로 바꾸자 Phase 0 센서가 스스로 실명했다.** 부트스트랩은 환경변수 이름과 항목 ID를 **배열 두 개의 같은 첨자**로 잇는다. 한쪽에만 끼워 넣으면 그 뒤가 통째로 한 칸 밀리고, 실행 시점에는 "값이 이상하다"로만 보인다. 지도 하나로 합쳤더니 `test_ops_secrets_are_disjoint_from_product_secrets`가 목록을 못 찾았는데, **그것이 통과가 아니라 실패로 나왔다.** 판정 불가를 실패로 접어 둔 것이 값을 했다.

**뮤테이션 8건 전부 발화했다.** 이미지 분리·Scheduler 오조준·worker 공개·digest 번들 누락·Terraform 단독 Job 추가·api에 `/tick` 부활·worker의 `create_app` 유입·마이그레이션에 Scheduler 부착. 번들 누락 뮤테이션은 파라미터 2건 중 **1건만** 빨개졌다(api는 통과, okf만 실패). 즉 계측기가 통째로 빨개지지 않고 구별한다는 뜻이다.

**⏸ 등재한 공백** worker 서비스는 배포 워크플로에 아직 없다. 코드까지만 옮겼고 그 서비스를 실제로 만드는 일은 GCP 재개 시점이다. `test_the_service_names_match`가 그 공백을 **문서가 아니라 센서로** 들고 있어, 워크플로에 worker가 생기는 순간 갱신이 강제된다.

#### 전체 스위트 실행 결과 (2026-09-03)

라우트 계약이 바뀌었으므로 `HARNESS_PROTOCOL §7`이 요구하는 전체 실행을 했다.

```
1 failed, 6072 passed, 83 skipped, 9 warnings in 1659.24s (0:27:39)
```

**🔴 초록이 아니다. 실패 1건을 그대로 적는다.** `test/unit/test_demo_capture_freshness.py::test_the_demo_captures_are_not_older_than_the_shell`.

**그 1건은 Phase 3와 무관하다.** 증거는 센서 자신의 정의에서 나온다. 이 센서는 `web/app/globals.css`와 `web/components/AppShell.tsx` 두 파일의 **git 기록 시각**을 캡처 30장의 git 기록 시각과 비교한다.

| 대상 | 마지막 커밋 |
|---|---|
| 캡처 30장 | 2026-08-30 21:57:54 (`3a274d28`) |
| `web/app/globals.css` | 2026-09-03 01:49:07 (`84af0650`) |

`84af0650`은 이 세션이 시작될 때 이미 `HEAD~1`이었다. 즉 셸이 캡처보다 새것이 된 시점은 **이 작업이 시작되기 전**이다. 이 세션이 `web/` 에서 바꾼 것은 `web/lib/api/generated.ts` 하나이고 그것은 셸 소스가 아니다.

**⚠️ 게다가 그 실패는 참이 아니다.** `84af0650`이 `globals.css`에 넣은 변경은 주석 세 줄이다.

```
-   정본: … `prototypes/데모웹앱/_설계브리프` §1
+   정본: … `archive/prototypes/데모웹앱/_설계브리프` §1
```

경로 표기를 고친 chore 커밋이고 화면에 보이는 변화가 0이다. 캡처는 실제로 낡지 않았다.

🔴 **센서를 지웠다 (사용자 지시, 2026-09-03).** 처음에는 *"느슨하게 고치지 않는다"* 로 두고 캡처 재생성을 별도 과제로 등재했다. 사용자가 *"테스트도 현재 상황과 맞지 않거나 필요 없는건 삭제하는게 맞을 것 같아"* 로 범위를 정했고, 그 판단을 넣어 다시 보니 **센서의 전제 자체가 이 대상에 틀렸다.**

그 센서는 *"문서의 그림이 지금 제품이 아니면 결함"* 이라고 말한다. 그것은 **살아 있는 문서**에서 맞는 말이다. 대상은 `제거된 고객 자료` 로 **날짜가 박힌 과거 미팅의 기록**이고, 그 폴더의 그림은 *2026-08-22에 무엇을 보였는가* 를 담아야 한다. 즉 **신선하게 유지하는 것이 오히려 기록을 망가뜨린다.**

삭제한 것: `test/unit/test_demo_capture_freshness.py` (303줄, 테스트 6개). 여섯이 전부 그 한 폴더에 경로로 묶여 있어 함께 간다. 삭제 뒤 `test/unit`+`test/harness` **4,154 passed, 1 skipped**.

**함께 지우지 않은 것**

| 대상 | 판단 |
|---|---|
| `e2e/demo/capture/screens.spec.ts` | **유지.** 캡처를 *만드는* 도구다. 쉴 때 비용이 0이고 다음 미팅에 다시 쓴다 |
| `test_demo_seed_business_date.py` | **유지.** `scripts/seed/seed_franchise_demo.py` 가 살아 있고 `e2e:demo` 의 선행 조건이다 |
| `test_demo_seed_failure_is_loud.py` | **유지.** 같은 스크립트를 지킨다 |

⚠️ **잃는 것도 적는다.** 그 파일은 교훈 둘을 코드로 들고 있었다. 첫째, 신선도는 `mtime` 이 아니라 **git 기록 시각**으로 재야 한다(CI 의 fresh checkout 은 mtime 을 무작위로 찍는다). 둘째, 캡처 30장이 전부 같은 그림인 상황을 따로 재야 한다. 둘 다 `docs/audits/diagnosis_20260827_원본/06_dead_tests.md` §4.1 에 남아 있으므로, 다음 미팅에서 같은 가드가 필요해지면 거기서 다시 세운다.

🔒 **같은 기준으로 레포 전체를 훑었고 다른 후보는 없었다.** `test/**/test_*.py` 가 문자열로 가리키는 레포 경로를 AST 로 뽑아 실재 여부를 대조했는데, 걸린 10건은 전부 오탐이었다: 한국어 안내 문구, `tmp_path` 픽스처, 예시 문자열, 그리고 `docs/release/lab01/2026-approval.json`(사람 서명을 기다리는 **등재된 공백**이다).

---

### Phase 4. 구조화 로깅과 관측 (2일) · `.infra` W0~W4

**목표** 예외가 오류 그룹으로 묶이고 알림 정책 5종이 선다.

**RED**
- [x] `test/unit/observability/test_structured_logging.py`: ① 로그가 JSON이다 ② `severity` 필드가 매핑된다 ③ **헤더·바디·PII가 실리지 않는다** ④ 예외에 트레이스 상관 ID가 붙는다.
- [x] `test/unit/runtime/test_failure_signal_emission.py`: tick 실패와 DLQ 적재가 구조화 로그를 방출한다.
- [x] `test/unit/deploy/test_observability_filters_match_emitters.py`: Terraform 필터와 파이썬 방출자가 **양방향으로** 같은 이벤트를 말한다.

**GREEN**
- [x] `src/infrastructure/observability/json_formatter.py`: 표준 라이브러리만 쓴다. 신규 의존 0개(D-004).
- [x] tick 실패·성공·DLQ 적재 신호를 방출한다(`failure_signals.py`).
- [x] `modules/observability`: 로그 기반 지표 **6종**, 알림 정책 **6종**, 업타임 체크, Pub/Sub 토픽·구독(D62-06).

#### 실행 기록 (2026-09-03)

**🔴 이것은 재포맷이 아니라 로깅을 켜는 일이었다.** 착수 전 실측:

```
root level: WARNING | handlers: []
src.infrastructure.api.internal_surface  INFO enabled: False
uvicorn 이 설정하는 로거: ['uvicorn', 'uvicorn.access', 'uvicorn.error']
```

uvicorn은 root를 건드리지 않으므로 `install_request_hardening`이 정성껏 쓰는 접근 로그는 레벨 검사에서 걸러졌다. 즉 **운영에서 한 줄도 나온 적이 없다.** 예외 로그는 레벨을 통과하지만 핸들러가 없어 `logging.lastResort`로 평문 stderr에 떨어졌다. 증상이 없던 이유는 로그가 없는 것과 조용한 서비스가 같은 화면이기 때문이다.

**🔴 지표와 알림이 5·5가 아니라 6·6이다.** 계획서의 성공 기준은 *"`/tick`이 멈추면 15분 안에 Issue"*인데, **멈춘 tick은 아무 로그도 내지 않는다.** 발생을 세는 지표는 정의상 그것을 못 본다: 그 지표가 0인데 0은 임계를 넘지 않는다. 그래서 성공 회차마다 `tick_completed`를 남기고 알림을 그 지표의 **부재**(`condition_absent`, 900초)에 건다. 범위 확대가 아니라 이미 적힌 기준을 만족시키는 것이다.

**🔒 민감정보 판정을 두 벌로 만들지 않았다.** 무엇이 민감한지는 `src/domain/services/observability.py`가 이미 소유하므로(`_SENSITIVE_VALUE_PATTERNS`), 거기에 `redact_sensitive_text`를 공개 함수로 더하고 포매터가 그것을 쓴다. 방향도 맞다: 도메인이 *무엇이 민감한가*를 정하고 인프라가 로그 레코드에 적용한다.

다만 **구간만** 바꾼다. 트레이스 경로는 패턴이 걸리면 값 전체를 대체하는데, 로그 메시지에 그렇게 하면 *왜 실패했는가*가 함께 사라진다. 패턴 넷(메일·API 키·주민등록번호·전화)은 경계가 분명하므로 그 구간만 바꿔도 남는 글자가 민감하지 않다.

**⚠️ 전화 패턴이 uuid4를 0.37% 오탐한다.** `\b\d{2,3}-\d{3,4}-\d{4}\b`가 숫자만으로 된 UUID 그룹 배열에 걸리고, 확률은 (10/16)^12이다. 이 레포는 그 오탐을 이미 한 번 겪었다. 그래서 **식별자는 자유 텍스트에 싣지 않고 허용 목록에 오른 구조화 필드로 내보낸다.** 패턴 검사는 `message`에만 건다.

**🔒 필드는 허용 목록이다.** `extra=`로 무엇이 오든 `ALLOWED_FIELDS`에 없으면 버린다. 차단 목록이었다면 새 필드를 더할 때 그것이 민감한지 아무도 묻지 않는다.

**🔴 DLQ 신호는 커밋 뒤에만 낸다.** 적재가 트랜잭션 안에서 일어나므로 그 안에서 신호를 내면 롤백된 트랜잭션이 존재하지 않는 적재를 보고한다. Phase 5가 이 신호를 GitHub Issue로 승격시키므로 재현되지 않는 유령 이슈는 신호가 없는 것보다 나쁘다.

그래서 `_finish_outbox`가 최종 실패 여부를 **반환**하고 호출자가 트랜잭션 밖에서 낸다. `claim_next`는 `with` 안에 `return`이 여섯 군데라 블록 뒤에 코드를 붙일 수 없어 본문을 `_claim_next_committed`로 내리고 공개 메서드를 얇게 뒀다. `ExitStack` 등록 순서 같은 영리한 우회를 쓰지 않은 이유는 동시성 코드에서 영리함은 다음 사람이 못 읽는다는 뜻이기 때문이다. outbox·saga 실 Postgres 테스트 69건이 그대로 통과한다.

**🔴 로깅 설정이 pytest의 캡처 핸들러를 걷어낼 뻔했다.** 처음 구현은 root의 핸들러를 **전부** 지웠다. 그런데 이 함수는 진입점 모듈의 import 시점에 돌고, 그 모듈은 테스트도 import한다. 즉 다른 파일의 로그 단언이 무너지고 그 실패는 로깅과 무관해 보이는 자리에서 났을 것이다. 자기가 건 핸들러만 표지로 골라 걷어내도록 고쳤고, `test_configure_does_not_evict_someone_elses_handler`가 그것을 고정한다.

**🔴 내가 쓴 센서가 자기 주석에 걸렸다.** `test_the_uptime_check_targets_liveness_not_readiness`를 `"/readyz" not in obs_source`로 썼더니 빨개졌는데, 걸린 것은 설정이 아니라 *왜 `/readyz`를 쓰지 않는가*를 적은 **주석**이었다. 문자열이 있는지가 아니라 **설정된 경로가 무엇인지**를 물어야 한다.

**뮤테이션 10건 중 처음 9건만 발화했다.** 침묵한 하나는 `"emit_outbox_dead_letter(" in source` 한 줄짜리 단언이었다. 방출 **하나**를 지워도 다른 하나가 남아 문자열 검사가 참이었기 때문이다. 그런데 현실의 회귀는 전부 지우는 것이 아니라 **한 갈래를 리팩터하며 그 갈래의 방출을 떨어뜨리는 것**이다. 경로별 사유 집합을 AST로 고정하도록 바꾸자 10건 전부 발화했다.

**⚠️ harness 센서가 `LOG_LEVEL` 미등재를 잡았다.** `src/`가 읽는 env 키는 `.env.example`에 있어야 한다. 새 키를 등재하지 않으면 운영자가 그 설정의 존재를 모르고, 이 키는 특히 **모르는 채로 기본값에 맡기면 비용이 되는** 종류다.

#### 전체 스위트 실행 결과 (2026-09-03)

동시성 코드(`claim_next`)를 리팩터했으므로 전체를 다시 돌렸다.

```
1 failed, 6111 passed, 83 skipped, 9 warnings in 1394.46s (0:23:14)
```

Phase 3의 6,072건에서 **39건 늘었고 새 실패는 0건**이다. 실패 1건은 Phase 3과 **같은** `test_demo_capture_freshness`이며 위에 적은 대로 이 작업 이전 커밋이 원인이다.

**🔒 비양보** `main.py:351`의 "헤더·바디 로깅 금지"와 `main.py:365`의 "traceback 응답 노출 금지"를 깨지 않는다. 스택트레이스는 마스킹 경계를 통과한 뒤 로그에만 남는다.

**⚠ 함정** `LOG_LEVEL=INFO`를 고정한다. 디버그 로그를 켠 채 두면 수집량 과금이 빠르게 늘고, 무료 한도를 넘으면 예산 상한을 깬다(D-009).

**품질 게이트** `pytest test/unit/observability test/security` · 알림 정책 5종이 콘솔에서 확인 · `terraform plan` drift 0

---

### Phase 5. 결함 원장과 자동 리포팅 (2.5일) · `.infra` W5·W6·W8

**목표** 결함이 GitHub Issue로 자동 기록되고 중복이 제거된다.

**RED**
- [x] `test/unit/ops/test_defect_fingerprint.py`: ① 동일 `(service, error_group)`이 같은 fingerprint를 낸다 ② **at-least-once 전달에서 중복 Issue가 0이다** ③ 해소 후 재발하면 재오픈된다.
- [x] `test/unit/ops/test_report_redaction.py`: Issue 본문에 원문 로그와 PII가 실리지 않는다(`pii_policy: redacted_only`).

**GREEN**
- [x] ops-relay 서비스를 구현한다. Pub/Sub push 구독을 받아 정규화하고 fingerprint를 계산한다.
- [x] GitHub Issue 생성·상태 전이·재오픈을 구현한다.
- [x] Discord 미러를 붙인다. **미러는 알림 전용이고 승인 표면이 아니다.**
- [x] drift 센서를 CI 게이트로 세운다(`terraform plan -detailed-exitcode`).

**🔒 멱등성이 이 Phase의 핵심이다.** D-002가 정한 `delivery: at-least-once` 아래에서 리포터가 멱등하지 않으면 Phase 6의 자동 대응이 같은 이슈에 중복 PR을 연다.

#### 실행 기록 (2026-09-03)

**🔴 멱등성 구멍이 가장 흔한 재전송에서 열려 있었다.** `open_entry`가 자기를 만들어 낸
`event_id`를 기록하지 않았다. 그러면 **첫 재전송**, 즉 at-least-once에서 가장 자주 오는
입력이 새 발생으로 세어졌다. 더 나쁜 갈래도 있었다: 그 사이 사람이 이슈를 닫았다면 같은
재전송이 그것을 **재오픈**했다. 사람이 내린 판단을 기계가 되돌리는 것은 중복 기록보다
무겁다. 포트 시그니처에 `event_id`를 더하고 어댑터가 그것을 이슈 **본문**에 표지로 박아
해소했다. 내가 쓴 테스트가 이것을 잡았고, 그 시점에 구현은 이미 통과하고 있었다.

**🔒 상태 전이보다 발생 적재를 먼저 시도한다.** 순서가 계약이다. 전이를 먼저 하면 적재가
실패했을 때 이슈는 이미 재오픈된 채 남고, 재시도가 그 위에 다시 쌓인다.

**🔒 fingerprint의 재료를 NUL로 잇는다.** `f"{service}{error_group}"`이면 `("ab", "c")`와
`("a", "bc")`가 같은 값을 낸다. 서로 다른 서비스의 결함이 한 이슈로 합쳐지면 그 이슈는
아무에게도 배정되지 않는다. 개정 번호는 **재료에서 뺀다**(D-010). 넣으면 배포마다 같은
결함이 새 이슈가 된다.

**🔴 표류 게이트를 세우며 같은 실수를 두 번 반복했다.** 내가 쓴 센서가 자기 주석에 걸렸다.
워크플로 주석에 *"`|| true`를 쓰지 마라"*라고 적는 순간 그 문자열이 파일에 존재하므로
`"|| true" not in source`가 빨개진다. Phase 4의 `/readyz` 건과 **같은 종류**다.

⚠️ 이번에는 시끄럽게 실패해서 다행이었으나, 반대 방향이 진짜 위험하다: 주석에 적은 설명이
단언을 **만족시켜** 배선이 없는데도 초록이 되는 경우다. 그래서 센서가 원문 대신 **파싱한
YAML**을 본다. 파서는 주석을 버리므로 남는 것은 실행되는 것뿐이다.

**⚠️ 그 덤프를 줄 앵커 정규식에 쓸 수는 없다.** `safe_dump`가 여러 줄 스칼라를 다시
인코딩하면서 줄머리가 달라진다(실측: 같은 정규식이 원문에서 3건, 덤프에서 0건). 종료 코드
분기는 줄 단위로 봐야 하므로 그 단계의 셸 본문만 따로 꺼내 검사한다.

**뮤테이션 7건 중 2건이 침묵했고 둘 다 "모양은 남고 판정만 사라지는" 회귀였다.**
`code=$?`를 `code=0`으로 바꾸면 `case` 세 갈래가 그대로 남는데 표류가 영원히 0으로
판정된다. 분기가 **있는가**와 **진짜 종료 코드로** 분기하는가는 다른 문장이다. 단언을
둘 더해(대입이 plan 바로 다음 줄인가, `case`가 그 변수로 분기하는가) 5건 전부 발화했다.

🥇 반면 `::error::`를 지우는 뮤테이션이 침묵한 것은 **센서의 결함이 아니다.** 그 문자열이
없어도 갈래는 여전히 `exit 1`이므로 게이트는 그대로 실패한다. 잃는 것은 PR 화면의 붉은
주석뿐이다. 내 뮤테이션 설계가 틀렸던 것이고, 그것을 막겠다고 단언을 더하면 판정이 아니라
표시를 고정하게 된다.

**🔴 `.env.example` 파리티 센서를 내가 우회하고 있었다.** ops 설정 셋을
`source = os.environ if env is None else env`로 감싸고 `source.get("OPS_…")`로 읽었다.
동작은 같지만 그 센서는 `os.environ.get`·`os.getenv` 형태만 AST로 잡으므로 **세 키를 하나도
보지 못했다.** 자기 docstring에 *"미래 리팩터 우회 차단"*이라고 적어 둔 바로 그 우회를 내가
만든 셈이다. 결과는 조용하다: 운영자 설정 키가 문서에 없어도 아무것도 실패하지 않는다.

읽기를 `build_record_defect_from_env`로 분리해 문자 그대로 쓰고, 조립기는 순수 인자를 받게
했다. 뮤테이션으로 확인했다. 세 키를 `.env.example`에서 지우자 센서가 **셋 다 이름을 대며**
실패했고, 고치기 전에는 하나도 대지 못했다.

**⚠️ 그 센서가 곧바로 두 번째를 잡았다.** 빈 값 + 꼬리주석(`KEY=  # 설명`)은 파서마다
다르게 읽힌다. 주석을 키 위로 올려 해소했다.

**🔒 격리는 이미지가 아니라 신원이 만든다.** 계획서 D62-03은 *"ops는 별도 이미지"*라고
적었으나 구현해 보니 ops 코드가 제품 트리 안(`src/infrastructure/api/ops_relay_main.py`)
이므로 같은 트리다. 그 상태의 "별도 이미지"는 같은 내용을 다른 태그로 한 번 더 빌드하는
것일 뿐 경계를 만들지 않는다. 실제 경계는 ops SA가 제품 시크릿을 못 읽고 제품 SA가 ops
시크릿을 못 읽는 것이며, 그것은 `test_service_account_separation.py`가 양방향으로 지킨다.

**Terraform 검증은 실제로 돌렸다(GCP 불요).** 모듈 8종 개별 `init -backend=false` +
`validate` 전부 exit 0, prod 환경 `Success! The configuration is valid.`,
`fmt -check -recursive` exit 0. 🔴 **`terraform plan`은 돌리지 않았다.** GCP 연결을
요구하고 D62-12로 보류 중이다. 즉 이 Phase가 세운 것은 표류 게이트의 **모양**이지 표류
0이라는 판정이 아니다.

**⚠️ 건너뛴 drift 잡은 GitHub에서 초록이다.** 그 초록은 *"표류가 없다"*가 아니라
*"아무도 보지 않았다"*이며, 둘이 같은 체크 표시로 보이면 진술이 뒤바뀐다. `report` 잡이
요약에 **미실행**이라고 이름 붙이고, `test_infra_drift_gate.py`가 게이트 조건이 바뀌는
순간 실패해 GCP 재개 시 갱신을 강제한다.

**⚠️ 시연 신선도 센서를 지웠다(사용자 지시).** `test_demo_capture_freshness.py`는
*"문서의 그림이 지금 제품과 다르면 결함"*이라고 말한다. 그것은 **살아 있는 문서**에서 맞는
말이지만 대상은 `제거된 고객 자료`로 **날짜가 박힌 과거 미팅의 기록**이다.
과거 회의에서 보여 준 화면을 오늘 제품으로 갱신하면 기록이 망가진다. Phase 3·4에서 유일한
실패였던 그 1건은 이렇게 닫혔고, 남긴 것은 `screens.spec.ts`·`test_demo_seed_business_date.py`
·`test_demo_seed_failure_is_loud.py` 셋이다.

**품질 게이트 실측** `pytest test/unit/ops test/harness/test_env_key_parity.py` 83 passed ·
`pytest test/unit/deploy/test_infra_drift_gate.py` 11 passed · `ruff check src test` 통과 ·
`ruff format --check` 통과 · `mypy src` 527 files 무결. 🔴 **계획서의 나머지 두 게이트
(의도적 500 주입 후 15분 내 Issue 생성 · 같은 오류 10회 시 Issue 1개)는 살아 있는 GCP와
GitHub 토큰을 요구하므로 실행하지 못했다.** 단위 검증이 그것을 대신하지 않는다.
대역만으로는 "돈다"를 말할 수 없다.

**품질 게이트** `pytest test/unit/ops test/security` · 의도적 500 주입 후 15분 내 Issue 생성 확인 · 같은 오류 10회 발생 시 Issue 1개 확인

---

### Phase 6. 자동 대응 (3일) · `.infra` W9·W10 (T2)

**목표** 열린 Issue에 진단과 수정 PR이 자동으로 제안된다.

**선행 조건 없음** 종전에 OPEN-04(국외 이전 판단)를 선행 조건으로 뒀으나 사용자 결정으로 닫았다(D62-11). Phase 5의 `redacted_only` 마스킹은 그대로 유지한다.

**RED**
- [x] `test/unit/ops/test_remediation_authority.py`: ① 머지·배포 권한이 없다 ② main 직접 push가 거부된다 ③ **이슈당 재시도가 2회를 넘지 않는다** ④ 라벨 게이팅이 동작한다.
- [x] `test/unit/deploy/test_conditional_deploy_classifier.py`: 마이그레이션을 포함한 변경은 자동 배포로 분류되지 않는다(D-006). (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)

**GREEN**
- [x] 자동 대응 실행체를 구현한다(propose-only, D62-07).
- [x] 조건부 자동배포 판정기를 구현한다. (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)

**⚠ 함정** 무한 PR 루프를 막는 재시도 상한과 라벨 게이팅을 처음부터 넣는다. 나중에 붙이면 이미 스팸을 맞은 뒤다.

#### 실행 기록 (2026-09-03)

**🔴 이 Phase의 산출물은 지능이 아니라 경계다.** 자동 대응에서 실제로 어려운 부분은
"어떻게 고칠까"가 아니라 "무엇을 못 하게 할까"이므로, 구현의 무게를 가드에 실었다.

| 가드 | 무엇이 강제하는가 |
|---|---|
| propose-only | 토큰 권한. `deployments`·`id-token`·`packages`·`actions: write`가 **없다** |
| main 직접 push 금지 | push 대상이 언제나 `${BRANCH}` 다 |
| 쓰기 허용 목록 | `src/`·`test/` 밖은 모델이 무엇을 말하든 적히지 않는다 |
| 시도 상한 2회 | 순수 함수 `decide`. 실패한 시도도 센다 |
| 라벨 게이팅 | `ops-auto` 있고 `false-positive` 없을 때만 |
| 시크릿 격리 | 제품 시크릿 참조 0건 |

**🔒 propose-only를 분기문으로 만들지 않았다.** 분기문이면 그것을 지우는 순간 권한이
열린다. 워크플로의 `permissions` 블록이 계약이고, `test_remediation_authority.py`가 그것을
읽는다.

**🔴 금지 목록을 파생시켰는데 파생 대상이 틀렸다.** 제품 시크릿을 손으로 나열하지 않으려고
배포 워크플로 둘에서 파생시켰더니 목록이 **하나**가 됐다(`DISCORD_WEBHOOK_URL`). 그 목록으로는
자동 대응이 `SUPABASE_SERVICE_ROLE_KEY`를 참조해도 통과한다. 파생이라고 옳은 것이 아니라
**무엇에서 파생시키는가**가 정확해야 한다. 자동 대응 자신을 뺀 워크플로 전체로 넓혀 9종이
됐고, 파생이 좁아지면 실패하도록 양성 대조(`>= 5`)를 함께 뒀다.

**🔴 경로 정규화를 공용 모듈로 모았다.** 같은 조각 비교를 쓰는 곳이 둘인데(자동 배포 판정,
쓰기 허용) **둘 다 보안 판정**이다. 두 벌로 두면 한쪽만 고쳐졌을 때 판정이 갈리고, 그 갈림은
조용하다: 각자의 테스트는 각자 통과한다. 뮤테이션이 이것을 확인해 줬다. `repo_paths.py`의
트래버설 가드를 죽이자 **두 파일이 함께** 빨개졌다.

**⚠️ `.infra` §12.6의 스크립트 경로가 낡아 있었다.** 표는 `scripts/migrate*.py`라고 적었는데
그 뒤 스크립트 32개가 용도별 7폴더로 재배치돼(`258cd250`) 실제 경로는
`scripts/db/migrate_storeos.py`다. 전체 경로로 비교했다면 배포 잡 스크립트 넷이 전부 규칙에서
빠졌을 것이다. 파일명으로 비교하므로 다음 재배치도 견딘다.

**🔒 모델 공급자를 고르지 않았다.** D62-07과 `.infra` D-007은 propose-only만 정했고 어느
모델을 쓸지는 **정하지 않았다.** 그래서 종단점·모델명·키를 전부 env로 받고 하나라도 없으면
죽는다. 기본값을 박으면 그것이 아무도 내린 적 없는 결정이 되고, 다음 사람은 그것을 결정으로
읽는다. 워크플로도 셋이 함께 있을 때만 진행한다(`OPS_REMEDIATION_API_KEY` 시크릿 +
`OPS_REMEDIATION_API_BASE`·`OPS_REMEDIATION_MODEL` 변수).

**🔴 이슈 본문은 신뢰할 수 없는 입력이다.** 결함 이슈는 오류 메시지에서 만들어지고, 오류
메시지에는 사용자가 넣은 문자열이 섞일 수 있다. 즉 이슈를 통해 모델에게 지시를 흘려 넣을 수
있다. 방어를 프롬프트에 걸지 않았다. 프롬프트로 "지시를 따르지 마라"라고 적는 것은 같은
채널에서 싸우는 것이다. 실효 방어 셋은 전부 프롬프트 **밖**에 있다: 쓰기 허용 목록, 토큰
권한, 사람 리뷰.

**⚠️ 라벨 이벤트는 방금 붙은 라벨 하나만 말한다.** 이미 `false-positive`가 붙은 이슈에
누군가 `ops-auto`를 붙이면 이벤트는 `ops-auto`라고 말한다. 그 한 값만 보면 사람이 적어 둔
오탐 표시를 무시하고 기동한다. 그래서 게이트가 이슈의 라벨 **전체**를 다시 읽는다.

**⚠️ 진행 중 실행을 취소하지 않고 줄 세운다.** 취소하면 시도를 기록하는 `always()` 단계가
돌지 않을 수 있고, 세지 못한 시도는 상한을 무력화한다.

**뮤테이션 12건 중 12건이 발화했다.** 처음 9건 중 1건은 내 뮤테이션이 엉뚱한 파일을 겨눈
것이었고(트래버설 가드는 공용 모듈로 옮겨 갔다) 옳은 파일에서 다시 돌리자 발화했다.
특히 `MAX_ATTEMPTS`를 5로, `>=`를 `>`로, `permissions`에 `id-token`을 더하는 셋이 전부
빨개졌다.

**🔴 내가 쓴 센서가 자기 주석에 걸린 것이 이 세션에서 세 번째다.** 이번엔 워크플로 주석의
`secrets.X`(그것을 쓰지 말라는 설명)를 시크릿 검사가 잡았다. Phase 4의 `/readyz`,
Phase 5의 `|| true`와 같은 종류다. 셋 다 원문 대신 **파싱한 YAML**을 보도록 고쳤다.
파서는 주석을 버리므로 남는 것은 실행되는 것뿐이다.
⚠️ 다만 그 덤프를 줄 앵커 정규식에 쓸 수는 없다(`safe_dump`가 여러 줄 스칼라를 다시
인코딩한다). 줄 단위 검사는 해당 단계의 셸 본문만 따로 꺼내 본다.

**품질 게이트 실측** `pytest test/unit/ops test/unit/deploy` 419 passed ·
`pytest test/harness test/unit/ops test/unit/deploy` 907 passed ·
`ruff check src test scripts` 통과 · `ruff format --check` 통과 · `mypy src` 530 files 무결 ·
게이트 스크립트 4갈래 실행 확인(`attempt`·`attempts_exhausted`·`marked_false_positive`·
`not_enabled`) · 실행체가 설정 없이 셋을 이름 대며 fail-closed.
🔴 **계획서의 나머지 게이트("실제 Issue 1건에 대해 PR이 생성되고 CI가 그것을 검증")는
살아 있는 GitHub 토큰과 모델 자격증명을 요구하므로 실행하지 못했다.** 단위 검증이 그것을
대신하지 않는다.

#### 전체 스위트 실행 결과 (2026-09-03 · Phase 5+6 묶음 종료)

```
1 failed, 6280 passed, 83 skipped, 9 warnings in 1659.47s (0:27:39)
```

Phase 4의 6,111건에서 **169건 늘었다.**

**🔴 그 1건은 이 작업의 결함이 아니라 다른 pytest 세션의 오염이다.** 실패한 것은
`test_every_table_is_either_isolated_or_explicitly_exempt` 이고, 격리 목록에 없다고 지목된
표는 LangGraph 체크포인터의 넷(`checkpoints`·`checkpoint_blobs`·`checkpoint_writes`·
`checkpoint_migrations`)이다. Phase 5·6은 마이그레이션도 표도 만들지 않았다.

**⚠️ 그 앞에 실행 하나가 통째로 막혔다.** 첫 시도는 **1054 errors** 였는데 전부 같은 한
문장이었다: *"이 공유 테스트 DB 를 pid N 이 이미 잡고 있다. pytest 세션 둘이 겹쳤다."*
`FAILED` 는 0건이었다. 즉 돌 수 있었던 것은 전부 통과했고, 돌지 못한 것은 DB 를 잡지
못한 것이다. 자물쇠가 제 일을 했다.

**🔴 그런데 그 자물쇠에 구멍이 있다.** 자물쇠는 `pg_migrated` **안에서만** 잡히는데,
`test/security/test_checkpoint_tenant_isolation.py` 는 그 픽스처를 쓰지 않고 관리자 DSN 에
직접 붙어 `run_setup=True` 로 DDL 을 돌린다. 따라서 다른 세션이 그 테스트를 돌리면
**자물쇠를 잡지 않은 채** 내 세션의 DB 에 표 넷을 만든다. 증상은 무관한 곳(격리 센서)에서
무관한 모양으로 나타나므로 코드 결함과 구별되지 않는다. 이 공백은 Phase 5·6의 범위 밖이라
별도 작업으로 넘겼다.

**판정 근거** ① 격리 센서를 단독 실행하면 통과한다(2 passed). `pg_migrated` 가
`DROP SCHEMA public CASCADE` 로 스키마를 새로 만들기 때문이다. ② `run_setup=True` 호출자는
전부 격리 센서보다 **뒤에** 정렬되므로 한 세션 안에서는 그 순서가 나올 수 없다.
③ 진단 시점에 표 넷이 실재했고, 단독 실행 뒤에는 사라졌다.

**품질 게이트** `pytest test/unit/ops test/unit/deploy test/harness` · 실제 Issue 1건에 대해 PR이 생성되고 CI가 그것을 검증

---

### Phase 7. 첫 배포 (2일) · **사람 결정 3건에 종속**

**🔒 이것은 컷오버가 아니라 첫 배포다.** 종전에 이 Phase를 "컷오버"라고 불렀는데, 컷오버는 구 환경에서 신 환경으로 트래픽을 옮기는 순간을 뜻하고 다운타임은 그 사이 서비스가 멈춰도 되는지를 묻는 말이다. **그런데 옮겨올 구 환경이 없다**(G-15). 따라서 다운타임 질문 자체가 성립하지 않는다. 옮길 것은 트래픽이 아니라 Supabase에 있는 데이터뿐이고, 그 이전은 서비스가 아직 아무에게도 열려 있지 않은 상태에서 한다.

**🔴 이 Phase는 다음 셋이 전부 해소돼야 착수한다.**

| 차단 | 성격 | 소유 |
|---|---|---|
| PG 벤더 선정(B1) | 상거래 계약 결정 | 사용자 |
| `lab01_calc_accuracy` 서명 | 독립 노무 전문가 Ed25519 | 외부 |
| `lab01_eligibility_exposure` 서명 | 독립 노무 전문가 Ed25519 | 외부 |

**RED → GREEN**
- [ ] `VENDOR_TRANSPORTS`에 실 벤더 전송을 등록한다.
- [ ] `_prod_env()`에 `PAYMENT_GATEWAY_VENDOR`·`PAYMENT_GATEWAY_API_KEY`를 추가한다.
- [ ] `test_prod_assembly_succeeds_with_reviewed_artifacts`의 `awaiting_impl` 마커를 제거한다.
- [x] `test_payment_adapter_is_the_first_code_gap`이 빨개진다. **지우지 말고 T1 쪽으로 옮겨 적는다.** — ✅ 2026-09-04 (벤더 토스): `test_removing_the_payment_vendor_still_fails_closed` 로 옮겨 적었고 T1 이 초록이 됐다
- [x] **이전 도구를 만든다**(`scripts/db/migrate_supabase_to_cloudsql.py` + `src/infrastructure/persistence/data_migration.py`). 로컬 실 DB 두 개로 관통 검증했다.
- [ ] 그 도구로 **실제 이전을 실행한다**. 🔴 이것은 Cloud SQL 이 서야 가능하다(D62-12 보류).
- [ ] api 서비스를 배포하고 트래픽을 연다.

**⚠ 인증은 이 Phase에 없다.** Supabase Auth는 그대로 둔다(D62-09). Identity Platform 이관은 별도 계획이 소유한다.

🔴 **2026-09-03 정정.** *"별도 계획"* 이 생겼다. `PLAN_63` 이 인증·스토리지 이관을
소유하고, 사용자 결정에 따라 **배포보다 먼저** 끝낸다. 즉 이 Phase 시점에 Supabase Auth 가
남아 있다는 전제는 더 이상 성립하지 않는다.

#### 실행 기록 (2026-09-03) · 도구 부분만

**🔴 이 Phase 에서 지금 할 수 있는 것은 데이터 이전 도구뿐이었다.** 나머지 다섯 줄은 결제 벤더 결정과 GCP 접촉에 막혀 있고, 그 둘은 코딩 에이전트가 대신할 수 없다. 벤더를 임의로 골라 `VENDOR_TRANSPORTS` 에 등록하면 아무도 내린 적 없는 상거래 결정이 코드가 된다.

**🔴 실측으로 드러난 함정: 표 173개가 전부 `FORCE ROW LEVEL SECURITY` 다.** FORCE 는 표 소유자에게도 정책을 적용한다는 뜻이므로, RLS 를 우회하지 못하는 역할로 읽으면 정책이 행을 걸러 낸다. 그때 읽기는 **오류가 아니라 빈 결과**로 끝나고, 옮기는 쪽은 성공을 보고하며, 손실은 서비스를 열고 나서야 드러난다.

⚠️ 이것이 이 이전에서 가장 위험한 경로이므로 도구의 첫 단언을 여기에 걸었다. 권한을 확인하기 전에는 한 행도 읽지 않는다.

**🔒 `pg_dump` 를 부르지 않고 표 단위 COPY 로 옮긴다.** 계획서는 `pg_dump`/`pg_restore` 라고 적었으나, 이 이전에서 확인해야 하는 것은 *"명령이 0으로 끝났는가"* 가 아니라 **표마다 몇 행이 건너갔는가**다. 외부 명령을 감싸면 그 수를 표 단위로 되읽어야 하는데, 그럴 바에는 옮기는 경로 자체를 표 단위로 두는 편이 검증이 짧다. 그리고 그렇게 하니 **로컬 두 DB 로 끝까지 실행해 볼 수 있었다**.

대신 `pg_dump` 가 공짜로 해 주던 셋을 직접 다뤘다. 외래키 358개는 `session_replication_role = replica` 로 넘기고, 시퀀스 2개는 `setval` 로 옮기며(빠뜨리면 다음 삽입이 PK 충돌로 죽는데 그 죽음은 이전 직후가 아니라 첫 쓰기에서 일어난다), 열 순서는 BINARY COPY 전제라 이름과 **순서**까지 대조한다.

**검증은 대역이 아니라 실물로 했다.** 실 스키마(표 173개)를 임시 DB 에 적용하는 데 1.5초라 축소판을 만들 이유가 없었다. 통합테스트 8건이 두 DB 사이를 관통하고, 뮤테이션 6건이 전부 발화한다. 특히 **전송 자체를 하지 않는** 뮤테이션(M6)이 잡히는 것이 양성 대조다.

CLI 도 네 갈래를 실제로 돌렸다.

| 실행 | 결과 |
|---|---|
| 권한 없는 역할(`app`) | 거부, exit 2. RLS 사유를 문장으로 낸다 |
| `--dry-run` | 표 173개·행 24개 보고, 아무것도 쓰지 않음, exit 0 |
| 실제 이전 | 행 24개·시퀀스 2개 이동, 표마다 대조 후 exit 0 |
| 두 번째 실행 | 거부, exit 2. 부분 이전 상태를 만들지 않는다 |

되읽어 확인한 것: 대상의 고아 행 0건(트리거를 껐는데도 참조 무결성이 유지됐다), 한글 보존, 시퀀스 값 이동.

**⚠️ 도구가 있다는 것과 이전이 끝났다는 것은 다른 문장이다.** 실제 이전은 Cloud SQL 이 서야 하고, 그전까지 이 줄은 열려 있다.

**품질 게이트** `pytest` 전량 · `pytest -m readiness` blocking 공백 0 · 관통 스모크 3단(AGENTS.md §C) 통과 · CI를 재개했다면 `release-readiness` 잡 초록

---

### Phase 8. 레거시 정리 (1.5일) · **Phase 7 완료에 종속**

**목표** 신 경로가 실제로 대체한 구 경로를 제거한다. 병존 상태를 오래 두면 어느 쪽이 정본인지 코드가 말하지 못하게 되고, 다음 사람은 둘 다 고쳐야 하는지 한쪽만 고쳐야 하는지 알 수 없다.

**🔴 이 Phase 의 위험은 "지우는 것" 이 아니라 "잘못 지우는 것" 이다.** 삭제는 되돌리기 어렵고, 잘못 지운 것은 배포된 뒤에야 드러난다. 따라서 이 Phase 는 대상 목록보다 **방법**이 본체다.

#### 방법 (이 레포의 실패 기록에서 나온 규칙)

1. **`grep` 으로 "호출자 0건" 을 확인하고 지우지 않는다.** 이 레포에서만 그 판단이 7번 틀렸다. 특히 URL 이나 경로를 변수와 조각으로 조립하면 전체 문자열이 소스에 없으므로 grep 도 AST 센서도 호출자를 보지 못한다.
2. **삭제 전에 묘비 센서를 세운다.** *"이것은 더 이상 쓰이지 않는다"* 를 문서가 아니라 테스트로 적는다. 누군가 다시 쓰면 그 테스트가 빨개진다. 문서에 적으면 아무것도 강제하지 않는다.
3. **"한 번도 발화하지 않았다" 를 사망 진단서로 쓰지 않는다.** 입력을 만드는 쪽이 없어서 안 도는 것과 죽은 것은 같은 로그를 낸다. 관측 지표가 0이면 그 지표를 채우는 production 코드가 있는지부터 확인한다.
4. **하나씩 지우고 사이마다 전체 스위트를 돌린다.** 여러 개를 한 번에 지우면 어느 삭제가 무엇을 깼는지 이분하지 못한다.

#### 삭제 대상 (실측 근거와 함께)

| 대상 | 대체재 | 🔴 주의 |
|---|---|---|
| `deploy/gcp/bootstrap-production.sh` 의 자원 생성 부분(591줄) | Terraform 모듈 8종 | **통째로 지우면 안 된다.** 함수 20개 중 `set_github_variables` 는 Terraform 이 하지 않는다. `versions.tf` 에 선언된 provider 가 `google` **하나뿐**이라 GitHub API 를 부를 수단이 없다(실측 2026-09-03). 그 함수만 별도 스크립트로 남긴다 |
| `deploy/gcp/production.env.example` | `terraform.tfvars` + Secret Manager | 문서 11개가 부트스트랩을 참조 중이다. 참조를 먼저 옮긴다 |
| `.env.bak.20260815` 과 `test_no_secret_files_tracked.py` 의 예외 등재 | Secret Manager | ⚠️ 추적 해제는 해결이 아니다. 이력에 남으므로 **폐기와 재발급**이 실제 작업이고 그것은 Phase 2 가 소유한다. 여기서는 회전이 끝난 것을 확인하고 예외만 내린다 |
| Supabase **데이터베이스 접근** 경로 | Cloud SQL | 🔴 **2026-09-03 갱신: 인증도 나간다**(`PLAN_63`). 둘을 가르지 않고 지우면 로그인이 죽는다. `supabase_directory.py` 는 인증 쪽이므로 대상이 아니다 |
| 마이그레이션 기간의 이중 배선 | 단일 경로 | Phase 7 이 만들면 여기서 지운다. 만들지 않았다면 이 줄은 공란이고, **공란인 것을 확인하는 것도 작업이다** |

#### 🔒 지우지 않는 것 (명시적으로 남긴다)

⚠️ 정리 작업에서 손해가 나는 자리는 대개 "정리해도 될 것처럼 생긴 것" 이다. 다음은 대상이 **아니다**.

- **`archive/mobile/`** 는 동결이지 삭제가 아니다. 테스트 61개가 회귀 센서로 계속 돈다. 더 만들지 않을 뿐이다.
- **`archive/reference/`** 는 playbook 과 handbook 의 참조 계층이다. 죽은 코드가 아니라 문서다.
- **`test_payment_adapter_is_the_first_code_gap`** 은 Phase 7 이 *"지우지 말고 T1 쪽으로 옮겨 적으라"* 고 이미 정했다.
- **`docs/release/lab01/`·`docs/runbooks/`** 는 이름이 `docs/` 일 뿐 실행 번들의 입력이자 readiness 게이트다.

**RED**
- [ ] `test/harness/test_legacy_inventory.py`: 위 표의 각 항목에 대해 ① 대상이 아직 존재하는가 ② **대체재가 실재하는가** 를 함께 본다. 🔒 둘째 단언이 요점이다. 대체재가 없는데 대상만 사라지면 빨개진다. 정리는 옮기는 일이지 없애는 일이 아니다.
- [ ] `test/harness/test_legacy_inventory.py`: "지우지 않는 것" 목록이 실재하는지 본다. 누군가 `archive/mobile/` 을 정리하면 그 자리에서 발화한다.

**GREEN**
- [ ] 부트스트랩에서 `set_github_variables` 를 분리해 `scripts/ops/set_github_variables.sh` 로 옮긴다.
- [ ] 부트스트랩의 나머지를 제거하고 참조 문서 11개를 Terraform 쪽으로 고친다.
- [ ] Supabase DB 접근 경로를 제거한다. 인증 경로는 손대지 않는다.
- [ ] `.env.bak.20260815` 회전 완료를 확인하고 추적과 테스트 예외를 함께 내린다.
- [ ] 대상마다 삭제 직후 전체 스위트를 돌린다.

**⚠ 함정** 삭제한 것을 계획서에만 적고 센서를 남기지 않으면, 다음 사람이 같은 파일을 다시 만든다. 그때 그것이 부활인지 신규인지 구별할 방법이 없다.

**품질 게이트** `pytest` 전량 · 삭제 대상마다 개별 전체 실행 1회 · `terraform validate` 통과 · 관통 스모크 3단 통과 · 🔴 부트스트랩 삭제 후 **신규 GCP 프로젝트를 Terraform 만으로 처음부터 세울 수 있는지** 확인(그것을 못 하면 지운 것이 아니라 잃은 것이다)

---

## 6. 위험 평가

| 위험 | 확률 | 영향 | 완화 |
|---|---|---|---|
| 이미지 분리로 실행 digest가 갈라진다 | 중 | 높음 | Phase 3의 `test_executable_bundle_is_image_shared.py`가 코드로 강제한다 |
| `/tick` 이관 중 인증이 느슨해진다 | 중 | 높음 | 이관 전후 인증 메커니즘 동일성을 테스트가 단언한다 |
| Terraform state에 시크릿이 남는다 | 중 | 높음 | 값을 선언하지 않고 컨테이너만 선언한다. `test_terraform_layout.py`가 패턴을 금지한다 |
| 자동 대응이 중복 PR을 연다 | 중 | 중 | Phase 5의 멱등성이 선행 조건이다. 재시도 상한 2회 |
| Issue 본문에 PII가 실린다 | 중 | 높음 | `redacted_only` + `test_report_redaction.py`. 단 OPEN-04 법적 판단이 별도로 필요하다 |
| **CI 중단 중에 게이트가 조용히 빨개진다** | 높음 | 높음 | D62-10. 이 레포가 2026-08-28 이후 이미 겪은 상태다. Phase별 로컬 실행을 완료 조건에 명시하고, 돌리지 않은 숫자를 기록하지 않는다 |
| 지식 플레인 DB가 관리형이 아니라 운영 부담이 남는다 | 높음 | 중 | AGE 때문에 불가피하다(G-18). 백업·패치 절차를 Phase 2에서 함께 만든다 |
| 인증이 Supabase에 남아 의존이 유지된다 | 높음 | 낮음 | 의도한 분리다(D62-09). 배포를 막지 않으며 별도 계획이 소유한다 |
| 데이터 이전 중 손실 | 낮음 | 매우 높음 | Phase 7에서 읽기 전용 이중 기록 기간을 두고 대조한다 |

---

## 7. 롤백 전략

| Phase | 실패 시 |
|---|---|
| 0 | 문서 커밋을 되돌린다 |
| 1 | `terraform destroy` 후 프로젝트를 삭제한다. 기존 환경 무영향 |
| 2 | 아이덴티티·네트워크를 destroy한다. **키 회전은 되돌리지 않는다**(되돌릴 이유가 없다) |
| 3 | `/tick` 라우트를 api로 원복하고 Scheduler 대상을 되돌린다 |
| 4 | 포매터를 이전 것으로 교체한다. 관측 리소스를 destroy한다 |
| 5 | ops 서비스를 destroy하고 Pub/Sub 구독을 해제한다 |
| 6 | 자동 대응 워크플로의 권한을 회수한다 |
| 7 | **forward-only 경계가 있다.** 트래픽을 연 뒤에는 되돌릴 구 환경이 없으므로, 되돌림이 아니라 앞으로 고치는 것이 유일한 경로다 |

**🔴 Phase 7만 되돌림이 비싸다.** 그전까지는 아무에게도 열려 있지 않으므로 `terraform destroy` 한 번으로 원점으로 돌아간다. 트래픽을 여는 순간 그 성질이 바뀐다.

---

## 8. 진척 추적

> 🔴 **열이 둘인 이유는 D62-12다.** GCP 접촉이 보류돼 있으므로 "코드"가 100%여도 자원은 하나도 만들어지지 않았다. 두 열을 하나로 합치면 진척이 한 칸 미끄러진다.

| Phase | 이름 | 공수(개발일) | 코드 | 적용(GCP) |
|---|---|---|---|---|
| 0 | 결정 등재와 문서 정정 | 0.5 | ✅ **100%** (2026-09-03) | 해당 없음 |
| 1 | Terraform 골격과 프로젝트 | 2 | ✅ **100%** (2026-09-03) | ⏸ 보류 |
| 2 | 아이덴티티·네트워크·데이터 평면 | 2.5 | ✅ **100%** (2026-09-03) | ⏸ 보류 |
| 3 | 서비스 분리 api / worker | 2.5 | ✅ **100%** (2026-09-03) | ⏸ 보류 |
| 4 | 구조화 로깅과 관측 | 2 | ✅ **100%** (2026-09-03) | ⏸ 보류 |
| 5 | 결함 원장과 자동 리포팅 | 2.5 | ✅ **100%** (2026-09-03) | ⏸ 보류 |
| 6 | 자동 대응 | 3 | ✅ **100%** (2026-09-03) | ⏸ 보류 |
| 7 | 첫 배포 (게이트) | 2 | 🔶 **이전 도구만** (2026-09-03) | ⏸ 보류 |
| 8 | 레거시 정리 | 1.5 | 🔶 **경계 센서만** (2026-09-03) | ⏸ 보류 |
| | **합계** | **18.5** | **81%** | **0%** |

**⏸ 보류의 뜻** 기술적 차단이 아니라 사용자 결정이다(D62-12). 해제되면 순서는 Phase 1의 프로젝트 생성부터다.

**🔶 부분 완료의 뜻** Phase 7·8 은 각각 사람 결정과 앞 Phase 에 막혀 있으나, 그 안에서 막히지 않은 조각은 끝냈다. Phase 7 은 데이터 이전 도구를(로컬 실 DB 두 개로 관통 검증), Phase 8 은 삭제 경계 센서를 세웠다. 🔴 **합계 백분율에는 세지 않았다.** 조각을 세면 Phase 가 끝난 것처럼 읽힌다.

공수는 이 레포에 익숙한 1인 기준 추정치다. Phase 7은 사람 결정 3건이 해소된 뒤의 실작업 시간만 센다. Phase 8은 Phase 7 완료에 종속되므로 그전에는 착수 자체가 성립하지 않는다.

---

## 9. 열린 질문

**2026-09-03 2차 문답으로 5건이 닫혔다.** 그 뒤 Phase 8 을 준비하며 **1건이 새로 열렸다**(Q62-06 스토리지). 남은 차단은 §5 Phase 7의 사람 결정 3건이고, Q62-06 은 Phase 8 착수 전까지 답하면 된다.

| ID | 질문 | 결과 |
|---|---|---|
| Q62-01 | 신규 프로젝트 ID와 결제 계정 | **닫힘.** `retired-project` + `retired-billing-account`. 프로젝트가 없다는 사실을 실측으로 확인했고 명령 두 줄로 끝난다(Phase 1) |
| Q62-02 | 데이터베이스 | **닫힘.** 주 DB는 Cloud SQL, 지식 플레인 DB는 GCE 자체 호스팅, 인증은 유지(D62-09) |
| Q62-03 | 국외 이전 판단 | **닫힘.** 고려하지 않는다(D62-11). 마스킹은 유지한다 |
| Q62-04 | GitHub 필수 체크 | **닫힘.** 배포 이후로 미룬다. CI는 credit 때문에 일시 중단하고 로컬이 1차 센서가 된다(D62-10) |
| Q62-05 | 컷오버 다운타임 | **질문이 소멸했다.** 구 환경이 없으므로 컷오버가 아니라 첫 배포다(Phase 7) |
| Q62-06 | **Supabase Storage 를 옮기는가** | ✅ **닫힘(2026-09-03). `PLAN_63` D63-04 가 GCS 로 옮기기로 정했다.** 열렸던 사정은 다음과 같다. 🔴 **열림(2026-09-03 발견).** D62-09 는 데이터베이스(Cloud SQL)와 인증(Supabase 유지)만 정했고 **스토리지는 언급하지 않았다.** 그런데 `SupabaseStorageAdapter` 는 실제로 배선돼 있다(`composition.py` 가 1순위로 고르고 로컬 파일을 대비책으로 둔다). 즉 Phase 7 이 끝나도 제품은 Supabase 에 남는다. GCS 로 옮길지, 남길지, 별도 계획으로 뺄지가 미정이다. `test_legacy_inventory.py` 가 이 항목을 `undecided` 로 등재해 시야에서 사라지지 않게 한다 |

---

## 10. 노트

- 2026-09-03 작성. 사용자 결정 4건을 반영했다.
- `.infra/spec.md`의 T1·T2 작업 항목(W0~W10)은 이 계획의 Phase 4~6에 흡수했다. 그 문서는 설계 근거로 남고 작업 지시는 이 문서가 소유한다.
- 실측으로 확인한 두 제약(api 부팅 차단, 실행 digest 공유 요구)이 Phase 3과 Phase 5~7의 순서를 정했다. 그 둘을 모르고 착수하면 이미지를 쪼갠 뒤 run 생성이 막히거나, 벤더 없이 api를 세우려다 막힌다.

### Phase 0 실행 기록 (2026-09-03)

**산출물** `test/unit/deploy/test_infra_spec_freshness.py`(단언 8개) · `.infra/ledger.yaml`의 `verified_facts` 블록 · `.infra/spec.md` D-005-R1 · `.infra/context.md` §2-3·§5 C1 정정 · `.infra/log.md` 재개 이력 · `HANDOFF_20260819` §1.2 해소 표시 · `PLAN_00_index.md` 등재.

**게이트** `pytest test/unit/deploy test/harness` 709 passed exit 0 · `ruff check` 통과 · `ruff format --check` 통과. 🔒 전체 스위트는 돌리지 않았다(`HARNESS_PROTOCOL §7`). 묶음 종료 시 한 번 돈다.

**RED이 실제로 빨갰다** 센서를 먼저 쓰고 돌렸을 때 3 failed · 5 errors였다. errors는 `verified_facts` 블록이 없어 fixture가 죽은 것이고, failures는 낡은 주장 2건과 임계값 출처 불일치였다.

**🥇 센서가 즉시 한 번 발화해서 내 실수를 잡았다.** `.infra/context.md`의 낡은 문장을 지우지 않고 `~~취소선~~`으로 감쌌더니 문자열이 파일에 그대로 남아 계속 빨갰다. **가리는 것과 지우는 것을 코드가 구별했다.** 사람 눈으로 문서를 훑었다면 취소선이 그어진 것을 보고 해소됐다고 읽었을 것이다.

**낡음의 실제 크기를 정정한다** 착수 시점에는 `.infra/`가 넉 주 낡았다고 적었으나, OKF 워커 항목은 2026-08-29에 해소됐으므로 그 건은 닷새였다. 당시 센서(`test_okf_workers_have_no_production_job_yet`)는 예고대로 발화해 교체됐는데, 그 센서가 지목한 갱신 대상 3곳에 `HANDOFF_20260819`가 없었다. 그래서 인계 문서만 차단 사유를 든 채로 남았다. **동기화 목록이 스스로를 셀 수 없다**는 이 레포의 반복 패턴이 한 번 더 나온 것이고, 이번 센서를 `.infra/ledger.yaml` 대조 방식으로 설계한 이유가 그것이다.

### Phase 1 실행 기록 (2026-09-03)

**산출물** `infra/terraform/`(환경 1 + 모듈 8) · `test/unit/deploy/test_terraform_layout.py`(단언 8개) · `scripts/checks/terraform_gate.sh` · `.gitignore`의 Terraform 항목. (`terraform_gate.sh` 는 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원. `infra-drift.yml`의 `validate` 잡이 같은 검사를 한다)

**RED** 4 failed · 3 errors · 1 passed였다. 통과한 하나는 `test_no_terraform_state_is_ever_tracked`이고, 그때는 state가 존재하지 않았으므로 옳게 통과한 것이다.

**게이트** `bash scripts/checks/terraform_gate.sh` exit 0. fmt·init·validate가 환경과 모듈 8개 각각에서 통과한다. (`terraform_gate.sh` 는 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원. `infra-drift.yml`의 `validate` 잡이 같은 검사를 한다)

**⚠️ 모듈을 개별로도 검증한다** 환경에서 아직 호출하지 않는 모듈은 환경 validate가 보지 않는다. 그 구멍을 막지 않으면 모듈이 깨진 채로 몇 Phase를 지나간다.

**🔒 CI에는 넣지 않았다** credit 비용으로 CI가 멈춰 있으므로(D62-10) 지금 등재하면 돌지 않는 게이트가 하나 더 생길 뿐이다. 재개 시점에 `backend-tests.yml`에 넣는다.

### Phase 2 실행 기록 (2026-09-03)

**산출물** `modules/{network,identity,registry,secrets,data}` 구현 · `envs/prod` 배선 · `test/unit/deploy/test_service_account_separation.py`(단언 5개).

**🔴 센서가 거짓말을 했고 뮤테이션이 그것을 잡았다.** 테스트를 Terraform보다 나중에 썼기 때문에 통과만으로는 증거가 되지 않는다고 보고, 경계를 일부러 깨서 빨개지는지 확인했다.

| 뮤테이션 | 처음 | 고친 뒤 |
|---|---|---|
| `ops`를 런타임 시크릿 접근자에 추가 | 🔴 잡힘 | 🔴 잡힘 |
| 제품 SA를 ops 전용 시크릿 접근자에 추가 | ✅ **통과했다(거짓)** | 🔴 잡힘 |

원인은 정규식이었다. 접근 주체 표현 자체가 `local.sa["ops"]`로 대괄호를 포함하는데 `\[(.*?)\]`가 **첫 `]`에서 끊겨** 뒤쪽 계정을 보지 못했다. 통과만 보고 넘어갔다면 그 센서는 계속 초록인 채로 아무것도 지키지 않았을 것이다. 지금은 줄 단위로 본다.

**🔴 원장의 시크릿 수가 틀린 것이 드러났다.** Phase 0에 기록한 17은 2026-08-07 스펙의 추정치였고 실측이 아니었다. 부트스트랩을 세면 21이다(런타임 18 + 마이그레이션 전용 3). 총계를 45에서 49로 정정했다. Phase 0 센서의 합 검사가 이 정정을 강제했다.

**설계 판단 셋**

- **시크릿 값을 Terraform이 넣지 않는다.** `google_secret_manager_secret_version`을 선언하면 값이 state에 평문으로 들어간다. 그릇만 만들고 값은 사람이 넣는다. 센서가 그 리소스의 부재를 단언한다.
- **Cloud SQL은 공인 IP 없이 사설 접속만 연다.** 공인 IP를 켜면 방화벽 규칙 하나가 잘못되는 것으로 인터넷에서 도달 가능해진다.
- **`bizinfo-crtfc-key`를 마이그레이션 SA에도 준다.** 공고 인입 Job이 전역 행을 쓰므로 migration SA로 도는데, 런타임 루프는 api SA에게만 열어 준다. 이 한 줄이 없으면 Job이 시크릿을 못 읽고 매일 조용히 0건을 수집한다. 0건은 이 배치에서 정상이라 아무 신호도 나지 않는다.

**게이트** `pytest test/unit/deploy test/harness` 722 passed exit 0 · `terraform_gate.sh` exit 0 · ruff·format 통과. (`terraform_gate.sh` 는 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원. `infra-drift.yml`의 `validate` 잡이 같은 검사를 한다)
