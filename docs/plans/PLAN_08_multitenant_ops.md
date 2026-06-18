# 구현 계획 — PLAN_08 멀티테넌트 본격화 & RBAC (WS-1)

**Phase 2 · Operator OS** · **상위**: [PLAN_07_phase2.md](./PLAN_07_phase2.md) · **종속**: PLAN_01
**Status**: Planned · **SPEC**: §1.4·§5·§16 · **C5 확정 반영**

> Phase 1의 backend-mediated `TenantScope` 포트·RLS를 **다테넌트 운영 수준**으로 강화한다. Backend worker/API path는 transaction-local GUC를 유지하고, 사용자 direct PostgREST/Supabase path가 필요한 표면은 JWT claim + canonical tenant helper를 추가한다.

## 0. Success Criteria
- [ ] 다테넌트 동시 운영, cross-tenant 침투 0 (전 표면: DB·체크포인터·OKF repo·검색·Storage)
- [ ] cross-tenant 침투 0 표면을 credential·cache/queue·trace/eval·budget/quota까지 확장
- [ ] 테넌트 온보딩(생성·플랜·관리자 초대) + 매장 이동·브랜드 통합 운영 이벤트
- [ ] Phase 2 control plane: tenant policy, model/tool allowlist, connector credential, quota/budget, audit retention 관리
- [ ] tenant quota와 noisy-neighbor 차단(LLM token, driver call, queue, storage, trace retention)
- [ ] service_role 미사용(테넌트 데이터), worker는 명시 scope + break-glass audit
- [ ] RBAC 5-role 매트릭스(Platform/Tenant/Store/Staff/Agent) 본격 강제

## 1. Architecture
| Layer | Components |
|---|---|
| Domain | `TenantOnboarding`·`Membership`·`BreakGlassGrant` 엔티티, RBAC 규칙 |
| Control Plane | tenant policy, RBAC, model/tool allowlist, connector credentials, quota/budget, audit retention |
| Application | `OnboardTenant`·`MoveStore`·`MergeBrand`·`GrantBreakGlass`·`SetTenantQuota` 유스케이스 |
| Infra | canonical tenant helper(GUC 우선, JWT fallback), 체크포인터/OKF/검색/Storage/cache/queue/trace 테넌트 격리, audit |

## 2. Phases
### Phase 1: C5 JWT direct path 강화
- RED: `test/security/test_jwt_rls.py` — 사용자 직접접근(PostgREST/Supabase) JWT 클레임 격리, GUC backend path와 semantics 일관
- GREEN: Supabase Auth `tenant_id` 커스텀 클레임, `app.current_tenant_id()` helper(`current_setting('app.tenant_id', true)` 우선, 없으면 `auth.jwt()->>'tenant_id'` fallback)
- Gate: backend GUC path와 JWT direct path 모두 cross-tenant 0. 실패 시 direct access를 닫고 Phase 1 backend-mediated path로 rollback.
### Phase 2: 테넌트 온보딩 & 운영 이벤트
- RED: `test/integration/test_onboarding.py` — 테넌트 생성·관리자 초대·플랜; 매장 이동 시 (tenant_id,store_id) 재배치 정합
- GREEN: 온보딩/이동/통합 유스케이스
- Gate: 운영 이벤트 후에도 복합 FK·RLS 정합
### Phase 3: RLS 밖 격리 강화
- RED: `test/security/test_isolation_surfaces.py` — 체크포인터·OKF repo·검색 인덱스·Storage·cache/queue·trace/eval·credential·budget 모두 cross-tenant 0
- GREEN: thread_id 테넌트 인코딩, OKF 테넌트별 repo, 검색 tenant 필터, Storage prefix 정책, cache/queue key prefix, trace/eval ACL
- Gate: 전 표면 침투 테스트 통과(진단 §D-4)
### Phase 4: RBAC 본격 & break-glass
- RED: `test/security/test_rbac_full.py` — 5-role 매트릭스, service_role 차단, break-glass는 audit 필수
- GREEN: RBAC 서비스 확장, break-glass 워크플로
- Gate: 매트릭스·break-glass audit 통과
### Phase 5: Tenant quota & control plane
- RED: `test/integration/test_tenant_quota.py` — tenant별 LLM token, driver call, queue, storage, trace retention quota 초과 시 fail-closed/degraded-mode
- GREEN: control plane API/DB(`tenant_policy`, `tenant_quota`, `model_allowlist`, `tool_allowlist`, `connector_secret_ref`)
- Gate: noisy-neighbor 부하 테스트에서 타 tenant p95·budget 영향 없음

## 3. Risk/Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| 격리 표면 누락 | 중 | 높음 | 표면별 침투 테스트 체크리스트 |
| JWT/GUC 이중경로 불일치 | 중 | 높음 | `app.current_tenant_id()` canonical helper + 양경로 테스트 |
| noisy neighbor | 중 | 중 | tenant quota, queue partition, per-tenant rate limit |
Rollback: JWT direct path 실패 시 direct access를 닫고 GUC backend path로 운영.

## 4. Progress: P1~P5 0% · Overall 0%
## 5. Notes: C5 확정 구현체. 격리 표면은 진단 §D-4 + PLAN_26 S17 체크리스트 기준.

---
*PLAN_08 멀티테넌트 본격화 · 2026-06-14*
