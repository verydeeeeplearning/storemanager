# PLAN_47 — App Delivery (마이파이소 출시까지)

| 항목 | 내용 |
|---|---|
| `doc_status` | Proposed |
| `implementation_status` | **Phase 0 완료 · Phase 3 배선 가능분 완료** (2026-08-16). 잔여는 전부 사람 결정·타 PLAN 소유·실 자격증명 대기 |
| `gate_status` | **Blocking** |
| owner | 김태환(설계·정책), 김민수(앱·프론트), 홍진영(인프라·배포), 황동건(브랜드·UX) |
| depends_on | `docs/application/` 설계 산출물(2026-08-14), PLAN_34 배포 토폴로지, PLAN_36 LAB-01 서명 |
| blocking_gate | ~~R5 · D8-e~~ **해소(2026-08-16 · D10)** → **P1 · P5 · B1(과금) (사람 결정)** · ~~B2 web 배포 경로~~ **완료** · B3 LAB-01 서명 |
| first_RED | `test/e2e/test_web_backend_seam.py` (Phase 1) |

---

## 0. 결론 — 무게중심이 설계 예상과 반대다

설계 로드맵(`60_로드맵/61`)은 기존 백엔드를 "정렬 대상"으로 두고 F01~F10 구현을 앞에 놨다.
**실측하니 반대였다.**

| 층 | 설계가 가정한 상태 | 실측 |
|---|---|---|
| 기능 백엔드(F01~F10) | 만들어야 함 | **대부분 있다** — 라우터 15종·`/v1` 계약 157개 |
| 웹 프론트 | 만들어야 함 | **BFF 40여 개가 전부 실프록시**, 표면 24개 중 15개 실배선 |
| 프론트↔백 결선 | 자명 | 🔴 **한 번도 연결된 적이 없다** |
| 온보딩·인증 | 기존 자산 위에 얹기 | 🔴 **그린필드 — src 내 0파일** |

> **한 줄로**: 이 제품은 "화면이 없는" 상태도 "백엔드가 없는" 상태도 아니다.
> **양쪽이 다 지어졌는데 전선이 한 번도 꽂힌 적이 없고, 들어가는 문이 없다.**

이 플랜이 존재하는 이유가 그것이다. 남은 일의 대부분은 **새로 만드는 것이 아니라 잇는 것**이다.

### 0.1 근거 (실측 2026-08-16)

- `web/`에 **`.env` 파일이 없다**. `process.env.STOREOS_API_URL`(`web/lib/manager-route.ts:20`·
  `manager-server.ts:21,39`)이 미정의 → 전 표면이 `503 manager_upstream_not_configured`로
  **fail-closed**(`manager-route.ts:21-32`). 설계는 옳다(조용한 폴백이 아니다). 다만 **켜진 적이 없다.**
- E2E 18개는 `E2E_MOCK=1`(`web/lib/e2e-mock.ts:4`)로만 돌아 **실 백엔드 접촉 0건** — 이 공백을
  드러내지 못한다. 🔑 *초록 스위트가 결선을 증명하지 않는다.*
- 호출하는 `/v1` 경로 71개 vs 백엔드 계약 157개 → **누락 0건**. 계약은 이미 맞물려 있다.
- 온보딩·인증: `legal_holder`·`canonical_store`·`store_claim`·`entitlement`·`provisional`
  = `src/` 내 **각 0파일**. `business_verification`은 **도메인 서비스 1개뿐**이고 API·어댑터·영속이 없다.
- 모바일: `expo-router 57` 설치·`main: expo-router/entry`인데 `app/`에 `index.tsx`+`_layout.tsx` **2개뿐**.
  로직은 `mobile/lib/` 7모듈로 준비돼 있다 → **라우터는 있고 모듈 분해가 없다.**

### 0.2 Phase 상태 원장 (2026-08-16 실측)

> 이 표가 없어서 "어느 Phase가 어디까지 됐나"를 매번 본문에서 재구성해야 했다.
> **상태는 셋뿐이다** — ✅ 완료 / 🟡 부분(가능한 만큼 진행, 잔여는 코드 밖) / ⛔ 미착수(선행 있음).
> 잔여가 있으면 **무엇이 막는지와 누가 푸는지를 반드시 적는다.**

| Phase | 상태 | 근거 / 잔여를 막는 것 |
|---|---|---|
| **0** 전선 꽂기 | ✅ **완료** | 0.1~0.5 전부 종료. B1(워크플로 env)·B2(웹 배포 경로)·B4(readyz)·B5(graph_runs 생산자)·B7(소스 감시 진입점) 해소. B6·B8·B9는 §2.1.3~2.1.4에서 **재분류**(둘은 결함이 아니었다). 잔여 = `web/.env.local` 값 입력(사람) |
| **1** 온보딩 수직 슬라이스 | 🟡 **부분** | **1.1~1.6·1.8 완료**(코드로 풀 수 있는 것 전부). ⚠️ 이전 분류 "⛔ 미착수 — P1·P5·B1 선행"은 **틀렸다** — `71` §C.4가 *"절차가 확정될 때까지 **보수적 기본값으로 두고**"* 구현하라고 하고, P1·P5 모두 구체적 기본값이 있다. PLAN_47 1.3도 "**모의 어댑터 먼저**"다. 잔여 = **1.7 실 어댑터뿐** — **B1**(요금·PG 벤더 선정, 사람). 모의 PG는 prod 조립이 2중으로 거부된다 |
| **2.1** 모바일 분해 | 🟡 **부분** | 순수 로직 추출 완료 — **2118 → 1592줄(-25%)**, 테스트 **21 → 61건(+190%)**. 잔여 = 라우트 그룹 분해. **선행: RN 테스트 렌더러**(미설치 실측: `react-test-renderer`·`@testing-library/react-native`·`jest-expo` 전부 없음. Node 22는 TS 타입은 벗기지만 **JSX는 못 벗긴다**). 의존성 추가라 **팀 판단** |
| **2.2** onboarding 표면 live | ✅ **완료** | 선행이던 Phase 1 API가 생겨 해제됐다. BFF `web/app/api/onboarding/route.ts` → `/v1/onboarding/status`, 파서 분기 + `SurfaceClient` 표시. 🔴 정적 표면이 **D10이 삭제한 "국세청 진위 확인" 단계를 아직 보여주고 있었다** — 함께 걷어냈다. 🔒 `isLiveSurface`에 **넣지 않았다**(§4.1) |
| **2.3** OAuth(카카오·네이버) | ⛔ **미착수** | Supabase 콘솔 provider 설정(사람) |
| **2.4** 브랜드 적용 | 🟡 **부분** | 토큰화 완료 — `--brand`/`--brand-deep`/`--brand-tint`(D7 값)를 `:root`에 두고 로고 마크에 적용. `71` B10이 "확정 전에는 스토리보드 v1.1 기준값으로 개발 진행"을 허용한다. 🔒 **D7의 다른 절반**(상태 의미색과 브랜드 분리)을 `web/lib/brand-tokens.test.ts`가 강제한다. 잔여 = **B10 정식 수치**(확정되면 `:root` 한 곳만 고친다) |
| **2.5** 라우트 없는 화면 확인 | ✅ **완료** | 웹 공백 **0건** — `surfaces.ts` 24키 전부 동적 라우트로 도달. 실제 공백은 모바일이었다(= 2.1) |
| **3** 정적 표면 배선 | ✅ **완료(가능분 전부)** | 6개 배선(monitoring·forecast·franchise·social·location·staff). 나머지 3개는 **배선할 대상 자체가 없다** — `tax`·`reports`는 백엔드 read model **0개**, `onboarding`은 Phase 1 소유(§5.1). 🔴 **배선 못 한 표면이 지어낸 수치를 실측처럼 보여주고 있었다** — 걷어내고 센서를 붙였다(§0.4) |
| **4.1** 인입 워커 | 🟡 **부분** | 지원금 진입점 완료. 잔여 `ingest_law` = **PLAN_32 A10** 소유(OKF 어댑터 조립 필요) |
| **4.2** 카카오 알림톡 | ⛔ **미착수** | 알림톡 **템플릿 심사**(외부). `71` B2 |
| **4.3** 정산 대사 | ⛔ **미착수** | **POS connector 결정**(사람) · PLAN_41 |
| **4.4** capability 지시 매핑 | ⛔ **미착수** | 현재 `mon03` **1건**뿐(실측). 확장하려면 **capability 카탈로그 계약 변경**이 선행 — 나머지는 `outer_graph`·`typed_model`만 선언한다. 🔴 `lab01`은 **노무사 재검수 없이 전환 금지** |
| **5.1** LAB-01 서명 | ⛔ **미착수** | `docs/release/lab01/2026-approval.json` **부재**(`.example`만 있다). **B3**(노무사 Ed25519). ⚠️ 이 행의 이전 서술 *"마이그레이션 73개 전체가 여기 물려 있다"* 는 **틀렸다** — 아래 §0.3 참조 |
| **5.2~5.4** hosted rollout | ⛔ **미착수** | 실 GCP/Supabase 자격증명·protected environment(사람) |
| **5.5** 노출 키 폐기 | ⛔ **미착수** | 🔴 **사람만 할 수 있다** — Supabase 콘솔에서 폐기. 여전히 유효하고 RLS를 전면 우회한다 |

**요약**: 코드로 풀 수 있는 것은 **Phase 0·1(1.7 제외)·2.5·3 완료 + 2.1·2.4·4.1 부분**까지다.
나머지 전부는 ① 사람 결정(P1·P5·B1·B10·B3·POS·인증 제안 3건) ② 타 PLAN 소유(32·37·41·45·46)
③ 실 자격증명·외부 심사 ④ 렌더러 도입 판단 중 하나에 걸려 있다.

> **2026-10-07 PLAN_70 개정.** 이 문서가 `SurfaceClient`·`/api/actions`·`/api/onboarding`·`live-feature-onboarding.test.ts` 를 현재 코드처럼 적은 곳(위 2.2 행과 §4, §5)은 당시 기록이다. PLAN_70 Phase 2 GS에서 구 `[surface]` 표면 16개 키와 이 파일들을 삭제했다. onboarding 상태 조회와 유예 판정은 `web/lib/onboarding-server.ts`·`onboarding-status.ts` 가 `/v1/onboarding/status` 를 읽는 경로로 남아 있고, `onboarding-status.test.ts` 가 그 부분을 지킨다. 원문은 고치지 않았다.

