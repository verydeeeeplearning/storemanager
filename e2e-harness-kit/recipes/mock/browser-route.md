# mock: browser-route

브라우저에서 직접 호출하는 외부 의존성을 Playwright `route`로 가로채 고정 응답.

## 패턴
```ts
await page.route('**/<external-path>/**', route =>
  route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(FIXED) })
);
```
- 테스트/픽스처 초입에 설치. 의존성별 URL 패턴은 `harness.config.yaml`의 external_deps에서.
- 실패 케이스 검증 시 status/지연을 조정해 에러 플로우도 테스트.

## 적용
- location: browser 인 의존성 전부.
