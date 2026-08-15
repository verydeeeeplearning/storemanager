# PROVENANCE.md — 이식 자산의 출처 기록

> **왜 이 파일이 있나.** `src/{domain,application,infrastructure}/agents/`와
> `test/{unit,integration,e2e}/agents/`의 상당수는 이 레포에서 처음 쓰인 코드가 아니라
> **다른 곳에서 만들어져 이식된** 것이다. 6개월 뒤 누군가 "이 94개 파일이 어디서 왔고
> 왜 이렇게 생겼나"를 물을 때 답이 있어야 한다.
>
> 관리 대상: PLAN_46 Phase 6.4. 정본 경위는 `docs/plans/PLAN_45_donor_transplant.md`.

---

## 1. Deep Agent 엔진 (2026-08-14 이식)

| 항목 | 값 |
|---|---|
| 출처 | **팀 자체 산출물** — 사용자(김태환)가 제작한 zip으로 전달 |
| 라이선스 | 외부 라이선스 의무 **없음**(서드파티 코드가 아니다) |
| 규모 | 94 파일 + 자체 스위트 614 tests |
| 착지 PLAN | `PLAN_45_donor_transplant.md` |
| 활성화 PLAN | `PLAN_46_donor_activation.md` |

### 왜 "도너"라고 부르나

이식 당시 PLAN_44가 기존 에이전트 실행 층을 **전부 제거**한 상태였다. 새 엔진은 그
빈자리에 들어온 장기(臟器)에 가까웠고, 문서 전반에서 그 은유를 그대로 쓴다 —
"도너(donor) 트리", "접합부(seam)", "거부반응".

### 착지시키지 **않은** 것 (의도적 제외)

| 제외 대상 | 이유 |
|---|---|
| `persistence/postgres.py` (`postgres_store`·`postgres_checkpointer`) | 도너에 `tenant_id` 개념이 **없다**(전 트리 참조 0). 격리가 `store_id` 앱 레벨뿐이라 Store OS 최종 방어선인 DB RLS를 지나지 않는다. checkpointer는 `thread_id=case_id`를 쓰는데 Store OS 규약은 `{tenant_id}:{run_id}`이고 SQL이 이를 강제한다 |
| 동봉 `.env` | **추출에서 제외했고 열지 않았다.** 크레덴셜 회수 판단은 사람 몫이다 |

### 도너에 **없던** 개념 (Store OS가 감싼 것)

도너 전 트리 grep 결과 0건이었던 것들 — 이식이 "복사"가 아니라 **경계 접합**이었던 이유:

`tenant_id` · RLS · outbox · 멱등(idempotency) · 승인(approval) · 예산 원장 ·
감사 sink · privacy 판정

이 개념들은 Store OS 포트가 소유하고, 도너 엔진은 그 **안쪽**에 놓였다. 접합부 4종이
그 경계다: `executor_seam`·`notifier_seam`·`model_seam`·`search_seam`
(+ `mcp_seam`·`store_seam`·`subagent_authority`).

---

## 2. 이 기록을 갱신해야 할 때

- 새 외부 자산을 들여올 때 — **서드파티라면 라이선스·NOTICE 의무가 생긴다.**
  팀 자체 산출물이 아닌 코드는 이 표에 라이선스 열을 채워야 한다
- 제외 결정을 뒤집을 때(예: 도너 checkpointer 경로를 되살릴 때) — 위 "제외" 표의
  사유가 여전히 유효한지 먼저 확인한다
