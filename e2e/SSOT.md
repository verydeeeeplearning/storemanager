# E2E 단일 출처 문서 (SSOT) — 웹 critical flow

> 웹 E2E 테스트 운영·작성 규칙의 단일 출처. Claude Code와 Codex가 공유한다.
> P2(Elicit) 답변(`harness.config.yaml`) + 운영 정책을 인코딩한다. 변경 시 여기부터 갱신한다.
> 백엔드 Agent Kernel 테스트 규칙은 루트 `TESTING.md`.

## 0. 현재 상태 (중요)
- PLAN66 로컬 후속 검증(2026-09-11): `pnpm run e2e:hq-document`는 문서 업로드→개정 영향→후속 발행→두 매장 수행을, `pnpm run e2e:data-return`은 승인 목록에 결속된 실제 파일 다운로드·반환 확인을 검증한다. 계정/매장만 준비하고 업무는 UI로 수행한다. 사설 `storeos_live`와 업로드 저장소만 사용하며 GCP·실고객 증거를 대체하지 않는다. 문서 시험의 외부 텍스트 색인 대체는 `scripts/e2e/process_document_revision_fixture.py`에 명시한다.
- Next.js 웹과 Expo 앱 prototype 코드가 구현됐다. 웹 critical flow는 `e2e/tests/*.spec.ts`가 실제 selector로 검증하며, Expo는 현재 typecheck/RN Web 수준이고 native-device E2E 완료를 뜻하지 않는다.
- 인증 E2E는 `E2E_MOCK=1` + test secret일 때만 열리며 production에서는 404다.
- 실행: `pnpm dev` / `pnpm build` / `pnpm e2e:test`. 네이티브 정적 계약은 `pnpm --dir mobile typecheck`.

## 1. 무엇을 테스트하는가 (Critical User Flows)
| id | 이름 | 시작 | 설명 |
|---|---|---|---|
| login | 매직링크 로그인 | /login | 인증 prerequisite/smoke: 사용자가 로그인하여 대시보드에 도달 |
| exe-01-manual-check | EXE-01 매뉴얼 사진 인증 | /m/check | 모바일웹 사진 업로드 → 체크리스트 이행 판정 → 관리자 대시보드 반영 |
| mon-02-margin | MON-02 직접원가 상품 마진 | /store/margin | 원가·판매량 입력 → 직접 원재료비 기준 상품 마진/로스/파킹통장 적립액 참고 리포트 표시 (파킹통장 적립액 리포트는 PLAN_70 Phase 2 C2에서 제거) |
| mon-03-grant-hunter | MON-03 지원금 헌터 | /store/grants | 지원사업 매칭 목록 → 신청서 초안. **자동 제출 금지(T3)** |
| peo-01-scheduler | PEO-01 AI 스케줄러 | /ops/schedule | 근무 스케줄 생성 → 근로기준법 위반 0건 → 1-click 확정(L2) |
| staff-work | PEO-02·03 직원 업무/출퇴근 | /work | 체크리스트 → 출근 기록(새 셸). 구 `/consent`·`/staff` 표면은 PLAN_70 Phase 2 GS 에서 삭제 |
| hq-authoring | HQ-01 본사 수기 기준 작성 | /ops/standards | `pnpm e2e:hq`: 별도 초기화에서 초안→검토→첫 v1 발행→두 매장 적용·새로고침 복구. 직원 도달/수행(HQ-02~04) 인수와 구별 |
| hq-revision | HQ-03 기준 개정·매장 예외·과거 복원 | /ops/standards | `pnpm e2e:hq-revision`: 전용 빈 로컬 DB에서 계정·매장만 준비. 실제 UI v1→v2·매장 v1·미래 head·과거 원본의 최신 CAS 복원, 기존 세션 pin/증빙 보존·375px 가독성·DB 대조. 실행 결과는 HQ delivery 증거를 따름 |
| hq-switch | HQ-03 진행 중 기준 전환 | /ops/standards → /work | `pnpm e2e:hq-switch`: 실제 두 매장 진행 기록→영향 검토·새 담당자 지정→원자적 취소/새 점검·응답 유실 재전송→직원 목록에서 새 점검 수행·이전 증빙 보존·DB 대조. 매장 링크는 명시 선택 후 전역 매장과 일치시킴 |
| hq-execution | HQ-03 두 매장 점검 수행 | /ops/standards → /work | `pnpm e2e:hq03`: 본사 작성·발행→두 매장 별도 직원 수신→현재 원문으로 점검 생성·시작→직원 목록에서 발견·수행→관리자 마감과 DB 기록 대조. 2026-09-11 통합 사본에서 독립 초기화 5회, 매회 고객 1 + setup 2 통과. 근거 `.omx/plan66/hq-current-browsers-20260911/results.json`; 완료 의존성·문서 재검토·출시 판정은 별도 |

