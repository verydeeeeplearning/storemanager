# 전체 리포지토리 진단 보고서 — 개선점

> **해결 현황(2026-07-18)**: P0 #1~8 + P1 #9~19 + P2 #22·#23·#24·#25 **해결·main 병합·CI green**.
> #21은 **진행 중** — 39후보 중 6건 완료, 잔여는 `docs/plans/WORKLIST_api_domain_extraction.md`.
>
> - **#22**(composition 분할): @tool 추출(`36b1d66`) → 스케줄링 정책 4종 `tick_policy.py`
>   추출(`0a4618f`) → 유지보수 스윕을 명시적 누산기로 `tick_maintenance.py` 추출(`6b0686a`).
>   nonlocal 11→7, `build_tick_runtime` 614→562줄, 신규 단위 테스트 31케이스.
>   plane별 패키지 분할은 **하지 않음** — 91함수·152간선으로 얽혀 있어 교차 import만
>   늘고 실익이 적다고 판단(ports.py는 선언 전용이라 분할이 통했던 것과 대조).
> - **#21**(api→domain): 급여 마감 게이팅(`7eee0d2`), 정정 액션 affordance↔강제
>   발산 3건 수정(`c0cc95a`), 사건/운영세션 케이스 투영(`e662f33`), 매니저 케이스 증거
>   위계·액션(`f5da615`), 승인 만료·액션 노출(`0b412b8`).
>   **추출보다 그 과정에서 드러난 발산이 본체였다** — 3개 배치에서 사용자 가시 결함
>   3건 + 4중 구현 발산 1건을 찾았다(1개 배치는 대조 결과 정합, 이것도 확인 결과다).
>   `0b412b8`은 frozen timeout 판독이 쓰기게이트·런타임knob·SQL청소기·UI노출 **4곳**에
>   독립 구현돼 있고 노출 측만 느슨함을 확인 — Python 3곳을 도메인 정본으로 통일하고,
>   공유 불가한 SQL에는 패리티 센서를 달아 변이 테스트로 실효성을 검증했다.
>
> 커밋: c20817a·0112dab·28556de·cd4fd7f·ff04f08·3dea0e2·b6bf1b9·480e5f2·3ce2db9·f2e4c2a·
> 36b1d66·7eee0d2·c0cc95a·22e1e81·0a4618f·6b0686a·e662f33·f5da615·0b412b8.
>
> **잔여**: #20(히스토리 재작성 — **force-push라 팀 합의 필요**)·#21 후보 33건·
> #22 잔여(`_run_one`의 golden 드레인·incident 집계 — I/O 배선이 섞여 별도 설계 필요)·
> #17 잔여(translate 점진 제거 — 앱 수준 핸들러가 이미 커버).

**작성일**: 2026-07-18
**대상**: `내 가게 매니저` (Store OS) 전체 리포지토리 — 백엔드 커널(`src/`, 284 py) · 테스트(`test/`, 2,311건 수집) · 웹(`web/`) · E2E(`e2e/`) · CI/CD(`.github/workflows/`) · 문서(`docs/`)
**방법**: 9개 차원(아키텍처·백엔드 품질·보안·테스트·웹·CI/CD·레포 위생·문서 정합성·품질게이트 실측) 병렬 진단 후, 발견사항 전건을 독립 검증 에이전트가 **코드로 반박 시도**하여 확정. 에이전트 49개 투입.

| 검증 결과 | 건수 | 의미 |
|---|---|---|
| CONFIRMED | 25 | 증거를 코드로 직접 재현·확인 |
| PARTIAL | 14 | 방향은 맞으나 과장/세부 오류 → 정정본으로 수록 |
| REFUTED | 1 | 사실 아님 (본 보고서에서 비이슈로 명시) |
| LOW (미검증) | 20 | 경미 — 참고용으로만 수록 |

> 심각도는 검증자의 **조정 후(adjusted)** 값 기준. 최초 주장 high였던 다수가 검증 후 medium/low로 하향됐다 — 이 레포는 전반적으로 건강하며, 개선점은 대부분 "결함"이 아니라 "드리프트·게이트 공백·구조 부채"다.

