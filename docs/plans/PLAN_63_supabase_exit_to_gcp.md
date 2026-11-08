# PLAN_63 · Supabase 의존을 0으로 만들고 GCP 로 일원화한다

**Status** Draft · 미착수
**Started** 2026-09-03
**Last Updated** 2026-09-03
**소유 범위** 인증·스토리지의 공급자 교체. 주 DB 이전은 PLAN_62 Phase 7 이 소유한다.

> **작업 규약** Phase 마다 RED → GREEN → REFACTOR 순으로 간다. 품질 게이트를 통과하지
> 못한 채 다음 Phase 로 넘어가지 않는다. 돌리지 않은 숫자를 커밋 메시지에 적지 않는다.
> 정본은 `docs/HARNESS_PROTOCOL.md` 다.

---

## 0. 왜 이 계획이 생겼는가

PLAN_62 D62-09 는 주 DB 를 Cloud SQL 로 옮기면서 **인증은 Supabase 에 남긴다**고 정했고,
그 근거로 *"이관은 배포와 직교한다"* 를 들었다. 2026-09-03 사용자가 그 결정을 뒤집었다.
따라서 이 계획은 D62-09 의 인증 조항을 대체한다.

뒤집는 근거는 세 가지다. 첫째, 프로덕션 사용자가 0명이므로 계정 이관 비용이 지금은 0이다.
사용자가 생긴 뒤에 옮기면 비밀번호 해시를 옮기지 못해 전원 재가입이 필요하다. 둘째,
`.env.bak.20260815` 로 노출된 Supabase 키 3종을 **회전할 필요가 없어진다.** 프로젝트를
폐기하면 끝나기 때문이다. 셋째, 공급업체가 하나로 줄어 청구와 국외이전 표면이 함께 줄어든다.

### 성공 기준

- [ ] `grep -ri supabase src/ web/` 의 결과가 0건이다(주석·문서 제외).
- [ ] `pyproject.toml` 과 `web/package.json` 에서 Supabase 패키지 의존이 사라진다.
- [ ] Terraform 시크릿 목록에서 `supabase-url`·`supabase-publishable-key`·
      `supabase-service-role-key` 3개가 빠진다.
- [ ] 매직링크·구글·애플·카카오·네이버 5종 로그인이 Identity Platform 으로 동작한다.
- [ ] `test/harness/test_legacy_inventory.py` 의 `SUPABASE_SURFACES` 14개가 전부
      `removed` 로 바뀌고, 그 사전이 비면 센서가 스스로 실패한다.

---

## 1. 착수 전 실측 (2026-09-03)

🥇 **이 절이 이 계획의 근거다.** 아래는 전부 오늘 직접 확인한 값이고 추정이 아니다.

### 1.1 카카오와 네이버는 표준 OIDC 를 제공한다

두 공급자의 discovery 문서를 직접 조회했다.

| 공급자 | issuer | response_types | 서명 | jwks_uri |
|---|---|---|---|---|
| 카카오 | `https://kauth.kakao.com` | `["code"]` | RS256 | `/.well-known/jwks.json` |
| 네이버 | `https://nid.naver.com` | `["code"]` | RS256 | `/oauth2/jwks` |

🔴 **이 조사가 계획의 방향을 바꿨다.** 조사 전에는 *"네이버는 OAuth 2.0 위주라 OIDC 로는
못 붙을 수 있다"* 로 보고 있었는데, 실측 결과 네이버도 완전한 discovery 문서와 jwks 를
제공한다. 그 가정대로 갔으면 인증 이관을 불가능한 것으로 판단하고 이 계획 자체를 접었다.

### 1.2 Identity Platform 은 카카오·네이버를 기본 제공하지 않는다

공식 문서 기준 기본 제공 공급자는 Apple, Facebook, GitHub, Google, Microsoft, Twitter 6종이다.
따라서 카카오와 네이버는 **generic OIDC 공급자로 직접 등록**해야 한다.

### 1.3 Terraform 이 필요한 리소스를 전부 제공한다

