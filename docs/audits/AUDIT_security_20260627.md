# 보안 감사 보고서 — 안전 강제 표면 동적 검증 (2026-06-27)

**범위**: 정적 감사(`AUDIT_langgraph_deepagents_20260627.md` §6 누락 비평)가 못 본 *안전 강제 표면* 7종.
**방법**: 61개 security-reviewer 서브에이전트 적대적 감사 → 적대적 검증. 총 53 finding / **확인 33** / 반박 20.
**대상**: 드라이버(업로드·비전·알림) · RLS SQL(State+KP) · AGE Cypher · 보안테스트 fake-vs-real 충실도 · 시크릿/prod 표면.

> ⚠️ **메타 핵심**: 보안 테스트 다수가 `test/fakes.py` in-memory fake 기반이라(예: 업로드·no_auto_submit) **실 드라이버/SQL이 그 자체로 안전한지 미검증** — 다수의 **거짓 GREEN**을 확인했다. RLS 테스트(cross_tenant·jwt_rls)는 PG 가용 시 실 PG로 도나(로컬엔 5433 PG 가동 중) **CI에는 PG 서비스가 없어 skip**됐다(= 환경 의존적 거짓 GREEN). §3에서 PG CI 게이트로 이를 강제하고 실 RLS를 영구 검증한다.

---

## 1. 확인된 finding (severity별)

### 🔴 HIGH (4)
| id | 제목 | 상태 |
|---|---|---|
| `driver-upload-1` | store_id·filename 미정규화 → **경로 탈출로 크로스테넌트 storage write** (service_role가 storage RLS 우회하므로 격리가 prefix 정확성에만 의존) | ✅ **수정** |
| `rls-sql-2` | `tenant_or_global` WITH CHECK 비대칭 → 임의 테넌트가 **전역 행(grants_catalog·labor_rate_set) DELETE/UPDATE-탈취** (DELETE엔 WITH CHECK 미적용) | ✅ **수정** |
| `rls-sql-1` / `secrets-prod-surface-1` | app role **평문 약한 비번 `'app'`** + GUC-신뢰 RLS → 자격증명 1개로 전 테넌트 붕괴(Supabase 인터넷 노출 시) | ⚠️ **경고 명시 + 배포 action item** (코드 단독 수정 불가) |

### 🟠 MEDIUM (10)
| id | 제목 | 상태 |
|---|---|---|
| `rls-sql-3` / `age-cypher-okf-1` | **Knowledge Plane(okf_embeddings + AGE 그래프)에 RLS 전무** — 테넌트 격리가 application WHERE 단일 계층 의존(FORCE RLS 불변식 위반) | 후속(KP RLS) |
| `driver-upload-2` | content-type/매직바이트 검증 부재 → **SVG·HTML stored XSS** | ✅ **수정**(content-type 화이트리스트+마크업 거부) |
| `driver-vision-1` | VisionDriver가 **국외이전 동의를 자기위조**(`allowed_provider_transfer=True` 하드코딩) → 직원 사진(PII) 무검증 국외전송 | 후속(ConsentPort, W0.4) |
| `driver-notify-1` | **T3 승인 게이트가 실 notify 발송 경로와 분리** — channel 문자열만으로 게이트 우회 직접 발송(카카오 실배선 시 무승인 발송) | 후속(notify→gateway 강제) |
| `age-cypher-okf-3` | 인입 prompt-injection 격리가 **system prompt 텍스트 의존**(프롬프트 기반 강제 — SPEC §5.1 금지) | 후속(코드 게이트) |
| `sec-tests-fidelity-1` | OKF 검색측 injection 방어(`safe_for_agent`)가 **실 파이프라인 미배선** — 순수함수만 GREEN | 후속(use case 배선) |
| `sec-tests-fidelity-5` | checkpoint 테넌트 격리가 **thread_id prefix convention-only**(PostgresSaver 테이블 RLS 없음) | 후속(물리 격리/RLS 래퍼) |
| `sec-tests-fidelity-6` | 실 RLS 테스트(cross_tenant·jwt_rls)가 **PG 미가용 시 전부 silent skip** → 기본 suite에 실 RLS 검증 0건 | 후속(**PG CI 게이트**) |
| `secrets-prod-surface-2` | 실 FastAPI 앱이 **POST /tick 포함 전 라우트에 앱레벨 인증 0** + deploy 테스트는 존재하지 않는 가짜 라우트 맵 단언(거짓 GREEN) | 후속(OIDC/shared-secret + 실 라우트 introspect) |

