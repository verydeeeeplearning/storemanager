# .infra/log.md — 실행 이력 (append-only)

## 2026-08-07

- **① CONTEXT 시작** — brownfield 스캔 모드. 목표: GCP DevOps 파이프라인(버그/이슈 자동 리포팅 + 자동 대응).
- **① CONTEXT 종료** — 산출물 `.infra/context.md`. 사실 8군(§3.1~3.8) · 진단 7건(D1~D7) · 충돌 4건(C1~C4, 판정 필요 2건) · 의도 5건. 되감기 없음.
- **체크포인트 A** — C1(web 범위)·C2(자동 배포)·리포트 목적지 판정 요청.
  - 판정: 범위=**api+web** · 배포=**조건부 자동** · 원장=**GitHub Issues + Discord 알림**. C3(리전 표기)은 사실 채택으로 자동 해소.
- **② SPEC 시작** — 축 질문 1건(예산)만 신규 질의. 나머지 축(운영역량·데이터 위치)은 context.md 사실로 충당.
  - 답변: 예산 **$50/월 이하** · 자동대응 **진단+수정 PR(머지는 사람)** · 자가치유 **없음(감지·알림만)** · 리소스 정의 **선언형 JSON + 멱등 apply**.
- **② SPEC 종료** — 산출물 `.infra/spec.md`(v1, draft) + `.infra/ledger.yaml`. 결정 10건(D-001~D-010) · 티어 3단 · T1 $3~8/월 · [OPEN] 6건. 신규 어휘 2종(`report.sink`·`remediation.agent`) 도입. 되감기 없음.
- **체크포인트 B** — 사용자 지시로 **사인오프 보류**. "spec 문서만 우선 상세하게 작성, 나중에 담당자에게 전달". ③ BUILD 미착수.
- **② SPEC v2 (인계용 상세화)** — `spec.md`에 §11~§17 추가(작업 분해 T1 8건·T2 2건, 컴포넌트 계약 6종, 권한 매트릭스, 검증 계획, 함정 13건, 착수 체크리스트, 용어). `ledger.yaml`에 work_items·alert_policies·공수 합계 반영. [OPEN] 6→8건.
- **⏸ 파이프라인 중단 지점** — 다음 재개 시 ③ BUILD부터. 재개 전 `spec.md` frontmatter의 `status`를 `signed-off`로 바꾸고 `signed_off_at`을 기록할 것. 재개 조건: [OPEN-01]·[OPEN-04] 해소.
