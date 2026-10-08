# 구현 계획 — PLAN_08 멀티테넌트 본격화 & RBAC (WS-1)

**Phase 2 · Operator OS** · **상위**: [PLAN_07_phase2.md](./PLAN_07_phase2.md) · **종속**: PLAN_01
**Status**: Partial · domain rules + local migration/JWT/RLS tests GREEN · production onboarding/control-plane wiring and hosted rollout pending · **SPEC**: §1.4·§5·§16 · **C5 확정 반영**

> 제품 Phase 1의 backend-mediated `TenantScope` 포트·RLS를 **다테넌트 운영 수준**으로 강화한다. Backend worker/API path는 transaction-local GUC를 유지한다. 사용자 direct PostgREST/Supabase JWT path는 제품 Phase 1 범위가 아니며, 본 PLAN_08 착수 시점에만 canonical tenant helper를 추가해 연다.

## 0. Success Criteria
- [ ] 다테넌트 동시 운영, cross-tenant 침투 0 (전 표면: DB·체크포인터·OKF repo·검색·Storage)
- [ ] cross-tenant 침투 0 표면을 credential·cache/queue·trace/eval·budget/quota까지 확장
- [ ] 테넌트 온보딩(생성·플랜·관리자 초대) + 매장 이동·브랜드 통합 운영 이벤트
- [ ] Phase 2 control plane: tenant policy, model/tool allowlist, connector credential, quota/budget, audit retention 관리
- [ ] tenant quota와 noisy-neighbor 차단(LLM token, driver call, queue, storage, trace retention) (PLAN_70 Phase 3에서 제거, 필요하면 git 이력에서 복원)
- [ ] service_role 미사용(테넌트 데이터), worker는 명시 scope + break-glass audit
- [ ] RBAC 5-role 매트릭스(Platform/Tenant/Store/Staff/Agent) 본격 강제

## 1. Architecture
| Layer | Components |
|---|---|
| Domain | `TenantOnboarding`·`Membership`·`BreakGlassGrant` 엔티티, RBAC 규칙 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| Control Plane | tenant policy, RBAC, model/tool allowlist, connector credentials, quota/budget, audit retention |
| Application | `OnboardTenant`·`MoveStore`·`MergeBrand`·`GrantBreakGlass`·`SetTenantQuota` 유스케이스 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| Infra | canonical tenant helper(GUC 우선, JWT fallback), 체크포인터/OKF/검색/Storage/cache/queue/trace 테넌트 격리, audit |

### 1.1 Agent 인가 유형 분리 [PLAN_31 T11-F4 / T10-F3]
`RuntimeIdentity`에 `auth_type: Literal['on_behalf_of', 'platform_service_account']` 필드를 추가한다.

**Store OS 유형 매핑:**
| auth_type | 대표 케이스 | 설명 |
|---|---|---|
| `on_behalf_of` | 카카오 알림톡 발송 | 특정 테넌트(가게)의 채널 자격으로 대리 실행. 해당 테넌트 컨텍스트에 귀속 |
| `platform_service_account` | 정부 API 배치 수집 (MON-03) | 플랫폼 고정 서비스 자격(공용 credential). 테넌트 귀속 없는 공용 실행 |

**운영 규칙:**
- `platform_service_account`의 connector credential은 `tenant_allowlist`로 격리될 때까지 위험 액션(R3·R4)에 HITL gate 의무. `tenant_allowlist`가 미설정 상태에서 R3 이상 액션 시도 시 `ToolPolicyGateway`가 DENY.
- audit log에 `auth_type`·`caller_actor_id` 필드를 반드시 기록한다(규제 증거).
- 두 유형 모두 `PolicySnapshot` frozen 재현 경로를 동일하게 따른다(비동기 경로 포함).

**Quality Gate 추가 항목 (Stage 4 RBAC + Stage 5 Control Plane):**
- [ ] `auth_type='platform_service_account'` + `tenant_allowlist` 미설정 + 위험 액션(R3) 조합 → HITL gate 발동 테스트
- [ ] audit log에 `auth_type`·`caller_actor_id` NOT NULL 검증
- [ ] `on_behalf_of` 경로에서 타 테넌트 credential 접근 시 cross-tenant 0 확인