---

## 0. 종합 평가

**잘 되어 있는 것 (검증 확인):**

- **클린 아키텍처 핵심 불변식은 실제로 지켜진다** — `src/domain`은 stdlib만, `src/application`은 인프라 import 0. AST 가드(`test/harness/test_clean_arch_boundaries.py`)가 지키는 규칙은 실측상 위반 0.
- **보안 위생 우수** — 추적 파일 내 하드코딩 시크릿 0건, Supabase JWT는 JWKS+알고리즘 allowlist+aud/iss 검증, 테넌트 격리는 GUC(RLS)+명시적 predicate 이중 방어, AGE Cypher/SQL 파라미터화, 배포 워크플로는 pinned SHA+WIF.
- **테스트 스위트 건강** — 2,311건 수집 에러 0, 활성 `awaiting_impl` RED 스텁 0(문서 주장과 일치), flaky 패턴(sleep/now/random) 사실상 부재(clock-injection 센서가 코드로 강제), assert 없는 테스트 2,026개 중 9개뿐(전부 의도된 not-raises).
- **핵심 게이트 실측 GREEN** — `ruff check` 위반 0, `mypy src` 오류 0, `web tsc --noEmit` 오류 0.
- **backend-deploy.yml은 모범 수준** — 수동 게이트·environment 보호·이미지 digest 고정·Trivy 게이트·롤백 스냅샷.

**개선이 필요한 것 (요지):**

1. **문서 드리프트** — 세션마다 주입되는 AGENTS.md·신규 기여자 첫 문서 README가 정본(PLAN_00·PLAN_25)과 정면 모순.
2. **git 히스토리 비대** — vendored LangChain 미러 ~512MB가 히스토리에 잔존, `.git` 836MB(실 콘텐츠 20MB의 40배).
3. **웹 CI 게이트 공백** — typecheck·production build·vitest가 CI에 없고, main push CI 자체가 없음.
4. **웹 하드닝 비대칭** — 신형 manager-* BFF는 견고하나 레거시 라우트 6종은 타임아웃·에러 처리 부재, 보안 응답 헤더 전무.
5. **백엔드 구조 부채** — `infrastructure/api` 거대 모듈 19개(최대 3,312줄)에 인가 SQL 12곳 복붙·오류 매핑 16곳 중복이 이미 **실제 발산**을 일으킴.

---

## 1. 우선순위 개선점 (P0 → P2)

### P0 — 즉시 (반나절 이내 · 리스크 낮음 · 효과 큼)

