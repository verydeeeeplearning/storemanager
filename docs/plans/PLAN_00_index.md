# 구현 계획 — 마스터 인덱스 (PLAN_00)

**My Shop Manager · Implementation Plan Index & ADR**

| 항목 | 내용 |
|---|---|
| 문서 | 구현 계획 마스터 인덱스 (분할 계획 세트의 spine) |
| 상태 | In Progress — 합의(ralplan) 완료, 자식 문서 작성 대기 |
| 작성일 | 2026-06-14 |
| 기반 | `내가게매니저_제품SPEC_v1.0.md` + 진단 보고서 + 데이터소스 리서치 v2.0 |
| 방법 | ralplan 합의(인라인 RALPLAN-DR 심의) |
| 규약 | 전역 CLAUDE.md "Feature Planning & TDD Protocol" + Clean Architecture |

---

## 1. 목적

SPEC을 **구현 가능한 단위로 분할한 상세 계획 문서 세트**로 전개한다. 각 자식 문서는 전역 프로토콜의 TDD 단계(RED→GREEN→REFACTOR)·품질 게이트·Clean Architecture 체크리스트를 따른다. 본 문서는 그 세트의 **인덱스·빌드 순서·공통 규약·ADR**이다.

---

## 2. RALPLAN-DR 합의 요약

### 2.1 Principles (원칙)

1. **Phase 1 MVP에 집중하되 기반은 day-1.** 멀티테넌시(tenant_id+RLS)·식별자·감사·OKF/State는 처음부터, 기능은 3개로 좁힌다(SPEC §19, 진단 §E-7).
2. **Clean Architecture 종속 방향 준수.** 문서 분할도 레이어(도메인←유스케이스←어댑터←프레임워크)를 반영한다.
3. **각 capability는 테스트 가능한 수직 슬라이스.** TDD로 독립 배포·롤백 가능해야 한다.
4. **공유 인프라(기반·드라이버)는 한 번만 수평 설계**해 capability가 재사용한다.
5. **계획 문서 자체가 단일 진실원**: SPEC 섹션 번호로 추적, 진단 정정·리서치 소싱을 인라인 참조.

### 2.2 Decision Drivers (상위 3)

1. **문서가 길다** → 한 파일은 인지 한계를 넘는다. 분할 + 인덱스 필수.
2. **종속성**: 모든 capability가 기반(RLS·kernel·식별자)과 드라이버에 의존 → 기반·드라이버를 먼저 고정해야 capability를 병렬 작성 가능.
3. **MVP 우선순위**: 외부 의존 없이 즉시 착수 가능한 모듈이 8개(리서치 §8) → capability 문서는 MVP부터.

### 2.3 Viable Options (분할 방식)

| 옵션 | 구조 | Pros | Cons |
|---|---|---|---|
| **A. 레이어별** | foundation/kernel/drivers/capabilities/crosscutting | Clean Arch와 1:1, 종속순서 명확 | capability가 레이어를 가로질러 cross-doc 참조 폭증, "기능 단위 진행" 어려움 |
| **B. Phase별** | phase1/phase2/phase3 + 모듈 | 출시 정렬 | 기반 작업이 Phase에 흩어짐, 재사용성↓, 한 Phase 문서가 다시 비대 |
| **C. 하이브리드 (채택)** | 기반(수평) + 드라이버(수평) + capability별 수직 슬라이스 + 크로스커팅 | 기반·드라이버 1회 설계, capability는 독립 TDD 슬라이스, 종속순서 유지 | 파일 수↑ → 인덱스로 보완 |

> **단일 안으로 수렴한 이유**: A는 기능 단위 진행·TDD 슬라이스와 충돌, B는 기반 분산·문서 비대 재발. C만이 원칙 1·2·3과 드라이버 2·3을 동시에 만족.

### 2.4 Architect 반론·긴장·합의 (인라인 steelman)

- **Antithesis (가장 강한 반론)**: "capability 수직 슬라이스는 기반·드라이버와 강결합돼, 기반 문서가 바뀌면 모든 capability 문서가 흔들린다. 차라리 레이어별(A)로 변경 파급을 한 레이어에 가두는 게 유지보수에 낫다."
- **Tradeoff tension**: 변경 격리(A 유리) ↔ 기능 단위 진행성·독립 배포·TDD(C 유리). 초기 구현 단계에서는 **진행성·독립 검증**이 변경 격리보다 가치가 크다(아직 기반이 자주 바뀌지만, capability는 슬라이스로 빠르게 끝내야 PMF 검증).
- **Synthesis (종합)**: C를 채택하되 **기반·드라이버 문서를 "계약(인터페이스) 우선"** 으로 작성해 결합을 약화한다. capability 문서는 기반의 *구체 구현*이 아니라 *포트/계약*(예: `state_query`, `notify_send`, RLS 불변식)에만 의존하도록 명시 → A의 변경 격리 이점을 C 안에서 흡수.

### 2.5 Critic 평가 (인라인)