### 🟡 LOW (7)
`driver-notify-6`(notify 멱등키 부재 중복발송) · `driver-upload-3`(업로드 크기 DoS ✅**수정**) · `driver-vision-4`(이미지 injection 프롬프트 의존) · `driver-vision-5`(base64 크기 DoS) · `driver-vision-6`(매뉴얼 점검이 photo_ref 문자열만 전달 — 실 사진 미관찰) · `rls-sql-5`(fake가 NULL tenant insert 허용 — 실 WITH CHECK와 발산) · `sec-tests-fidelity-3`(ServiceRoleScope 격리 테스트 vacuous-pass).

### 🟢 견고한 방어 (info, 회귀 금지선)
State Plane RLS(FORCE·대칭 USING/WITH CHECK·복합FK·append-only) · **AGE Cypher 파라미터화·depth 클램프(by-construction injection 안전)** · app role NOBYPASSRLS·GUC fail-closed · SSRF 표면 부재 · 서버측 sha256·토큰 tenant_id 무결성 · status 화이트리스트·min_confidence 자동승급 차단 · PrivacyDecision 누락 시 BLOCK·redact fail-closed · 시크릿 git 위생(uv frozen·non-root).

---

## 2. 종합 — 위험 축 3가지
1. **멀티테넌트 격리 신뢰근거 붕괴**: RLS 강제 주체 app role이 평문 'app'(rls-sql-1) + `tenant_or_global` 비대칭(rls-sql-2) + storage 키 미정규화(driver-upload-1)가 겹쳐 격리가 다층적으로 약함.
2. **평면별 RLS 공백**: State Plane RLS는 견고하나 **Storage·Knowledge Plane·checkpoint는 DB 격리 없음**(코드 단일 계층).
3. **거짓 GREEN**: 실 RLS/injection/deploy 인증 테스트가 silent skip·가짜 라우트·순수함수만 검증 — 보안 보장이 테스트로 입증되지 않음. **fidelity 복원이 다른 수정의 회귀 보증 전제.**

---

## 3. 적용된 수정 (2026-06-27) — 게이트 GREEN (ruff·mypy·pytest)
| finding | 수정 | 파일 |
|---|---|---|
| `driver-upload-1` | store_id 화이트리스트(`^[A-Za-z0-9_-]{1,64}$`)·확장자 화이트리스트·키 경계 assert(`..`/`//`/prefix) → 경로 탈출 fail-closed 차단 | `drivers/web_upload.py` |
| `driver-upload-2` | content-type 화이트리스트(svg/html 거부) + 마크업 시그니처(`<svg`·`<html`…) 거부(stored XSS 심층방어) | `drivers/web_upload.py` |
| `driver-upload-3` | 단건 크기 상한(기본 10MB, env `UPLOAD_MAX_BYTES`) | `drivers/web_upload.py` |
| `rls-sql-2` | `tenant_or_global` 정책을 **명령별 분리**: SELECT=자기+전역, INSERT/UPDATE/DELETE=자기(GUC)만 → 전역 행 읽기전용 | `migrations/0002_rls.sql`·`0008_lab01.sql` |
| `rls-sql-1` | CREATE ROLE에 **LOCAL-ONLY 경고 + prod 강한시크릿/네트워크 제한 필수** 주석(조용한 출시 방지) | `migrations/0002_rls.sql` |
| `sec-tests-fidelity-6` | **PG CI 게이트**: backend-tests.yml에 Postgres 16 서비스 + DSN env, `STOREOS_REQUIRE_PG=1`로 PG 미가용 시 RLS 테스트 skip을 **실패로 승격**(거짓 GREEN 차단) | `.github/workflows/backend-tests.yml`·`test/conftest.py` |

