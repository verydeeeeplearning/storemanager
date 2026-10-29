> 2026-10-29 정리: 종료 고객과 폐쇄 환경의 식별정보를 제거했습니다. 아래 내용은 작성 당시의 기록입니다.

# `web/` 프런트엔드 감사 보고서

기준 커밋 `258cd250` · 브랜치 `종료된 시연 브랜치` · 작업 트리 clean · 감사일 2026-09-03

---

# A. Supabase 결합 전수

## A-1. 핵심 사실: 웹의 Supabase 결합은 인증 전용이다

| 항목 | 정확한 수 | 산출 명령 |
|---|---|---|
| `@supabase/*` 를 import 하는 소스 파일 | **6개** | `git grep -l -E "@supabase/(ssr|supabase-js)" -- web/` (결과 7개 중 package.json 제외) |
| `supabase` 를 언급하는 추적 파일 전체 | **18개** | `git grep -l -i "supabase" -- web/` |
| 마이그레이션 대상(테스트·package.json·.env.example 제외) | **14개** | A-7 의 명령 |
| 그중 실제 코드를 담은 파일 | **11개** (3개는 주석만) | A-7 |
| `supabase.auth.*` 호출 지점 | **11곳** (6개 파일, 8개 메서드) | `git grep -n -E "supabase\.auth\.[a-zA-Z]+" -- web/` |
| Supabase Storage 사용 | **0곳** | `git grep -n -E "\.storage\b|storage\.from\(|createSignedUrl|getPublicUrl" -- web/` → 매치 없음 |
| Supabase DB 질의 | **0곳** | `git grep -n -E "supabase\.(from|rpc|channel|storage)" -- web/` → 매치 없음 |
| Supabase Realtime | **0곳** | 같은 명령 |

데이터는 전부 자체 BFF(`web/app/api/**`)를 거쳐 FastAPI 로 간다.
따라서 **GCS 이관에서 웹이 할 일은 없고, Identity Platform 이관만이 웹의 작업이다.**

## A-2. `@supabase/*` 를 import 하는 파일의 실제 경로 (6개)

산출 명령:

    git grep -l -E "@supabase/(ssr|supabase-js)" -- web/

출력 7줄 중 `web/package.json` 을 제외한 소스 파일은 다음 6개다.

1. `web/app/auth/confirm/route.ts`
2. `web/components/OAuthButtons.tsx`
3. `web/lib/oauth-providers.ts`
4. `web/lib/supabase/client.ts`
5. `web/lib/supabase/proxy.ts`
6. `web/lib/supabase/server.ts`

## A-3. `supabase` 를 언급하는 추적 파일 전체 (18개)

산출 명령:

    git grep -l -i "supabase" -- web/
    git grep -i -c "supabase" -- web/    # 파일별 줄 수

| 파일 | 언급 줄 수 |
|---|---|
| `web/.env.example` | 8 |
| `web/app/auth/callback/route.ts` | 5 |
| `web/app/auth/confirm/route.ts` | 5 |
| `web/app/auth/signout/route.ts` | 5 |
| `web/components/LoginForm.tsx` | 4 |
| `web/components/OAuthButtons.tsx` | 7 |
| `web/lib/auth.ts` | 9 |
| `web/lib/e2e-mock.test.mjs` | 1 |
| `web/lib/oauth-providers.ts` | 13 |
| `web/lib/onboarding-bootstrap.test.ts` | 4 |
| `web/lib/onboarding-bootstrap.ts` | 1 |
| `web/lib/operation-session.ts` | 1 |
| `web/lib/shell-identity.ts` | 1 |
| `web/lib/supabase/client.ts` | 6 |
| `web/lib/supabase/proxy.ts` | 5 |
| `web/lib/supabase/server.ts` | 6 |
| `web/package.json` | 2 |
| `web/proxy.ts` | 1 |

## A-4. `NEXT_PUBLIC_SUPABASE_*` 를 읽는 자리 (파일:줄)

산출 명령:

    git grep -n "NEXT_PUBLIC_SUPABASE_URL" -- web/               # 6줄 출력
    git grep -n "NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY" -- web/   # 6줄 출력

각 변수마다 출력 6줄 중 1줄은 `.env.example` 의 정의다.
따라서 **process.env 로 실제로 읽는 자리는 각각 5곳이고 파일은 3개뿐이다.**

### `NEXT_PUBLIC_SUPABASE_URL` (6줄)

| 파일:줄 | 내용 |
|---|---|
| `web/.env.example:27` | `NEXT_PUBLIC_SUPABASE_URL=` (정의) |
| `web/lib/supabase/client.ts:4` | `return Boolean(process.env.NEXT_PUBLIC_SUPABASE_URL && process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY);` |
| `web/lib/supabase/client.ts:8` | `const url = process.env.NEXT_PUBLIC_SUPABASE_URL;` |
| `web/lib/supabase/proxy.ts:17` | `const url = process.env.NEXT_PUBLIC_SUPABASE_URL;` |
| `web/lib/supabase/server.ts:5` | `return Boolean(process.env.NEXT_PUBLIC_SUPABASE_URL && ...);` |
| `web/lib/supabase/server.ts:9` | `const url = process.env.NEXT_PUBLIC_SUPABASE_URL;` |