| # | 개선점 | 근거 파일 | 작업 |
|---|---|---|---|
| 1 | **AGENTS.md 상태 섹션 재동기화** — "PLAN_39까지 존재"(실제 PLAN_43), "PLAN_38 유일 잔여=F-J"(실제 잔여 0, 2026-07-17 closeout), 검증 수치 1,594건(현재 2,311건) 3중 모순 | `AGENTS.md:62-64` | 라이브 수치를 제거하고 "정본=PLAN_00 §1.1·PLAN_25 포인터" 위임 문장으로 축소 |
| 2 | **README.md 정정** — "웹앱(Next.js)은 미구현(기획)"·"deepagents 현재 미사용"은 현실과 정면 모순(웹 E2E 17 pass, MON-03 Deep Agents active). CONTRIBUTING이 README를 필독 1순위로 지정 | `README.md:3,9` | 상태 블록 갱신, 상태 서술은 PLAN_00 링크로 위임 |
| 3 | **PLAN_00 §1.1 PLAN_38 행 갱신** — 자식 문서의 2026-07-17 F-J closeout 미반영(레지스트리가 정본인데 뒤처짐). PLAN_25:36 잔여 목록도 동일 | `docs/plans/PLAN_00_index.md:49` | 행 갱신 + "자식 PLAN 상태 변경 시 §1.1 동기화를 같은 PR로" 규칙 명문화 |
| 4 | **`.coverage` 추적 해제** — gitignore 등재에도 이미 tracked라 소급 미적용(2026-06-19 커밋분) | `.coverage` | `git rm --cached .coverage` |
| 5 | **`git gc` 실행** — loose object 254.7MiB + 중단된 write 잔해(`tmp_obj_bgfSsT`) | `.git/` | gc만으로 ~200MB 회수 |
| 6 | **pnpm audit moderate 2건 해소** — postcss <8.5.10(web>next 경유), uuid <11.1.1(mobile>expo 경유). 빌드 툴체인 경로라 런타임 위험은 낮으나 audit exit 1 상태 | `pnpm-lock.yaml` (루트) | 루트 `pnpm overrides`로 `postcss>=8.5.10`·`uuid>=11.1.1` 고정 |
| 7 | **`kp_okf_adapter` 픽스처 skip→fail 승격 누락** — 자매 픽스처 2종과 달리 `STOREOS_REQUIRE_PG=1` 검사 없이 무조건 skip → Cypher injection 보안 테스트가 부분 실행에서 거짓 GREEN 가능 | `test/conftest.py:287-311` | `if _require_pg(): pytest.fail(...)` 분기 추가 |
| 8 | **워크플로 최소권한·핀 정리** — 4/6 워크플로에 `permissions:` 블록 부재(기본 토큰 권한으로 실행), e2e.yml·todo-digest.yml만 태그 핀(나머지는 SHA 핀) — 공급망 기조 불일치 | `.github/workflows/e2e.yml` 외 3종 | `permissions: contents: read` 명시 + uses 6곳 SHA 핀 + PR 워크플로에 `concurrency: cancel-in-progress` |

### P1 — 단기 (1~2주 · 게이트/하드닝)