### 0.3 LAB-01 서명이 막는 것은 마이그레이션이 아니다 (2026-08-16 실측 정정)

§0.2가 *"LAB-01 기능이 아니라 마이그레이션 73개 전체가 여기 물려 있다"* 고 적었는데,
`scripts/db/migrate_storeos.py:174 run_migrations()` 의 **실제 순서가 반대**다:

```
1. provision_production_app_role()      # prod 만
2. apply_migrations(dsn)                # ← 74개가 여기서 적용·커밋된다
3. provision_reviewed_lab01_rules(...)  # ← 서명 검증은 그다음. 없으면 raise
```

`_load_approval`(`lab01_rules.py:189`)은 파일이 없으면 `RuntimeError("LAB-01 approval or
exact review target is missing")` 로 죽는다. 하지만 그때는 **마이그레이션이 이미 커밋된
뒤**다(각각 자기 트랜잭션 + `storeos_meta.schema_migrations` 기록).

정확한 서술은 이렇다 — B3가 막는 것은 **prod 마이그레이션 스텝의 성공**이지 스키마 적용이
아니다. 실무 차이가 크다:

- 서명 없이 돌리면 **스키마는 최신인데 LAB-01 규칙만 미프로비저닝**된 상태가 남는다.
- 재실행해도 마이그레이션은 skip되고 **같은 지점에서 다시 죽는다** — 배포 파이프라인은
  계속 빨간데 DB는 이미 앞서 있다. "아직 아무것도 적용 안 됐다"고 읽으면 오판한다.

> 🔴 이 정정의 교훈은 `red-gate-hides-defects`의 반대편이다. 저기서는 실패 **뒤**가 실행된
> 적 없었고, 여기서는 실패 **앞**이 이미 실행돼 커밋됐다. 실패 지점만 보고 "전부 안 됐다"고
> 읽는 것도, "전부 됐다"고 읽는 것도 틀린다. **순서를 직접 읽어야 한다.**

### 0.4 정적 표면이 지어낸 수치를 실측처럼 보여주고 있었다 (2026-08-16, 조치 완료)

배선 대상이 없어 정적으로 남은 표면 3개가 **live 표면과 똑같은 지표 카드**로 하드코딩
숫자를 렌더하고 있었다. "샘플"·"데모" 표시는 코드 어디에도 없었다.

| 표면 | 있던 값 |
|---|---|
| `tax` | 파킹 적립 **₩1,240,000** |
| `reports` | 주간 활성 **86%** · 업무 완료 **+21%** · 만족도 점주 4.6 · 직원 4.2 |
| `ops` | 성공률 **98.6%** · p95 **1.8s** · 오늘 비용 **₩18,420** · canary **10%** |

가장 나쁜 것은 `reports`의 **"청춘로 커피 · 사진 체크 누락 -37%"** 였다 — 청춘로 커피는
`AGENTS.md`가 **실제 파일럿 현장**으로 적어 둔 업체다. 실존 업체에 지어낸 개선률을 붙이면
그건 목업이 아니라 **허위 실적**이 된다.

조치: 수치를 전부 `데이터 없음`/`연동 전`으로 바꾸고, 회귀 센서
`web/lib/surfaces.test.ts`(5건)를 붙였다. 뮤테이션 4/4 — 금액·실존매장·운영수치 복원은
검출, 중립 대조(라벨만 변경)는 생존.

> ⚠️ **남은 같은 부류**: `inquiries`는 live 표면(`/api/inquiries`)이지만 **정적 폴백**에
> `열린 문의 1` · `평균 응답 2시간` · `오늘 09:03 기록`이 남아 있다. 폴백이라 평소엔 안
> 보이지만, 상류가 죽으면 정확히 그 순간에 가짜 숫자가 뜬다. 센서 범위 밖으로 뒀다 —
> live 표면의 폴백을 어떻게 다룰지는 별도 판단이 필요하다.

> 🔴 **2026-08-16 정정** — Phase 1은 "⛔ 미착수(P1·P5·B1 선행)"로 분류돼 있었으나 **틀렸다.**
> `71` §C.4가 *"절차가 확정될 때까지 보수적 기본값으로 두고 구현한다"* 를 정했고 P1·P5·[R2]
> 모두 문서에 구체적 권고값이 있다. **미결을 착수 금지로 읽은 것이 유일한 차단 사유였다.**
> 실제로 남은 외부 차단은 1.7(PG 벤더)뿐이다.

---

### 0.5 프로덕션 준비도 진단 (2026-08-16, GCP 마이그레이션 제외)

**숫자 하나로 뭉치면 오해를 부른다. 두 축으로 나눈다.**

| | 코드 완성도 | 운영 검증 |
|---|---|---|
| 백엔드 | 높음 — OpenAPI 경로 **163**, 테스트 **3,718**(실패 0 · skip 23) | **0** — hosted 환경에서 한 번도 안 돌았다 |
| 프론트 | 중상 — 표면 **24개 중 21개** 실배선, 웹 테스트 **110** | **0** — `web/.env.local` 부재로 BFF 전량 503 |

**실측으로 확인한 건강한 것**

- **prod 하드 실패 가드 12개 이상** — pepper·service DSN·canary salt·artifact manifest·
  MCP·sandbox·HMAC·outbox dispatcher가 전부 `APP_ENV=prod`에서 부팅을 거부한다.
  조용한 fail-open이 아니다(`composition.py`).
- **`/api/test/*` 이중 가드** — `NODE_ENV === 'production'` 이거나 `E2E_MOCK !== '1'` 이면
  404. 세션 발급은 `timingSafeEqual` 시크릿 대조까지 요구한다. `isE2EMockEnabled()`도
  프로덕션 빌드에서 구조적으로 꺼진다.
- **게이트 스크립트 5종의 `--help` 트레이스백은 결함이 아니다** —
  `production-only` / `set STOREOS_LOCAL_MIGRATIONS=1` / `production model provider
  credentials are required`. 권한 없는 실행을 거부하는 fail-closed다(import 에러 아님).
  다만 `--help` 조차 막혀서 플래그를 보려면 env를 세팅해야 하는 건 사용성 흠이다.

**이번에 고친 결함**

- `api/onboarding.py`가 API 계층에서 **유일하게** 세션 범위 GUC(`set_config(…, false)`)를
  쓰고 있었다 — 나머지 20여 라우터는 전부 `GucTenantScope`(`is_local=true`)다. 커넥션 풀이
  들어오면 앞 사용자의 테넌트가 다음 요청으로 샌다. 정본으로 교체했다.
  > 대조: `runtime/checkpointer.py:80`의 세션 범위는 **결함이 아니다.** 테넌트별 전용
  > 커넥션이고, `PostgresSaver`가 자기 트랜잭션을 열기 때문에 트랜잭션 로컬로는 증발한다.
  > 같은 문자열이 한쪽에선 버그, 한쪽에선 필수다 — grep 결과만으로 판정하면 틀린다.
- OpenAPI 생성 TS 계약이 낡아 게이트가 빨갰다(경로 157 → **163**, 스키마 258 → **275**).
  ⚠️ 그런데 그 실패가 **`pytest | tail` 파이프에 종료코드를 먹혀 `exit 0`으로 보고**되고
  있었다. 배경 검증은 파이프 대신 파일로 받고 `${PIPESTATUS[0]}`를 찍는다.

**남은 차단은 전부 코드 밖이다** — 1.7(B1 PG 벤더) · 2.1(RN 렌더러 = 팀 판단) ·
2.3(Supabase 콘솔) · 2.4(B10) · 4.x(외부·타 PLAN) · 5.1(B3) · 5.2~5.5(자격증명·**노출 키 폐기**).

---

## 1. PLAN_47이 소유하는 것 / 위임하는 것

**소유**: 프론트↔백 결선 활성화 · 온보딩/인증 수직 슬라이스 · 정적 표면의 live 전환 ·
모바일 모듈 분해 · 출시 순서.

**위임**(충돌 시 아래가 이긴다):

| 위임 대상 | 소유 |
|---|---|
| PLAN_34 | 배포 토폴로지·Cloud Run/Scheduler·관측 싱크 배포(A.13) |
| PLAN_36 | LAB-01 정확도·자격 노출과 **노무사 Ed25519 서명** |
| PLAN_27/28 | 런타임 상태머신·승인/outbox 원자성·readiness manifest |
| PLAN_32 | OKF 인입·검색 메커니즘 |
| `docs/application/` | 화면 명세·IA·API 계약·정책 결정의 **정본** |

---

## 2. Phase 0 — 전선을 꽂는다 (차단 없음, 최우선)

> 사람 결정이 **하나도 필요 없는데** 제품 전체를 켜는 구간이다. 그래서 맨 앞이다.

- [x] **0.1 B1 해소** — `backend-deploy.yml`이 정의되지 않은 `LANGFUSE_OTLP_ENDPOINT`·
      `LANGFUSE_PUBLIC_KEY`를 참조해 rollout step이 `unbound variable`로 즉사하던 것을 수정.
      유입=`461b1ae`(LangSmith 제거)에서 소비처만 바꾸고 정의를 안 옮김.
      회귀 센서 `test/harness/test_workflow_env_parity.py`(M56 DETECTED).
- [x] **0.2 결선 계약 문서화** — 원인을 특정했다: **값은 있는데 닿지 않는다.**
      Next는 `web/`에서 실행돼 `web/.env.local`만 읽는데 `web/`에는 env 파일이 **하나도
      없었고**, Supabase 값은 레포 **루트** `.env.local`에 있었다. `STOREOS_API_URL`은
      어디에도 없다(루트 `.env`·`.env.example` 모두 빈 값). 그래서 manager BFF 전 라우트가
      `manager_upstream_not_configured` 503이다.
      신규 `web/.env.example` + 센서 `test/harness/test_web_env_key_parity.py`.
      🔒 루트 `.env`를 web으로 끌어오지 않는다 — `SUPABASE_SERVICE_ROLE_KEY`가 거기 있다.
      **잔여(사람)**: `cp web/.env.example web/.env.local` 후 값 입력 → `pnpm dev`로 육안 확인.
