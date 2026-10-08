# syntax=docker/dockerfile:1.9
# web 컨테이너 — Next.js 대시보드/모바일웹. PLAN_34 §3.1 · PLAN_47 B2.
#
# ⚠️ **`NEXT_PUBLIC_*`는 빌드 시점에 번들에 박힌다.** 런타임 env로는 못 고친다.
#    `web/components/LoginForm.tsx`가 `'use client'`이고 `createBrowserClient(url, key)`를
#    부르므로, 이 둘이 빌드에 없으면 **로그인만 조용히 깨진 이미지**가 나온다.
#    그래서 아래 build stage가 값 없으면 **빌드를 실패시킨다** — 깨진 이미지를 만드느니
#    빌드가 죽는 게 낫다.
#
# 🔒 build arg에는 publishable(anon) 키만 넣는다. build arg는 이미지 히스토리에 남는다.
#    service role 키·백엔드 시크릿은 절대 여기로 오면 안 된다(런타임 env로도 web엔 불필요).
#
# ℹ️ buildkit이 `SecretsUsedInArgOrEnv`(NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY) 경고를 낸다.
#    이 건은 **오탐이다** — publishable 키는 설계상 브라우저 번들에 인라인되는 공개값이고,
#    `--mount=type=secret`으로 바꾸면 값이 번들에 안 박혀 **로그인이 깨진다**.
#    경고를 없애려고 이 구조를 바꾸지 마라. 진짜 위험은 여기에 *다른* 키가 오는 것이고,
#    그건 `test/harness/test_deploy_paths_exist.py`가 막는다.
#
# 로컬 빌드:
#   docker build --file deploy/web/Dockerfile \
#     --build-arg NEXT_PUBLIC_SUPABASE_URL=... \
#     --build-arg NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=... \
#     --build-arg NEXT_PUBLIC_TOSS_CLIENT_KEY=test_ck_... \
#     --build-arg NEXT_PUBLIC_OAUTH_PROVIDERS=kakao \
#     --tag store-os-web:dev .

FROM node:22-bookworm-slim@sha256:d649c27dae7ba0137b3cef5dd75baa422c08dc3d9e3fc0c23dfb172dc3cc6436 AS base
ENV PNPM_HOME=/pnpm PATH=/pnpm:$PATH CI=1
RUN corepack enable
WORKDIR /repo

# ── deps ─────────────────────────────────────────────────────────────────────
# 워크스페이스라 lockfile이 레포 루트에 하나뿐이다. manifest만 먼저 복사해 캐시를 산다.
FROM base AS deps
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY web/package.json web/package.json
COPY archive/mobile/package.json archive/mobile/package.json
RUN --mount=type=cache,target=/pnpm/store \
    pnpm install --frozen-lockfile --filter @store-os/web...

# ── build ────────────────────────────────────────────────────────────────────
FROM base AS build
ARG NEXT_PUBLIC_SUPABASE_URL
ARG NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY
# 토스페이먼츠 클라이언트 키(`live_ck_…`). 결제 패널의 "카드 등록하기" 가 이 값으로 결제창을 연다.
ARG NEXT_PUBLIC_TOSS_CLIENT_KEY
# 로그인 화면에 그릴 OAuth provider 목록(쉼표 구분, 예: kakao). 비면 버튼이 0개이고 매직링크는 기존
# 사용자 전용이라 신규 점주의 가입 경로가 0개다(PLAN_70 D-38). 값 모양은 web-deploy.yml 이 거른다.
ARG NEXT_PUBLIC_OAUTH_PROVIDERS
ENV NEXT_PUBLIC_SUPABASE_URL=$NEXT_PUBLIC_SUPABASE_URL \
    NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=$NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY \
    NEXT_PUBLIC_TOSS_CLIENT_KEY=$NEXT_PUBLIC_TOSS_CLIENT_KEY \
    NEXT_PUBLIC_OAUTH_PROVIDERS=$NEXT_PUBLIC_OAUTH_PROVIDERS \
    NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /repo/node_modules /repo/node_modules
COPY --from=deps /repo/web/node_modules /repo/web/node_modules
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY web web
# 빌드 시점에 박히는 값이 비면 로그인이 깨진 이미지가 나온다 — 여기서 멈춘다.
RUN test -n "$NEXT_PUBLIC_SUPABASE_URL" \
    || (echo "NEXT_PUBLIC_SUPABASE_URL build-arg is required" >&2; exit 1)
RUN test -n "$NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY" \
    || (echo "NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY build-arg is required" >&2; exit 1)
# 비면 결제 패널이 영원히 "준비 중" 인 이미지가 나온다 — 여기서 멈춘다.
RUN test -n "$NEXT_PUBLIC_TOSS_CLIENT_KEY" \
    || (echo "NEXT_PUBLIC_TOSS_CLIENT_KEY build-arg is required" >&2; exit 1)
# 비면 로그인 화면에 OAuth 버튼이 없는 이미지가 나온다 - 여기서 멈춘다.
RUN test -n "$NEXT_PUBLIC_OAUTH_PROVIDERS" \
    || (echo "NEXT_PUBLIC_OAUTH_PROVIDERS build-arg is required" >&2; exit 1)
RUN pnpm --filter @store-os/web build

# ── runtime ──────────────────────────────────────────────────────────────────
# standalone 출력만 싣는다(node_modules 전체를 싣지 않는다). non-root, 시크릿 비-bake.
FROM node:22-bookworm-slim@sha256:d649c27dae7ba0137b3cef5dd75baa422c08dc3d9e3fc0c23dfb172dc3cc6436 AS runtime
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=8080 HOSTNAME=0.0.0.0
WORKDIR /app
# `outputFileTracingRoot`가 레포 루트라 standalone 트리도 레포 구조를 그대로 갖는다.
COPY --from=build --chown=node:node /repo/web/.next/standalone ./
COPY --from=build --chown=node:node /repo/web/.next/static ./web/.next/static
USER node
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
    CMD ["node", "-e", "fetch('http://127.0.0.1:8080/').then(r=>process.exit(r.status<500?0:1)).catch(()=>process.exit(1))"]
CMD ["node", "web/server.js"]
