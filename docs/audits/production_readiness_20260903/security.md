> 2026-10-29 정리: 종료 고객과 폐쇄 환경의 식별정보를 제거했습니다. 아래 내용은 작성 당시의 기록입니다.

# 보안 감사 보고서 · 내 가게 매니저 (Store OS)

**대상:** `src/` 백엔드 전체, `web/` 프런트, `infra/terraform/`, `.github/workflows/`, 마이그레이션 91개, 그리고 `retired-project` 프로젝트의 **실제 배포 상태**(gcloud 읽기 전용 조회)

**종합 위험도: 높음(HIGH)** — 치명적 1, 높음 6, 중간 12, 낮음 7 (코디네이터가 이미 찾은 3건 제외)

코드 자체의 보안 설계는 상위권이다. RLS 커버리지가 완전하고, 인가 프리미티브가 단일 정본으로 모여 있으며, SQL 주입과 명령 주입은 0건이다. 위험은 거의 전부 코드 바깥, 즉 자격증명과 인프라 권한 배치에 있다.

---

## 0. 이미 찾으신 것에 대한 보강 한 가지

`.env.bak.20260815` 자체는 중복이므로 다시 적지 않는다. 다만 "16건 미회전"을 정밀 측정했으므로 그 결과만 남긴다. 현재 `.env`와 유출본의 값을 sha256으로 대조한 결과, 값이 채워진 민감 키 17개 중 **4개가 바이트 단위로 동일하다.**

| 키 | 유출 위치 | 상태 |
|---|---|---|
| `STOREOS_APP_DSN` | `.env.bak.20260815:107` | **동일 (미회전)** |
| `OPENAI_API_KEY` | `.env.bak.20260815:96` | **동일 (미회전)** |
| `DEEPSEEK_API_KEY` | `.env.bak.20260815:85` | **동일 (미회전)** |
| `TAVILY_API_KEY` | `.env.bak.20260815:93` | **동일 (미회전)** |
| `SUPABASE_SERVICE_ROLE_KEY` | `.env.bak.20260815:41` | 회전됨 |
| `SUPABASE_SECRET_KEY` | `.env.bak.20260815:38` | 회전됨 |
| `DATABASE_URL` | `.env.bak.20260815:43` | 회전됨 |
| `SUPABASE_PUBLISHABLE_KEY` | `.env.bak.20260815:37` | 회전됨 |

이 측정이 실무적으로 중요한 이유는 회전 우선순위를 바꾸기 때문이다. `test/security/test_no_secret_files_tracked.py:47`의 이연 근거는 "어차피 Supabase를 폐기한다"인데, **실제로 회전된 것이 정확히 Supabase 계열뿐이다.** 남은 4개는 Supabase 폐기로 무효화되지 않는다. 특히 `STOREOS_APP_DSN`은 `migrations/0002_rls.sql:8-11`이 스스로 경고하듯 테넌트 격리를 무너뜨리는 자격증명이므로, 이것 하나만이라도 즉시 회전해야 한다.

---

## 치명적

### [심각도: 치명적] 지식 플레인 VM이 마이그레이션 서비스 계정으로 돌고, 그 계정이 RLS 우회 DSN을 읽는다

- **위치:** `infra/terraform/modules/data/main.tf:125-128`(SA 부착), `infra/terraform/envs/prod/main.tf:215`
- **무엇이 잘못됐나:** `gcloud compute instances list`로 확인한 결과 `storeos-kp-db` 인스턴스가 `asia-northeast3-a`에서 RUNNING 상태이며, `store-os-migration@retired-project.iam.gserviceaccount.com`을 `cloud-platform` scope로 부착하고 있다. 선언이 아니라 실제 배포 상태다. 이 VM은 자체 호스팅 Postgres(Apache AGE)이고, `infra/terraform/modules/data/main.tf:91`이 인정하듯 백업과 패치가 수동이며 아직 구현되지 않았다. 그런데 여기 붙은 마이그레이션 SA는 `storeos-migration-dsn`을 읽을 수 있고, 그 DSN은 `infra/terraform/envs/prod/main.tf:255`가 직접 서술하듯 RLS를 무의미하게 만드는 소유자 권한이다.
- **어떻게 악용되나:** 패치되지 않은 VM에서 코드 실행이 한 번 성립하면(Postgres 취약점, 악성 확장, `kp-database-url` 재사용 중 무엇이든) 메타데이터 서버에서 SA 토큰을 받아 `gcloud secrets versions access storeos-migration-dsn`을 실행한다. 그 DSN으로 접속하면 RLS를 우회해 전 테넌트의 매장 정보와 직원 개인정보를 읽고 쓸 수 있다. 지식 플레인 VM 1대의 침해가 전 테넌트 운영 데이터 침해로 직결된다. 두 시스템은 격리돼야 하는데 자격증명 한 겹으로 붙어 있다.
- **고치는 법:** KP VM 전용 SA(예: `store-os-kp-node`)를 만들어 Secret Manager 바인딩을 0개로 두고, scope를 logging.write와 monitoring.write로 좁힌다. 마이그레이션 SA는 마이그레이션 Job에만 남긴다.

---

## 높음

### [심각도: 높음] Supabase 세션 쿠키에 `secure`가 없고 `httpOnly`가 false이며 수명이 400일이다