### `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` (6줄)

| 파일:줄 | 내용 |
|---|---|
| `web/.env.example:28` | `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=` (정의) |
| `web/lib/supabase/client.ts:4` | 존재 확인 (URL 과 같은 줄) |
| `web/lib/supabase/client.ts:9` | `const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;` |
| `web/lib/supabase/proxy.ts:18` | `const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;` |
| `web/lib/supabase/server.ts:5` | 존재 확인 (URL 과 같은 줄) |
| `web/lib/supabase/server.ts:10` | `const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;` |

**세 파일이 어댑터 층 전체이고 이관의 축이다.**

## A-5. 인증이 Supabase 에 묶인 자리 (11곳, 6개 파일, 8개 메서드)

산출 명령:

    git grep -n -E "supabase\.auth\.[a-zA-Z]+" -- web/
    git grep -oh -E "supabase\.auth\.[a-zA-Z]+" -- web/ | sort | uniq -c | sort -rn

| 파일:줄 | 호출 | Identity Platform 대응 |
|---|---|---|
| `web/lib/supabase/proxy.ts:33` | `getClaims()` | 세션 쿠키·ID 토큰 검증 |
| `web/lib/auth.ts:37` | `getClaims()` | 같음 |
| `web/lib/auth.ts:41` | `getSession()` | 백엔드 전달용 토큰 확보 |
| `web/lib/auth.ts:54` | `getClaims()` | 같음 |
| `web/lib/auth.ts:63` | `getSession()` | 같음 |
| `web/app/auth/callback/route.ts:31` | `exchangeCodeForSession()` | OAuth 코드 교환 |
| `web/app/auth/callback/route.ts:52` | `refreshSession()` | custom claims 갱신 |
| `web/app/auth/confirm/route.ts:10` | `verifyOtp()` | 이메일 링크 확인 |
| `web/app/auth/signout/route.ts:20` | `signOut()` | 세션 쿠키 폐기 |
| `web/components/LoginForm.tsx:29` | `signInWithOtp()` | 매직링크 발송 |
| `web/components/OAuthButtons.tsx:42` | `signInWithOAuth()` | OAuth 시작 |

메서드별 횟수: getClaims 3회, getSession 2회, 나머지 6개 메서드가 각 1회다.

**claim 구조 의존이 하나 더 있다.** `web/lib/auth.ts:57-60` 이
`claims.app_metadata.tenant_id` 와 `claims.app_metadata.role` 을 읽는다.
Identity Platform 에서는 이 값이 custom claims 로 가고 경로 이름이 달라지므로 함께 고쳐야 한다.
같은 파일 `:39` 의 `claims.sub` 는 양쪽 모두 sub 이라 그대로 둘 수 있다.

## A-6. 스토리지: 웹에는 결합이 없다

산출 명령과 결과:

    git grep -n -E "\.storage\b|storage\.from\(|createSignedUrl|getPublicUrl" -- web/   # 매치 0건
    git grep -n -E "supabase\.(from|rpc|channel|storage)" -- web/                        # 매치 0건
    git grep -n -E "type=.file.|new FormData|multipart/form-data" -- web/                # 1건

파일 입력은 전체에서 한 곳뿐이며 Supabase 를 지나지 않는다.

- `web/components/ManualCheckSubmit.tsx:103` 의 file 입력
  → 같은 파일 `:45-58` 에서 base64 JSON 인코딩
  → `POST /api/manual-checks` → 자체 BFF → FastAPI

`SupabaseStorageAdapter` 는 백엔드에 있다: `src/infrastructure/storage/supabase_storage.py:19`.
`src/` 에서 supabase 를 언급하는 파일은 15개다.

## A-7. GCP 이관 시 고쳐야 하는 파일 목록 (14개)

산출 명령:

    git grep -l -i "supabase" -- web/ ':!web/package.json' ':!web/.env.example' ':!web/**/*.test.*'

### 어댑터 층 · 작업의 8할이 여기다 (3개)

1. `web/lib/supabase/client.ts` (13줄) — createBrowserClient → Identity Platform 웹 SDK
2. `web/lib/supabase/server.ts` (23줄) — createServerClient + 쿠키 어댑터 → 세션 쿠키 검증
3. `web/lib/supabase/proxy.ts` (40줄) — 프록시 세션 갱신 + 공개 경로 게이트

### 세션·신원 소비 층 (2개)

4. `web/lib/auth.ts` — getClaims/getSession 4곳 + app_metadata.tenant_id·role 파싱(`:57-60`)
5. `web/proxy.ts` — import 경로 1줄(`:2`)만 바뀐다

### 인증 플로우 라우트 (3개)

6. `web/app/auth/callback/route.ts` — 코드 교환(`:31`) + 토큰 갱신(`:52`)
7. `web/app/auth/confirm/route.ts` — verifyOtp(`:10`), EmailOtpType 타입 의존(`:1`)
8. `web/app/auth/signout/route.ts` — signOut(`:20`)

### 로그인 화면 (3개)