- [x] **0.3 결선 센서** — `test/harness/test_bff_backend_path_parity.py`(37 케이스).
      BFF가 프록시하는 상류 경로 35개가 백엔드 OpenAPI 157개에 실재하는지 대조한다.
      동적 디스패치 2개(`${command}`·`${resource}`)는 BFF 허용목록으로 펼쳐서 본다.
      **현재 parity 100%** — 계약은 이미 맞아 있었고 빠진 건 설정이었다.
      M60(백엔드 경로 개명) DETECTED.
      > ⚠️ 경로 **존재**만 본다. 스키마·권한·실제 데이터 흐름은 못 본다. 그건 실 Supabase
      > 자격증명이 있어야 도는 스모크의 몫이고, 그 자격증명은 사람이 준다(지어내지 않는다).
      > 이 센서는 그 스모크가 생기기 전까지 **지금 CI에서 도는** 유일한 결선 방어선이다.
- [x] **0.4 모바일 테스트를 CI로** — `e2e.yml` `web-quality`에 `pnpm --dir mobile test` 추가.
      21건이 로컬에서만 돌고 있었다(CI는 mobile을 typecheck만 했다).
      통과하는 테스트를 안 돌리는 것은 없는 것과 같다.
- [x] **0.5 B2 — 웹 배포 경로 신설** (실제 빌드·기동으로 검증)
      - `deploy/web/Dockerfile`(신규): pnpm 워크스페이스 인지, standalone 런타임, non-root.
        **실측**: 이미지 383MB, `/login` 200, `/` 307, uid=1000(node).
      - `web/next.config.ts`: `output: 'standalone'` + `outputFileTracingRoot`(워크스페이스라
        루트가 `web/` 위에 있어 미지정 시 Next가 추론을 틀린다).
      - `.github/workflows/web-deploy.yml`(신규): WIF·digest 고정·Trivy HIGH/CRITICAL 차단·
        **무트래픽 후보에서 `/login` 200 확인 후** 승격. `workflow_dispatch` 전용.
        게이트로 부르려고 `e2e.yml`에 `workflow_call:`을 열었다(없어서 호출 불가였다).
      - 센서 `test/harness/test_deploy_paths_exist.py` — 선언된 서비스마다 Dockerfile과
        빌드 워크플로가 실재하는지. **없는 것은 실패하지 않는다**는 부류를 막는다. M63 DETECTED.

> 🔴 **B2에서 같이 발견해 고친 것 — `.dockerignore`가 `web/.env.local`을 못 막았다.**
> `.dockerignore` 패턴은 컨텍스트 루트 기준이라 `.env`/`.env.*`는 **루트만** 가린다.
> web 이미지는 `COPY web web`을 하므로 그대로 뒀으면 Supabase 값이 이미지에 구워졌다.
> `**/.env`·`**/.env.*` 추가. `**/.next`도 함께 제외했다 — 로컬 `next dev` 산출물이
> 빌드 컨텍스트로 들어가면 낡은 파일이 섞인다(실제로 그것 때문에 로컬 빌드가 죽었다).
> 실측 확인: 최종 이미지에 `.env*` 파일 0건.

> ⚠️ **`NEXT_PUBLIC_*`는 빌드 시점에 번들에 박힌다 — 런타임 env로 못 고친다.**
> `LoginForm.tsx`가 `'use client'`라 이 둘이 빌드에 없으면 **로그인만 조용히 깨진 이미지**가
> 나온다. Dockerfile이 값 없으면 빌드를 실패시키고, 워크플로도 배포 전에 검증한다.
> 실측으로 확인했다 — 번들 청크에서 주입한 더미 키를 찾았다.

**Exit**: 로컬에서 웹→백엔드로 실데이터가 흐르고, 그 사실을 mock 없는 테스트가 지킨다.
→ **계약·이미지·배포 경로는 닫혔다. 잔여는 `web/.env.local` 값 입력(사람)과 실 rollout.**

### 2.1 🔴 런타임 활성화 결함 — 2026-08-16 재조사에서 추가 확인

앞의 B1~B3와 **독립적인** 차단이다. 전부 "조립은 됐는데 아무도 부르지 않는다" 부류다.

| # | 결함 | 근거(실측 확인) | 영향 |
|---|---|---|---|
| **B4** | **prod `/readyz`가 통과할 수 없다.** `soft_memory_retention` 의존이 prod 분기(`if _is_prod():`)에서 항상 `False`다 — `soft_memory_retention_ready` 파라미터(`composition.py:3483`)가 `None`이면 하드코딩 `False`(`:3573`)인데, `main.py:231-238`이 그 인자를 **넘기지 않는다**(mcp·sandbox·outbox는 넘긴다) | `composition.py:3483,3573` vs `api/main.py:231-238` | Cloud Run 헬스 프로브가 영구 실패 → **배포 자체가 성립 불가**. PLAN_44가 soft memory를 지우면서 readiness 항목만 남긴 잔해 |
| **B5** | **`/tick`이 구동할 대상을 만들 수 없다.** 의도된 생산 경로는 F03 근무표 승인 준비(`api/schedules.py:2644` → `create_product_workflow` → `graph_runs` + `schedule_approval_runtime_links`)인데, **`create_product_workflow`를 구현한 클래스가 하나도 없었다.** Protocol 선언(`schedules.py:71`)과 호출(`:2644`) 두 곳에만 존재했고, `build_schedule_service(runtime_gateway=None)` 기본값을 `main.py`가 그대로 받아 `self._runtime is None` → 생성 분기가 **죽은 코드** | `create_product_workflow` 전 레포 출현 2곳(선언·호출) · `main.py:267`이 인자 없이 호출 · `RUNTIME_CANARY_SALT_VERSION`은 배포 워크플로가 세팅하지만 **읽는 Python 0건** | 큐가 영원히 비어 driver가 claim할 것이 없다. 에이전트 런타임이 **장식**이 된다 |
| ~~**B6**~~ | ~~집행 불가~~ → **재분류: 결함 아님, 컷오버 대기(2026-08-16 실측)**. patrol에 `execute`가 없는 것은 **설계**다 — 사람 없는 배치에서 인터럽트는 승인이 아니라 정지일 뿐이다(`apps.py` docstring). 그리고 `executor_seam`은 이미 `test_donor_reachability.py:_AWAITING_CUTOVER`에 **소유 PLAN과 함께 등재**돼 있다 | `agents/apps.py:100-107` · `test_donor_reachability.py:55` | **PLAN_45 Phase 3.5(concierge 컷오버)가 소유.** concierge는 HITL이 붙어 사람이 있는 표면이 필요하고, 그 표면이 아직 없다 |
| ~~**B7**~~ | **`run_source_watch` 미배선인데 `run_source_health_check`는 배선됨** | `composition.py:2249` vs `:784` | ✅ **종료(2026-08-16, §2.1.3)**. (구) 신선도를 **갱신할 주체가 없는 채로 판정만** 하므로 전 소스가 영구 stale(`_SOURCE_STALE_AFTER=48h`) |
| **B8** | 지식평면 미배선 — `build_knowledge_retrieval`·`build_knowledge_ingestion` **src 호출자 0** (`build_okf_adapter`는 composition 내부에서만 불린다). ⚠️ `build_knowledge_ingestion`은 **테스트 참조도 0**이다 | `composition.py:3375,3402` · src 참조 0 실측 | **실재 공백이지만 한 줄 배선이 아니다.** 검색축은 PLAN_46 Phase 6.1(툴 등록·티어 판정), 인입축은 **PLAN_32 A10**(Cloud Run Job 워커)이 소유한다. OKF는 도너 검색(Tavily)과 **다른 축**이라 `grounding`(=`ModelGrounding`, 이미 배선됨)으로 대체되지 않는다 |
| ~~**B9**~~ | ~~`build_automation_event_worker`가 `return None`이라 `automation_inbox`를 아무도 소비하지 않는다~~ → 🔴 **진단이 두 군데 틀렸다(2026-08-16 실측)** | `0024_automation_registry.sql:1-3` · `operations.py:2934` · `dashboard.py:188` | ① `automation_inbox`는 **검토함 UI와 대시보드 집계가 소비 중**이다. ② cron 미호스팅은 결함이 아니라 **마이그레이션 헤더가 선언한 경계**다 — *"does not host cron jobs, consume an external event bus, or dispatch any side effect."* 자세히는 §2.1.4 |

> 🔑 **이 6건은 "미구현"이 아니라 "미배선"이다.** 부품은 전부 있고 테스트도 초록이다.
> 그래서 어떤 스위트도 이걸 잡지 못했다 — 각 부품은 자기 자리에서 정상이기 때문이다.

**우선순위**: B4 → B5 → B2 → B3가 배포 임계경로다. B4·B5는 코드이고 **사람 결정이 필요 없다.**

#### 2.1.1 B4 종료 (2026-08-16, `d9d22bc`)

문지기를 **치웠다**. probe 배선은 오답이었다 — PLAN_44가 soft memory 층을 지웠고
(`agent_soft_memory` 참조 0 · 보존 성공 기록 0 · `memory_sweeper` production 호출자 0),
`app.soft_memory_retention_ready()`는 health 행 없는 tenant가 하나라도 있으면 false라
성공을 적는 주체가 없는 한 **영원히 false**다. 배선했으면 같은 결함을 더 그럴듯하게 남겼다.

회귀 방지 = **`test/harness/test_readiness_gate_reachability.py`**(신규). `False if <param> is
None` 하드 실패 기본값을 AST로 모아 `create_app`이 넘기는 키워드와 대조한다.
대조 실험 M57c로 필요성을 실증했다 — 의존을 추가하고 공급자를 빠뜨린 뒤 기존 두 테스트의
기대 dict만 맞춰 주면 **기존 전부 GREEN, 새 센서만 RED**다. B4가 실제로 들어온 경로다.

> 📎 `.github/workflows/backend-deploy.yml:544`의 `SOFT_MEMORY_RETENTION_MAX_AGE_SECONDS=300`은
> 이제 아무도 읽지 않는다. 배포 사인오프 전에 정리한다(무해하지만 오해를 남긴다).