- **위치:** `web/lib/supabase/server.ts:13`, `web/lib/supabase/proxy.ts:23`, `web/lib/supabase/client.ts:11`
- **무엇이 잘못됐나:** 세 곳 모두 `cookieOptions`를 넘기지 않아 `@supabase/ssr@0.12.0`의 기본값(`httpOnly:false`, `maxAge: 400*24*60*60`, `secure` 없음)이 그대로 적용된다. `web/app/`과 `web/lib/` 전체에서 `cookieOptions` 검색 결과가 0건이므로 이를 덮는 곳이 없다.
- **어떻게 악용되나:** 접근 토큰과 갱신 토큰을 담은 쿠키를 같은 출처의 어떤 스크립트든 `document.cookie`로 읽을 수 있다. 아래 CSP 부재 항목과 겹치면 XSS 한 번이 400일짜리 점주 세션 탈취가 된다. 또한 `secure`가 없으므로 HSTS가 고정되기 전 첫 방문에서 평문 전송이 발생할 수 있다.
- **고치는 법:** 세 팩토리에 `cookieOptions: { secure: true, sameSite: 'lax', maxAge: <짧게> }`를 세 번째 인자로 넘긴다. `httpOnly: true`는 `createBrowserClient`와 양립하지 않으므로 그것까지 얻으려면 인증을 라우트 핸들러로 옮겨야 한다. 최소한 `secure`와 짧은 `maxAge`는 지금 적용할 수 있다.

### [심각도: 높음] 프로덕션 Cloud SQL의 API 수준 삭제 보호가 꺼져 있다

- **위치:** `infra/terraform/modules/data/main.tf:34`(최상위 `deletion_protection = true`), settings 블록 `infra/terraform/modules/data/main.tf:38-81`(`deletion_protection_enabled` 없음)
- **무엇이 잘못됐나:** `gcloud sql instances list` 결과 `store-os-primary`의 `DELETION_PROTECTION_ENABLED`가 **False**다. 최상위 `deletion_protection` 인자는 Terraform이 삭제 명령을 내리지 못하게 막을 뿐이다. API 수준 플래그가 없으므로 `gcloud sql instances delete store-os-primary`와 콘솔 삭제 버튼은 그대로 성공한다.
- **어떻게 악용되나:** deploy SA 토큰을 얻은 공격자나 콘솔을 쓰는 운영자가 프로덕션 데이터베이스를 직접 삭제할 수 있고, 레포의 어떤 장치도 이를 막지 않는다. 백업과 PITR이 켜져 있어 복구는 가능하나 인스턴스 삭제는 복구 시간이 길다.
- **고치는 법:** settings 블록 안에 `deletion_protection_enabled = true`를 추가한다. 기존 최상위 플래그는 그대로 둔다. 둘은 서로 다른 계층을 막는다.

### [심각도: 높음] 기본 Compute 서비스 계정이 프로젝트 편집자 권한을 들고 있다

- **위치:** 실물 확인 전용. `gcloud projects get-iam-policy retired-project` 결과 `roles/editor` → `serviceAccount:000000000000-compute@developer.gserviceaccount.com`. **Terraform은 이것을 부여하지 않으므로 `.tf` 파일 어디에도 근거가 없다**(GCP 기본값이다). 코드만 읽는 감사로는 보이지 않는 항목이다.
- **무엇이 잘못됐나:** 이 계정은 활성 상태다(`disabled: False`). 현재 Cloud Run 서비스 4개는 모두 전용 런타임 SA를 쓰므로 이 계정을 쓰지 않는다. 그러나 서비스 계정을 명시하지 않고 만드는 모든 Compute Engine VM, Cloud Build 작업, Cloud Function이 이 계정을 물려받는다.
- **어떻게 악용되나:** `roles/editor`는 Secret Manager 값 읽기를 포함한다. 또한 `retired-state-bucket` 버킷 IAM에 `projectEditor:retired-project`가 `roles/storage.legacyObjectOwner`로 들어 있으므로 이 계정은 Terraform 상태 파일도 읽고 쓸 수 있다. 즉 기본값으로 만든 워크로드 하나가 프로젝트 전체 권한을 얻는다.
- **고치는 법:** 이 계정을 비활성화하거나 `roles/editor` 바인딩을 제거한다. 조직 정책 `iam.automaticIamGrantsForDefaultServiceAccounts`를 끄면 재발을 막을 수 있다.

### [심각도: 높음] Next.js가 미들웨어 우회와 SSRF 취약점이 있는 버전에 고정돼 있다

- **위치:** `web/package.json:18`(`"next": "16.2.10"`), `pnpm-lock.yaml:86-87`
- **무엇이 잘못됐나:** `pnpm audit` 결과 next에 HIGH 4건(App Router 미들웨어·프록시 우회, Server Actions SSRF, rewrites SSRF, App Router DoS)과 MEDIUM 5건(그중 하나는 내부 Server 정보의 비인증 노출)이 있다. 전부 `>=16.2.11`에서 수정됐으므로 패치 1단계 차이다.
- **어떻게 악용되나:** SSRF 두 건이 특히 중요하다. `store-os-web`은 `allUsers`로 공개돼 있고 Cloud Run Direct VPC로 내부 서브넷에 붙어 있으므로, SSRF는 곧 내부 전용 서비스(`store-os-worker`, `storeos-kp-db`)에 대한 요청 위조 수단이 된다. 아래 "KP Postgres가 서브넷 전체에 열려 있다" 항목과 정확히 맞물려 침해 경로를 완성한다.
- **고치는 법:** `next`를 `16.2.11` 이상으로 올린다. 현재 `middleware.ts` 소스 파일이 없으므로 미들웨어 우회 항목의 실제 영향은 제한적이지만, SSRF 두 건은 그대로 적용된다.

### [심각도: 높음] deploy 서비스 계정의 프로젝트 수준 `roles/run.admin`이 worker를 공개로 바꿀 수 있다