- 원칙↔옵션 일관성: ✅ C가 원칙 1~5 충족.
- 대안 공정성: ✅ A·B의 실질 장점(변경격리·출시정렬)을 명시하고 synthesis로 일부 흡수.
- 리스크 완화 명확성: ✅ "계약 우선" + 인덱스 + 종속 그래프.
- 테스트 가능 수용기준: ✅ 자식 문서마다 TDD 단계·품질게이트 강제(§5).
- 검증 단계 구체성: ✅ 빌드 순서·게이트 정의.
- **Verdict: APPROVE** (조건: ① 자식 문서는 SPEC 섹션 번호 추적 ② 기반/드라이버는 계약 우선 ③ 미해결 결정 C1~C6·MVP 3번째는 문서에 TODO로 명시).

---

## 3. ADR — 구현 계획 문서 구조

- **Decision**: 구현 계획을 **하이브리드(C)** 로 분할한다 — 마스터 인덱스 + 기반(수평) + 드라이버(수평) + capability별 수직 슬라이스 + 크로스커팅.
- **Drivers**: 문서 길이, 종속성(기반→capability), MVP 우선순위.
- **Alternatives considered**: A 레이어별(변경격리 우수하나 기능 진행성 약화), B Phase별(출시정렬이나 기반 분산·비대 재발).
- **Why chosen**: 진행성·독립 TDD·재사용을 동시 충족, "계약 우선"으로 결합 약화하여 A의 이점 일부 흡수.
- **Consequences**: 파일 수 증가(인덱스로 관리), 기반 계약 변경 시 영향받는 capability를 인덱스 종속표로 추적.
- **Follow-ups**: C1~C6 결정, MVP 3번째 확정, 자식 문서 순차 작성.

---

## 4. 문서 세트 맵

> 각 자식 문서는 `docs/plans/` 하위. SPEC 섹션을 추적하고 진단·리서치를 인라인 참조한다.

| 파일 | 범위 | SPEC 근거 | 종속 | 우선 |
|---|---|---|---|---|
| **PLAN_00_index.md** (본 문서) | 인덱스·ADR·규약·순서 | 전체 | — | — |
| **PLAN_01_foundation.md** | 멀티테넌시·RLS·State 스키마·Runtime Identity·Durable Execution/Outbox·Approval Model·RBAC·OKF thin adapter·Agent Kernel 스켈레톤(graph·checkpointer·HITL) | §1·§2·§3·§5·§6·§7 + 진단 S1·S2·S3·#10 | — (최우선) | P0 |
| **PLAN_02_drivers.md** | 모바일웹 업로드+Vision, 기업마당, 소진공, 기상청, 법제처, notify_send / 계약(포트) 우선 | §4.6·§13 + 리서치 v2.0 §10 | 01 | P0 |
| **PLAN_03_cap_EXE-01.md** | 매뉴얼 디지털화+사진인증 (수직 슬라이스, TDD) | §12.2 | 01,02 | P1(MVP) |
| **PLAN_04_cap_MON-03.md** | 지원금 헌터 (수직 슬라이스, TDD) | §9.4 | 01,02 | P1(MVP) |
| **PLAN_05_cap_PEO-01.md** | AI 스케줄러(근로기준법 제약 체크) | §8.2 | 01,02 | P1(MVP) |
| **PLAN_05B_cap_MON-02.md** | 순마진 계산기(결정적, 외부의존 0) | §9.3 | 01,(02) | P1(MVP) |
| **PLAN_06_crosscutting.md** | 보안·PII Data Classification·Trace Redaction·Cost Model·Autonomy Guardrails·eval→promotion·Production Readiness Tests | §15·§16·§17·§18 + 진단 S4·S7·S8·S9·S10 | 01~05 | P1(상시) |
| **PLAN_07_phase2.md** | 멀티테넌트·카카오·POS·eval/L3·잔여 capability 11개·대시보드 (프로그램 계획, PLAN_08~23 스폰) | §19 Phase 2 | 01~06 | P2 |

---

## 5. 공통 규약 (모든 자식 문서)

전역 CLAUDE.md "Feature Planning & Implementation Protocol"을 따른다:

- **TDD 단계**: 각 Phase는 RED(실패 테스트 먼저) → GREEN(최소 구현) → REFACTOR.
- **Clean Architecture 체크리스트**: 도메인 무의존, 유스케이스는 포트 인터페이스에만 의존, DI는 composition root, DTO 경계.
- **품질 게이트(Phase별)**: 빌드·테스트 통과, 린트/타입, 종속규칙, 보안, 수동확인.
- **문서 템플릿**: Overview/Success Criteria → Architecture(레이어 매핑) → Dependencies → Test Strategy → Phases(체크박스) → Quality Gate → Risk → Rollback → Progress → Notes.
- **추적성**: 모든 항목에 SPEC 섹션 번호 + (해당 시) 진단 정정#/리서치§ 인용.
- **계약 우선(본 ADR)**: PLAN_01·02는 포트/계약(시그니처·불변식)을 먼저 확정, capability는 계약에만 의존.

