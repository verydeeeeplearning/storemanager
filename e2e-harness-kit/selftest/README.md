# selftest — 킷 동작 수용 확인

코드베이스가 없을 때도 킷의 골격이 도는지 확인하는 스모크. 공개 데모 앱(demo.playwright.dev/todomvc)을 대상으로 한다.
실제 대상 repo 부트스트랩과는 별개이며, "킷이 살아있다"를 보이는 용도.

## 실행
```
npm i -D @playwright/test
npx playwright install --with-deps chromium
npx playwright test selftest/smoke.spec.ts
```

## 수용 기준 (기획서 §7 대응)
1. 첫 critical-flow 스모크가 green.
2. 의도적으로 selector를 깨뜨린 뒤 healer 지침대로 trace 분석→수정→green 1회 데모.