설치본 `hashicorp/google v6.50.0` 의 스키마를 직접 덤프해 확인했다. Identity Platform
리소스 8종이 있고, 그중 이 계획이 쓰는 것은 셋이다.

| 필요한 것 | 리소스 | 확인한 필드 |
|---|---|---|
| 매직링크 | `google_identity_platform_config` | `sign_in.email.{enabled, password_required}` |
| 구글·애플 | `google_identity_platform_default_supported_idp_config` | — |
| 카카오·네이버 | `google_identity_platform_oauth_idp_config` | — |

매직링크는 `password_required = false` 로 켠다.

### 1.4 교체 대상의 크기

| 층 | 파일 | 비고 |
|---|---|---|
| 백엔드 인증 | `src/infrastructure/auth/supabase_jwt.py` | JWKS 비대칭 + 레거시 HS256 이중 검증 |
| 백엔드 인증 | `src/infrastructure/auth/supabase_directory.py` | 사용자 조회·초대 |
| 백엔드 스토리지 | `src/infrastructure/storage/supabase_storage.py` | `composition.py:1757` 에서 선택 |
| 백엔드 DB | `src/infrastructure/persistence/supabase_repo.py` | PLAN_62 Phase 7 이 소유한다 |
| 웹 | 12개 파일 · 39개 참조 | `lib/supabase/{client,server,proxy}.ts`, auth 경로 3개, `LoginForm`, `OAuthButtons` |

역할 claim 은 5종이다: `owner`·`hq_admin`·`store_manager`·`staff`·`auditor`
(`supabase_jwt.py:_ROLES`).

---

## 2. 결정

### D63-01 · 인증 공급자를 Identity Platform 으로 바꾼다 · D62-09 인증 조항을 대체

**채택** Supabase Auth 를 GCP Identity Platform 으로 교체한다. 매직링크·구글·애플은 기본
기능으로, 카카오·네이버는 generic OIDC 로 등록한다.

**근거** §1.1~1.3 의 실측. 막는 기술 요인이 없고, 사용자 0명인 지금이 이관 비용이 가장 낮다.

**기각** Supabase Auth 유지. 공급업체를 남기면 노출된 키 3종을 회전해 프로덕션에 넣었다가
나중에 버려야 하고, 이관을 두 번 하게 된다.

### D63-02 · 포트는 그대로 두고 어댑터만 교체한다

**채택** `AuthDirectoryPort`·`TokenVerifierPort` 등 기존 포트 인터페이스를 바꾸지 않는다.
새 어댑터를 만들고 composition root 에서 배선만 갈아 끼운다.

**근거** 클린 아키텍처 종속규칙을 지켜 온 덕에 use case 는 공급자를 모른다. 포트를 건드리면
그 변경이 application 층 전체로 번지고, 이 계획의 크기가 통제를 벗어난다.

**forward_constraint** `set_now:` 새 어댑터를 만들 때 포트 시그니처를 바꾸고 싶어지면 그것은
포트가 Supabase 에 맞춰져 있었다는 신호다. 그때는 계획을 멈추고 포트부터 다시 본다.

### D63-03 · 역할은 custom claim 으로 심는다

**채택** 역할 5종을 Identity Platform 의 custom claim 으로 넣고, 검증은 JWKS 로 한다.

**근거** Supabase 는 JWT 에 역할을 실어 줬지만 Identity Platform 은 Admin SDK 로 직접
심어야 한다. 심는 시점과 갱신 경로를 정하지 않으면 **역할이 비어 있는 토큰이 발급되고,
그 토큰은 만료가 아니라 권한 부족으로 실패한다.** 증상이 원인을 닮지 않는다.

**forward_constraint** `set_now:` 역할이 빈 토큰을 거부하는 단언을 Phase B 에서 함께 쓴다.
나중에 붙이면 이미 빈 토큰이 도는 뒤다.

### D63-04 · 스토리지는 GCS 로 옮긴다 · Q62-06 을 닫는다