2026-09-11 통합 후보의 `hq-revision`은 1회, `hq-switch`는 독립 초기화 2회 통과했다(각 reset 1 + 고객 1). 부분 수신 HQ02도 같은 후보에서 고객 1 + setup 2를 통과했다. 전체 범위·이전 실패·외부 조건은 `docs/release/plan66/integrated-candidate-evidence-20260911.json`과 실행 대장을 따른다.
| owner-approval-shell | 점주 승인 검토함 | /notifications/approvals | 알림함 → 승인 검토함 → 제안 채택·실행 승인 → 빈 상태. 구 `/approvals`·`/store-onboarding` 표면은 PLAN_70 Phase 2 GS 에서 삭제 |
| owner-briefing | Manager Briefing 보드 | /hq | 결정 필요/진행 중 카드·정상 1줄 요약·정직한 비가용 표시 (`/owner` 키는 2026-10-11 에 제거). dedupe/folding projection 정본은 pytest |
| labor-correction | F04 근태 예외·A2 정정 검토 | /labor | 예외 inbox(사실 서술·정상 접힘) → A2 결정 기록(원본 불변) → 미서명 close fail-closed. 체인/maker-checker 정본은 pytest |
| phase2-surfaces | GRO/INT/MON Phase 2 표면 | /social | 성장·예측·모니터링 `[surface]` 화면의 제목 smoke(구 /reviews·/campaigns·/orders·/tax·/agent-ops 는 PLAN_70 Phase 2 GS 에서 삭제하거나 새 셸로 이관); capability read-model E2E 아님 |

- 원칙: 모든 분기·기능이 아니라, 실패 시 매출/데이터/신뢰가 깨지는 **핵심 경로**만.
- Phase 1 MVP capability flow는 EXE-01·MON-02·MON-03·PEO-01 4개다(SPEC §19). `login`은 모든 flow의 인증 prerequisite/smoke로 계산한다. 자율성 게이트·룰엔진 같은 **백엔드 불변식은 여기서 검증하지 않는다**(→ 루트 `TESTING.md`). 웹 E2E는 "사용자가 화면에서 올바른 결과를 본다"까지.
- backend readiness/security, C5/RLS, ToolPolicyGateway, ModelGateway, 룰엔진 결정성은 루트 `TESTING.md`가 SSOT다.
- `phase2-surfaces`의 heading 통과는 UI shell·정적 정의가 동작한다는 뜻이다. production capability output, live metrics, vendor 호출 또는 persistence round-trip 증거로 사용하지 않는다.

## 2. 실행 환경
- 프레임워크: nextjs / 패키지매니저: pnpm
- base URL: http://localhost:3000 (env `E2E_BASE_URL`로 오버라이드)
- dev 기동: `pnpm dev`
- 테스트 실행: `pnpm e2e:test` / 단일: `npx playwright test e2e/tests/<id>.spec.ts`
- 앱 없이 스모크만: `pnpm run e2e:selftest` (`E2E_NO_SERVER=1`은 script가 주입)

