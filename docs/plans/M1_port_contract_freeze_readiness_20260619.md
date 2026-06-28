# M1 포트 계약 동결 — Readiness 패키지 (사인오프용)

> **Historical sign-off package.** M1 port freeze was completed on 2026-06-25; unchecked sign-off boxes below are archival and not live implementation status.

**작성**: 2026-06-19 · **대상 결정자**: 민수 + 태환 (페어) · **상위**: PLAN_25 §M1 / PLAN_31 §8 / PLAN_27 §1215

> 이 문서는 **M1 "포트 계약 동결"** 사인오프를 위한 증거 패키지다. 코드/테스트는 준비 완료 상태이며, 동결(freeze)은 페어의 명시적 결정 사항이다. 동결 후 `src/domain/interfaces/ports.py` 시그니처 변경은 영향 종속표(capability·driver) 추적을 동반한다.

## 1. M1 동결 기준 vs 현황

| 기준 (PLAN_25 §M1 완료조건) | 상태 | 증거 |
|---|---|---|
| 포트 계약 표면 완비 | ✅ | `ports.py` frozen dataclass/Protocol 76개 정의 |
| `pytest -m "not awaiting_impl"` green | ✅ | **52 passed, 0 fail** (102 awaiting_impl = 구현 대기 spec, 정상) |
| `ports.py` ↔ SPEC 코드블록 동기화 | ✅ | RuntimeIdentity ports 21필드 = SPEC §3.0.1 21필드. PolicySnapshot/ToolDecision/ToolCallEnvelope parity 테스트 green |
| 도메인 순수성 (외부 import 0) | ✅ | AST 검사 0건, `mypy src/domain` 0 error |
| 린트 | ✅ | `ruff check src` 0 error |

## 2. 이번 사이클 materialize된 계약 (동결 대상 표면)

### 2.1 도메인 코어 (PLAN_01 Phase 1)
엔티티 8 (Tenant·Store·User·Actor·PendingWrite·ApprovalRequest·AuditLog·AutonomyState),
VO 5 (TenantId·StoreId·Role·MutabilityTier·AutonomyLevel) + write-path 상태머신, 에러 5.

### 2.2 Tier 0.5 (PLAN_31 §8) — 11종 중 9종 materialize, 2종 게이트 보류
| 묶음 | materialize 완료 | 보류(정당한 게이트) |
|---|---|---|
| §8.1 (3) | ObservabilityEnvelope(35) · SubagentRuntimeManifest +5 · Eval 6종 | — |
| §8.2 (8) | compensation_ref · ModelUsage(TypedDict) · warning_threshold_pct · cache_profile · RetryPolicy/TimeoutPolicy/concurrent_input_policy · **auth_type+caller_actor_id** | `CrossRunContextStore`(Phase 2) · `policy_event_ref`(proposed/팀 트리아지) |

### 2.3 PLAN_27 Task 0 canonical parity (5종)
RuntimeIdentity · PolicySnapshot · ToolDecision · **RunTransition(신규)** · KnowledgeContext — 전부 ports.py + parity 테스트 green.

## 3. P0 게이트 (PLAN_27 §1215) — 9/9 contract-green (2026-06-19 감사)
G1 gateway write-only 잔재 0 · G2 3-게이트웨이 존재 · G3 canonical parity · G4 SPEC durable state table+checkpoint · G5 approval/outbox DDL(uniqueness+resume_nonce) · G6 C5 단일경로 · G7 PLAN_01 RED 테스트 · G8 TESTING.md 매핑 · G9 capability autonomy 모순 0.
> **경계**: Tasks 1-5의 **GREEN 구현**(상태머신/RLS/outbox DB)은 `awaiting_impl`이며 **item 3(Supabase) 선결**. contract-green과 impl-green을 구분한다.

## 4. 동결에 영향 없는 의도적 잔여
- `CrossRunContextStore` — PLAN_01 §1.1 COALA: Episodic = Phase 2 연기.
- `policy_event_ref` — PLAN_29 §5: proposed, 팀 트리아지 전 envelope 미포함.
- 위 2종은 **신규 계약 추가**라 동결된 기존 표면을 깨지 않는다(향후 additive).

## 5. 사인오프 체크리스트 (민수 + 태환)
- [ ] §2 계약 표면이 capability(PLAN_03~05)·driver(PLAN_02)가 의존하기에 충분한가
- [ ] §8.2 보류 2종(Phase2/proposed)을 동결 범위 밖으로 두는 데 동의
- [ ] auth_type 어휘(on_behalf_of/platform_service_account) 및 구현 상세 PLAN_08 위임 동의
- [ ] 동결 후 시그니처 변경 = 영향 종속표 추적 규칙 합의
- [ ] **동결 선언** → PLAN_25 W1.1 / P0 Gate Ledger Task 0 상태를 "Frozen"으로 전환

---
*내 가게 매니저 · M1 동결 readiness · 팀 내부 전용 · 2026-06-19*