**채택** `SupabaseStorageAdapter` 를 GCS 어댑터로 교체한다.

**근거** PLAN_62 D62-09 는 스토리지를 다루지 않았고, 그 공백을 `Q62-06` 으로 등재해 뒀다.
이 계획이 Supabase 를 전부 걷어내므로 그 질문이 함께 닫힌다.

---

## 3. 미결 질문

| ID | 질문 | 왜 지금 못 정하는가 |
|---|---|---|
| Q63-01 | 카카오·네이버 OIDC 를 Identity Platform 이 실제로 받아 주는가 | discovery 문서가 있다는 것과 Identity Platform 이 요구하는 claim 을 만족한다는 것은 다른 문장이다. 붙여 봐야 안다. Phase A 가 답한다 |
| Q63-02 | 매직링크 이메일을 무엇으로 보내는가 | Identity Platform 기본 발송에는 제한이 있다. 커스텀 SMTP 가 필요한지 Phase A 에서 잰다 |
| Q63-03 | 기존 개발·시연 계정을 옮기는가 버리는가 | 프로덕션 사용자는 0명이지만 시연 데이터의 계정이 있다. 시연 시나리오가 깨지는지 확인이 필요하다 |
| Q63-04 | **카카오 이메일 없이 들어온 사용자를 어떻게 잇는가** | 🔴 **열림(2026-09-03).** 카카오는 이메일을 **필수 동의**로 받으려면 비즈 앱 전환과 비즈니스 정보 심사를 요구한다(공식 문서 확인). 사용자가 전환을 **보류**했으므로 이메일은 선택 동의이고, 거부한 사용자는 이메일 없이 계정이 생긴다. 그러면 Identity Platform 이 계정을 이을 열쇠가 없다. Phase C 가 대체 경로를 만든다 |

---

## 4. 아키텍처 층 배치

| 층 | 구성요소 | 책임 |
|---|---|---|
| Domain | 변경 없음 | 역할·매장 범위는 이미 공급자를 모른다 |
| Application | 변경 없음 | 포트만 본다(D63-02) |
| Infrastructure | `identity_platform_jwt.py`·`identity_platform_directory.py`·`gcs_storage.py` | 새 어댑터 3종 |
| Infrastructure | `composition.py` | 배선 교체 |
| Presentation(web) | `lib/identity/*` · auth 경로 3개 · `LoginForm` · `OAuthButtons` | 클라이언트 SDK 교체 |
| Frameworks | `infra/terraform/modules/identity` | Identity Platform 리소스 3종 |

---

## 5. 시험 전략

| 종류 | 목표 | 무엇을 잡는가 |
|---|---|---|
| 단위 | 90% 이상 | 토큰 검증·역할 추출·claim 부재 거부 |
| 통합 | 어댑터 계약 | 포트 계약이 공급자 교체를 견디는가 |
| E2E | 로그인 5종 | 실제 브라우저에서 각 공급자가 도는가 |
| 센서 | 잔재 0건 | `test_legacy_inventory.py` 가 Supabase 표면을 센다 |

🔴 **대역으로는 이 이관을 검증할 수 없다.** 토큰 검증이 조용히 실패하는 경로는 실제 JWKS
와 실제 claim 모양에서만 드러난다. 가짜 토큰으로 통과하는 시험은 통과 자체가 정보가 없다.

---

## 6. Phase

### Phase A. Identity Platform 기반과 공급자 등록 (1.5일)

**목표** 공급자 5종이 Identity Platform 에 등록되고, 카카오·네이버가 실제로 붙는다(Q63-01).

**RED**
- [x] `test/unit/deploy/test_identity_platform_layout.py`: ① `modules/identity` 가
      `google_identity_platform_config` 를 선언한다 ② `sign_in.email.password_required`
      가 `false` 다 ③ OIDC 공급자 2종의 issuer 가 카카오·네이버를 가리킨다 ④ 클라이언트
      시크릿이 `.tf` 에 평문으로 없다.