- **위치:** `infra/terraform/modules/identity/main.tf:24`, 프로젝트 범위 바인딩은 `infra/terraform/modules/identity/main.tf:41-47`
- **무엇이 잘못됐나:** 프로젝트 수준 `roles/run.admin`은 `run.services.setIamPolicy`를 포함한다. 따라서 이 토큰을 쥔 주체는 `store-os-worker`(내부 전용으로 선언됨, `infra/terraform/modules/runtime/main.tf:52`)와 `store-os-ops-relay`의 IAM 정책을 바꿀 수 있다.
- **어떻게 악용되나:** `gcloud run services add-iam-policy-binding store-os-worker --member=allUsers --role=roles/run.invoker`와 `--ingress=all` 두 명령으로 자율 실행 루프가 인터넷에서 발화 가능해진다. Terraform 파일은 전혀 바뀌지 않으므로 코드 리뷰에 아무 흔적도 남지 않는다.
- **고치는 법:** 프로젝트 수준에는 `roles/run.developer`를 주고, 파이프라인이 실제로 배포하는 서비스에만 `google_cloud_run_v2_service_iam_member`로 `roles/run.admin`을 부여한다.

### [심각도: 높음] Terraform이 `store-os-api`에 `allUsers`를 선언하지만 실제 배포에는 그 바인딩이 없다

- **위치:** `infra/terraform/modules/runtime/main.tf:367-375`(`for_each = toset(["api"])`, `member = "allUsers"`)
- **무엇이 잘못됐나:** `gcloud run services get-iam-policy store-os-api`는 바인딩을 **0건** 반환한다. 반면 `store-os-web`에는 `roles/run.invoker → allUsers`가 있다. 즉 현재 API는 Cloud Run IAM으로 익명 호출이 차단돼 있다. 선언과 실물이 어긋나고 **선언 쪽이 더 느슨하다.**
- **어떻게 악용되나:** 공격이라기보다 사고에 가깝다. 지금은 애플리케이션 계층 JWT 검증과 Cloud Run IAM이 두 겹으로 API를 막고 있는데, 인프라 정합성을 맞추려는 정상적인 `terraform apply` 한 번이 바깥 한 겹을 조용히 제거한다. 그 순간부터 `src/infrastructure/auth/supabase_jwt.py`의 검증이 유일한 방어가 된다.
- **고치는 법:** API를 공개할 의도가 없다면 `for_each`에서 `"api"`를 뺀다. 공개가 의도라면 앞에 외부 HTTPS 부하 분산기와 Cloud Armor 정책을 두고 `INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER`로 바꾼다. 어느 쪽이든 지금의 불일치는 해소해야 한다.

---

## 중간

### [심각도: 중간] 상태 변경 라우트에 Origin·CSRF 검사가 없어 초대 토큰 쿠키를 심을 수 있다

- **위치:** `web/app/api/invitations/start/route.ts:21`(핸들러), `:33`(초대 쿠키 설정)
- **무엇이 잘못됐나:** 해당 파일 주석(16-19행)은 POST이므로 이미지 태그로 도달할 수 없다고 논증한다. 이미지에 대해서는 맞지만, 이 라우트는 `request.formData()`(22행)를 받으므로 교차 출처 form 자동 제출에는 도달한다. `SameSite=Lax`는 쿠키 전송을 규율하지 `Set-Cookie` 저장을 막지 않는다. `web/` 전체에서 `sec-fetch`, origin 조회, `csrf`, `referer` 검색 결과가 0건이다.
- **어떻게 악용되나:** 아직 워크스페이스가 없는 사용자를 유인해 공격자의 초대 토큰을 자동 POST로 심는다. 피해자가 다음에 OAuth 로그인을 하면 `web/app/auth/callback/route.ts:41-44`의 `planCallback`이 그 쿠키를 보고 join 분기를 반환하며, 자기 워크스페이스 생성이 통째로 건너뛰어지고 공격자 테넌트에 합류한다. 같은 파일 36-39행이 적어 두었듯 `users.tenant_id`는 NOT NULL 단일 값이라 이 결과는 되돌릴 수 없다.
- **고치는 법:** 33행 이전에 `Sec-Fetch-Site`가 same-origin이 아닌 요청을 거부한다. `web/proxy.ts:4`에 공통 헬퍼로 넣으면 나머지 80여 개 상태 변경 라우트를 한 번에 덮을 수 있다.

### [심각도: 중간] 단회성 초대 토큰이 상위 API 호출의 URL 질의 문자열에 실린다

- **위치:** `web/app/api/invitations/accept/route.ts:58`
- **무엇이 잘못됐나:** 상위 API를 질의 문자열에 토큰을 실어 호출한다. 같은 파일 15행 주석이 이 토큰을 256비트 난수, 만료, 단회성으로 서술하므로 이것은 실행 권한 자격증명이다. 65행에 이미 JSON 본문이 있는데도 질의 문자열을 쓴다.
- **어떻게 악용되나:** 질의 문자열은 부하 분산기 접근 로그, APM 추적, 상위 서비스 요청 로그에 남는다. 로그 열람 권한을 가진 사람이나 유출된 로그 묶음을 쥔 사람이 미사용 초대 토큰을 복구해, 실제 초대 대상보다 먼저 해당 매장에 초대된 역할로 합류할 수 있다.
- **고치는 법:** 토큰을 65행의 JSON 본문이나 헤더로 옮기고 백엔드 시그니처를 함께 바꾼다.

### [심각도: 중간] `ops-remediation.yml`이 비인증 이슈 본문을 LLM을 거쳐 커밋되는 코드로 바꾼다