#### 2.1.2 B5 종료 (2026-08-16)

**앞선 근거가 틀렸다.** "`.create(` 호출 0건"은 grep 산물이었다 — 실제 경로는
`create_product_workflow`였고, 소비자·큐·링크·claim 가드는 **이미 완성돼 있었다.**
빠진 것은 구현체 하나였다. 결론(큐가 빈다)은 유지되지만 원인은 다르다.

- 신규 `src/infrastructure/runtime/product_workflow_gateway.py` — 준비 → frozen graph run 번역만.
- 신규 `composition.build_product_workflow_gateway` — `RUNTIME_CANARY_SALT_VERSION`을 **처음
  실제로 읽는다**. prod에서 미설정이면 기동 실패(빈 큐로 조용히 사는 것보다 낫다).
- `composition.build_runtime_policy_provider` 추출 — 🔒 정책은 **run 생성 시점에 얼고**
  `/tick`이 그대로 복원해 집행한다. 생성자가 둘이면 집행 정책이 갈라지므로 정의를 하나로 묶었다.
- `api/main.py`가 그 게이트웨이를 `build_schedule_service`에 주입 — 죽어 있던 분기가 살아난다.

검증: `test/integration/test_product_workflow_gateway_pg.py`(실 PG) — 생성·멱등·정책 동결,
**준비 매장 vs 승인자 매장 결속**, 그리고 링크 전 claim 거부 → 링크 후 claim 성공까지
**진짜 `PostgresRunQueue`로** 확인한다. `product_preparation` claim 가드를 언급한 테스트는
그전까지 레포에 **0건**이었다.

> ⚠️ **B5는 큐를 채운 것이지 루프를 닫은 것이 아니다.** 생성되는 run은 `peo01`인데
> 지시 매핑은 `mon03`뿐이라(`agents/instructions.py`) driver가 fail-closed 한다.
> "아무 일도 안 일어남"이 "run이 생기고 명시적으로 멈춤"으로 바뀐 것 — 진전이지만
> 집행 루프는 **B6**가 소유한다.

#### 2.1.3 B7 종료 (2026-08-16)

**부품이 아니라 명령이 없었다.** `run_source_watch`는 구현·조립테스트(`test_source_watch_assembly.py`)가
다 있는데 **부르는 것이 0건**이었고, 짝인 `run_source_health_check`만 `/tick` 경로에
배선돼 있었다(`composition.py:2311`). 판정만 돌고 갱신이 안 도니 전 소스가
`_SOURCE_STALE_AFTER=48h`를 넘겨 영구 stale이 된다 — 그리고 **상시 참인 경보는 곧 무시된다.**

문서(`PLAN_34`)는 "주기 호출은 Cloud Run Job이 소유한다"고 적었지만 **칠 명령이 없었다.**
스케줄러를 만들어도 부를 대상이 없다. 이건 이 레포에서 반복된 부류다 —
*문서에 적은 실행 명령은 한 번은 그대로 쳐본다.*

- 신규 `scripts/workers/run_source_watch.py` — 🔒 **service-role DSN 필수, app DSN 폴백 없음**
  (`watch_*`는 app에 SELECT만 있다, `0073:65-66`). 소스 실패·빈 결과는 **비정상 종료**한다
  — 초록으로 끝나면 Job은 성공인데 stale은 계속돼서 지금과 똑같아진다.
- 팩토리를 람다가 아니라 `ServiceConnFactory` 클래스로 둔 이유: **테스트가 어떤 DSN으로
  만들어졌는지 볼 수 있어야** 이음매가 검증된다. 람다면 app DSN을 넘겨도 통과한다.
- `.env.example`에 `STOREOS_SERVICE_DSN` 문서화(미설정 시 `STOREOS_MIGRATION_DSN` 사용 —
  **실제로 배포된 소유자 롤 시크릿**이 그것이다).
- 신규 `test/unit/deploy/test_source_watch_entrypoint.py` 7건. **뮤테이션 4회로 탐지 실증**:
  app DSN 폴백 허용 → 탐지 · 실패를 0으로 → 탐지 · 빈 결과를 성공으로 → 탐지 ·
  팩토리를 람다로 → 탐지. 스크립트 원상 복구 확인.
  `test/harness/test_scripts_are_runnable.py`가 신규 스크립트를 **자동으로** 집어 실행 가능성을 잰다.

**잔여(사람 · PLAN_34 소관)** — Cloud Run Job + Scheduler 생성. 기존 패턴 그대로다:

```
gcloud run jobs deploy storeos-source-watch   --project "$PROJECT_ID" --region "$REGION" --image "<api digest>"   --service-account "$MIGRATION_SERVICE_ACCOUNT"   --network "$GCP_VPC_NETWORK" --subnet "$GCP_VPC_SUBNET" --vpc-egress private-ranges-only   --command python --args scripts/workers/run_source_watch.py   --set-env-vars "APP_ENV=prod"   --set-secrets "STOREOS_MIGRATION_DSN=${MIGRATION_SECRET_REF},BIZINFO_SERVICE_KEY=<ref>"   --tasks 1 --max-retries 1 --task-timeout 10m
```

주기는 **일 1회**면 충분하다 — SLO가 48h이고 "연속 2회 실패"부터 위반으로 보기 때문이다.

> ⚠️ **자매 진입점은 아직 같은 상태다.** `ingest_bizinfo_grants`·`ingest_law`도 src 안에
> 함수만 있고 주기 호출자가 없다. 그쪽은 `repo`/`scope`/OKF 어댑터 조립이 더 필요해 이번에
> 묶지 않았다 — **없는 것을 있는 척하지 않으려고 적어 둔다.**

#### 2.1.4 B9 재분류 — 결함이 아니라 **선언된 경계** (2026-08-16 실측)

B9의 진단은 두 군데가 틀렸다. 고치려 들면 **스키마가 선언한 경계를 넘게 되므로** 기록해 둔다.

**① `automation_inbox`는 소비되고 있다.** 소비자는 워커가 아니라 **사람의 검토함**이다:

| 소비 지점 | 무엇을 하나 |
|---|---|
| `operations.py:2934` `list_automation_inbox_route` | 검토함 목록 |
| `dashboard.py:188` | 매장별 대기 건수 집계 |

**② cron 미호스팅은 결함이 아니라 설계다.** 마이그레이션 첫 세 줄이 직접 말한다:

    -- PLAN_07 WS-7 / PLAN_33 P3: local durable automation registry.
    -- This is intentionally a registry + review-inbox boundary only.  It does not
    -- host cron jobs, consume an external event bus, or dispatch any side effect.

`build_automation_event_worker`의 `return None`은 그 경계와 **일치한다.** 이벤트 라우트도
같은 방향으로 fail-closed다 — `judge_passed=False`를 고정하고 `auto_execute` 경로에서
`PermissionDenied("automation execution is not enabled")`를 던진다(`automation.py:539-570`).

**진짜 잔여는 더 좁다** — `SCHEDULE` 자동화를 만들 수는 있는데 **발화 경로가 없다.**
`fire_automation`의 production 호출자는 EVENT 라우트 **하나뿐**이다. 다만:

- 제품 표면에는 **노출돼 있지 않다**(web·mobile에서 `triggerKind` 참조 0 — 생성 타입 정의뿐).
- 따라서 지금은 **API 직접 호출자만 닿는 이론적 공백**이고, 고객이 만들 수 있는 무동작 기능은 아니다.

**결론**: 배선으로 풀 문제가 아니다. cron 디스패처를 만드는 것은 위 경계를 여는 **결정**이고
(다중 tenant 스윕·cron 창 멱등키·서비스 principal 잠금이 따라온다), 소유는 `PLAN_33`/`PLAN_07`이다.
**이 플랜에서는 B9를 결함 목록에서 내린다.**

---

## 3. Phase 1 — 온보딩 수직 슬라이스 (최대 덩어리, 그린필드) **[D10 2026-08-16 재작성]**

> 🔴 **인증이 빠지면서 이 Phase가 절반으로 줄었다.** 도메인 7종 → 3종, 포트 4종 → 2종,
> 마이그레이션은 신규 테이블 8종 → **기존 테이블 확장 2건 + 신규 1건**. 상세 계약은
> [`PLAN_48`](PLAN_48_verification_removal.md) · `24` §3.
> **착수 전 확정 필요**: ~~R5·D8-e~~ **해소** → **P1(Lite 기능 목록)·P5(권한표)·B1(요금·PG)**.