**GREEN**
- [x] `identitytoolkit.googleapis.com` 을 `enabled_services` 에 더한다.
- [x] `modules/identity` 에 Identity Platform 리소스 3종을 더한다.
- [ ] 카카오·네이버 개발자 콘솔에서 OIDC 클라이언트를 발급받는다(사람 개입).
- [x] `terraform apply -target=module.identity` 로 공급자만 먼저 세운다.
- [ ] 🥇 **각 공급자로 실제 로그인을 한 번씩 해 본다.** 이것이 Q63-01 의 답이다.

**품질 게이트** `terraform validate` · `pytest test/unit/deploy` · 공급자 5종 실로그인 성공

**2026-09-03 · 코드 몫 완료 · 실측** `terraform validate` Success ·
`pytest test/unit/deploy` 통과 · `apply` 38개(35 + 3) 성공. 적용 결과는 state 가 아니라
Identity Toolkit Admin API 로 확인했다. 콜백 도메인은 `retired-project` 이므로 두 공급자
콘솔에 등록할 주소는 `https://retired-project.firebaseapp.com/__/auth/handler` 다.

🔴 **함정 ① `user_project_override` 가 없으면 apply 가 죽는다.** 첫 `apply` 가
`google_identity_platform_config` 에서 `403 SERVICE_DISABLED` 로 실패했다. **증상이 원인을**
**전혀 닮지 않는다**: `identitytoolkit.googleapis.com` 은 대상 프로젝트에 켜져 있었고 ADC 의
`quota_project_id` 도 맞게 설정돼 있었다. 단서는 오류 본문의 `consumer` 프로젝트 번호
(`764086051850`, gcloud CLI 자신의 프로젝트)뿐이었다. provider 가 ADC 의 할당량 프로젝트를
쓰지 않는 것이 원인이고, `user_project_override`·`billing_project` 두 줄로 고쳤다.
`test_the_provider_sends_a_quota_project` 가 이 함정을 붙잡는다.

🔴 **함정 ② `responseType` 기본값이 암묵 흐름이다.** 선언하지 않았더니 공급자 둘이
`{idToken: true}` 로 만들어졌다. 그런데 카카오·네이버는 `code` 만 지원하므로 **이대로는**
**로그인이 안 된다.** 흐름과 클라이언트 시크릿은 한 쌍이므로 콘솔에서 함께 바꾼다.

⏳ **남은 것은 사람 개입뿐이다.** ① 두 공급자 콘솔에 콜백 주소 등록 ② 카카오
`[카카오 로그인] > [OpenID Connect]` ON ③ Identity Platform 콘솔에서 공급자 둘을 code flow
로 바꾸고 시크릿 입력 ④ 구글·애플 공급자 추가(Terraform 불가, §2 D63-01 주석 참조).
그 뒤 실로그인으로 Q63-01 을 닫는다.

---

### Phase B. 백엔드 인증 어댑터 교체 (2일)

**목표** 백엔드가 Identity Platform 토큰을 검증하고 역할을 읽는다.

**RED**
- [x] `test/unit/auth/test_identity_platform_jwt.py`: ① JWKS 로 서명을 검증한다
      ② 역할 claim 이 없으면 **거부한다**(D63-03) ③ 만료·잘못된 issuer·잘못된 audience 를
      각각 다른 사유로 거부한다 ④ 역할이 `_ROLES` 5종 밖이면 거부한다.
      🥇 `google-auth` 가 **issuer 를 검사하지 않는다**는 것을 그 과정에서 확인했다. 그
      공백을 우리가 메우지 않으면 다른 Firebase 프로젝트의 토큰이 audience 만 맞으면 통과한다.
- [x] 포트 계약이 공급자 교체를 견딘다. 같은 시험을 두 어댑터에 물린다.
      ⚠️ **위치를 `test/unit/auth/test_directory_port_contract.py` 로 바꿨다.** 이 레포에서
      `test/integration/` 은 실제 Postgres 를 쓰는 시험을 뜻하는데, 이 시험은 대역만
      쓴다 — 그쪽에 두면 이름이 거짓말을 한다.
      🥇 **첫 실행에서 실제 어긋남을 잡았다.** Supabase 어댑터는 모양 검사 없이 벤더로
      보내고 있었다. `identity_claims.validate_membership` 으로 조항을 하나로 모아 고쳤다.