신규 보안 테스트:
- `test/security/test_upload_path_traversal.py` — 경로탈출·XSS·DoS 6 케이스(과거 코드엔 RED).
- `test/security/test_rls_global_row_readonly.py` — 전역 행 read-only를 **실 Postgres RLS로 검증**(fake 아님). 로컬 PG(5433) 가용 환경에서 **2 케이스 PASS로 rls-sql-2 수정 실증**(구 정책 USING(...OR NULL)에선 DELETE rowcount>0으로 RED). PG 미가용 환경은 skip, CI는 REQUIRE_PG로 강제 실행.

> **fake 금지 원칙 준수**: rls-sql-2는 SQL 불변식이라 fake 통과 테스트를 만들지 않고 **실 PG 회귀 테스트**로만 검증했다(감사가 경고한 거짓 GREEN 회피). 로컬에 PG가 가동 중이라 즉시 GREEN 실증됐고, CI 게이트로 영구 강제한다.

---

## 4. 보류·후속 (우선순위)

### 🔴 배포/ops 결정 필요 (코드 단독 불가)
- **rls-sql-1 (최우선)**: app role 비밀번호를 Secret Manager 강한 랜덤값으로 주입(`ALTER ROLE app PASSWORD`), Supabase Network Restrictions로 app role 인터넷 직결 차단. PLAN_34 배포 사인오프 항목.

### 🟠 단기 코드 (별도 PR)
- ✅ **PG CI 게이트(sec-tests-fidelity-6) — 완료**(§3). rls-sql-2가 실 PG로 검증됨.
- **KP RLS(rls-sql-3)**: `kp_migrations`에 okf_embeddings FORCE RLS + GUC 정책, AGE 그래프 tenant 격리(별도 그래프/뷰).
- **/tick 인증(secrets-prod-surface-2)**: OIDC(스케줄러 SA audience) 또는 shared-secret FastAPI Depends + deploy 테스트를 실 `app.routes` introspect로 교체.
- **OKF 검색측 injection 배선(sec-tests-fidelity-1)**: `age_adapter.search` → use case 사이에 `safe_for_agent()` 강제, 통합 테스트.
- **T3 notify 게이트(driver-notify-1)**: 외부 채널 notify를 ToolPolicyGateway→approve→outbox 경로로만 강제(카카오 실배선 전 선행).
- **vision 동의(driver-vision-1)**: `ConsentPort`로 실제 동의 레코드 검증, 게이트웨이가 미검증 transfer는 BLOCK(W0.4 직결).

### 🟡 중기
- fake 정렬(rls-sql-5: delete/update 추가·NULL insert 거부) · checkpoint 물리격리(sec-tests-fidelity-5) · notify 멱등키(driver-notify-6) · vision base64 크기 상한(driver-vision-5) · 매뉴얼 점검 photo_ref→실 이미지 resolve(driver-vision-6) · ServiceRoleScope 실 격리 테스트(sec-tests-fidelity-3) · 매직바이트 검증 강화 · LAW_REF_OC↔LAW_OC env 키 정합(secrets-prod-surface-3).

---

## 부록. 전체 결과
- 워크플로 JSON: 세션 scratchpad `sec_result.json`(33 confirmed 전문·증거·악용 시나리오).
- 본 보고서가 요약·수정현황·로드맵 정본. 상위 감사: `AUDIT_langgraph_deepagents_20260627.md`.