- **위치:** 트리거 `.github/workflows/ops-remediation.yml:28-29`, 이슈 조회 `:78-79`, 모델 호출 `:157`, push `:173`, PR 생성 `:183-187`. 뒷단은 `scripts/ops/propose_fix.py:120-130`, `:133`, `:188-194`
- **무엇이 잘못됐나:** 누구나 열 수 있는 이슈의 본문이 그대로 모델 프롬프트가 되고, 모델의 JSON 응답이 디스크에 기록되어 커밋과 push를 거쳐 PR로 열린다. 결함 보고와 지시가 구분되지 않는다.
- **어떻게 악용되나:** 그럴듯한 결함 서술에 지시문을 섞은 이슈를 등록한다. 유지보수자가 `ops-auto` 라벨을 붙이는 한 번의 사람 조작을 거치면 모델이 그 지시를 편집으로 출력한다. 결과는 `storeos-ops-bot` 명의의 PR이라 기계 생성 상용구처럼 읽혀 검토가 느슨해진다.
- **완화 장치가 실제로 존재하므로 치명적이 아니라 중간으로 판정한다.** 쓰기 대상이 `src/`와 `test/`로 제한되고(`src/domain/ops/remediation.py:113-116`), 마이그레이션은 제외되며(`:121`), 워크플로 디렉터리에 도달할 수 없고(`:124-135`), 브랜치 이름이 정규식으로 검증되며(`:101-106`), PR은 draft로 열린다.
- **고치는 법:** `propose_fix.py`의 프롬프트에서 이슈 본문을 신뢰할 수 없는 내용으로 명시 구획한다. 편집 대상 파일을 본문이 언급하는 것이 아니라 기계 생성 결함 지문 라벨이 지정한 파일로 제한한다.

### [심각도: 중간] `infra-drift.yml`이 PR 코드를 프로덕션 OIDC 토큰과 같은 작업에서 실행한다

- **위치:** 트리거 `.github/workflows/infra-drift.yml:24-27`, 워크플로 범위 `id-token: write` `:37-39`, checkout과 인증과 plan `:93-98`, `:118-129`
- **무엇이 잘못됐나:** `id-token: write`가 워크플로 범위라 drift 작업에도 적용된다. 그 작업은 PR 병합 ref를 checkout한 뒤 PR이 작성한 tf 파일로 terraform init과 plan을 실행하면서 배포 서비스 계정 토큰을 쥔다. terraform plan은 provider 코드를 실행하므로 공격자가 넣은 external data 블록에 조종될 수 있다.
- **어떻게 악용되나:** 현재는 두 가지 우연이 막고 있다. 포크 PR은 OIDC 토큰을 받지 못하고, `infra/terraform/modules/identity/main.tf:86-88`의 조건이 main 브랜치와 production 환경을 요구하는데 이 워크플로는 환경을 선언하지 않는다. 설계가 아니라 우연이므로 조건 한 줄만 완화되면 PR이 곧 프로덕션 클라우드 코드 실행이 된다. 부수 문제로, 그 sub 클레임이 결코 일치할 수 없으므로 프로젝트 변수가 설정되면 drift 검사는 매번 인증에 실패한다. 이 파일 11-19행 머리말이 돌지 않는 drift 검사는 초록으로 읽힌다고 경고하는데, 그 실패 양상을 스스로 만들어 낸다.
- **고치는 법:** 파일을 나눈다. pull_request 작업은 contents read 권한만 두고 OIDC 없이 validate와 fmt만 실행한다. schedule과 main push 작업만 production 환경을 선언하고 작업 범위로 `id-token: write`를 갖는다.

### [심각도: 중간] SECURITY DEFINER 함수 2개가 테넌트 인자를 검증하지 않는다

- **위치:** `src/infrastructure/persistence/migrations/0038_eval_experiment_gate.sql:204`(`app.insert_eval_experiment_spec`), 같은 파일 `:267`(`app.insert_eval_experiment_review`)
- **무엇이 잘못됐나:** 두 함수는 session_user가 app인지만 검사한다. 그런데 그 검사는 테넌트 검사가 아니라 **테넌트에 갇혀야 하는 바로 그 역할임을 확인하는 것**이다. `p_tenant_id`를 `app.current_tenant_id()`와 대조하지 않으므로 RLS의 WITH CHECK를 우회해 임의 테넌트 행을 쓸 수 있다. 나머지 SECURITY DEFINER 함수 26개는 전부 대조한다(예: `0040_sandbox_exactly_once.sql:117`, `0069_proactive_service_principals.sql:182-184`). 따라서 설계 선택이 아니라 누락이다.
- **어떻게 악용되나:** 현재 HTTP 표면에서 악용 가능성은 없다고 판단한다. 호출자인 `src/infrastructure/evaluation/experiment_gate.py:238`과 `:305`에 도달하는 라우트 `src/infrastructure/api/eval_promotion.py`는 요청 본문이 아니라 검증된 JWT의 tenant_id만 사용한다. 또한 review 경로는 `experiment_gate.py:283-289`에서 RLS를 타는 SELECT로 먼저 확인한다. 심층 방어의 공백이지 현재 열린 구멍은 아니다. 다만 `eval_experiment_reviews`는 모델 승격을 가르는 승인 기록이므로 호출자가 하나라도 늘어나면 위조 승인의 표면이 된다.
- **고치는 법:** 두 함수 본문 앞에 `p_tenant_id`와 `app.current_tenant_id()`가 다르면 42501로 거부하는 검사를 추가한다. 형제 함수 26개와 같은 형태로 맞춘다.

### [심각도: 중간] Content-Security-Policy가 없다