| # | 개선점 | 근거 파일 | 작업 |
|---|---|---|---|
| 9 | **웹 품질 게이트 CI 연결** — `pnpm typecheck`·`next build`·vitest 유닛(~12파일)이 CI에 전무. e2e는 dev 서버(`pnpm dev`)로만 구동해 타입 에러가 머지를 통과함. ※ OpenAPI drift는 pytest(`test_openapi_types_generation.py`)가 이미 강제 — api:check 추가는 불필요 | `.github/workflows/e2e.yml` | web-quality job 추가: `pnpm typecheck` + `pnpm --dir web test:unit` + `pnpm --dir web build` |
| 10 | **main push CI 추가** — 현재 PR 트리거뿐. 독립적으로 green인 두 PR이 시맨틱 충돌하면 main이 조용히 깨짐. 브랜치 보호는 주석(aspirational)뿐 | `.github/workflows/backend-tests.yml:3` | `push: branches: [main]` 트리거 추가(또는 merge queue) + 실패 시 discord-notify 연결 |
| 11 | **APP_ENV 파싱 정본화** — 런타임은 `== "prod"`만 인정, bootstrap 스크립트는 `{prod, production}` 인정. `APP_ENV=production` 배포 시 TICK_SHARED_SECRET 강제 등 **fail-closed 가드 16곳이 조용히 비활성화** | `src/infrastructure/composition.py:2149-2154` vs `scripts/db/bootstrap_storeos_runtime.py:444` | 공용 `app_env()` 단일 정본 + allowlist 밖 값은 기동 시 RuntimeError + main.py dev-open 분기에 prod 강제 거부 이중화 |
| 12 | **E2E 세션 쿠키 HMAC 서명** — 무서명 base64 JSON을 존재만으로 신뢰. NODE_ENV≠production+E2E_MOCK=1인 노출 인스턴스에서 임의 tenant/role(owner) 위조 가능 | `web/lib/auth.ts:10`, `web/proxy.ts:11` | E2E_TEST_SECRET 기반 HMAC 서명·검증(발급 route는 이미 timing-safe로 잘 가드됨) |
| 13 | **보안 응답 헤더 추가** — next.config.ts가 `{poweredByHeader, reactStrictMode}` 뿐. 매직링크 세션 표면인데 X-Frame-Options/nosniff/Referrer-Policy/HSTS/CSP 전무 | `web/next.config.ts` | `headers()`에 최소 세트 추가, CSP는 Report-Only부터 단계 도입 |
| 14 | **레거시 API 라우트 6종을 manager-bff 하드닝으로 이관** — dashboard/actions/approvals/stores/consents/inquiries가 try/catch·타임아웃 없이 fetch(백엔드 다운=unhandled 500), 상태·본문 무검증 passthrough. actions/approvals는 `request.json()`도 catch 없음 | `web/app/api/dashboard/route.ts:79` 외 | `proxyManagerGet/Json` 재사용으로 timeout(504)/연결실패(502)/상태 화이트리스트/크기 제한 일괄 적용 |
| 15 | **미들웨어의 /api 요청 401 JSON 분기** — 비인증 `/api/*` fetch가 `/login` 307 redirect를 받고 클라이언트가 로그인 HTML을 빈 객체로 삼켜 세션 만료가 사용자에게 전달 안 됨 | `web/lib/supabase/proxy.ts:27` | `path.startsWith('/api/')`면 401 JSON 반환, 클라이언트는 401 시 로그인 유도 UI |
| 16 | **테넌트 멤버십 인가 SQL 12곳 복붙 통합** — `_store_access`류가 12개 api 모듈에 재구현, SQL 변형 이미 최소 2종 발생. 한 사본만 고치면 모듈별 인가 정책이 갈라짐 | `src/infrastructure/api/growth.py:556` 외 11 | `resolve_store_access()` 단일 모듈로 통합, `pytest -m security`가 단일 구현을 커버하게 정리 |
| 17 | **오류→HTTP 매핑 16곳 중복 통합** — `_translate`/`translate`가 16개 라우터에 재구현, 매핑 발산: manager.py는 CrossTenantAccess 도달 가능한데 미매핑 → 403 대신 sanitized 500(모니터링 왜곡). BudgetExhausted는 어디에도 미매핑 | `src/infrastructure/api/operations.py:2657` 외 | FastAPI `app.add_exception_handler(DomainError, …)` 1곳으로 전 타입 매핑 |
| 18 | **fail-closed 전환점 무로그** — LAB-01 서명 번들 로더 실패 시 로그 0줄로 "미서명"과 "검증기 장애" 구분 불가(급여 마감이 이유 없이 차단). google_oidc.py·tick.py lease 갱신도 동일 | `src/infrastructure/api/operations.py:1708` | 전환점마다 예외 타입명 1줄 warning + envelope에 `blocked_reason` 구분 필드 |
| 19 | **fake↔실어댑터 패리티 강화** — 공유 계약 테스트 부재로 fakes.py 발산 가능. **이미 발산 1건 실재**: `ADMIN_ROLES`가 fakes.py=`{platform,tenant}` vs domain=`STORE_MGR 포함` | `test/fakes.py:29` vs `src/domain/entities/write.py:17` | ① ADMIN_ROLES 도메인 상수 재사용 ② fakes 중복 예외 5종을 `src/domain/errors`로 통일 ③ 포트별 공유 계약 스위트(fake+PG 게이트 실어댑터 parametrize) |

### P2 — 구조적 (팀 합의·별도 PR 시리즈)

