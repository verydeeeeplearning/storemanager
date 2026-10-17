# 반복 청구 worker 로컬 수동 실행 절차

이 문서는 자사 구독 결제(F056, F057)의 반복 청구 worker를 내 컴퓨터에서 직접 실행하는 방법을 정합니다. 외부 결제사(토스페이먼츠)는 호출하지 않습니다. 토스 대신 같은 요청 형태를 받는 로컬 모의 서버를 사용합니다.

이 절차로 확인할 수 있는 것은 worker가 보내는 요청의 형태, 같은 청구가 두 번 일어나지 않는 것, 응답이 유실된 뒤 조회로 결과를 확정하는 것, 결제사 쪽 취소를 환불·정산 검토 표시로 남기는 것입니다. 토스의 실제 동작, 계정 상태, 수수료, 정산은 확인할 수 없습니다. 실제 test 키로 토스 test 환경을 호출하는 확인은 별도 단계이며, 이 문서의 범위가 아닙니다.

같은 절차를 자동 시험으로도 실행합니다. 시험 파일은 `test/integration/test_recurring_billing_local_run_pg.py`이고, 모의 서버의 동작은 `test/unit/test_local_fake_toss.py`가 고정합니다.

## 준비

- 로컬 PostgreSQL에 마이그레이션이 적용되어 있어야 합니다. 호스팅 DB와 운영 DB에는 연결하지 않습니다.
- worker는 쓰기 권한이 있는 서비스 롤 연결로 실행합니다. 연결 문자열은 환경값 `STOREOS_SERVICE_DSN`에만 넣고 명령 출력이나 보고서에 붙이지 않습니다.
- 구독이 이미 활성이어야 합니다. 로컬 웹에서 `NEXT_PUBLIC_MOCK_BILLING=1`로 실행한 뒤 점주로 로그인해 `/settings/billing`에서 '개발용 모의 결제로 진행'을 누르면 플랜 `plan_dev`로 활성 구독이 생깁니다.

## 절차

### 1. 구독 정보 확인

정책의 플랜과 스냅샷의 구독 revision은 현재 구독과 같아야 합니다. 다르면 worker가 전송 직전에 `NOT_SENT`로 기록하고 보내지 않습니다.

```sql
SELECT tenant_id, state, plan_ref, revision FROM billing_subscriptions;
```

`revision`은 화면의 `/v1/billing/subscriptions/current` 응답에서 `billingRevision`으로도 볼 수 있습니다.

### 2. 모의 결제사 시작

별도 터미널에서 실행합니다. 루프백 주소에만 열리고, `APP_ENV=prod`이면 시작하지 않습니다.

```text
uv run --frozen --no-sync python scripts/dev/local_fake_toss.py --port 18080
```

시작할 때 `--post-behavior`로 승인 요청의 동작을 고릅니다. 실행 중에는 `POST http://127.0.0.1:18080/__fake__/behavior`에 `{"post": "<동작>"}`을 보내 바꿀 수 있습니다.

| 동작 | 모의 서버가 하는 일 | 재현하는 상황 |
|---|---|---|
| `approve` (기본) | 결제를 기록하고 200으로 응답합니다 | 정상 수금 |
| `lose-response` | 결제를 기록하지만 응답 없이 연결을 끊습니다 | 응답 유실 |
| `decline` | 403 `REJECT_CARD_COMPANY`로 거절합니다 | 카드사 거절 |
| `server-error` | 500으로 응답하고 결제를 기록하지 않습니다 | 결제사 장애 |

저장된 결제의 상태는 `POST http://127.0.0.1:18080/__fake__/payments/<주문 ID>/status`에 `{"status": "CANCELED"}`를 보내 바꿉니다. 결제사 쪽 환불을 재현합니다. `GET http://127.0.0.1:18080/__fake__/state`로 요청 횟수와 기록된 주문을 봅니다.

### 3. worker 환경값 설정

```text
STOREOS_SERVICE_DSN=<로컬 개발 DB의 서비스 롤 연결 문자열>
BILLING_PROVIDER_MODE=test
PAYMENT_GATEWAY_API_KEY=test_sk_local_fake_only
BILLING_PROVIDER_BASE_URL=http://127.0.0.1:18080
BILLING_COLLECTION_ENABLED=1
```

`PAYMENT_GATEWAY_API_KEY`의 값은 실제 키가 아닙니다. worker가 `test_sk_` 모양의 키를 요구하기 때문에 넣는 자리 표시 값이며, 모의 서버만 받습니다.

