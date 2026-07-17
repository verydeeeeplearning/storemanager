# PLAN_41 — Settlement Reconciliation

| 항목 | 내용 |
|---|---|
| `doc_status` | Accepted |
| `implementation_status` | Not Started |
| `gate_status` | Blocking |
| owner | 김민수(Main SWE), 김태환(contract/eval) |
| depends_on | PLAN_10 POS connector decision, PLAN_40 WP1~WP3, MON-02 metric contract |
| blocking_gate | settlement source/provider contract와 golden statement 확보 |
| first_RED | `test/unit/settlement/test_settlement_match.py` |

## 범위

Expected settlement와 observed deposit를 결정적으로 대사하고 exception을 ManagerCase에 투영한다.
결제·송금·회계분개·세무판단은 비목표다. connector 계약 전에는 fixture schema나 운영 완료 표현을
만들지 않는다. 상세 도메인·API·평가 계약은 PLAN_40D F05-B를 따른다.

## 첫 vertical slice

1. versioned source account와 expected/observed DTO 계약 RED.
2. deterministic match와 unknown/partial/reconciled/exception 상태 GREEN.
3. tenant RLS와 append-only evidence.
4. `/v1/finance/settlements` read-only projection.