## 3. 인증 — recipe: api-token (매직링크 우회)
매직링크는 이메일 왕복이라 E2E로 직접 통과시키기 어렵다. **테스트 전용 세션 endpoint**로 우회한다.

- **앱이 구현해야 하는 테스트 표면 계약** (prod에서 반드시 비활성 — `E2E_TEST_SECRET` 가드):
  - `POST /api/test/session` — body `{ email, secret }` → 해당 테스트 계정의 Supabase 세션을 발급해 Set-Cookie. (매직링크 검증을 건너뜀)
- 픽스처 `e2e/fixtures/auth.setup.ts`가 이 endpoint를 호출해 `e2e/.auth/user.json`(storageState)을 만든다.
- 자격증명: env(`E2E_USER_EMAIL`) + 가드(`E2E_TEST_SECRET`). **시크릿은 절대 커밋 금지.**
- 만료 신호: Supabase JWT exp 경과 → setup 재실행.
- ⚠️ 미들웨어 인증 가드가 있으면 storageState 쿠키가 이를 통과하는지 generator가 확인한다.

## 4. 상태 시딩 — test_api: true
- **앱이 구현해야 하는 테스트 표면 계약**: `POST /api/test/seed` — body `{ branch, ...payload }` → 현재 tenant 스코프로 갈래 시작점 상태를 세팅(RLS 우회는 endpoint 내부 service-role에서만, audit 기록).
- 픽스처 `e2e/fixtures/seed-state.ts`의 `seedTo(branch, payload)`로 각 테스트가 독립 출발한다.
- 멀티테넌시: seed는 항상 `tenant_id` 스코프를 명시한다. cross-tenant 격리 자체 검증은 백엔드 RLS 테스트가 담당.

## 5. Mock 경계 (전부 server-side)
통제 불가한 외부 의존성은 실제 호출하지 않는다. Next.js SSR/Route Handler에서 부르므로 **브라우저 route로는 못 잡는다** → 서버가 `E2E_MOCK=1`일 때 고정 응답을 반환하도록 앱에 작은 훅을 둔다(`recipes/mock/server-env.md`).

| 의존성 | 위치 | E2E 처리 |
|---|---|---|
| grant-bizinfo-api (기업마당) | server | `E2E_MOCK=1` 고정 공고 목록 |
| weather-kma (기상청) | server | `E2E_MOCK=1` 고정 예보 |
| region-semas (소진공 상권) | server | `E2E_MOCK=1` 고정 상권 데이터 |
| law-moleg (법제처) | server | `E2E_MOCK=1` 고정 조문(근거 표시용) |
| magiclink-email | server | 테스트에선 발송 안 함(세션 endpoint로 우회) |

## 6. 작성 규칙 (요약)
- semantic locator(role+name) 우선, 하드 대기 금지, 작성 직후 burn-in(`pnpm e2e:test:burn`).
- test.step 분할(언어: 한국어). 인증/시작점/mock은 픽스처로 분리.
- 자동 제출 금지(MON-03)·승인 게이트(L2) 같은 **음성 단언**(버튼 없음/확정 전 정지)도 명시적으로 테스트한다.

## 7. 이전 의사결정 / 백로그
- (결정) 매직링크는 ui-login 대신 api-token(테스트 세션 endpoint)으로 우회 — 이메일 왕복 회피, 안정성.
- (결정) Phase 1 capability flow 4개로 제한(과적합 방지). MON-02 직접원가 상품 마진은 `/margin` critical flow로 포함하되, 범위 문구·권한·계산 불변식은 pytest loop가 강제.
- (백로그) 앱 구현 시 `/api/test/session`·`/api/test/seed`를 가드와 함께 신설 — 이 둘이 없으면 setup/seed가 동작하지 않는다.
- (백로그) `E2E_MOCK=1` 서버 훅을 외부 클라이언트 래퍼 한 곳에 모아 최소 침습으로 구현.
- (백로그) Phase 2 카카오/POS 도입 시 해당 flow·mock 추가.