`BILLING_PROVIDER_BASE_URL`은 `BILLING_PROVIDER_MODE=test`이고 주소가 루프백(`127.0.0.1`, `localhost`, `[::1]`)의 origin일 때만 받습니다. `live` 모드이거나 다른 호스트이면 worker가 시작 단계에서 `billing_worker_failed`(종료 코드 2)로 멈춥니다. 비워 두면 토스 실제 주소를 사용하므로, 이 절차에서는 반드시 채웁니다.

`BILLING_COLLECTION_ENABLED=1`은 새 주기를 전송하게 하는 스위치입니다. 값을 `0`으로 두어도 이미 전송한 청구의 조회와 확정은 계속 실행됩니다.

### 4. 청구 입력 준비

네 명령 모두 HTTP를 호출하지 않고 불변 입력만 저장합니다. 금액은 현재 매장 수에서 계산하지 않고, 사람이 확정한 값을 명시적으로 입력합니다. 아래 금액은 합성 시험 값이며 상품 가격의 근거가 아닙니다.

```text
uv run --frozen --no-sync python scripts/workers/run_recurring_billing.py register-policy --file policy.json
uv run --frozen --no-sync python scripts/workers/run_recurring_billing.py record-store-event --tenant-id <테넌트 ID> --store-id <매장 ID> --kind opened --event-ref local-open-1 --effective-at 2026-08-01T00:00:00+00:00
uv run --frozen --no-sync python scripts/workers/run_recurring_billing.py snapshot-period --tenant-id <테넌트 ID> --billing-period 2026-09 --billing-revision <1단계의 revision>
uv run --frozen --no-sync python scripts/workers/run_recurring_billing.py authorize --tenant-id <테넌트 ID> --billing-period 2026-09 --billing-revision <revision> --snapshot-hash <snapshot-period 출력의 snapshot_hash> --currency KRW --amount-minor 110 --tax-free-amount-minor 0 --tax-exemption-amount-minor 0 --approval-ref local-synthetic --order-name "Local rehearsal" --due-at 2026-09-01T00:00:00+00:00
```

`policy.json` 예시입니다. `plan_ref`는 1단계에서 확인한 구독의 플랜(`plan_dev` 또는 화면 결제창 경로의 `plan_standard`)과 같아야 합니다. 매장을 확정하면 개설 사실이 자동으로 기록됩니다(이 기능이 들어오기 전에 확정한 매장에는 없습니다). `SELECT store_id, event_kind FROM billing_store_lifecycle_events;`로 먼저 확인하고, 개설 기록이 없는 매장에만 `record-store-event`를 실행합니다. 같은 매장에 개설 기록이 겹치면 스냅샷이 실패합니다.

```json
{
  "tenant_id": "<테넌트 ID>",
  "policy_ref": "local-contract",
  "policy_revision": 1,
  "effective_from": "2026-01-01T00:00:00+00:00",
  "effective_to": "2027-01-01T00:00:00+00:00",
  "plan_ref": "plan_dev",
  "price_ref": "local-price",
  "tax_policy_ref": "local-tax",
  "invoice_policy_ref": "local-invoice",
  "grace_policy_ref": "local-grace",
  "refund_policy_ref": "local-refund",
  "credit_policy_ref": "local-credit",
  "store_count_basis": "active_anytime",
  "closure_effect": "bill_through_period",
  "termination_effect": "stop_at_effective",
  "billing_cycle": "monthly",
  "unit_price_minor": 100,
  "currency": "KRW"
}
```

`--due-at`이 현재 시각보다 이전이면 worker가 바로 전송 대상으로 고릅니다. 미래 시각이면 `/settings/billing`의 '다음 청구 예정일'에 그 날짜가 표시되고, 그 시각이 되기 전에는 전송하지 않습니다.

### 5. 실행

```text
uv run --frozen --no-sync python scripts/workers/run_recurring_billing.py run-once --limit 100
```

출력은 한 줄 JSON `{"reconciled": n, "dispatched": n, "unresolved": n, "errors": n}`입니다. 종료 코드는 다음 뜻입니다.

| 종료 코드 | 뜻 | 다음 행동 |
|---|---|---|
| 0 | 미확정 건과 처리 오류가 없습니다 | 없음 |
| 1 | 결과를 모르는 청구(`UNKNOWN`, `PENDING`)나 처리 오류가 남았습니다 | 같은 명령을 다시 실행합니다. 아래 '다시 실행해도 안전한 이유'를 따릅니다 |
| 2 | 설정이나 조립 실패입니다 | 환경값을 확인합니다. 출력에는 오류 종류만 있고 연결 문자열과 키는 없습니다 |

