# PLAN_42 — Customer Case Lifecycle

| 항목 | 내용 |
|---|---|
| `doc_status` | Accepted |
| `implementation_status` | Awaiting Impl |
| `gate_status` | Open |
| owner | 김민수(domain/API), 김태환(reply grounding/eval) |
| depends_on | PLAN_12 GRO-01, PLAN_40 WP1~WP3, PLAN_06 privacy |
| first_RED | `test/unit/customer/test_customer_case.py` |

## 범위

수동 문의·불만 intake, dedupe, SLA, fact request/response, 답변 draft version, 수동 게시 attestation,
재응답/reopen/resolve를 소유한다. 환불·쿠폰·보상과 외부 게시 자체는 exact approval/outbox가 없는 한
금지한다. 상세 계약은 PLAN_40E F08을 따른다.

## 첫 vertical slice

`CustomerCase` 상태머신 → additive PG/RLS → manual API → 기존 GRO-01 reply draft 연결 → 외부 publish
없는 manual resolution E2E 순서로 구현한다.