| # | 개선점 | 근거 | 작업 |
|---|---|---|---|
| 20 | **git 히스토리 재작성** — vendored LangChain 미러 ~512MB가 초기 커밋에 잔존(untrack만 됐고 히스토리엔 존재). `.git` 836MB vs 실 콘텐츠 20MB. CI는 shallow clone이라 무관하나 개발자 clone·디스크 비용 영구 부담 | `reference/langchain-ecosystem` (히스토리) | **전원 합의 후** `git filter-repo --invert-paths` + force-push + gc aggressive. 원격 브랜치 4개뿐인 지금이 최저 비용 시점. 994MB 로컬 미러는 repo 밖 이전 권장 |
| 21 | **`infrastructure/api` 비즈니스 로직의 application/domain 추출** — `Postgres*Service` 19개(schedules.py 3,312줄 등, api 합계 28,050줄)가 use case를 우회해 권한·도메인 서비스 호출·SQL을 한 클래스에서 수행. 이미 확립된 `domain/services` 추출 패턴(40+ 모듈)을 잔여 판정 함수(`_payroll_close_envelope` ~320줄 등)까지 일관 적용 | `src/infrastructure/api/schedules.py:835` | 신규 capability부터 "api=라우터+DTO 변환만" 규칙 적용, 기존은 판정 로직부터 순차 추출. 보조 센서(api 모듈 줄수 상한 등) 검토 |
| 22 | **composition.py 분할(3,450줄)** — `build_tick_runtime` 656줄, 내부 `runner` 402줄 클로저에 테넌트 회전 공정성·드레인 예산 산술 등 정책이 인라인. 코어 틱 루프는 이미 `runtime/tick.py`로 추출돼 있어 "잔여 정책 추출+plane별 파일 분할" 수준 | `src/infrastructure/composition.py:2293` | sweep 단계들을 이름 있는 top-level 함수로 추출(개별 단위 테스트 가능하게), plane별 모듈 분할. 인라인 @tool 4종은 `infrastructure/agents/`로 |
| 23 | **ports.py 패키지 분할(1,361줄·87클래스)** — 15+ 관심사가 한 파일에 병렬 나열, 221개 파일이 import. §5 "단일 표면"은 import 경로 단일성이지 단일 파일일 필요 없음 | `src/domain/interfaces/ports.py` | `ports/` 패키지로 주제별 분할 + `__init__.py` 전량 재수출(기존 import 표면·sentinel 유지) + §5 문구 갱신 동일 PR. ports 밖 Protocol 12곳 중 진짜 경계 계약(ScheduleApprovalRuntimeGateway 등)은 승격 |
| 24 | **ruff format 전량 적용 + 게이트** — 151/284 파일(53%) 미포맷(HARNESS_PROTOCOL §7에 기지 갭으로 명시된 상태 지속) | `src/` | 단독 PR로 `ruff format src` 전량 적용 → CI에 `ruff format --check src` 게이트 → §7 예외 문구 제거 |
| 25 | **커버리지 계측 도입** — pytest-cov 자체가 의존성에 없어 라인 커버리지를 아무도 모름(글로벌 프로토콜의 ≥80/90% 임계는 측정 불가). ※ repo 정본 §7에는 커버리지 임계가 없으므로 "위반"은 아님 | `pyproject.toml:34` | pytest-cov 추가 → CI 정보성 리포트 → 실측 기준선 확인 후 ratchet 게이트. mypy도 `files`에 `scripts` 추가(프로덕션 이미지에 들어가는 스크립트 5종이 타입체크 밖) + 단계적 strict화 |

---

## 2. 비이슈 (검증 결과 문제 아님)

- **`pip check` 실패 4건** — REFUTED. 전역 Python 3.12 환경의 무관 패키지(ds-agent·neural-compressor 등) 충돌이며, 프로젝트는 uv 관리 `.venv`(Python 3.13, 108 패키지)+`uv.lock`으로 이미 격리돼 있고 프로젝트 venv에서는 충돌 0. 단, **AGENTS.md의 "패키지매니저: pip(백엔드)" 문구는 uv로 정정** 필요(실제 CI는 `uv sync --frozen`).
- **빌드 산출물 추적** — site/(17MB)·playwright-report/·test-results/·`__pycache__`·tsbuildinfo 전부 tracked 0건(gitignore 정상 동작). 유일 예외가 P0-4의 `.coverage`.
- **모델 단가 하드코딩 폴백** — unknown 모델의 기본단가 폴백은 문서화된 의도적 fail-safe(free provider가 cost breaker를 끄지 못하게 함)이며 sentinel 테스트가 고정. 잔여 개선은 폴백 시 `pricing=default` 관측 마커 추가 정도.
- **Any 별칭 5종(ports.py)** — PLAN_38 F-K 위반 아님(F-K 범위는 3종 실타입화였고 완료). 계획된 유보. 후속 개선은 `Row`를 TypedDict로 좁히는 것.

## 3. 경미 항목 (LOW · 참고)