## 2. Workstream Stages
### Stage 1: C5 JWT direct path 강화 (Phase 2 전용)
- RED: `test/security/test_jwt_rls.py` — 사용자 직접접근(PostgREST/Supabase) JWT 클레임 격리, GUC backend path와 semantics 일관
- GREEN target: Supabase Auth `tenant_id` 커스텀 클레임, `app.current_tenant_id()` helper(`current_setting('app.tenant_id', true)` 우선, 없으면 `auth.jwt()->>'tenant_id'` fallback)
- Gate: backend GUC path와 JWT direct path 모두 cross-tenant 0. 실패 시 direct access를 닫고 제품 Phase 1 backend-mediated path로 rollback.
### Stage 2: 테넌트 온보딩 & 운영 이벤트
- RED: `test/integration/test_onboarding.py` — 테넌트 생성·관리자 초대·플랜; 매장 이동 시 (tenant_id,store_id) 재배치 정합
- GREEN target: 온보딩/이동/통합 유스케이스
- Gate: 운영 이벤트 후에도 복합 FK·RLS 정합
### Stage 3: RLS 밖 격리 강화
- RED: `test/security/test_isolation_surfaces.py` — 체크포인터·OKF repo·검색 인덱스·Storage·cache/queue·trace/eval·credential·budget 모두 cross-tenant 0 (PLAN_70 Phase 3 D-14: 이 이름의 시험 파일은 시험 전용 사본만 검사해 지웠다. 이 RED 는 아직 실현되지 않았고, 필요하면 git 이력에서 복원)
- GREEN target: thread_id 테넌트 인코딩, OKF 테넌트별 repo, 검색 tenant 필터, Storage prefix 정책, cache/queue key prefix, trace/eval ACL
- Gate: 전 표면 침투 테스트 통과(진단 §D-4)

  **Cross-tenant eval 집계 규칙 [PLAN_31 T10-F9]:** 테넌트 간 eval 점수를 플랫폼 수준에서 집계(예: 모델 성능 벤치마크, 공통 rubric 기준선)할 때는 **테넌트 식별자를 완전 제거한 익명화(anonymization)** 후에만 허용한다. 개별 테넌트의 eval raw 레코드가 타 테넌트에 노출되는 경로를 차단해야 한다.
  - 집계 쿼리에는 `tenant_id` 컬럼을 제거하거나 해시/UUID 치환 후 사용.
  - `test/security/test_isolation_surfaces.py`에 "eval 집계 결과에서 tenant_id 역추적 불가" 테스트 케이스 포함. (PLAN_70 Phase 3 D-14: 파일을 지웠다, 필요하면 git 이력에서 복원)
### Stage 4: RBAC 본격 & break-glass
- RED: `test/security/test_rbac_full.py` — 5-role 매트릭스, service_role 차단, break-glass는 audit 필수
- GREEN target: RBAC 서비스 확장, break-glass 워크플로
- Gate: 매트릭스·break-glass audit 통과
### Phase 5: Tenant quota & control plane
- RED: `test/integration/test_tenant_quota.py` — tenant별 LLM token, driver call, queue, storage, trace retention quota 초과 시 fail-closed/degraded-mode (PLAN_70 Phase 3에서 제거, 필요하면 git 이력에서 복원)
- GREEN target: control plane API/DB(`tenant_policy`, `tenant_quota`, `model_allowlist`, `tool_allowlist`, `connector_secret_ref`)
- Gate: noisy-neighbor 부하 테스트에서 타 tenant p95·budget 영향 없음

## 3. Risk/Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| 격리 표면 누락 | 중 | 높음 | 표면별 침투 테스트 체크리스트 |
| JWT/GUC 이중경로 불일치 | 중 | 높음 | `app.current_tenant_id()` canonical helper + 양경로 테스트 |
| noisy neighbor | 중 | 중 | tenant quota, queue partition, per-tenant rate limit |
Rollback: JWT direct path 실패 시 direct access를 닫고 GUC backend path로 운영.

## 4. Progress: domain/use-case contracts and local schema/JWT sensors GREEN; P1~P5 production APIs, full isolation-surface wiring, quota runtime and hosted rollout pending (PLAN_70 Phase 3에서 제거, 필요하면 git 이력에서 복원)
## 5. Notes: C5 확정 구현체. 격리 표면은 진단 §D-4 + PLAN_26 S17 체크리스트 기준.
- **PLAN_31 반영 — Agent 인가 유형 분리** [T11-F4 / T10-F3]: `RuntimeIdentity.auth_type` 이원화(`on_behalf_of` / `platform_service_account`) + audit log 필수 필드(`auth_type`, `caller_actor_id`) — 상세: §1.1.
- **PLAN_31 반영 — cross-tenant eval 집계 익명화** [T10-F9]: 플랫폼 수준 eval 집계 시 tenant 식별자 제거 의무 — 상세: Stage 3.

---
*PLAN_08 멀티테넌트 본격화 · 2026-06-14*