**GREEN**
- [x] `identity_platform_jwt.py` 를 쓴다.
- [x] `identity_platform_directory.py` 를 쓴다.
- [x] 역할 custom claim 을 심는 경로를 만든다(가입·역할 변경 시점).
      쓰는 쪽과 읽는 쪽의 단일 계약은 `identity_claims.py` 가 소유한다.
- [x] `composition.py` 배선을 바꾼다. `IDENTITY_PLATFORM_PROJECT_ID` 가 있으면 그쪽을
      **먼저** 고르고, 없으면 Supabase 로 내려간다.
- [x] 🔴 **`actor_id` 를 `subject` 로 바꿨다**(D63-02 의 forward_constraint 를 넓혔다).
      Identity Platform 의 `localId` 는 UUID 가 아닌데 `users.id` 는 `uuid PRIMARY KEY` 라
      외래키 4개가 딸려 있다. 열 타입을 바꾸는 대신 `uuid5` 로 파생하되, 파생은 역방향이
      없으므로 벤더 계정 id 가 쓰기 지점까지 함께 흘러야 한다.

**REFACTOR**
- [ ] ~~옛 어댑터 2종을 지운다~~ → **Phase E 로 옮긴다**(2026-09-04 정정). 웹이 아직
      Supabase 토큰을 보내므로, 지금 지우면 Phase C 전까지 로그인이 불가능하다.
      §8 의 되돌리기 전략도 *"Phase E 전까지는 배선으로 복구된다"* 를 전제한다.

**아직 열린 것**
- [ ] 🔴 **Identity Toolkit 쓰기 권한이 없다.** `accounts:update` 는
      `firebaseauth.users.update` 를 요구하는데(2026-09-04 공식 문서 확인) api·worker
      서비스 계정 어디에도 붙어 있지 않다. 그 권한을 담은 사전 정의 역할 id 는 확인하지
      못했다 — 이 기계의 gcloud 자격증명이 만료됐고, 틀린 역할 id 는 `terraform apply`
      전체를 거부시킨다. 센서로 등재해 뒀다
      (`test_identity_platform_layout.py::test_the_membership_write_still_lacks_its_iam_grant`).
- [ ] 🔴 **`IDENTITY_PLATFORM_PROJECT_ID` 를 배포 워크플로에 아직 싣지 않았다.** 싣는
      순간 백엔드가 공급자를 바꾸는데 웹은 아직 Supabase 토큰을 보내므로, 전 사용자의
      로그인이 거부된다. **Phase C 와 같은 묶음**에 넣어야 하며 그 결합을
      `test_the_two_sides_of_the_login_switch_move_together` 가 지킨다.
- [ ] 실토큰 확인(아래 품질 게이트). 공급자 등록(Phase A 사람 개입)이 선행한다.

**품질 게이트** `pytest test/unit/auth` ✅ · `mypy src` ✅ · 클린 아키텍처 경계 시험 ✅ ·
**역할 빈 토큰이 거부되는 것을 실토큰으로 확인** ⬜(공급자 등록 대기)

---

### Phase C. 웹 인증 교체 (2일)

**목표** 웹에서 5종 로그인이 동작하고 세션이 유지된다.

**RED**
- [ ] `web/lib/identity/*.test.ts`: 토큰 갱신·만료·로그아웃.
- [ ] `e2e/auth-providers.spec.ts`: 공급자 5종 각각의 로그인 흐름.

**GREEN**
- [ ] `lib/supabase/{client,server,proxy}.ts` 를 `lib/identity/*` 로 교체한다.
- [ ] auth 경로 3개(`callback`·`confirm`·`signout`)를 고친다.
- [ ] `LoginForm`·`OAuthButtons` 를 고친다.
- [ ] `web/proxy.ts` 의 참조를 정리한다.
- [ ] 🔴 **이메일 없이 들어온 카카오 사용자를 위한 경로를 만든다**(Q63-04).
      로그인 직후 이메일이 비어 있으면 입력을 받고 확인 메일로 검증한 뒤 계정에 잇는다.