- [x] 1.1 도메인 — **`src/domain/entities/onboarding.py` 완료(2026-08-16)**
      ~~`LegalHolder`·`BusinessVerification`·`HolderStoreProof`·`CanonicalStore`·`StoreClaim`~~ **소멸 [D10]**
      - `Store`(주소·정규화·`map_state`·`onboarding_state`) · `BillingSubscription` ·
        `Entitlement`/`EntitlementState` · `ProvisionalWorkspace` + 상태·사건 enum 4쌍.
        (PLAN_70 Phase 2에서 `Store`·`BillingSubscription`·`ProvisionalWorkspace`와 워크스페이스 상태·사건 enum 쌍을 제거, 필요하면 git 이력에서 복원)
      - 🔒 **전이는 표 하나에 모였다**(`24` §4 원칙 1 *"라우터에 분산 금지"*). 표에 없는
        조합은 `IllegalTransition` 이다 — "변화 없음"으로 흘리면 호출자가 성공으로 읽는다 [R7].
      - 🔒 **`PAYMENT_ACTIVE` 로 들어가는 문은 결제 성공 둘뿐**(신규·연체 회복). 이게
        D-day 게이트의 실체다. `CANCELLED` 는 종단이다.
      - 🔒 **`[구현 판단 필요]` 값은 도달 불가로 남는다**(`24` §4 원칙 4) —
        `MATCH_MANUAL_REVIEW`[R9]·`STORE_FAILED_RETRYABLE`[R10]. `UNREACHABLE_BY_DESIGN`
        센서가 전 표를 훑어 강제하고, **반대편 대조**(나머지는 전부 도달 가능)를 함께 잰다.
      - 🔒 `BillingSubscription` 에 **요금 수치가 없다** — B1(사람) 소관이라 미리 박으면
        확정 시 두 곳이 어긋난다. 필드 부재를 테스트가 고정한다. (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
      - 검증 = `test/unit/domain/test_onboarding_entities.py`(24건, PLAN_70 Phase 2 이후 15건). 뮤테이션 8/8 검출
        (게이트 우회·해지 부활·무변화 흘림·도달불가 부활 등), 중립 대조 1/1 생존.
- [x] 1.2 마이그레이션 + RLS — **`0074_onboarding_store_billing.sql` 완료(2026-08-16)**
      - `stores` 확장(`address`·`address_normalized`·`map_place_ref`·`map_state`·
        `onboarding_state` + 상태 CHECK) · `staff.phone_hash` · `billing_subscriptions`
      - 🔒 **`canonical_key UNIQUE`·`uq_store_claims_single_active`를 만들지 않았다.**
        유사 조회 인덱스 2종은 **NON-UNIQUE** 다 — `ix_stores_similar`·`ix_staff_phone_hash`.
      - 🔒 **`billing_subscriptions` 는 app 롤에 SELECT 만 준다.** 에이전트 경로가 스스로
        `PAYMENT_ACTIVE` 를 쓸 수 있으면 D-day 게이트가 무의미해진다.
      - 기존 `stores` 행은 `onboarding_state='STORE_ACTIVE'` 로 둔다(이미 쓰이는 매장이다).
        신규만 `STORE_DRAFT` 로 시작하고 애플리케이션이 명시 지정한다.
      - 검증 = `test/integration/test_onboarding_store_billing_schema.py`(실 PG 9건).
        하네스 센서가 **선언**을 본다면 이쪽은 **적재된 DB가 실제로 그렇게 동작하는지**를
        잰다 — 같은 정규화 주소로 두 매장, 같은 전화 해시로 두 직원을 실제로 넣어 본다.
        공허한 통과 방지로 "app 롤이 **읽기는** 된다"를 함께 고정했다(쓰기 거부가 테이블
        부재 때문이 아님을 확인).
- [x] 1.3 포트 + 모의 어댑터 — **완료(2026-08-16)**
      ~~`IdentityVerificationPort`(PASS)·`BusinessRegistryPort`(국세청)·`OcrPort`~~ **소멸 [D10]**
      - 계약 = `src/domain/interfaces/ports/onboarding.py`, 재수출 = ports `__init__`,
        sentinel = `test_runtime_contracts.py`(HARNESS_PROTOCOL §5 3곳 동기화).
      - 🔒 **결제 결과가 boolean 이 아니다** — `PaymentOutcome{SUCCEEDED,DECLINED,UNAVAILABLE}`.
        *"카드가 거절됐다"* 와 *"PG 에 못 닿았다"* 는 사용자가 할 일이 다르다. 뭉개면
        장애 중에 점주에게 "카드를 확인하세요"를 띄운다(`01` R-E: PG 장애 = 신규 가입 중단).
      - 🔒 `opens_the_gate` 는 **성공 + 토큰**을 함께 요구한다. 토큰 없이 활성화하면
        다음 청구가 불가능한 유료 구독이 선다.
      - 🔒 지도는 **후보를 여럿** 돌려준다 [D3] — 한 건이면 그게 곧 확정이 되고, 후보
        선택 화면이 실 어댑터 전환 때 처음 발화한다.
      - 모의 = `src/infrastructure/drivers/onboarding_mock.py`. ⚠️ **모의의 진짜 위험은
        틀린 값이 아니라 운영에서 켜지는 것**이다 — 둘 다 **생성 시점에** `APP_ENV=prod`
        를 거부한다(호출 시점이면 이미 "결제 가능한 서버"로 기동한 뒤다).
      - 검증 = `test_onboarding_mock_adapters.py`(17건). 뮤테이션 8/8 검출 — 특히
        가드를 `== "prod"` 직접 비교로 바꾸면(=`production` 별칭 누락) 잡힌다.
- [x] 1.4 API — **`src/infrastructure/api/onboarding.py` 완료(2026-08-16)**
      6경로: `/v1/onboarding/status` · `/v1/onboarding/stores`(GET·POST+`similar`) ·
      `.../{id}/commit` · `/v1/billing/subscriptions` · `/v1/me/entitlements` ·
      `/v1/onboarding/staff-phone`. 조립 = `build_onboarding_service`, 등록 = `main.py`.
      - 🔒 유사 매장은 **409가 아니라 200 + `similar[]`** 다 — 오류가 아니라 질문이다
        (`23` §2.3.1). 스키마도 같은 결정을 하고 있다(`ix_stores_similar` NON-UNIQUE) —
        여기서 409를 쓰면 **코드가 스키마의 결정을 뒤집는다**.
      - 🔒 **conn factory 가 둘이다.** `0074`가 `billing_subscriptions`에 app 롤 SELECT만
        준 것이 D-day 게이트의 근거인데, 하나로 합치면 그 경계가 코드에서 풀린다.
        서비스 롤 해석은 `batch_env`(app DSN 폴백 금지)를 재사용한다.
      - 🔒 `commit`은 **결제 활성 + 지도 확정** 둘 다 요구한다. 지도 미확정 커밋은
        사용자가 고른 적 없는 좌표를 확정하는 것이다.
      - 🔒 남의 tenant는 **403이고 404와 가르지 않는다** — 가르면 그 매장의 존재가 샌다.
      - 🔒 `ddayAt`은 서버가 절대시각으로 준다(`23` §2.1 "클라이언트 계산 금지").
      - 검증 = `test/integration/test_onboarding_api_pg.py`(23건, 실 PG) +
        `test/unit/test_onboarding_composition.py`(9건, 조립 이음매).
      - 🔴 **뮤테이션이 테스트 공백을 하나 찾아냈다**: `opens_the_gate`를 `outcome ==
        SUCCEEDED`로 바꿔도 처음엔 **검출되지 않았다** — 모의 PG가 "성공인데 토큰 없음"
        조합을 만들지 않아 그 이음매가 무검증이었다. 포트 단위로는 덮여 있었으므로
        *"양쪽이 각각 GREEN이어도 접합부는 아니다"*의 사례다. 스텁 게이트웨이로 그
        조합을 만드는 테스트를 추가해 8/8 검출로 닫았다.
      - 등록 확인은 `app.routes`가 아니라 **`app.openapi()`** 로 한다(전자는 이 레포에서
        경로 수를 잘못 보고한 적이 있다).
- [x] 1.5 게이트 평가기 — **`src/domain/services/feature_gate.py` 완료(2026-08-16)**
      - `21` §3.1 2단 평가. D10 으로 **1단 술어만 교체**됐다: `CLAIM_ACTIVE + GRANT_ACTIVE`
        → `STORE_ACTIVE + PAYMENT_ACTIVE` [D1]. 2단(Role·위임)은 형태 그대로다.
      - 🔒 **테넌트 경계를 역할·결제보다 먼저 묻는다.** 뒤에 두면 "항상 열림"인 F09 가
        교차 테넌트 구멍이 된다.
      - 🔒 `entitlements_for` 는 남의 매장이면 **목록 자체를 만들지 않는다**(`CrossTenantAccess`).
        전 기능 `LOCKED_*` 로 돌려주면 그 매장의 **존재와 결제 상태**가 샌다.
      - 🔴 **정정**: 초안은 `OPERATOR = Lite ∪ 항상열림`(F01 포함)이었으나 `32` §3 은
        *"F02·F03·F04·F09 수행"* 으로 명시하고 `41` 은 **F01 = `(owner)/today` 점주
        브리핑**으로 못박는다. "Lite = OPERATOR"로 뭉치면 매니저가 점주의 결정 카드·승인
        대기를 본다. → `_OPERATOR_FEATURES` 를 명시 목록으로 좁혔다.
      - 🔒 `AccountRole`(ADMIN/OPERATOR)은 `value_objects.enums.Role`(SPEC §5.4 RBAC)과
        **다른 축**이라 이름을 갈랐다. 겹치면 다음 사람이 섞어 넣고, 이 게이트는
        fail-closed 라 **전 기능이 조용히 잠긴다**.
      - 검증 = `test/unit/domain/test_feature_gate.py`(27건). 뮤테이션 7/7 검출, 중립 대조 생존.
- [x] 1.6 유예기간 — **`src/domain/services/grace_period.py` 완료(2026-08-16)**
      - 🔒 **`14 * 24h` 가 아니라 KST 달력 일자**다 [C1]. 그리고 서버는 UTC 로 돈다 —
        **KST 00:00~09:00 은 UTC 날짜가 하루 뒤처진다.** `now.date()` 로 세면 그 9시간
        동안 만료가 하루 밀리고 D-13·D-1 알림이 엉뚱한 날 나간다. 같은 순간을 5개
        시간대로 표현해 **같은 답**이 나오는지 잰다.
      - 🔒 tz 없는 시각은 거부한다 — UTC 로 가정하든 로컬로 가정하든 절반은 틀린다
        (`23` [L4] *"클라이언트 시계 불신"*).
      - 🔒 안내는 **정확히 그 날만** 발화한다. "N일 이하"면 D-1 안내가 만료까지 매일
        나가고, 소음은 무시된다.
      - **[R2] 미결 처리**: `D-13` 이 ⓐ 가입 익일인지 ⓑ 13일차인지 확정 전이라,
        `03` §R2 의 권고(ⓐ + D-1 추가)를 기본값으로 두고 **수치를 전부 `GracePolicy`
        필드로** 뺐다. env 외부화 = `src/infrastructure/onboarding_config.py`
        (`STOREOS_GRACE_DAYS`·`STOREOS_GRACE_NOTICE_DAYS_REMAINING`). ⓑ로 확정돼도
        재배포가 아니라 env 교체다.
      - 🔒 기간만 줄이고 안내일을 안 주면 **기동에서 막는다** — 기본 안내일을 조용히
        버리면 알림이 하나로 줄고 아무도 모른다. 에러가 고칠 노브를 이름으로 말한다.
      - 검증 = `test_grace_period.py`(26건) + `test_onboarding_config.py`(12건).
- [ ] 1.7 실 어댑터 — **지도 · 결제 PG**. ⚠️ 결제가 D-day 단일 관문이라 **PG 장애 = 신규 가입
      중단**이다(`01` R-E) — 모의 PG로 M1을 완성하고 벤더 전환은 설정 교체로 흡수한다
      > **차단: B1**(요금·PG 벤더 선정, 사람). 계약(`PaymentGatewayPort`)과 모의는 서 있고
      > 실 어댑터만 없다. 🔒 그 사이 모의는 **prod에서 조립 자체가 거부된다**(2중:
      > `build_onboarding_service`의 env 검사 + `MockPaymentGatewayAdapter.__init__`).
- [x] 1.8 직원 **전화번호 해시** [D4] — **`src/domain/services/staff_identity.py` 완료(2026-08-16)**
      - 감지하되 **막지 않는다**. 미감지 시 10h+10h가 각각 15h 미달로 잡혀 **주휴수당이
        빠진다**(5인 기준도 4명+4명으로 분리). 즉 급여 정확성 문제다.
      - 🔴 **계획서보다 강한 요구를 넣었다**: 계획서는 "원문 미저장"만 말하는데, 한국
        휴대폰 번호는 경우의 수가 **10^8** 이라 평문 SHA-256 이면 전수 계산으로 전부
        복원된다 — 되돌릴 수 있는 값은 저장한 것과 같다. → **HMAC + 필수 pepper**
        (기본값 없음. 기본값이 있으면 "설정 깜빡함"이 조용히 무보호가 된다).
      - 🔒 정규화 실패를 빈 문자열로 흘리지 않는다 — 오타 둘이 같은 해시가 되면 서로
        남남인 두 사람이 동일인 후보로 붙는다(미검출보다 나쁘다).
      - 검증 = `test_staff_identity.py`(28건). 뮤테이션 8/8 검출(중립 대조 생존) —
        평문 sha256 전환·약한 pepper 허용·`+82` 변환 제거가 전부 잡힌다.

**Exit**: 신규 가입 → Lite → D-day → 매장 확정 → 결제 → 기능 해제가 E2E로 완주.

---

## 4. Phase 2 — 프론트 골격

- [ ] 2.1 모바일 모듈 분해 — `app/index.tsx` → `(onboarding)`/`(staff)`/`(owner)` 라우트 그룹.
      **`mobile/lib/` 로직 계약은 불변**
      > 🔴 **선행 필요(2026-08-16 실측)**: `app/index.tsx`는 **2118줄인데 테스트가 0건**이다.
      > `mobile/package.json`의 `test`는 `node --test lib/*.test.mjs` — **`lib/`만** 덮고 화면은
      > 안 덮는다(21건 전부 lib). 즉 이 분해는 **타입체크 외에 안전망이 없다.**
      > 눈감고 2118줄을 쪼개면 "했는데 안 된" 상태가 조용히 남는다.
      > **선행**: RN 테스트 렌더러 도입(현재 없음) 또는 화면 characterization 테스트.
      > 그 전까지 **화면 분해(라우트 그룹)** 는 착수하지 않는다 — 착수 순서 문제이지
      > 우선순위 문제가 아니다.
      >
      > ✅ **다만 안전망 안에서 할 수 있는 절반은 했다(2026-08-16)**: 화면 안의 **순수 로직을
      > `lib/`로 추출**했다. `lib/`는 `node --test lib/*.test.mjs`가 덮으므로 옮기는 즉시
      > 커버리지가 생긴다. UI 렌더러 없이 가능한 부분이고, 나중에 라우트 그룹으로 쪼갤 때
      > 화면에 남은 것이 그만큼 적어진다.
      >
      > | 추출 | 왜 그것부터인가 |
      > |---|---|
      > | `lib/staff-session.ts` — `verifiedStaffScope` | **보안 경계다.** `app_metadata`의 role·tenant·store·actor를 검증해 직원 기능 전체를 잠근다. 느슨해지는 방향의 실수는 **조용하다**(화면은 잘 뜨고 안 잠길 뿐) |
      > | `lib/staff-display.ts` — `taskDetail`·`clockLabel`·`formatApiTimestamp`·`isOfflineFailure`·`apiErrorMessage` | 전부 "모르는 값을 아는 척 그리지 않는다"를 판정한다 — 마감 없음·파싱 실패·미지의 근무상태 |
      >
      > | `lib/staff-ids.ts` — `newIncidentReportId` | 오프라인 큐의 **멱등키**다. 형식이 무너지면 재전송이 중복 접수가 된다. 🔒 actorId는 앞 8자만 싣는다(전체 UUID가 로그·큐·서버로 흘러가면 안 된다). `Date.now`·`Math.random`을 주입으로 바꿔 형식을 고정했다 |
      > | `lib/staff-styles.ts` — `styles` | 순수 데이터라 동작 위험 0. **461줄**을 덜어내 남은 로직이 보이게 한다. ⚠️ `app/` 이 아니라 `lib/` 에 둔다 — expo-router가 `app/` 아래를 **라우트로 해석**한다 |
      >
      > | `lib/staff-api.ts` — `apiRequest`·`ApiRequestError`·`normalizeBaseUrl` | 화면이 **15곳에서 쓰는 단일 네트워크 관문**인데 테스트가 0건이었다. **액세스 토큰을 싣는 자리**다 — base URL 처리가 틀어지면 토큰이 엉뚱한 곳으로 간다. 🔒 `baseUrl`이 비면 **fetch 를 부르지 않는다**(상대 경로 폴백 = 앱 번들 호스트로 토큰 유출) |
      >
      > 🔑 **왜 그 파일이 애초에 테스트 불가였는지도 여기서 드러났다.** `ApiRequestError`가
      > TypeScript **파라미터 프로퍼티**(`constructor(msg, readonly status: number)`)를 썼는데,
      > Node의 strip-only 모드는 이걸 지원하지 않아 `node --test`가 즉시 SyntaxError로 죽는다.
      > 추출하면서 명시 필드로 바꿔야 했다 — 문법 하나가 파일 전체를 테스트 밖에 두고 있었다.
      >
      > ⚠️ 헤더 병합 순서는 **원본 그대로** 뒀다(호출자 헤더가 뒤에 온다 = `authorization`을
      > 덮을 수 있다). 현재 호출자 15곳 중 그러는 곳은 없지만 구조적으로 가능하고, 테스트가
      > 그 사실을 드러낸다. 바꾸는 것은 동작 변경이라 추출과 섞지 않았다 — 별도 판단이다.
      >
      > | `lib/staff-gate.ts` — `accessBlockedReason` | 잠금 사유 판정이 **JSX 중간의 삼항 연산자** 안에 있어 테스트가 닿지 않았다. 🔒 **우선순위가 의미를 만든다** — API 주소가 없으면 권한을 논할 수 없는데 "권한 없음"이라 말하면 사용자가 계정 문제로 오해하고 엉뚱한 곳을 고친다 |
      >
      > 📎 `mobile/tsconfig.json`에 `allowImportingTsExtensions`+`noEmit`을 켰다 — lib 모듈끼리
      > 타입을 공유하려면 `./x.ts`로 import해야 하는데(Node ESM이 확장자를 요구한다) tsc가
      > 기본값에서 그걸 막는다. 두 도구를 정합시킨 것이고 런타임(babel)에는 영향이 없다.
      >
      > 실측: **2118 → 1592줄(-25%)**, 모바일 테스트 **21 → 61건(+190%)**, `tsc --noEmit` 클린.
      > 남은 1592줄은 **JSX ~320줄 + React 훅·핸들러**다 — 훅은 상태에 묶여 순수 추출이 안 된다.
      > **뮤테이션 7종 중 6종 즉시 탐지, 1종은 살아남아 테스트를 보강했다** — `String()` 강제
      > 변환이 안 잡혔다(다운스트림 UUID 검사가 가려 줬다). "stringify하면 UUID가 되는 객체"
      > 케이스를 추가해 typeof 검사가 무엇을 지키는지 고정했다. **살아남은 뮤테이션은
      > 테스트를 의심하라는 신호였고, 실제로 주석의 주장이 근거 없었다.**
- [x] 2.2 `onboarding` 표면 정적 → live — **완료(2026-08-16)**. Phase 1 API 가 생기자마자 해제됐다.
      - BFF `web/app/api/onboarding/route.ts` → 백엔드 `/v1/onboarding/status`.
        🔒 여기서 D-day 를 **계산하지 않는다** — 통과시키기만 한다(`23` §2.1 "클라이언트 계산 금지").
      - 파서 분기 + `SurfaceClient` 표시. 검증 = `web/lib/live-feature-onboarding.test.ts`(16건).
      - 🔴 **정적 표면이 틀려 있었다**: `surfaces.ts`가 아직 *"사업자 확인 — 국세청 진위 확인
        완료"* 를 보여주고 있었다. **[D10]이 삭제한 단계다.** 그 줄만 걷어내고 '매장 등록'으로
        갈음했다. ⚠️ 처음엔 sections 전체를 비웠는데 **과잉 삭제였다** — D10이 없앤 것은
        진위확인 하나이고 POS 연결·직원 초대는 여전히 유효한 단계다. (그리고 `primary`
        라벨은 `owner-approval.spec.ts` 두 곳이 버튼 이름으로 쓴다 — 바꿨으면 E2E가 깨졌다.)
        UI 전체를 훑어 다른 D10 잔재(PASS·본인인증·진위확인)는 **0건**임을 확인했다.
      - 🔒 **`isLiveSurface` 목록에 넣지 않았다.** `LiveFeatureSurface` 는
        `if (!selectedStore) return;` 라 매장이 0건이면 **아예 fetch 하지 않는데**, 온보딩
        화면의 대상이 정확히 **아직 매장이 없는 사용자**다. 태웠으면 신규 가입자가 영원히
        빈 화면을 봤을 것이다. → `staff` 선례대로 `SurfaceClient` 안에서, 단 **store 스코프
        없이** 그린다. 테스트가 이 결정을 고정한다(다음 사람이 "빠졌네" 하고 추가하는 것을 막는다).
      - 🔒 필드가 하나라도 없으면 **아무것도 그리지 않는다**(`null` → 정적 정의로 폴백).
        반쯤 그린 화면이 "진행 중"처럼 보이면 점주는 잠금을 모른 채 D-day 를 넘긴다.
- [ ] 2.3 OAuth(카카오·네이버) + Supabase provider 활성화
- [~] 2.4 브랜드 적용 — 토큰화 완료(2026-08-16), 마스코트는 B10 대기
      - `71` B10은 **"확정 전에는 스토리보드 v1.1 기준값으로 개발 진행"** 을 허용한다.
        본문의 "B10 확정 후"는 그보다 좁게 적혀 있었다 — `71`이 정본이므로 착수했다.
      - `--brand`·`--brand-deep`·`--brand-tint`를 `:root`에 두고 로고 마크(`.brand-mark`)에
        적용. B10 확정 시 **`:root` 한 곳만** 고치면 된다.
      - 🔒 **D7의 다른 절반을 지킨다** — *"상태 의미색과 브랜드 컬러는 분리 유지"*(`22` §6-5).
        `--orange`(경고)에 브랜드 값이 들어가면 "경고"와 "우리 색"이 같아져 **둘 다 의미를
        잃는다.** `web/lib/brand-tokens.test.ts`가 이를 강제하고, 컴포넌트에 hex를 흩뿌리는
        것도 막는다(전 소스 스캔 + 훑은 파일 0개 방지).
      - 뮤테이션 4종 전부 탐지: 토큰 제거 · 상태색에 브랜드 주입 · 로고를 상태색으로 ·
        컴포넌트에 hex 산포.
      - **잔여**: B10 정식 팔레트 수치 · 파이소 마스코트 자산(사람)
- [x] 2.5 계획서에만 있고 라우트가 없는 화면 확인 — **웹은 0건**(2026-08-16 실측).
      `surfaces.ts`의 24개 키 전부 `app/[surface]/page.tsx` 동적 라우트로 도달한다.
      **실제 공백은 웹이 아니라 모바일**이다 — `mobile/app/`에 `index.tsx`·`_layout.tsx` 2개뿐이고
      `mobile/lib/` 모듈 7종이 그 한 화면 안에 들어 있다(= 2.1).

---

## 5. Phase 3 — 남은 정적 표면 9개 배선

`staff` · `onboarding` · `social` · `monitoring` · `forecast` · `location` · `franchise` ·
`tax` · `reports`.

⚠️ **정확히 알아둘 것**: 이 9개도 **쓰기 경로는 이미 실배선**이다(`/api/actions` POST
`SurfaceClient.tsx:408`, `/api/stores` `:273`). 하드코딩된 것은 **표시 데이터뿐**이다.
즉 "표시=정적, 쓰기=실배선" — 전면 재작성이 아니라 `LiveFeatureSurface` 패턴으로
읽기만 옮기면 된다.

### 5.1 실측 — "싼 작업"의 범위는 9개가 아니라 2개다 (2026-08-16)

"싸다"는 판단이 맞는지 재려고 백엔드 경로를 **정본(`app.openapi()`, 157개)** 으로 셌다.
결과는 셋으로 갈린다:

| 표면 | 백엔드 read | BFF | 판정 |
|---|---|---|---|
| **monitoring** (INT-01) | `/v1/ops/monitor` | `/api/ops/monitor` | ✅ **배선 완료(§5.2)** |
| **forecast** (INT-02) | `/v1/ops/demand-forecasts` | `/api/ops/demand-forecasts` | ✅ **배선 완료(§5.3)** |
| location (INT-03) | `/v1/growth/location-briefs` 외 3 | ✅ 신설 | **배선 완료(§5.4)** |
| social (GRO-02) | `/v1/growth/social-posts` 외 3 | ✅ 신설 | **배선 완료(§5.4)** |
| franchise (EXE-03) | `/v1/ops/franchise-roadmaps` | ✅ 신설 | **배선 완료(§5.4)** |
| staff | 근태·업무 23개 | `/api/operations/daily-status` 기존 | ✅ **배선 완료(§5.5)** — 선택할 것이 없었다 |
| tax (MON-01) | **0개** | — | 백엔드 없음 — 세무 법무 게이트(AGENTS.md) |
| reports | **0개** | — | 백엔드 없음 — 대응 capability 자체가 없다 |
| onboarding | **0개** | — | 그린필드 — **Phase 1이 소유**(D10 재작성) |

> 🔑 **"쓰기가 배선됐다"가 "읽기 모델이 있다"를 뜻하지 않는다.** 세 개(`tax`·`reports`·
> `onboarding`)는 배선할 대상 자체가 없다. 넷은 BFF 라우트가 더 필요하다.
> 프론트만 만지면 되는 것은 **둘**이다.

### 5.2 monitoring 배선 완료 (2026-08-16)

- `live-feature-types.ts`에 `monitoring` 분기 신설. ⚠️ 이 응답은 다른 live 표면과 **봉투가
  다르다** — `{status, snapshot}`이지 `{data, data_source_mode, …}`가 아니라서 `common()`을
  타지 않는다(`reviews`·`orders`와 같은 부류). 이걸 모르고 `common()`에 태우면 조용히
  `null`이 되어 **정적 화면이 그대로 남는다**.
- 🔒 **거버넌스 필드를 지어내지 않았다.** `/v1/ops/monitor`는 GET 전용·외부효과 없음이므로
  `READ_ONLY_SURFACE`/`SERVER_PROJECTION`은 사실이다. 반대로 **신선도 신호는 응답에 없어서**
  `stale: false`로 두고 그 이유를 주석에 적었다 — 소스 신선도는 `watch_source_health`(0073)
  축이고 이 표면이 읽는 값이 아니다.
- 테스트 7건(`web/lib/live-feature-monitoring.test.ts`) + **뮤테이션 4종 전부 탐지**:
  store_id 없는 셀 통과 · 프로토타입 검사 제거 · 금액 미상을 `0원`으로 · 거버넌스 필드 변조.
  과탐 대조로 "빈 tenant(매장 0곳)는 정상 파싱"을 함께 고정했다.
  웹 49 tests / 실패 0, `tsc --noEmit` 클린.

> ⚠️ **뮤테이션 중 하나가 처음엔 엉뚱한 곳에 적용됐다.** `effectCapability: 'READ_ONLY_SURFACE',`가
> `reviews` 분기에도 있어서 첫 일치 치환이 그쪽을 바꿨고, monitoring 테스트는 당연히 통과해
> **"탐지 실패"로 보였다.** 앵커를 monitoring 분기에서만 유일하게 잡아 다시 재니 정상 탐지됐다.
> 치환 앵커는 **유일성을 먼저 세고 쓴다.**

### 5.3 forecast 배선 완료 (2026-08-16)

`/v1/ops/demand-forecasts`는 `forecasts` 행을 **그대로** 돌려준다(`SELECT *`). 처음엔
`0001_init.sql`만 보고 "신뢰도·저하 신호가 없어 안전하게 그릴 수 없다"고 판단했는데
**틀렸다** — `0015`가 `quality_score`·`data_source`를, `0018`이 **`payload` jsonb**를 추가했고
판단 근거는 전부 그 안에 있다. *마이그레이션 하나만 보고 스키마를 단정하지 않는다.*

🔒 **INT-02의 제품 규칙은 "품질이 충분할 때만 예측을 낸다"** 이므로, 숫자만 그리고
`degraded`·`reason`을 빠뜨리면 **신뢰할 수 없는 예측이 신뢰할 수 있는 것처럼 보인다.**
그래서 저하 사유를 카드 상태에 싣고, 미달 건수를 지표로 세우고, `stale`을 저하 존재와
묶었다. 테스트가 이 셋을 각각 고정한다.

테스트 7건 + **뮤테이션 5종 전부 탐지**: payload 없이 통과 · 저하를 정상으로 표기 ·
저하 카운트 누락 · 프로토타입 검사 제거 · **빈 목록을 거부(과탐 대조)**.
웹 56 tests / 실패 0, `tsc --noEmit` 클린.

**Phase 3 잔여**: BFF 라우트가 필요한 셋(location·social·franchise)과 read model 선택이
먼저인 `staff`. `tax`·`reports`·`onboarding`은 배선 대상 자체가 없다(§5.1).

### 5.4 franchise · social · location 배선 완료 (2026-08-16)

셋 다 백엔드 read model은 있었고 **BFF 라우트가 없었다.** 기존 `proxyManagerGet` 패턴 그대로
3개를 신설하고 파서를 붙였다. `test_bff_backend_path_parity.py`가 **신규 라우트를 자동으로
집어** 37 → 40 케이스로 늘고 전부 통과했다 — 센서가 설계대로 동작한 것이다.

**각 표면에서 지킨 한 가지**

| 표면 | 지킨 것 | 왜 |
|---|---|---|
| franchise | **미충족 항목을 세고 이름까지 보여준다** | EXE-03의 값은 "몇 단계인가"가 아니라 **"무엇이 아직 안 됐는가"** 다. 통과만 세면 준비가 끝난 것처럼 읽힌다 |
| social | 🔒 `external_effect`·`execution_performed`가 **참이면 그리지 않는다** | 참이면 우리가 모르는 외부 발행이 일어났다는 뜻이다. `effectCapability`도 `PROPOSAL_ONLY`로 — 초안·예약까지만 한다 |
| location | 🔒 **주소만 있고 payload가 없으면 브리프가 아니다** | 근거 없는 주소를 "입지 분석"으로 그리면 추정이 사실로 읽힌다 |

테스트 19건 + **뮤테이션 10종 전부 탐지**(franchise 5 · social/location 5). 각 묶음에
**과탐 대조**(빈 목록 = 진짜 답) 포함. 웹 75 tests / 실패 0, `tsc --noEmit` 클린,
harness 131 tests / 실패 0.

**Phase 3 최종 잔여**: `staff`(read model 선택이 먼저 — 근태 23개 중 무엇을 보여줄지) ·
`tax`·`reports`·`onboarding`(배선 대상 자체가 없다, §5.1).
**즉 배선 가능한 5개는 전부 끝났다.**

### 5.5 staff 배선 완료 — 그리고 하마터면 쓰기 경로를 죽일 뻔했다 (2026-08-16)

§5.1은 이 표면을 "근태 read model 23개 중 무엇을 쓸지 **선택이 먼저**"로 미뤘다. 실측하니
**선택할 것이 없었다** — `/v1/operations/daily-status`가 이미 표준 봉투(`FeatureEnvelopeDTO`)로
오늘 업무·수동 점검을 함께 돌려주고, BFF도 있고, **모바일이 이미 그 계약을 파싱하고 있다**
(`mobile/lib/daily-operations.ts:125`). 웹만 안 쓰고 있었다.

> 🔴 **처음엔 `LiveFeatureSurface`로 라우팅했다가 되돌렸다.** 테스트 84건이 전부 통과하고
> typecheck도 깨끗했는데, `staff`에는 `SurfaceClient` 안에 **동의 게이트 쓰기 경로**가 있다:
> `isStaff && !staffConsented`로 1차 액션을 잠그고 "민감 기능 동의 완료" 체크박스를 띄운다.
> `LiveFeatureSurface`는 읽기 전용이라 **그 경로가 통째로 사라진다.**
>
> 초록 스위트가 이 회귀를 못 잡았다 — 사라진 UI를 검사하는 테스트가 없기 때문이다.
> **표면을 옮길 때는 그 표면이 *쓰기*를 하는지 먼저 본다.**

그래서 `approvals` 선례를 따랐다 — **`SurfaceClient` 안에서** `daily-status`를 읽고
`displayedMetrics`/`displayedSections`만 live로 바꾼다. 파서(`parseLiveFeature('staff', …)`)는
그대로 재사용한다. 🔒 로드 실패 시 `null`로 두어 정적 정의로 떨어지게 했다 — **실패를 정적
mockup으로 덮지 않는다.**

지표는 "몇 개 했나"가 아니라 **"무엇이 남았고 증빙이 있나"** 로 잡았다 — `남은 업무`와
**`증빙 없는 완료`**. 증빙 없는 완료를 완료로 그리면 사진 체크의 의미가 사라진다.

테스트 9건. 웹 84 tests / 실패 0, `tsc --noEmit` 클린, harness 131 / 실패 0.

**Phase 3 최종**: 배선 가능한 **6개 전부 완료**(monitoring·forecast·franchise·social·location·staff).
잔여 `tax`·`reports`·`onboarding`은 §5.1대로 **배선할 대상 자체가 없다**.

## 6. Phase 4 — 기존 백엔드 잔여

- [~] 4.1 인입 워커 — **지원금(기업마당) 진입점 완료**(2026-08-16), 법령은 PLAN_32 A10 잔존
      - 신규 `scripts/workers/run_grants_ingest.py` — B7과 같은 부류였다. `ingest_bizinfo_grants`는
        구현·라이브 테스트가 다 있는데 **부르는 것이 0건**이었다(`test_source_watch_live.py:32`가
        이미 적어 뒀다). 감시(`run_source_watch`)는 *무엇이 바뀌었는지*를 보고 인입은
        *그 내용을 적재*한다 — 감시만 돌면 신선도는 갱신되지만 `grants_catalog`가 비어
        MON-03이 매칭할 대상이 없다.
      - 신규 `src/infrastructure/batch_env.py` — DSN 규칙을 **한곳으로** 올렸다. 두 벌이면
        한쪽만 고쳐지고 그 한쪽이 조용히 app DSN을 집는다. `src/` 안이라 `test_env_key_parity`가
        키 문서화를 강제한다(스크립트만 읽으면 센서 밖이다).
      - 🔒 **신규 0건은 성공이다** — 공고가 없는 날이 있다. 여기서 실패로 만들면 그런 날마다
        Job이 빨개진다. "0건 vs 수집 멈춤"의 판정은 `run_source_watch`의 신선도 축이 한다.
      - 🔒 상류 예외는 **종류만** 남긴다 — 메시지에 매장·크레덴셜 조각이 섞일 수 있다.
      - 테스트 7건 + **뮤테이션 5종 전부 탐지**(DSN 미설정을 성공으로 · 실패를 성공으로 ·
        예외 원문 노출 · 전역 scope를 tenant scope로 · **0건을 실패로(과탐 대조)**).
      - **잔여**: `ingest_law`(법령) — OKF 어댑터 조립이 더 필요하고 **PLAN_32 A10**이 소유한다.
- [ ] 4.2 PLAN_37 카카오 알림톡 실배선 (템플릿 심사 후)
- [ ] 4.3 PLAN_41 정산 대사 (POS connector 결정 후)
- [ ] 4.4 capability 지시 매핑 확장 — 현재 `mon03`뿐(`agents/instructions.py`).
      🔴 **`lab01`은 노무사 재검수 없이 전환 금지** — 검수 대상이 결정론 룰에서 모델 출력으로 바뀐다

---

## 7. Phase 5 — 출시

- [ ] 5.1 **B3 해소** — LAB-01 서명. `docs/release/lab01/2026-approval.json` 부재 →
      `migrate_storeos.py`가 **73개 마이그레이션을 적재한 뒤** 실패한다.
      **LAB-01 기능이 아니라 프로덕션 DB 마이그레이션 전체가 여기 물려 있다.** 최장 선행 경로
- [ ] 5.2 hosted Supabase 마이그레이션 적용
- [ ] 5.3 운영 Langfuse(PLAN_34 A.13) — 로컬은 GREEN, 잔여는 in-region 호스팅
- [ ] 5.4 GCP rollout — WIF·Secret Manager·protected `production` environment
- [ ] 5.5 🔴 노출된 Supabase `sb_secret_…` 키 폐기(여전히 유효, RLS 전면 우회)

---

## 8. 사람 결정 — 착수 차단 (코드로 못 푼다)

정본은 `docs/application/70_미결사항/71_정책_결정_대기목록.md`. 우선순위만 여기 고정한다.

| 우선 | 항목 | 무엇이 막히나 |
|---|---|---|
| ~~🔴 1~~ | ~~**R5** Account Group/Membership 모델 존폐~~ | ✅ **확정(2026-08-16 태환): 현행 모델 유지.** 평면 "명의=Admin 계정" 모델은 채택하지 않는다. RLS 스키마 마이그레이션이 발생하지 않는다 |
| 🔴 1 | **B1** 과금 — 요금·플랜·PG 선정 | **[D10] 신규 승격.** D-day 게이트가 결제라 온보딩이 결제에 닿는다. M5까지 미룰 수 없다 |
| ~~🔴 2~~ | ~~**D8-e** 경로 A에 상호 필드 추가~~ | ✅ **소멸(2026-08-16 · D10)** — 경로 A 자체가 없다. 지도검색 입력은 **자기신고 상호·주소**에서 온다 |
| 🔴 3 | **P1·P5** Lite 기능 목록 · 권한표 최소본 | Phase 1 게이트 평가기 |
| 4 | **R3** 직원 초대 거부 로직 | 초대가 1급 경로로 승격됨 |
| ~~5~~ | ~~**R6** 중복 Claim "신규 생성"의 절차~~ | ✅ **소멸(2026-08-16 · D10)** — `canonical_key UNIQUE`를 만들지 않으므로 충돌이 발생하지 않는다 |
| 6 | ~~**P6**~~ **소멸** · **P10** 보존기간 | 법무 리드타임. **[D10] 보관 대상이 크게 줄어 범위가 축소됐다** — CI/DI·사업자번호·등록증·동의 증적 전부 미수집 |
| ~~7~~ | ~~**Supabase 리전**~~ ✅ **결정 대기 아님(2026-08-16 정정)** | 내가 "문서 정면 충돌"이라 적은 것은 **틀렸다**. 충돌이 아니라 **전파 누락**이었다 — 2026-08-15에 태환이 도쿄(ap-northeast-1)로 명시 결정했고(PLAN_25 W0.6-a, 서울 재생성 권고를 듣고 내린 판단), `.env.example`·PLAN_25는 그대로 반영돼 있었다. 반영이 안 된 쪽은 **PLAN_34 D34-5·PLAN_00**이고, 하필 그 둘이 배포 사인오프가 읽는 문서다. 2026-08-16에 전파했다. **잔여는 결정이 아니라 PIPA 국외이전 근거(W0.4) 작성** — D34-5의 원래 근거가 "국내 거주"였으므로 번복이 그 근거를 무효화한다 |

**동시 착수(리드타임)**: 네이버 지도 키 · **결제 PG 계약(B1)** · **Apple/Google 인앱결제 정책 검토** ·
Apple/Google 개발자 계정 · B10 브랜드 팔레트.
~~PASS 기관 계약 · 국세청 진위확인 키 · OCR 수단~~ → **[D10] 3건 제거(2026-08-16)**.

---

## 9. Risk

| 리스크 | 대응 |
|---|---|
| R5가 뒤집히면 Phase 1 재작업 | **R5 확정 전 1.1~1.2 착수 금지.** 그 전에는 Phase 0·3·4를 앞당긴다 |
| PASS·국세청 계약 지연 | 모의 어댑터로 Phase 1 완성, 벤더 전환은 설정 교체로 |
| 국세청 API 단일 의존 | 온보딩 전체가 이 API 하나에 걸린다. 재시도 + 수동 검토 큐 + 쿼터 모니터링을 Phase 1 필수로 |
| E2E가 mock으로만 돌아 결선 회귀를 못 잡음 | **0.3이 그 대응이다.** 이 항목을 뒤로 미루지 않는다 |

---

## 10. Notes & Learnings

- **초록 스위트가 결선을 증명하지 않는다.** 웹 E2E 18개 전건 통과 상태에서 제품 표면은
  전부 503이었다. mock이 실물의 자리를 대신하면 스위트는 mock의 건강만 증명한다.
- **B1은 "실행된 적 없는 코드"의 전형**이다. `backend-deploy.yml`은 `workflow_dispatch` 전용에
  사인오프 전이라 한 번도 돌지 않았고, 그래서 unbound variable이 몇 달을 살아남았다.
  실행되지 않는 코드에는 **정적 검사가 유일한 센서**다.
- 이 플랜의 조사 자체가 같은 함정을 밟았다 — subagent 5개가 "완료"를 7회 보고했으나
  **결과가 하나도 전달되지 않았다.** 알림만 믿었으면 없는 조사를 요약할 뻔했다.
  보고서는 트랜스크립트에서 직접 회수했다. *완료 신호 ≠ 결과 도착.*

---

*PLAN_47 App Delivery · 2026-08-16 · 팀 내부 전용*