9. `web/components/LoginForm.tsx` — 매직링크(`:29`)
10. `web/components/OAuthButtons.tsx` — OAuth 시작(`:42`), Provider 타입 의존(`:3`)
11. `web/lib/oauth-providers.ts` — Provider 타입 import(`:20`) + provider 카탈로그(`:41-48`)

### 주석만 있어 코드 변경이 불필요한 파일 (3개)

12. `web/lib/onboarding-bootstrap.ts:16`
13. `web/lib/operation-session.ts:162`
14. `web/lib/shell-identity.ts:19`

### 추가로 손대야 하는 비-소스 파일 4개

- `web/package.json:8-9` — 의존성 2개 제거(@supabase/ssr 0.12.0, @supabase/supabase-js 2.110.2)
- `web/.env.example:27-28` — 환경변수 정의
- `deploy/web/Dockerfile:41-54` — build-arg 2개와 그 검사
- `.github/workflows/web-deploy.yml:51-52, 69, 76-81, 106-107` — 배포 전 검증과 build-arg 전달

## A-8. 이관 난이도가 숨어 있는 자리

`web/.env.example:33` 의 기본 provider 는 kakao 하나다.
그런데 Identity Platform 에는 카카오 네이티브 provider 가 없다.
`web/lib/oauth-providers.ts:42` 가 mechanism: 'native' 로 선언한 값이 이관 후에는
custom-oidc 가 되고, 같은 파일 `:79-86` 의 startableProviders 가 native 만
버튼으로 그리므로 **카카오 버튼이 사라진다.**
이 한 항목은 파일 교체가 아니라 custom token 발급 경로 신설이며,
나머지 13개 파일을 합친 것보다 클 수 있다.

---

# B. 프로덕션 준비 발견

## B-0. 실제로 돌려서 확인한 것

| 검사 | 명령 | 결과 |
|---|---|---|
| 타입 검사 | `npx tsc --noEmit` | **통과** (exit 0, 오류 0건) |
| 프로덕션 빌드 | `pnpm build` | **통과** (exit 0, 라우트 전부 생성) |
| 단위 테스트 | `pnpm test:unit` | **통과** (167 파일 · 2,153건 통과 · 5건 skip · 44.5초) |
| 린트 | — | **실행 불가.** 아래 린트 항목 참조 |

---

### [심각도: 치명적] 로그아웃 상태의 초대 수락 경로가 프록시에 막혀 있고, 그 결과 계정에 되돌릴 수 없는 손상이 생긴다

- 위치: `web/lib/supabase/proxy.ts:5` · `web/app/invite/[token]/page.tsx:86-108` · `web/app/auth/callback/route.ts:41-49`

- 무엇이 문제인가:

  프록시의 공개 경로 목록은 다섯 개뿐이다.

      web/lib/supabase/proxy.ts:5
      const PUBLIC_PREFIXES = ['/login', '/auth/', '/api/test/', '/_next/', '/manifest.webmanifest'];

  `/invite/<token>` 이 여기에 없다. 따라서 로그인하지 않은 초대 대상자가 초대 링크를 열면
  `web/lib/supabase/proxy.ts:36` 이 `/login` 으로 돌려보내고, **페이지 자체가 렌더되지 않는다.**

  그런데 그 페이지는 로그아웃 상태를 위한 화면을 갖고 있다.
  `web/app/invite/[token]/page.tsx:86` 의 if (!session) 분기가
  '로그인하고 합류하기' 버튼과 안내 문구를 그린다.
  그 분기 전체가 운영에서 도달할 수 없는 죽은 코드다.

  그 버튼이 제출하는 POST `/api/invitations/start`(`web/app/invite/[token]/page.tsx:102`)도
  공개 목록에 없다. 경로가 `/api/` 로 시작하므로 `web/lib/supabase/proxy.ts:35` 가 401 JSON 을 준다.

  되돌아올 길도 없다. `web/lib/supabase/proxy.ts:36` 은
  new URL('/login', request.url) 로 원래 경로를 **버리고**,
  `web/app/login/page.tsx:12` 는 { reason?: string } 만 읽는다. 확인 명령과 결과는 이렇다.

      git grep -n -E "returnTo|redirectTo|next=|callbackUrl" -- 'web/app/login' \
        'web/components/LoginForm.tsx' 'web/lib/supabase/proxy.ts' 'web/app/auth'
      # exit 1 — 매치 0건

  그 결과 초대 대상자는 초대 쿠키 없이 로그인하고,
  `web/app/auth/callback/route.ts:41` 의 planCallback(undefined) 가 'join' 이 아니므로
  같은 파일 `:46` 의 provision() 이 실행돼 **자기 소유 TRIAL 테넌트가 생긴다.**
  그 파일 `:36-39` 의 주석이 결과를 직접 적어 두었다.
  곧이어 수락이 409 already_in_another_tenant 로 막히고,
  `users.tenant_id` 는 NOT NULL 단일 값이라 나중에 옮길 수도 없다.

  즉 **이 코드가 막으려고 설계된 바로 그 되돌릴 수 없는 실패가,
  프록시 목록 한 줄 때문에 항상 발생한다.**

  왜 2,153건의 초록 테스트가 이것을 놓쳤는가:
  `e2e/live/tests/05-invitation-completion.spec.ts:95` 가 초대 링크를 열기 **전에**
  POST `/api/test/session` 으로 E2E 세션 쿠키를 발급하고, `:107` 에서 이동한다.
  그러면 `web/lib/supabase/proxy.ts:15` 의 E2E 우회가 프록시를 통째로 건너뛴다.
  실제 사용자가 놓이는 유일한 상태인 '세션 없음' 은 어떤 테스트도 지나가지 않는다.