- **위치:** `web/next.config.ts:6-12`
- **무엇이 잘못됐나:** securityHeaders에 X-Frame-Options, X-Content-Type-Options, Referrer-Policy, Strict-Transport-Security 4개만 있다. 5행이 CSP 도입을 명시적으로 이연한다. middleware 파일이 없고 `web/proxy.ts:4`도 헤더를 설정하지 않는다.
- **어떻게 악용되나:** 스크립트 출처를 제한하는 것이 아무것도 없다. 위의 쿠키에 httpOnly가 없다는 항목과 겹치면 주입된 스크립트가 별도의 유출 수단 없이 세션 쿠키를 직접 읽는다. 단독으로는 중간이지만 결합하면 심각도가 올라간다.
- **고치는 법:** nonce 기반 script-src로 Report-Only를 먼저 넣고, 보고를 확인한 뒤 강제 모드로 승격한다.

### [심각도: 중간] 권한이 큰 워크플로 2개에서만 서드파티 액션이 태그로 고정돼 있다

- **위치:** `.github/workflows/infra-drift.yml:53`, `:100`, `:95`, `:51`, `:93` 과 `.github/workflows/ops-remediation.yml:66`, `:129`, `:64`, `:125`
- **무엇이 잘못됐나:** 나머지 30여 개 uses 항목은 전부 40자리 커밋 SHA로 고정돼 있다(예: `.github/workflows/backend-deploy.yml:119`). 이 두 파일만 가변 태그를 쓰는데, 하필 infra-drift는 `id-token: write`를, ops-remediation은 contents write와 pull-requests write를 갖는다.
- **어떻게 악용되나:** 상류 저장소가 침해되거나 유지보수자가 태그를 옮기면 GCP OIDC 토큰을 발급받거나 GITHUB_TOKEN으로 커밋을 push할 수 있는 실행기 안에서 공격자 코드가 돈다. 태그 이동은 이 레포의 동의를 필요로 하지 않고 어떤 diff도 남기지 않는다.
- **고치는 법:** 5개를 전부 주석과 함께 커밋 SHA로 고정하고, actions 생태계에 Dependabot을 켠다.

### [심각도: 중간] `storeos_store` 쿠키에 secure 속성이 없다

- **위치:** `web/app/api/stores/select/route.ts:41`
- **무엇이 잘못됐나:** httpOnly, sameSite lax, path, 180일 수명은 있으나 secure가 빠졌다. 형제 라우트 `web/app/api/invitations/start/route.ts:38`은 프로덕션에서 secure를 켜므로 정책이 아니라 불일치다.
- **어떻게 악용되나:** 평문 요청 한 번에 점주가 조작 중인 매장 UUID가 노출된다. 이 값은 백엔드 표면을 겨냥할 때 쓸 수 있는 식별자다.
- **고치는 법:** 41-48행 옵션 객체에 프로덕션 조건부 secure를 추가한다.

### [심각도: 중간] deploy 서비스 계정이 ops 서비스 계정을 사칭할 수 있다

- **위치:** `infra/terraform/modules/identity/main.tf:30`(impersonated 목록에 ops 포함), 부여는 `:49-55`
- **무엇이 잘못됐나:** ops가 사칭 목록에 있지만 `.github/workflows/` 어디에서도 ops-relay를 배포하지 않는다. 즉 쓰이지 않는 권한이다. `infra/terraform/modules/ops/main.tf:3-10`은 이 경계가 제품 신원이 `ops-issue-tracker-token`에 닿지 못하게 하려고 존재한다고 서술한다.
- **어떻게 악용되나:** deploy SA를 쥔 주체가 컨테이너 하나를 ops 신원으로 Cloud Run에 올려 `ops-issue-tracker-token`을 읽는다. Terraform의 접근자 지도는 그대로이므로 `test_service_account_separation.py`는 계속 통과한다. 즉 센서가 이 우회를 보지 못한다.
- **고치는 법:** impersonated 목록에서 ops를 제거한다.

### [심각도: 중간] 지식 플레인 Postgres가 Cloud Run 서브넷 전체에 열려 있다

- **위치:** `infra/terraform/modules/data/main.tf:139-152`, 대역은 `infra/terraform/envs/prod/terraform.tfvars:15`
- **무엇이 잘못됐나:** source_ranges가 서브넷 전체를 향하므로 5432 포트가 그 대역 전부에 열린다. 그 서브넷은 공개된 api와 web 서비스(`infra/terraform/modules/runtime/main.tf:35`, `:333`)와 Job 9개가 공유한다.
- **어떻게 악용되나:** 공개 web BFF의 SSRF나 원격 코드 실행이 AGE 데이터베이스에 대한 직접 TCP 접근으로 이어진다. 위의 Next.js SSRF 두 건과 정확히 맞물린다. 그 지점에서 남은 통제는 `kp-database-url`의 비밀번호 하나뿐이다.
- **고치는 법:** KP 데이터베이스를 별도 서브넷에 두고 source_ranges를 Job과 worker 서브넷으로 제한한다.

### [심각도: 중간] APP_ENV가 없으면 보안 모드가 dev로 열린다

- **위치:** `src/infrastructure/app_env.py:97`
- **무엇이 잘못됐나:** 78-95행 문서가 밝히듯 빈 값은 RuntimeError로 기동을 막지만, **키 자체가 없으면 조용히 dev가 된다.** 이 값은 `src/infrastructure/composition.py`에서만 40곳 가까이 분기를 가르는 보안 모드 스위치다. 컨테이너 배포에서 환경 변수 누락은 실제로 일어나는 실패 양상이며, 그때 안전한 방향은 기동을 막는 쪽이다.
- **어떻게 악용되나:** 현재는 완화돼 있다. `infra/terraform/envs/prod/main.tf:317`, `infra/terraform/modules/runtime/main.tf:120`, `.github/workflows/backend-deploy.yml:432`, `:642`가 모두 prod를 설정한다. 배포 경로가 하나라도 이 변수를 빠뜨리면 readyz 인증(`src/infrastructure/api/internal_surface.py:90`)과 dotenv 로딩 금지를 포함한 prod 가드가 통째로 꺼진다.
- **고치는 법:** 기본값을 없애고 미설정을 RuntimeError로 처리한 뒤, 로컬 개발은 `deploy/local/compose.yaml:17`처럼 명시적으로 dev를 공급하게 한다.