- api 모듈 3곳이 `PostgresDashboardService._access` private 정적 메서드를 차용 — 인가 로직 정본 위치를 `authz.py`로 승격 권장.
- 서비스 기본 clock 불일치 — operations만 KST, 나머지는 UTC. "저장은 UTC, 영업일 산출만 명시적 KST" 규약을 유틸로 고정.
- growth.py가 요청마다 타 서비스를 직접 생성(composition root 밖 DI) — 좁은 Protocol 주입으로 교체.
- graph_driver↔shadow_runtime의 durable invoke+failure snapshot 로직 복제 — 공용 헬퍼 추출.
- `/api/test/` prefix가 prod 미들웨어에서도 상시 공개 목록에 포함(route 자체 가드는 견고 — 이중 가드 권장).
- 로컬 compose 기본 크레덴셜 — ports 바인딩 127.0.0.1 고정 권장.
- discord-notify·todo-digest에 timeout-minutes 부재, e2e CI에 Playwright 브라우저 캐시 부재.
- `sign_lab01_approval.py`·`todo_to_discord.py` 미테스트(배포 스크립트군 14파일은 테스트됨 — 대비 갭).
- 루트 .docx 3종+제안서 md — `docs/biz/`로 이동 권장("AWS 기술블로그.docx" 954KB는 repo 최대 tracked 파일).
- merged 로컬 브랜치 8개·원격 3개 방치 — 정리.
- Playwright 웹 E2E 표면이 얇음(스펙 5개/314줄, 품질 자체는 우수) — PLAN_23/35/36 표면 증분 추가.
- SurfaceClient.tsx 525줄이 5개 표면을 단일 컴포넌트로 처리 + 무검증 `as` 캐스트 — 표면별 분할+파서 함수 통일.
- manager-bff.ts 794줄 — 35종 mutation 스키마를 도메인별 파일로 분리(순수 유지보수성).
- generated.ts(OpenAPI 생성 타입) 447줄이 앱 코드에서 미사용, manager-types.ts 수기 타입과 전면 중복 — `type ManagerBriefing = BriefingDTO` 별칭 연결 또는 vitest 호환성 테스트.
- AST 가드 blind spot — `importlib.import_module` 문자열 import 미탐지(현재 실사용 0건, 회귀 통로), Protocol 위치 무강제 — sentinel 확장 검토.
- PLAN_32 파일명 중복(OKF vs 학습 사이트) — 실질 참조 모호성은 없으나 disambiguation 주석+레지스트리 완료 행 추가 권장. PLAN_00 §4 문서맵도 PLAN_34에서 끊김(historical 처리 명시). TESTING.md LAB-01 행도 2026-07-17 정정 미반영.

---

## 4. 권장 실행 순서

```
Week 1  P0 전체 (#1~8) — 문서 3종 동기화, .coverage/gc, overrides, 픽스처, 워크플로 위생
Week 2  P1 게이트 (#9~11) — web CI job, main push CI, APP_ENV 정본화
Week 3  P1 하드닝 (#12~15) — E2E 쿠키 HMAC, 보안 헤더, 레거시 라우트 이관, 401 분기
Week 4  P1 백엔드 (#16~19) — 인가 통합, exception handler, fail-closed 로그, fake 패리티
이후    P2 (#20~25) — 팀 합의 필요(#20 히스토리 재작성은 force-push 조율), 구조 리팩터는 capability 작업과 병행
```

**드리프트 재발 방지 원칙** (여러 발견의 공통 근본 원인):
1. 라이브 상태·수치는 정본 1곳(PLAN_00 §1.1·PLAN_25 포인터)에만 — AGENTS.md/README는 위임 문장만.
2. 자식 PLAN 상태 변경 커밋에 레지스트리 행 동기화를 같은 PR로 강제.
3. 복붙이 3곳을 넘는 순간 공용 모듈로 승격(인가 SQL 12곳·translate 16곳이 그 비용의 실증).
4. 게이트는 "문서에 적기"가 아니라 CI step으로 — 이 레포에서 실제로 지켜진 규칙은 전부 테스트/CI가 강제하는 것들이었다.