- 고치는 법: PUBLIC_PREFIXES 에 '/invite/' 와 '/api/invitations/start' 를 추가한다.
  두 경로 모두 자체 토큰 형태 검증을 이미 갖고 있다
  (`web/app/api/invitations/start/route.ts:27` 의 isInviteToken,
  `web/app/invite/[token]/page.tsx:34`).
  그리고 이 두 경로가 공개임을 고정하는 테스트를 새로 만든다.

---

### [심각도: 높음] 점검 사진 제출 기능이 실사진에서 항상 실패한다 — 두 상한이 409배 어긋나 있다

- 위치: `web/lib/manager-feature-route.ts:25-27` · `web/lib/manager-bff.ts:50` · `web/lib/manager-bff.ts:74` · `web/lib/manager-bff.ts:723`

- 무엇이 문제인가:

  본문 검증기는 base64 사진을 1,600만 자까지 허용한다.

      web/lib/manager-bff.ts:723
      contentType: text(1, 200), contentBase64: text(1, 16_000_000),

  바로 위 `:711-716` 주석이 의도를 밝힌다. 진짜 상한은 백엔드의
  UPLOAD_MAX_BYTES(기본 10MiB)이고, 10MiB 의 base64 는 약 13.4MB 라고 적혀 있다.

  그런데 그 검증기보다 **먼저** 도는 관문이 본문 전체를 32 KiB 에서 자른다.

      web/lib/manager-feature-route.ts:25
      if (Buffer.byteLength(raw, 'utf8') > managerRequestMaxBytes) {

      web/lib/manager-bff.ts:50   const MAX_REQUEST_BYTES = 32 * 1024;
      web/lib/manager-bff.ts:74   export const managerRequestMaxBytes = MAX_REQUEST_BYTES;

  POST `/api/manual-checks`(`web/app/api/manual-checks/route.ts:14`)는
  proxyFeaturePost 를 거치므로 이 관문을 지난다.
  32,768바이트 JSON 에서 다른 필드(UUID 36자, manualId 최대 200자, filename 최대 300자,
  contentType 최대 200자, JSON 구두점)를 빼면 base64 로 약 31,900자,
  실제 이미지로 **약 23.9 KB** 만 남는다.
  휴대전화 사진은 2~5 MB 이므로 전부 400 manager_request_too_large 로 거부되고,
  사용자에게는 '요청 범위가 너무 큽니다' 만 보인다.
  백엔드의 10 MiB 상한에는 **한 번도 도달하지 못한다.**

  contentBase64 는 검증기 전체에서 32,768 을 넘는 유일한 필드다.

      git grep -n -E "text\(1, ([0-9]{6,}|[0-9]+_[0-9]{3}_[0-9]{3})\)" -- web/lib/manager-bff.ts
      # 1건: :723

  왜 테스트가 놓쳤는가: `web/components/ManualCheckSubmit.test.tsx:115` 는
  size = 200_000 바이트, base64 로 약 266,668자를 보낸다. 관문의 8.1배다.
  그런데 같은 파일 `:118` 의 stubFetch 가 실제 라우트 앞에서 요청을 가로채므로
  관문이 돌지 않는다. 그 테스트의 주석은 작은 픽스처로만 검사하면 모든 테스트가
  초록인데 진짜 사진은 하나도 못 올리는 화면이 된다고 경고하는데,
  경계 건너편의 관문이 정확히 그 상태를 만들고 있다.

- 고치는 법: proxyFeatureWrite 가 FeatureMutationKind 별 상한을 받게 하고,
  manual-check-submit 에만 13.4 MB 를 준다.
  그리고 200 KB 본문이 관문을 통과하는지 확인하는 라우트 수준 테스트를 추가한다.
  현재 manager_request_too_large 를 단언하는 테스트는
  `web/app/api/operations/[...operation]/route.test.ts:39` 하나뿐이고 이 경로를 덮지 않는다.

---

### [심각도: 높음] 48개 화면과 88개 API 를 지키는 유일한 관문에 테스트가 한 건도 없다

- 위치: `web/lib/supabase/proxy.ts` (파일 전체, 40줄)

- 무엇이 문제인가: 확인 명령과 결과는 이렇다.

      git ls-files web/ | grep -iE "proxy.*test|test.*proxy|middleware.*test"
      # exit 1 — 0건

  PUBLIC_PREFIXES 목록, API 와 페이지의 401/리다이렉트 분기,
  E2E 우회 조건(`:15`) 어느 것도 고정돼 있지 않다.
  위의 치명적 결함이 2,153건의 초록 테스트를 통과한 이유가 이것이다.
  프로덕션 ts/tsx 파일 368개에 테스트 파일 170개가 있는데도 가장 중요한 한 파일이 비어 있다.

      git ls-files web/ | grep -cE "\.test\.(ts|tsx|mjs)$"    # 170
      git ls-files web/ | grep -E "\.(ts|tsx)$" | grep -vE "\.test\.|^web/test/|^web/test-support/" | wc -l   # 368

- 고치는 법: `web/lib/supabase/proxy.test.ts` 를 만든다. 최소한 네 가지를 고정한다.
  공개 경로 목록 전수, 의도된 공개 경로(`/invite/<token>`)의 통과,
  세션 없는 `/api/*` 의 401 JSON, 세션 없는 페이지의 `/login` 리다이렉트.

---

### [심각도: 중간] 인가 거부(403)와 일시 장애가 같은 값으로 접혀, 영원히 열리지 않을 화면에 '잠시 후 다시 시도' 를 띄운다

- 위치: `web/lib/onboarding-server.ts:47` · `web/lib/onboarding-server.ts:75` · `web/lib/onboarding-server.ts:106` · `web/lib/consent-server.ts:90` · `web/lib/feature-server.ts:136` · `web/lib/manager-server.ts:46` (**6곳, 4개 파일**)

- 무엇이 문제인가: 산출 명령은 이렇다.

      git grep -n -E "if \(!response\.ok\) return null" -- 'web/lib/*.ts' | grep -v "\.test\."
      # 6줄, 4개 파일

  서버 로더가 전부 if (!response.ok) return null; 로 끝난다.
  403(영구 차단), 401, 404, 500, 타임아웃, STOREOS_API_URL 미설정이 모두 같은 null 이 된다.
  화면은 그 null 을 일시 장애로 그린다.

      web/app/settings/billing/page.tsx:39-43
      {status === null ? ( ... '결제 상태를 확인하지 못했습니다.' / '잠시 후 다시 시도해 주세요.' )

  권한이 없는 사용자는 아무리 기다려도 열리지 않는 화면 앞에서 '잠시 후 다시' 를 계속 읽는다.

  대조: 같은 레포의 BFF 는 이것을 정확히 구분한다.
  `web/lib/manager-bff.ts:1215-1226` 이 상태코드를 보존하고
  retryable 을 [429, 503] 에만 준다. 서버 로더 계층만 그 규율 밖에 있다.

- 고치는 법: 로더 반환형을 T | null 에서
  {kind:'ok',data} | {kind:'denied'} | {kind:'unavailable'} 로 넓히고,
  denied 에는 재시도를 권하지 않는 문구를 쓴다.
  판정 어휘는 이미 `web/lib/error-surface.ts` 의 failureCopy 에 있다.

---

### [심각도: 중간] 역할 기반 화면 인가가 없다 — 프록시는 세션만 확인하고 역할은 보지 않는다

- 위치: `web/lib/supabase/proxy.ts:33-37` · 48개 page.tsx 중 33개 · `web/lib/attendance-clock.ts:86` · `web/lib/entry-routing.ts:37`

- 무엇이 문제인가: 산출 명령은 이렇다.

      comm -23 <(git ls-files 'web/app/**/page.tsx' | sort) \
               <(git grep -l -E "getVerifiedIdentity|getUserScopeSession" -- 'web/app/**/page.tsx' | sort)
      # 33개

  프록시는 claim 이 있는지만 본다. 역할은 확인하지 않는다.
  페이지 48개 중 신원 헬퍼를 부르는 것은 **15개뿐**이고 나머지 **33개**는 프록시에만 기댄다.

  역할을 보는 자리는 웹 전체에 **2곳**이고 둘 다 인가 판단이 아니다.
  `web/lib/attendance-clock.ts:86`(기능 가용성), `web/lib/entry-routing.ts:37`(진입 경로 분기)이다.

  따라서 로그인한 직원이 `/settings/billing`·`/settings/members`·`/store/margin` 같은
  점주 전용 화면을 직접 열 수 있다.
  데이터 자체는 백엔드가 사용자 토큰으로 막으므로 유출은 없다.
  문제는 위의 403 결함과 겹쳐서, 직원에게 **고장난 것처럼 보이는 점주 화면**이 열린다는 점이다.

- 고치는 법: 프록시에 경로 접두사별 최소 역할 표를 두거나,
  점주 전용 페이지에 공용 requireOwner() 서버 헬퍼를 넣어 직원에게는 403 화면을 그린다.

---

### [심각도: 중간] 린트가 아예 구성돼 있지 않은데 eslint-disable 지시문이 남아 있다

- 위치: `web/package.json:6-15`(스크립트에 lint 없음) · `web/components/BrandSprite.tsx:1` · `web/components/IconSprite.tsx:1` · `web/components/ApprovalQueue.tsx:283` · `web/components/DelegationPolicySurface.tsx:151`

- 무엇이 문제인가: `web/` 과 레포 루트 어디에도
  .eslintrc*·eslint.config.*·.prettierrc*·biome.json 이 없고,
  package.json 에 lint 스크립트도 없다.
  그런데 위 4곳은 react-hooks/exhaustive-deps 처럼 설치되지도 않은 규칙을 끄고 있다.
  그 지시문들은 아무 일도 하지 않으며, 읽는 사람에게 린트가 돈다는 잘못된 신호를 준다.

- 고치는 법: eslint-config-next 를 붙이고 "lint": "next lint" 를 추가한 뒤
  CI(`.github/workflows/e2e.yml`)에 넣는다.

---

### [심각도: 중간] 프로토타입 화면 22장이 운영 빌드에 들어 있고, 그중 두 장은 지어낸 신원 정보를 보여 준다

- 위치: `web/app/[surface]/page.tsx:61` · `web/app/[surface]/page.tsx:80` · `web/components/SurfaceHero.tsx:34` · `web/components/SurfaceClient.tsx:511-526` · `web/lib/surfaces.ts:25` · `web/lib/surfaces.ts:28-31` · `web/lib/surfaces.ts:170-171`

- 무엇이 문제인가: `/[surface]` 는 운영 빌드의 라우트 목록에 있다
  (`.next/routes-manifest.json` 에서 "/[surface]" 확인).
  surface 키는 22개이고, 정적 라우트에 가려진 것은 **0개**다. 즉 22장 전부 도달 가능하다.

  그중 16장은 실제 데이터를 읽는다
  (policies·incidents·owner·hq + LIVE_FEATURE_FETCHABLE 12개,
  `web/lib/live-feature-types.ts:42-45`).
  나머지 **6장**(approvals·consent·inquiries·reports·staff·tax)이 SurfaceClient 로 간다.

  그 6장 중 4장은 문제가 없다.
  approvals 는 `web/components/SurfaceClient.tsx:511,517` 에서 실데이터로 덮이고,
  consent 는 일반 정책 안내문이며,
  tax·reports 의 숫자는 이미 '검토 대기'·'데이터 없음' 으로 정리돼 있다
  (`web/lib/surfaces.ts:163,177` 의 주석이 2026-08-16 에 지어낸 금액을 지웠다고 기록한다).

  남은 두 장이 문제다.

  - `/staff`: `web/lib/surfaces.ts:25` 의 eyebrow 값 '광안점 · 김직원' 이
    `web/components/SurfaceHero.tsx:34` 에서 **조건 없이** 렌더된다.
    누가 로그인하든 화면 머리에 존재하지 않는 매장과 직원 이름이 뜬다.
    본문도 staffToday 적재에 실패하면 `web/components/SurfaceClient.tsx:514,522` 를 통해
    '오픈 냉장고 온도 · 10:00까지' 같은 가짜 업무 목록으로 떨어진다.
  - `/inquiries`: `web/lib/surfaces.ts:170-171` 이 '열린 문의 1', '평균 응답 2시간',
    '출퇴근 정정 · 오늘 09:03 기록을 확인해 주세요' 를 **항상** 그린다. 실측처럼 읽히는 값이다.

- 고치는 법: `[surface]` 를 운영 빌드에서 제외하거나,
  SurfaceClient 의 fallback 을 definition.metrics/definition.sections 대신
  '아직 연동되지 않았습니다' 상태로 바꾼다.
  tax·reports 가 이미 그 방식이므로 같은 규칙을 나머지에 넓히면 된다.

---

### [심각도: 중간] Content-Security-Policy 헤더가 없다

- 위치: `web/next.config.ts:6-12`

- 무엇이 문제인가: 보안 헤더가 네 개뿐이다.
  X-Frame-Options·X-Content-Type-Options·Referrer-Policy·Strict-Transport-Security 다.
  CSP 와 Permissions-Policy 가 없다.
  같은 파일 `:5` 주석이 CSP 를 Report-Only 로 단계 도입하겠다며 미뤄 둔 상태를 기록하고 있다.

  완화 요인: XSS 표면이 좁다. dangerouslySetInnerHTML 은 2곳뿐이고
  둘 다 같은 파일에 하드코딩된 SVG 상수다
  (`web/components/BrandSprite.tsx:212` ← `:17` 의 const SPRITE,
  `web/components/IconSprite.tsx:224` ← `:9`).
  eval·new Function·.innerHTML= 은 **0건**이다.

- 고치는 법: 예고된 대로 Content-Security-Policy-Report-Only 를 먼저 붙여
  위반을 모은 뒤 강제로 전환한다.
  Permissions-Policy 로 camera·geolocation 을 좁히되,
  출퇴근 화면이 위치를 쓰므로 무조건 차단하지는 않는다.

---

### [심각도: 낮음] 매장 선택 쿠키만 secure 플래그가 없다

- 위치: `web/app/api/stores/select/route.ts:41-48`

- 무엇이 문제인가: 형제 격인 초대 쿠키는 플래그를 정확히 건다
  (`web/app/api/invitations/start/route.ts:38` 의 secure: process.env.NODE_ENV === 'production').
  그런데 STORE_COOKIE 에는 그 줄이 없고, 보관 기간은 180일이다(`:47`).
  httpOnly·sameSite lax 는 걸려 있고 HSTS 도 있으므로 실질 위험은 낮지만,
  같은 레포 안에서 두 쿠키의 기준이 다르다.

- 고치는 법: 같은 secure 줄을 추가해 초대 쿠키와 규칙을 맞춘다.

---

### [심각도: 낮음] 프록시의 공개 경로 판정이 접두사 일치라 장래에 조용히 넓어질 수 있다

- 위치: `web/lib/supabase/proxy.ts:10`

- 무엇이 문제인가: path === prefix || path.startsWith(prefix) 이므로
  '/login' 접두사는 '/login-admin' 같은 경로도 공개로 만든다.
  **현재는 그런 라우트가 없어 실제 결함이 아니다.** 페이지 48개와 API 88개를 전수 확인했다.
  다만 '/login' 으로 시작하는 라우트를 누가 추가하면 인증 없이 열린다.

- 고치는 법: 정확 일치 목록과 접두사 목록을 분리하거나,
  startsWith(prefix) 를 startsWith(prefix + '/') 로 좁힌다.

---

### [심각도: 낮음] html, body 에 overflow-x: hidden 이 걸려 있다

- 위치: `web/app/globals.css:271`

- 무엇이 문제인가: 가로 넘침을 고치는 대신 감춘다.
  같은 파일 `:1125` 주석이 .pos-content 의 overflow-x: hidden 때문에
  넘친 177px 이 보이지 않았던 사례를 기록하고 있다.
  잘린 레이아웃은 자동 센서를 전부 통과한다.

  완화 요인: 넓은 표는 제대로 감싸여 있다
  (`web/app/globals.css:396` 의 .run-table-wrap overflow-x auto, `:1800` 의 .tbl-wrap).

- 고치는 법: 실기기 375px 폭에서 눈으로 확인해 넘치는 요소를 찾고, 전역 hidden 을 줄인다.

---

## B-깨끗한 영역 — 봤고 문제 없다

아래는 전부 실제로 확인했고 문제를 찾지 못했다.

- **빌드 시점 환경변수 요구가 이중으로 막혀 있다.**
  `deploy/web/Dockerfile:51-54` 가 NEXT_PUBLIC_SUPABASE_* 가 비면 빌드를 실패시키고,
  `.github/workflows/web-deploy.yml:66-75` 가 배포 전에 7개 값을 전수 확인하며,
  `:76-81` 은 service role 키가 브라우저 번들에 구워지는 것을 거부한다.
  값 없이 빌드하면 로그인만 조용히 깨진 이미지가 나오는데, 그 경로가 정확히 막혀 있다.
  **빌드 시점에 번들에 굽는 값은 NEXT_PUBLIC_SUPABASE_URL 과
  NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY 두 개뿐이고, 둘 다 보호된다.**

- **오류 처리에 빈 화면이 되는 자리를 찾지 못했다.**
  오류 바운더리 3종이 모두 있다.
  `web/app/error.tsx`·`web/app/global-error.tsx`·`web/app/not-found.tsx` 다.
  셋 다 error.message 를 싣지 않아 내부 경로가 새지 않고(`error.tsx:18-19`),
  재시도와 홈 경로를 항상 준다.
  `global-error.tsx:12-14` 는 레이아웃이 무너진 상황을 고려해 next/link 대신 순수 a 태그를 쓴다.

- **BFF 오류 처리가 정교하다.**
  `web/lib/manager-bff.ts:1202-1265` 가 타임아웃(504)과 연결 실패(502)를 나누고,
  상류 상태코드는 허용목록(`:51`)으로 좁히며, 상류 본문을 그대로 흘리지 않고,
  응답 크기를 content-length 가 없는 chunked 경우까지 실측으로 다시 잰다(`:1240-1241`).

- **테스트 전용 표면이 이중으로 잠겨 있다.**
  `web/app/api/test/session/route.ts:27` 과 `web/app/api/test/seed/route.ts:13` 이
  NODE_ENV === 'production' 이거나 E2E_MOCK !== '1' 이면 404 를 준다.
  E2E 세션 쿠키는 HMAC 서명이고 시크릿이 없으면 fail-closed 다(`web/lib/e2e-session.ts:18`).

- **시연용 fixture API 3개가 올바르게 게이트돼 있다.**
  `web/app/api/approvals/route.ts:12,49`·`web/app/api/onboarding/route.ts:36`·
  `web/app/api/stores/route.ts:17` 이 전부 shouldServeFixture() 뒤에 있고,
  그 함수는 NODE_ENV !== 'production' 과 갈래 쿠키와 상류 미설정을
  **함께** 요구한다(`web/lib/e2e-mock.ts:46`).

- **하드코딩된 URL·엔드포인트가 0건이다.**

      git grep -n -E "https?://|localhost|127\.0\.0\.1" -- 'web/app' 'web/components' 'web/lib' \
        ':!web/**/*.test.ts' ':!web/**/*.test.tsx' ':!web/**/*.test.mjs'
      # exit 1 — 0건

- **console.* 0건, as any / : any 0건, TODO/FIXME/HACK/XXX 0건**
  — 같은 파일 범위, 같은 방식으로 확인했다.

- **API 라우트 88개 중 86개가 인증 헬퍼를 지난다.**
  나머지 2개는 의도된 예외다. `/api/invitations/start` 는 로그인 전 진입점이고,
  `/api/test/session` 은 위에서 잠긴 표면이다.

- **접근성 기본이 잡혀 있다.**
  alt 없는 img 태그 0건(검색 결과 3건은 전부 주석 안의 예시),
  div/span 의 onClick 0건, 양수 tabIndex 0건,
  html lang="ko" 있음(`web/app/layout.tsx:107`), 57개 컴포넌트가 aria-* 를 쓴다.
  외부 링크 2곳은 rel="noopener noreferrer" 와 '(새 창)' 안내를 모두 갖췄다
  (`web/components/CaseDetailPanel.tsx:111`, `web/components/FeatureViewPanel.tsx:180`).

- **반응형 기본이 잡혀 있다.**
  viewport meta 가 실제로 나가는 것을 빌드 산출물에서 확인했다.
  `.next/server/app/onboarding/intro.html` 에
  width=device-width, initial-scale=1 이 있다.
  @media 규칙은 18개다.
  400px 을 넘는 고정폭은 .run-table 하나이고(`web/app/globals.css:397`)
  그것은 overflow-x auto 컨테이너 안에 있다(`:396`).

---

# C. 확인하지 못한 것

1. **린트를 돌리지 못했다.** 린터가 설치·구성돼 있지 않고 pnpm install 이 금지돼 있어
   도구를 추가하지 않았다. 위의 코드 위생 수치(console.* 0건 등)는
   git grep 으로 직접 센 것이지 린터 결과가 아니다.
   규칙 기반 위반, 예를 들어 hook 의존성 배열이나 import 순서는 보지 못했다.

2. **브라우저로 화면을 하나도 열어 보지 않았다.**
   개발 서버를 띄우지 않았으므로 접근성·반응형 판단은 정적 분석 범위다.
   특히 overflow-x: hidden 뒤에 가려진 잘림은 사람이 그림을 열어야 보이며,
   이번 감사는 그것을 보지 못했다. **화면 22장의 실제 렌더는 확인 대상이 아니었다.**

3. **치명적 결함을 실행으로 재현하지 못했다.**
   초대 플로우 차단은 프록시 목록, 페이지 분기, 로그인 파라미터, 콜백 분기를
   코드로 전부 읽어 확인한 것이며, 실제 요청을 보내 401 이나 리다이렉트를 관측한 것은 아니다.
   재현 방법은 이렇다. Supabase 를 구성하고 E2E_MOCK 없이 로그아웃 상태로
   `/invite/<유효토큰>` 을 연다. `/login` 으로 튕기면 확인된다.

4. **사진 업로드 결함도 실행으로 재현하지 못했다.**
   상한 두 개와 호출 경로를 코드로 확인했다.
   재현 방법은 백엔드를 띄우고 200 KB 이상 이미지를 `/api/manual-checks` 로 보내
   400 manager_request_too_large 가 나오는지 보는 것이다.

5. **`/staff` fallback 이 운영에서 얼마나 자주 뜨는지 재지 못했다.**
   staffToday 적재 실패율을 모른다.
   `/inquiries` 가 **항상** 지어낸 값을 그린다는 것은 코드로 확정했으나,
   `/staff` 본문은 적재 실패 시에만 그렇다.
   다만 `/staff` 의 '광안점 · 김직원' 은 조건 없이 뜬다.

6. **백엔드를 감사하지 않았다.**
   `src/` 의 Supabase 결합은 파일 수 15개와
   SupabaseStorageAdapter 위치(`src/infrastructure/storage/supabase_storage.py:19`)만 확인했다.
   그 안의 결합 형태, RLS 의존, 서비스 키 사용은 이 감사 범위 밖이다.

7. **E2E 스위트를 돌리지 않았다.**
   서버와 DB 가 필요하고 상태를 바꾸므로 실행하지 않았다.
   위에서 인용한 E2E 코드는 읽어서 확인한 것이다.

8. **성능을 재지 않았다.**
   번들 크기, 렌더 시간, N+1 요청 패턴은 보지 않았다.

---

# D. 내가 남긴 부수 효과

pnpm build 를 돌렸으므로 **`web/.next/` 가 새로 생겼다.**
실행 전에는 없었다(확인함).
소스 파일은 하나도 고치지 않았고, git 작업 트리는 여전히 clean 하다.
AGENTS.md 가 `web/.next` 오염을 E2E 대량 실패의 원인으로 기록해 두었으므로,
E2E 를 돌리기 전에 rm -rf web/.next 로 지우는 편이 안전하다.

---

# E. 판정

**REQUEST CHANGES** — 치명적 1건과 높음 2건이 프로덕션을 막는다.

빌드·타입 검사·테스트 2,153건이 전부 초록이지만, 그 초록이 두 결함을 가리고 있다.
두 결함 모두 테스트가 경계 앞에서 멈추기 때문에 살아남았다.
초대 E2E 는 링크를 열기 전에 세션 쿠키를 발급하고,
업로드 테스트는 관문 앞에서 fetch 를 가로챈다.
세 번째 발견인 프록시 테스트 부재가 그 둘의 공통 원인이다.
