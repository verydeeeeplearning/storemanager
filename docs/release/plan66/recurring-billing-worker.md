# PLAN_66 반복 청구 worker 운영 계약

## 현재 연결

`scripts/workers/run_recurring_billing.py run-once`는 실제 실행 진입점이다. `billing_period_charge_inputs`의 불변 정책·수량 스냅샷, `billing_collection_authorizations`의 명시적 수금 승인, `billing_charges`의 의도·결과 원장을 사용한다. 이 명령은 빌링키 등록을 하지 않는다. 기존 등록 경로가 보관한 `billing_subscriptions.pg_customer_ref`와 동일한 `customer_key_for(tenant_id)` 규칙을 재사용한다.

Toss 승인 API는 `POST /v1/billing/{billingKey}`, 대사는 `GET /v1/payments/orders/{orderId}`를 사용한다. 승인 timeout은 65초다. 주문 ID와 멱등키는 tenant·주기·구독 revision으로 결정되고 원장에 결속된다. 응답의 주문·결제 유형·통화·금액·거래 참조를 확인해야 성공으로 기록한다. 카드·원문 응답·시크릿은 작업 출력에 기록하지 않는다. [Toss 공식 API](https://docs.tosspayments.com/reference)

## 배포·실행 설정

| 환경변수 | 의미 |
|---|---|
| `STOREOS_SERVICE_DSN` | worker 전용 writer 연결. 앱의 조회 연결로 대체하지 않는다 |
| `PAYMENT_GATEWAY_API_KEY` | 기존 Toss 개별 연동 서버 시크릿. 값은 Secret Manager/env에서만 공급 |
| `BILLING_PROVIDER_MODE` | `test` 또는 `live` 필수. 키 prefix와 다르면 조립 실패 |
| `BILLING_COLLECTION_ENABLED` | `1`일 때만 새로운 주기 청구를 전송. 기본 `0` |

실행 명령:

```text
uv run --frozen --no-sync python scripts/workers/run_recurring_billing.py run-once --limit 100
```

Scheduler는 동일 배포 bundle을 가진 별도 Cloud Run Job을 주기적으로 실행해야 한다. 이 문서와 CLI의 존재 자체는 Scheduler 배포 증거가 아니다. 후보 배포에서 job image/digest·manifest·writer 권한·secret binding·exit code·롤백을 별도로 확인해야 한다. `--limit`은 대사와 신규 후보에 각각 적용되며 최대 1,000이다. UNKNOWN을 먼저 처리하고, 다음에 만기가 된 승인 주기를 처리한다.

종료 코드 0은 순회 완료, 1은 미확정 청구 또는 개별 처리 오류가 남았음, 2는 조립/명령/저장 실패다. 1을 자동 재실행해도 기존 미확정 건은 GET만 호출한다. 운영 알림은 exit code와 결과의 `unresolved`/`errors`에 연결해야 한다. `dispatched`는 처리한 신규 후보 수이며, 구독 취소로 `NOT_SENT`가 된 후보도 포함한다. 실제 승인 수는 원장의 `SUCCEEDED`를 조회한다.

## 수금 승인 입력

운영자는 먼저 PM/FIN의 계약 revision·기간·매장 lifecycle 자료로 스냅샷을 만들고 그 `snapshot_hash`를 검토한다. 서비스 writer 권한으로 `register-policy --file <계약 JSON>` → `record-store-event` → `snapshot-period` 명령을 순서대로 실행한다. 각 명령의 `--help`는 필수 인자를 설명한다. 계약 JSON은 `BillingPolicy`의 모든 필수 필드와 명시적 `unit_price_minor`/`currency`를 제공하며 효력시각은 시간대를 포함한다. 세 명령은 공급자 HTTP를 호출하지 않고 불변 자료만 저장한다. 실제 금액은 현재 매장 수에서 재구성하지 않는다. 계약에 가격이 없거나 통화가 KRW가 아니면 현재 수금 경로를 사용할 수 없다.

`authorize` 명령은 해당 스냅샷과 명시적 최종 청구금액·면세금액·과세제외금액·승인 근거·만기를 불변 저장하며 HTTP를 호출하지 않는다. 모든 숫자와 통화는 필수 입력이고 생산 기본값은 없다.

```text
uv run --frozen --no-sync python scripts/workers/run_recurring_billing.py authorize --help
```

필수 인자: `--tenant-id`, `--billing-period`, `--billing-revision`, `--snapshot-hash`, `--currency`, `--amount-minor`, `--tax-free-amount-minor`, `--tax-exemption-amount-minor`, `--approval-ref`, `--order-name`, `--due-at`(시간대 포함 ISO 시각). 승인 입력 재실행은 같은 내용일 때만 허용한다. 동일 tenant·주기를 다른 revision/금액으로 재승인해 두 번째 수금을 만들 수 없다. 이전 revision에 미확정/성공/거절 의도가 있어도 새 승인을 거절한다. 승인 후 새 lifecycle 자료가 수량 스냅샷을 바꾸면 전송을 멈추고 오류로 남긴다. 잘못된 승인의 변경·취소·정정 수금은 아직 별도 계약과 구현이 필요하며 SQL로 원장을 덮어쓰지 않는다.

## 취소·장애 처리

- worker가 의도를 만든 후, HTTP 전송 직전 구독 행을 잠가 state·revision·plan·billing key를 다시 확인한다. 이 admission보다 먼저 커밋된 해지는 POST 없이 `NOT_SENT`다.
- admission 후 발생한 취소는 전송과 경합할 수 있다. provider 성공을 `SUCCEEDED`로 보존하고 `late_success_subscription_changed`를 기록한다. 구독을 다시 활성화하거나 환불했다고 기록하지 않는다.
- 결과 유실·죽은 worker·취소 후 미확정 건은 주문 ID로 조회한다. 빌링키가 제거돼도 조회는 계속한다. **`BILLING_COLLECTION_ENABLED=0`은 새 수금만 멈춘다. 이미 전송한 돈의 조회를 끄지 않는다.**
- 조회 404/401/429/5xx, 응답 불일치, 중간 상태는 UNKNOWN을 유지한다. GET으로 확인할 수 없다는 사실은 미수금을 입증하지 않는다. 15일 멱등 보관기간을 넘겨도 재POST하지 않는다. [Toss 인증·멱등 헤더](https://docs.tosspayments.com/reference/using-api/authorization)
- `CANCELED`/`PARTIAL_CANCELED`는 환불·크레딧 대사가 필요하므로 이 수금 worker가 종결하지 않는다. 공급자 키 교체로 과거 상점 조회가 불가능하거나 legacy charge에 승인 스냅샷이 없으면 UNKNOWN이 남는다. 원장과 공급자 거래 내역을 운영 담당자가 대조해야 한다.

## 남은 수용 조건

이 경로는 실제 caller 부재와 취소 후 UNKNOWN을 잘못 종결하던 결함을 수리한다. **BIL-03/04 전체 완료는 아니다.** D66-03 가격·세금·청구서·유예·환불·크레딧의 실제 승인과 자동 정책 집행, lifecycle 입력의 기존 제품 경로 연결, 승인 정정/취소, 지급 거절의 구독 연체 반영, 실 Toss 테스트 계정의 거래 조회/응답 유실 재현, job 배포·알림·복구 인수가 남아 있다. 테스트 합성 금액은 상품 가격의 근거가 아니다.

## 2026-09-10 국소 검증

- `bil03-worker-units-final.xml`: 설정·기존 정책·원장·Toss 키 transport·payment gateway 단위 100 passed.
- `bil03-worker-cli-snapshot-final.xml`: 실제 CLI 조립→HTTP 경계, 정책/event/snapshot/authorization CLI, 늦은 lifecycle 차단의 PostgreSQL 시험 3 passed. HTTP는 `httpx.MockTransport`로 대체했다.
- `bil03-worker-repair-final.xml`: worker+recurring PostgreSQL 26개 중 **23 passed / 2 failed / 1 error**. 실패 3개는 SQL 실행 전 `psycopg.connect`의 `ConnectionTimeout`이다. 같은 기능의 과거 국소 통과가 최신 묶음 전체 통과를 대신하지 않는다. Windows→Docker 로컬 연결 초기화 문제를 해결한 후 같은 묶음을 재실행해야 한다.
- 변경 8파일 ruff check/format, production 5파일 mypy, diff whitespace 검사 통과.

모든 DB 시험은 독립 `storeos_billing_repair_20260910`을 사용했다. 운영 DB, 실제 Toss 청구, 배포 실행은 수행하지 않았다. 아티팩트는 저장소 루트 `.omx/plan66/`에 있다.