---

## 6. 빌드 순서 (종속 그래프)

```
PLAN_01 기반 (RLS·식별자·kernel·승인·OKF)  ← 최우선, 단독 선행
        │
        ▼
PLAN_02 드라이버 (계약 우선; 업로드/Vision·기업마당·법제처…)
        │
   ┌────┼─────────────┐
   ▼    ▼             ▼
PLAN_03 PLAN_04 PLAN_05 PLAN_05B  ← MVP capability(4개), 기반+필요 드라이버 후 병렬
EXE-01  MON-03  PEO-01  MON-02
   └──────┴───────┴───────┘
        │
        ▼
PLAN_06 크로스커팅 (보안·PII·trace·cost·autonomy·eval·readiness) ← 상시 병행, 출시 게이트
```

- **P0 선행**: PLAN_01 → PLAN_02. (capability의 모든 종속이 여기 고정)
- **P1 병렬**: PLAN_03/04/05는 기반+자기 드라이버 확정 후 동시 진행 가능.
- **P1 상시**: PLAN_06는 capability와 병행하며 출시 전 게이트.

---

## 7. 미해결 결정 (자식 문서에 TODO로 명시)

| ID | 결정 | 영향 문서 |
|---|---|---|
| C1 | 룰엔진 build-vs-buy (노무·세무) — *자체빌드 방향(룰 2-레이어)* | PLAN_05·21, PLAN_20 |
| ~~C2~~ ✅ | **MVP = 4개 확정** (EXE-01·MON-03·PEO-01·MON-02) | PLAN_05·05B |
| ~~C3~~ ✅ | 자체 Driver 범위 — 리서치 v2.0로 확정 | PLAN_02 |
| ~~C4~~ ✅ | 비용 **산식·구조 확정**(본사료+지점단가, MRR 정합). 가격 *숫자*는 창업자 확정 | PLAN_06 |
| ~~C5~~ ✅ | **GUC 트랜잭션 로컬(전용 app role) + service_role 금지 + JWT 병행** | PLAN_01·08 |
| ~~C6~~ ✅ | **4계층 trace + redaction default-on + per-tenant off + Data Classification** | PLAN_06 |

> **MVP 3번째 권고**: 페인포인트 1위라 **PEO-01 스케줄러**가 가치 우위, **MON-02 순마진**이 외부의존 0으로 리스크 최저. C2에서 확정.

---

## 8. 진행 현황

- [x] PLAN_00 인덱스·ADR (본 문서)
- [x] PLAN_01 기반 (7 Phase: 도메인·포트 → State/RLS → Identity → Kernel → Write-path/RBAC → Outbox → OKF)
- [x] PLAN_02 드라이버 (5 Phase: 베이스 → 업로드/Vision → 기업마당 → 소진공/기상청/법제처 → notify)
- [x] PLAN_03 EXE-01 (5 Phase: 매뉴얼도메인 → 캡처/무결성 → 판정 → 알림/배포 → Learn/E2E)
- [x] PLAN_04 MON-03 (5 Phase: 도메인/매칭 → 수집 → 매칭/초안 → 알림/T3 → Learn/E2E)
- [x] PLAN_05 PEO-01 스케줄러 (5 Phase) — **C2 확정: MVP 4개**
- [x] PLAN_05B MON-02 순마진 (4 Phase) — **C2 확정: MVP 4개**
- [x] PLAN_06 크로스커팅 (6 Phase: PII → Trace → Guardrails → Promotion → Cost → Readiness)
- [x] PLAN_07 Phase 2 프로그램 계획 (6 WS)
- [x] **PLAN_08~23 Phase 2 상세 (16개)**: 08 멀티테넌트 · 09 카카오 · 10 POS · 11 eval/승급 · 12 GRO-01 · 13 GRO-02 · 14 GRO-03 · 15 INT-01 · 16 INT-02 · 17 INT-03 · 18 EXE-02 · 19 EXE-03 · 20 MON-01 · 21 PEO-02 · 22 PEO-03 · 23 대시보드

Overall: **25/25 계획 문서 완료** (Phase 1 상세 + Phase 2 프로그램·상세). **MVP = EXE-01 + MON-03 + PEO-01 + MON-02 (4개)** · C1~C6 결정 완료(C4 가격숫자만 창업자 확정) · Phase 3(PLAN_30+)는 착수 시 스폰

---

## 9. Notes & Learnings

- ralplan 합의는 서브에이전트 불안정으로 인라인 RALPLAN-DR로 수행(투명 고지).
- "계약 우선" 합성안이 capability↔기반 결합 리스크의 핵심 완화책.
- 자식 문서는 한 번에 하나씩 작성(문서 길이 관리), 작성 시 SPEC 최신본 + 진단 정정 반영.

---

*내 가게 매니저 · 구현 계획 마스터 인덱스 PLAN_00 · 팀 내부 전용 · 2026-06-14*