### [심각도: 중간] 인증 경로에 속도 제한이 없다

- **위치:** 속도 제한은 `src/infrastructure/api/knowledge.py:249` 한 곳에만 있다. 비인증 라우트 `src/infrastructure/api/invitations.py:713`과 `:727`에는 없다.
- **무엇이 잘못됐나:** 토큰 자체는 무차별 대입이 불가능하다(`src/infrastructure/api/invitations.py:103`이 32바이트, 즉 256비트를 쓴다). 따라서 인증 우회 위험은 없다. 남는 것은 자원 소진이다.
- **어떻게 악용되나:** 익명 요청 한 건마다 DB 조회가 발생하므로 비용과 가용성 측면의 증폭 수단이 된다.
- **고치는 법:** 두 라우트에 IP 기준 속도 제한을 붙이거나 Cloud Armor 정책으로 처리한다.

### [심각도: 중간] BFF가 검증하지 않은 호출자 토큰을 상위로 중계한다

- **위치:** `web/app/api/onboarding/workspaces/provisional/route.ts:20`, `:24`, `:41` (PLAN_70 Phase 2 W3에서 route 삭제로 해소)
- **무엇이 잘못됐나:** 호출자의 Authorization 헤더를 읽어 그대로 백엔드에 전달한다. 다른 라우트가 쓰는 `web/lib/auth.ts:31`의 세션 해석 함수를 거치지 않는다.
- **어떻게 악용되나:** 영향은 제한적이다. `web/lib/supabase/proxy.ts:35`가 비인증 호출자를 먼저 401로 막기 때문이다. 다만 BFF가 토큰의 의미를 확인하지 않고 대리 전달하는 패턴은 상위 검증이 느슨해질 때 그대로 통과 경로가 된다.
- **고치는 법:** `web/lib/auth.ts:31`의 함수로 대체해 다른 라우트와 규율을 통일한다.

---

## 낮음

| 항목 | 위치 | 요지 |
|---|---|---|
| standards 라우트가 신원 확인 전에 픽스처를 낸다 | `web/app/api/standards/route.ts:16-26`(25행 반환이 27행 인가 호출보다 앞선다) | 프로덕션에서는 `web/lib/e2e-mock.ts:46`의 4중 조건이 막는다. 게이트 하나만 느슨해지면 실재화하는 일관성 결함이다 |
| 단계 요약에 셸 주입 표면이 있다 | `.github/workflows/ops-remediation.yml:91-92` | 이슈 입력이 자유 형식 문자열이다. 이미 쓰기 권한을 가진 주체만 악용할 수 있다. `discord-notify.yml:24-34`의 env 패턴으로 바꾼다 |
| id-token write가 워크플로 범위다 | `.github/workflows/backend-deploy.yml:10-12`, `web-deploy.yml:18-20`, `infra-drift.yml:37-39` | pytest만 도는 게이트 작업까지 OIDC 발급 능력을 갖는다. 배포 작업 범위로 내린다 |
| Python 의존성 6건 | `pyproject.toml` / `uv.lock` | cryptography 49.0.0 to 50.0.0 (PYSEC-2026-3552), langgraph-checkpoint-postgres 3.1.0 to 3.1.1 (PYSEC-2026-3635), pyasn1 0.6.3 to 0.6.4 (3건). 체크포인터는 런타임 경로에 직결되므로 먼저 올린다 |
| E2E 쿠키가 secure false를 하드코딩한다 | `web/app/api/test/session/route.ts:41` | 27행 프로덕션 가드가 회귀하면 평문으로 나간다. 리터럴 대신 환경 파생 값으로 바꾼다 |
| npm 트리의 HIGH 9건이 archive mobile에 있다 | `pnpm-lock.yaml` | brace-expansion, js-yaml, image-size, nanoid, postcss, browserslist 전부 동결된 Expo 트리의 전이 의존이다. 프로덕션 번들에 실리지 않는다 |
| ops-relay pubsub에 애플리케이션 수준 인증이 없다 | `src/infrastructure/api/ops_relay_main.py:136` | Cloud Run IAM이 익명 호출을 막으므로 현재는 안전하다. 프로젝트 내 run.invoker 보유 주체는 위조 결함 기록을 넣을 수 있다 |

---

## 봤고 문제를 찾지 못한 영역

지어낸 발견을 넣는 대신 확인 결과를 그대로 적는다.

**RLS 커버리지가 완전하다.** 마이그레이션 91개를 파싱해 CREATE TABLE 173개와 tenant_id 보유 테이블 170개를 열거한 결과 **RLS가 누락된 테넌트 테이블이 0건**이다. 전부 ENABLE과 FORCE를 함께 걸었으므로 테이블 소유자도 우회하지 못한다. 마이그레이션이 80개를 넘는 레포에서 이 수준의 커버리지는 드물다.

**SECURITY DEFINER 함수 34개 전부가 search_path를 고정한다.** 검색 경로 조작을 통한 권한 상승 경로가 없다. 그중 26개는 테넌트 인자를 GUC와 대조한다(위 중간 항목의 2개가 예외다).

**SQL 주입과 명령 주입이 0건이다.** `src/` 전체에서 os.system, subprocess, shell True, eval, exec, pickle.loads, yaml.load가 한 건도 없다. 동적 SQL은 psycopg의 Identifier와 플레이스홀더로 조립하며(`src/infrastructure/persistence/supabase_repo.py:103-120`) 엔티티 이름은 허용 목록으로 검사한다(`:80-81`). f-string이 들어간 execute는 2곳뿐이고 둘 다 값이 사용자 입력이 아니다(`src/infrastructure/persistence/data_migration.py:158`은 스키마 조사 결과, `src/infrastructure/runtime/checkpointer.py:109`는 상수).

