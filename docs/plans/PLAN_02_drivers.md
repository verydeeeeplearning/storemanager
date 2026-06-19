# 구현 계획 — PLAN_02 드라이버 (Drivers)

**My Shop Manager · External Drivers (계약 우선)**

**Status**: In Progress · **Started**: 2026-06-14 · **Last Updated**: 2026-06-14
**상위**: [PLAN_00_index.md](./PLAN_00_index.md) · **기반**: [PLAN_01_foundation.md](./PLAN_01_foundation.md)
**SPEC**: §4.6·§13·§14 + 데이터소스 리서치 v2.0 §10 + 진단 §C

> **ADR 적용**: 드라이버는 PLAN_01의 포트(`NotifyPort` 등)를 구현하는 **어댑터**다. capability는 어댑터 구현이 아니라 포트에만 의존한다. 모든 드라이버는 `DriverError`로 외부 장애를 격리(SPEC §14)하고 `raw_payload`+`normalized_payload`를 분리 저장한다.
> **PLAN_26/27 적용**: LLM/Vision 성격의 드라이버는 provider SDK를 직접 호출하지 않고 `ModelGatewayPort`를 경유한다. tool/action 성격의 driver call은 provider adapter를 직접 호출하지 않는다. Application use case는 `ToolCallEnvelope(category="driver")`를 만들고, `ToolPolicyGateway.authorize()`가 `EXECUTE_SYNC` 또는 `DEGRADE`를 반환한 경우에만 adapter를 호출한다.

---

## 0. 개요

### 0.1 Feature Description
capability가 외부 세계와 통신하는 어댑터 집합: ① 모바일웹 업로드+Vision ② 기업마당 지원사업 ③ 소진공 상권 ④ 기상청 ⑤ 법제처 ⑥ notify. **공개 정부 API는 자체 키로 직접 호출(제3자 프록시 비경유, 진단 §C-2).** 카카오·POS는 Phase 2(포트 stub만).

### 0.2 Success Criteria
- [ ] 모든 드라이버가 PLAN_01 포트 구현, capability는 어댑터 직접 import 0
- [ ] 외부 장애가 graph를 멈추지 않음(`DriverError` 격리 + stale 캐시) — SPEC §14·§17
- [ ] data.go.kr 인증키·트래픽 한도 운영(운영계정 전환), 호출 idempotency·캐시
- [ ] 업로드 사진: tenant prefix·signed URL·`sha256`·서버 `captured_at`(진단 §D-3)
- [ ] LLM 추출/Vision 결과에 `source_url·confidence·model_version·prompt_version·token_cost·trace_id·span_id` 메타 저장
- [ ] Vision/LLM 호출은 모두 `ModelGatewayPort` 경유, provider 직접 호출 0건
- [ ] 모든 driver call은 `ToolCallEnvelope(category="driver")` + `ToolPolicyGateway`를 경유하고 `per_tool_timeout`, retry/degraded-mode, raw/normalized 저장, tenant allowlist를 가진다

---

## 1. Architecture Decisions

### 1.1 Layer Mapping
| Layer | Components |
|---|---|
| Domain | 드라이버 포트(PLAN_01에 정의됨), `DriverError`, `RegionData·WeatherData·GrantCatalog·LawText·StoredFile` DTO |
| Application | 드라이버 호출 유스케이스(캐시·degrade·idempotency 정책) |
| Infrastructure | HTTP 클라이언트 어댑터(기업마당·소진공·기상청·법제처), Supabase Storage, Vision adapter(`ModelGatewayPort` 경유), notify 구현 |

### 1.2 Key Decisions
| Decision | Rationale |
|---|---|
| 공개 API 자체 키 직접 호출 | K-skill 프록시는 개인용·제3자 데이터 통과 위험(진단 §C-2/C-3) |
| 드라이버 = 얇은 어댑터, 정책은 application | 교체·테스트 용이 |
| raw+normalized 분리 저장 | 외부 스키마 변동 대응(진단 §4.2) |
| Vision/LLM = ModelGatewayPort 경유 | token/cost·prompt/model version·eval sampling·fallback을 단일 통제점에서 계측 |
| tenant allowlist + degraded mode | 테넌트별 외부 API 허용 범위와 장애 시 fallback을 명시 |
| 카카오·POS = Phase 2 stub | 채널 결정·파트너 절차(리서치 §10.2) |
| **Store OS는 Sandbox-as-Tool(Pattern 2)를 채택한다** | DCM-007 credential 외부화 + `ToolPolicyGateway`가 모든 tool call을 감싸는 구조와 정합 — 새 결정이 아니라 implicit 선택의 명문화 `[PLAN_31 T6-F3]` |

---

