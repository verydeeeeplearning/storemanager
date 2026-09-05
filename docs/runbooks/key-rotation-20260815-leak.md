# 키 회전 런북 · `.env.bak.20260815` 노출 대응

> **작성** 2026-09-03 · **근거** PLAN_62 D62-08 · `test/security/test_no_secret_files_tracked.py`
> **상태** A 묶음(외부 서비스 키 12개) 완료 · B·C·E 잔여. 이 문서의 체크박스가 곧 진행 상황이다.
> **A 완료 근거** 2026-09-05 사용자 확인. 재발급뿐 아니라 **옛 키로 호출이 거부되는 것까지**
> 확인했다(아래 §검증이 요구하는 문장이다).

## 왜 지금인가

`.env.bak.20260815` 가 커밋 `461b1ae` 로 추적 파일에 들어갔고 `origin/main` 에 올라가 있다.
따라서 그 파일이 담은 값은 **이미 공개된 것으로 취급해야 한다.** 파일을 지우는 것으로는
해결되지 않는다. git 히스토리가 그대로 보관하기 때문이다. 실제 대응은 **폐기와 재발급**
하나뿐이다.

🔴 **회전을 끝내기 전에 Secret Manager 에 값을 넣지 않는다.** 넣으면 노출된 자격증명을
프로덕션에 심는 것이 된다. Terraform 이 만드는 시크릿 22개 중 15개가 이 파일에 대응 값을
가진다(2026-09-03 실측).

## A. 외부 서비스에서 폐기하고 재발급한다

각 서비스 콘솔에서 **기존 키를 먼저 폐기**하고 새로 발급한다. 순서가 반대이면 폐기를
잊는다.

- [x] `OPENAI_API_KEY` — platform.openai.com → API keys → Revoke → Create
- [x] `DEEPSEEK_API_KEY` — platform.deepseek.com → API keys
- [x] `TAVILY_API_KEY` — app.tavily.com
- [x] `LANGSMITH_API_KEY` — smith.langchain.com → Settings → API keys
- [x] `SUPABASE_SERVICE_ROLE_KEY` — 🔴 **가장 위험하다.** 이 키는 RLS 를 우회하므로 모든
      매장의 데이터를 읽을 수 있다. Supabase 대시보드 → Settings → API → 키 회전
- [x] `SUPABASE_SECRET_KEY` — 위와 같은 화면
- [x] `CODEF_ACCESS_TOKEN` — codef.io 개발자 콘솔
- [x] `TOSSPLACE_ACCESS_TOKEN` — 토스플레이스 파트너 콘솔
- [x] `BIZINFO_CRTFC_KEY` — 기업마당(bizinfo.go.kr) 오픈API 인증키
- [x] `DATA_GO_KR_API_KEY` — 공공데이터포털 마이페이지 → 인증키 재발급
- [x] `NTS_SERVICE_KEY` — 공공데이터포털(국세청 사업자등록 API)
- [x] `DISCORD_WEBHOOK_URL` — 채널 설정 → 연동 → 웹후크 **삭제 후 재생성**.
      URL 자체가 인증 수단이므로 URL 이 곧 비밀이다.

## B. 직접 새로 만든다

외부 발급처가 없다. 새 난수를 만들어 넣는다. 예를 들어
`python -c "import secrets; print(secrets.token_urlsafe(48))"` 로 만든다.

🔒 **남은 항목이 정말 살아 있는지 확인했다 (2026-09-05 실측).** `TICK_SHARED_SECRET` 이
회전 대상이 아니라 폐기 대상으로 밝혀졌으므로, 나머지에도 같은 질문을 던졌다. B·C 의
남은 여섯은 **전부 살아 있다** — `src/` 가 읽고 배포 설정에도 들어 있다. 즉 이 목록은
더 줄지 않는다.

| 키 | `src/` 읽는 파일 | 배포 설정 |
|---|---|---|
| `OUTBOX_DISPATCH_HMAC_KEY` | 1 | 3 |
| `TOOL_RECEIPT_HMAC_KEY` | 1 | 3 |
| `STOREOS_SCOPED_CREDENTIALS_JSON` | 2 | 3 |
| `STOREOS_APP_DSN` | 2 | 5 |
| `KP_DATABASE_URL` | 1 | 7 |
| `KP_APP_DATABASE_URL` | 1 | 6 |