### 6. 결과 확인

```sql
SELECT billing_period, status, provider_reason, adjustment_required, adjustment_reason,
       retry_not_before
FROM billing_charges ORDER BY created_at DESC;
```

| 상태 | 뜻 |
|---|---|
| `SUCCEEDED` | 수금 완료입니다 |
| `DECLINED` | 결제사가 거절했습니다. 같은 주기는 다시 보내지 않습니다 |
| `UNKNOWN` | 결과를 모릅니다. 대기 시간(기본 30초)이 지나면 조회만 합니다 |
| `NOT_SENT` | 전송 직전에 해지나 계약 변경이 확인되어 보내지 않았습니다 |

`adjustment_required`가 `true`이면 환불·정산 검토가 필요한 청구입니다. 점주 화면의 '환불·정산 검토가 필요한 청구' 건수에 포함됩니다. 이 표시는 환불이나 크레딧이 집행되었다는 뜻이 아닙니다.

## 다시 실행해도 안전한 이유

같은 명령을 반복해서 실행해도 같은 주기의 청구는 두 번 일어나지 않습니다.

- 주문 ID와 멱등 키는 테넌트, 주기, 구독 revision에서 정해지고 원장에 저장됩니다.
- 한 번 전송한 청구가 `UNKNOWN`이면 다음 실행은 조회(`GET`)만 합니다. 조회로 결제가 없다고 나와도 다시 전송하지 않습니다. 결제사가 아직 처리 중이거나 조회가 일시적으로 실패했을 수 있고, 멱등 보관 기간이 지난 뒤의 재전송은 중복 결제가 될 수 있기 때문입니다.
- `DECLINED`와 `SUCCEEDED`는 끝난 상태이며 이후 실행에서 요청을 만들지 않습니다.
- 두 worker가 동시에 실행되면 짧은 임대(lease) 때문에 한쪽만 결제사에 요청합니다.

## 상황별 재현 방법

모의 서버의 동작을 바꾸고 `run-once`를 실행합니다. 아래 결과는 자동 시험이 같은 방법으로 확인합니다.

| 재현할 상황 | 방법 | 기대 결과 |
|---|---|---|
| 응답 유실 | `lose-response`로 실행 | 종료 코드 1, 상태 `UNKNOWN`. 30초 뒤 다시 실행하면 조회만 하고 `SUCCEEDED`, 종료 코드 0. 결제는 1건 |
| 카드 거절 | `decline`로 실행 | 종료 코드 0, 상태 `DECLINED`. 다시 실행해도 요청 없음 |
| 결제사 장애 | `server-error`로 실행 | 종료 코드 1, 상태 `UNKNOWN`. 이후 실행은 조회만 하며 결제사에 기록이 없어도 다시 전송하지 않습니다 |
| 결제사 쪽 환불 | 유실 재현 뒤 모의 서버에서 상태를 `CANCELED`로 변경하고 실행 | 상태 `UNKNOWN` 유지, `adjustment_required=true` |
| 취소와 청구의 경합 | 실행 직전에 화면에서 구독을 해지 | 해지가 먼저 반영되면 `NOT_SENT`, 요청 없음 |

대기 시간을 기다리지 않으려면 다음 SQL로 재시도 시각을 당깁니다. 로컬 시험용 DB에서만 사용합니다.

```sql
UPDATE billing_charges SET retry_not_before = now() - interval '1 second' WHERE status = 'UNKNOWN';
```

## 남은 결정과 한계

- 결과가 계속 확인되지 않는 `UNKNOWN`(예: 결제사 장애 뒤 조회에도 기록이 없는 건)을 사람이 닫는 운영 명령은 없습니다. 원장은 SQL로 고치지 않습니다. 공급자 거래 내역과 대조해 닫는 방법은 사용자 결정이 필요합니다.
- 결제사 쪽 취소가 확인된 건은 상태를 `UNKNOWN`으로 두고 검토 표시만 남깁니다. 환불·크레딧 집행과 금액 정정은 가격, 세금, 환불 정책(D66-03)이 확정된 뒤에 정합니다.
- `SUCCEEDED` 이후에 결제사에서 환불된 건은 다시 조회하지 않으므로 감지하지 못합니다.
- 실제 토스 test 계정으로 응답 유실을 재현하는 확인과 Cloud Run Job 배포, 알림 연결은 이 문서의 범위 밖입니다.