## 2. Dependencies
- PLAN_01 포트(`NotifyPort·StateRepository·Outbox·TenantScope`) 확정
- data.go.kr 계정·인증키(기업마당 `crtfcKey`/`serviceKey`, 소진공 15012005, 기상청 15084084, 국세청 사업자등록 15081808), 법제처 `OC`
  - **실존검증 2026-06-19 (리서치 §11)**: 위 ID/엔드포인트 전부 라이브 확인. 법제처 본문 조회 스펙 확정 — `law_ref_fetch`는 `lawService.do?target=law`(전문) 또는 `target=lawjosub&JO=000200`(조문단위), `OC`/`ID`\|`MST`/`type=JSON`(가이드 `lsNwJoListGuide`). K-skill `korean-law-search`와 동일 흐름(직접 호출, proxy 비경유).
- Supabase Storage 버킷(tenant prefix 정책)
- PLAN_01 `ModelGatewayPort` 및 Vision 가능 provider allowlist
- **미해결**: POS 파트너 수수료·절차(리서치 §10.2 잔여), 기업마당 약관 원문

---

## 3. Test Strategy
| Type | 대상 |
|---|---|
| Unit | 정규화 매퍼(외부 응답→DTO), 캐시·degrade 정책 (HTTP 목) |
| Integration | 실제 API 스모크(플래그), Storage 업로드·signed URL, `ModelGatewayPort` 기반 Vision 판정 |
| Resilience | timeout·5xx·rate-limit 시 DriverError 격리·stale 캐시·재시도 |
| Observability | driver/model span에 `trace_id/span_id`, latency, retry, token/cost, degraded-mode 기록 |

---

## 4. Implementation Phases

### Phase 1: 드라이버 공통 베이스
**Goal**: DriverError 격리·캐시(stale 허용)·rate-limit·raw/normalized·idempotency·timeout·trace hook 공통화.
#### RED
- [ ] `test/unit/drivers/test_base_resilience.py`: timeout/5xx → DriverError, graph 비중단, stale 캐시 반환, 재시도 백오프
- [ ] `test/unit/drivers/test_driver_observability.py`: `per_tool_timeout`, retry/degraded-mode, raw/normalized ref, `trace_id/span_id` 기록
#### GREEN
- [ ] `src/infrastructure/drivers/base.py`: `BaseDriver`(httpx 클라이언트, 캐시, 재시도, raw 로그, timeout, trace hook)
#### REFACTOR
- [ ] 정책 config 외부화(타임아웃·TTL·재시도·fallback ladder·tenant allowlist)
#### Quality Gate
- [ ] `pytest test/unit/drivers/test_base_resilience.py` 통과 · ruff/mypy 0
- [ ] **PLAN_31 반영 — egress allowlist 강제** `[PLAN_31 T6-F5]`: `ToolPolicyGateway.authorize()`가 `PolicySnapshot.provider_allowlist`를 검사하여 allowlist 외 목적지를 DENY → `DriverError`로 전환하는 경로를 `test/security/test_egress_allowlist.py`로 검증(예: MON-03 allowlist=`["bizinfo.go.kr","k-startup.or.kr"]`, 허용 외 provider 호출 시 DENY). HTTP_PROXY 환경변수 의존 금지 — 정책 레이어에서 코드로 인코딩.
- [ ] **PLAN_31 반영 — credential_ref 불변식** `[PLAN_31 T6-F2]`: `BaseDriver`는 raw secret을 런타임(agent 실행 컨텍스트)에 노출하지 않고 `credential_ref`를 받아 내부 resolver에서 resolve. `ToolCallEnvelope.arguments`에 raw credential 유입 시 `BaseDriver`가 거부하는 불변식을 `test/security/test_credential_ref.py`로 검증(Phase 1은 env 기반 secret manager, DCM-007 'credential refs, never raw secrets'와 정합).

### Phase 2: 모바일웹 업로드 + Vision (EXE-01 의존)
#### RED
- [ ] `test/integration/test_upload_driver.py`: 매직링크 토큰 검증 → Supabase Storage 저장(tenant prefix), signed URL, `sha256`·서버 `captured_at` 기록, append-only
- [ ] `test/integration/test_vision_eval.py`: 사진+체크리스트 → 판정 결과 + confidence, 흐림/누락 → invalid
- [ ] `test/integration/test_vision_gateway.py`: Vision 판정이 `ModelGatewayPort`를 경유하고 `model_version·prompt_version·token_cost·trace_id`를 저장
#### GREEN
- [ ] `src/infrastructure/drivers/web_upload.py`: `web_upload_fetch` 구현
- [ ] `src/infrastructure/drivers/vision.py`: Vision 판정 adapter(체크리스트 프롬프트, `ModelGatewayPort` 경유)
#### Quality Gate
- [ ] 업로드 무결성(해시·서버시각·tenant 격리) 테스트 통과 — 진단 §D-3
- [ ] Vision provider 직접 호출 0건, fallback/degraded-mode 동작 확인