- [ ] `OUTBOX_DISPATCH_HMAC_KEY`
- [ ] `TOOL_RECEIPT_HMAC_KEY`
- [ ] `TICK_SHARED_SECRET` — ✅ **확인했다(2026-09-05 실측): prod 는 이 키를 읽지 않는다.**
      세 자리가 같은 말을 한다. 배포 워크플로가 `TICK_AUTH_MODE=google_oidc` 를 주고
      (`backend-deploy.yml:664`), Terraform 도 같은 값을 선언하며
      (`infra/terraform/envs/prod/variables.tf:144`), 배포 센서는 이 키가 워크플로에
      **없어야** 한다고 단언한다(`test_backend_deploy_workflow.py`).
      `build_tick_auth_secret()` 은 `shared_secret` 모드에서만 이 값을 읽는다.
      → 따라서 **회전 대상이 아니라 폐기 대상**이다. 새 값을 만들 필요가 없고, 남은 일은
      로컬 `.env` 와 옛 저장소에서 값을 지우는 것뿐이다. 🔒 dev 에서 `shared_secret` 모드로
      돌리는 사람이 있다면 그 기계에서는 새로 만들어야 한다.
- [ ] `STOREOS_SCOPED_CREDENTIALS_JSON` — 안에 담긴 개별 자격증명을 각각 회전한다.

⚠️ HMAC 키를 바꾸면 **그 키로 서명된 기존 영수증과 발송 기록이 검증에 실패한다.** 전환
시점에 미검증 항목이 남지 않는지 확인한다.

## C. DB 자격증명 — 이전과 함께 해결된다

- [ ] `STOREOS_APP_DSN` — 새 Cloud SQL 인스턴스를 만들면 자격증명이 새로 생기므로 별도
      회전이 필요 없다. 다만 **구 Supabase DB 의 암호도 함께 바꾼다.** 이전이 끝날 때까지
      구 DB 가 살아 있고, 그 자격증명은 노출돼 있다.
- [ ] `KP_DATABASE_URL` · `KP_APP_DATABASE_URL` — 지식 플레인 DB. GCE 자체 호스팅으로
      새로 세우므로 위와 같다.

## D. 회전하지 않는다 — 공개하도록 설계된 값

확인만 하고 넘어간다. 이것들을 회전 목록에 넣으면 시간을 잃고, 정작 A 를 놓친다.

| 값 | 회전하지 않는 이유 |
|---|---|
| `SUPABASE_ANON_KEY` · `SUPABASE_PUBLISHABLE_KEY` | 클라이언트 번들에 들어가도록 설계됐다. 권한은 RLS 가 통제한다 |
| `NEXT_PUBLIC_*` · `EXPO_PUBLIC_*` | 접두사 자체가 공개를 뜻한다 |
| `SUPABASE_URL` | 엔드포인트 주소다 |
| `LAB01_TRUSTED_REVIEWER_KEYS_JSON` | Ed25519 **공개** 검증 키다. 🔒 그리고 이 값은 코딩 에이전트가 바꾸지 않는다 |
| `POS_SECRET_REFS_JSON` · `SANDBOX_ALLOWED_SECRET_REFS_JSON` · `SANDBOX_CONTROL_CREDENTIAL_REF` | 시크릿의 **이름**을 가리키는 참조이고 값이 아니다 |

## E. 회전이 끝난 뒤

- [ ] Terraform 시크릿 22개에 새 값을 넣는다. 🔒 `google_secret_manager_secret_version` 을
      **선언하지 않는다.** 선언하면 값이 Terraform state 에 평문으로 남는다.
      `gcloud secrets versions add` 로 사람이 넣는다.
- [x] `test/security/test_no_secret_files_tracked.py` 의 `_KNOWN_TRACKED` 에서
      `.env.bak.20260815` 예외를 지운다. **그 즉시 빨개진다.**
- [x] `git rm --cached .env.bak.20260815` 로 추적을 끊는다(커밋 `d2ad1faf`).
      ⚠️ 이것만으로는 히스토리가 지워지지 않는다. 위의 A~C 를 끝내지 않은 채 이 단계만
      하면 **해결한 것처럼 보이지만 값은 그대로 살아 있다.**
- [ ] 히스토리에서 지울지 결정한다. `git filter-repo` 는 모든 커밋 해시를 바꾸므로 협업
      중이면 대가가 크다. 회전을 끝냈다면 히스토리에 남은 값은 이미 쓸모없는 값이다.

## 검증

회전이 실제로 됐는지는 **옛 키로 호출이 거부되는 것**으로 확인한다. 새 키가 동작하는
것은 옛 키가 죽었다는 증거가 아니다. 둘은 다른 문장이다.

### 확인 기록

| 날짜 | 대상 | 확인한 사람 | 결과 |
|---|---|---|---|
| 2026-09-05 | A 묶음 12개 | 사용자 | 옛 키로 호출 시 거부됨 |

🔴 **B·C 는 아직 확인 대상이 아니다.** B 는 직접 생성하는 값이라 콘솔 폐기 개념이 없고,
C 는 새 Cloud SQL 인스턴스 생성과 함께 해결되므로 GCP 이전에 묶여 있다.

🔒 이 표가 비어 있으면 위 체크박스는 *"재발급했다"* 까지만 뜻한다. 재발급과 거부 확인은
다른 문장이므로, 확인 없이 체크만 채우면 이 런북은 자기신고가 된다.