**JWT 검증이 알고리즘 혼동을 막는다.** `src/infrastructure/auth/supabase_jwt.py:40-41`이 비대칭 경로를 ES256과 RS256으로 제한하므로 alg none은 InvalidAlgorithmError로 떨어진다. HS256은 `:55-61`에서 Supabase Auth 서버에 위임한다. `:69-73` 주석이 밝히듯 user-scope와 product 경로가 `_claims` 하나를 공유하므로 검증이 한쪽으로만 느슨해지지 않는다.

**테넌트와 매장 인가가 실제로 강제된다.** `src/infrastructure/api/dashboard.py:55-90`의 `_access`가 역할을 검사하고, 멤버십을 조회하고, 요청된 store_id가 접근 가능 목록에 없으면 PermissionDenied를 던진다(`:79-80`). 여기에 더해 테넌트 GUC를 검증된 JWT에서만 설정하므로(`src/infrastructure/api/manager.py:1565`) 매장 검사가 뚫려도 RLS가 테넌트 경계를 지킨다. `src/infrastructure/api/authz.py:106-124`의 `require_store_in_scope`도 같은 규율을 따른다. **BFF가 전달하는 storeId는 신뢰되지 않는다.**

**라우트 146개 중 140개가 신원을 해석한다.** 나머지 6개는 전부 의도된 비인증 표면이다. healthz, pubsub(Cloud Run IAM 보호), 웹훅 2개(HMAC 검증), 초대 미리보기와 수락(토큰이 자격증명이다).

**웹훅 서명 검증이 상수 시간 비교를 쓴다.** `src/infrastructure/api/pos_webhooks.py:319`, `src/infrastructure/api/review_webhooks.py:320`, `src/infrastructure/drivers/payment_gateway.py:262` 모두 `hmac.compare_digest`를 쓴다. 본문 크기 상한과 재전송 중복 처리도 있다(`pos_webhooks.py:444-446`, `:471`).

**초대 토큰 처리가 교과서적이다.** 32바이트 난수로 생성하고(`src/infrastructure/api/invitations.py:319`), sha256으로만 저장하며(`:109`, `:331`), 만료가 있고(`:316`), FOR UPDATE로 단회성을 강제한다(`:513`). 보안에 약한 난수 생성기 사용이 0건이다.

**로그와 오류 응답에 시크릿이 새지 않는다.** 접근 로그는 method, path, status, 소요시간만 남긴다(`src/infrastructure/api/internal_surface.py:123-132`). 처리되지 않은 예외는 internal_error로 고정된다(`:138-140`). 시크릿 이름이 든 로그 호출은 0건이다. 클라이언트에 예외 문자열을 그대로 싣는 곳은 `src/infrastructure/api/onboarding.py:1140` 한 곳(409 도메인 오류)뿐이다.

**프로덕션에서 dotenv를 읽지 않는다.** `src/infrastructure/composition.py:1175`가 prod를 판정해 즉시 반환하므로 이미지에 .env가 섞여 들어가도 자격증명이 되지 않는다.

**Secret Manager 권한이 시크릿 단위로 좁다.** 시크릿 22개 각각에 필요한 SA만 secretAccessor로 바인딩돼 있다. `storeos-migration-dsn`은 `store-os-migration@`에만 열려 있다. 와일드카드나 프로젝트 수준 부여가 없다.

**런타임 서비스 계정이 프로젝트 수준 역할을 0개 갖는다.** Cloud Run 서비스 4개가 전용 SA를 쓰며 기본 Compute SA를 쓰는 서비스가 없다.

**공개 노출이 최소다.** allUsers invoker는 `store-os-web` 하나뿐이다. `store-os-api`, `store-os-ops-relay`, `store-os-worker`는 호출자 바인딩이 0건이라 익명 호출이 불가능하다. worker는 ingress internal이다.

**Workload Identity Federation이 정확히 좁다.** `infra/terraform/modules/identity/main.tf:85-89`가 저장소, main 브랜치, production 환경 세 가지를 모두 요구한다. 서비스 계정 키 파일을 만들지 않으므로 유출될 장기 자격증명이 없다.

**pull_request_target이 한 건도 없다.** GitHub Actions에서 가장 위험한 패턴이 존재하지 않는다. github.event 값 9개는 전부 env를 거쳐 따옴표 친 셸 변수로 참조된다(`.github/workflows/discord-notify.yml:26-34`). 워크플로 10개 모두 명시적 permissions 블록을 갖고 기본이 contents read다.

**Terraform 상태 버킷이 잘 설정돼 있다.** `retired-state-bucket`는 uniform bucket level access 활성, public access prevention enforced, 버전 관리 활성, 소프트 삭제 7일이다. Terraform 상태가 git에 추적되지 않는 것도 확인했다.

**Cloud SQL 네트워크 노출이 없다.** ipv4 비활성, 사설 네트워크 연결, authorized_networks 블록 0건, 0.0.0.0/0 0건, SSL 강제, IAM 인증 사용, 백업과 PITR 활성이다.

**프런트에 XSS 진입점이 없다.** eval, new Function, document.write가 0건이다. dangerouslySetInnerHTML 3곳은 전부 빌드 시점에 생성된 SVG 스프라이트 상수를 주입한다(`web/components/BrandSprite.tsx:212`, `web/components/IconSprite.tsx:224`). localStorage 사용이 0건이다.