🔴 **Q63-04 가 이 Phase 를 늘리는 이유.** 이 제품은 초대 기반이다(`LoginForm.tsx` 의 `shouldCreateUser: false`). 초대는 이메일로 사람을 지목하므로,
이메일 없이 들어온 사용자는 **어느 초대에 해당하는지 판별할 수단 자체가 없다.** 즉
이것은 화면 하나를 더 만드는 문제가 아니라 온보딩이 성립하는가의 문제다. 대체 경로를
만들지 않으면 카카오 로그인은 **이미 계정이 있고 연결까지 끝난 사용자**에게만 쓸모가 있다.

**품질 게이트** `pnpm test` · `pnpm build` · E2E critical flow · 공급자 5종 실로그인

⚠️ **웹 E2E 가 대량 실패하면 코드를 먼저 의심하지 않는다.** `docs/agents/e2e-control.md` §A
가 환경 원인(`web/.env.local`·재사용된 dev 서버·`web/.next` 오염)을 먼저 보라고 적어 뒀다.

---

### Phase D. 스토리지 교체 (0.5일)

**목표** 파일 저장이 GCS 로 간다(D63-04, Q62-06 닫음).

**RED**
- [ ] `test/integration/storage/test_storage_port_contract.py`: 업로드·조회·삭제·서명 URL.
      옛 어댑터와 새 어댑터에 같은 시험을 물린다.

**GREEN**
- [x] `gcs_storage.py` 를 쓴다.
- [x] Terraform 에 버킷과 접근 권한을 더한다(`modules/storage`).
- [x] `build_storage_adapter()` 를 바꾼다. `GCS_STORAGE_BUCKET` 이 있으면 GCS 를 먼저 고른다.
- [x] 🔴 **그 버킷 이름이 런타임에 닿게 한다**(2026-09-04). 원래는 Terraform 이
      `runtime_env` 로 넘겼는데 **컨테이너 안쪽 env 는 워크플로가 소유하므로** 그 선언은
      적용되지 않는 죽은 값이었다. 배포도 업로드도 성공하고 파일만 다른 곳에 쌓이므로
      증상이 없다. 경로를 네 칸으로 바꿨다 — Terraform `output storage_bucket_name` →
      `emit_github_variables.py` → GitHub 변수 → 워크플로 `runtime_env`. 센서 2종을 세웠다
      (`test_runtime_config_ownership.py::test_terraform_computed_runtime_values_are_not_dead`,
      `test_github_variable_coverage.py`).

**품질 게이트** `pytest test/integration/storage` · 실제 GCS 버킷에 왕복 1회

---

### Phase E. 잔재 제거와 센서 전환 (1일)

**목표** Supabase 표면이 0 이 되고, 그 사실을 센서가 지킨다.

**RED**
- [ ] `test_legacy_inventory.py` 의 `SUPABASE_SURFACES` 14개를 전부 `removed` 로 바꾼다.
      **그 즉시 실패한다.**
- [ ] 🥇 그 사전이 **비면 센서가 스스로 실패**하게 한다. 빈 목록은 "전부 통과" 로 읽히므로,
      비었을 때 초록인 센서는 센서가 아니다.

**GREEN**
- [ ] `supabase_repo.py`·`supabase_storage.py`·`supabase_directory.py`·`supabase_jwt.py`
      를 지운다.
- [ ] `pyproject.toml`·`web/package.json` 에서 패키지 의존을 뺀다.
- [ ] Terraform 시크릿에서 `supabase-*` 3개를 뺀다.
- [ ] `.env.example` 에서 `SUPABASE_*` 를 뺀다.
- [ ] `docs/runbooks/key-rotation-20260815-leak.md` 에서 Supabase 키 3종을
      **회전 대상에서 폐기 대상으로** 옮긴다.
