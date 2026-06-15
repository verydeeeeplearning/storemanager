# 생성: e2e-harness-bootstrap-kit (P5 Wire) — GitHub Actions
name: e2e
on:
  pull_request:
  workflow_dispatch:

jobs:
  e2e:
    runs-on: ubuntu-latest
    timeout-minutes: 30
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version: 20
      - name: Install deps
        run: {{PKG}} install --frozen-lockfile
      - name: Install Playwright browsers
        run: npx playwright install --with-deps chromium
      - name: Run E2E
        env:
          E2E_BASE_URL: {{BASE_URL}}
          E2E_USER_EMAIL: ${{ secrets.E2E_USER_EMAIL }}
          E2E_USER_PASSWORD: ${{ secrets.E2E_USER_PASSWORD }}
        run: npx playwright test
      - name: Upload trace artifact
        if: ${{ failure() }}
        uses: actions/upload-artifact@v4
        with:
          name: playwright-trace
          path: |
            test-results/**
            playwright-report/**
          retention-days: 7
# block_merge_on_fail: 이 워크플로를 브랜치 보호 규칙의 필수 체크로 지정하면 실패 시 머지가 차단된다.