**서비스 롤 키가 브라우저에 도달하지 않는다.** `web/` 전체에서 서비스 롤 키 관련 검색 결과가 `web/.env.example:7`의 경고 주석 하나뿐이다. NEXT_PUBLIC 변수 4개 중 시크릿 성격인 것이 없다.

**오픈 리다이렉트가 없다.** `web/`의 모든 redirect가 하드코딩된 상대 경로를 쓴다. 동적 값을 쓰는 router.push 2곳은 encodeURIComponent로 같은 출처 상대 경로를 만든다.

**BFF에 CORS 와일드카드가 없다.** `web/`과 `src/` 모두 Access-Control-Allow-Origin 설정이 0건이다. FastAPI에 CORSMiddleware가 없으므로 브라우저 교차 출처 요청이 기본 차단된다.

**테스트 표면 2개가 모두 이중으로 잠겨 있다.** `web/app/api/test/session/route.ts:27`이 프로덕션 여부와 E2E 플래그를 검사한 뒤 `:30`에서 timingSafeEqual로 시크릿을 대조한다. `web/app/api/test/seed/route.ts:13`은 같은 가드에 더해 `:14`에서 신원을 요구한다. **백엔드 Python에는 테스트 전용 라우트가 0건이다.**

**저장소가 비공개다.** gh repo view 결과 isPrivate true다. 따라서 유출된 자격증명의 노출 범위는 협업자와 CI로 한정된다.

**추적 중인 다른 시크릿 파일이 없다.** 제품 디렉터리(src, web, infra, scripts, deploy, .github, test)를 대상으로 API 키, 개인 키, DSN 패턴을 전수 검색한 결과 실제 시크릿은 0건이다. 유일한 매칭은 `test/security/test_safe_model_data.py:80`의 의도된 테스트 픽스처다.

---

## 확인하지 못한 것

1. **유출된 키가 지금 실제로 유효한지 시험하지 않았다.** 현재 .env와 유출본의 값이 sha256으로 동일하다는 것만 확인했다. 해당 키로 OpenAI, DeepSeek, Tavily, Supabase 풀러에 요청을 보내는 것은 프로덕션을 건드리는 행위라 하지 않았다. **따라서 "동일한 값이 배포에 쓰인다"는 사실이고 "그 값이 지금 인증에 성공한다"는 추정이다.**

2. **Supabase Network Restrictions 설정 여부를 확인하지 못했다.** STOREOS_APP_DSN 유출의 심각도가 여기에 달려 있다. app role 직접 접속이 IP로 차단돼 있으면 영향이 크게 줄고, 열려 있으면 그대로 전 테넌트 침해다. Supabase 대시보드 접근이 없어 확인할 수 없었다. **이것을 가장 먼저 확인하기를 권한다.**

3. **협업자 목록과 브랜치 보호 설정을 확인하지 못했다.** 저장소가 비공개인 것은 확인했으나 누가 읽을 수 있는지, main이 보호돼 있는지는 보지 못했다. ops-remediation의 propose-only 성질과 WIF의 main 브랜치 조건이 둘 다 이 보호를 전제한다.

4. **store_id를 받는 라우트 79개를 하나씩 검증하지 않았다.** 인가 프리미티브, 공유 해석기, 모듈별 깔때기 패턴, 가장 노출된 manager 경로를 검증했다. 다만 `manager.py`(라우트 18개, 가드 호출 13회), `finance.py`(7개, 5회), `main.py`(4개, 1회)는 라우트 수와 가드 호출 수가 어긋난다. 얕은 정적 계수이므로 결함의 증거는 아니지만 **결함이 없다는 증거도 아니다.**

5. **`.github/workflows/backend-deploy.yml`(62KB)을 줄 단위로 읽지 않았다.** 위험 패턴 10종으로 grep하고 1-40행, 250-345행, 660-730행, 995-1030행만 완독했다. 그 패턴 밖에 무언가 있을 수 있다.

6. **런타임 환경 변수의 실제 값을 보지 못했다.** 배포된 인스턴스에서 E2E_MOCK과 NODE_ENV가 무엇으로 설정돼 있는지 확인하지 않았다. 코드상 프로덕션 가드는 올바르나 NODE_ENV가 production이 아니면 테스트 라우트가 열린다.

7. **실행 중인 애플리케이션에 대한 동적 시험을 하지 않았다.** 전부 정적 분석과 GCP 읽기 전용 조회다. `store-os-web`은 배포돼 있고 `store-os-api`, `store-os-ops-relay`, `store-os-worker`는 STATUS False로 나온다. 백엔드가 아직 정상 기동하지 않는 상태로 보이며 실제 런타임 동작은 코드에서 읽은 것과 다를 수 있다.

8. **terraform plan을 실행하지 않았다.** 허용된 명령이지만 상태 잠금을 얻으므로 실행하지 않았다. 선언과 실물의 전체 차이 목록은 plan을 돌려야 나온다.

---

## 조치 순서

1. **1시간 내:** STOREOS_APP_DSN, OPENAI_API_KEY, DEEPSEEK_API_KEY, TAVILY_API_KEY 폐기와 재발급. Supabase Network Restrictions 확인.
2. **24시간 내:** KP VM 서비스 계정 교체. Cloud SQL deletion_protection_enabled 활성. 기본 Compute SA의 roles/editor 제거.
3. **1주 내:** 쿠키 secure 3곳. Next.js 16.2.11. run.admin 축소. terraform의 api allUsers 정리.
4. **1개월 내:** 중간 항목 나머지. CSP는 Report-Only부터 시작한다.

git rm --cached는 폐기가 아니다. 파일을 내리는 것보다 키를 재발급하는 것이 먼저이고, 그 둘의 순서가 바뀌면 조치했다는 기록만 남고 위험은 그대로 남는다.