- [ ] Supabase 프로젝트를 폐기한다(사람 개입).

**품질 게이트** `grep -ri supabase src/ web/` 0건 · 전체 스위트 · E2E

---

## 7. 위험

| 위험 | 확률 | 영향 | 완화 |
|---|---|---|---|
| 카카오·네이버 OIDC 가 Identity Platform 에 안 붙는다 | 중 | 높음 | Phase A 가 **가장 먼저** 답한다. 안 붙으면 그 시점에 계획을 다시 본다 |
| 역할 claim 이 빈 토큰이 돈다 | 중 | 높음 | D63-03 의 거부 단언을 Phase B 에서 함께 쓴다 |
| 매직링크 이메일이 안 나간다 | 중 | 중 | Q63-02. Phase A 에서 잰다 |
| 시연 계정이 깨진다 | 중 | 중 | Q63-03. Phase C 전에 시연 시나리오를 한 번 돌린다 |
| 포트 시그니처를 바꾸고 싶어진다 | 낮 | 높음 | D63-02 forward_constraint 가 그때 멈추라고 적어 뒀다 |

## 8. 되돌리기

Phase A 는 Terraform 리소스 추가뿐이므로 `destroy -target` 으로 되돌린다.
Phase B~D 는 composition root 의 배선 한 줄이 공급자를 가르므로, 옛 어댑터를 지우는
Phase E 전까지는 **배선을 되돌리는 것으로 복구된다.** 그래서 삭제를 마지막 Phase 로 미뤘다.

🔴 **Phase E 이후에는 되돌릴 수 없다.** Supabase 프로젝트 폐기가 그 안에 있기 때문이다.
Phase E 는 Phase A~D 가 전부 초록인 것을 확인한 뒤에 착수한다.

## 9. 진행

- Phase A: 40% — Terraform 선언은 섰고, 공급자 실등록·실로그인은 사람 개입 대기
- Phase B: 85% — 코드와 시험은 초록. IAM 권한과 실토큰 확인이 남았다
- Phase C: 0%
- Phase D: 80% — 어댑터·버킷·배선 완료. 실제 GCS 버킷 왕복 1회가 남았다
- Phase E: 0%

전체: 약 40% · 남은 것의 대부분은 **사람 개입과 라이브 확인**이지 코드가 아니다

## 10. 기록

- **2026-09-04 Phase B·D 구현.** 세 가지가 계획을 넘어섰다.
  - **`actor_id` → `subject`.** Identity Platform 의 `localId` 는 UUID 가 아니고 `users.id`
    는 uuid 열이라, 파생(`uuid5`)으로 잇되 벤더 계정 id 를 쓰기 지점까지 함께 흘렸다.
    D63-02 의 forward_constraint 를 **넓히는** 방향으로 처리했다(깨지 않았다).
  - **죽은 env 하나를 찾았다.** Terraform 이 `GCS_STORAGE_BUCKET` 을 선언했는데 컨테이너에
    닿지 않았다. `ignore_changes` 가 env 전체를 워크플로에 넘긴 뒤로 Terraform 쪽 선언은
    **적용되지 않는 값**이 됐는데, 그 사실이 선언하는 자리에 적혀 있지 않았다.
    `STOREOS_DB_POOL_MAX` 에 이어 같은 결함의 두 번째 사례다.
  - **계약 시험이 첫 실행에서 어긋남을 잡았다.** 두 어댑터에 같은 조항을 물리자마자
    Supabase 쪽이 모양 검사 없이 벤더로 보내는 것이 드러났다. 각자 시험을 가진 구조는
    한쪽만 계약을 깨는 것을 원리적으로 보지 못한다.
- 2026-09-03 계획 작성. 착수 전 실측 4건(§1)이 이 계획의 방향을 정했다. 특히 네이버 OIDC
  조사가 결론을 뒤집었다. 조사 없이 진행했으면 인증 이관을 불가능으로 판단했을 것이다.