### Phase 3: 기업마당 지원사업 API (MON-03 의존)
#### RED
- [ ] `test/unit/drivers/test_bizinfo_mapper.py`: `bizinfoApi.do` 응답(분야·사업명·신청시작/종료·소관/수행/접수기관·등록일·상세URL) → `GrantCatalog` 정규화
- [ ] `test/integration/test_bizinfo_fetch.py`(플래그): crtfcKey 호출, JSON, 페이지네이션, 한도 내 일배치
#### GREEN
- [ ] `src/infrastructure/drivers/bizinfo.py`: `grant_api_fetch`(엔드포인트 `https://www.bizinfo.go.kr/uss/rss/bizinfoApi.do`)
- [ ] K-Startup 2차 소스 어댑터(공공데이터 15125364)
#### Quality Gate
- [ ] 매퍼 단위·스모크 통과, 운영계정 한도(10만/일) 내 배치 설계 확인

### Phase 4: 소진공 상권 + 기상청 + 법제처
#### RED
- [ ] `test/unit/drivers/test_region_mapper.py`: 소진공 15012005 → `RegionData`(업종 대/중/소·좌표)
- [ ] `test/unit/drivers/test_weather_mapper.py`: 기상청 15084084 → `WeatherData`
- [ ] `test/integration/test_law_ref.py`: 법제처 `lawService.do`(OC) 조문 → `LawText` → OKF RuleReference 저장(계산 미사용)
#### GREEN
- [ ] `src/infrastructure/drivers/region.py`·`weather.py`·`law_ref.py`
#### Quality Gate
- [ ] 매퍼·통합 통과, 법제처 결과가 OKF 근거로만 적재(계산 경로 차단 확인) — 리서치 §10.3

### Phase 5: notify_send (인앱) + Phase 2 stub
#### RED
- [ ] `test/unit/drivers/test_notify.py`: 모바일웹/대시보드 인앱 알림 전달, 실패 시 fallback queue, opt-out 존중
#### GREEN
- [ ] `src/infrastructure/drivers/notify.py`: `NotifyPort` 구현(channel=web/app/magiclink)
- [ ] `kakao_*`(알림톡)·`pos_fetch`(토스플레이스) = Phase 2 stub + 인터페이스 주석
#### Quality Gate
- [ ] notify 단위 통과, Phase 2 stub가 포트 계약 준수

---

## 5. Risk Assessment
| Risk | P | I | Mitigation |
|---|---|---|---|
| 공공 API 스키마/정책 변경(HTTPS 전환 등) | 중 | 중 | raw 저장 + 매퍼 격리 + 스모크 |
| data.go.kr 한도 초과 | 중 | 중 | 운영계정 전환, 캐시, 배치 |
| Vision 판정 오류 | 중 | 중 | confidence 임계, invalid 재요청, 사람 검토(L3) |
| POS/카카오 미확정 | 중 | 저 | 포트 stub, Phase 2 |

## 6. Rollback Strategy
| Phase | 실패 시 |
|---|---|
| 3 기업마당 | 캐시·수동 공고 입력 fallback |
| 2 Vision | 사람 수동 판정으로 강등(L1) |
| 5 notify | 대시보드 표시만(푸시 없이) |

## 7. Progress Tracking
- Phase 1 베이스: 0% · Phase 2 업로드/Vision: 0% · Phase 3 기업마당: 0% · Phase 4 소진공/기상청/법제처: 0% · Phase 5 notify: 0% · **Overall 0%**

## 8. Notes & Learnings
- 드라이버는 포트 뒤에만 노출 → capability 무영향 교체 가능.
- 법제처는 "근거", 계산 아님(PLAN_05/룰엔진과 경계).
- POS 수수료·기업마당 약관은 리서치 잔여 → 확정 시 본 문서 갱신.
- **PLAN_31 반영 (2026-06-19)**:
  - `[T6-F5]` egress allowlist: `ToolPolicyGateway`가 driver HTTP 호출 이전에 `PolicySnapshot.provider_allowlist`를 검사해 DENY → `DriverError`. 환경변수(HTTP_PROXY)에 의존하지 않고 정책 레이어에서 코드로 강제. capability별 시드값(MON-03=`["bizinfo.go.kr","k-startup.or.kr"]` 등)을 `PolicySnapshot` 초기값으로 정의.
  - `[T6-F2]` credential_ref: `BaseDriver`는 `credential_ref` 핸들만 수신하고 내부 resolver가 resolve — `ToolCallEnvelope.arguments`에 raw secret 유입 시 즉시 거부. DCM-007 'credential refs, never raw secrets' 계약과 정합.
  - `[T6-F3]` Sandbox-as-Tool(Pattern 2) 채택 명문화: 별도 sandbox 인프라 불필요, ToolPolicyGateway seam이 경계를 담당.

---
*내 가게 매니저 · PLAN_02 드라이버 · 2026-06-14*
